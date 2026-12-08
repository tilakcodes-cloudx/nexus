# NEXUS installer stages. Sourced by install.sh after the config and machine checks pass.
# Every change goes through x(), so --dry-run can print the plan without touching anything.
ROOT="$(cd "$HERE/.." && pwd)"
STATE=/var/lib/nexus-install; LOG=/var/log/nexus-install.log; KC="k3s kubectl"
K3S_VERSION="${K3S_VERSION:-}"

x() { if [ "$DRY" = 1 ]; then echo "  + $*"; else "$@"; fi; }
say() { echo; echo "== $*"; }
die() { echo "INSTALL FAILED: $*" >&2; echo "Log: $LOG. Fix the cause and run the same command again; finished stages are skipped." >&2; exit 1; }
mark() { [ "$DRY" = 1 ] || { mkdir -p "$STATE"; date -u +%FT%TZ > "$STATE/$1"; }; }
stage() {
  local n="$1"; shift
  if [ "$DRY" != 1 ] && [ -e "$STATE/$n" ]; then say "$n: already done, skipping"; return 0; fi
  say "$n"; "$@" || die "stage '$n' failed"; mark "$n"
}
waitfor() {
  local what="$1" t="$2"; shift 2
  if [ "$DRY" = 1 ]; then echo "  + wait for $what (up to ${t}s)"; return 0; fi
  local i=0; until "$@" >/dev/null 2>&1; do i=$((i+2)); [ "$i" -ge "$t" ] && { echo "timed out waiting for $what"; return 1; }; sleep 2; done
}
gen_secret() { python3 -c 'import secrets; print(secrets.token_urlsafe(24))'; }
image_tag() { if [ -r "$STATE/tag" ]; then cat "$STATE/tag"; else git -C "$ROOT" rev-parse --short HEAD 2>/dev/null || date -u +%Y%m%d%H%M; fi; }

stage_packages() {
  export DEBIAN_FRONTEND=noninteractive
  x apt-get update -qq || return 1
  x apt-get install -y -qq docker.io git curl ca-certificates gnupg jq openssl gpg rsync || return 1
  x systemctl enable --now docker || return 1
  x install -d -m 0755 /usr/share/keyrings || return 1
  x sh -c 'curl -fsSL https://pkg.cloudflare.com/cloudflare-main.gpg -o /usr/share/keyrings/cloudflare-main.gpg' || return 1
  x sh -c 'echo "deb [signed-by=/usr/share/keyrings/cloudflare-main.gpg] https://pkg.cloudflare.com/cloudflared any main" > /etc/apt/sources.list.d/cloudflared.list' || return 1
  x apt-get update -qq || return 1
  x apt-get install -y -qq cloudflared
}

stage_registry() {
  # a real login proves the token before any heavy work starts; nothing is kept on disk
  printf '%s' "$REGISTRY_TOKEN" | x docker login ghcr.io -u "$REGISTRY_USER" --password-stdin || { echo "registry login failed: check REGISTRY_USER and REGISTRY_TOKEN"; return 1; }
  x docker logout ghcr.io
}

stage_k3s() {
  x sh -c "curl -sfL https://get.k3s.io | ${K3S_VERSION:+INSTALL_K3S_VERSION=$K3S_VERSION} sh -" || return 1
  waitfor "the k3s node to be Ready" 240 sh -c "$KC get nodes | grep -q ' Ready'" || return 1
  waitfor "traefik" 300 sh -c "$KC -n kube-system rollout status deploy/traefik --timeout=2s" || return 1
  waitfor "containerd" 120 k3s ctr version
}

stage_images() {
  local TAG; TAG=$(image_tag)
  [ "$DRY" = 1 ] || echo "$TAG" > "$STATE/tag" 2>/dev/null || { mkdir -p "$STATE"; echo "$TAG" > "$STATE/tag"; }
  echo "building images tagged $TAG (the frontend build takes several minutes)"
  x docker build -q -t "nexus-backend:$TAG" "$ROOT/backend" || return 1
  x docker build -q --build-arg "NEXT_PUBLIC_API_BASE=https://api.$NEXUS_DOMAIN" --build-arg "NEXT_PUBLIC_BASE_DOMAIN=$NEXUS_DOMAIN" -t "nexus-frontend:$TAG" "$ROOT/nexus-frontend" || return 1
  x sh -c "docker save nexus-backend:$TAG nexus-frontend:$TAG | k3s ctr images import -"
}

create_secrets() {
  local ef dc spec n s; ef=$(mktemp); dc=$(mktemp); chmod 600 "$ef" "$dc"
  if ! $KC -n nexus get secret nexus-secrets >/dev/null 2>&1; then
    printf 'DJANGO_SECRET_KEY=%s\nDB_PASSWORD=%s\nDB_APP_PASSWORD=%s\n' "$(gen_secret)" "$(gen_secret)" "$(gen_secret)" > "$ef"
    $KC -n nexus create secret generic nexus-secrets --from-env-file="$ef" || { rm -f "$ef" "$dc"; return 1; }
    install -m 600 "$ef" /root/nexus-install-secrets.env
  fi
  REGISTRY_USER="$REGISTRY_USER" REGISTRY_TOKEN="$REGISTRY_TOKEN" python3 -c 'import base64,json,os; u=os.environ["REGISTRY_USER"]; t=os.environ["REGISTRY_TOKEN"]; print(json.dumps({"auths":{"ghcr.io":{"username":u,"password":t,"auth":base64.b64encode((u+":"+t).encode()).decode()}}}))' > "$dc"
  for spec in nexus/ghcr-pull nexus/ghcr-secret scanner/ghcr-pull builder/ghcr-push; do
    n=${spec%/*}; s=${spec#*/}
    $KC create secret generic "$s" -n "$n" --type=kubernetes.io/dockerconfigjson --from-file=.dockerconfigjson="$dc" --dry-run=client -o yaml | $KC apply -f - || { rm -f "$ef" "$dc"; return 1; }
  done
  rm -f "$ef" "$dc"
}

stage_cluster() {
  local ns f
  for ns in nexus scanner; do x sh -c "$KC create namespace $ns --dry-run=client -o yaml | $KC apply -f -" || return 1; done
  for f in rbac rbac-readonly rbac-volumes builder scanner prometheus; do x $KC apply -f "$ROOT/pilot/$f.yaml" || return 1; done
  x create_secrets || return 1
  for f in postgres-deployment postgres-netpol postgres-service backend-service frontend-service; do x $KC apply -f "$ROOT/pilot/$f.yaml" || return 1; done
}

db_role() {
  local pw; pw=$($KC -n nexus get secret nexus-secrets -o jsonpath='{.data.DB_APP_PASSWORD}' | base64 -d) || return 1
  { printf '%s\n' "\\set pw '$pw'"; cat "$HERE/db-setup.sql"; } | $KC -n nexus exec -i deploy/postgres -- psql -U nexus -d nexus -h 127.0.0.1 -v ON_ERROR_STOP=1 -q
}
stage_database() {
  waitfor "postgres to accept connections" 300 sh -c "$KC -n nexus exec deploy/postgres -- pg_isready -U nexus -d nexus -h 127.0.0.1" || return 1
  x db_role
}

bootstrap_admin() {
  printf '%s' "$ADMIN_PASSWORD" | $KC -n nexus exec -i deploy/backend -- sh -c "cd /app && NEXUS_ADMIN_PASSWORD=\$(cat) python manage.py bootstrap_platform --admin-username '$ADMIN_USERNAME'"
}
stage_app() {
  local R TAG; R=$(mktemp -d); TAG=$(image_tag)
  NEXUS_DOMAIN="$NEXUS_DOMAIN" NEXUS_IMAGE_BACKEND="nexus-backend:$TAG" NEXUS_IMAGE_FRONTEND="nexus-frontend:$TAG" NEXUS_PULL_POLICY=IfNotPresent \
    NEXUS_SUBMISSIONS="$NEXUS_SUBMISSIONS" NEXUS_MAX_SITES="$NEXUS_MAX_SITES" NEXUS_SITE_TTL_DAYS="$NEXUS_SITE_TTL_DAYS" \
    NEXUS_BUILD_REGISTRY_PREFIX="ghcr.io/$REGISTRY_OWNER/nexus-build-" python3 "$HERE/render.py" "$R" || return 1
  x $KC apply -f "$R/backend-deployment.yaml" || return 1
  waitfor "the backend" 300 sh -c "$KC -n nexus wait --for=condition=available deploy/backend --timeout=5s" || return 1
  x $KC -n nexus exec deploy/backend -- sh -c 'cd /app && python manage.py migrate_schemas --shared' || return 1
  x bootstrap_admin || return 1
  x $KC apply -f "$R/frontend-deployment.yaml" -f "$R/ingress.yaml" || return 1
  if [ "$NEXUS_SITE_TTL_DAYS" != 0 ]; then x $KC apply -f "$R/expire-sites-cronjob.yaml" || return 1; fi
  rm -rf "$R"
}

tunnel_install() { cloudflared service install "$CLOUDFLARE_TUNNEL_TOKEN"; }
stage_tunnel() {
  if [ "$DRY" != 1 ] && systemctl cat cloudflared >/dev/null 2>&1; then echo "cloudflared service already installed"; return 0; fi
  x tunnel_install
}

selftest() {
  local f=0 c out
  t() { if [ "$1" = ok ]; then echo "  PASS  $2"; else echo "  FAIL  $2"; f=$((f+1)); fi; }
  if [ "$DRY" = 1 ]; then echo "  + self-test: deployments, ingress, strict hosts, tunnel, admin"; return 0; fi
  for d in postgres backend frontend; do $KC -n nexus wait --for=condition=available deploy/$d --timeout=120s >/dev/null 2>&1 && t ok "$d is available" || t bad "$d is not available"; done
  c=$(curl -s -o /dev/null -w '%{http_code}' -H "Host: app.$NEXUS_DOMAIN" http://127.0.0.1/); [ "$c" = 200 ] && t ok "dashboard answers through the ingress (200)" || t bad "dashboard returned $c"
  out=$(curl -s -H "Host: api.$NEXUS_DOMAIN" http://127.0.0.1/); echo "$out" | grep -q "404 page not found" && t bad "api host did not reach the backend" || t ok "api host reaches the backend"
  out=$(curl -s -H "Host: evil.example" http://127.0.0.1/); echo "$out" | grep -q "404 page not found" && t ok "control: unknown host gets no site" || t bad "unknown host reached something"
  out=$($KC -n nexus exec deploy/backend -- python -c "import urllib.request as u,urllib.error as e,sys
for h in sys.argv[1:]:
    try: c=u.urlopen(u.Request('http://127.0.0.1:8000/',headers={'Host':h}),timeout=10).status
    except e.HTTPError as x: c=x.code
    print(h,c)" "api.$NEXUS_DOMAIN" evil.example 2>&1)
  echo "$out" | grep -q "^evil.example 400" && t ok "strict hosts: a foreign Host header is refused (400)" || t bad "strict hosts: $out"
  echo "$out" | grep -q "^api.$NEXUS_DOMAIN 400" && t bad "strict hosts: own api host wrongly refused" || t ok "strict hosts: own api host accepted"
  systemctl is-active --quiet cloudflared && t ok "cloudflared service is running" || t bad "cloudflared is not running"
  [ "$(bootstrap_admin 2>&1 | grep -c 'already exists')" = 3 ] && t ok "platform tenant, api domain and admin all exist" || t bad "bootstrap state incomplete"
  return $f
}

summary() {
  cat <<EOF

==============================================================
 NEXUS is installed for $NEXUS_DOMAIN
   Dashboard : https://app.$NEXUS_DOMAIN     admin: $ADMIN_USERNAME

 Last step, in Cloudflare (Zero Trust > Networks > Tunnels > your tunnel > Public hostnames):
   1.  *.$NEXUS_DOMAIN   ->  HTTP  localhost:80
   2.  $NEXUS_DOMAIN     ->  HTTP  localhost:80      (the bare domain)
 Cloudflare creates the DNS records when you save them.

 Copy /root/nexus-install-secrets.env OFF this machine and keep it safe.
==============================================================
EOF
}

run_install() {
  say "NEXUS install for $NEXUS_DOMAIN$([ "$DRY" = 1 ] && echo '   (DRY RUN: nothing is changed)')"
  stage packages stage_packages
  stage registry stage_registry
  stage k3s stage_k3s
  stage images stage_images
  stage cluster stage_cluster
  stage database stage_database
  stage app stage_app
  stage tunnel stage_tunnel
  say "self-test"; selftest; local rc=$?
  summary
  [ "$rc" = 0 ] || { echo "The self-test has FAIL lines above; the install may still be starting. Re-run the same command to repeat only the self-test."; return 1; }
}

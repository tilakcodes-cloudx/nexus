#!/usr/bin/env bash
# NEXUS single-server installer.   Stage 1: --check (validate config and machine, change nothing).
set -uo pipefail
FAILS=0; WARNS=0; DRY=0
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
pass() { echo "  PASS  $*"; }
warn() { echo "  WARN  $*"; WARNS=$((WARNS+1)); }
fail() { echo "  FAIL  $*"; FAILS=$((FAILS+1)); }
usage() { cat <<'EOF'
usage: install.sh --check --config FILE        validate the config AND this machine; changes nothing
       install.sh --check-config --config FILE validate the config file only
       install.sh --install --config FILE      install NEXUS on this clean machine (add --dry-run to only print the plan)
EOF
}
MODE=""; CONF=""
while [ $# -gt 0 ]; do
  case "$1" in
    --check) MODE=check ;; --check-config) MODE=config ;; --install) MODE=install ;; --dry-run) DRY=1 ;;
    --config) CONF="${2:-}"; shift ;;
    -h|--help) usage; exit 0 ;;
    *) echo "unknown option: $1"; usage; exit 2 ;;
  esac; shift
done
[ -n "$MODE" ] || { usage; exit 2; }
[ -n "$CONF" ] && [ -r "$CONF" ] || { echo "Give --config FILE (start from install/install.conf.example)."; exit 2; }
set -a; . "$CONF"; set +a
NEXUS_DOMAIN="${NEXUS_DOMAIN:-}"; CLOUDFLARE_TUNNEL_TOKEN="${CLOUDFLARE_TUNNEL_TOKEN:-}"
ADMIN_USERNAME="${ADMIN_USERNAME:-admin}"; ADMIN_PASSWORD="${ADMIN_PASSWORD:-}"
REGISTRY_USER="${REGISTRY_USER:-}"; REGISTRY_TOKEN="${REGISTRY_TOKEN:-}"; REGISTRY_OWNER="${REGISTRY_OWNER:-${REGISTRY_USER,,}}"
NEXUS_SUBMISSIONS="${NEXUS_SUBMISSIONS:-off}"; NEXUS_MAX_SITES="${NEXUS_MAX_SITES:-30}"; NEXUS_SITE_TTL_DAYS="${NEXUS_SITE_TTL_DAYS:-0}"
K3S_VERSION="${K3S_VERSION:-v1.36.3+k3s1}"   # the version the pilot runs and has been tested on
export -n ADMIN_PASSWORD REGISTRY_TOKEN CLOUDFLARE_TUNNEL_TOKEN

check_config() {
  echo "== Configuration ($CONF)"
  local m; m=$(stat -c %a "$CONF")
  if [ $(( 8#$m & 8#077 )) -ne 0 ]; then warn "config file holds secrets but is readable by others (mode $m): chmod 600 $CONF"; else pass "config file permissions ($m)"; fi
  if [[ "$NEXUS_DOMAIN" =~ ^([a-z0-9]([a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$ ]]; then pass "domain: $NEXUS_DOMAIN (app.$NEXUS_DOMAIN, api.$NEXUS_DOMAIN)"; else fail "NEXUS_DOMAIN must be lowercase like example.com (got '$NEXUS_DOMAIN')"; fi
  if printf %s "$CLOUDFLARE_TUNNEL_TOKEN" | base64 -d 2>/dev/null | python3 -c 'import json,sys; d=json.load(sys.stdin); sys.exit(0 if all(k in d for k in ("a","t","s")) else 1)' 2>/dev/null
  then pass "Cloudflare tunnel token has the structure of a real token"; else fail "CLOUDFLARE_TUNNEL_TOKEN is missing or not a tunnel token (copy the long token from the tunnel's install command)"; fi
  if [[ "$ADMIN_USERNAME" =~ ^[A-Za-z0-9_.-]{3,32}$ ]]; then pass "admin username: $ADMIN_USERNAME"; else fail "ADMIN_USERNAME must be 3-32 letters, digits, . _ -"; fi
  if [ "${#ADMIN_PASSWORD}" -ge 12 ] && [ "${ADMIN_PASSWORD,,}" != "${ADMIN_USERNAME,,}" ]; then pass "admin password length ok"; else fail "ADMIN_PASSWORD must be at least 12 characters and not the username"; fi
  if [ -n "$REGISTRY_USER" ] && [[ "$REGISTRY_OWNER" =~ ^[a-z0-9]([a-z0-9-]*[a-z0-9])?$ ]]; then pass "registry owner: ghcr.io/$REGISTRY_OWNER"; else fail "REGISTRY_USER is required and REGISTRY_OWNER must be lowercase letters, digits, -"; fi
  if [ -n "$REGISTRY_TOKEN" ]; then pass "registry token present"; else fail "REGISTRY_TOKEN is empty"; fi
  case "$NEXUS_SUBMISSIONS" in on|off) pass "NEXUS_SUBMISSIONS=$NEXUS_SUBMISSIONS" ;; *) fail "NEXUS_SUBMISSIONS must be on or off" ;; esac
  if [[ "$NEXUS_MAX_SITES" =~ ^[0-9]+$ ]] && [ "$NEXUS_MAX_SITES" -ge 1 ] && [ "$NEXUS_MAX_SITES" -le 500 ]; then pass "site cap: $NEXUS_MAX_SITES"; else fail "NEXUS_MAX_SITES must be a number from 1 to 500"; fi
  if [[ "$NEXUS_SITE_TTL_DAYS" =~ ^[0-9]+$ ]] && [ "$NEXUS_SITE_TTL_DAYS" -le 3650 ]; then pass "site lifetime: $NEXUS_SITE_TTL_DAYS days (0 = never)"; else fail "NEXUS_SITE_TTL_DAYS must be a number from 0 to 3650"; fi
  if [ -z "$K3S_VERSION" ] || [[ "$K3S_VERSION" =~ ^v[0-9]+\.[0-9]+\.[0-9]+\+k3s[0-9]+$ ]]; then pass "k3s version: ${K3S_VERSION:-current stable}"; else fail "K3S_VERSION must look like v1.31.4+k3s1, or be empty"; fi
}

check_machine() {
  echo "== This machine"
  if [ "$(id -u)" = 0 ]; then pass "running as root"; else fail "must run as root (use sudo)"; fi
  local os; os=$(. /etc/os-release 2>/dev/null; echo "${ID:-unknown} ${VERSION_ID:-}")
  case "$os" in ubuntu*|debian*) pass "OS: $os" ;; *) warn "OS '$os' is untested (Ubuntu/Debian expected)" ;; esac
  if [ "$(uname -m)" = x86_64 ]; then pass "CPU architecture x86_64"; else fail "only x86_64 is supported (this is $(uname -m))"; fi
  local kb gb; kb=$(awk '/MemTotal/{print $2}' /proc/meminfo); gb=$(awk -v k="$kb" 'BEGIN{printf "%.1f", k/1048576}')
  if [ "$kb" -lt 7500000 ]; then fail "RAM ${gb} GB is below the 8 GB minimum"; elif [ "$kb" -lt 15000000 ]; then warn "RAM ${gb} GB works for a small install; 16 GB or more is recommended"; else pass "RAM ${gb} GB"; fi
  local c; c=$(nproc)
  if [ "$c" -lt 2 ]; then fail "$c CPU core is below the 2-core minimum"; elif [ "$c" -lt 4 ]; then warn "$c CPU cores; 4 or more recommended"; else pass "$c CPU cores"; fi
  local d; d=$(df -BG --output=avail / | tail -1 | tr -dc 0-9)
  if [ "${d:-0}" -lt 30 ]; then fail "only ${d} GB free on /; need at least 30 GB"; elif [ "$d" -lt 60 ]; then warn "${d} GB free on /; 60 GB or more recommended"; else pass "${d} GB free on /"; fi
  local p
  for p in 80 443 6443; do
    if ss -H -ltn "sport = :$p" 2>/dev/null | grep -q .; then fail "port $p is already in use"; else pass "port $p is free"; fi
  done
  if command -v k3s >/dev/null 2>&1 || [ -d /etc/rancher/k3s ] || [ -d /var/lib/rancher/k3s ]; then fail "k3s is already installed here; this installer needs a clean machine (reset it first)"; else pass "no earlier k3s install"; fi
  if command -v docker >/dev/null 2>&1; then pass "docker present"; else pass "docker will be installed"; fi
  local h code
  for h in github.com ghcr.io registry-1.docker.io get.k3s.io dl.k8s.io registry.npmjs.org pypi.org files.pythonhosted.org pkg.cloudflare.com gcr.io quay.io; do
    code=$(curl -s -o /dev/null -m 10 -w '%{http_code}' "https://$h/" 2>/dev/null)
    if [ -n "$code" ] && [ "$code" != 000 ]; then pass "can reach $h"; else fail "cannot reach https://$h (firewall or DNS?)"; fi
  done
  if timeout 8 bash -c '</dev/tcp/region1.v2.argotunnel.com/7844' 2>/dev/null; then pass "can reach Cloudflare tunnel edge (tcp 7844)"; else fail "cannot reach region1.v2.argotunnel.com:7844 (Cloudflare Tunnel needs outbound 7844)"; fi
  if [ "$(timedatectl show -p NTPSynchronized --value 2>/dev/null)" = yes ]; then pass "clock is synchronised"; else warn "clock sync not confirmed; wrong time breaks TLS and tokens"; fi
}

check_config
if [ "$MODE" = check ] || { [ "$MODE" = install ] && [ "$DRY" != 1 ]; }; then check_machine; fi
echo
echo "RESULT: $FAILS failed, $WARNS warnings"
if [ "$FAILS" -gt 0 ]; then echo "Fix the FAIL lines above, then run the check again. Nothing was changed."; exit 1; fi
if [ "$MODE" = install ]; then
  . "$HERE/stages.sh"
  if [ "$DRY" = 1 ]; then run_install; exit $?; fi
  mkdir -p "$(dirname "$LOG")"
  run_install 2>&1 | tee -a "$LOG"
  exit "${PIPESTATUS[0]}"
fi
echo "All checks passed. Nothing was changed (add --install to install, --install --dry-run to see the plan)."

# NEXUS — Project Context for Claude Code

## STOPPED HERE (2026-08-02)
Phase 1 done. Isolation phase: demo2 is now DONE — quota added, netpol+quota codified in
Terraform, both probes re-verified, committed.
NEXT: ssmrv has a stuck rollout (ReplicaSet ssmrv-app-576b6bbdd, CrashLoopBackOff) that
must be resolved before the rollout continues — see "ssmrv stuck rollout" below. Then roll
NetworkPolicy+quota to the remaining 5 (tilak, chaitanya, umbrella, testing, jb), canary
one at a time.

## What this is
NEXUS is a self-hosted, multi-tenant cloud platform ("the AWS experience on your own
hardware"). Single-node Ubuntu server running k3s. It provisions genuinely isolated
tenants — each gets a Postgres schema, a k8s namespace, Deployment, Service, and
HorizontalPodAutoscaler — reachable at {tenant}.orcanexus.online.

Final-year BCA project AND a real product being pitched to colleges. Founding principle:
**every capability must be backed by real infrastructure. No simulated or faked demos.
If something is synthetic, it is labelled as such in the UI.**

## Architecture
- **Frontend:** Next.js 14 (production build), ~/nexus/nexus-frontend. systemd unit
  `nexus-frontend` on :3000. Key files: app/*/page.jsx, lib/api.js, lib/auth.js.
  Rebuild after JSX changes: `cd nexus-frontend && npm run build` then restart the unit.
- **Backend:** Django + DRF + Channels (ASGI), ~/nexus/backend. systemd unit
  `nexus-backend` (uvicorn) on :8000. Apps: tenants/, infra/, accounts/.
  django-tenants (schema-per-tenant). venv at ~/nexus/backend/venv.
- **Orchestration:** k3s. kubectl config at /home/orcab/.kube/config. kubectl at
  /usr/local/bin/kubectl. helm installed.
- **Provisioning (Django path):** backend/tenants/k8s_provisioner.py — creates/deletes
  namespaces, ConfigMaps, Deployments, Services, HPAs, Ingress, Certificates.
- **Provisioning (Terraform path):** terraform/main.tf — SEPARATE definition of a tenant.
  See "Dual-path problem" below.
- **Routing:** Traefik (clusterIP 10.43.240.242) + Cloudflare Tunnel (systemd `cloudflared`,
  /etc/cloudflared/config.yml, wildcard *.orcanexus.online). cert-manager for TLS.
- **DB:** PostgreSQL 16, creds via env vars (DB_NAME/DB_USER/DB_PASSWORD/DB_HOST/DB_PORT).
- **Monitoring:** metrics-server + kube-prometheus-stack (Prometheus, Grafana, Alertmanager,
  kube-state-metrics, node-exporter) in the `monitoring` ns. Working — see Recently completed.

## Live tenants (DO NOT TOUCH without explicit confirmation)
tilak, chaitanya, umbrella, ssmrv, demo2, testing, jb — seven live namespaces, all running 2/2.
(`bba` was listed here in error and never existed as a namespace — removed 2026-08-02.
`testing` is real and Django-provisioned — deployment 2/2, svc, HPA max 10, ingress — but
was undocumented until 2026-08-02; it has no isolation controls and joins the rollout list.)
`tilak` holds the /my-site demo login and runs a live game at tilak.orcanexus.online.
`stark` was deleted; do not recreate it (removed from terraform.tfvars 2026-07-26).

## Hard rules (learned the hard way — violating these has cost hours)
1. **Back up before editing:** `cp file file.bak` first, always.
2. **No silent failures.** Never swallow exceptions, never fake success. Surface real errors.
   Past bugs: dead `n.ok||n.status` showed green over failed deploys; bare `except:` in
   kubectl calls returned zeros; swallowed 409s meant deploys never rolled pods.
3. **Never run destructive commands** (schema drop, namespace/tenant delete, helm uninstall,
   kubectl delete or terraform apply/destroy on tenant resources) without showing the exact
   command first and getting confirmation. Prefer saved-plan form for terraform
   (`plan -out=tfplan` then `apply tfplan`).
4. **Surgical patches over full-file rewrites.** Match exact strings; if a pattern doesn't
   match, stop and report — don't write.
5. **systemd units don't inherit the shell environment.** Env vars (KUBECONFIG, PATH) must be
   declared in the unit file. Backend needs Environment=KUBECONFIG=/home/orcab/.kube/config
   and PATH including /usr/local/bin.
6. **Every change ends with a verification command** proving it works from the terminal.
7. **Restart services after changes:** backend/systemd → `sudo systemctl restart nexus-backend`;
   frontend JSX → rebuild then `sudo systemctl restart nexus-frontend`.
8. **ConfigMaps: 1MiB limit, mount read-only.** Can't hold large files or accept writes.

## Known gotchas
- HPA reverts imperative `kubectl scale`; change minReplicas or deployment spec instead.
- Terraform-managed replicas conflict with HPA — use lifecycle ignore_changes on replicas.
- nginx:alpine crashes under non-root; use nginxinc/nginx-unprivileged:alpine if needed.
- Redeploying a tenant must roll pods (site-hash annotation on pod template) or new HTML
  won't take effect.
- Bracketed-paste can mangle terminal input; prefer writing files over pasting long commands.

## Dual-path problem (architectural — decided: patch both for now, converge on Terraform later)
There are TWO independent definitions of "what a tenant is": k8s_provisioner.py (Django) and
terraform/main.tf. They have diverged. Long-term plan is to converge on Terraform as the
single source of truth (matches README's GitOps/IaC story), but that requires careful
tenant-by-tenant `terraform import` of live state and is deferred to its own dedicated phase.
For now: keep both, patch to parity when needed. Any manual kubectl delete can re-drift
Terraform state — reconcile when it happens.

## Known issues — scheduled work (do NOT fix mid-sprint; slotted into phases)
- **Secrets in plaintext:** DB creds in env/config. → Phase 2.
- **Django SECRET_KEY was committed to git history** (private repo); moved to env var,
  rotation pending in Secrets phase — rotation will invalidate all sessions/JWTs.
  Detail: the key was hardcoded in settings.py:14 and pushed in commit a4580fb (Phase 1),
  so it is still readable in history. It now reads `os.getenv('DJANGO_SECRET_KEY')` from
  the gitignored backend/.env, same value, so nothing was signed out. NOTE: .env also holds
  an unrelated older `SECRET_KEY` with a DIFFERENT value — do not switch settings.py to that
  name, it would silently rotate the key. SIMPLE_JWT sets no SIGNING_KEY, so this key signs
  every tenant's access/refresh tokens. → rotate in Secrets phase.
- **ALLOWED_HOSTS contains a `'*'` wildcard** (settings.py, committed in 4c32d93). This
  disables Django's host-header validation entirely, which opens the door to host-header
  poisoning — cache poisoning and password-reset links pointing at an attacker's domain.
  Currently masked by the platform being reachable only via Traefik/Cloudflare Tunnel, but
  it is not a real control. Tighten to explicit hosts (nexus.local, .nexus.local,
  .orcanexus.online, 192.168.31.100, localhost, 127.0.0.1) → before/during Secrets phase.
- **backend/verify_secretkey.sh** — kept, and its section-2 bug is fixed. It used
  `curl -o` into /tmp; when that path was unwritable curl aborted with a write error and
  reported HTTP 000, which read as "service down" while the service was healthy. Now
  captures responses in-memory, no temp files. Reusable in the Secrets phase to prove a
  key rotation did (or did not) invalidate sessions. Low priority.
- **nexus-ops/fix-ip.sh reverts the ALLOWED_HOSTS fix.** Its section-2 Python block does a
  full-line `re.sub` on ALLOWED_HOSTS and writes a literal ending in `'*'` — it is not an
  append. So once ALLOWED_HOSTS is tightened, the next run of fix-ip.sh (i.e. the next
  network change) silently puts the wildcard back, and prints "ALLOWED_HOSTS updated" as
  if it succeeded. Patch fix-ip.sh in the SAME change that tightens settings.py, not after.
  Committed as-is in 5ed72ac (honest current state). → Phase 2, with ALLOWED_HOSTS.
- **docker-compose POSTGRES_PASSWORD in plaintext** — `infra/compose/docker-compose.yml`
  carries `POSTGRES_PASSWORD: changeme_dev_only` in the clear. Committed as-is in d9b0a44.
  Rotate into a k8s Secret / env indirection with the other creds. → Phase 2.
- **ssmrv serves stock nginx** — no tenant content was ever deployed to it, so the
  reachable site is the default nginx welcome page. Cosmetic only; isolation and routing
  are correct. Low priority.

## Build plan (phases — do in order, verify each before next)
1. Observability — Prometheus + Grafana, per-tenant dashboards. (DONE — see Recently completed)
2. Secrets management — move plaintext creds to k8s Secrets.
3. Scale-to-zero + cost accounting (AWS-equivalent-cost dashboard).
4. Backups & restore — scheduled per-tenant schema dumps + one-click restore.
5. File/media storage — writable per-tenant volume (also solves large media like videos).
6. Isolation + CI/CD security gates — NetworkPolicy+quotas for all tenants (canary on demo2
   first), verify SAST/SCA/IaC scanning fail builds on findings.
   Scope: IN PROGRESS — see "Isolation phase" below for exact state. ssmrv is done, proven
   and Terraform-managed; demo2 has a verified NetworkPolicy but imperative-only and no
   quota; the remaining 5 tenants (tilak, chaitanya, umbrella, testing, jb) have NEITHER — any
   one can starve the node, cross-tenant traffic isn't blocked. This is rollout work, not
   an open question: copy the proven ssmrv spec from main.tf, which already carries the
   Traefik exception.
   The CI/CD half now exists (Checkov + Trivy gates, committed 9e0b26e) but has NOT yet
   been proven to fail a build on a real finding — that verification is still owed.
   RISK — Traefik selector stability: the NetworkPolicy Traefik exception matches label
   `app.kubernetes.io/name=traefik`, which is Helm-assigned (chart traefik-40.1.3). A Helm
   upgrade that relabels Traefik would silently 502 every tenant carrying this policy —
   silently, because the policy stays valid and the pods stay healthy; only the match
   stops matching. Consider a more stable selector during the Phase 6 rollout, and re-run
   the reachability probe after any Traefik chart upgrade.
7. Front-end polish to production/premium tier.
(Deferred, own phase: converge dual provisioning path onto Terraform.)

## Verification standard
A capability counts only if it can be proven from a terminal. After each change, provide the
exact command that confirms it works (kubectl get, curl, psql \dn, etc.). A phase is done when
verified, not when it looks done.

## Isolation phase — IN PROGRESS
Rolling NetworkPolicy + ResourceQuota to every tenant. Exact state as of 2026-08-02:

| tenant     | NetworkPolicy | ResourceQuota | codified in Terraform |
|------------|---------------|---------------|-----------------------|
| ssmrv      | yes, proven   | yes           | yes                   |
| demo2      | yes, proven   | yes, proven   | yes                   |
| tilak      | no            | no            | no                    |
| chaitanya  | no            | no            | no                    |
| umbrella   | no            | no            | no                    |
| testing    | no            | no            | no                    |
| jb         | no            | no            | no                    |

**demo2 (canary) — DONE 2026-08-02.** Both controls are live, codified and proven.
`demo2-quota` was created by Terraform; `demo2-deny-cross-tenant` was imported so state
matches the live object (the apply only relabelled it to `provisioned-by=gitops` and
normalised an empty `pod_selector` — both ingress rules were untouched, so the verified
behaviour never changed). Declared in main.tf section 9 via `var.isolation_only_tenants`,
which codifies ONLY the netpol+quota and deliberately does not claim the Django-owned
workload.
  Verified by:
    kubectl get resourcequota -n tenant-demo2   -> demo2-quota, pods 2/15, cpu 100m/500m
    curl -H "Host: demo2.orcanexus.online" http://10.43.240.242/   -> HTTP 200
    probe from tenant-tilak -> http://10.43.65.54/                 -> HTTP 000 (denied)

  Sizing note: at HPA max (10 pods) the quota's requests.cpu (500m) and requests.memory
  (640Mi) are consumed EXACTLY, with zero headroom. The `pods = max+5` slack is real but
  the CPU/memory ceilings bind first, so a rolling update while pinned at max replicas
  would be blocked. Not hit in practice (demo2 sits at 2), and it matches ssmrv's proven
  sizing, so it was kept for consistency — revisit if any tenant actually runs near max.

NEXT, in order: (1) resolve ssmrv's stuck rollout — see below, (2) roll netpol+quota to
the remaining 5 tenants (tilak, chaitanya, umbrella, testing, jb), canarying one at a
time and re-running both probes per tenant.

### ssmrv stuck rollout (open, 2026-08-02 — do not touch without confirmation)
`kubernetes_deployment.tenant_app["ssmrv"]` is Terraform-managed and its current pod spec
has TWO containers (`ssmrv-app` + `app`). The new ReplicaSet `ssmrv-app-576b6bbdd` cannot
come up (1/2, CrashLoopBackOff, 25+ restarts, ~3d). The rollout is wedged, which is why
the OLD ReplicaSet `ssmrv-app-58c79f7656` still holds the two healthy 1/1 pods actually
serving the site. ssmrv is reachable ONLY because that stale ReplicaSet survives — the
deployment's declared spec cannot currently produce a working pod.

Verification probes (per tenant, both must pass):
    curl -H "Host: <t>.orcanexus.online" http://10.43.240.242/            -> expect 200
    kubectl run probe -n tenant-<other> --image=curlimages/curl --rm -it -- \
      curl -m 6 http://<t-svc-ip>/                                        -> expect 000

## Recently completed
- **Phase 1 Observability — DONE.** kube-prometheus-stack running in the `monitoring` ns:
  Prometheus, Grafana, Alertmanager, kube-state-metrics, node-exporter, operator — all
  pods Running. Per-tenant Grafana dashboard landed in 4c32d93. metrics-server still
  working alongside it (HPAs depend on it).
  Verified by: `kubectl get pods -n monitoring` -> 6 pods, all Running.
- **ssmrv is now both reachable AND isolated** — the two used to be in conflict. It gained an
  Ingress + TLS Certificate (it had Deployment + Service only, predating ingress wiring), and
  its deny-by-default NetworkPolicy gained a Traefik exception. The exception puts
  `namespace_selector` (kube-system) and `pod_selector` (app.kubernetes.io/name=traefik) in
  ONE `from{}` block so they AND together — only Traefik is admitted, cross-tenant deny stays
  intact. Two `from{}` entries would OR and open all of kube-system. Committed in 4d5b08c;
  git now matches the live cluster for these resources.
  Verified by probe:
    curl -H "Host: ssmrv.orcanexus.online" http://10.43.240.242/          -> HTTP 200
    kubectl run probe -n tenant-demo2 --image=curlimages/curl -- \
      curl -m 6 http://<ssmrv-svc-ip>/                                    -> HTTP 000 (denied)
- Terraform state reconciled: removed 6 phantom `stark` resources; state now matches cluster
  (only ssmrv's 6 resources Terraform-managed). Backups: nexus.tfstate.bak-*, terraform.tfvars.bak.

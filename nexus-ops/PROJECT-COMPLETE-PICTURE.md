# NEXUS — THE COMPLETE PICTURE

**Compiled 2026-08-06 from:** `CLAUDE.md` (2,323 lines, last written 2026-08-05 14:05),
the full git log (48 commits, 2026-07-12 → 2026-08-05, plus 4 merged branches),
`README.md`, `nexus-ops/SSMRV-WORKLOAD-HANDOFF.md` (755 lines),
`nexus-ops/DEMO-DAY-CARD.md`, `nexus-ops/NEXUS-DEMO-RUNBOOK.md`,
`nexus-ops/GDRIVE-SETUP.md`, `.github/workflows/infrastructure.yml`,
and a live read of the cluster, Terraform state and systemd units at 2026-08-06 02:1xZ.

---

## ⚠ READ THIS FIRST — CLAUDE.md IS STALE IN ONE MAJOR RESPECT

**`CLAUDE.md` describes an eight-tenant platform. There is one tenant left.**

`CLAUDE.md` was last written at **2026-08-05 14:05**. The teardown commit `6d8e2d5` landed
at **14:30** and did not touch `CLAUDE.md`. Every "eight tenants" / "8/8" / "the seven" /
"five on HOLD" statement in that file is therefore describing a platform that no longer
exists. Verified live for this document:

```
kubectl get ns              -> tenant-tilak is the ONLY tenant namespace
terraform state list        -> 2 resources, both tilak (serial 64)
grep REAL_TENANTS views.py  -> REAL_TENANTS = ['tilak']
nexus-ops/drift-state.json  -> verdict CLEAN, all four sets == ['tilak']
```

Four other things landed in git and are **not** reflected in `CLAUDE.md`. They are recorded
in this document and flagged in §5 and §6:

| commit | date | what | recorded in |
|---|---|---|---|
| `6d8e2d5` | 08-05 14:30 | teardown of seven tenants | nowhere but the commit message |
| `76838e2` | 08-05 06:46 | CI **gate 2b** — scans the Django-emitted spec | workflow header only |
| `2573246` | 08-05 11:40 | detached Service rollout + standalone guard | SSMRV-WORKLOAD-HANDOFF.md |
| `a854b54` | 08-05 11:49 | tests proving the guard *refuses* | SSMRV-WORKLOAD-HANDOFF.md |

And one thing is recorded **nowhere at all**, found by reading the live object while
compiling this file — see §5, "tilak's container declares two ports".

---

## 1. WHAT NEXUS IS

NEXUS is a self-hosted, multi-tenant cloud platform — "the AWS experience on your own
hardware" — running on a **single Dell Latitude 3490 laptop** under Ubuntu 26.04 and k3s.
A customer (the pitch target is colleges) signs up through a web dashboard and, in one
request, gets genuinely isolated infrastructure: a dedicated PostgreSQL schema, a Kubernetes
namespace, a Deployment, a Service, a HorizontalPodAutoscaler, an Ingress and a TLS
certificate, reachable within seconds at `{tenant}.orcanexus.online`. Around that core sit
the things that make it a platform rather than a script — Prometheus/Grafana observability,
NetworkPolicy + ResourceQuota isolation between tenants, a Terraform/GitOps control plane
with CI security gates that block insecure infrastructure before it exists, timed off-box
backups with a proven restore, a Terraform-vs-reality drift detector, an AWS-equivalent cost
dashboard, and a fail2ban-backed security/SOC page. It is simultaneously a final-year BCA
project and a real product being pitched, and its single governing rule is the founding
principle: **every capability must be backed by real infrastructure; nothing is simulated,
and anything synthetic is labelled as such in the UI.** That principle is enforced in
practice by a verification standard — a capability counts only when it can be proven from a
terminal — and by a body of hard-won operational rules (§4) that exist because green
dashboards over broken systems have cost this project hours more than once.

---

## 2. FULL ARCHITECTURE — EVERY LAYER AND THE PROBLEM IT SOLVES

### 2.1 Compute / hardware

| piece | what it is | problem it solves / notes |
|---|---|---|
| **The node** | Dell Latitude 3490 laptop, 4 vCPU, Ubuntu 26.04 LTS, kernel 7.0.0-28 | The entire platform. `systemd-detect-virt` = `none`, chassis type 10 — bare metal, not a VM |
| **Power model** | Power-keyed off by hand ~daily; 10/14 boots ended `Power key pressed short`, 4 `Lid closed` | **Every reboot is a full platform outage.** Measured availability **53.6% over 22 days** (29 reboots, 247h down, 9.9h mean uptime/boot) |
| **Battery** | 84% design health, was observed at 0% charge while `status=Charging` | Not a UPS. An AC blip at that moment would have killed the node instantly |

This is a *hardware-reliability fact about the pilot*, not a bug to fix in code. It shapes
almost every design decision below — `Persistent=true` on timers, `/tmp` being unusable for
evidence, staged fixes that apply on next boot rather than live.

### 2.2 Orchestration

- **k3s v1.36.2+k3s1**, single node, control-plane role, containerd 2.3.2-k3s2.
  Chosen over full Kubernetes because it is a single binary with a bundled datastore,
  ingress controller and CNI — the whole control plane fits on one laptop with room left
  for tenants.
- **Datastore:** embedded SQLite at `/var/lib/rancher/k3s/server/db` (root-owned).
- **CNI / network policy:** flannel + **kube-router v2.6.3-k3s1** enforces NetworkPolicy by
  programming iptables. This component is the subject of the platform's single largest
  unsolved problem (§5.1).
- **Pod CIDR** `10.42.0.0/24`, single-stack IPv4. `kubectl` at `/usr/local/bin/kubectl`,
  kubeconfig `/home/orcab/.kube/config`. Helm installed.
- **metrics-server** — supplies the CPU metrics the HPAs consume. Runs alongside
  kube-prometheus-stack; both are needed, they serve different consumers.

### 2.3 Backend

- **Django + DRF + Channels (ASGI)**, served by **uvicorn** under systemd unit
  `nexus-backend` on `:8000`. `~/nexus/backend`, venv at `backend/venv`.
- **Runs WITHOUT `--reload`.** Every Python edit needs `sudo systemctl restart
  nexus-backend`, run by a human. This was documented wrongly once ("uvicorn is running with
  reload") and the correction is load-bearing — see §4.
- **Apps:** `tenants/`, `infra/`, `accounts/`, `containers/`, `security/`.
- **Multi-tenancy: django-tenants, schema-per-tenant.** `TenantMainMiddleware` runs first in
  `MIDDLEWARE` and resolves the tenant from the Host header.
- **`infra/` endpoints:** `metrics`, `tenants`, `nodes`, `cost`, `drift`, plus action
  endpoints `kill-pod`, `scale`, `reset-scale`, `surge`, `drain`, `cordon`.
- **Auth:** SimpleJWT. `SIMPLE_JWT` sets no `SIGNING_KEY`, so `DJANGO_SECRET_KEY` signs every
  tenant's access and refresh tokens. `SESSION_ENGINE = backends.db`, so Django admin
  sessions survive a key rotation while JWTs do not.
- **Config:** `backend/.env` (gitignored, mode 600), loaded by `load_dotenv()` at
  `settings.py:8`; `WorkingDirectory=/home/orcab/nexus/backend` in the unit is what makes
  that resolve. The unit declares **no** `EnvironmentFile`.

### 2.4 Provisioning — TWO independent paths (the architectural fault line)

| | **Django path** | **Terraform path** |
|---|---|---|
| file | `backend/tenants/k8s_provisioner.py` | `terraform/main.tf` |
| trigger | `POST /api/tenants/` from the UI — "instant deploy" | a human running `terraform apply` on the node |
| owns | namespace, ConfigMap, Deployment, Service, HPA, Ingress, Certificate, **and since 1cd1070 NetworkPolicy + ResourceQuota** | whatever is declared in `var.tenants` / `var.isolation_only_tenants` |
| today | provisions everything for UI-created tenants | **`var.tenants` is EMPTY**; `var.isolation_only_tenants` holds `tilak` only (netpol + quota) |

These are two independent definitions of "what a tenant is" and they have diverged. This is
the **dual-path problem** (§4.2) and it has its own deferred convergence phase.

### 2.5 Frontend

- **Next.js 14**, production build (not dev server), systemd unit `nexus-frontend` on
  `:3000`. `~/nexus/nexus-frontend`.
- **11 routes:** `/` (cinematic intro), `/login`, `/tenants` (02), `/infrastructure` (03),
  `/containers` (04), `/security` (05), `/nodes` (06), `/cost` (07), `/drift` (08),
  `/orca`, `/my-site`.
- Key files: `app/*/page.jsx`, `lib/api.js`, `lib/auth.js`, `components/Nav.jsx`.
- **Rebuild required after any JSX change**: `npm run build` then restart the unit.
- `lib/api.js:20` converts any 401 into `logout()` — so a backend key rotation bounces every
  user to the login page.
- Page functions worth naming, from the demo runbook: **Infrastructure** streams real pods as
  orbs every 3s and supports assign / surge / kill-pod (self-heal); **Containers** is a
  read-only shell running real `docker ps` / `kubectl`; **Security** shows a live threat feed
  and a real fail2ban ban firing against an external attacker; **Nodes** does real
  cordon/uncordon/drain; **Orca** is an AI assistant layer that answers questions about the
  platform out loud.

### 2.6 Networking, DNS and TLS

| layer | piece | what it does |
|---|---|---|
| ingress controller | **Traefik** (k3s-bundled, chart traefik-40.1.3), clusterIP `10.43.240.242` | Routes `{tenant}.orcanexus.online` to the right tenant Service. Default IngressClass (`is-default-class: true`), so Django's class-less Ingress is mutated to `traefik` by admission |
| public edge | **Cloudflare Tunnel** — systemd unit `cloudflared`, `/etc/cloudflared/config.yml`, wildcard `*.orcanexus.online` | Puts a laptop behind a residential connection on the public internet with no port-forwarding and no static IP. Terminates public TLS |
| in-cluster TLS | **cert-manager** + `nexus-selfsigned-issuer` | Per-tenant `Certificate` for `{tenant}.nexus.local`. The *public* host is Cloudflare-terminated and needs no in-cluster cert |
| local DNS | dnsmasq (`*.nexus.local`) | Fixed permanently in commit `538c1ee` |
| host networking | NetworkManager owns `wlp2s0`, static `192.168.31.100/24` | Was a two-daemon fight until 2026-08-05 — see §4.9 |

**Traefik's `restartCount` is boot-correlated and means nothing.** It climbs ~1 per node
boot forever because the pod is never rescheduled. `exitCode 255` + `reason: Unknown` is the
signature of a container killed when containerd went away at shutdown — not a crash (app
exit code), not a clean stop (143), not an OOM (`OOMKilled`). Judge Traefik by container log
+ `/ping` + a reachability probe, never by restart count.

### 2.7 Data

- **PostgreSQL 16** — a **Docker container** (`nexus_postgres`, from
  `infra/compose/docker-compose.yml`), **not in k3s and not on the host**. Published on
  `0.0.0.0:5432`. Creds from the gitignored `backend/.env`.
- **Redis** (`nexus_redis`) from the same compose file. The compose file also defines a
  `backend` service which is **not running** — the backend is the systemd unit.
- **Nothing in this platform's data path runs inside Kubernetes except the tenant workloads
  themselves.** This single fact is why Phase 2 shipped without k8s Secrets (§4.4).
- **Postgres is the source of truth for tenant site content.** `Tenant.site_html` is a
  TextField; the `<t>-site` ConfigMap is *derived* from it. Proven by md5 across all 8
  tenants: ConfigMap content == `md5(site_html)`, 8/8 exactly. This is why Phase 4 backs up
  one database and nothing else — including tilak's 564,743-character game, which exists in
  **no git repo**.
- **Tenant workloads have NO PersistentVolumes.** The only PV in the cluster is Prometheus's
  5Gi. Every tenant volume is a ConfigMap, plus the hardening's two `emptyDir`s. If Phase 5
  ever gives a tenant a writable volume, this assumption dies and backup scope must be
  revisited in the same change.

### 2.8 Infrastructure as Code

- **Terraform v1.15.8** (workflow pins `TF_VERSION: '1.9.5'` for CI), `backend "local"`,
  state at `terraform/nexus.tfstate` (gitignored, backed up).
- `main.tf` sections: namespace, quota, netpol, Deployment, Service, HPA, Ingress,
  Certificate (§4-8, keyed on `var.tenants`), and **section 9** — the isolation-only path
  keyed on `var.isolation_only_tenants`.
- `lifecycle { ignore_changes = [spec[0].replicas] }` on the Deployment: the HPA owns the
  replica count at runtime. Terraform declares the *shape*, the HPA manages the *count*.
- **`kubernetes_manifest` cannot be `terraform import`ed**, and the per-tenant Certificate is
  a `kubernetes_manifest` (`main.tf:388`). This is a hard blocker on full convergence and a
  one-way door.
- Every managed resource carries `app.kubernetes.io/managed-by=terraform`.

### 2.9 CI/CD

`.github/workflows/infrastructure.yml`. Triggers on `terraform/**`,
`backend/tenants/k8s_provisioner.py`, `nexus-ops/render-tenant-spec.py`, and the workflow
itself. Least-privilege `permissions:`. `concurrency` never cancels a run that might be
mid-apply.

| gate | what | blocking? |
|---|---|---|
| 1 — validate | `terraform fmt` + `validate` | yes |
| 2 — security_scan | **Checkov 3.3.8** `--framework terraform` + **Trivy** config & image, `soft_fail: false` | yes |
| **2b — security_scan_k8s** | Renders the **Django provisioner's** spec via `nexus-ops/render-tenant-spec.py` and Checkov-scans it `--framework kubernetes`, plus 8 hand-written hardening assertions with a control | **ADVISORY ONLY** — fails the run but is not a required check |
| 3 — plan | `terraform plan`, posted to the PR | gated OFF |
| 4 — apply | `terraform apply` on merge | gated OFF |

Gates 3 and 4 sit behind repo variable `GITOPS_CLUSTER_ACCESS` — deliberately off, three
real prerequisites missing (§5.7).

Gate 2b (commit `76838e2`, 2026-08-05) exists because gate 2 scans `terraform/`, which
described *ssmrv's* workload and no other tenant's — the other seven came from the Django
provisioner, whose spec **had never been scanned by anything**, and editing that file fired
no CI at all. Verified in both directions before commit: 90 passed/0 failed on the real
spec; 84 passed/6 failed on a weakened copy; assertions 8/8 with control, and 7 FAIL on the
weakened spec.

### 2.10 Monitoring

- **kube-prometheus-stack** in the `monitoring` namespace: Prometheus, Grafana, Alertmanager,
  kube-state-metrics, node-exporter, operator — 6 pods, all Running (verified 2026-08-06).
- **Retention is 1 week** (`storage.tsdb.retention.time: 1w`). No query can produce a monthly
  aggregate, and the ~daily reboots gap every longer window.
- **Traefik metrics via a PodMonitor, not a ServiceMonitor** — and that is not a style
  choice. The kube-system `traefik` Service exposes only `web`(80) and `websecure`(443); the
  metrics entrypoint `:9100` is declared on the **pod** and on no Service, so a
  ServiceMonitor would be created successfully and silently never scrape.
- **The `release: kube-prometheus-stack` label on the PodMonitor is load-bearing** — the
  Prometheus CR's `podMonitorSelector` matches on it. Without it the object exists and is
  never scraped.
- Per-tenant Grafana dashboard: `monitoring/nexus-tenants-dashboard.yaml` / `.json`.
- **Prove a scrape with target health, never with object existence.**

### 2.11 Backup

- `nexus-ops/backup-nexus.sh` on `nexus-backup.timer` (`Persistent=true`).
- **Four files per run:** `pg_dump -Fc` of `nexus_core`, `backend/.env`,
  `infra/compose/.env`, and `nexus.tfstate`.
- Off-box to **Google Drive** via rclone remote **`gdrive2`** (dedicated OAuth client_id,
  `scope=drive.file`). ~804 KB/run, 14-day retention.
- `EXPECT_FILES` gate; state file asserted to parse as JSON **and** hold >0 resources.
- An unusable off-box target is **FATAL** — the three prerequisites are checked one at a time
  so the FATAL line names *which*. `ALLOW_LOCAL_ONLY=1` restores the skip as an opt-in.
- `nexus-backup-failure.service` fires via `OnFailure=` — **proven to fire**, twice.
- Restore proven by an actual test restore (`nexus-ops/verify-restore.py`).

### 2.12 Operational tooling (`nexus-ops/`)

| script | purpose |
|---|---|
| `probe-isolation.sh` | No sudo. The **only** signal that can see the isolation failure. Exit 0 enforced / 2 inconclusive / 3 not enforced. Run after every boot |
| `capture-netpol-state.sh` | Needs sudo. Dumps iptables raw + stripped, lists ipsets, prints six discriminating counters → `PRESENT`/`ORPHANED`/`MIXED` |
| `backup-nexus.sh` | The backup runner |
| `test-backup-onfailure.sh` | Forces a real backup failure via a systemd drop-in to prove `OnFailure=` wiring. Never starts the handler itself |
| `verify-restore.py` | Restore verification |
| `test-drift-failmodes.py` | 24/24 — proves the no-apply guarantee |
| `test-provisioner-spec.py` | 60/60 — provisioner emits the hardened spec, verified with no cluster |
| `test-rollout-command.py` | 24/24 — detached rollout command + standalone guard, no cluster contact |
| `render-tenant-spec.py` | Renders the Django spec for CI gate 2b |
| `render-tenant-manifests.py` | Earlier renderer |
| `fix-ip.sh` | Re-points the platform at a new IP after a network change |
| `start-nexus.sh` / `stop-nexus.sh` / `reset-demo.sh` | Demo-day lifecycle |
| `nexus-drift.{service,timer}`, `nexus-drift-failure.service` | Drift detector units |
| `nexus-backup.{service,timer}`, `nexus-backup-failure.service` | Backup units |

### 2.13 Security (the SOC layer)

`backend/security/`, `security/honeypot.py`, `security/simulate_attack.sh`, frontend
`/security`. A real **fail2ban** jail (`nexus-honeypot`) watching a honeypot on port 2222.
The demo attacks it from an iPhone over the same network and the real ban is rendered live.
**fail2ban ignores localhost**, which is why the attack must come from a separate device —
itself an honest answer rather than a limitation to hide.

---

## 3. EVERY PHASE — STATUS AND COVERAGE

**There have been TWO phase-numbering schemes.** The original one is visible only in the
July git history; the current one is the build plan in `CLAUDE.md`. They do not correspond.

### 3.A The ORIGINAL scheme (2026-07-12, one day, all closed)

| phase | commit | what it delivered |
|---|---|---|
| **1** | `a4580fb` 11:54 | Multi-tenant Django backend — provisioning API, per-tenant auth, infra stub |
| **2** | `adda198` 12:35 | Containerization — Dockerfiles, docker-compose stack, `.dockerignore`, dev seed command |
| **3.3** | `c96ff65` 12:53 | Kubernetes provisioning — `Tenant.save()` creates a real namespace, Deployment, Service |
| **3.4** | `f63a784` 13:00 | HPA wired into provisioning — every tenant auto-scales 2–10 pods on CPU |
| **3.5** | `71ab00f` 13:11 | Liveness/readiness probes — self-healing confirmed for both crashed **and hung** processes |
| **4** | `538c1ee` 14:16 | Ingress routing — subdomain-per-tenant end to end; dnsmasq DNS fixed permanently |
| **4.3** | `beba5df` 14:46 | cert-manager + self-signed TLS — every tenant gets HTTPS automatically |
| **5** | `4c32d93` 07-26 | Terraform state reconcile, per-tenant Grafana dashboard, SECRET_KEY moved to env |

Phases 3.1, 3.2, 4.1 and 4.2 have **no commits and no written record**. Whether they existed
as planned-but-unnumbered steps or the numbering simply jumped is **not written down
anywhere** — I am not going to guess.

### 3.B The CURRENT build plan (7 phases + 1 deferred)

---

#### **Phase 1 — Observability. CLOSED.**

**For:** Prometheus + Grafana with per-tenant dashboards, so platform state is measured
rather than asserted.

**Status: CLOSED.** kube-prometheus-stack running in `monitoring` — Prometheus, Grafana,
Alertmanager, kube-state-metrics, node-exporter, operator. Per-tenant Grafana dashboard in
`4c32d93` (2026-07-26). metrics-server kept alongside (the HPAs depend on it).

**Verified:** `kubectl get pods -n monitoring` → 6 pods, all Running. Re-verified live
2026-08-06: still 6/6 Running.

---

#### **Phase 2 — Secrets management. CLOSED 2026-08-02, all three steps, verified live.**

**For:** getting plaintext credentials out of git.

| step | what | proof |
|---|---|---|
| 1 | **`DJANGO_SECRET_KEY` rotated** — 66→64 chars, sha256[:12] `0a19e034c85e` → `93f76964efac`. Every JWT invalidated | A token minted with the OLD key **before** the restart returned **401 `token_not_valid`** after it. That rejection is the proof; a fresh login and `/whoami` 200 confirm the new key works |
| 2 | **ALLOWED_HOSTS tightened** — six explicit entries, no `'*'`; `fix-ip.sh` patched so it can never put the wildcard back | Four checks against the RUNNING service, incl. a real throwaway tenant `hosttest` created and torn down under the new config |
| 3 | **DB password rotated** off `changeme_dev_only`; plaintext removed from **both** compose files | Old password **REJECTED**, new **ACCEPTED**, bogus **REJECTED** (control) — all from the host over the published port |

**Key detail on step 1:** generated with `secrets.token_urlsafe(48)`, **not** Django's
`get_random_secret_key()`, whose charset includes `#` — python-dotenv reads that as a comment
and truncates. Use `token_urlsafe` for any future rotation.

**Deliberate scope decision — NO k8s Secrets.** See §4.4. Do not "fix" this.

**Honest note on how step 3 went:** the restart step failed. `sudo systemctl restart
nexus-backend` cannot authenticate non-interactively from the agent shell, so `ALTER ROLE`
landed while the old uvicorn process still held the old password in `os.environ` — **the API
returned 500 for ~4 minutes** until a human ran the restart. All 8 tenant sites stayed 200
throughout (they never touch Django). `systemctl is-active` said `active` the whole time —
it is **not** a health signal here.

---

#### **Phase 3 — Scale-to-zero + cost accounting. SPLIT. Cost half CLOSED, scale-to-zero half PAUSED.**

**Deliberately NOT marked closed** — calling a parked half "done" would be the same
green-over-nothing failure as hard rule #2.

**Half 1 — Metrics pipeline: LIVE AND PROVEN.**
Traefik PodMonitor scraping. Before: 0 metric names containing "traefik" (of 2311). After:
16 (of 2327). Target `podMonitor/monitoring/traefik/0` → `http://10.42.0.30:9100/metrics`,
health UP, `lastError: ""`. **Proven by counter movement, not object existence:** 5 requests
fired at tilak and 3 at jb moved the counters **+5 and +3 exactly** while the other six
tenants stayed put.

**Half 2 — Cost accounting: BUILT AND LIVE at `/cost`** (commit `84eb3e5`, 2026-08-03).
One Django endpoint, one page, one committed price file. **No new components.**

Headline is a **range, never a single number: $51.75 – $259.86/month** — a 5.0x spread
driven entirely by one modelling choice.

| model | shape | priced from | total/mo |
|---|---|---|---|
| A | 8 × t4g.nano, no Kubernetes | measured actual | $51.75 |
| C | 1 × t4g.large + EKS | measured actual | $141.10 |
| B-arm | Fargate at declared requests | reservation | $193.22 |
| B-x86 | Fargate at declared requests | reservation | $259.86 |

Shared lines: RDS $17.95, ALB $17.45, EKS $73.00 (its own line, never folded into compute).

**All thirteen honesty checkpoints H1–H13 are implemented AND RENDERED**, not narrated in
prose. The ones with teeth:

- **H1** — every model card states its side as a chip ("priced at measured actual" /
  "priced at reservation"). No total renders without one.
- **H2** — memory and CPU over-reservation always appear together, memory first. **The CPU
  ratio is NOT hardcoded and must not be** — it is live and unstable (305–323× within one
  hour) because idle CPU is ~2.6 millicores and the denominator is noise. Memory holds at
  11.4×.
- **H3** — at HPA max, 8 tenants declared 4.0 cores against a 4.0-core node = **100%**. The
  projection panel **refuses** to project past 8 tenants rather than quoting a number this
  hardware cannot deliver.
- **H4** — both AWS free-tier cases side by side (legacy 12-month; credit-based $100+$100
  over 6 months). Silently picking the flattering one is exactly the failure this project
  exists to prevent.
- **H5** — NEXUS inputs are DECLARED, not measured, and labelled so, with arithmetic inline
  (₹15,000/24 = ₹625/mo hardware; 25 W × 24 h × 30 d = 18 kWh × ₹6–8 = ₹108–144). **One
  assumption was required: 25 W draw.** Nothing on this node reports wattage. Flagged.
- **H8** — measured availability **on the dashboard**: 53.6% over 22 days. Three boot records
  carried RTC timestamps predating the previous shutdown; those are clamped, which counts
  their gaps as zero — so **the figure UNDERSTATES downtime**, and the page says so.
- **H13** — tenant aggregation uses an **explicit allowlist**, not a `tenant-` prefix match.
  `coldtest` and `restoretest` were torn down but their Prometheus series outlive the
  namespaces; a prefix match would have inflated the bill by 25%.

**Prices are a COMMITTED SNAPSHOT** (`backend/infra/aws_prices.json`), not a runtime fetch —
a fetch breaks when the node's internet does and serves stale numbers silently. Every entry
carries AWS's own publication date and source URL, rendered on the page.

**Sourcing gotcha worth keeping:** `aws.amazon.com` pricing pages render tables from
JavaScript and scrape to prose **with no numbers**. Use the Price List Bulk API and the JSON
feed the EC2 page itself reads (`b0.p.awsstatic.com`). Both gzipped — `curl --compressed` is
required or `json.load` dies on byte `0x8b`.

Egress is deliberately absent from every total, and the page says so.

**Half 3 — Scale-to-zero: DELIBERATELY PAUSED. Nothing installed.** No KEDA, no controller,
no in-path component. Two evidence-backed reasons:

1. **The economics are net-negative at this scale.** All eight tenants drew ~2.6 millicores
   and ~90 MiB at idle. The whole node costs ₹733–769/month. **Honest scoping note: no formal
   savings calculation was performed** — the decision rests on the magnitude being obviously
   too small, not on a computed break-even.
2. **The per-tenant 503 blind spot** rules out the cheap option (below).

**Measured behaviour of a scaled-to-zero tenant (throwaway tenant, torn down):**

| state | code | body | size | latency |
|---|---|---|---|---|
| 2 replicas (warm) | 200 | tenant HTML | 896 B | 0.0011–0.0017 s |
| **0 replicas** | **503** | `no available server` | **20 B** | 0.0006–0.0008 s |
| host with no Ingress | 404 | `404 page not found` | 19 B | 0.0006 s |

It returns **503 immediately — it does not hang or queue.** A 60s-timeout request came back
in 0.016s. **Discriminate on body size: 20 B = scaled to zero, 19 B = no route at all.**

**Cold start measured at 7.16 s** (scale 0→1 until first 200): pod created +0s, container
started +1s, Ready +7s. **The bottleneck is our own readinessProbe config, not the
container** — `initialDelaySeconds: 2, periodSeconds: 5, failureThreshold: 1` means a miss on
the first probe costs a full 5s. Cheapest available cold-start win, needs no new component.

**DECISIVE FINDING — a cold request is INVISIBLE per-tenant.** Traefik records the 503 only
at entrypoint level (`traefik_entrypoint_*{entrypoint="web"}`), which has **no tenant label**.
`traefik_service_requests_total` never incremented for the 503s, because Traefik never
forwarded. `traefik_router_*` would carry per-router labels but is OFF (0 series;
`--metrics.prometheus.addRoutersLabels` is not in Traefik's args, and adding it means
redeploying Traefik). So that metric is a **good idle signal and useless as a wake signal**.
A polling controller can tell a tenant is idle but cannot tell that a request arrived for a
sleeping one, or which tenant it was. **Do not re-derive this — it was measured.**

**Revisit when tenants carry heavier workloads.** Until then, installing scale-to-zero would
be building machinery to optimise a rounding error.

---

#### **Phase 4 — Backups & restore. CLOSED 2026-08-02, verified.**

**For:** scheduled dumps + one-click restore.

Commits `29e7956`, `293eac1`, plus `nexus.tfstate` added 2026-08-03 in `3fcdab0`.
**Restore was PROVEN by an actual test restore, not asserted** — that is what closes the
phase under the verification standard.

**Off-box target is Google Drive, NOT R2 — a forced change, not a preference.** R2 was
specced and written up first, then abandoned at the credential step: creating an R2 bucket
requires a Cloudflare account with a **payment method**, and none was available. Drive is
free with no card and its 15 GB tier dwarfs the ~10 MB steady state. Nothing in
`backup-nexus.sh` is R2- or S3-specific — retargeting was a remote-name change only.

**Risk retired 2026-08-04:** the shared rclone client_id (which Google is retiring during
2026) was migrated to a dedicated OAuth client_id via remote `gdrive2`. Proven by an
unattended timer run at 08:09:29Z with **zero retirement notices** — visible as an absence in
the journal rather than as a claim, with a control proving the NOTICE grep still fires
against `gdrive:`.

That 08:09 run also **incidentally proved `Persistent=true`**: the node was off 01:01–07:56Z
and missed the 02:00 window entirely; the run fired ~13 min after boot as a catch-up. On a
laptop power-keyed off most days, that setting is the difference between a missed backup and
a late one.

**Three backup gaps deliberately accepted** — see §5.11. **One cleanup step remains** — §6.

---

#### **Phase 5 — File/media storage. NOT STARTED.**

**For:** a writable per-tenant volume, which also solves large media like videos.

**Status: not started.** No design, no scoping, nothing written beyond the one-line plan
entry. It is one of the two candidates named as "NEXT".

**Known coupling:** tenant workloads currently have **no PersistentVolumes** and write no
disk state. The backup scope (one database, nothing else) depends on that. The moment a
tenant gains a writable volume, that assumption dies and **backup scope must be revisited in
the same change.**

---

#### **Phase 6 — Isolation + CI/CD security gates. CLOSED 2026-08-05, both halves.**

**For:** NetworkPolicy + ResourceQuota on every tenant (canary on demo2 first), and verified
SAST/SCA/IaC scanning that actually fails builds.

**Half 1 — CI security gates: PROVEN by a controlled red→green experiment, not asserted.**

| run | ref | Checkov | verdict |
|---|---|---|---|
| 4 | main, clean | 30 passed / 0 failed | **success** |
| 5 | PR #1, privileged container | 27 passed / 3 failed | **failure** at Security Scan |

Run 5 added `privileged = true` + `allow_privilege_escalation = true`. Checkov failed it on
CKV_K8S_16, CKV_K8S_20, CKV_K8S_22; Plan and Apply were skipped. **Validate passed in BOTH
runs**, which is the entire point — the change was valid Terraform, so it was the *security*
gate that stopped it. PR #1 closed, branch deleted, main back to 30/0.

**What had to be fixed to get there** — the pipeline had **never been green**, so the gate's
signal was meaningless and the Apply job had never once executed:
- Four real Checkov findings on `tenant_app["ssmrv"]`: read-only root filesystem (with
  memory-backed emptyDirs at `/tmp` and `/var/cache/nginx` — the only paths
  nginx-unprivileged writes), `imagePullPolicy: Always`, and the image pinned by digest.
- **The digest must be spelled out literally in `terraform.tfvars`**, not left to the
  `optional()` default in `variables.tf` — Checkov cannot resolve a default through a
  `for_each` over a map variable and still sees a blank image. Useful side effect: a tenant
  added without an explicit image now fails the scan.
- **The SARIF upload step had no `continue-on-error`**, so its failure (code scanning needs
  GitHub Advanced Security, which this private repo lacks) aborted the job and **skipped both
  Trivy steps** — a missing licence was silently switching off two real gates.

Reproduce either side locally with the exact CI image, no push needed:
```bash
docker run --rm -v "$PWD:/src" -w /src ghcr.io/bridgecrewio/checkov:3.3.8 \
  -d terraform/ --framework terraform --quiet --compact
docker run --rm -v "$PWD:/src" -w /src aquasec/trivy:latest \
  config terraform/ --severity CRITICAL,HIGH --exit-code 1
```

**Half 2 — Isolation: CLOSED on the acceptance criterion, NOT on an explanation.**

All eight tenants carried NetworkPolicy + ResourceQuota, codified in Terraform, probe-verified
both directions. The acceptance criterion was enforcement across enough boots to distinguish
"fixed" from "got lucky", and that was met by a three-boot series including a deliberate,
capture-gated reboot at 04:03Z on 2026-08-05.

| boot | started | probe | network fix active? | verdict |
|---|---|---|---|---|
| −3 | 02:39:59 | 03:31Z | **NO** — both managers live, `.131`+`.100` | ENFORCED |
| −2 | 03:56:40 | 04:00Z | yes | ENFORCED |
| 0 | 05:49:07 | 05:55Z + re-run | yes | ENFORCED |

**What makes the closure defensible rather than optimistic** is that a **working-state
iptables capture now exists** to diff a future failure against — the one artefact that was
missing. **The mechanism of the 2026-08-04 failure is still unknown** and both leading
candidates have been observed present-while-working. Full detail in §5.1.

**The rollout order** (2026-08-02) was demo2 (canary) → chaitanya → umbrella → testing → jb →
tilak (tilak last: it carries the `/my-site` demo login and the live game), then rahul
retro-fitted the same day, then helpinghearts arriving already-isolated on 08-03. Each was
added to `isolation_only_tenants`, planned to a **saved plan** at exactly `2 to add`, applied,
and both probes re-run before starting the next.

---

#### **Phase 7 — Front-end polish to production/premium tier. NOT STARTED.**

**Status: not started.** But **three honesty fixes landed on the `/tenants` card on
2026-08-04** (commit `3624a7e`) because they were founding-principle violations, not polish:

1. **Status dot was hardcoded.** Literally `<div className="st"><i />Running</div>` — green,
   for every tenant, unconditionally. Django had maintained a real `status` the whole time
   and the page never read it. Now mapped, with **no `|| 'active'` fallback** — a missing
   status renders grey UNKNOWN, never green.
2. **Pod count was fabricated.** `pods: t.pods || 2`, where `pods` is **not in the
   serializer's field list at all** — so every card printed a hardcoded **2** forever. It went
   unnoticed because HPA `minReplicas` is 2 and everything idles at 2, so the fake and the
   truth coincided.
3. **Emoji picker never persisted** — three independent breaks, all of which had to be fixed
   for one round trip: no `logo` argument in `createTenant()`, no column to hold it, and the
   list view hardcoding `e: '🏢'`.

**These were found by asking why tenant icons were different colours — not by any test.** If
Phase 7 is taken up, **audit the other pages for the same pattern first**; nothing guarantees
`/tenants` was the only page asserting state nobody checked.

---

#### **Deferred, own phase — Converge the dual provisioning path onto Terraform.**

**Groundwork landed 2026-08-03:** the drift detector makes the divergence visible and
measurable *before* anything is converged.

**Hard blocker found during scoping:** `kubernetes_manifest` does not support `terraform
import`, and the per-tenant cert is a `kubernetes_manifest` (`main.tf:388`). Convergence is
therefore **not a pure import exercise** and needs that resource restructured.

Backlog if attempted: **~42 imports** (7 tenants × 6 resources), against a clean seam at the
isolation objects and a messy one at the workload (Django patches Deployments operationally,
site ConfigMaps are Django-owned by design, HPA needs `ignore_changes`, Checkov needs a
literal image digest per tenant).

**A partial, opposite-direction migration was designed and half-executed instead** — see
§3.C.

### 3.C The SSMRV WORKLOAD HANDOFF — a sub-project, now STRANDED

`nexus-ops/SSMRV-WORKLOAD-HANDOFF.md`, 755 lines, created 2026-08-04. **Option C** in the
convergence discussion: rather than converging everything onto Terraform, **Django owns the
WORKLOAD for all eight tenants including ssmrv; Terraform owns ISOLATION only.**

**Pod-spec decision: OPTION A — harden Django's provisioner UP to ssmrv's spec.** Option B
(letting ssmrv fall to Django's weaker spec) was rejected as a real security regression on
the one tenant that passed the CI gate, and it would have happened as a *side effect* of a
state migration rather than as a decision.

**Five findings measured before any change:**

1. **Django could not rebuild ssmrv's workload** — it built a weaker, structurally
   incompatible one (container `ssmrv-app` vs `app`, `nginx:alpine` unpinned vs digest-pinned
   nginx-unprivileged, port 80 vs 8080, no securityContext at all, no tmpfs, 128Mi vs 256Mi).
   **The container-name mismatch was the live trap:** a strategic-merge patch merges
   `containers` on `name`, so patching `ssmrv-app` into a Deployment whose container is `app`
   **adds a second container**, which inherits `runAsUser` and CrashLoopBackOffs. That is
   exactly the 2026-07-30..08-02 wedge.
2. **The CI security gate breaks — both ways. Measured, not predicted.** ssmrv moved to
   isolation-only with sections 4–8 left in `main.tf` → 28 passed / **2 FAILED** (blank image,
   CI red, merge blocked). Sections 4–8 **deleted** → **no checks at all**, exit 0. Not "28
   passed" — Checkov emits **no results section whatsoever**. The gate proven with a real
   red→green cycle would pass over **nothing, forever, and nothing would say so.** That is why
   Step 3 was a **prerequisite**, not a follow-up.
3. **An empty `var.tenants` plans to DESTROY `tenant-ssmrv`** — `kubernetes_namespace.tenant`
   is `for_each = var.tenants`, and namespace deletion cascades to the entire tenant.
4. **The certificate is a ONE-WAY DOOR** — `kubernetes_manifest` cannot be imported, so
   rollback is **not symmetric**.
5. **Hardening the provisioner naively breaks the other seven** — if it emits
   `containerPort: 8080` while their Services still target 80, and
   `create_namespaced_service` is a **409 no-op**, Django would never fix them. Each would
   break at its **next redeploy**, not at deploy time — the hardest kind of breakage to
   attribute.

**Two things came out clean:** IngressClass (traefik is default, Django's class-less Ingress
is mutated by admission — verified on four tenants) and the drift detector (needs no change).

| step | what | status |
|---|---|---|
| **0** | Backups + baseline, plan must be exit 0 first | **DONE** 08-04 19:54. Three backups verified byte-identical with `cmp` — "a backup nobody compared is not a backup" |
| **1** | Harden the provisioner (code only) | **DONE** 08-04 20:06, commit `7e9a332`, 46/46 no cluster contact |
| **2** | Align the live container name **while Terraform still owns it** | **DONE** 08-04 20:17, commit `a329373`. **Exactly one changed leaf**, zero downtime |
| **3** | Re-point the security gate before the handoff | **DONE** 08-05 06:46, commit `76838e2` — CI gate 2b |
| **4** | The state handoff (`removed`/`moved` blocks) | **NEVER DONE** |
| **5** | Prove Django can actually own it | **NEVER DONE** |
| **6** | Cleanup and record | **NEVER DONE** |

**Steps 4–6 are now moot: ssmrv was torn down entirely on 2026-08-05 14:30.** The document
does not know this. Its steps 0–3 produced lasting value (the hardened provisioner, the
detached rollout, CI gate 2b, all of which now apply to any future tenant); steps 4–6
describe a migration of a tenant that no longer exists.

**Two test-design traps from Step 1, worth keeping:**
1. **Equality is the WRONG assertion.** The baseline is a POST-admission object, the emitted
   spec is PRE-admission, so API-server defaults (`scheme: HTTP`, `successThreshold: 1`,
   `defaultMode: 420`, …) all read as differences. They are not — a strategic-merge patch only
   writes the fields it carries. The correct assertion is **emitted ⊆ live**.
2. **Kubernetes NORMALISES quantities.** A quota created as `2000m` reads back as `2`.
Both would have produced a test that cries wolf on every run, and a check everyone learns to
ignore is worse than no check.

---

## 4. EVERY MAJOR DECISION AND WHY

### 4.0 A note on "Ruflo"

**The prompt asked for the "Ruflo rejection". There is no such thing recorded anywhere in
this project.** I searched exhaustively: the working tree (all file types), the full git
history via `git log --all -S`, and all commit messages via `git log --all --grep`. Zero
matches for `ruflo`, `rufflo`, or `ruflow`. Either it is remembered from outside this
repository, or it is a different name for one of the rejections below (the R2 abandonment
and the KEDA/scale-to-zero pause are the two closest candidates). **I am flagging this rather
than inventing a rationale for it.**

### 4.1 k3s over full Kubernetes

Single binary, bundled datastore (SQLite), bundled ingress (Traefik) and CNI. The whole
control plane fits on one 4-core laptop with room left for tenants. The cost is single-node
honesty: **pod failure self-heals, node failure does not** — stated in the demo as "a
deliberate scope choice, not an oversight."

### 4.2 The dual provisioning path — patch both now, converge later

**Decision: keep both, patch to parity when needed.** Two independent definitions of a
tenant exist (Django `k8s_provisioner.py`, Terraform `main.tf`) and have diverged. Converging
on Terraform matches the README's GitOps story but requires careful tenant-by-tenant
`terraform import` of live state, and `kubernetes_manifest` cannot be imported at all. So it
is deferred to its own phase. **Any manual `kubectl delete` can re-drift Terraform state.**

The direction was then **reversed** in the SSMRV handoff design (Option C: Django owns
workloads, Terraform owns isolation), which is the opposite of "converge on Terraform".
Both readings are live in the repo simultaneously — the README still tells the Terraform
story, the handoff doc tells the Django one. **That tension is not resolved in writing
anywhere.**

### 4.3 Schema-per-tenant (django-tenants)

Real database isolation per tenant, not a `tenant_id` column. Consequence worth knowing:
`Tenant.auto_create_schema = True` is set but **`auto_drop_schema` is not**, and
django-tenants defaults it to `False` — so deleting a Tenant row does **not** drop the
schema. That pairing is exactly how the five orphan schemas (`acme`, `cyberdyne`,
`cyberdynetwo`, `skynet`, `wayne`) came to exist, and it is why the 2026-08-05 teardown used
an explicit four-step procedure.

### 4.4 Phase 2 step 3 shipped WITHOUT k8s Secrets — deliberately

The plan said "move DB creds into k8s Secrets". Investigation showed **neither consumer runs
in Kubernetes**: the backend is a systemd uvicorn process on the host (cannot mount a Secret;
`envFrom` is meaningless), and Postgres is a Docker container. **A k8s Secret would have had
NO READER while the plaintext kept working — green over nothing, hard rule #2.** What was
done instead closes the actual exposure (the credential committed to git) and rotates it.
Revisit only when the backend moves into k3s; at that point `settings.py` needs no change,
only the env source. **Do not "fix" this.**

### 4.5 R2 → Google Drive — a forced change, not a preference

R2 was specced and written up first, then abandoned at the credential step: an R2 bucket
requires a Cloudflare account with a **payment method**, and none was available. Drive is free
with no card, 15 GB free tier vs ~10 MB steady state. R2 may be revisited if a card ever
becomes available; `nexus-ops/GDRIVE-SETUP.md` records both paths.

**Scope trap that follows from it:** rclone uses `scope=drive.file`, deliberately not full
`drive` — so rclone can only see files it created, and `rclone lsd gdrive:` legitimately
returns nothing at top level. **Do not "fix" that by widening the scope.** The same property
is why step 8 of the client_id migration is date-gated (§6): `gdrive2` cannot read `gdrive`'s
older uploads.

### 4.6 Scale-to-zero PAUSED, nothing installed

See §3 Phase 3. Two evidence-backed reasons — negligible economics at ~2.6 millicores total
idle draw, and the per-tenant 503 blind spot that rules out the cheap polling-controller
option and forces a materially bigger in-path component. **Paused, not deferred by neglect.**

### 4.7 The `node-ip` pin — PROPOSED, then WITHDRAWN twice

The obvious fix for the unstable node identity was `node-ip: 192.168.31.131` in k3s config.
**Withdrawn, and the reasoning is kept so it is not re-proposed:**

1. **It pins to the address that should not exist.** `.131` was systemd-networkd's DHCP
   lease — the bug's *output*. `.100` is the statically declared one. An earlier note
   ("`.131` is DHCP-assigned, get a reservation first") was correct about the hazard and
   **wrong about which address to pin**.
2. **It hardcodes a lease into k3s's startup.** A pinned `node-ip` not on the interface stops
   k3s starting cleanly — trading an intermittent isolation failure for a possible **hard
   boot failure** on a laptop that reboots daily.

**The general lesson: change the input the daemon reads, not the literal it is told.**
Auto-detection stays correct when the network changes; a pin freezes a snapshot.

**The withdrawal still stands for the IPv6 cleanup**, and this needs saying because the
obvious next move is to re-propose the pin in a new costume. Reason 1 is now moot (`.100` IS
the static address) but **reason 2 and the general lesson are not.**

### 4.8 The dual-stack hypothesis — advanced, then REFUTED

The leading explanation for the isolation failure was that the node's dual-stack Kubernetes
identity (a rotating IPv6 InternalIP on an IPv4-only cluster) made kube-router skip per-family
work. It fit every observation including the silence. **It is refuted as a sufficient cause:**
isolation is enforced *right now* with the node carrying an IPv6 InternalIP and kubelet
started `--node-ip=192.168.31.100,2409:...`. If dual-stack identity were sufficient, isolation
would be broken. It is not.

### 4.9 The two-network-manager fix — real, and REFUTED as the isolation cause

`systemd-networkd` and `NetworkManager` were **both enabled** and both configuring `wlp2s0`.
networkd's authority was `/run/systemd/network/zzzz-dracut-default.network` — a **dracut
initramfs fallback** with `Kind=!*` + `DHCP=yes`, a catch-all over every physical interface.
`/etc/systemd/network/` was **empty**, so nobody configured this deliberately; it was an
initramfs default leaking into the running system. **And netplan explicitly forbids it** —
`/etc/netplan/01-network-manager.yaml` declares `renderer: NetworkManager` with
`wifis: wlp2s0: dhcp4: false`. A second daemon was overriding a declared `dhcp4: false`.

**This was a BOOT RACE, which is why it resisted dating** — whichever daemon won decided the
node's identity. It also explained two previously separate mysteries: the node disagreeing
with *itself* (`flannel...public-ip: .100` vs `k3s.io/internal-ip: .131`), and `NodeIPs
changed` firing **2,223 times** across all boots.

**The fix** — one new file taking `wlp2s0` away from networkd:
```ini
/etc/systemd/network/10-wlp2s0-unmanaged.network
[Match]
Name=wlp2s0
[Link]
Unmanaged=yes
```
`10-` sorts before `zzzz-` and first match wins. **`enp1s0` deliberately left alone** —
minimum blast radius.

**Why it was NOT activated with `networkctl reload`, and this ordering is the point:** reload
would drain `.131` live while the RUNNING kubelet had been started with `--node-ip=...131`.
Making it live disturbs k3s's node IP *without* restarting k3s — the worst of both. Letting
the next boot apply it is strictly cleaner on a node that is power-keyed off daily.

**Result: the `.100`/`.131` flip, duplicate IPv4 and duplicate default route are GONE**,
reproduced on two consecutive boots.

**PREDICTION CONFIRMED, exactly as written — it did NOT zero the flap counter, and that is
not a failure.** `use_tempaddr = 2` comes from `/usr/lib/sysctl.d/55-ipv6-privacy.conf`, a
**distro default**, so NM inherited it and the rotating IPv6 temporaries came straight back.
`NodeIPs changed` went 12× (fix inactive) → 2× (fix active). A large drop, not zero.

**⚠ DO NOT WRITE THIS UP AS THE CAUSE OF ENFORCEMENT RETURNING. The evidence series refutes
it.** At 03:31Z on boot −3, isolation was fully enforced *while the dual-manager fault was
completely live*. The staged fix was not created until 03:14 and did not take effect until
the 03:56 boot. **Enforcement came back BEFORE the fix was active.** It is the thing that was
fixed in the same window, which is not the same claim — the same post-hoc trap the dual-stack
hypothesis already fell into.

### 4.10 PodMonitor over ServiceMonitor — not a style choice

The kube-system `traefik` Service exposes only `web` and `websecure`. The metrics entrypoint
`:9100` is declared on the **pod** and on no Service, so a ServiceMonitor has nothing to
select — it would be created successfully and **silently never scrape**. Two ways to use one
instead, neither taken: a separate headless `traefik-metrics` Service (2 objects instead of 1),
or the chart's own metrics Service via HelmChartConfig (redeploys Traefik → triggers the
selector-relabel risk). **The PodMonitor touches nothing Traefik owns.**

### 4.11 The Traefik NetworkPolicy exception — one `from{}` block, not two

The exception puts `namespace_selector` (kube-system) and `pod_selector`
(`app.kubernetes.io/name=traefik`) in **ONE `from{}` block so they AND together** — only
Traefik is admitted and cross-tenant deny stays intact. **Two `from{}` entries would OR and
open all of kube-system.**

### 4.12 Seccomp via the FIELD, never the annotation

Checkov 3.3.8 accepts the `seccomp.security.alpha.kubernetes.io/pod` annotation, but
**Kubernetes REMOVED it in 1.25 and now ignores it** — using it would turn the check green
over a control that does not exist. Same trap family as hard rule #2. The `seccompProfile`
field is used instead.

### 4.13 `TENANT_RUN_AS_UID = 10101`, and fsGroup MUST track it

The tmpfs emptyDirs are the only writable paths under a sealed rootfs, and Kubernetes
group-owns them to `fsGroup`. **Raising one without the other makes `/tmp` unwritable** and
nginx dies with `[emerg] mkdir() "/tmp/proxy_temp" failed (13: Permission denied)` — the
2026-07-30 `nginx:alpine` wedge signature. **Proven by a deliberate CONTROL run that
reproduced that exact error**, so the passing case is a real negative.

`terraform/main.tf` section 4 had to move in the **same commit** — it declares `run_as_user`
for ssmrv, so changing only the provisioner would have left Terraform reverting Django's patch
on every apply, the two paths fighting over one field.

### 4.14 The detached Service rollout — and its ONE deliberate deviation

The ordering hazard: `provision_tenant_namespace()` patched the Deployment then the Service
**with no wait between them**, so for ~7s every endpoint pointed at `:8080` on pods still
listening on `:80`. The designed fix was a management command that patches the Deployment →
waits for `rollout status` → then patches the Service.

**THE DEVIATION AS IMPLEMENTED: the command patches the SERVICE ONLY.** The Deployment patch
stays in the HTTP request. **Why, because this is the kind of thing that gets "fixed" back:**
if the command owned both patches, a UI redeploy would return **HTTP 200 having patched
nothing** — the 200 would mean "a subprocess was spawned", not "the API server accepted the
new spec". That is green-over-nothing, and it is *worse* than the problem being solved,
because it converts a rare multi-second outage into a permanently untrustworthy success
signal.

**The deviation has a cost, and it is paid by a guard — do not remove it.** Run standalone
against a tenant nobody has patched, `_rollout_complete()` finds the previous steady state
(every pod Ready, old port) and declares the rollout finished on the first poll — moving
targetPort to a port nothing serves. **That is the document's own outage, reached through the
command's front door.** `_serves_target_port()` refuses unless the pod template already
declares `TENANT_CONTAINER_PORT`, checked on the first status read (fails in <1s) **and**
again on the last one before patching (catches a rollback by a human or by `terraform apply`
mid-wait, at zero extra API cost).

**The guard was found by asking how the command behaves when run the way the document
recommends running it — not by any test.**

### 4.15 "No window at all" — DESIGNED ON, then DISPROVEN by measurement

The rollout redesign's central claim was that deferring the Service patch removes the window
entirely. **Measured on `testing` 2026-08-05 12:13: 1087 samples, 27 failures (2.48%), with
~7 SECONDS CONTINUOUSLY DOWN.** Then on `tilak` 13:57: ~5.6s.

**Structural cause, then CONFIRMED rather than inferred:** one Service, one `targetPort`, two
ReplicaSets sharing the selector. From `tilak-endpoints.txt`:
```
13:57:38  ..., 10.42.0.221:80        NEW pod added — AT :80
13:57:49  10.42.0.221:80, .222:80    BOTH new pods, still :80
13:57:50  10.42.0.221:8080, .222:8080   Service patched
```
`.221`/`.222` listen on **8080 only**. The endpoints controller renders every Ready pod at the
**Service's** `targetPort`, so while that was 80 the list carried dead ports. **A port change
on a rolling Deployment behind one Service is not atomic, and no amount of ordering fixes
that.**

**Hold both halves:** it removes the ORIGINAL bug and is strictly better than it; it does
**not** remove the window inherent to the port move. **Do not describe this as closed, solved,
or zero-downtime.**

**METRIC CORRECTION worth generalising:** tilak read 22/3076 = **0.71%** against testing's
**2.48%**, which looks like a 3.5× improvement and is **not one** — tilak's probe ran ~3×
longer and diluted the rate. **Quote the outage DURATION, not the failure rate. A rate is a
function of how long you watched.**

### 4.16 The four-condition rollout check — earned its keep on the first real run

One poll read `total=3 ready=3 updated=1`. A naive `ready_replicas == replicas` is **true**
there and would have patched the Service with two old `:80` pods still serving. **Only
`updated < desired` caught it.**

### 4.17 Drift detector: TWO signals, and why there are two

- **Signal 1 — three-way set diff** (live namespaces / Django rows / Terraform state, plus the
  cost allowlist as a fourth set), run live on every request. **This exists because
  `terraform plan` STRUCTURALLY CANNOT see an untracked tenant** — plan compares *configured*
  resources to reality, so a tenant in neither map is not a discrepancy, it is invisible.
  **Proven the hard way:** plan reported "No changes" while `helpinghearts`, a complete live
  tenant with nine Kubernetes objects, was entirely invisible to it. **A detector built on
  plan alone would have reported green over the exact gap it was built to find.**
  Reads `nexus.tfstate` directly rather than shelling to `terraform state list`: no state
  lock, no binary, no contention with a human mid-apply, and it still works when the cluster
  is unreachable.
- **Signal 2 — `terraform plan -detailed-exitcode`**, three-state handling MANDATORY:
  `0 CLEAN / 2 DRIFT / anything else UNKNOWN`. **Exit 1 is never read as clean.** Writing it
  as `if rc != 2: clean` would report a broken kubeconfig or a lock held by a human as "no
  drift". UNKNOWN is **routine** here: `kubernetes_manifest` forces provider connectivity at
  plan time (no offline plans) and this node reboots most days. Served from the hourly timer's
  cache, so **staleness is a first-class finding** — cache older than 3h ⇒ `ok:false`.

**`ok:true` means THE ANSWER IS TRUSTWORTHY, not that everything is clean.** A confirmed
`verdict: DRIFT` is a *successful detection*. Do not collapse these two.

**NO-APPLY GUARANTEE — structural, not merely unused.** `TF_ALLOWED_SUBCOMMANDS =
frozenset({'plan'})`; every argument scanned for forbidden tokens **split on `=` first**, so
`-state=/tmp/x` is caught as `state` rather than waved through; `shell=False` with an argv
list so `;` and `&&` are inert data; violations **raise**, they do not warn and continue; and
`assert_no_apply_path()` re-proves it at the top of **every** timer run. Evidence:
`test-drift-failmodes.py`, **24/24**.

**It was validated against a real, known, benign drift rather than a green baseline** — built
while drift existed, reported it, and went CLEAN only once that drift was reconciled. **A
detector that has only ever been seen agreeing with a clean world has not been tested.**

**Auto-reconcile was scoped, costed and DELIBERATELY NOT BUILT.** It waits until the detector
has run long enough to show how often drift actually appears. **Do not "finish" it by adding
the importer.**

### 4.18 Pod count reads `/api/infra/metrics`, NOT `/api/tenants/`

**The reason is failure isolation, not convenience.** `/api/tenants/` is the tenant REGISTRY
and Postgres is its truth. A cluster read there would make listing and **deleting** tenants
depend on k3s being reachable — on a node powered off most days. Two calls also give correct
failure semantics for free: metrics dies, one badge shows an em-dash, the registry is
unaffected. `podCounts` stays `null` on failure **with no `{}` fallback**, so "cluster
unreachable" and "cluster fine" cannot render identically. Shows `running/total` when they
disagree, so a CrashLoopBackOff pod is visible instead of rounded away, and polls every 15s
because **a frozen count is its own lie**.

### 4.19 `terraform plan`'s prose output is NOT evidence

It hid **four blocks** behind `# (N unchanged ... hidden)` on the helpinghearts relabel, and
**26 blocks** on the ssmrv container rename. `terraform show -json <planfile>` piped through a
leaf-by-leaf walk **is** evidence. On helpinghearts it found 7 changed leaves — and that
"metadata-only" was **not strictly true**: the seventh was
`spec[0].pod_selector[0].match_labels: null -> {}`, inside `spec`. Semantically inert, but a
real write, and it would have been waved through by reading the prose.

**"0 to add" is NOT "0 changes".** That misreading left a drift open for a session, and it is
why the detector's Signal 2 keys on `-detailed-exitcode` rather than parsing the `Plan:` line.

Two rejected alternatives, for the record: `lifecycle { ignore_changes =
[metadata[0].labels] }` (would not have suppressed the `spec` change anyway, **and masks
genuine label drift — which matters because the Traefik selector risk IS a label problem**),
and leaving it (plan never clean, hourly alerts, everyone learns to ignore them).

### 4.20 Apply from a SAVED plan, always (hard rule #3)

`plan -out=X.tfplan` then `apply X.tfplan`. Proven to work as intended: a second invocation
was correctly refused with `Error: Saved plan is stale` rather than double-applying.

### 4.21 CI: `soft_fail: false`, and base images scanned but non-blocking

From the README's own "design decisions worth defending": a scanner that warns but does not
block is decoration — if a critical finding cannot fail the build, the gate isn't a gate.
But `nginx:alpine` is upstream-controlled, so a CRITICAL CVE there is **reported, not
blocked** — failing the build on a dependency you cannot patch produces alert fatigue and
teaches engineers to ignore the pipeline.

### 4.22 Local Terraform state — correct for now, stated as a boundary

Correct for a single-node, single-operator platform. A team would need a remote backend
(S3 + DynamoDB locking, or Terraform Cloud) so state is shared and concurrent applies cannot
corrupt it. **Stated as a known boundary, not an oversight.**

### 4.23 Gate 2b design choices (2026-08-05)

- `apiVersion`/`kind` are injected **at serialization time** and deliberately NOT added to
  `k8s_provisioner.py` — the SDK does not need them, and **editing the live provisioning
  path's API contract to satisfy a scanner is the wrong way round.**
- The kubernetes client is **pinned to `36.0.2`**, matching `requirements.txt:28`, so what CI
  renders is what the running backend would actually emit.
- The 8 hand-written hardening assertions exist because **Checkov grades them as generic good
  practice and has no idea which of them this platform cannot survive losing**, and it cannot
  express the two load-bearing couplings (fsGroup tracking runAsUser, and the port). They run
  **with a control** against an unhardened spec requiring all eight to FAIL.
- Discovered by the weakened-copy run: dropping *pod-level* `runAsUser` to 101 while the
  container-level value stayed 10101 made **CKV_K8S_40 correctly PASS** (effective uid
  unchanged) while the workflow's own assertion caught the drift. **The assertions are
  stricter than Checkov there, which is the reason the step exists.**
- **NOT in `plan`/`apply`'s `needs:`** — the tenant workload is Django-owned and never reaches
  the cluster through `terraform apply`, so it is outside that blast radius.

### 4.24 The 2026-08-05 teardown — four steps per tenant, because one is not enough

`deprovision_tenant_namespace()` alone is **not** a teardown — it deletes the namespace and
nothing else. Four steps per tenant, one at a time, each verified before the next:
1. namespace delete, polled to NotFound
2. `DROP SCHEMA CASCADE`, existence re-checked after
3. Django `Tenant` + `Domain` rows
4. `terraform state rm` **AND** removal of the block from `terraform.tfvars`

**Step 4 is two actions and both are required.** `state rm` alone leaves the config declaring
the tenant, so the next plan says "N to add" and **recreates it** — the umbrella precedent.
21 state entries removed (2 each for six isolation-only tenants, 9 for ssmrv).

**Outputs synced afterwards from a saved plan, reviewed as JSON first:** zero resource
changes, outputs only. **Plan was exit 2 purely on stored output values** — worth naming, it
is the *inverse* of the "0 to add is not 0 changes" trap.

`REAL_TENANTS -> ['tilak']` — the manual step `CLAUDE.md` flags as easy to forget. Skipping it
would have billed seven dead tenants for another week, since Prometheus keeps their series for
the 1-week retention. **That is precisely why the list is an explicit allowlist and not a
prefix match.**

### 4.25 Evidence lives in the repo, never in `/tmp`

`/tmp` is tmpfs and is wiped on reboot, on a node that reboots daily. Baselines are committed
to the repo on purpose — which also makes them off-box, since the repo is pushed to GitHub.

---

## 5. EVERY KNOWN ISSUE, GAP, OR LIMITATION

### 5.1 ⚠ THE ISOLATION FAILURE HAS NO ESTABLISHED MECHANISM — the largest open problem

On **2026-08-04 every NetworkPolicy in the cluster was inert** and any tenant could reach any
other tenant's pods. Proven by the simplest possible test: a throwaway namespace carrying a
textbook `podSelector: {} / policyTypes: [Ingress]` deny-all was reachable from `tenant-tilak`
on **HTTP 200**. All eight tenants were mutually reachable on Service IPs **and** direct pod
IPs.

**Root cause of the broken state: the policy chains are fully formed and completely ORPHANED.**

| check | 2026-08-04 (BROKEN) | 2026-08-05 04:03Z (WORKING) |
|---|---|---|
| `FORWARD -> KUBE-ROUTER-FORWARD` jump | exists, 2,974 pkts | exists, `[751:1757928]` |
| rules inside `KUBE-ROUTER-FORWARD` | **0** | **116** |
| `-j KUBE-NWPLCY` jumps | **0** | **87** |
| `KUBE-NWPLCY-*` chains | 10, all 0 pkts | 10, traversed |
| `KUBE-POD-FW-*` lines | **0** | **464** |

kube-router built the per-policy chains correctly and hooked FORWARD, but **never built the
middle layer that dispatches into them.** Every packet enters an empty chain, returns, and
continues to ACCEPT. The `mark 0x20000 -> ACCEPT` rule sat at **0 packets**.

**Ruled out by evidence — do NOT re-derive:** policies missing/malformed (all 8 present,
specs correct); disabled by flag (argv is exactly `/usr/local/bin/k3s server`,
`k3s.service.env` is **0 bytes**, no `config.yaml`); controller not running or crashed
(`NRestarts=0`, no panics); `br_netfilter` unloaded (loaded, all three sysctls `1`);
namespace-label drift; Service-layer artefact (reproduces on pod IPs); recent kernel change
(`7.0.0-28` predates the working 08-03 probes); empty ipsets (32 live rules reference them,
and iptables validates `--match-set` at insert time).

**Asymmetry worth keeping:** `KUBE-ROUTER-INPUT` has **3** rules while `KUBE-ROUTER-FORWARD`
and `-OUTPUT` have **0**. Partially programmed, not wholly inert.

**OBJECT CHURN WILL NOT FIX THIS — PROVEN, not predicted.** A throwaway deny-all triggered a
full rebuild of every policy chain within 95s, and **still** produced 0 `KUBE-POD-FW-*`, 0
FORWARD rules, 0 jumps. **kube-router does half its job flawlessly and in real time, and the
other half not at all, silently.**

**"kube-router cannot see pods" is REFUTED** — the ipsets were populated with the current
pods. But note the distinction that made that test inconclusive: **ipsets are built from
CLUSTER-WIDE pod listings, while the per-pod firewall chains are built only for pods
kube-router considers LOCAL TO THIS NODE.** Different code paths. Populated ipsets rule out
"cannot see pods at all"; they do **not** rule out "cannot decide which pods are mine".

**Two leading candidates have each been observed PRESENT WHILE WORKING** — the dual-stack node
identity (§4.8) and the two-manager WiFi fight (§4.9). **Do not write either up as the cause.**

**NOT DATED.** Nobody knows when it regressed. If a k3s restart fixes it, **it recurs on
boot** — and on a laptop power-keyed off daily that means isolation is intermittently absent
and **nothing announces it**.

**WHY NOTHING CAUGHT THIS:** every existing signal was green. `kubectl get netpol` listed 8.
**The drift detector compares Terraform to Kubernetes OBJECTS, and the objects were all
correct — an unenforced NetworkPolicy is structurally invisible to it.** Chain EXISTENCE was
mistaken for enforcement. **Only a settled-pod probe detects this.**

**Honest limit on the probe: it has only ever been seen reporting ENFORCED correctly.** The one
time it reported NOT ENFORCED, that was its own bug. **Treat its first genuine failure with
suspicion and confirm by hand.**

### 5.2 ⚠ Isolation has NOT been probed on the current boot

The node booted **2026-08-05 14:47:13**. The last recorded probe evidence is from the
05:49 boot. `CLAUDE.md` says to run `probe-isolation.sh` **after every boot** and calls it
"the only signal that can see this failure". **It has not been run on this boot.** (Note the
script confirms "all 8 tenants serve 200" — with one tenant left, it may need adjusting
before it reports usefully.)

### 5.3 ⚠ `CLAUDE.md` is stale — see the banner at the top of this document

Every "eight tenants" statement, the "FIVE ON HOLD" header, and the "Live tenants" roster
describe a platform that no longer exists.

### 5.4 ⚠ tilak's container declares TWO containerPorts — recorded nowhere until now

Read live 2026-08-06:
```json
[ {"containerPort": 8080, "name": "http", "protocol": "TCP"},
  {"containerPort": 80, "protocol": "TCP"} ]
```
The strategic-merge patch merges `ports` on `containerPort` as the merge key, so the new
`8080/http` entry was **added** and the stale unnamed `80` was never removed. **Functionally
harmless** — nginx listens on 8080 only, `containerPort` is declarative, the Service targets
8080 and the site serves 200. But two consequences worth knowing:
- Any *other* Django-provisioned tenant rolled through the same path will inherit the same
  residue.
- **It changes the named-`targetPort` hypothesis (§6):** tilak's pod now *does* carry a named
  port `http`, so for tilak the "nothing to resolve against" objection no longer applies.
  Nobody has tested this.

### 5.5 Traefik selector fragility — a platform-wide silent-502 risk

The NetworkPolicy Traefik exception matches the **Helm-assigned** label
`app.kubernetes.io/name=traefik` (chart traefik-40.1.3). **A Helm upgrade that relabels
Traefik would 502 every tenant carrying this policy — silently**, because the policy stays
valid and the pods stay healthy; only the match stops matching. Re-run the reachability probe
after **any** Traefik chart upgrade. A more stable selector is worth doing.

### 5.6 The dual-path problem is untouched

Django still owns namespace/Deployment/Service/HPA/Ingress/cert; `terraform plan` reporting
clean still does **NOT** mean Terraform could rebuild the platform. And the README still
describes a Terraform-owns-everything model that no longer matches the code (§4.2).

### 5.7 GitOps apply path is OFF — three real prerequisites missing

1. **State** — `backend "local"` and `*.tfstate` gitignored, so a runner starts **empty** and
   `apply -auto-approve` would try to **CREATE** live tenants. Needs a remote backend.
2. **Reachability** — the k3s API is `https://127.0.0.1:6443`. No hosted runner can reach it.
   Needs a self-hosted runner on the node.
3. **Credentials** — `secrets.KUBECONFIG` does not exist (the repo has zero secrets), so the
   step writes an empty kubeconfig.

Plus: the `production` environment has **no protection rules** — add a required reviewer
before enabling, or `-auto-approve` runs unattended against live tenants. **Do not enable by
flipping the flag alone.**

### 5.8 CI gate 2 now scans effectively nothing

Flagged in the teardown commit: **`var.tenants` is now EMPTY**, so Checkov's `tenant_app` has
no subject and the terraform gate's 30/0 drops to whatever remains. **A gate scanning nothing
passes trivially.** This is hard rule #2 arriving through the front door and is currently
live.

### 5.9 CI gate 2b is ADVISORY-ONLY

It fails the run but is **not a required branch-protection check**, so it cannot block a
merge. Making it required needs a skip-job pattern first — the `paths:` filter means a PR
touching neither `terraform/` nor the provisioner never reports the check at all, and a
required check that never reports leaves the PR stuck on "Expected — waiting for status"
forever.

### 5.10 The alert path — two handlers at different maturity levels. Keep them straight.

| | backup handler | drift handler |
|---|---|---|
| output proven by direct start | **YES** (2026-08-03 23:38) | **NO — never started** |
| `OnFailure=` wiring proven to fire | **YES** — twice (09:34, 10:01 on 08-04) | **NO — never fired** |
| installed copy in sync with repo | **YES**, `diff` clean | **NO — `/etc/systemd/system` still holds the BROKEN pre-fix copy** |
| proven by a real, unplanned failure | **NO** — every firing was test-provoked | **NO** |

**A defect was found in the backup handler only because the first firing produced a real alert
to read against a real FATAL line.** The handler told the reader that an off-box failure says
`off-box copy FAILED` — a string printed by **exactly ONE of the six** off-box fail paths. The
failure that actually fired printed none of it. **Anyone following the alert at 3am would have
grepped, found nothing, and concluded the LOCAL dump had failed** — the worse of the two modes
the handler exists to separate. Fixed to key on the prefix `FATAL: off-box`, which covers all
six, proven by grouping every `fail` call: **6/6 off-box paths carry the prefix, 10/10
local-dump paths do not.** **If you add another off-box fail path, keep the prefix or this
alert lies again.**

**The drift handler had its own defect, found by READING THE JOURNAL, not by any test:** `&&`
over-escaped as `\&\&`, so the alert's own remediation command would have been a silent no-op
if pasted (`cd dir \&\& echo REACHED` prints nothing and exits 0). Fixed in `103696e` — **in
the repo. The installed unit is still the broken copy.**

**The general lesson: a broken line inside an alert survives indefinitely because the alert is
the thing nobody watches succeed.** Same family as `verify_secretkey.sh` and the docker-exec
password check.

**Quoting trap:** the `ExecStart` payload is wrapped in **single quotes**, so an apostrophe
anywhere in the text terminates it early. "typo'd" had to become "mistyped". Check with
`grep -c "'" nexus-backup-failure.service` → expect exactly **2**, the delimiters.

**"Alert" is a journal entry plus a red dashboard, NOT a pager** — this box has no mail
transport or push channel. And because `SuccessExitStatus` is deliberately unset, outstanding
drift **alerts every hour** until reconciled — intended pressure, but it will nag.

### 5.11 Backup gaps — deliberately accepted, do NOT treat as oversights

1. **Prometheus TSDB** (the only PV, 5Gi, `local-path`, reclaim policy **Delete**). Metrics
   history is not recreatable. **This is the gap most likely to be quietly regretted** — if
   cost accounting ever bills from historical data, this becomes real and needs Velero or a
   Thanos/remote-write sidecar.
2. **k3s SQLite datastore** — accepted because everything in it is reconstructable. Rebuild
   cost is hours, not data.
3. **Point-in-time recovery** — `archive_mode=off`, `wal_level=replica`, zero replication
   slots. A daily dump means up to **24h of loss**. WAL archiving needs a Postgres restart
   (tenant-facing) and a repository to manage; deferred until "we have a verified restorable
   dump" was true, which it now is.

**Also explicitly left alone: five orphan schemas** (`acme`, `cyberdyne`, `cyberdynetwo`,
`skynet`, `wayne`, 1752 kB). No row in `public.tenants_tenant`. Harmless — but do not be
surprised by the schema count not matching the tenant count.

### 5.12 Secrets — remaining accepted exposure

The DB password is rotated and appears in no tracked file. **Still true and accepted:** the
credential lands in plaintext on disk in two gitignored 0600 files (`backend/.env`,
`infra/compose/.env`), because the host-systemd + docker architecture has nowhere better.

**`DJANGO_SECRET_KEY` was committed to git history** (`a4580fb`) and the OLD value is readable
in history **forever**. Neutralised by rotation, not by a history rewrite (which was not done
and is not needed). **NOTE: `.env` still holds an unrelated older `SECRET_KEY` with a
DIFFERENT value — do not switch `settings.py` to that name, it would silently rotate the key
again.**

### 5.13 Postgres published on `0.0.0.0:5432` — open, accepted

`docker port nexus_postgres` → `0.0.0.0:5432` and `[::]:5432`, so the DB is reachable from any
host on the LAN, and `nexus_admin` is a **SUPERUSER**. This is why the password rotation
mattered rather than being hygiene. Binding to `127.0.0.1:5432` would close it (the only
consumer is the backend on the same host) but would break the compose `backend` service if it
is ever run. Not changed as part of Phase 2.

### 5.14 `Tenant.status` is a PROVISIONING RECORD, not pod health

Written in exactly two places (`serializers.py:45,52` → `provisioning`, `:77` → `active`) and
**nothing ever reconciles it against the cluster**. `active` means "provisioning returned
without raising" — a tenant in CrashLoopBackOff still reads `active`. It is a free-text
`CharField` with no `choices` and **there is no `failed` value**. If
`provision_tenant_namespace()` raises, status is simply never advanced. **A tenant stuck on
`provisioning` therefore means EITHER in-flight OR failed, and nothing distinguishes them.**
The `/tenants` card renders that ambiguity in its tooltip rather than smoothing it over.

### 5.15 `/tenants` card — two fields still hardcoded

**SCHEMA `isolated` and TLS `on` are still hardcoded strings.** Both happen to be true today;
neither is checked. Left alone deliberately — each needs its own query.

### 5.16 Nobody has LOOKED at the UI

There is **no browser on this node** and no browser tooling in the agent session. `/tenants`
and `/cost` are auth-gated and render client-side, so `curl` only reaches the prerendered
shell. Everything is terminal-provable per the verification standard; **the visual render is
not.** Closing this needs a headless browser — a real new component, its own decision.

**Also unproven: the live POST create path with a chosen emoji.** Storage and serialization are
proven; the create call is not.

### 5.17 Capacity admission — nothing checks the ceiling

At HPA max, 8 tenants declared 4.0 vCPU against a 4.0-vCPU node = **exactly 100%**. **The
platform was full at 8 tenants**, and on 2026-08-03 a ninth was provisioned **through the UI
without anything checking** — 4.5 vCPU, 112%, oversubscribed, and the UI reported success.
**Nothing in the provisioning path consults H3.** Historical, not current (one tenant now),
but the gap is structural and unfixed.

### 5.18 Adding a tenant is still a manual edit in two places

`isolation_only_tenants` in `terraform.tfvars` (plus a `terraform import`) **and**
`REAL_TENANTS` in `backend/infra/views.py`. Both easy to forget; the teardown commit calls
this out explicitly.

### 5.19 UI deletion still drifts Terraform

Creation is self-maintaining (commit `1cd1070`); **deletion is not**. Removing a
Terraform-codified tenant through the UI leaves phantom resources in state, as `umbrella` did.
**The delete flow knows nothing about Terraform.** Check `terraform plan` after any UI delete.

### 5.20 Pod termination has no preStop hook — EVERY pod roll blips

Measured on the ssmrv hardening: **710 samples, 3 failures (0.42%)**, each isolated between
200s. Cause is **termination, not startup**: `terminationGracePeriodSeconds: 30` with **no
preStop hook**, so endpoint removal races container shutdown. `maxUnavailable` rounds to 0 and
did its job; it cannot cover the endpoint-propagation gap. **This is NOT specific to that
change — no tenant has a preStop hook, so every pod roll behaves this way, including an
ordinary UI site-HTML edit.** A ~5s preStop sleep would close it.

### 5.21 The port-move window — real, measured, and NOT closed

~5.6–7.1s of sustained 502 per tenant redeploy that moves the port. Structural (§4.15). **The
five tenants that were on HOLD for this no longer exist**, so the immediate exposure is gone —
but **any future tenant provisioned before the port question is settled inherits it.**

### 5.22 Failures do NOT track the endpoint list one-for-one — STILL OPEN

Even with the endpoint watch: 13:57:38.4–44.2 was one good pod plus one dead port (expect ~50%
failure, **observed ~0%**); from 13:57:44.25 it was ~100% while a good old pod was still
listed. The 13:57:43.98 event has **byte-identical ENDPOINTS content**, so something changed
this view does not render — most plausibly `.196` marked terminating in the EndpointSlice.
**HYPOTHESIS, NOT A FINDING.** Missing artefact: `kubectl get endpointslices -n tenant-<t> -w
-o yaml`.

### 5.23 Surge `ok:false` branch unexercised

The "Job created, zero pods admitted" path in `backend/infra/views.py` is written but never
triggered — forcing it needs a namespace filled to its 15-pod ceiling first.

### 5.24 `verify_secretkey.sh` proves CONTINUITY, not ROTATION

Its section 3 mints a token with the currently-loaded key and presents it to a server running
that same key — so after a rotation it mints with the NEW key, gets a 200, and prints
`">>> signature accepted — key is UNCHANGED"`. **It reports a successful rotation as a failed
one.** Its earlier `curl -o /tmp` bug is fixed. Sections 1, 2 and 4 are fine as-is.

### 5.25 ALLOWED_HOSTS nit

`192.168.31.131` is in ALLOWED_HOSTS but is **not** a django-tenants Domain, so a request with
that Host passes host validation and then 404s at tenant resolution. Pre-existing and harmless
today (the frontend targets `https://api.orcanexus.online`).

### 5.26 node-exporter — recovered, but the MECHANISM is unproven

Down since ~2026-08-03, **UP as of 2026-08-05** with 2581 `node_*` series (was 3 over 7d).
**The prediction was confirmed: the network fix recovered it and nobody touched
node-exporter.** But: **the CORRELATION is strong and the MECHANISM is still not proven.** The
scrape URL was unchanged (`.100` throughout); what changed is that `.100` is now the only IPv4
with a single default route. Pod → host-IP return-path selection is the plausible story but
nothing was instrumented. **If it goes down again, that is the thing to capture.**

### 5.27 The node still registers a rotating IPv6 InternalIP

`NodeIPs changed` still fires ~2× per boot instead of 0. Node-identity hygiene, **not** an
isolation fix — isolation is enforced *with* the dual-stack identity fully present.

### 5.28 Blast radius of a k3s restart — could NOT be confirmed from history

`KillMode=process` + `Delegate=yes` and shims at `ppid=1` mean tenant **containers** are
designed to survive. What definitely goes for ~15–30s: the API server, so kubectl, HPA
scaling, UI create/delete, drift signal 2, and `/api/infra/*`. **Honest limit:** `CLAUDE.md`
previously explained Traefik's restart count as "18 boots + one in-boot restart = 19"; that
arithmetic **does not reproduce** — restartCount is 24 against 26 boots. The earlier "+1"
claim is unverifiable. **If the mechanism is wrong, every tenant drops for ~30–45s.**

### 5.29 Stray artefacts in the working tree

- **`terraform/tfplan`** — a saved plan file dated **2026-08-02 15:14**, still sitting in
  `terraform/`. Every documented workflow deletes the plan file after applying. Its presence
  is unexplained; it is 4 days stale and certainly refers to a world that no longer exists.
- **~50 `.bak-*` files** across the repo root, `terraform/`, and `nexus-ops/` — the product of
  hard rule #1. Not a problem, but they are not managed or pruned by anything.
- **13 `.zip` archives** at the repo root (`nexus-frontend.zip`, `infra-*.zip`, etc.), dated
  July, apparently the pre-git delivery mechanism.

### 5.30 The four local branches are all merged

`docs/node-identity-root-cause`, `isolation/intermittent-enforcement-probe`,
`phase3/traefik-scrape-and-cold-request-baseline`, `rollout-ordering-hazard` — all four are
ancestors of `main` and can be deleted. `main` is in sync with `origin/main` (0 ahead).

---

## 6. COMPLETE PENDING / FUTURE WORK LIST

Every item, regardless of priority. Stated priority is given where the source states one.

### Blocking / dated

| # | item | priority | notes |
|---|---|---|---|
| 1 | **rclone migration step 8** — remove `[gdrive]` from rclone.conf, revoke its OAuth token | **date-gated ~2026-08-18** | Deliberate, not an oversight. `scope=drive.file` means gdrive2 **cannot read gdrive's older uploads**, so deleting today orphans every in-retention pre-cutover backup. When you do it, a slip that removes `[gdrive2]` now **fails the very next backup loudly** |
| 2 | **Run `probe-isolation.sh` on the current boot** | **stated as "after every boot"** | Not done since the 05:49 boot on 08-05. The only signal that can see the isolation failure. May need adjusting for a one-tenant platform |

### Isolation / node identity

| # | item | priority | notes |
|---|---|---|---|
| 3 | **Explain the 2026-08-04 isolation failure** | open, largest unknown | Both leading candidates refuted. If it recurs, **diff a fresh broken capture against `iptables-20260805T040305Z.stripped.txt`** — the comparison that was impossible until now |
| 4 | **Make the isolation probe periodic** | stated as "should become" | "That probe should become periodic; nothing else can see it" |
| 5 | **Confirm the probe's first genuine failure by hand** | discipline, not a task | It has only ever been seen reporting ENFORCED correctly |
| 6 | **node-identity IPv6 cleanup** | "small open item, its own task, NOT part of any phase" | Two input-side options, **in order**: (1) `sudo nmcli con mod ORCA-home ipv6.ip6-privacy 0` — stops RFC 4941 rotation, node stays dual-stack; (2) `sudo nmcli con mod ORCA-home ipv6.method disabled` — actually makes it single-stack, **bigger blast radius**. **Do NOT pin `node-ip`** |
| 7 | **A more stable Traefik selector** | "worth doing", low priority | Platform-wide silent-502 risk. Re-run the reachability probe after any Traefik chart upgrade |

### Alerting

| # | item | priority | notes |
|---|---|---|---|
| 8 | **`sudo systemctl start nexus-drift-failure.service`** | outstanding, needs sudo | Proves the handler's output. Does NOT prove the wiring |
| 9 | **Install the fixed drift handler** — `/etc/systemd/system` still holds the BROKEN pre-fix copy | outstanding, needs sudo | Repo is fixed (`103696e`), installed unit is not |
| 10 | **Prove drift `OnFailure=` actually fires** | outstanding | Originally "wait for real drift". **The `test-backup-onfailure.sh` technique transfers directly** — inject a fault via drop-in, never start the handler yourself, clean up in a trap — so this no longer has to be a wait |
| 11 | **Observe a genuine, unplanned backup failure** | narrow gap, do not overclaim | Mechanism proven, text proven; a real-world failure has never invoked it |
| 12 | **A real pager** | not scoped | "Alert" is a journal entry + a red dashboard. This box has no mail transport or push channel |

### CI/CD

| # | item | priority | notes |
|---|---|---|---|
| 13 | **CI gate 2 now scans effectively nothing** (`var.tenants` empty) | live, flagged in tfvars | "A gate scanning nothing passes trivially" |
| 14 | **Make gate 2b a required check** | "needs a skip-job pattern first" | Otherwise a PR touching neither path sticks on "Expected — waiting for status" forever |
| 15 | **Pin `checkov-action@master` to 3.3.8** | "a separate follow-up, not this change" | Both gate 2 and 2b are floating |
| 16 | **Remote Terraform backend** (S3+DynamoDB or TF Cloud) | GitOps prerequisite 1 | |
| 17 | **Self-hosted runner on the node** | GitOps prerequisite 2 | k3s API is `127.0.0.1:6443` |
| 18 | **`secrets.KUBECONFIG`** | GitOps prerequisite 3 | Repo has zero secrets |
| 19 | **Required reviewer on the `production` environment** | before enabling anything | Currently **no protection rules** |

### Phases

| # | item | priority | notes |
|---|---|---|---|
| 20 | **Phase 5 — file/media storage** | one of two "NEXT" candidates | Writable per-tenant volume. **Backup scope must be revisited in the same change** |
| 21 | **Phase 7 — front-end polish** | the other "NEXT" candidate | **Audit the other pages for the decoration pattern first** |
| 22 | **Scale-to-zero** | PAUSED until tenant workloads justify it | Must be **in-path**, not a polling controller |
| 23 | **Drift auto-reconcile** | unbuilt until drift-frequency data exists | **Do not "finish" it by adding the importer** |
| 24 | **Dual-path convergence** | deferred, own phase | ~42 imports; blocked on `kubernetes_manifest` not being importable — the cert resource must be restructured first |
| 25 | **SSMRV handoff steps 4, 5, 6** | **now moot** | ssmrv was torn down. The 755-line doc does not know this |

### Rollout / port question

| # | item | priority | notes |
|---|---|---|---|
| 26 | **Settle the named-`targetPort` question** | explicitly untested | "Nobody has tested any part of this." **§5.4 changes the premise** — tilak's pod now carries a named port |
| 27 | **Capture `kubectl get endpointslices -w -o yaml`** | "the next missing artefact" | To close §5.22 |
| 28 | **Add a ~5s preStop hook to the tenant pod template** | not scheduled | Closes the 0.42% termination blip on **every** pod roll |
| 29 | **Tune the readinessProbe** | "probably the cheapest cold-start win available and needs no new component" | `initialDelaySeconds: 2, periodSeconds: 5, failureThreshold: 1` costs a full 5s on a first-probe miss |
| 30 | **Roll the hardened provisioner across remaining tenants** | moot for now | Was "the seven"; there is one, already rolled |

### Data / backup / security

| # | item | priority | notes |
|---|---|---|---|
| 31 | **Prometheus TSDB backup** | accepted gap; "most likely to be quietly regretted" | Needs Velero or Thanos/remote-write |
| 32 | **k3s SQLite datastore backup** | accepted gap | Rebuild is hours, not data |
| 33 | **Point-in-time recovery / WAL archiving** | accepted gap, deferred | Needs a Postgres restart (tenant-facing) + a repository |
| 34 | **Bind Postgres to `127.0.0.1:5432`** | open, accepted | Would break the (unused) compose `backend` service |
| 35 | **Drop the five orphan schemas** | explicitly left alone | Harmless |
| 36 | **Rewrite `verify_secretkey.sh` rotation-aware** | "low priority" | It reports a successful rotation as a failed one |
| 37 | **Move DB creds to a k8s Secret** | only when the backend moves into k3s | Today it would have no reader |

### Product / correctness

| # | item | priority | notes |
|---|---|---|---|
| 38 | **Capacity admission — consult H3 before provisioning** | "a real gap for Phase 7 or whenever self-service onboarding is taken seriously" | Nothing checks the ceiling; the UI reports success while oversubscribing |
| 39 | **`/tenants` card: SCHEMA `isolated` and TLS `on` still hardcoded** | left alone deliberately | Each needs its own query |
| 40 | **Exercise the surge `ok:false` branch** | needs a namespace at its 15-pod ceiling | |
| 41 | **Look at the UI** | needs a headless browser — "a real new component, its own decision" | Nobody has seen `/cost` or `/tenants` render |
| 42 | **Prove the live POST create path with a chosen emoji** | unproven | Needs a throwaway tenant, the `hosttest` precedent |
| 43 | **Revisit the cost dashboard now that `node_*` series exist** | "a Phase 3 follow-up, not a bug" | The host-utilisation row and the **25 W assumption** were written while these series did not exist. A measured wattage input is back on the table |
| 44 | **Automate the two-place tenant registration** | not scoped | `terraform.tfvars` + `REAL_TENANTS` |
| 45 | **Make UI deletion Terraform-aware** | not scoped | Every UI delete of a codified tenant drifts state |

### Housekeeping

| # | item | priority | notes |
|---|---|---|---|
| 46 | **Update `CLAUDE.md` for the teardown** | | It describes an 8-tenant platform |
| 47 | **Record gate 2b, the detached rollout and its guard in `CLAUDE.md`** | | Commits `76838e2`, `2573246`, `a854b54` are absent from it |
| 48 | **Record tilak's duplicate `containerPort`** | | §5.4 — recorded nowhere before this document |
| 49 | **Investigate / remove `terraform/tfplan`** | | Stale saved plan from 2026-08-02 |
| 50 | **Delete the four merged local branches** | | All ancestors of `main` |
| 51 | **Resolve the README-vs-reality tension** | | README describes Terraform-owns-everything; the handoff design says the opposite |

---

## 7. TENANT / PLATFORM CURRENT STATE

**Read live 2026-08-06 ~02:1xZ. Node booted 2026-08-05 14:47:13.**

### Tenants — ONE

| tenant | ns | deploy | svc | HPA | ingress | netpol | quota |
|---|---|---|---|---|---|---|---|
| **tilak** | `tenant-tilak` (17d) | `tilak-app` **2/2** | `tilak-svc` `10.43.254.95` :80 → **targetPort 8080** | `tilak-hpa` 2–10, cpu **2%/50%**, at 2 | `tilak.nexus.local`, `tilak.orcanexus.online` → 192.168.31.100 | `tilak-deny-cross-tenant` (3d19h) | `tilak-quota` pods 2/15, cpu 100m/500m, mem 128Mi/640Mi |

**tilak is fully hardened** — verified live, not read off a doc:
- image `nginxinc/nginx-unprivileged:alpine@sha256:a718212f9cf21e...` (digest-pinned)
- `containerPort: 8080` named `http` (**plus a stale unnamed `80` — see §5.4**)
- pod securityContext: `runAsUser: 10101`, `runAsNonRoot: true`, `fsGroup: 10101`,
  `seccompProfile: RuntimeDefault`
- resources: requests 50m/64Mi, limits 200m/**256Mi**
- 2 pods Running, 1 restart each ~11h ago (consistent with the 14:47 boot)
- **HTTP 200 through Traefik** (`curl -H "Host: tilak.orcanexus.online" http://10.43.240.242/`)

tilak carries the `/my-site` demo login and a **live game** — 564,743 characters / 565,179
bytes of HTML, which exists in **no git repo** and is protected only by the Postgres backup.

**Deleted (do not recreate):** `ssmrv`, `demo2`, `chaitanya`, `testing`, `jb`, `rahul`,
`helpinghearts` (all 2026-08-05), `umbrella` (2026-08-03), `stark` (2026-07-26).
Throwaways created and torn down: `hosttest`, `coldtest`, `restoretest`, `npsync-test`.
`bba` was listed once in error and never existed.

### Infrastructure

| | state |
|---|---|
| **Node** | `orcab`, **Ready**, control-plane, k3s **v1.36.2+k3s1**, Ubuntu 26.04 LTS, kernel 7.0.0-28, containerd 2.3.2-k3s2, InternalIP **192.168.31.100** (single, stable — the fix is holding) |
| **Namespaces** | 7 total: `cert-manager`, `default`, `kube-node-lease`, `kube-public`, `kube-system`, `monitoring`, `tenant-tilak` |
| **systemd** | `nexus-backend` **active**, `nexus-frontend` **active**, `k3s` **active**, `cloudflared` **active** |
| **Timers** | `nexus-drift.timer` — last 02:04:29, next 03:04:29. `nexus-backup.timer` — last **02:06:07 today**, next Fri 00:00:45 |
| **Monitoring** | 6/6 pods Running: prometheus, grafana, alertmanager, kube-state-metrics, **node-exporter**, operator |
| **Terraform** | serial **64**, **2 resources** — `kubernetes_network_policy.tenant_isolation_only["tilak"]`, `kubernetes_resource_quota.tenant_isolation_only["tilak"]`. `var.tenants = {}` |
| **Drift** | **CLEAN** (cache 02:04:30Z). Signal 1 CLEAN — all four sets `['tilak']`, zero findings. Signal 2 CLEAN, exit 0, "No changes" |
| **Git** | `main`, clean tree, **in sync with origin** (0 ahead). HEAD `6d8e2d5`. 48 commits. No tags |
| **`REAL_TENANTS`** | `['tilak']` — correctly synced |

### What is verified vs. assumed right now

**Verified live for this document:** namespace roster, tilak's full pod spec and hardening,
tilak reachability (200), Terraform state contents, `REAL_TENANTS`, drift verdict, all four
systemd units, both timers, monitoring pod health, node identity, git state, branch merge
status.

**NOT verified on this boot:** cross-tenant isolation enforcement (§5.2 — the probe has not
been run since the previous boot, and with one tenant it has no second tenant to probe
against, which is itself a real limitation of the current probe).

---

## 8. TIMELINE OF MAJOR MILESTONES

Dates from `git log` (author dates, UTC). Where a milestone predates its commit, that is
noted.

### 2026-07-12 — the platform is built, in one day

| time | commit | milestone |
|---|---|---|
| 11:54 | `a4580fb` | **Phase 1: multi-tenant Django backend** — provisioning API, per-tenant auth, infra stub. *(This commit also hardcoded `SECRET_KEY` into `settings.py` — the value still readable in history.)* |
| 12:35 | `adda198` | **Phase 2: containerization** — Dockerfiles, docker-compose, dev seed command |
| 12:53 | `c96ff65` | **Phase 3.3: Kubernetes provisioning** — `Tenant.save()` creates a real namespace, Deployment, Service |
| 13:00 | `f63a784` | **Phase 3.4: HPA** — every tenant auto-scales 2–10 pods on CPU |
| 13:11 | `71ab00f` | **Phase 3.5: liveness/readiness probes** — self-healing confirmed for crashed **and hung** processes |
| 14:16 | `538c1ee` | **Phase 4: Ingress routing** — subdomain-per-tenant end to end; dnsmasq DNS fixed permanently |
| 14:46 | `beba5df` | **Phase 4.3: cert-manager + self-signed TLS** — every tenant gets HTTPS automatically |

### 2026-07-13 → 07-19 — demo tooling (no commits; artefacts dated)

Ops kit, demo runbook and field card written (`NEXUS-DEMO-RUNBOOK.md` Jul 13,
`DEMO-DAY-CARD.md` + `start-nexus.sh` Jul 15). The `.zip` deliverables at the repo root are
dated Jul 13–19 — infra/nodes/security/containers backend+frontend bundles, `nexus-auth.zip`
(Jul 19), `nexus-mysite.zip` (Jul 19). **The demo itself is not dated in any commit.**

### 2026-07-26 → 07-27 — Terraform control plane

| date | commit | milestone |
|---|---|---|
| 07-26 22:01 | `4c32d93` | **Phase 5 + observability** — Terraform state reconciled (**6 phantom `stark` resources removed**), per-tenant Grafana dashboard, SECRET_KEY moved to env |
| 07-26 22:08 | `205eb46` | ALLOWED_HOSTS wildcard logged as scheduled work |
| 07-27 06:59 | `4d5b08c` | **ssmrv isolation + reachability** — NetworkPolicy Traefik exception (one `from{}` block), Ingress, Certificate |
| 07-27 09:38 | `9e0b26e`, `d36eba8`, `d9b0a44`, `5ed72ac` | **The rest of the platform enters git**: Terraform CI pipeline with security gates, Next.js 14 dashboard, platform auth + tenant site hosting + infra/security/containers APIs, ops scripts + SOC honeypot |
| 07-27 09:41 | `d570561` | CLAUDE.md synced to reality — Phase 1 done, isolation phase mid-flight |

### 2026-07-30 → 08-02 — the ssmrv wedge

Not a commit — a **3-day outage-in-place**. The Django provisioner added a second container
(`ssmrv-app`, `nginx:alpine`, port 80) to the Terraform-owned Deployment; it could not run as
uid 101 and CrashLoopBackOffed (28 restarts). The site stayed up **only because a stale
ReplicaSet survived**. Resolved 08-02 in `c6fb185`.

### 2026-08-02 — the big day: Phases 6, 2, 3-metrics, 4 all move

| time | commit | milestone |
|---|---|---|
| 06:21 | `a8c9ec2` | **demo2 canary** — netpol+quota codified in Terraform, tenant roster fixed |
| 07:19 | `c6fb185` | **Phase 6 isolation rollout complete** — chaitanya → umbrella → testing → jb → tilak; **ssmrv unwedged** via an optional `site_configmap` |
| 07:22 | `cad585b` | Surge stops reporting success when the quota rejects its pods |
| 11:07 | `37d8345` | All 4 Checkov findings cleared; uncrunnable jobs parked |
| 11:11 | `8dd817d` | **SARIF upload stops disabling the Trivy gates** |
| 11:27 | `02c2453` | **Phase 6 CI half PROVEN** — run 4 green 30/0, run 5 red 27/3 on a privileged container |
| 12:59 | `7ec10ee` | **Phase 2 step 1: `DJANGO_SECRET_KEY` rotated** — every JWT invalidated |
| 13:43 | `113d246` | **Phase 2 step 2: ALLOWED_HOSTS tightened**, `fix-ip.sh` patched so it cannot revert it |
| 15:36 | `fe68020` | **rahul brought under Terraform; the probe recipe FIXED** (settled-pod form) |
| 20:01 | `cd3d7fc` | **Phase 2 step 3: DB password rotated, Phase 2 CLOSED** *(with a ~4-minute API outage — see §3)* |
| 21:03 | `3e2fc9e` | **Traefik metrics scraped**; Phase 3 cold-request baseline measured |
| 21:49 | `29e7956` | **Phase 4: pg_dump on a timer, off-box to R2, restore PROVEN by test** |
| 22:53 | `293eac1` | **R2 → Google Drive** — R2 abandoned at the credential step |

### 2026-08-03 — self-maintaining isolation, cost, drift

| time | commit | milestone |
|---|---|---|
| 09:59 | `84eb3e5` | **Cost dashboard** — three models, $51.75–$259.86/mo, H1–H13 rendered |
| 21:44 | `1cd1070` | **The Django path now emits NetworkPolicy + ResourceQuota** — the isolation gap closes at CREATION. `helpinghearts` is the live proof |
| 21:52 | `b11e10b` | umbrella → helpinghearts swapped across Terraform, cost view and docs |
| 22:05 | `3fcdab0` | **Drift detector** — two signals, structural no-apply guarantee, 24/24 fail-mode tests. `nexus.tfstate` joins the backup set (3 → 4 files) |
| 22:52 | `53088c2` | **helpinghearts relabel applied** — drift detector reports CLEAN for the first time |
| 23:02 | — | **First unattended drift timer run** — `VERDICT: CLEAN`, 6.3s, under systemd |
| 23:04 | `103696e` | Broken `\&\&` escape fixed in the drift failure handler — **found by reading the journal** |
| 23:31 | `767abd9` | Backup `OnFailure` handler added **deliberately before** the client_id swap |

### 2026-08-04 — hardening, honesty fixes, and the isolation shock

| time | commit | milestone |
|---|---|---|
| 00:55 | `5e73112` | **Off-box leg cut over to the dedicated client_id** (`gdrive` → `gdrive2`) |
| 08:09 | — | **First SCHEDULED run through gdrive2**, unattended, zero retirement notices. Also proved `Persistent=true` on a real miss |
| 10:04 | `18c754c` | **A missing off-box remote now FAILS the run** — the skip-not-fail gap closed |
| 09:34 & 10:01 | — | **`OnFailure=` wiring FIRES for the first time**, twice; the alert's discriminator defect found and fixed |
| 15:11 | `981b7bf` | Root `package-lock.json` identified as a stray and deleted; `/package-lock.json` anchored |
| 15:56 | `3624a7e` | **Three honesty fixes on the `/tenants` card** — status dot, pod count, emoji picker. Schema migration `0003_tenant_logo` applied |
| 20:00 | `7640149` | **SSMRV workload handoff plan** + the baseline it will be judged against |
| 20:09 | `7e9a332` | **Provisioner emits the hardened spec** — 46/46, no cluster contact |
| 20:14 | `6aea103` | **ORDERING HAZARD recorded** — found by asking what a backend restart would arm |
| 20:22 | `a329373` | **ssmrv's container renamed** — exactly one changed leaf, zero downtime |
| 21:36 | `d9516a3` | **Last three Checkov findings closed** — uid 10101, no SA token, seccomp |
| 22:05 | `0ef8166` | **Hardening APPLIED to live ssmrv** — 87/3 → **90 passed / 0 failed**. Downtime measured: 710 samples, 3 failures (0.42%) |
| 22:28 | `c9db3f5` | **⚠ CROSS-TENANT ISOLATION IS NOT ENFORCED** — diagnosed, and the claims it invalidates listed |
| 22:55 | `02f3155` | Failure narrowed to node identity; object churn ruled out |

### 2026-08-05 — root cause, refutation, rollout, and teardown

| time | commit | milestone |
|---|---|---|
| 03:23 | `215d81a` | **Node identity root-caused: two network managers fighting over `wlp2s0`.** The `node-ip` pin withdrawn |
| 03:31 | — | **Isolation observed ENFORCED on boot −3 with the fault fully live** — the measurement that refutes the network fix as the cause |
| 03:45 | `7d6a1e8` | `probe-isolation.sh` + `capture-netpol-state.sh`; CLAUDE.md corrected — enforcement is intermittent. **Trap 3 recorded**: the probe had twice reported NOT ENFORCED against a correctly-enforcing cluster |
| 04:03 | — | **Working-state iptables capture taken**, then a deliberate capture-gated reboot |
| 06:10 | `740e4c5` | **The wlp2s0 fix holds across boots, and is REFUTED as the isolation cause.** Phase 6 closed on the three-boot series |
| 06:46 | `76838e2` | **CI gate 2b** — the Django-emitted spec is scanned for the first time; CI fires on provisioner edits |
| 11:15 | — | **A reboot ARMED the platform. Nobody decided this.** The backend came up at 11:17:22 with the hardened + detached-rollout provisioner loaded |
| 11:40 | `2573246` | **Service patch leaves the request path**, guarded against standalone misuse |
| 11:49 | `a854b54` | Tests prove the guard **REFUSES**, not just that its helper computes False |
| 12:13 | — | **`testing` rolled as a watched rehearsal. "No window at all" DISPROVEN** — ~7s sustained outage |
| 12:30 | `67e8ad2` | The disproof recorded; six tenants placed on HOLD |
| 13:57 | — | **`tilak` rolled with the endpoint watch. Mechanism CONFIRMED rather than inferred.** The flock fires for real for the first time |
| 14:06 | `069b2cd` | Mechanism confirmed, **metric corrected** (quote duration, not rate), tilak off HOLD, five remain. **← last CLAUDE.md update** |
| **14:30** | **`6d8e2d5`** | **TEARDOWN — seven tenants removed in full, four steps each. Only tilak remains.** 21 Terraform state entries removed, `var.tenants` emptied, `REAL_TENANTS -> ['tilak']` |
| 14:47 | — | Node reboots (current boot) |

### 2026-08-06 — today

| time | event |
|---|---|
| 02:04:29 | `nexus-drift` timer run → **CLEAN** |
| 02:06:07 | `nexus-backup` timer run |
| ~02:1x | This document compiled |

---

## APPENDIX — HARD RULES AND THE VERIFICATION STANDARD

These are not documentation, they are operating constraints. Violating them has cost hours.

1. **Back up before editing:** `cp file file.bak` first, always.
2. **No silent failures.** Never swallow exceptions, never fake success. *Past bugs: dead
   `n.ok||n.status` showed green over failed deploys; bare `except:` in kubectl calls returned
   zeros; swallowed 409s meant deploys never rolled pods.*
3. **Never run destructive commands** without showing the exact command first and getting
   confirmation. Prefer saved-plan form for Terraform.
4. **Surgical patches over full-file rewrites.** If a pattern doesn't match, **stop and
   report** — don't write.
5. **systemd units don't inherit the shell environment.** `KUBECONFIG` and `PATH` must be
   declared in the unit file.
6. **Every change ends with a verification command.**
7. **Restart services after changes.**
8. **ConfigMaps: 1MiB limit, mount read-only.**

**Verification standard:** *A capability counts only if it can be proven from a terminal. A
phase is done when verified, not when it looks done.*

**Hard rule #2 inverted — red over green — is just as dangerous.** A false alarm on a security
control burns a maintenance window and teaches everyone to distrust the one probe that can see
the failure. This is not hypothetical: `probe-isolation.sh` twice reported
`*** ISOLATION IS NOT ENFORCED ***` against a cluster that was enforcing correctly, with
`rc=7 code=000` visible in its own output.

**The recurring meta-lesson across this entire project:** almost every serious defect here was
found by **reading output nobody watches** — a journal line, an alert's own text, a plan's JSON
rather than its prose, a card's rendered value — and almost none were found by a test. The
tests that do exist were mostly written *after* the corresponding failure, to stop it
recurring silently.

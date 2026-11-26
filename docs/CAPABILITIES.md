# NEXUS: what works today, and the honest limits

Status as of 2026-11-26 on the SSMRV pilot cluster (app.ssmrvnexus.in). Everything under "Verified" was checked from real command output with a negative control; nothing here is aspirational.

## Verified working
- **Multi-tenant provisioning**: one namespace + one Postgres schema per tenant, own ingress, quota, network policy, HPA (2-10 replicas).
- **Deploy your own image**: any container image (digest-pinned after a Trivy scan gate that blocks CRITICAL/HIGH). Port and health path are per tenant.
- **Build from GitHub** (public repos, Dockerfile at repo root): isolated build in the `builder` namespace (kaniko with no credentials, then a separate skopeo container that alone holds the push token), pushed to a private GHCR package `nexus-build-<tenant>`, then scanned and deployed by digest. Build log streams in the UI. Limits: 10 minutes, 2 CPU, 2 GB, 2 concurrent builds.
- **Private image pull**: only the owning tenant (and the scanner) receive the pull credential; public-image tenants have none (checked).
- **Secrets**: `secret:NAME=value` lines are stored as a Kubernetes Secret, write-only (the API returns names only).
- **Redeploy / edit** (image, port, health path, env, secrets; image changes are re-scanned) and **logs viewer** (admin; current and previous run).
- **Persistent volume** (create-only `volume_gb` 0-20, `volume_path` default /data): survives pod restarts and redeploys (tested), removed with the tenant (tested). Volume tenants run exactly one replica with a Recreate rollout.
- **Optional Postgres database** per tenant (credentials injected as env).
- **Domain config**: NEXUS_BASE_DOMAIN / NEXUS_API_HOST / NEXUS_DASHBOARD_HOST drive allowed hosts, CSRF and CORS; `edge` is reserved; NEXUS_APEX_TENANT maps one tenant to the bare domain + www (host logic unit-tested; real ingress behaviour not yet tested end to end).

## Known limits (say these to buyers)
- Two servers, one site, no SLA. The database lives on one node.
- One container per tenant (no multi-service yet). Postgres is the only database engine.
- Tenant-to-Postgres traffic is not encrypted. The backend DB role still has CREATEROLE.
- Persistent volumes use local-path storage: the requested size is NOT enforced (a tenant can fill the node disk), a volume pins the tenant to one node (node down = tenant down), and volumes are not backed up (backup.sh covers Postgres only).
- Builds: public GitHub repos only, Dockerfile must be at the repo root, branches/tags only (not commit SHAs), the app port is not auto-detected and must be entered by hand. A repo that is missing and a repo that is private give the same clone error.
- The backend can start Jobs in the `builder` namespace, and a Job can mount the registry push secret; a fully compromised backend could therefore push to the build registry (it cannot read the secret directly).
- The scan verdict path can reveal that another tenant's `nexus-build-*` image exists (information leak, low severity).
- Prometheus keeps metrics in memory only. Older tenants still hold env values in plain text (only `secret:` entries are protected).
- Database migrations are a manual step after a backend deploy (`python manage.py migrate_schemas --shared`).
- pilot/deploy.sh builds the frontend with ssmrvnexus.in hard-coded; a second install needs its own build arguments.

## Not yet done
Multi-service tenants, raw TCP/UDP port exposure (needed for Orca Edge agents), single-server installer, orca-tech.in rollout, power meter / real tariff / refreshed cloud prices, re-probe of builder isolation after an orca1 reboot (needs a college visit).

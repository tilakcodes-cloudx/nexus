# NEXUS SSMRV Pilot — captured manifests

These are the manifests of the SSMRV pilot cluster (control-plane `orca1`, worker
`orca`, namespace `nexus`). Originally captured 2026-09-04 when the pilot existed only
in the live cluster; updated 2026-09-17 to reflect the working, hardened state after
Phase 0 Tasks 1–3 and the reachability work.

This repo is the pilot's source of truth, and it is cloned, committed to, and pushed
FROM `orca1` itself — the pilot does not depend on any other machine to operate,
rebuild its manifests, or be redeployed.

## Contents
- `backend-deployment.yaml`  — Django/gunicorn, `ghcr.io/tilakcodes-cloudx/nexus-backend:latest`, :8000.
  Reads `DJANGO_SECRET_KEY` and `DB_PASSWORD` from the `nexus-secrets` Secret; `DB_NAME`/`DB_USER`/`DB_HOST`/`DB_PORT`
  are plain env vars matching the postgres Service. (settings.py reads five separate `DB_*`
  vars via `os.getenv` — NOT `DATABASE_URL`.)
- `frontend-deployment.yaml` — Next.js, `ghcr.io/tilakcodes-cloudx/nexus-frontend:latest`, :3000.
- `postgres-deployment.yaml` — `postgres:16`, :5432. Two objects in this file: a
  `PersistentVolumeClaim` (`postgres-pvc`, 5Gi, `local-path`) and the Deployment
  (`strategy: Recreate` — required for a single ReadWriteOnce volume). `POSTGRES_PASSWORD`
  reads from the same `nexus-secrets` Secret, key `DB_PASSWORD`. `PGDATA` points at a
  subdirectory of the mount (`/var/lib/postgresql/data/pgdata`) to avoid the local-path
  `lost+found`-in-root initdb failure.
- `backend-service.yaml` / `frontend-service.yaml` / `postgres-service.yaml` — ClusterIP.
- `ingress.yaml` — Traefik Ingress routing `app.ssmrvnexus.in` → frontend:3000 and
  `api.ssmrvnexus.in` → backend:8000. Uses k3s's built-in Traefik (`ingressClassName: traefik`).
- `cloudflared-config.yml` — the Cloudflare Tunnel config (tunnel ID + wildcard ingress
  rule forwarding `*.ssmrvnexus.in` → `http://127.0.0.1:80`, i.e. Traefik). Installed as a
  systemd service on `orca1` (`sudo cloudflared --config ... service install`), enabled on
  boot. **Does NOT contain credentials.**
- `nexus-secret.example.yaml` — TEMPLATE ONLY. Shows the shape of the real `nexus-secrets`
  Secret (`DJANGO_SECRET_KEY`, `DB_PASSWORD`). The real Secret is applied directly to the
  cluster and is never committed; `.gitignore` blocks `pilot/nexus-secret.yaml`.

## Public access
Domain `ssmrvnexus.in` (DNS on Cloudflare). Wildcard tunnel routes `*.ssmrvnexus.in` to
Traefik, which routes by hostname per `ingress.yaml`. Live at:
- `https://app.ssmrvnexus.in` — frontend
- `https://api.ssmrvnexus.in` — backend API

## Recreating the tunnel from scratch (credentials are NOT in git, by design)
If the tunnel credentials are ever lost or this is set up on a new machine:

    cloudflared tunnel login
    cloudflared tunnel create ssmrv-pilot
    cloudflared tunnel route dns ssmrv-pilot "*.ssmrvnexus.in"
    # update pilot/cloudflared-config.yml with the new tunnel ID + credentials-file path
    sudo cloudflared --config pilot/cloudflared-config.yml service install
    sudo systemctl start cloudflared

## Recreating the Secret from scratch

    cp pilot/nexus-secret.example.yaml /tmp/nexus-secret.yaml
    # edit /tmp/nexus-secret.yaml, fill in real values (generate with:
    #   python3 -c "import secrets; print(secrets.token_urlsafe(48))"   # DJANGO_SECRET_KEY
    #   python3 -c "import secrets; print(secrets.token_urlsafe(24))"   # DB_PASSWORD
    kubectl apply -f /tmp/nexus-secret.yaml
    rm /tmp/nexus-secret.yaml

If Postgres has already initialized its volume with an old password, the DB password
change requires either an `ALTER ROLE`, or (if the PVC can be safely wiped) deleting and
recreating `postgres-pvc` so Postgres reinitializes with the new value from the Secret.

## RESOLVED — items this file used to list as open (Phase 0 Tasks 1–3, 2026-09-04/17)
1. **Real secrets — DONE.** No placeholder values remain in any Deployment. Verified by
   reading the live pod's env and confirming the placeholder string is absent.
2. **Postgres persistence — DONE.** Moved from `emptyDir` to a 5Gi `local-path` PVC.
   Verified with a negative control: the postgres pod was deliberately deleted and
   recreated, and all 12 tables (including `django_migrations`) were still present
   afterward.
3. **Reachability — DONE.** Traefik Ingress + a Cloudflare Tunnel (systemd service,
   enabled on boot) expose the pilot publicly over HTTPS at `ssmrvnexus.in`.

## STILL OPEN
- **No NetworkPolicy / ResourceQuota.** The pilot has none of the tenant-isolation
  objects the orcab platform's `CLAUDE.md` describes. Do not claim isolation on the
  pilot until these exist and are probe-verified here specifically.
- **Node networking.** `orca1`/`orca` are on campus DHCP, on two different subnets,
  not stable Tailscale IPs. A reboot-survival test of cluster networking has not been
  done.
- **local-path volume is node-pinned.** `postgres-pvc`'s data physically lives on
  whichever node the pod was scheduled to when it first bound (`orca`, the worker, as
  of 2026-09-04). local-path volumes do not follow a pod to a different node.
- **Frontend image not rebuilt.** The committed multi-stage `nexus-frontend/Dockerfile`
  has not been rebuilt into a new GHCR image; the running frontend still uses an older
  build.
- **`orca1` cannot yet build images.** Images are built on a separate machine with
  Docker and pushed to GHCR. `orca1` runs `containerd` (via k3s), not Docker.

## Not committed
`pilot-raw.yaml` (the original uncleaned dump) — superseded, not needed.
`pilot/nexus-secret.yaml` (the real Secret) — gitignored, contains live credentials.
Tunnel credentials (`*.json`, `cert.pem`) — never committed, local to whichever machine
runs the tunnel.

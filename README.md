# NEXUS (SSMRV pilot)

A self-hosted multi-tenant platform on a two-node k3s cluster. A tenant gets its own Kubernetes namespace, Postgres schema, subdomain and login, and can run a static page or its own container image.

- App: https://app.ssmrvnexus.in  API: https://api.ssmrvnexus.in
- Nodes: `orca` (worker), `orca1` (control plane). TLS ends at Cloudflare; a tunnel carries traffic to Traefik. No end-to-end encryption inside the cluster is claimed.
- Stack: Django/DRF + django-tenants, Next.js, Postgres 16, Prometheus, Trivy.

## Deploying a tenant

Dashboard > Tenants. Leave the image blank for a static page, or give a **public** image, the port it listens on (1024-65535), a health path, environment variables (not a secret store) and optionally a Postgres database.

- Custom images are scanned by Trivy running as a Kubernetes Job in the `scanner` namespace. A CRITICAL finding with a fix available is refused. If the scan cannot run, the image is refused. The deployed image is pinned to the digest that was scanned. The default platform image is not gated.
- Tenant pods run non-root (uid 10101), with a read-only root filesystem, no capabilities and no service-account token. Apps must write only to `/tmp`.
- A database option creates role and schema `app_<tenant>` in the platform Postgres (5 connections, 30 s statement timeout, no access to other schemas), with credentials injected from a Secret as `DATABASE_URL` and `PG*`.
- Redeploy: submitting an existing tenant again can change the image (re-scanned; a refused image leaves the running one untouched), port, health path and env. Removed env vars are removed, and the replica count is kept. The database option is create-only.
- Secrets: env lines prefixed `secret:` (or `secret_env` in the API) are stored in a Kubernetes Secret `<tenant>-env`, never in the tenant row or Deployment spec; the API returns names only. Sending `secret_env` replaces the whole set. Tenants created before this keep plain-text env until recreated.
- The injected `DATABASE_URL` uses `sslmode=disable`: the platform Postgres has no SSL, so traffic to it is unencrypted inside the cluster.

## Operating it

- Ship: `pilot/deploy.sh frontend|backend "<string that must exist in the new build>"` builds, pushes, pins the digest on the cluster and in the manifest, and verifies by content. `imageID` does not reliably match the pushed digest, so content is the proof.
- Manifests in `pilot/` are pinned by digest. Do not apply a manifest that says `:latest`.
- Backups: `nexus-backup.timer` runs `pilot/backup.sh` daily at 02:30 UTC. It dumps via `kubectl exec`, restores into a throwaway Postgres, checks table and row counts, keeps 14 copies in `/var/backups/nexus` (root-owned, on `orca1`). A failed check exits non-zero and keeps nothing.
- Restore: `pg_restore --no-owner` a dump from `/var/backups/nexus` into an empty database.
- Infrastructure page actions (scale, surge, kill pod) work only inside tenant namespaces, through a per-namespace RoleBinding.

## Evidence (what was actually measured)

- Cross-tenant isolation after a reboot of `orca`, two tenants spread over both nodes: own Service 200; cross-tenant Service and pod IP and the reverse direction all connection refused (rc 7).
- Postgres NetworkPolicy: a labelled namespace connects, an unlabelled one is refused.
- Role isolation: a tenant login is refused on platform tables, other tenants' schemas, `public`, role creation, and its 6th connection.
- Crash recovery: `pkill -9 postgres` on `orca` recovers with the fix below, and a reboot of `orca` came back on its own.

## Finding: AppArmor and Postgres crash recovery

The default containerd AppArmor profile denied the postmaster's signal to its checkpointer, so after an unclean shutdown Postgres died with `could not signal for checkpoint: Permission denied` and stayed in recovery. The Postgres container now runs `appArmorProfile: Unconfined` (pod is still non-root and NetworkPolicy-sealed).

## Known limits

- Two servers in one site, no SLA. The database and its volume are on one node.
- Each dump is also copied to `orca` (restricted rsync key, checksum-verified), which holds the Postgres volume too, so losing both machines or the site loses everything. Restoring one tenant alone is untested.
- The backend connects to Postgres as `nexus_app` (CREATEROLE, not a superuser), so a compromise cannot run programs or read server files, but it can still create roles. Restart the backend after any database role or ownership change. Postgres 16 needs `GRANT <role> TO nexus_app WITH SET TRUE` when creating tenant roles.
- `orca1` (control plane) has never been rebooted. Isolation has not been re-probed after an `orca1` reboot.
- Cost page: hardware Rs 40,000 over 24 months, Rs 8/kWh, 80 W assumed (not measured), AWS prices dated 2026-08-03. Prometheus history is in memory and lost on restart.
- GitHub token expiry dates were never checked directly.
- Only public images can be scanned.

## Pitfalls

Never type `<...>` placeholders into a shell. Run node-specific commands on the right node (the repo lives on `orca1`).

History of the earlier Terraform-based design: see git history and CLAUDE.md.

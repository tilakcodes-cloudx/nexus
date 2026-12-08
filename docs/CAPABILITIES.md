# NEXUS: what works today, and the honest limits

Status as of 2026-12-08 on the SSMRV pilot cluster (app.ssmrvnexus.in). Everything under "Verified" was checked from real command output with a negative control; nothing here is aspirational.

## Verified working
- **Multi-tenant provisioning**: one namespace + one Postgres schema per tenant, own ingress, quota, network policy, HPA (2-10 replicas).
- **Deploy your own image**: any container image (digest-pinned after a Trivy scan gate that blocks CRITICAL/HIGH). Port and health path are per tenant.
- **Build from GitHub** (public repos, Dockerfile at repo root): isolated build in the `builder` namespace (kaniko with no credentials, then a separate skopeo container that alone holds the push token), pushed to a private GHCR package `nexus-build-<tenant>`, then scanned and deployed by digest. Build log streams in the UI. Limits: 10 minutes, 2 CPU, 2 GB, 2 concurrent builds.
- **Private image pull**: only the owning tenant (and the scanner) receive the pull credential; public-image tenants have none (checked).
- **Secrets**: `secret:NAME=value` lines are stored as a Kubernetes Secret, write-only (the API returns names only).
- **Redeploy / edit** (image, port, health path, env, secrets; image changes are re-scanned) and **logs viewer** (admin; current and previous run).
- **Persistent volume** (create-only `volume_gb` 0-20, `volume_path` default /data): survives pod restarts and redeploys (tested), removed with the tenant (tested). Volume tenants run exactly one replica with a Recreate rollout.
- **Multi-service tenants** (up to 6 extra services; 8 extra replicas and 40 GB of extra volumes in total): each extra is its own pod with the same hardening as the main app (uid 10101, read-only root, capabilities dropped, no service-link variables), reachable by name inside the tenant (`http://name:port`). Per-service volumes are create-only and survive a pod kill; removing a service deletes its pod and Service but keeps its volume. Other namespaces cannot reach the extras (tested with an open-internet control). Managed from the dashboard (rows with name, port, replicas, image, env, volume) including pre-fill on redeploy. Removal of the tenant removes everything (tested).
- **Raw TCP/UDP port exposure** (platform admins only; up to 4 per service; public ports must be inside NEXUS_TCP_PORTS, default 31000-31999, and unique across tenants): a LoadBalancer Service `<name>-pub` (k3s servicelb) opens the port on every node, and an additive NetworkPolicy `tcp-expose` admits only that tenant's servicelb pods on exactly those ports. Tested: reachable from a second machine over Tailscale, the internal HTTP port is not exposed, a pod in another namespace is still blocked, bad requests are refused with readable reasons (port outside the range, duplicate port, reserved `-pub` name), and turning it off from the dashboard removes the Service, policy and servicelb pods while keeping the service and its volume. The backend role may update or delete only the policy named `tcp-expose`, never the deny policy.
- **Remote reboot safety**: after a full orca1 reboot the site returned on its own and builder/tenant isolation probes held (re-probed).
- **Optional Postgres database** per tenant (credentials injected as env).
- **Domain config**: NEXUS_BASE_DOMAIN / NEXUS_API_HOST / NEXUS_DASHBOARD_HOST drive allowed hosts, CSRF and CORS; `edge` is reserved; NEXUS_APEX_TENANT maps one tenant to the bare domain + www (host logic unit-tested; real ingress behaviour not yet tested end to end).

## College submissions (NEXUS_SUBMISSIONS=on; verified end to end on the pilot)
- **Public flow**: students submit a project at /submit (title, repo, branch, name, email, roll number, department) and get a private status link. Students have no hosting access. Limits: 3 submissions per email per 24 h, 200 waiting, honeypot field. A project can be hosted only if the student dockerized it.
- **Dockerfile rule**: the repo must have a Dockerfile at the root with a literal `EXPOSE <port>`, 1024-65535, checked on GitHub at submit time; refusals say what to add. NEXUS never generates Dockerfiles. /submit/rules has copy-ready templates; the static-site template was verified end to end (student site live), a Flask template is not yet tested.
- **Review queue** (admin): approve, reject, ask for changes (a note is required for reject and changes), archive.
- **One-click hosting**: build from GitHub, then the Trivy scan gate (refuses CRITICAL findings that have a fix), then create the tenant, then link it to the submission. The port is prefilled from the Dockerfile. A name-taken guard stops a new project from overwriting a live site.
- **Showcase** (/showcase, public): Live projects whose site still exists; no email, roll number or review notes. Visitors can report a site (reason 10-500 characters; 5 reports per person per day; 20 open per site; 500 open overall; the IP is stored only as a salted hash). Open reports show under the Live card with a Dismiss button; archiving a submission closes its reports.
- **Take down**: deletes the site and archives the submission with a note. It runs the same teardown code as the Delete button (namespace, domains, users, app database, schema).
- **Site cap**: NEXUS_MAX_SITES (15 on the pilot, 0 = no cap) refuses new sites over the limit at build start and at create; redeploying an existing site is never blocked.
- **Expiry**: NEXUS_SITE_TTL_DAYS (180 on the pilot, 0 = never). A site gets an expiry date when it goes live; Renew adds another period; the CronJob `expire-sites` (02:30 India time, real mode) takes expired sites down and archives them as "Expired". Verified with throwaway rows and a throwaway tenant through a real job pod; no real site has expired yet. Sites that went live before the feature existed have no date until Renew is pressed.
- **Audit log**: append-only record of reviews, hosting, renew, report dismissals, tenant create and delete, and expiry runs (who, what, when, note), shown at /submissions/audit. A failed audit write is logged and never blocks the action.
- **Backups**: the platform database is dumped nightly (02:30 UTC, systemd timer), restore-tested in a throwaway Postgres (table and row counts compared with the live database), copied to a second machine with a checksum comparison, 14 copies kept. A roles dump (tenant database logins) is made with it. Platform secrets are backed up by hand to a passphrase-encrypted file (pilot/backup-secrets.sh).

## Known limits (say these to buyers)
- Two servers, one site, no SLA. The database lives on one node.
- Postgres is the only database engine. Extra services share the tenant's secrets and database credentials, do not autoscale, and are scanned when deployed.
- Tenant-to-Postgres traffic is not encrypted. The backend DB role still has CREATEROLE.
- Persistent volumes use local-path storage: the requested size is NOT enforced (a tenant can fill the node disk), a volume pins the tenant to one node (node down = tenant down), and volumes are not backed up (the nightly backup covers the Postgres database and its roles only).
- Raw ports: a port is reachable from the internet only if the node has a public IP (the college cluster has none: LAN and Tailscale only). Traffic arrives through the servicelb pods, so the client's source address is probably not preserved (not yet measured); anything that depends on client IPs will need checking. Raw TCP is not encrypted unless the app does TLS itself. Port uniqueness is checked per request, not locked (two admins submitting at the same instant could collide). The node cannot reach its own LAN address on an exposed port; use the Tailscale address or another machine to test.
- Builds: public GitHub repos only, Dockerfile must be at the repo root, branches/tags only (not commit SHAs), in the admin Build form the app port is entered by hand; in the submissions flow it is prefilled from the Dockerfile EXPOSE line. A repo that is missing and a repo that is private give the same clone error.
- The backend can start Jobs in the `builder` namespace, and a Job can mount the registry push secret; a fully compromised backend could therefore push to the build registry (it cannot read the secret directly).
- The scan verdict path can reveal that another tenant's `nexus-build-*` image exists (information leak, low severity).
- Prometheus keeps metrics in memory only. Older tenants still hold env values in plain text (only `secret:` entries are protected).
- Database migrations are a manual step after a backend deploy (`python manage.py migrate_schemas --shared`).
- pilot/deploy.sh builds the frontend with ssmrvnexus.in hard-coded; a second install needs its own build arguments.
- EXPOSE must be a literal number. `EXPOSE $PORT` and similar are refused.
- No email anywhere. Students must keep their private status link; nobody is emailed about reviews, reports or expiry. Expiry and takedown delete the hosted site; the student's GitHub repo is the only copy of the code.
- No alerting: nothing tells the admin when a backup fails (systemd records it) or when a hosted site goes down.
- Disaster recovery has not been rehearsed end to end (new server from backups and the secrets file). The nightly restore test does not yet load the roles file. Secrets are backed up only when the admin runs the script by hand.
- Reports are not moderated automatically; the admin dismisses them or takes the site down.

## Not yet done
Single-server installer, orca-tech.in rollout, Orca Edge and the landing page as NEXUS tenants (including measuring client source addresses on exposed ports), alerts for failed backups and down sites, a full disaster-recovery rehearsal, power meter / real tariff / refreshed cloud prices.

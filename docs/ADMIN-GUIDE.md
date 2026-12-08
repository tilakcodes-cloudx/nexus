# NEXUS admin guide

For the person who runs NEXUS for a college. Written from what was actually run on the SSMRV pilot; anything not yet tested says so. The honest limits are in `docs/CAPABILITIES.md`.

## How it works
Students build websites and submit them at `/submit`. Students have no hosting access. You review the submissions and host the useful ones. A project can be hosted only if the student has dockerized it: a Dockerfile at the repo root with a literal `EXPOSE <port>` line, port 1024-65535. NEXUS never writes a Dockerfile for anyone. The student-facing instructions are at `/submit/rules`.

## Your routine (about 5 minutes a day)
1. Sign in and open **Submissions**. There is a tab for each status: submitted, needs changes, approved, live, rejected, archived.
2. **Submitted**: open the repo and decide. *Approve*, *Ask for changes* (note required) or *Reject* (note required). The student sees your note on their private status link.
3. **Approved**: press **Host this project**. The port is prefilled from the Dockerfile; choose a site name (lowercase letters and digits). NEXUS builds from GitHub, scans the image, creates the site and marks the submission Live. A build takes a few minutes and its log shows in the card. **Mark live (already hosted)** links a site you created by hand.
4. **Live**: *Open site*, *Renew*, *Take down site*, *Archive*. Visitor reports appear under the card with a *Dismiss* button.
5. Open **AUDIT LOG** now and then to see who did what.

## When hosting is refused
| Message (shortened) | Meaning | What to do |
|---|---|---|
| The Dockerfile has no EXPOSE line | The student did not name the port the app listens on | Ask for changes: add `EXPOSE 8080` (or their port, 1024 or higher) |
| Scan refused: CRITICAL ... fix available | The base image has a serious known vulnerability that an update fixes | Ask the student to upgrade the packages in the Dockerfile (for example `apk update && apk upgrade`) or use a newer base image |
| Already a site with that name | NEXUS will not overwrite a live site | Choose another site name, or take the old site down first |
| The platform has reached its limit of N sites | `NEXUS_MAX_SITES` reached | Take a site down, or raise the limit (see Settings) |
| Build failed | Almost always a Dockerfile error | Read the end of the build log in the card and ask the student to fix it |

## Taking down, expiry and renewing
- **Take down site** deletes the site completely (its namespace, database schema and database login) and archives the submission with the note "Taken down by the admin." The student's code stays in their own GitHub repository.
- **Expiry**: every site gets an expiry date when it goes live (`NEXUS_SITE_TTL_DAYS`, 180 on the pilot, 0 = never). The card shows "Expires <date> (N days left)". **Renew** adds another period on top of the remaining time. Sites that went live before this feature existed have no date until you press Renew.
- A nightly job (`expire-sites`, 02:30 India time) takes expired sites down and archives them as "Expired on <date>". Nobody is emailed first (NEXUS has no email), so renew what is worth keeping.
- Check the job: `kubectl get cronjob -n nexus expire-sites`. Pause it: `kubectl patch cronjob expire-sites -n nexus -p '{"spec":{"suspend":true}}'`. For a dry run that only lists, set `EXPIRE_ARGS` to `""` in `pilot/expire-sites-cronjob.yaml` and apply it; `"--apply"` is the real mode.

## Showcase, reports and audit log
- `/showcase` is public and lists Live projects whose site still exists. Each card has **Report this site** (reason 10-500 characters, an optional contact; 5 reports per person per day).
- Open reports show under the Live card. **Dismiss** closes one; taking down or archiving the project closes them all.
- The audit log (Submissions, AUDIT LOG) lists the 200 newest actions: reviews, hosting, renewals, report dismissals, site creation and deletion, and expiry runs. It cannot be edited from the interface.

## Settings (environment variables on the backend)
Set them in `pilot/backend-deployment.yaml`, and also with `kubectl set env -n nexus deploy/backend NAME=value` for immediate effect. Keep the two in step.

| Name | Pilot value | Meaning |
|---|---|---|
| `NEXUS_SUBMISSIONS` | on | Turns the whole student submission feature on or off |
| `NEXUS_MAX_SITES` | 15 | Most sites that may exist at once; 0 = no limit |
| `NEXUS_SITE_TTL_DAYS` | 180 | Days a site stays up before expiry; 0 = never. Also set in `pilot/expire-sites-cronjob.yaml`: keep both the same |
| `NEXUS_REQUIRE_EXPOSE` | on (default) | Refuse submissions whose Dockerfile has no valid EXPOSE port |
| `NEXUS_SUBMISSION_EMAIL_DOMAINS` | not set | If set, only these email domains may submit |
| `NEXUS_BASE_DOMAIN` | ssmrvnexus.in | The domain sites are created under |

## Backups
- **Every night at 02:30 UTC** (`nexus-backup.timer`) the platform database is dumped, restored into a throwaway Postgres, and its table and row counts are compared with the live database. Only then is the dump kept: 14 copies in `/var/backups/nexus`, and a copy on a second machine, verified by checksum. A roles file (the logins of tenant databases) is made with it.
- **Check it** (suggested weekly): `systemctl status nexus-backup.service` should show `status=0/SUCCESS`. A failed run is recorded there; nothing sends you a message.
- **Platform secrets** are backed up by hand, only when they change: run `pilot/backup-secrets.sh`, choose a passphrase, and keep the resulting `.gpg` file and the passphrase OFF this server. Without it a restored database cannot be unlocked.
- **Not backed up**: persistent volumes of tenants, and the Kubernetes objects of the sites themselves. Student code lives in GitHub and built images in the registry.

## Restore outline (NOT yet rehearsed end to end; the nightly test only proves the dump restores)
1. On the replacement server install k3s and apply the manifests in `pilot/` (namespaces, RBAC, Postgres).
2. Recreate the secrets before the pods: `gpg --decrypt nexus-secrets-<date>.yaml.gpg | grep -v -E '^  (uid|resourceVersion|creationTimestamp):' | kubectl apply -f -`
3. When Postgres is ready, load the roles: `kubectl exec -i -n nexus deploy/postgres -- sh -c 'psql -U "$POSTGRES_USER" -h 127.0.0.1 -d postgres' < nexus-roles-<stamp>.sql` ("role already exists" for the main user is expected).
4. Load the data: `kubectl exec -i -n nexus deploy/postgres -- sh -c 'pg_restore -U "$POSTGRES_USER" -h 127.0.0.1 -d "$POSTGRES_DB" --clean --if-exists' < nexus-db-<stamp>.dump`
5. Start the backend and frontend, then check the Submissions queue.
6. Hosted sites are not in the backup: their database rows come back but their Kubernetes namespaces do not. Plan to take each stale Live site down and host it again from the queue (their images are still in the registry). This step is untested.

## Operating notes
- Deploy: `pilot/deploy.sh backend "<text that appears in the new code>"` (or `frontend`) builds, rolls out and checks that the text is really in the running pod.
- After a backend deploy that adds a migration: `python manage.py migrate_schemas --shared` inside the backend pod. Until then the pages that use the new table fail.
- Namespaces: `nexus` (platform), `tenant-<name>` (one per site), `builder` (builds), `scanner`, `monitoring`.
- Not monitored: there is no alert for a failed backup or a site that is down.

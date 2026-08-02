# Off-box backup target — Google Drive

**Status: CONFIGURED AND WORKING as of 2026-08-02.**
Remote `gdrive`, scope `drive.file`. Proven by a real run: three files uploaded,
sizes and sha256 verified identical to the local copies.

---

## Why Drive and not R2

R2 was specced first and written up in full. It was abandoned at the credential
step: creating an R2 bucket needs a Cloudflare account **with a payment method
attached**, and none was available. Drive is free with no card.

Sizing: ~730 KB per run x 14 days retention = **~10 MB steady state**, against
Drive's **15 GB** free tier. That is under 0.07% of the allowance. Expected cost
**£0**, and unlike the R2 plan there is no card and no billing relationship at
all.

R2 remains a reasonable future option if a card becomes available — the script
needs only a remote-name change (see "Retargeting" below).

---

## Current configuration

```
[gdrive]
type       = drive
scope      = drive.file
team_drive =
```

`~/.config/rclone/rclone.conf`, mode `600`.

**`drive.file` scope is deliberate and narrower than full `drive` access.** rclone
can only see and touch files it created itself. Consequences to know:

- `rclone lsd gdrive:` returns **nothing** at top level. **This is correct, not a
  failure.** Do not widen the scope to "fix" it.
- `rclone ls gdrive:nexus-backups/` works fine, because rclone created that folder.
- If the OAuth grant is ever revoked, the backup's off-box leg fails loudly (the
  script `fail`s the run) rather than silently skipping.

---

## ⚠ Known follow-up: the shared client_id is being retired

Every call prints:

```
NOTICE: gdrive: This remote uses rclone's shared Google Drive client_id, which is
being retired and will stop working during 2026. Create your own client_id to
avoid interruption: https://rclone.org/drive/#making-your-own-client-id
```

**Accepted for now. Not urgent, but it has a deadline.** When the shared client_id
is withdrawn, the off-box copy starts failing — loudly: `rclone copy` errors, the
script `fail`s, the `.ok` marker is not written, and the systemd unit goes to
`failed`. It will not quietly stop backing up.

Fix, when convenient:
1. Google Cloud Console → new project → enable the Drive API
2. Create an **OAuth client ID** (Desktop app)
3. `rclone config` → edit the `gdrive` remote → set `client_id` and `client_secret`
4. Re-authorise; confirm the NOTICE is gone and `rclone ls gdrive:nexus-backups/`
   still lists prior runs

Operational detail worth keeping: **that NOTICE goes to stderr**, verified
empirically. The script's file-count gate (`rclone ls ... | wc -l`) redirects
`2>/dev/null` precisely so the warning cannot be counted as a file. If that
redirect is ever removed, a short upload could satisfy the `>= 3` check on the
strength of a warning line.

---

## Verifying it still works

```
~/.local/bin/rclone listremotes                    # expect: gdrive:
~/.local/bin/rclone ls gdrive:nexus-backups/       # expect: 3 files per run dir
```

Check the newest run made it off-box:
```
TS=$(ls -1 ~/nexus-backups | tail -1)
grep offbox ~/nexus-backups/$TS/MANIFEST.txt       # expect: gdrive:nexus-backups/<TS>/ (3 files)
```

Byte-level confirmation, not just size:
```
~/.local/bin/rclone cat gdrive:nexus-backups/$TS/nexus_core-$TS.dump | sha256sum
grep "\.dump" ~/nexus-backups/$TS/MANIFEST.txt
```
The two hashes must match. They did on 2026-08-02 (`9e2f94f9ccbeb35d…`), with a
negative control confirming a *different* run's dump hashes differently — so the
check can actually detect a mismatch.

---

## Retargeting to a different remote

Nothing in `backup-nexus.sh` is backend-specific. The only rclone verbs used are
`listremotes`, `copy` and `ls` — there is no `--s3-*`, `--endpoint`, provider or
region flag anywhere in the script. To move to R2, S3, Backblaze, a USB mount, or
anything else rclone supports:

1. `rclone config` — create the remote
2. Set `RCLONE_REMOTE` (default `gdrive`) and `RCLONE_PATH` (default
   `nexus-backups`) at the top of the script, or override them in the environment

The `>= 3 files landed` assertion and the manifest re-push work identically on any
backend.

---

## Retention

Local: 14 days, pruned by the script.

Drive: **no automatic expiry is configured.** Unlike R2's bucket lifecycle rules,
this needs either a manual clear-out or an `rclone delete --min-age 14d` step. At
~730 KB/run it would take **years** to trouble a 15 GB tier, so this is logged as a
known difference rather than a problem. If it ever matters:

```
~/.local/bin/rclone delete --min-age 14d gdrive:nexus-backups/
~/.local/bin/rclone rmdirs --leave-root gdrive:nexus-backups/
```

Deliberately **not** in the automated script: a job that deletes remote data is a
job that can delete the wrong remote data, and the whole point of the off-box copy
is that it survives mistakes made on this box.

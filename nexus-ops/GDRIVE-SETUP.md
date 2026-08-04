# Off-box backup target — Google Drive

**Status: CONFIGURED AND WORKING. Remote is `gdrive2` as of 2026-08-04.**
Scope `drive.file`, on a **dedicated OAuth client_id**. Proven by a real
unattended timer run (`20260804-080929Z`): **four** files uploaded, exit 0, and
zero client_id-retirement notices.

Two things changed after the original 2026-08-02 setup, and both are easy to trip
over when reading older notes:
- **The remote is `gdrive2`, not `gdrive`** — the client_id migration, below.
  `[gdrive]` still exists in rclone.conf on purpose, pending cleanup ~2026-08-18.
- **A run is FOUR files, not three** — `nexus.tfstate` joined the backup set on
  2026-08-03 (commit 3fcdab0) and `EXPECT_FILES` went 3 -> 4 in the same change.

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

Both remotes are present. **`gdrive2` is the live one**; `[gdrive]` is retained
only until retention rolls past its last upload (see "client_id migration").

```
[gdrive]                          [gdrive2]        <- LIVE
type          = drive             type          = drive
scope         = drive.file        scope         = drive.file
token         = <redacted>        token         = <redacted>
team_drive    =                   client_id     = <redacted>   <- dedicated
                                  client_secret = <redacted>
                                  team_drive    =
```

`~/.config/rclone/rclone.conf`, mode `600`. The `client_id`/`client_secret` pair
is what distinguishes the two — `[gdrive]` has neither, so it falls back to
rclone's shared (retiring) client. **Secrets live only in that 0600 file and are
deliberately not reproduced here.**

**`drive.file` scope is deliberate and narrower than full `drive` access.** rclone
can only see and touch files it created itself. Consequences to know:

- `rclone lsd gdrive2:` returns **nothing** at top level. **This is correct, not a
  failure.** Do not widen the scope to "fix" it.
- `rclone ls gdrive2:nexus-backups/` works fine, because rclone created that folder.
- If the OAuth grant is ever revoked, the backup's off-box leg fails loudly (the
  script `fail`s the run) rather than silently skipping.
- **Each remote sees only ITS OWN uploads.** `gdrive2` cannot read anything
  `gdrive` uploaded before the cutover, and vice versa. This is the single reason
  `[gdrive]` cannot simply be deleted today — see the migration section.

**One gap this scope does NOT cover, worth knowing.** If the configured remote is
missing from rclone.conf entirely — deleted, renamed, or a typo in `RCLONE_REMOTE`
— the script does **not** fail. It logs `off-box: SKIPPED` and
`THIS BACKUP EXISTS ONLY ON THIS DISK`, writes `offbox: NOT CONFIGURED — local
only` into the manifest, and **exits 0 with the `.ok` marker written**. So the
run counts as a success and the OnFailure handler never fires. A revoked *token*
fails loudly; a missing *remote* does not. Grep the manifest, not the exit code:

```
grep offbox ~/nexus-backups/$(ls -1 ~/nexus-backups | tail -1)/MANIFEST.txt
```

---

## client_id migration — DONE 2026-08-04 (commit 5e73112), one step pending

The original setup used rclone's **shared** Google Drive client_id, which Google
is retiring **during 2026**. Every call printed a NOTICE saying so, and when it
went the off-box leg would have started failing. That was the one item able to
silently un-close an otherwise-proven Phase 4, so it was migrated.

The off-box leg now runs on a **dedicated OAuth client_id** via remote `gdrive2`
— same Drive account, same `drive.file` scope. The script diff was **one word**:
`RCLONE_REMOTE="${RCLONE_REMOTE:-gdrive2}"` (backup-nexus.sh:55).

**Steps 1-7, done and proven:**
1. Google Cloud Console → new project → Drive API enabled
2. **OAuth client ID** (Desktop app) created
3. `gdrive2` built as a **PARALLEL** remote — `[gdrive]` was never edited in
   place, so rollback never depended on an undo
4. `[gdrive]` proven untouched by diff (only drift: an `access_token` rclone
   refreshed during the 00:13 run, an hour before gdrive2 existed;
   `refresh_token`, `type`, `scope`, `team_drive` all unchanged)
5. Round-trip integrity on gdrive2 — 4 KB random written, read back with
   `rclone cat`, sha256 matched, then purged and confirmed gone
6. A **full** backup run via `RCLONE_REMOTE=gdrive2` env override with the script
   untouched (`20260804-005335Z`, 4/4 files off-box, `.ok` written, exit 0)
7. Default flipped in the script and committed

**Step 8 — PENDING until ~2026-08-18: remove `[gdrive]` and revoke its token.**

```
rclone config delete gdrive     # then revoke at myaccount.google.com/permissions
```

**Do NOT do this early.** Under `drive.file` each remote sees only files it
created, so `gdrive2` cannot read `gdrive`'s uploads — deleting `[gdrive]` now
would orphan every still-in-retention backup taken before the cutover. The last
`gdrive` upload was `20260804-001359Z`; 14-day retention rolls past it around
**2026-08-18**, and only then is it safe.

When doing it, **verify `[gdrive2]` survived** — a typo that removes the live
remote does not fail any backup, it silently downgrades every future run to
local-only (see the gap noted above):

```
rclone listremotes                                    # expect gdrive2: still present
sudo systemctl start nexus-backup.service             # then check the manifest:
grep offbox ~/nexus-backups/$(ls -1 ~/nexus-backups | tail -1)/MANIFEST.txt
```

**Rollback** is one word — set the default back, or `RCLONE_REMOTE=gdrive` in the
environment. Both verified to resolve correctly (while `[gdrive]` still exists).

Operational detail worth keeping even though the NOTICE is gone: **it went to
stderr**, verified empirically. The script's file-count gate
(`rclone ls ... | wc -l`) redirects `2>/dev/null` precisely so a warning cannot be
counted as a file. **Keep that redirect** — it now guards against any future
stderr chatter, not just the retirement notice.

---

## Verifying it still works

```
~/.local/bin/rclone listremotes                    # expect: gdrive: and gdrive2:
~/.local/bin/rclone ls gdrive2:nexus-backups/      # expect: 4 files per run dir
```

Check the newest run made it off-box:
```
TS=$(ls -1 ~/nexus-backups | tail -1)
grep offbox ~/nexus-backups/$TS/MANIFEST.txt       # expect: gdrive2:nexus-backups/<TS>/ (4 files)
```
**This grep is the real check, not the exit code** — a missing remote skips the
off-box leg without failing the run, and only the manifest records that.

Byte-level confirmation, not just size:
```
~/.local/bin/rclone cat gdrive2:nexus-backups/$TS/nexus_core-$TS.dump | sha256sum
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
2. Set `RCLONE_REMOTE` (default `gdrive2`) and `RCLONE_PATH` (default
   `nexus-backups`) at the top of the script, or override them in the environment

The `EXPECT_FILES` assertion (currently **4**) and the manifest re-push work
identically on any backend. **If the backup set ever gains a fifth file, raise
`EXPECT_FILES` in the same commit** — leaving it low lets a run that silently
dropped a file still pass.

The gdrive -> gdrive2 cutover is itself the worked example: env-override proof
first, then a one-word default change, with the old remote left intact for
rollback.

---

## Retention

Local: 14 days, pruned by the script.

Drive: **no automatic expiry is configured.** Unlike R2's bucket lifecycle rules,
this needs either a manual clear-out or an `rclone delete --min-age 14d` step. At
~730 KB/run it would take **years** to trouble a 15 GB tier, so this is logged as a
known difference rather than a problem. If it ever matters:

```
~/.local/bin/rclone delete --min-age 14d gdrive2:nexus-backups/
~/.local/bin/rclone rmdirs --leave-root gdrive2:nexus-backups/
```

Note this only ever reaches `gdrive2`'s own uploads. Pre-cutover runs sit under
`[gdrive]` and are invisible to `gdrive2`; they go away with step 8 of the
migration, when that remote and its token are removed.

Deliberately **not** in the automated script: a job that deletes remote data is a
job that can delete the wrong remote data, and the whole point of the off-box copy
is that it survives mistakes made on this box.

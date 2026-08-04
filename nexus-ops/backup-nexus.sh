#!/usr/bin/env bash
# ===========================================================================
#  NEXUS backup — Phase 4, tier 1 (local) + tier 2 (off-box to Google Drive)
# ---------------------------------------------------------------------------
#  WHAT THIS PROTECTS, and why it is only one database:
#
#  Verified 2026-08-02 by md5 comparison across all 8 tenants: every tenant's
#  site content lives in `public.tenants_tenant.site_html`, and the k8s
#  ConfigMaps are DERIVED from it. So a dump of nexus_core captures every
#  tenant's site — including tilak's 564,743-byte game, which exists nowhere
#  in git. Tenant workloads have NO PersistentVolumes and write no disk state.
#  One 16 MB database is essentially all the irreplaceable state on this box.
#
#  DELIBERATELY NOT COVERED (see CLAUDE.md "Known gaps"):
#    - Prometheus TSDB (5Gi PV) — metrics history, not recreatable, accepted.
#    - k3s SQLite datastore — root-owned; everything in it is reconstructable
#      from Terraform + the provisioner + this dump.
#
#  NO SILENT FAILURES (hard rule #2). Every step is checked; the script exits
#  non-zero and leaves NO ".ok" marker if anything fails. A dump file existing
#  is not success — success is the manifest plus a passing pg_restore -l.
# ===========================================================================
set -Eeuo pipefail

BACKUP_DIR="${BACKUP_DIR:-/home/orcab/nexus-backups}"
RETENTION_DAYS="${RETENTION_DAYS:-14}"
PG_CONTAINER="${PG_CONTAINER:-nexus_postgres}"
PG_DB="${PG_DB:-nexus_core}"
PG_USER="${PG_USER:-nexus_admin}"
ENV_FILES=(/home/orcab/nexus/backend/.env /home/orcab/nexus/infra/compose/.env)
# Terraform state. NOT covered by anything else: `*.tfstate` is gitignored, so
# this file exists in exactly one place on one laptop, and every local .bak of
# it sits on the same disk. Losing it does not lose the cluster, but it orphans
# every Terraform-managed resource — a later apply from empty state tries to
# CREATE ssmrv's 8 resources and 16 netpol/quotas that already exist, and
# collides on all of them. Cheap to carry (~85 KB), expensive to reconstruct.
TFSTATE_FILE="${TFSTATE_FILE:-/home/orcab/nexus/terraform/nexus.tfstate}"
# Off-box target is Google Drive, NOT R2 — R2 was blocked on having no payment
# method. `RCLONE_PATH` is a Drive FOLDER, not an S3 bucket; the name changed
# from RCLONE_BUCKET to stop the S3 vocabulary implying S3 semantics.
# Nothing below is backend-specific: `rclone copy` and `rclone ls` take the same
# arguments for drive as for s3, and no --s3-* / --endpoint / provider flag is
# passed anywhere in this script. Retargeting is a remote-name change only.
# CUTOVER 2026-08-04: gdrive -> gdrive2. `gdrive` used rclone's SHARED Google
# Drive client_id, which Google is retiring during 2026 — every run printed a
# NOTICE saying so, and when it goes the off-box leg fails. `gdrive2` is the
# same Drive account and the same `scope=drive.file`, but on a DEDICATED OAuth
# client_id. Proven before this line changed: a full backup run with
# RCLONE_REMOTE=gdrive2 as an env override landed 4/4 files with zero
# retirement notices (20260804-005335Z).
# ROLLBACK is this one word — `[gdrive]` is still in rclone.conf, untouched.
# Do not delete it until the 14-day retention window has rolled over, or the
# older off-box backups become unreadable: with scope=drive.file each remote
# can only see files IT created, so gdrive2 cannot see gdrive's uploads.
RCLONE_REMOTE="${RCLONE_REMOTE:-gdrive2}"
RCLONE_PATH="${RCLONE_PATH:-nexus-backups}"
RCLONE_BIN="${RCLONE_BIN:-/home/orcab/.local/bin/rclone}"
RCLONE_CONF="${RCLONE_CONF:-/home/orcab/.config/rclone/rclone.conf}"

TS="$(date -u +%Y%m%d-%H%M%SZ)"
STAMP_DIR="${BACKUP_DIR}/${TS}"
LOG_TAG="nexus-backup"

log()  { printf '[%s] %s\n' "$(date -u +%FT%TZ)" "$*"; }
fail() { printf '[%s] FATAL: %s\n' "$(date -u +%FT%TZ)" "$*" >&2; exit 1; }

trap 'fail "aborted at line $LINENO (command: $BASH_COMMAND)"' ERR

log "=== NEXUS backup ${TS} ==="
mkdir -p "$STAMP_DIR"
chmod 700 "$BACKUP_DIR" "$STAMP_DIR"

# --- 1. Postgres dump ------------------------------------------------------
# Custom format (-Fc): compressed, and pg_restore can extract a SINGLE schema
# into a scratch database without touching anything live. That selectivity is
# what makes the restore test possible, so do not "simplify" this to plain SQL.
#
# No password is passed: `docker exec` reaches postgres over the local socket,
# which pg_hba in the postgres:16 image serves with `local all all trust`.
# If that ever changes this fails loudly with an auth error rather than
# producing an empty dump.
DUMP="${STAMP_DIR}/nexus_core-${TS}.dump"
log "pg_dump ${PG_DB} -> $(basename "$DUMP")"
docker exec "$PG_CONTAINER" pg_dump -U "$PG_USER" -Fc --no-password "$PG_DB" > "$DUMP" \
  || fail "pg_dump failed"

[ -s "$DUMP" ] || fail "dump file is empty"

# A dump that exits 0 but cannot be listed is corrupt. Check the archive's
# table of contents, and assert it actually contains schemas — an empty but
# well-formed archive would otherwise pass.
SCHEMA_COUNT="$(docker exec -i "$PG_CONTAINER" pg_restore -l < "$DUMP" | grep -c '^; ' || true)"
TOC_LINES="$(docker exec -i "$PG_CONTAINER" pg_restore -l < "$DUMP" | grep -cE '^[0-9]+;' || true)"
[ "$TOC_LINES" -gt 0 ] || fail "pg_restore -l produced no TOC entries — dump is unusable"
log "pg_restore -l OK: ${TOC_LINES} TOC entries"

# Assert the payload that matters is actually in there. tilak's site_html is
# the single most irreplaceable object; if it is missing or truncated the
# backup is worthless even though every other check passed.
TILAK_LEN="$(docker exec "$PG_CONTAINER" psql -U "$PG_USER" -d "$PG_DB" -tAc \
  "SELECT length(site_html) FROM public.tenants_tenant WHERE schema_name='tilak'")"
[ "${TILAK_LEN:-0}" -gt 100000 ] || fail "tilak site_html is ${TILAK_LEN} bytes in the LIVE db — refusing to trust this run"
log "live tilak site_html = ${TILAK_LEN} bytes (sanity)"

# --- 2. Secrets tarball ----------------------------------------------------
# Independently recoverable (DJANGO_SECRET_KEY is regenerable; DB_PASSWORD can
# be reset via the pg_hba trust path) — included as cheap insurance, not
# because losing them is fatal.
ENVTAR="${STAMP_DIR}/env-${TS}.tar.gz"
MISSING=()
for f in "${ENV_FILES[@]}"; do [ -f "$f" ] || MISSING+=("$f"); done
[ ${#MISSING[@]} -eq 0 ] || fail "env file(s) missing: ${MISSING[*]}"
tar czf "$ENVTAR" -C / "${ENV_FILES[@]#/}" || fail "env tarball failed"
chmod 600 "$ENVTAR"
log "env tarball -> $(basename "$ENVTAR") ($(stat -c%s "$ENVTAR") bytes)"

# --- 2b. Terraform state ---------------------------------------------------
# Copied, not dumped — it is already a JSON file. Validated as parseable JSON
# before it counts, because a truncated state file restores as confidently as a
# good one and you find out at the worst possible moment.
TFSTATE_COPY="${STAMP_DIR}/nexus.tfstate-${TS}.json"
[ -f "$TFSTATE_FILE" ] || fail "terraform state missing at ${TFSTATE_FILE}"
cp "$TFSTATE_FILE" "$TFSTATE_COPY" || fail "terraform state copy failed"
python3 -c "import json,sys; json.load(open(sys.argv[1]))" "$TFSTATE_COPY" \
  || fail "terraform state copy is not valid JSON — refusing to trust this run"
TF_RESOURCES="$(python3 -c "import json,sys; print(len(json.load(open(sys.argv[1])).get('resources',[])))" "$TFSTATE_COPY")"
[ "${TF_RESOURCES:-0}" -gt 0 ] || fail "terraform state has 0 resources — refusing to trust this run"
chmod 600 "$TFSTATE_COPY"
log "terraform state -> $(basename "$TFSTATE_COPY") (${TF_RESOURCES} resources, $(stat -c%s "$TFSTATE_COPY") bytes)"

# --- 3. Manifest -----------------------------------------------------------
MANIFEST="${STAMP_DIR}/MANIFEST.txt"
{
  echo "nexus backup ${TS}"
  echo "host: $(hostname)  pg: $(docker exec "$PG_CONTAINER" postgres --version)"
  echo "toc_entries: ${TOC_LINES}"
  echo "live_tilak_site_html_bytes: ${TILAK_LEN}"
  echo "terraform_state_resources: ${TF_RESOURCES}"
  echo
  sha256sum "$DUMP" "$ENVTAR" "$TFSTATE_COPY" | sed "s#${STAMP_DIR}/##"
} > "$MANIFEST"
chmod 600 "$DUMP" "$MANIFEST"
log "manifest written"

# --- 4. Off-box copy (tier 2) ---------------------------------------------
# An unusable off-box target now FAILS the run. It did not always, and the old
# behaviour is worth recording because it looked correct:
#
#   if <bin && conf && remote configured>; then <copy> else log SKIPPED; fi
#
# A revoked TOKEN failed loudly — `rclone copy` errors and hits `fail`. But an
# ABSENT, renamed or typo'd remote never reached `rclone copy` at all: it took
# the else branch, logged "THIS BACKUP EXISTS ONLY ON THIS DISK", wrote
# "offbox: NOT CONFIGURED" into the manifest, and then ran on to touch the .ok
# marker and exit 0. The run counted as a SUCCESS. The timer stayed green and
# OnFailure=nexus-backup-failure.service never fired, so nothing announced that
# the only copy of this data was now one disk on a laptop.
#
# It was loud in the journal, which is why this survived review — but the
# journal is precisely the thing nobody watches succeed. Same family as
# verify_secretkey.sh and the docker-exec password check: a check whose failure
# path nobody has ever seen. Hard rule #2.
#
# The concrete trigger: the pending `[gdrive]` cleanup edits rclone.conf, and a
# slip that removed `[gdrive2]` instead would have downgraded every future run
# to local-only with a green timer.
#
# ESCAPE HATCH — ALLOW_LOCAL_ONLY=1 restores the skip, for a box that genuinely
# has no off-box target. Deliberately opt-IN and recorded in the manifest, so a
# local-only run is a decision someone made, not an accident they inherited.
if [ "${ALLOW_LOCAL_ONLY:-0}" = "1" ]; then
  log "off-box: SKIPPED — ALLOW_LOCAL_ONLY=1 was set explicitly."
  log "off-box: THIS BACKUP EXISTS ONLY ON THIS DISK."
  echo "offbox: SKIPPED — ALLOW_LOCAL_ONLY=1 (deliberate, local only)" >> "$MANIFEST"
else
  # Checked one at a time so the FATAL line names WHICH prerequisite is wrong,
  # rather than one message listing three possibilities and leaving the reader
  # to guess at 3am.
  [ -x "$RCLONE_BIN" ] \
    || fail "off-box: rclone not executable at ${RCLONE_BIN} — local backup is fine but this run is NOT off-box"
  [ -f "$RCLONE_CONF" ] \
    || fail "off-box: rclone config missing at ${RCLONE_CONF} — local backup is fine but this run is NOT off-box"
  # Captured to a variable and matched with a here-string rather than piped
  # into `grep -q`. Under `set -o pipefail`, grep -q exits on first match and
  # can SIGPIPE the writer, making the PIPELINE return 141 — which would fail a
  # run whose remote is present and correct. A false alarm here is expensive:
  # it fires the alert and teaches everyone to ignore it.
  REMOTES="$("$RCLONE_BIN" --config "$RCLONE_CONF" listremotes 2>/dev/null || true)"
  grep -q "^${RCLONE_REMOTE}:" <<< "$REMOTES" \
    || fail "off-box: remote '${RCLONE_REMOTE}' is not in ${RCLONE_CONF} (have: $(printf '%s' "$REMOTES" | tr '\n' ' ')) — check RCLONE_REMOTE, expected 'gdrive2'; local backup is fine but this run is NOT off-box"

  log "off-box: copying to ${RCLONE_REMOTE}:${RCLONE_PATH}/${TS}/"
  "$RCLONE_BIN" --config "$RCLONE_CONF" copy "$STAMP_DIR" "${RCLONE_REMOTE}:${RCLONE_PATH}/${TS}/" \
    || fail "off-box copy FAILED — local backup is fine but this run is NOT off-box"
  # `rclone ls` writes file lines to STDOUT and its client_id retirement NOTICE
  # to STDERR, so this count is files only. Verified explicitly rather than
  # assumed — if the NOTICE ever landed on stdout it would inflate the count and
  # let a short upload satisfy the gate.
  #
  # The expected count is 4 as of 2026-08-03, NOT 3: dump + env tarball +
  # manifest + terraform state. It was raised in the same change that added the
  # state file — leaving it at 3 would have let a run that silently dropped the
  # new file still pass, which is the exact class of green-over-nothing this
  # gate exists to catch.
  EXPECT_FILES=4
  REMOTE_N="$("$RCLONE_BIN" --config "$RCLONE_CONF" ls "${RCLONE_REMOTE}:${RCLONE_PATH}/${TS}/" 2>/dev/null | wc -l)"
  [ "$REMOTE_N" -ge "$EXPECT_FILES" ] || fail "off-box copy landed only ${REMOTE_N} files, expected ${EXPECT_FILES}"
  log "off-box OK: ${REMOTE_N} files verified present on ${RCLONE_REMOTE}"
  echo "offbox: ${RCLONE_REMOTE}:${RCLONE_PATH}/${TS}/ (${REMOTE_N} files)" >> "$MANIFEST"
  # The offbox line can only be written AFTER the copy succeeded, which left the
  # remote manifest 57 bytes shorter than the local one and made a local-vs-remote
  # size check report a false mismatch on MANIFEST.txt. The dump and the tarball
  # were always identical — only this trailing line was missing — but a
  # verification that cries wolf gets ignored, so re-push the manifest.
  "$RCLONE_BIN" --config "$RCLONE_CONF" copy "$MANIFEST" "${RCLONE_REMOTE}:${RCLONE_PATH}/${TS}/" \
    || fail "off-box: manifest re-push FAILED — remote manifest is stale"
  log "off-box: manifest re-pushed with offbox line"
fi

# --- 5. Retention ----------------------------------------------------------
# Only prunes directories matching the timestamp pattern, so nothing else in
# the backup dir can ever be caught by this.
PRUNED=0
while IFS= read -r d; do
  rm -rf "$d"; PRUNED=$((PRUNED+1)); log "pruned $(basename "$d")"
done < <(find "$BACKUP_DIR" -mindepth 1 -maxdepth 1 -type d \
           -regextype posix-extended -regex '.*/[0-9]{8}-[0-9]{6}Z$' \
           -mtime "+${RETENTION_DAYS}" 2>/dev/null || true)
log "retention: ${RETENTION_DAYS}d, pruned ${PRUNED}"

# --- 6. Success marker -----------------------------------------------------
# Written ONLY here, at the very end. Its presence is the only valid signal
# that this run succeeded; a directory without it is a failed run.
touch "${STAMP_DIR}/.ok"
log "=== OK: ${STAMP_DIR} ($(du -sh "$STAMP_DIR" | cut -f1)) ==="

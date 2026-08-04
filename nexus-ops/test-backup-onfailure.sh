#!/usr/bin/env bash
# ===========================================================================
#  Proof that OnFailure=nexus-backup-failure.service ACTUALLY FIRES.
# ---------------------------------------------------------------------------
#  WHY THIS EXISTS. The backup alert had exactly the same gap as the drift
#  alert: the handler's OUTPUT was proven (started by hand 2026-08-03 23:38:49),
#  but the WIRING never was. A manual `systemctl start
#  nexus-backup-failure.service` proves the text renders; it proves nothing
#  about whether systemd invokes it when a backup actually fails. Those are
#  different claims and only the first had evidence.
#
#  This forces a REAL failure — a bogus RCLONE_REMOTE injected via a drop-in —
#  then checks systemd invoked the handler ON ITS OWN. This script never starts
#  the handler; grep it for `systemctl start` and every hit targets
#  nexus-backup.service. So if the alert appears in the journal, the only thing
#  that could have started it is OnFailure=.
#
#  It also exercises the change that made a missing remote fatal. Before that,
#  this test could not have existed: a bogus remote took the else branch,
#  logged SKIPPED, and exited 0.
#
#  SAFETY. The drop-in is the dangerous part — left in place it fails EVERY
#  future backup. Removal is in a trap, not on the happy path, so it runs on
#  success, on failure, and on Ctrl-C. Cleanup is then VERIFIED, not assumed.
#
#  Run:  sudo /home/orcab/nexus/nexus-ops/test-backup-onfailure.sh
#  Skip the closing real backup:  sudo SKIP_FINAL_RUN=1 /home/.../test-...sh
# ===========================================================================
set -Eeuo pipefail

REPO=/home/orcab/nexus/nexus-ops
UNIT=nexus-backup.service
HANDLER=nexus-backup-failure.service
DROPIN_DIR=/etc/systemd/system/${UNIT}.d
DROPIN=${DROPIN_DIR}/zz-onfailure-test.conf
BACKUP_DIR=/home/orcab/nexus-backups
BOGUS=definitely-not-a-real-remote

FAILURES=0
pass()  { printf '  \033[32mPASS\033[0m  %s\n' "$*"; }
bad()   { printf '  \033[31mFAIL\033[0m  %s\n' "$*"; FAILURES=$((FAILURES+1)); }
info()  { printf '  ....  %s\n' "$*"; }
hdr()   { printf '\n\033[1m== %s\033[0m\n' "$*"; }

# check    <desc> <cmd...>  — cmd is EXPECTED TO SUCCEED
# checkno  <desc> <cmd...>  — cmd is EXPECTED TO FAIL
# Both run the command in an `if`, which is a condition context, so a failing
# assertion is RECORDED rather than killing the script via set -e. The earlier
# `cmd; check "$?"` form did the opposite: the first expected failure aborted
# the run, which would have looked like the test passing up to that point.
check()   { local d="$1"; shift; if "$@" >/dev/null 2>&1; then pass "$d"; else bad "$d"; fi; }
checkno() { local d="$1"; shift; if "$@" >/dev/null 2>&1; then bad "$d"; else pass "$d"; fi; }

# Pipelines need a function, since `check` takes a plain argv.
journal_has() { journalctl -u "$1" --since "$MARKER" --no-pager 2>/dev/null | grep -q "$2"; }
unit_env_has() { systemctl show "$UNIT" -p Environment 2>/dev/null | grep -q "$1"; }

[ "$(id -u)" = "0" ] || { echo "must run as root: sudo $0" >&2; exit 2; }
MARKER=$(date '+%Y-%m-%d %H:%M:%S')

# --- cleanup, trapped so it cannot be skipped ------------------------------
CLEANED=0
cleanup() {
  [ "$CLEANED" = "1" ] && return 0
  CLEANED=1
  hdr "CLEANUP (trapped — runs on every exit path)"
  if [ -f "$DROPIN" ]; then rm -f "$DROPIN"; info "removed drop-in $DROPIN"; fi
  [ -d "$DROPIN_DIR" ] && rmdir --ignore-fail-on-non-empty "$DROPIN_DIR" 2>/dev/null || true
  systemctl daemon-reload
  systemctl reset-failed "$UNIT" 2>/dev/null || true
  systemctl reset-failed "$HANDLER" 2>/dev/null || true
  info "daemon-reload done, failed state reset"
}
trap cleanup EXIT INT TERM

# --- 0. preflight ----------------------------------------------------------
hdr "0. PREFLIGHT"
[ -f "$REPO/$HANDLER" ] || { echo "missing $REPO/$HANDLER" >&2; exit 2; }
if grep -q "^OnFailure=${HANDLER}\$" "/etc/systemd/system/$UNIT"; then
  pass "OnFailure=${HANDLER} is declared in the installed $UNIT"
else
  echo "FATAL: $UNIT has no OnFailure= line — nothing to test" >&2; exit 2
fi
BEFORE_DIRS=$(ls -1 "$BACKUP_DIR" 2>/dev/null | grep -E '^[0-9]{8}-[0-9]{6}Z$' || true)
info "existing backup dirs: $(printf '%s\n' "$BEFORE_DIRS" | grep -c . || true)"

# --- 1. install the corrected handler --------------------------------------
# The repo copy carries the post-gdrive2 cause list; the installed copy may be
# stale. Installing first means the alert this test observes is the CORRECTED
# text, so one run proves the wiring and the new text together.
hdr "1. INSTALL CORRECTED HANDLER"
if diff -q "$REPO/$HANDLER" "/etc/systemd/system/$HANDLER" >/dev/null 2>&1; then
  info "installed handler already matches repo"
else
  cp "/etc/systemd/system/$HANDLER" "/etc/systemd/system/${HANDLER}.bak-$(date +%Y%m%d-%H%M%S)" 2>/dev/null || true
  cp "$REPO/$HANDLER" "/etc/systemd/system/$HANDLER"
  info "installed corrected handler (previous copy saved as .bak-*)"
fi
systemctl daemon-reload
check "repo and installed handler are byte-identical" diff -q "$REPO/$HANDLER" "/etc/systemd/system/$HANDLER"

# --- 2. arm the failure ----------------------------------------------------
hdr "2. ARM — inject a bogus RCLONE_REMOTE via drop-in"
mkdir -p "$DROPIN_DIR"
cat > "$DROPIN" <<EOF
# TEMPORARY — written by test-backup-onfailure.sh, removed by its EXIT trap.
# If you are reading this on a live system, the test died in a way that
# defeated the trap. DELETE THIS FILE: it fails every backup.
[Service]
Environment=RCLONE_REMOTE=${BOGUS}
EOF
systemctl daemon-reload
check "drop-in is live: RCLONE_REMOTE=${BOGUS}" unit_env_has "$BOGUS"

# --- 3. run it and let it fail ---------------------------------------------
hdr "3. RUN — expect FAILURE"
MARKER=$(date '+%Y-%m-%d %H:%M:%S'); sleep 1
info "starting $UNIT — does a real pg_dump first, then fails at the off-box step"
START_RC=0; systemctl start "$UNIT" || START_RC=$?
checkno "systemctl start returned non-zero (rc=${START_RC})" test "$START_RC" = "0"

RESULT=$(systemctl show "$UNIT" -p Result --value)
STATUS=$(systemctl show "$UNIT" -p ExecMainStatus --value)
check "unit Result=exit-code (got '${RESULT}')" test "$RESULT" = "exit-code"
checkno "unit ExecMainStatus non-zero (got '${STATUS}')" test "$STATUS" = "0"
check "journal carries the FATAL line naming the bogus remote" journal_has "$UNIT" "FATAL.*${BOGUS}"
# Case matters and this assertion got it wrong on the first real run: the script
# prints "this run is NOT off-box" and this grepped for lowercase "not off-box",
# so it reported FAIL against a message that was entirely correct. Matched
# literally rather than with grep -i, so it stays an exact check — and so a
# future reword of the FATAL text is caught rather than absorbed.
check "FATAL line says local backup is fine but run is NOT off-box" journal_has "$UNIT" "NOT off-box"
# Every off-box failure path begins "FATAL: off-box" (backup-nexus.sh:180,182,
# 190,194,207,216) and no local-dump failure does. That prefix is what the
# alert handler tells a reader to grep for, so assert the two agree.
check "FATAL line carries the off-box prefix the handler points at" journal_has "$UNIT" "FATAL: off-box"

# --- 4. THE POINT — did systemd invoke the handler by itself? --------------
hdr "4. ONFAILURE — did systemd invoke the handler ON ITS OWN?"
info "polling up to 20s (this script never starts the handler directly)"
FOUND=1
for _ in $(seq 1 20); do
  if journal_has "$HANDLER" "NEXUS BACKUP ALERT"; then FOUND=0; break; fi
  sleep 1
done
check "handler ran, and the only possible trigger was OnFailure=" test "$FOUND" = "0"
if [ "$FOUND" = "0" ]; then
  check "handler printed the CORRECTED (post-gdrive2) cause list" journal_has "$HANDLER" "gdrive2"
  checkno "handler no longer leads with the retired shared client_id" journal_has "$HANDLER" "shared client_id retired"
  printf '\n  --- alert exactly as systemd delivered it ---\n'
  journalctl -u "$HANDLER" --since "$MARKER" --no-pager -o cat | sed 's/^/  | /'
  printf '\n'
fi

# --- 5. the failed run left no .ok ----------------------------------------
hdr "5. FAILED RUN LEAVES NO .ok MARKER"
AFTER_DIRS=$(ls -1 "$BACKUP_DIR" 2>/dev/null | grep -E '^[0-9]{8}-[0-9]{6}Z$' || true)
NEW_DIR=$(comm -13 <(printf '%s\n' "$BEFORE_DIRS" | sort) <(printf '%s\n' "$AFTER_DIRS" | sort) \
          | grep -E '^[0-9]{8}-[0-9]{6}Z$' | tail -1 || true)
if [ -n "$NEW_DIR" ]; then
  info "failed run produced $NEW_DIR"
  checkno "no .ok marker — correctly not counted as a backup" test -f "${BACKUP_DIR}/${NEW_DIR}/.ok"
  checkno "manifest has NO offbox: line (never reached the copy)" grep -q "^offbox:" "${BACKUP_DIR}/${NEW_DIR}/MANIFEST.txt"
  # Safe to remove: matches the timestamp pattern, is new since we started, has no .ok.
  rm -rf "${BACKUP_DIR:?}/${NEW_DIR}"
  info "removed the failed run's directory"
else
  info "no new backup directory (failure came before the dump)"
fi

# --- 6. cleanup runs here via the trap; then verify it ---------------------
cleanup
hdr "6. VERIFY CLEANUP"
checkno "drop-in removed" test -f "$DROPIN"
checkno "unit environment no longer carries the bogus remote" unit_env_has "$BOGUS"
STATE=$(systemctl is-failed "$UNIT" || true)
checkno "unit no longer in failed state (is-failed: ${STATE})" test "$STATE" = "failed"

# --- 7. prove the real path still works ------------------------------------
if [ "${SKIP_FINAL_RUN:-0}" = "1" ]; then
  hdr "7. FINAL REAL RUN — SKIPPED (SKIP_FINAL_RUN=1)"
  info "run 'sudo systemctl start nexus-backup.service' yourself before trusting the timer"
else
  hdr "7. FINAL REAL RUN — prove the backup path is healthy again"
  info "starting a genuine backup through gdrive2 (~20s, uploads ~800K)"
  FINAL_RC=0; systemctl start "$UNIT" || FINAL_RC=$?
  check "real backup run exits 0" test "$FINAL_RC" = "0"
  LATEST=$(ls -1 "$BACKUP_DIR" | grep -E '^[0-9]{8}-[0-9]{6}Z$' | tail -1)
  check ".ok marker written for ${LATEST}" test -f "${BACKUP_DIR}/${LATEST}/.ok"
  check "manifest records a gdrive2 off-box copy" grep -q "^offbox: gdrive2:" "${BACKUP_DIR}/${LATEST}/MANIFEST.txt"
fi

hdr "RESULT"
if [ "$FAILURES" = "0" ]; then
  printf '  \033[32mALL CHECKS PASSED\033[0m — OnFailure= wiring is PROVEN, not assumed.\n\n'
else
  printf '  \033[31m%s CHECK(S) FAILED\033[0m — read the output above.\n\n' "$FAILURES"
  exit 1
fi

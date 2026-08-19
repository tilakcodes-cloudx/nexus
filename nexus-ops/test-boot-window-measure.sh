#!/usr/bin/env bash
# Branch test for measure-kyverno-boot-window.sh.
#
# WHY THIS EXISTS: that script runs ONCE, after a reboot, to capture a number
# that cannot be recreated afterwards. If it is wrong we do not get a second
# attempt until the next boot — and the whole reason it exists is that nobody
# had measured this yet. So every branch is driven here, with a stubbed clock
# and a stubbed cluster, before the real run.
#
# It also has to be shown REFUSING. A measurement script that always prints a
# number will print one after a reboot that did not happen the way it assumes,
# and that number will go into B1 as fact.
#
# Run:  ./nexus-ops/test-boot-window-measure.sh      Exit: 0 pass, 1 fail
set -uo pipefail
pass=0; fail=0; failures=""
SCRIPT="$(dirname "$0")/measure-kyverno-boot-window.sh"

check() { # label, actual, expected
  if [ "$2" = "$3" ]; then pass=$((pass+1)); printf '  PASS  %s\n' "$1"
  else fail=$((fail+1)); failures="${failures}    - $1 (got '$2', want '$3')\n"
       printf '  FAIL  %s   got=%s want=%s\n' "$1" "$2" "$3"; fi
}
contains() { # label, haystack, needle
  case "$2" in *"$3"*) pass=$((pass+1)); printf '  PASS  %s\n' "$1";;
    *) fail=$((fail+1)); failures="${failures}    - $1 (missing: $3)\n"
       printf '  FAIL  %s   missing=%s\n' "$1" "$3";; esac
}

STUB=$(mktemp -d); trap 'rm -rf "$STUB"' EXIT

# --- stubbed clock and cluster ---------------------------------------------
cat > "$STUB/uptime" <<'S'
#!/usr/bin/env bash
[ "${1:-}" = "-s" ] && { printf '%s\n' "$STUB_BOOT"; exit 0; }
exit 0
S
cat > "$STUB/journalctl" <<'S'
#!/usr/bin/env bash
[ -n "${STUB_NO_JOURNAL:-}" ] && exit 0
printf 'Aug 20 06:02:00 orcab k3s[1]: time="%s" level=info msg="Kube API server is now running"\n' "$STUB_APIREADY"
S
cat > "$STUB/systemctl" <<'S'
#!/usr/bin/env bash
printf '%s\n' "${STUB_K3S_START:-}"
S
cat > "$STUB/kubectl" <<'S'
#!/usr/bin/env bash
args="$*"
case "$args" in
  *"get secret"*)   printf '%s' "${STUB_RELEASE:-}" ;;
  *validatingwebhookconfiguration*)
      case "$args" in
        *failurePolicy*)        printf '%s' "${STUB_FP:-Fail}" ;;
        *creationTimestamp*)    printf '%s' "${STUB_WEBHOOK:-}" ;;
      esac ;;
  *"get pods -A"*)  cat "$STUB_PODS" ;;
esac
exit 0
S
chmod +x "$STUB"/*

mkpods() { # writes a pods JSON with the given "ns|name|timestamp" triples
  local out="$STUB/pods.json"; : > "$out"
  {
    printf '{"items":['
    local first=1
    for spec in "$@"; do
      IFS='|' read -r ns name ts <<< "$spec"
      [ $first -eq 0 ] && printf ','
      printf '{"metadata":{"namespace":"%s","name":"%s","creationTimestamp":"%s"}}' "$ns" "$name" "$ts"
      first=0
    done
    printf ']}'
  } > "$out"
  echo "$out"
}

reset() { unset B A R W FP K NJ; }   # see note below

# NOTE ON A BASH TRAP THIS TEST FELL INTO: `VAR=value somefunc` does NOT scope
# VAR to the call when somefunc is a shell FUNCTION — the assignment persists in
# the calling shell afterwards. Scenario 4 sets W to an invalid timestamp, and
# without reset() that value silently leaked into scenarios 5 and 6, which then
# failed for a reason unrelated to what they were testing. Call reset() at the
# start of every scenario.

run() { # -> OUT, RC
  OUT=$(PATH="$STUB:$PATH" STUB="$STUB" KUBECTL="$STUB/kubectl" \
        STUB_BOOT="${B:-2026-08-20 06:00:00}" \
        STUB_APIREADY="${A:-2026-08-20T06:02:00Z}" \
        STUB_RELEASE="${R:-2026-08-19T14:59:59Z}" \
        STUB_WEBHOOK="${W-2026-08-20T06:03:30Z}" \
        STUB_FP="${FP:-Fail}" \
        STUB_K3S_START="${K:-}" \
        STUB_NO_JOURNAL="${NJ:-}" \
        STUB_PODS="${P}" \
        bash "$SCRIPT" 2>&1); RC=$?
}

reset
echo "=== 1. VALID MEASUREMENT, nothing created in the window ==="
P=$(mkpods "tenant-tilak|tilak-app-old|2026-08-05T13:57:00Z" \
           "tenant-vinay|vinay-app-old|2026-08-13T15:48:00Z")
run
check "exit 0 (measured)" "$RC" 0
contains "window is 90s" "$OUT" "UNENFORCED WINDOW: 90 seconds"
contains "renders m/s" "$OUT" "(1m 30s)"
contains "survived pods counted as NOT exposed" "$OUT" "NOT exposed): 2"
contains "zero exposed" "$OUT" "ADMITTED UNCHECKED)          : 0"
contains "0 is not spun as harmless" "$OUT" "NOT as"
contains "names the t0 source" "$OUT" "Kube API server is now running"

echo
reset
echo "=== 2. VALID, and a pod WAS created inside the window ==="
P=$(mkpods "tenant-tilak|tilak-app-old|2026-08-05T13:57:00Z" \
           "tenant-newco|newco-app-abc|2026-08-20T06:02:30Z")
run
check "exit 0" "$RC" 0
contains "one pod exposed" "$OUT" "ADMITTED UNCHECKED)          : 1"
contains "the exposed pod is NAMED" "$OUT" "tenant-newco/newco-app-abc"

echo
reset
echo "=== 3. pod created AFTER the webhook returned is NOT counted ==="
P=$(mkpods "tenant-x|after-pod|2026-08-20T06:05:00Z")
run
contains "counted as enforced" "$OUT" "(enforced)           : 1"
contains "not counted as exposed" "$OUT" "ADMITTED UNCHECKED)          : 0"

echo
reset
echo "=== 4. REFUSALS — the script must decline to invent a number ==="
P=$(mkpods "tenant-tilak|t|2026-08-05T13:57:00Z")

reset; R="2026-08-20T06:30:00Z" run          # kyverno installed AFTER boot
check "kyverno installed post-boot -> exit 2" "$RC" 2
contains "says NOT A BOOT MEASUREMENT" "$OUT" "NOT A BOOT MEASUREMENT"
contains "prints no window" "$OUT" "NOTHING IS REPORTED"
case "$OUT" in *"UNENFORCED WINDOW"*) check "no window printed on refusal" leaked clean;;
  *) check "no window printed on refusal" clean clean;; esac

reset; W="" run                              # webhook absent right now
check "webhook absent -> exit 3" "$RC" 3
contains "says enforcement is OFF now" "$OUT" "NOT being"
contains "calls it a live finding" "$OUT" "not a measurement error"

reset; W="2026-08-20T06:01:00Z" run          # webhook predates api-ready
check "webhook before api-ready -> exit 1 (UNKNOWN)" "$RC" 1

echo
reset
echo "=== 5. FALLBACK t0 is labelled as a lower bound, not passed off as exact ==="
reset; NJ=1 K="Wed 2026-08-20 06:02:10 UTC" run
check "still measures" "$RC" 0
contains "labels the fallback" "$OUT" "FALLBACK"
contains "says lower bound" "$OUT" "lower bound"
contains "window uses the fallback t0 (80s)" "$OUT" "UNENFORCED WINDOW: 80 seconds"

echo
reset
echo "=== 6. CONTROL — the checks above must be capable of failing ==="
# Prove the harness detects a wrong window rather than matching anything.
P=$(mkpods "tenant-tilak|t|2026-08-05T13:57:00Z")
reset; W="2026-08-20T06:10:00Z" run
case "$OUT" in *"UNENFORCED WINDOW: 90 seconds"*)
    check "control: a changed webhook time changes the window" same different;;
  *)  check "control: a changed webhook time changes the window" different different;; esac
contains "control: the new window is 480s" "$OUT" "UNENFORCED WINDOW: 480 seconds"

echo
echo "=============================================================="
printf '  %d passed, %d failed\n' "$pass" "$fail"
[ -n "$failures" ] && { echo "  FAILED:"; printf "%b" "$failures"; }
echo "=============================================================="
[ "$fail" -eq 0 ] || exit 1

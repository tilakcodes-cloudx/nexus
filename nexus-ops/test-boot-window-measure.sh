#!/usr/bin/env bash
# Branch test for measure-kyverno-boot-window.sh (behavioural-probe version).
#
# WHY THIS EXISTS: that script runs ONCE, at boot, to capture a number that
# cannot be recreated afterwards. If it is wrong we do not get a second attempt
# until the next boot — and the whole reason it exists is that nobody had
# measured this yet. So every branch is driven here, with a stubbed clock and a
# stubbed cluster, before the real run.
#
# It also has to be shown REFUSING. A measurement script that always prints a
# number will print one after a boot that did not happen the way it assumes, and
# that number will go into B1 as fact. v1 of this script measured the wrong
# quantity entirely (webhook creationTimestamp, which Kyverno never moves) and
# only escaped publishing a false figure because the arithmetic came out
# negative. That is luck, not a safety property.
#
# THE STUB SPEAKS THE API SERVER'S ACTUAL WORDS. Each scenario scripts a
# sequence of per-attempt outcomes and the stub emits the real kubectl/apiserver
# message for each, verbatim in shape — including the fact that a Kyverno
# fail-closed error contains the string "connection refused", which is also how
# a dead API server announces itself. If the classifier checked those patterns
# in the wrong order it would score enforcement-unavailable as api-not-up-yet.
# Scenario 2 is the one that catches it.
#
# Run:  ./nexus-ops/test-boot-window-measure.sh      Exit: 0 pass, 1 fail
set -uo pipefail
pass=0; fail=0; failures=""
SCRIPT="$(cd "$(dirname "$0")" && pwd)/measure-kyverno-boot-window.sh"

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
absent() { # label, haystack, needle that must NOT appear
  case "$2" in *"$3"*) fail=$((fail+1)); failures="${failures}    - $1 (leaked: $3)\n"
       printf '  FAIL  %s   leaked=%s\n' "$1" "$3";;
    *) pass=$((pass+1)); printf '  PASS  %s\n' "$1";; esac
}

STUB=$(mktemp -d); trap 'rm -rf "$STUB"' EXIT

# --- fixed synthetic timeline ----------------------------------------------
#   boot        2026-08-20 06:00:00 UTC
#   api ready   2026-08-20 06:02:00 UTC
#   attempt n   api_ready + LAG + (n-1)*STEP
API_EPOCH=$(date -u -d "2026-08-20 06:02:00 UTC" +%s)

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

# The clock. Called once per attempt with the attempt number.
cat > "$STUB/fakeclock" <<'S'
#!/usr/bin/env bash
printf '%s\n' "$(( STUB_BASE + (${1} - 1) * STUB_STEP ))"
S

# The cluster. STUB_SCRIPT is a space-separated list of per-attempt outcomes;
# the last entry repeats once exhausted.
cat > "$STUB/kubectl" <<'S'
#!/usr/bin/env bash
args="$*"
case "$args" in
  *"get secret"*) printf '%s' "${STUB_RELEASE:-}"; exit 0 ;;
  *"get pods -A"*) cat "$STUB_PODS"; exit 0 ;;
  *"delete -f"*) exit "${STUB_DELETE_RC:-0}" ;;
esac
# an apply
n=$(( $(cat "$STUB_COUNTER" 2>/dev/null || echo 0) + 1 ))
printf '%s' "$n" > "$STUB_COUNTER"
i=0; outcome=""
for w in $STUB_SCRIPT; do i=$((i+1)); outcome="$w"; [ "$i" -ge "$n" ] && break; done
case "$outcome" in
  ENFORCED)
    printf 'Error from server: error when creating "control.yaml": admission webhook "validate.kyverno.svc-fail" denied the request: \n\nresource Pod/tenant-tilak/contract-violation-control was blocked due to the following policies \n\nnexus-tenant-baseline:\n  disallow-privileged: validation error\n'
    exit 1 ;;
  UNCHECKED)
    printf 'pod/contract-violation-control created (server dry run)\n'; exit 0 ;;
  FAIL_CLOSED)
    printf 'Error from server (InternalError): error when creating "control.yaml": Internal error occurred: failed calling webhook "validate.kyverno.svc-fail": failed to call webhook: Post "https://kyverno-svc.kyverno.svc:443/validate/fail?timeout=10s": dial tcp 10.43.99.1:443: connect: connection refused\n'
    exit 1 ;;
  BLOCKED_OTHER)
    printf 'Error from server (Forbidden): error when creating "control.yaml": pods "contract-violation-control" is forbidden: failed quota: tilak-quota: must specify limits.cpu,limits.memory\n'
    exit 1 ;;
  OTHER_DENIAL)
    printf 'Error from server: error when creating "control.yaml": admission webhook "vpolicy.kb.io" denied the request: nope\n'
    exit 1 ;;
  API_DOWN|*)
    printf 'The connection to the server 127.0.0.1:6443 was refused - did you specify the right host or port?\n'
    exit 1 ;;
esac
S
chmod +x "$STUB"/*

mkpods() { # "ns|name|timestamp" triples -> path
  local out="$STUB/pods.json"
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

# NOTE ON A BASH TRAP THIS TEST FELL INTO IN ITS FIRST VERSION: `VAR=value fn`
# does NOT scope VAR to the call when fn is a shell FUNCTION — the assignment
# persists in the calling shell afterwards, and leaked into later scenarios that
# then failed for reasons unrelated to what they tested. Call reset() first,
# every time.
reset() { unset SCR LAG STEP R DL RA DRC NJ K; : > "$STUB/counter"; }

run() { # -> OUT, RC
  OUT=$(PATH="$STUB:$PATH" KUBECTL="$STUB/kubectl" \
        NEXUS_FAKE_CLOCK_CMD="$STUB/fakeclock" \
        STUB_BASE=$((API_EPOCH + ${LAG:-2})) STUB_STEP="${STEP:-10}" \
        STUB_SCRIPT="${SCR:-ENFORCED}" \
        STUB_COUNTER="$STUB/counter" \
        STUB_BOOT="2026-08-20 06:00:00" \
        STUB_APIREADY="2026-08-20T06:02:00Z" \
        STUB_RELEASE="${R-2026-08-19T14:59:59Z}" \
        STUB_PODS="$P" \
        STUB_DELETE_RC="${DRC:-0}" \
        STUB_NO_JOURNAL="${NJ:-}" \
        STUB_K3S_START="${K:-}" \
        OUTDIR="$STUB/out" INTERVAL=0 DEADLINE="${DL:-300}" \
        REAL_APPLY="${RA:-0}" CONTROL="$STUB/control.yaml" \
        bash "$SCRIPT" 2>&1); RC=$?
}
: > "$STUB/control.yaml"
P=$(mkpods "tenant-tilak|tilak-app-old|2026-08-05T13:57:00Z" \
           "tenant-vinay|vinay-app-old|2026-08-13T15:48:00Z")

echo "=== 1. BRACKETED window, and the gap ADMITTED the control ==="
# attempts at +2 +12 +22 +32 -> last-not-enforced +22, first enforced +32
reset; SCR="API_DOWN UNCHECKED UNCHECKED ENFORCED"; run
check "exit 0 (measured)" "$RC" 0
contains "window is bracketed, not a point" "$OUT" "> 22s and <= 32s"
contains "names the bracketing attempts" "$OUT" "attempts #3 and #4"
contains "api_down attempt did not close the window" "$OUT" "API_DOWN"
contains "exposure CONFIRMED from admitted attempts" "$OUT" "CONFIRMED EXPOSURE"
contains "counts the admitted attempts" "$OUT" "2 attempt(s) were ADMITTED"
contains "gap behaviour recorded" "$OUT" "gap behaviour   EXPOSED"
contains "survived pods are not called exposed" "$OUT" "NOT exposed): 2"
contains "no real pod created in the window" "$OUT" "ADMITTED UNCHECKED)          : 0"
contains "0 is not spun as harmless" "$OUT" "NOT as"
contains "names the t0 source" "$OUT" "Kube API server is now running"
contains "synthetic clock is announced" "$OUT" "SYNTHETIC CLOCK ACTIVE"
contains "and again in the result block" "$OUT" "DO NOT RECORD THIS AS A MEASUREMENT"

echo
echo "=== 2. FAIL-CLOSED gap — nothing admitted, but not enforced either ==="
# The stub's fail-closed text contains "connection refused". If that were matched
# before the webhook patterns it would read as API_DOWN and the run would report
# no gap behaviour at all.
reset; SCR="FAIL_CLOSED FAIL_CLOSED ENFORCED"; run
check "exit 0" "$RC" 0
contains "classified FAIL_CLOSED, not API_DOWN" "$OUT" "webhook registered but unreachable"
contains "and labelled with that class" "$OUT" "FAIL_CLOSED"
absent "not misread as the API being down" "$OUT" "API_DOWN"
contains "gap behaviour is CLOSED" "$OUT" "gap behaviour   CLOSED"
contains "says the gap failed closed" "$OUT" "THE GAP FAILED CLOSED"
contains "demands n>=3 before rewriting B1" "$OUT" "Do not correct it from one boot"
absent "does not claim an exposure" "$OUT" "CONFIRMED EXPOSURE"
contains "window still bracketed" "$OUT" "> 12s and <= 22s"

echo
echo "=== 3. A NON-KYVERNO denial is not enforcement ==="
# The namespace ResourceQuota rejects this pod too (it declares no limits). A
# probe that scored "the apply was rejected" as "the contract is live" would
# report enforcement that is not there.
reset; SCR="BLOCKED_OTHER ENFORCED"; run
check "exit 0" "$RC" 0
contains "quota rejection classified BLOCKED_OTHER" "$OUT" "rejected by a non-Kyverno control"
contains "and labelled with that class" "$OUT" "BLOCKED_OTHER"
contains "it did NOT stop the loop at attempt 1" "$OUT" "> 2s and <= 12s"
contains "gap behaviour is CLOSED" "$OUT" "gap behaviour   CLOSED"

echo
echo "=== 3b. a denial from a DIFFERENT admission webhook is not Kyverno ==="
reset; SCR="OTHER_DENIAL ENFORCED"; run
contains "other webhook -> BLOCKED_OTHER" "$OUT" "denied by a non-Kyverno admission webhook"
contains "window still opens at attempt 1" "$OUT" "> 2s and <= 12s"

echo
echo "=== 4. First attempt already enforced, but started promptly -> UPPER BOUND ==="
reset; SCR="ENFORCED"; LAG=2; run
check "exit 0" "$RC" 0
contains "labelled an upper bound" "$OUT" "UPPER BOUND ONLY"
contains "the bound is the probe lag" "$OUT" "<= 2s"
contains "gap behaviour UNOBSERVED" "$OUT" "gap behaviour   UNOBSERVED"
contains "says nothing about the gap's nature" "$OUT" "says NOTHING about"
absent "does not pretend to a bracket" "$OUT" "bracketed by attempts"

echo
echo "=== 5. REFUSALS — the script must decline to invent a number ==="
reset; SCR="ENFORCED"; LAG=120; run          # started long after the window shut
check "started too late -> exit 2" "$RC" 2
contains "says STARTED TOO LATE" "$OUT" "STARTED TOO LATE"
contains "nothing is reported" "$OUT" "NOTHING IS REPORTED"
contains "points at the boot unit as the fix" "$OUT" "nexus-kyverno-boot-window.service"
absent "prints no window on refusal" "$OUT" "UNENFORCED WINDOW"

reset; SCR="UNCHECKED ENFORCED"; R="2026-08-20T06:30:00Z"; run   # installed post-boot
check "kyverno installed after boot -> exit 2" "$RC" 2
contains "says NOT A BOOT MEASUREMENT" "$OUT" "NOT A BOOT MEASUREMENT"
absent "prints no window" "$OUT" "UNENFORCED WINDOW"
absent "and no exposure claim either" "$OUT" "CONFIRMED EXPOSURE"

reset; SCR="UNCHECKED"; R=""; run            # no helm release at all
check "no kyverno release -> exit 1 (UNKNOWN)" "$RC" 1
contains "says UNKNOWN" "$OUT" "UNKNOWN"
absent "prints no window" "$OUT" "UNENFORCED WINDOW"

reset; SCR="UNCHECKED"; DL=25; run           # never becomes enforced
check "never enforced -> exit 3" "$RC" 3
contains "says enforcement never returned" "$OUT" "ENFORCEMENT NEVER RETURNED"
contains "calls it a live finding" "$OUT" "not a slow boot to average"
contains "names the live exposure" "$OUT" "accepting privileged"
absent "prints no window" "$OUT" "UNENFORCED WINDOW"

reset; SCR="ENFORCED"; LAG=-60; run          # clock skew: enforced before api-ready
check "enforced predates api-ready -> exit 1" "$RC" 1
contains "declines to interpret" "$OUT" "cannot interpret"
absent "prints no window" "$OUT" "UNENFORCED WINDOW"

echo
echo "=== 6. FALLBACK t0 is labelled a lower bound, not passed off as exact ==="
reset; SCR="UNCHECKED ENFORCED"; NJ=1; K="Wed 2026-08-20 06:02:10 UTC"; run
check "still measures" "$RC" 0
contains "labels the fallback" "$OUT" "FALLBACK"
contains "says lower bound" "$OUT" "lower bound"
# t0 moves +10s later, so the same attempts give a window 10s smaller. The lower
# bound would compute to -8s — the probe's first attempt lands BEFORE the
# fallback t0 — and is clamped to 0, because "the window was longer than minus
# eight seconds" is not a statement about anything.
contains "window uses the fallback t0" "$OUT" "> 0s and <= 2s"

echo
echo "=== 7. a REAL tenant pod created inside the window is named ==="
reset; SCR="UNCHECKED UNCHECKED ENFORCED"
P=$(mkpods "tenant-tilak|tilak-app-old|2026-08-05T13:57:00Z" \
           "tenant-newco|newco-app-abc|2026-08-20T06:02:15Z" \
           "tenant-late|late-pod|2026-08-20T06:09:00Z")
run
contains "one real pod exposed" "$OUT" "ADMITTED UNCHECKED)          : 1"
contains "the exposed pod is NAMED" "$OUT" "tenant-newco/newco-app-abc"
contains "the later pod is counted as enforced" "$OUT" "(enforced)           : 1"
P=$(mkpods "tenant-tilak|tilak-app-old|2026-08-05T13:57:00Z" \
           "tenant-vinay|vinay-app-old|2026-08-13T15:48:00Z")

echo
echo "=== 8. REAL_APPLY cleans up, and screams if it cannot ==="
reset; SCR="UNCHECKED ENFORCED"; RA=1; DRC=0; run
contains "created pod is deleted" "$OUT" "pod was CREATED and has been deleted"
contains "mode is stated" "$OUT" "REAL APPLY"
reset; SCR="UNCHECKED ENFORCED"; RA=1; DRC=1; run
contains "failed delete is loud" "$OUT" "COULD NOT BE DELETED"
contains "and repeated in the result block" "$OUT" "WAS NOT DELETED"
contains "gives the cleanup command" "$OUT" "delete -f"

echo
echo "=== 9. the transcript keeps the API server's raw words ==="
reset; SCR="FAIL_CLOSED ENFORCED"; run
TR=$(cat "$STUB"/out/run-*/attempts.log 2>/dev/null)
contains "transcript records the raw error" "$TR" "failed calling webhook"
contains "transcript records the denial" "$TR" "validate.kyverno.svc-fail"
contains "transcript is marked synthetic" "$TR" "SYNTHETIC CLOCK"
contains "result block points at the transcript" "$OUT" "attempts.log"

echo
echo "=== 10. CONTROLS — every check above must be capable of failing ==="
# 10a: the window is computed, not a constant. Move the enforcing attempt.
reset; SCR="UNCHECKED UNCHECKED UNCHECKED UNCHECKED ENFORCED"; run
case "$OUT" in *"> 22s and <= 32s"*)
    check "control: a later enforcement changes the window" unchanged changed;;
  *)  check "control: a later enforcement changes the window" changed changed;; esac
contains "control: the new window is 32-42s" "$OUT" "> 32s and <= 42s"

# 10b: the exposure verdict is read from the attempts, not always printed.
reset; SCR="FAIL_CLOSED ENFORCED"; run
absent "control: no exposure claimed when none was seen" "$OUT" "CONFIRMED EXPOSURE"
reset; SCR="UNCHECKED ENFORCED"; run
contains "control: exposure claimed when one was seen" "$OUT" "CONFIRMED EXPOSURE"

# 10c: the stub itself must be capable of driving a wrong answer through.
# If the classifier ignored rc and matched only text, an admitted pod (rc=0,
# no error text at all) would fall through to OTHER and be waited out.
reset; SCR="UNCHECKED UNCHECKED UNCHECKED"; DL=25; run
absent "control: rc=0 is never scored as an error" "$OUT" "OTHER "
contains "control: rc=0 is scored as admitted" "$OUT" "UNCHECKED"

echo
echo "=============================================================="
printf '  %d passed, %d failed\n' "$pass" "$fail"
[ -n "$failures" ] && { echo "  FAILED:"; printf "%b" "$failures"; }
echo "=============================================================="
[ "$fail" -eq 0 ] || exit 1

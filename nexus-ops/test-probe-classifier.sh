#!/usr/bin/env bash
# Regression test for probe-isolation.sh's THREE-WAY call classifier.
#
# THE BUG (fixed 2026-08-07). The old classifier had two buckets:
#
#     if reached; then reached++; else blocked++; fi
#
# so every non-reaching outcome counted as evidence of enforcement — including
# rc=28, the timeout you get from a Service IP whose namespace was deleted. The
# script probed ssmrv 10.43.8.103 and demo2 10.43.65.54 for two days after both
# were destroyed, scored the timeouts as denials, and printed
# "ISOLATION IS ENFORCED - 2/2 cross-tenant calls blocked (rc=7)" while its own
# detail lines showed rc=28. It would have reported perfect isolation against an
# empty cluster.
#
# rc=7 and rc=28 BOTH print code=000, so the http_code cannot discriminate. Only
# the curl exit code separates "the kernel refused" from "nothing answered".
#
# This transcribes the classifier from probe-isolation.sh. If that changes, this
# must change in the same commit.
#
# Run:  ./nexus-ops/test-probe-classifier.sh      Exit: 0 pass, 1 fail

set -uo pipefail
pass=0; fail=0; failures=""

check() { # label, actual, expected
  if [ "$2" = "$3" ]; then pass=$((pass+1)); printf '  PASS  %s\n' "$1"
  else fail=$((fail+1)); failures="${failures}    - $1 (got '$2', want '$3')\n"
       printf '  FAIL  %s   got=%s want=%s\n' "$1" "$2" "$3"; fi
}

# --- the classifier, transcribed from probe-isolation.sh --------------------
classify() { # rc, code -> reached|blocked|inconclusive
  local rc="$1" code="$2"
  if [ "$rc" = "0" ] && [ -n "$code" ] && [ "$code" != "000" ]; then echo reached
  elif [ "$rc" = "7" ]; then echo blocked
  else echo inconclusive; fi
}

# --- the verdict selector, transcribed -------------------------------------
verdict() { # space-separated "rc:code" pairs -> NOT_ENFORCED|INCONCLUSIVE|ENFORCED
  local reached=0 blocked=0 incon=0 r rc code
  for r in $1; do
    rc="${r%%:*}"; code="${r#*:}"
    case "$(classify "$rc" "$code")" in
      reached) reached=$((reached+1));; blocked) blocked=$((blocked+1));; *) incon=$((incon+1));;
    esac
  done
  if [ "$reached" -gt 0 ]; then echo NOT_ENFORCED
  elif [ "$incon" -gt 0 ]; then echo INCONCLUSIVE
  else echo ENFORCED; fi
}

echo "=== 1. PER-CALL CLASSIFICATION ==="
check "rc=0 code=200 -> reached (policy did not stop it)" "$(classify 0 200)" reached
check "rc=0 code=302 -> reached" "$(classify 0 302)" reached
check "rc=7 code=000 -> blocked (kernel refused: enforcement)" "$(classify 7 000)" blocked
check "rc=28 code=000 -> INCONCLUSIVE, not blocked  <-- THE BUG" "$(classify 28 000)" inconclusive
check "rc=6  code=000 -> inconclusive (DNS)" "$(classify 6 000)" inconclusive
check "rc=1  code=000 -> inconclusive (exec/other)" "$(classify 1 000)" inconclusive
check "rc=0 code=000 -> inconclusive (curl ok but no response code)" "$(classify 0 000)" inconclusive
check "rc=0 code=''  -> inconclusive, NOT reached" "$(classify 0 '')" inconclusive

echo
echo "=== 2. VERDICT SELECTION ==="
check "all rc=7 -> ENFORCED"                    "$(verdict '7:000 7:000')" ENFORCED
check "one reached -> NOT_ENFORCED"             "$(verdict '7:000 0:200')" NOT_ENFORCED
check "reached wins over inconclusive"          "$(verdict '28:000 0:200')" NOT_ENFORCED
check "all rc=28 (dead IPs) -> INCONCLUSIVE"    "$(verdict '28:000 28:000')" INCONCLUSIVE
check "mixed rc=7 + rc=28 -> INCONCLUSIVE"      "$(verdict '7:000 28:000')" INCONCLUSIVE
check "single rc=7 -> ENFORCED"                 "$(verdict '7:000')" ENFORCED

echo
echo "=== 3. THE EXACT 2026-08-07 FALSE GREEN ==="
# What the live cluster returned that day: two deleted tenants, both timing out.
check "ssmrv+demo2 both rc=28 -> INCONCLUSIVE (was: ENFORCED)" \
  "$(verdict '28:000 28:000')" INCONCLUSIVE
# Control: prove the OLD two-bucket logic really did report ENFORCED, so this
# test is known capable of catching the regression it guards.
old_verdict() {
  local reached=0 r rc code
  for r in $1; do rc="${r%%:*}"; code="${r#*:}"
    if [ "$rc" = "0" ] && [ -n "$code" ] && [ "$code" != "000" ]; then reached=$((reached+1)); fi
  done
  [ "$reached" -gt 0 ] && echo NOT_ENFORCED || echo ENFORCED
}
check "control: OLD logic DOES say ENFORCED on two dead IPs" \
  "$(old_verdict '28:000 28:000')" ENFORCED

echo
echo "=== 4. SCRIPT-LEVEL GUARDS ==="
SCRIPT="$(dirname "$0")/probe-isolation.sh"
bash -n "$SCRIPT" 2>/dev/null && check "probe-isolation.sh parses" ok ok || check "probe-isolation.sh parses" bad ok
grep -q 'kubectl get ns' "$SCRIPT" && check "roster is discovered from the cluster" ok ok || check "roster is discovered from the cluster" missing ok
# CODE lines only. The deleted tenants' IPs legitimately appear in the header
# comment that documents the false green — banning them there would mean
# deleting the explanation of the bug. Same rule as test-tenants-render.mjs:
# fiction may be DESCRIBED in a comment, never USED in code.
CODE="$(grep -vE '^\s*#' "$SCRIPT")"
check "no hardcoded deleted-tenant IPs in CODE" \
  "$(printf '%s' "$CODE" | grep -cE '10\.43\.(8\.103|65\.54|87\.16|205\.48|209\.107|83\.75|234\.6)')" 0
check "no hardcoded 8-tenant roster loop in CODE" \
  "$(printf '%s' "$CODE" | grep -cE 'for t in tilak chaitanya ssmrv')" 0
check "no hardcoded SSMRV_SVC/DEMO2_SVC constants" \
  "$(printf '%s' "$CODE" | grep -cE '^(SSMRV_SVC|DEMO2_SVC|TILAK_SVC)=')" 0
grep -q 'lt 2' "$SCRIPT" && check "guards against fewer than 2 tenants" ok ok || check "guards against fewer than 2 tenants" missing ok

echo
echo "=== 5. END-TO-END: drive the REAL script against a stub cluster ==="
# Sections 1-3 test a TRANSCRIPTION of the classifier, which proves the logic but
# not that probe-isolation.sh actually uses it. This section runs the real script
# with kubectl/curl stubbed on PATH, so every exit code below is the script's own.
#
# This is the only way to demonstrate the <2-tenant guard failing correctly: the
# live cluster has 5 tenants today, so the condition cannot be reached for real.
#
# VERIFIED CAPABLE OF FAILING: run against the pre-fix script (git show
# HEAD~:nexus-ops/probe-isolation.sh) this file reports 12 failures.
#
# HONEST LIMIT, because a passing assertion is not always a proving one. Two
# exit-2 assertions below ALSO pass against the old script, but for the wrong
# reason: the old script's hardcoded control IP (10.43.254.95) is absent from the
# stub map, so it exits 2 at the control check rather than at any guard. The
# assertions that genuinely discriminate old from new are the ones keyed on
# OUTPUT TEXT ('CANNOT BE TESTED', 'ISOLATION IS ENFORCED') and on exit 0/3,
# plus the section-4 source greps. Do not read "exit 2" alone as proof of the
# guard — that is the same mistake as reading code=000 as proof of a denial.

STUB=$(mktemp -d)
trap 'rm -rf "$STUB"' EXIT

cat > "$STUB/kubectl" <<'KSTUB'
#!/usr/bin/env bash
# STUB_MAP:  "<namespace> <clusterIP>" per line
# STUB_EXEC: "<ip> <curl_rc> <http_code>" per line; unlisted IPs time out (rc=28)
# Dispatch on the SUBCOMMAND, not on the whole arg string: `kubectl run ...` has
# no leading space, so a `*" run "*` glob silently never matches and the stub
# falls through to exit 0 — which would make the pod-creation-failure case below
# pass for the wrong reason.
sub="$1"; args="$*"
case "$sub" in
  get)
      case "$args" in
        *--raw=/readyz*) exit 0 ;;
        *node*) echo "  InternalIP=192.168.31.100"; exit 0 ;;
        *" ns "*|*" ns") awk '{print $1}' "$STUB_MAP"; exit 0 ;;
        *svc*)
            ns=""; prev=""
            for a in "$@"; do [ "$prev" = "-n" ] && ns="$a"; prev="$a"; done
            awk -v n="$ns" '$1==n{print $2}' "$STUB_MAP"; exit 0 ;;
      esac
      exit 0 ;;
  run)      exit "${STUB_RUN_RC:-0}" ;;
  wait)     exit "${STUB_WAIT_RC:-0}" ;;
  delete)   exit 0 ;;
  describe) echo "  (stub describe)"; exit 0 ;;
  exec)
      for url in "$@"; do :; done          # last arg is http://<ip>/
      ip="${url#http://}"; ip="${ip%/}"
      line=$(awk -v i="$ip" '$1==i{print $2" "$3}' "$STUB_EXEC")
      if [ -z "$line" ]; then rc=28; code=000; else rc="${line%% *}"; code="${line##* }"; fi
      printf '%s' "$code"
      exit "$rc" ;;
esac
exit 0
KSTUB

# Traefik reachability ([2b]) is not what this section tests; keep it fast and green.
printf '#!/usr/bin/env bash\nprintf 200\n'      > "$STUB/curl"
printf '#!/usr/bin/env bash\nexit 0\n'          > "$STUB/sleep"
printf '#!/usr/bin/env bash\nexit 0\n'          > "$STUB/journalctl"
printf '#!/usr/bin/env bash\nexit 0\n'          > "$STUB/networkctl"
printf '#!/usr/bin/env bash\nexit 0\n'          > "$STUB/ip"
chmod +x "$STUB"/*

run_probe() { # map-content, exec-content -> sets OUT, RC
  printf '%s' "$1" > "$STUB/map"
  printf '%s' "$2" > "$STUB/exec"
  OUT=$(STUB_MAP="$STUB/map" STUB_EXEC="$STUB/exec" \
        PATH="$STUB:$PATH" bash "$SCRIPT" 2>&1); RC=$?
}

# --- the guard: fewer than two tenants is not a pass -------------------------
run_probe "tenant-solo 10.43.0.1
" ""
check "1 tenant  -> exit 2 (INCONCLUSIVE), NOT 0" "$RC" 2
check "1 tenant  -> says cross-tenant cannot be tested" \
  "$(printf '%s' "$OUT" | grep -c 'CANNOT BE TESTED')" 1
check "1 tenant  -> refuses to print ENFORCED" \
  "$(printf '%s' "$OUT" | grep -c 'ISOLATION IS ENFORCED')" 0
check "1 tenant  -> creates NO probe pod (nothing to probe)" \
  "$(printf '%s' "$OUT" | grep -c 'SETTLED-POD CROSS-TENANT PROBE')" 0

run_probe "" ""
check "0 tenants -> exit 2, not a silent pass" "$RC" 2
check "0 tenants -> refuses to print ENFORCED" \
  "$(printf '%s' "$OUT" | grep -c 'ISOLATION IS ENFORCED')" 0

# --- THE 2026-08-07 FALSE GREEN, end to end ---------------------------------
# Control answers 200; the cross-tenant target is a dead IP that times out.
# The old script called this ENFORCED. It must now be INCONCLUSIVE.
run_probe "tenant-a 10.43.0.1
tenant-b 10.43.0.2
" "10.43.0.1 0 200
10.43.0.2 28 000
"
check "dead target (rc=28) -> exit 2, NOT 0   <-- THE BUG" "$RC" 2
check "dead target -> verdict says INCONCLUSIVE" \
  "$(printf '%s' "$OUT" | grep -c 'INCONCLUSIVE')" 1
check "dead target -> does NOT print ENFORCED" \
  "$(printf '%s' "$OUT" | grep -c 'ISOLATION IS ENFORCED')" 0
# Presence, not an exact count: rc=28 legitimately appears in the per-call detail
# line, the inconclusive summary AND the explanatory text. Pinning the count
# would make a wording change look like a behaviour regression.
check "dead target -> the rc is shown, not hidden" \
  "$(printf '%s' "$OUT" | grep -q 'rc=28' && echo yes || echo no)" yes

# --- genuine enforcement still reports ENFORCED ------------------------------
run_probe "tenant-a 10.43.0.1
tenant-b 10.43.0.2
" "10.43.0.1 0 200
10.43.0.2 7 000
"
check "real denial (rc=7) -> exit 0 ENFORCED" "$RC" 0
check "real denial -> prints ENFORCED" \
  "$(printf '%s' "$OUT" | grep -c 'ISOLATION IS ENFORCED')" 1

# --- a genuinely reachable tenant is a HARD failure --------------------------
run_probe "tenant-a 10.43.0.1
tenant-b 10.43.0.2
" "10.43.0.1 0 200
10.43.0.2 0 200
"
check "cross-tenant REACHED -> exit 3" "$RC" 3
check "cross-tenant REACHED -> says NOT ENFORCED" \
  "$(printf '%s' "$OUT" | grep -c 'ISOLATION IS NOT ENFORCED')" 1

# --- a broken control invalidates the tests ----------------------------------
# If the probe pod's own networking is dead, "blocked" is unreadable. Even with
# every cross-tenant call returning a perfect rc=7, this must NOT be green.
run_probe "tenant-a 10.43.0.1
tenant-b 10.43.0.2
" "10.43.0.1 7 000
10.43.0.2 7 000
"
check "control fails -> exit 2 even though targets look blocked" "$RC" 2
check "control fails -> does NOT print ENFORCED" \
  "$(printf '%s' "$OUT" | grep -c 'ISOLATION IS ENFORCED')" 0

# --- mixed results are not rounded up to green -------------------------------
run_probe "tenant-a 10.43.0.1
tenant-b 10.43.0.2
tenant-c 10.43.0.3
" "10.43.0.1 0 200
10.43.0.2 7 000
10.43.0.3 28 000
"
check "one rc=7 + one rc=28 -> exit 2, not 0" "$RC" 2
check "mixed -> names the inconclusive target" \
  "$(printf '%s' "$OUT" | grep -q -- '-> c:' && echo yes || echo no)" yes

# --- infrastructure failures are never green ---------------------------------
run_probe "tenant-a 10.43.0.1
tenant-b 10.43.0.2
" "10.43.0.1 0 200
10.43.0.2 7 000
"
STUB_WAIT_RC=1
OUT=$(STUB_MAP="$STUB/map" STUB_EXEC="$STUB/exec" STUB_WAIT_RC=1 \
      PATH="$STUB:$PATH" bash "$SCRIPT" 2>&1); RC=$?
check "probe pod never Ready -> exit 1, not a verdict" "$RC" 1
check "probe pod never Ready -> no ENFORCED claim" \
  "$(printf '%s' "$OUT" | grep -c 'ISOLATION IS ENFORCED')" 0

OUT=$(STUB_MAP="$STUB/map" STUB_EXEC="$STUB/exec" STUB_RUN_RC=1 \
      PATH="$STUB:$PATH" bash "$SCRIPT" 2>&1); RC=$?
check "probe pod cannot be created -> exit 1" "$RC" 1

echo
echo "=============================================================="
printf '  %d passed, %d failed\n' "$pass" "$fail"
[ -n "$failures" ] && { echo "  FAILED:"; printf "%b" "$failures"; }
echo "=============================================================="
[ "$fail" -eq 0 ] || exit 1

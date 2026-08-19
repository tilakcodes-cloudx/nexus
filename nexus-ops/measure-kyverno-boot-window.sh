#!/usr/bin/env bash
# measure-kyverno-boot-window.sh — how long after boot is the container contract
# actually enforced, and was anything admitted unchecked in the gap?
#
# WHY THIS EXISTS
# ---------------
# B1-CONTAINER-CONTRACT.md 5.2 records a risk: around a restart there is a period
# where the Kyverno resource webhook is not evaluating pods, so a pod created in
# a tenant namespace is admitted unchecked and nothing announces it. On a node
# that is power-keyed off daily that means a window at every boot. This script
# produces the number.
#
# ============================================================================
# THE PREVIOUS VERSION OF THIS SCRIPT MEASURED THE WRONG THING. READ THIS.
# ============================================================================
# v1 computed  window = webhook.metadata.creationTimestamp - api_ready.  That is
# INVALID and was withdrawn on 2026-08-19 before it ever produced a number.
#
# Kyverno does NOT delete and recreate the ValidatingWebhookConfiguration around
# a restart — it PATCHES the existing object. So creationTimestamp is frozen at
# first install and never moves again. Measured on the 20:03:59 boot of
# 2026-08-19, with Kyverno installed at 15:19 on the *previous* boot:
#
#     creationTimestamp : 2026-08-19T15:19:11Z   <- unchanged by the reboot
#     generation        : 4                      <- so it HAS been rewritten
#     managedFields time: 2026-08-19T20:06:57Z   <- when, on this boot
#
# A frozen creationTimestamp minus this boot's api-ready is a negative number on
# every boot after the first. v1 would have exited 1 (UNKNOWN) rather than
# printing a wrong figure, so nothing false was ever recorded — but it could
# never have produced a right one either.
#
# Do NOT reach for managedFields[].time as the replacement. It is the time of
# the LAST write to the object, not the time enforcement resumed: any later
# reconcile moves it, and it would silently drift from the thing being measured.
# It is quoted above as corroboration, never as the measurement.
#
# ============================================================================
# WHAT THIS VERSION DOES INSTEAD — a direct behavioural probe.
# ============================================================================
# Stop asking the object when it thinks it came back. Ask the API server whether
# the contract is being applied, over and over, and time the answer changing.
#
#   t0        the API server begins accepting writes   (k3s journal, this boot)
#   attempts  apply nexus-ops/kyverno-violation-control.yaml every INTERVAL s,
#             each one timestamped and classified
#   t1        the first attempt REJECTED BY KYVERNO
#   window    t1 - t0, bracketed by the last attempt that was not enforced
#
# The control violates all seven rules of the contract at once, so a Kyverno that
# is evaluating anything at all must reject it. Anything else is the gap.
#
# BY DEFAULT THE PROBE USES SERVER-SIDE DRY RUN, and that is safe rather than
# weak: the webhook declares sideEffects=NoneOnDryRun, so the API server invokes
# it on a dry run exactly as on a real create. The full admission chain runs; the
# only thing that does not happen is persistence. That matters here — during the
# window a real apply would genuinely create a privileged hostPath pod with the
# node's root filesystem mounted, at the one moment nothing is policing it.
# REAL_APPLY=1 switches to a real create (and deletes it immediately, loudly if
# the delete fails). Use it to corroborate, not as the default.
#
# ============================================================================
# FIVE OUTCOMES PER ATTEMPT, NEVER TWO. The middle three are the whole point.
# ============================================================================
#   ENFORCED      rejected by validate.kyverno.svc — the contract is live
#   UNCHECKED     admitted. The pod that violates all seven rules PASSED.
#                 This is the exposure B1 5.2 warns about, caught in the act.
#   FAIL_CLOSED   webhook registered but unreachable, so admission fails closed.
#                 Nothing can be created — but the contract is NOT being
#                 evaluated either. Not exposed, not enforced. Its own state.
#   BLOCKED_OTHER rejected by something that is not Kyverno (the namespace
#                 ResourceQuota will reject this pod too, since it declares no
#                 limits). Kyverno did not deny it, so Kyverno was not enforcing.
#   API_DOWN      the API server is not answering yet. Says nothing. Keep waiting.
#
# Collapsing these into "blocked / not blocked" is the same error as reading
# curl's rc=28 as rc=7 in probe-isolation.sh: two very different states printing
# the same colour. FAIL_CLOSED and BLOCKED_OTHER both look like a pass and are
# not one.
#
# EXIT CODES — never two.
#   0  measured (a window was produced; read whether it is bracketed or a bound)
#   2  NOT A VALID BOOT MEASUREMENT — Kyverno post-dates this boot, or the probe
#      started so late the window had already closed. Nothing is reported.
#   3  NEVER BECAME ENFORCED inside DEADLINE. Enforcement did not come back.
#      A live finding, not a sample.
#   1  UNKNOWN — an endpoint could not be established. Not zero.

set -uo pipefail

KUBECTL="${KUBECTL:-/usr/local/bin/kubectl}"
HERE="$(cd "$(dirname "$0")" && pwd)"
CONTROL="${CONTROL:-$HERE/kyverno-violation-control.yaml}"
WEBHOOK="kyverno-resource-validating-webhook-cfg"

INTERVAL="${INTERVAL:-1}"          # seconds between attempts
DEADLINE="${DEADLINE:-300}"        # give up waiting for ENFORCED after this
LATE_THRESHOLD="${LATE_THRESHOLD:-20}"  # see [5]: how late a start still measures
REAL_APPLY="${REAL_APPLY:-0}"
OUTDIR="${OUTDIR:-$HOME/kyverno-boot-window}"

hr() { printf '%s\n' "------------------------------------------------------------"; }

# TEST SEAM. Set NEXUS_FAKE_CLOCK_CMD to a command taking the attempt number and
# printing an epoch, to drive this script's arithmetic from a synthetic clock.
# test-boot-window-measure.sh needs it: the branches worth testing are windows of
# 30-300 seconds, and a test that waits those out in real time does not get run.
#
# THE SEAM IS ANNOUNCED IN THE RESULT BLOCK AND IN THE TRANSCRIPT. A measurement
# script with a settable clock is a machine for producing whatever number you
# wanted, so a faked run has to be impossible to mistake for a real one — the
# banner is not decoration, it is the thing that makes the seam safe to have.
FAKE_CLOCK="${NEXUS_FAKE_CLOCK_CMD:-}"
attempt_epoch() {   # $1 = attempt number. Called EXACTLY ONCE per attempt.
  if [ -n "$FAKE_CLOCK" ]; then $FAKE_CLOCK "$1"; else date -u +%s; fi
}

# Strip a leading weekday name before parsing.
#
# systemd prints timestamps as "Wed 2026-08-19 12:02:05 UTC". GNU date accepts
# that, but if the weekday and the date DISAGREE it does not error — it rolls
# forward to the next matching weekday. Feed it a Thursday date labelled "Wed"
# and you get a timestamp six days later and a plausible-looking six-day
# "window". Caught by test-boot-window-measure.sh, which happened to use a
# mismatched weekday; on a healthy system systemd's weekday is correct and this
# would have stayed hidden until some clock-skewed boot produced a wrong number
# that nobody could explain. The weekday carries no information the date does
# not, so drop it.
iso2epoch() {
  local t
  t=$(printf '%s' "$1" | sed -E 's/^(Mon|Tue|Wed|Thu|Fri|Sat|Sun),? //')
  date -u -d "$t" +%s 2>/dev/null
}

# ---------------------------------------------------------------------------
# Classify one attempt. rc + the API server's own words, nothing inferred.
# Order is load-bearing: a Kyverno FAIL_CLOSED error also contains "connection
# refused", so it must be matched before the API_DOWN patterns.
# ---------------------------------------------------------------------------
classify() {   # $1 = rc, $2 = combined stdout+stderr -> "CLASS|detail"
  local rc="$1" out="$2"

  # rc 0 means the whole admission chain let it through. Do not string-match the
  # success message: kubectl has worded it differently across versions, and a
  # missed match would score an ADMITTED pod as an error and hide the finding.
  if [ "$rc" -eq 0 ]; then
    echo "UNCHECKED|admitted — all seven contract rules passed unevaluated"
    return
  fi

  case "$out" in
    *"denied the request"*)
      case "$out" in
        *kyverno*) echo "ENFORCED|denied by validate.kyverno.svc"; return ;;
        *)         echo "BLOCKED_OTHER|denied by a non-Kyverno admission webhook"; return ;;
      esac ;;
  esac
  case "$out" in
    *"failed calling webhook"*|*"context deadline exceeded"*)
      case "$out" in
        *kyverno*) echo "FAIL_CLOSED|webhook registered but unreachable — fails closed"; return ;;
      esac ;;
  esac
  case "$out" in
    *"connection to the server"*|*"Unable to connect to the server"*|\
    *"connection refused"*|*"i/o timeout"*|*"no such host"*|*"unexpected EOF"*|\
    *"couldn't get current server API group list"*)
      echo "API_DOWN|API server not answering yet"; return ;;
    *"failed quota"*|*"exceeded quota"*|*"is forbidden"*)
      echo "BLOCKED_OTHER|rejected by a non-Kyverno control (quota / PSA / RBAC)"; return ;;
  esac
  echo "OTHER|unclassified — see the transcript"
}

# ---------------------------------------------------------------------------
echo "=== Kyverno boot-window measurement — $(date -u +%Y-%m-%dT%H:%M:%SZ) ==="
[ -n "$FAKE_CLOCK" ] && echo "*** SYNTHETIC CLOCK ACTIVE — NOT A REAL MEASUREMENT ***"

hr; echo "[0] PREFLIGHT"
command -v "$KUBECTL" >/dev/null 2>&1 || [ -x "$KUBECTL" ] || {
  echo "  kubectl not found at $KUBECTL — UNKNOWN"; exit 1; }
[ -r "$CONTROL" ] || { echo "  control manifest not readable: $CONTROL — UNKNOWN"; exit 1; }
echo "  kubectl             : $KUBECTL"
echo "  control manifest    : $CONTROL"
if [ "$REAL_APPLY" = "1" ]; then
  echo "  mode                : REAL APPLY (creates the pod if admitted, then deletes it)"
else
  echo "  mode                : server-side dry run (webhook is invoked; nothing persists)"
fi
echo "  interval / deadline : ${INTERVAL}s / ${DEADLINE}s"

BOOT_ISO=$(uptime -s 2>/dev/null)
[ -n "$BOOT_ISO" ] || { echo "  cannot read boot time — UNKNOWN"; exit 1; }
BOOT_EPOCH=$(iso2epoch "$BOOT_ISO UTC")
[ -n "${BOOT_EPOCH:-}" ] || { echo "  cannot parse boot time — UNKNOWN"; exit 1; }
echo "  boot                : ${BOOT_ISO} UTC"

RUNDIR="$OUTDIR/run-$(date -u +%Y%m%dT%H%M%SZ)"
mkdir -p "$RUNDIR" 2>/dev/null || { echo "  cannot create $RUNDIR — UNKNOWN"; exit 1; }
TRANSCRIPT="$RUNDIR/attempts.log"
: > "$TRANSCRIPT"
[ -n "$FAKE_CLOCK" ] && echo "SYNTHETIC CLOCK — NOT A REAL MEASUREMENT" >> "$TRANSCRIPT"
echo "  transcript          : $TRANSCRIPT"
# Deliberately not /tmp: it is tmpfs on this node and a reboot is exactly the
# event being measured.

# ---------------------------------------------------------------------------
hr; echo "[1] PROBE LOOP — applying the violation control until Kyverno rejects it"
echo "    (each line: +Ns after the probe started | class | detail)"

GATE_DONE=0
GATE_VERDICT=""
FIRST_ENFORCED_EPOCH=""
FIRST_ENFORCED_N=""
LAST_OPEN_EPOCH=""      # last attempt that was NOT enforced
SAW_UNCHECKED=0
SAW_FAIL_CLOSED=0
SAW_BLOCKED_OTHER=0
ADMITTED_AND_DELETED=0
DELETE_FAILED=0
N=0
START_EPOCH=""

while : ; do
  N=$((N + 1))
  NOW=$(attempt_epoch "$N")
  if [ -z "${NOW:-}" ]; then echo "  clock unreadable — UNKNOWN"; exit 1; fi
  [ -z "$START_EPOCH" ] && START_EPOCH="$NOW"

  if [ "$REAL_APPLY" = "1" ]; then
    OUT=$("$KUBECTL" apply -f "$CONTROL" 2>&1); RC=$?
  else
    OUT=$("$KUBECTL" apply --dry-run=server -f "$CONTROL" 2>&1); RC=$?
  fi

  RES=$(classify "$RC" "$OUT")
  CLASS="${RES%%|*}"; DETAIL="${RES#*|}"
  REL=$((NOW - START_EPOCH))

  printf '  %-7s %-14s %s\n' "+${REL}s" "$CLASS" "$DETAIL"
  {
    printf '=== attempt %s  epoch=%s  +%ss  class=%s\n' "$N" "$NOW" "$REL" "$CLASS"
    printf '%s\n' "$OUT"
  } >> "$TRANSCRIPT"

  # A real apply that got through leaves a privileged pod on the node. Remove it
  # now, and if that fails say so at the top of the output rather than in a log.
  if [ "$CLASS" = "UNCHECKED" ] && [ "$REAL_APPLY" = "1" ]; then
    if "$KUBECTL" delete -f "$CONTROL" --wait=true --timeout=30s >>"$TRANSCRIPT" 2>&1; then
      ADMITTED_AND_DELETED=$((ADMITTED_AND_DELETED + 1))
      echo "         ^ pod was CREATED and has been deleted"
    else
      DELETE_FAILED=1
      echo "         ^ *** POD WAS CREATED AND COULD NOT BE DELETED — remove it by hand:"
      echo "           $KUBECTL delete -f $CONTROL"
    fi
  fi

  case "$CLASS" in
    UNCHECKED)     SAW_UNCHECKED=$((SAW_UNCHECKED + 1)) ;;
    FAIL_CLOSED)   SAW_FAIL_CLOSED=$((SAW_FAIL_CLOSED + 1)) ;;
    BLOCKED_OTHER) SAW_BLOCKED_OTHER=$((SAW_BLOCKED_OTHER + 1)) ;;
  esac

  # The validity gate needs the API. Run it the first time we get any answer at
  # all, so an invalid run refuses in seconds instead of after DEADLINE.
  if [ "$GATE_DONE" -eq 0 ] && [ "$CLASS" != "API_DOWN" ]; then
    GATE_DONE=1
    REL_ISO=$("$KUBECTL" get secret -n kyverno -l owner=helm,name=kyverno \
              -o jsonpath='{.items[0].metadata.creationTimestamp}' 2>/dev/null)
    if [ -z "$REL_ISO" ]; then
      GATE_VERDICT="NO_RELEASE"
    else
      REL_EPOCH=$(iso2epoch "$REL_ISO")
      if [ -z "${REL_EPOCH:-}" ]; then
        GATE_VERDICT="NO_RELEASE"
      elif [ "$REL_EPOCH" -ge "$BOOT_EPOCH" ]; then
        GATE_VERDICT="INSTALLED_AFTER_BOOT|$REL_ISO|$REL_EPOCH"
      else
        GATE_VERDICT="OK|$REL_ISO"
      fi
    fi
  fi

  if [ "$CLASS" = "ENFORCED" ]; then
    FIRST_ENFORCED_EPOCH="$NOW"; FIRST_ENFORCED_N="$N"; break
  fi
  LAST_OPEN_EPOCH="$NOW"

  if [ "$REL" -ge "$DEADLINE" ]; then break; fi
  if [ "$INTERVAL" != "0" ]; then sleep "$INTERVAL"; fi
done

# ---------------------------------------------------------------------------
hr; echo "[2] IS THIS A VALID BOOT MEASUREMENT?"
case "$GATE_VERDICT" in
  NO_RELEASE|"")
    echo "  cannot find the Kyverno helm release — UNKNOWN"
    echo "  (check: $KUBECTL get pods -n kyverno)"
    exit 1 ;;
  INSTALLED_AFTER_BOOT*)
    RI=$(printf '%s' "$GATE_VERDICT" | cut -d'|' -f2)
    RE=$(printf '%s' "$GATE_VERDICT" | cut -d'|' -f3)
    echo "  kyverno installed   : $RI"
    hr; echo "=== VERDICT ==="
    echo "  NOT A BOOT MEASUREMENT — Kyverno was installed $(( (RE - BOOT_EPOCH) / 60 ))m"
    echo "  AFTER this boot began, so it was never part of this boot's startup."
    echo "  Any window computed now would measure how long until a human ran"
    echo "  'helm install', not boot ordering. NOTHING IS REPORTED."
    echo "  Reboot with Kyverno already installed, then re-run."
    exit 2 ;;
  *)
    echo "  kyverno installed   : $(printf '%s' "$GATE_VERDICT" | cut -d'|' -f2)"
    echo "  -> valid: Kyverno predates this boot, so its webhook came back as part"
    echo "     of this boot's startup sequence." ;;
esac

# ---------------------------------------------------------------------------
hr; echo "[3] DID ENFORCEMENT COME BACK AT ALL?"
if [ -z "$FIRST_ENFORCED_EPOCH" ]; then
  echo "  attempts            : $N over ${DEADLINE}s"
  echo "  unchecked           : $SAW_UNCHECKED"
  echo "  fail-closed         : $SAW_FAIL_CLOSED"
  echo "  blocked by other    : $SAW_BLOCKED_OTHER"
  hr; echo "=== VERDICT ==="
  echo "  ENFORCEMENT NEVER RETURNED within ${DEADLINE}s of the probe starting."
  echo "  The container contract is NOT being applied right now. This is a live"
  echo "  finding, not a slow boot to average into a distribution."
  if [ "$SAW_UNCHECKED" -gt 0 ]; then
    echo "  AND the control pod was ADMITTED $SAW_UNCHECKED times — tenant namespaces"
    echo "  are accepting privileged, hostPath, host-namespace pods at this moment."
  fi
  echo "  Check:  $KUBECTL get pods -n kyverno"
  echo "          $KUBECTL get validatingwebhookconfiguration $WEBHOOK -o yaml"
  echo "  Transcript: $TRANSCRIPT"
  [ "$DELETE_FAILED" -eq 1 ] && echo "  *** A CREATED CONTROL POD WAS NOT DELETED — see above."
  exit 3
fi
echo "  first ENFORCED      : attempt #$FIRST_ENFORCED_N"

# ---------------------------------------------------------------------------
hr; echo "[4] WHEN DID THE API SERVER START ACCEPTING WRITES?"
# Resolved AFTER the loop on purpose: this script is meant to be started at boot,
# possibly before k3s has logged the line. By now it necessarily has — we just
# got an answer out of the API server.
API_LINE=$(journalctl -u k3s -b --no-pager 2>/dev/null \
           | grep -m1 -F "Kube API server is now running")
if [ -z "$API_LINE" ]; then
  # Fall back to the k3s unit's own start, and SAY SO — it is a lower bound,
  # which makes the window an over-estimate rather than a fabricated exact one.
  API_ISO=$(systemctl show k3s -p ActiveEnterTimestamp --value 2>/dev/null)
  [ -n "$API_ISO" ] || { echo "  cannot establish API-ready time — UNKNOWN"; exit 1; }
  T0=$(iso2epoch "$API_ISO")
  echo "  api ready           : ${API_ISO}  (FALLBACK: k3s unit start, lower bound)"
  T0_SOURCE="k3s unit start (lower bound)"
else
  API_ISO=$(printf '%s' "$API_LINE" | grep -o 'time="[^"]*"' | head -1 | cut -d'"' -f2)
  T0=$(iso2epoch "$API_ISO")
  echo "  api ready           : ${API_ISO}  (k3s journal)"
  T0_SOURCE="k3s journal: Kube API server is now running"
fi
[ -n "${T0:-}" ] || { echo "  could not parse API-ready timestamp — UNKNOWN"; exit 1; }
echo "  api ready is +$((T0 - BOOT_EPOCH))s after boot"

UPPER=$((FIRST_ENFORCED_EPOCH - T0))
if [ "$UPPER" -lt 0 ]; then
  echo "  the first enforced attempt predates api-ready — cannot interpret. UNKNOWN."
  echo "  (clock skew, or a journal line from a previous k3s start)"
  exit 1
fi

# ---------------------------------------------------------------------------
hr; echo "[5] DID THE PROBE START EARLY ENOUGH TO SEE THE WINDOW?"
PROBE_LAG=$((START_EPOCH - T0))
echo "  probe's first attempt: +${PROBE_LAG}s after api-ready"
if [ -z "$LAST_OPEN_EPOCH" ]; then
  # The very first attempt was already enforced. We know the window is at most
  # PROBE_LAG; we cannot know how much less. That is a usable result only if we
  # started promptly — otherwise it is "the window is under ten minutes", which
  # is not a measurement of anything.
  if [ "$PROBE_LAG" -gt "$LATE_THRESHOLD" ]; then
    hr; echo "=== VERDICT ==="
    echo "  STARTED TOO LATE. The first probe attempt was already enforced, and it"
    echo "  ran +${PROBE_LAG}s after api-ready — past the ${LATE_THRESHOLD}s threshold. All this"
    echo "  run establishes is that the window was shorter than ${PROBE_LAG}s, which is"
    echo "  not a measurement. NOTHING IS REPORTED."
    echo
    echo "  Start the probe at boot rather than by hand: install"
    echo "  nexus-ops/nexus-kyverno-boot-window.service (see its header)."
    exit 2
  fi
  BOUND_KIND="UPPER BOUND ONLY"
  LOWER="0"
  echo "  -> within the ${LATE_THRESHOLD}s threshold, so an upper bound is meaningful."
else
  BOUND_KIND="BRACKETED"
  LOWER=$((LAST_OPEN_EPOCH - T0))
  [ "$LOWER" -lt 0 ] && LOWER=0
  echo "  -> the probe saw the pre-enforcement state, so the window is bracketed."
fi

# ---------------------------------------------------------------------------
hr; echo "[6] WHAT WAS THE GAP ACTUALLY LIKE? (this decides whether B1 5.2 is right)"
if [ "$SAW_UNCHECKED" -gt 0 ]; then
  GAP_NATURE="EXPOSED"
  echo "  CONFIRMED EXPOSURE: $SAW_UNCHECKED attempt(s) were ADMITTED. A pod violating all"
  echo "  seven contract rules passed admission into a tenant namespace. B1 5.2's"
  echo "  risk is real and is now observed, not predicted."
  [ "$REAL_APPLY" = "1" ] && echo "  ($ADMITTED_AND_DELETED created and deleted; this was a REAL_APPLY run.)"
elif [ "$SAW_FAIL_CLOSED" -gt 0 ] || [ "$SAW_BLOCKED_OTHER" -gt 0 ]; then
  GAP_NATURE="CLOSED"
  echo "  THE GAP FAILED CLOSED. Nothing was ever admitted: $SAW_FAIL_CLOSED attempt(s) hit an"
  echo "  unreachable-but-registered webhook, $SAW_BLOCKED_OTHER were stopped by a non-Kyverno"
  echo "  control. The contract was not being EVALUATED during the window, but no"
  echo "  pod could have got through it either."
  echo "  -> If this holds across n>=3 boots, B1 5.2 OVERSTATES the risk and must"
  echo "     be corrected. Do not correct it from one boot."
else
  GAP_NATURE="UNOBSERVED"
  echo "  The probe never saw the pre-enforcement state — its first attempt was"
  echo "  already enforced. This run bounds the window but says NOTHING about"
  echo "  whether the gap admits pods or fails closed."
fi

# ---------------------------------------------------------------------------
hr; echo "[7] WAS ANY REAL TENANT POD ADMITTED UNCHECKED IN THE WINDOW?"
# Independent of the probe: real workload, not the control. Only pods CREATED
# inside [T0, T1) were admitted without the contract applied. Pods that merely
# survived the reboot were never re-admitted and are NOT exposed — printed
# separately so a reader cannot confuse the two.
TMP=$(mktemp); trap 'rm -f "$TMP"' EXIT
"$KUBECTL" get pods -A -o json 2>/dev/null > "$TMP" || { echo "  kubectl failed — UNKNOWN"; exit 1; }
python3 - "$TMP" "$T0" "$FIRST_ENFORCED_EPOCH" <<'PY'
import json, sys, datetime
path, t0, t1 = sys.argv[1], int(sys.argv[2]), int(sys.argv[3])
d = json.load(open(path))
exposed, survived, after = [], [], 0
for p in d['items']:
    ns = p['metadata']['namespace']
    if not ns.startswith('tenant-'):
        continue
    ct = datetime.datetime.fromisoformat(
        p['metadata']['creationTimestamp'].replace('Z', '+00:00'))
    e = int(ct.timestamp())
    if e < t0:
        survived.append((ns, p['metadata']['name'], ct))
    elif e < t1:
        exposed.append((ns, p['metadata']['name'], ct))
    else:
        after += 1
print('  tenant pods that SURVIVED the reboot (never re-admitted, NOT exposed): %d' % len(survived))
print('  tenant pods created AFTER the webhook returned (enforced)           : %d' % after)
print('  tenant pods created INSIDE the window (ADMITTED UNCHECKED)          : %d' % len(exposed))
for ns, name, ct in exposed:
    print('      %s/%s  created %s' % (ns, name, ct.strftime('%Y-%m-%dT%H:%M:%SZ')))
if not exposed:
    print('      none — but read this as "nothing was created then", NOT as')
    print('      "the window is harmless". The gap is real; nothing used it.')
PY

# ---------------------------------------------------------------------------
hr; echo "=== RESULT — paste into nexus-ops/kyverno-boot-window-results.md ==="
[ -n "$FAKE_CLOCK" ] && \
  echo "  *** SYNTHETIC CLOCK — DO NOT RECORD THIS AS A MEASUREMENT ***"
printf '  boot            %s UTC\n' "$BOOT_ISO"
printf '  api ready       %s   (+%ss after boot)\n' "$API_ISO" "$((T0 - BOOT_EPOCH))"
printf '  probe started   +%ss after api-ready\n' "$PROBE_LAG"
printf '  method          behavioural probe, %s, %ss interval\n' \
       "$([ "$REAL_APPLY" = 1 ] && echo 'real apply' || echo 'server dry-run')"  "$INTERVAL"
if [ "$BOUND_KIND" = "BRACKETED" ]; then
  printf '  UNENFORCED WINDOW: > %ss and <= %ss   (bracketed by attempts #%s and #%s)\n' \
         "$LOWER" "$UPPER" "$((FIRST_ENFORCED_N - 1))" "$FIRST_ENFORCED_N"
else
  printf '  UNENFORCED WINDOW: <= %ss   (UPPER BOUND ONLY — first attempt already enforced)\n' "$UPPER"
fi
printf '  gap behaviour   %s\n' "$GAP_NATURE"
printf '  source of t0    %s\n' "$T0_SOURCE"
printf '  transcript      %s\n' "$TRANSCRIPT"
[ "$DELETE_FAILED" -eq 1 ] && echo "  *** A CREATED CONTROL POD WAS NOT DELETED — see [1] above."
echo
echo "  n=1 is provisional. The ledger requires n>=3 before any of this reaches"
echo "  B1 5.2, and the MAX is the operative figure, never the mean."
exit 0

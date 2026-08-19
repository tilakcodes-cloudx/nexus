#!/usr/bin/env bash
# measure-kyverno-boot-window.sh — how long after boot is the container contract
# actually enforced, and was anything admitted unchecked in the gap?
#
# WHY THIS EXISTS
# ---------------
# B1-CONTAINER-CONTRACT.md 5.2 records a real finding: Kyverno DEREGISTERS its
# resource webhook on graceful shutdown and recreates it on start. While the
# webhook is absent there is nothing for failurePolicy: Fail to fail against, so
# pods are admitted unchecked and nothing announces it. On a node that is
# power-keyed off daily, that means a window at every boot.
#
# B1 currently states that window as a RISK, not a number, because no
# Kyverno-era reboot had happened when it was written. This script produces the
# number. Run it ONCE after a reboot; it reads timestamps that are already
# recorded, so it can be run any time later in the boot and still be correct.
#
# WHAT IT MEASURES
#   t0  the API server begins accepting writes   (k3s journal, this boot)
#   t1  the Kyverno resource webhook exists      (its creationTimestamp)
#   window = t1 - t0
#   exposed = tenant pods CREATED in [t0, t1)
#
# THE SUBTLETY THAT MAKES `exposed` USUALLY ZERO, and it is worth understanding
# before reading a 0 as "the gap does not matter":
# ADMISSION ONLY HAPPENS ON CREATE. A reboot does not re-create pod objects —
# the kubelet restarts containers inside pods that already exist in the
# datastore. Verified 2026-08-19: every tenant pod predated the running boot,
# tilak's by 14 days and several reboots. So the existing fleet is NOT
# re-admitted and is NOT exposed by this window.
# What IS exposed is anything genuinely CREATED during it: a UI-provisioned
# tenant, a ReplicaSet replacing a lost pod, an HPA scale-up, a surge Job.
#
# EXIT CODES — three states, never two.
#   0  measured cleanly (a number was produced; `exposed` may be 0)
#   2  NOT A VALID BOOT MEASUREMENT (e.g. Kyverno was installed after this boot)
#   3  the webhook is ABSENT RIGHT NOW — enforcement is currently OFF
#   1  something could not be determined; the answer is UNKNOWN, not zero
# A run that cannot establish t0 or t1 must NOT print a window. Reporting an
# unmeasured gap as 0 is the exact failure this whole file exists to document.

set -uo pipefail

KUBECTL="${KUBECTL:-/usr/local/bin/kubectl}"
WEBHOOK="kyverno-resource-validating-webhook-cfg"

hr() { printf '%s\n' "------------------------------------------------------------"; }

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

echo "=== Kyverno boot-window measurement — $(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

hr; echo "[1] BOOT AND API SERVER"
BOOT_ISO=$(uptime -s 2>/dev/null)
[ -n "$BOOT_ISO" ] || { echo "  cannot read boot time — UNKNOWN"; exit 1; }
BOOT_EPOCH=$(iso2epoch "$BOOT_ISO UTC")
echo "  boot                : ${BOOT_ISO} UTC"

# The moment the API server can accept writes. This, not the boot instant, is
# when an unguarded CREATE first becomes possible.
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

hr; echo "[2] IS THIS A VALID BOOT MEASUREMENT?"
# If Kyverno was installed DURING this boot, the gap between API-ready and the
# webhook is just "how long until someone ran helm install" — minutes or hours
# of human latency, not a boot-ordering property. Reporting that as the boot
# window would be a fabricated number wearing a real one's clothes.
REL_ISO=$($KUBECTL get secret -n kyverno -l owner=helm,name=kyverno \
          -o jsonpath='{.items[0].metadata.creationTimestamp}' 2>/dev/null)
if [ -z "$REL_ISO" ]; then
  echo "  cannot find the Kyverno helm release — UNKNOWN"
  exit 1
fi
REL_EPOCH=$(iso2epoch "$REL_ISO")
echo "  kyverno installed   : ${REL_ISO}"
if [ "$REL_EPOCH" -ge "$BOOT_EPOCH" ]; then
  hr; echo "=== VERDICT ==="
  echo "  NOT A BOOT MEASUREMENT — Kyverno was installed $(( (REL_EPOCH-BOOT_EPOCH)/60 ))m"
  echo "  AFTER this boot began, so it was never part of this boot's startup."
  echo "  Any window computed now would measure how long until a human ran"
  echo "  'helm install', not boot ordering. NOTHING IS REPORTED."
  echo "  Reboot with Kyverno already installed, then re-run."
  exit 2
fi
echo "  -> valid: Kyverno predates this boot, so its webhook came back as part"
echo "     of this boot's startup sequence."

hr; echo "[3] WHEN DID THE WEBHOOK COME BACK?"
WH_ISO=$($KUBECTL get validatingwebhookconfiguration "$WEBHOOK" \
         -o jsonpath='{.metadata.creationTimestamp}' 2>/dev/null)
if [ -z "$WH_ISO" ]; then
  hr; echo "=== VERDICT ==="
  echo "  THE WEBHOOK IS ABSENT RIGHT NOW. The container contract is NOT being"
  echo "  enforced at this moment — every pod created in a tenant namespace is"
  echo "  admitted unchecked. This is a live finding, not a measurement error."
  echo "  Check:  kubectl get pods -n kyverno"
  exit 3
fi
T1=$(iso2epoch "$WH_ISO")
echo "  webhook created     : ${WH_ISO}"
FP=$($KUBECTL get validatingwebhookconfiguration "$WEBHOOK" \
     -o jsonpath='{.webhooks[0].failurePolicy}' 2>/dev/null)
echo "  failurePolicy       : ${FP:-<none>}"

WINDOW=$((T1 - T0))
if [ "$WINDOW" -lt 0 ]; then
  echo "  webhook predates API-ready — cannot interpret. UNKNOWN."
  exit 1
fi

hr; echo "[4] WAS ANYTHING ADMITTED UNCHECKED IN THE WINDOW?"
# Only pods CREATED inside [T0, T1) were admitted without the contract applied.
# Pods that merely survived the reboot were never re-admitted and are NOT
# exposed — printed separately so a reader cannot confuse the two.
TMP=$(mktemp); trap 'rm -f "$TMP"' EXIT
$KUBECTL get pods -A -o json 2>/dev/null > "$TMP" || { echo "  kubectl failed — UNKNOWN"; exit 1; }
python3 - "$TMP" "$T0" "$T1" <<'PY'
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
EXPOSED_RC=$?

hr; echo "=== RESULT — paste into B1 5.2 ==="
printf '  boot            %s UTC\n' "$BOOT_ISO"
printf '  api ready       %s   (+%ss after boot)\n' "$API_ISO" "$((T0 - BOOT_EPOCH))"
printf '  webhook back    %s\n' "$WH_ISO"
printf '  UNENFORCED WINDOW: %s seconds  (%sm %ss)\n' "$WINDOW" "$((WINDOW/60))" "$((WINDOW%60))"
printf '  source of t0    %s\n' "$T0_SOURCE"
echo
echo "  Re-run after several boots before treating one number as typical —"
echo "  k3s startup on this node varies with what else is contending at boot."
exit 0

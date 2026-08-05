#!/usr/bin/env bash
# capture-netpol-state.sh — dump the kube-router iptables/ipset state and print the exact
# counters CLAUDE.md uses to distinguish ENFORCED from ORPHANED. Run with sudo.
#
# Every artefact in CLAUDE.md is from the BROKEN state (2026-08-04). The point of this
# script is to capture a WORKING one so the two can be diffed. Run it whenever the
# settled-pod probe's verdict changes.
#
# Expected values RECORDED WHILE BROKEN (2026-08-04) — anything different is the finding:
#   KUBE-POD-FW-* chains ............ 0   <- the per-pod dispatch layer that never existed
#   rules in KUBE-ROUTER-FORWARD .... 0
#   -j KUBE-NWPLCY jumps ............ 0
#   KUBE-NWPLCY-* chains ............ 10  (present and correctly formed, but orphaned)
#   KUBE-ROUTER-INPUT rules ......... 3   (the partial-programming asymmetry)

set -uo pipefail
[ "$(id -u)" -eq 0 ] || { echo "must run as root (sudo $0)"; exit 1; }

OUT="${1:-/home/orcab/isolation-probe-20260805}"
mkdir -p "$OUT"
TS=$(date -u +%Y%m%dT%H%M%SZ)
RAW="$OUT/iptables-${TS}.txt"

iptables-save -c > "$RAW"
# CLAUDE.md: STRIP the [pkts:bytes] prefix before diffing two dumps or it is pure noise.
sed -E 's/^\[[0-9]+:[0-9]+\] //' "$RAW" > "${RAW%.txt}.stripped.txt"

echo "=== kube-router state @ ${TS} (boot: $(uptime -s)) ==="
echo "raw:      $RAW"
echo "stripped: ${RAW%.txt}.stripped.txt"
echo

printf '%-34s %s\n' "KUBE-POD-FW-* mentions:"      "$(grep -c 'KUBE-POD-FW' "$RAW")"
printf '%-34s %s\n' "rules in KUBE-ROUTER-FORWARD:" "$(grep -cE '^\[.*\] -A KUBE-ROUTER-FORWARD ' "$RAW")"
printf '%-34s %s\n' "-j KUBE-NWPLCY jumps:"        "$(grep -cE '\-j KUBE-NWPLCY' "$RAW")"
printf '%-34s %s\n' "KUBE-NWPLCY-* chains:"        "$(grep -cE '^:KUBE-NWPLCY' "$RAW")"
printf '%-34s %s\n' "rules in KUBE-ROUTER-INPUT:"  "$(grep -cE '^\[.*\] -A KUBE-ROUTER-INPUT ' "$RAW")"
printf '%-34s %s\n' "rules in KUBE-ROUTER-OUTPUT:" "$(grep -cE '^\[.*\] -A KUBE-ROUTER-OUTPUT ' "$RAW")"
echo
echo "--- FORWARD -> KUBE-ROUTER-FORWARD jump (does traffic arrive?) ---"
grep -E '^\[.*\] -A FORWARD .*KUBE-ROUTER-FORWARD' "$RAW" | sed 's/^/  /' || echo "  (absent)"
echo "--- mark 0x20000 ACCEPT (0 pkts while broken = no policy chain ever ran) ---"
grep -E '^\[.*\].*0x20000' "$RAW" | sed 's/^/  /' || echo "  (absent)"

echo
echo "--- ipsets (k3s bundles its own; ipset is NOT installed on this box) ---"
IPSET=/var/lib/rancher/k3s/data/current/bin/ipset
if [ -x "$IPSET" ]; then
  "$IPSET" list -name 2>/dev/null | grep -E '^KUBE-(SRC|DST)-' > "$OUT/ipsets-${TS}.txt"
  echo "  $(wc -l < "$OUT/ipsets-${TS}.txt") KUBE-SRC/DST-* sets -> $OUT/ipsets-${TS}.txt"
else
  echo "  $IPSET not found — skipped"
fi

echo
echo "=== VERDICT ON THE DISPATCH LAYER ==="
podfw=$(grep -c 'KUBE-POD-FW' "$RAW")
fwd=$(grep -cE '^\[.*\] -A KUBE-ROUTER-FORWARD ' "$RAW")
if [ "$podfw" -gt 0 ] && [ "$fwd" -gt 0 ]; then
  echo "  PRESENT — per-pod chains exist and KUBE-ROUTER-FORWARD has rules."
  echo "  This is the state that was MISSING on 2026-08-04. Enforcement is real."
elif [ "$podfw" -eq 0 ] && [ "$fwd" -eq 0 ]; then
  echo "  ORPHANED — reproduces the 2026-08-04 condition exactly."
  echo "  Policy chains may still exist; nothing dispatches into them."
else
  echo "  MIXED (podfw=$podfw forward=$fwd) — not a state seen before. Record this."
fi

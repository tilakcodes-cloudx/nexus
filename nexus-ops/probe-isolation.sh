#!/usr/bin/env bash
# probe-isolation.sh — settled-pod cross-tenant isolation probe + post-boot network check.
#
# WHY THIS EXISTS: an unenforced NetworkPolicy is structurally invisible to every other
# signal this project has. `kubectl get netpol` lists 8 whether or not anything enforces
# them; the drift detector compares OBJECTS and they are all correct. Only a settled-pod
# probe can see the difference. See the top-of-file warning in CLAUDE.md.
#
# Uses the SETTLED-POD form (CLAUDE.md "The probe recipe"), which avoids two traps:
#   1. quotas reject pods declaring no resources  -> resources passed via --overrides
#   2. a brand-new pod returns 000 whether or not policy denies it -> sleep, wait Ready,
#      sleep again, THEN exec. And ALWAYS pair with a control call that MUST succeed,
#      or "denied" and "broken probe pod" are indistinguishable.
#
# READING THE RESULT — three outcomes, not two. This is the fix for the 2026-08-07
# FALSE GREEN, and getting it wrong is how this script lied for two days:
#
#   rc=0  + code not 000  -> REACHED       the policy did not stop it
#   rc=7  (COULDNT_CONNECT) -> BLOCKED     the kernel refused immediately: enforcement
#   anything else         -> INCONCLUSIVE  proves NOTHING about policy
#
# rc=28 (OPERATION_TIMEDOUT) is the dangerous one. A Service IP belonging to a DELETED
# tenant routes nowhere, so curl waits out its timeout and exits 28 — which the old
# version scored as "blocked". It tested ssmrv 10.43.8.103 and demo2 10.43.65.54 long
# after both namespaces were destroyed, counted two timeouts as two successful denials,
# and printed "ISOLATION IS ENFORCED - 2/2 cross-tenant calls blocked (rc=7)" while its
# own detail lines showed rc=28. It would have reported perfect isolation against an
# empty cluster forever. Both codes print code=000, so CODE ALONE CANNOT DISCRIMINATE.
#
# The roster is therefore DISCOVERED FROM THE LIVE CLUSTER, never hardcoded, and a run
# with fewer than two tenants exits 2 (INCONCLUSIVE) because there is no cross-tenant
# path in existence to test.
#
# Needs no sudo. Safe: creates and deletes one throwaway pod in the source namespace.

set -uo pipefail

POD="isoprobe"
TRAEFIK="10.43.240.242"
# SRC_NS, SRC_SVC and the target list are DISCOVERED in step [2]. Nothing about the
# tenant roster is hardcoded here — that is precisely what broke this script.

cleanup() {
  # SRC_NS is discovered in [2], but this trap can fire before that (API not
  # ready, or the <2-tenant INCONCLUSIVE exit). Under `set -u` referencing it
  # unguarded makes the trap itself error on the way out.
  [ -n "${SRC_NS:-}" ] || return 0
  kubectl delete pod "$POD" -n "$SRC_NS" --ignore-not-found --wait=false >/dev/null 2>&1 || true
}
trap cleanup EXIT

hr() { printf '%s\n' "------------------------------------------------------------"; }

echo "=== NEXUS isolation probe — $(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

hr; echo "[0] wait for the k3s API to be serving"
for i in $(seq 1 60); do
  kubectl get --raw='/readyz' >/dev/null 2>&1 && { echo "  API ready after ${i}s"; break; }
  sleep 1
  [ "$i" = 60 ] && { echo "  API NOT ready after 60s — aborting"; exit 1; }
done

hr; echo "[1] POST-BOOT NETWORK STATE (did the staged fix land?)"
echo "--- networkd ownership of wlp2s0 (want: n/a or unmanaged) ---"
networkctl status wlp2s0 2>/dev/null | grep -E "Network File|State:" || echo "  (networkctl unavailable)"
echo "--- IPv4 on wlp2s0 (want: ONE address, 192.168.31.100) ---"
ip -o -4 addr show wlp2s0 | sed 's/^/  /'
echo "--- default routes (want: ONE, proto static) ---"
ip route show default | sed 's/^/  /'
echo "--- node InternalIPs (want: single IPv4, no IPv6) ---"
kubectl get node -o jsonpath='{range .items[0].status.addresses[*]}  {.type}={.address}{"\n"}{end}' 2>/dev/null
echo "--- kubelet node-ip argv (want: no comma / second family) ---"
# NB: do NOT write this as `grep -m1 ... || echo`. grep -m1 exits early, SIGPIPEs the
# writer, and under `set -o pipefail` the PIPELINE returns 141 — so the || fired even
# on success and printed "(not found)" next to a found value. Same trap CLAUDE.md
# records for the rclone listremotes check. Capture first, test the variable after.
nodeip=$(journalctl -u k3s -b --no-pager 2>/dev/null | grep -o -- '--node-ip=[^ ]*' | head -1)
echo "  ${nodeip:-(not found)}"
echo "--- NodeIPs-changed count this boot (baseline was 2223 all-boots on 2026-08-05) ---"
echo "  this boot: $(journalctl -u k3s -b --no-pager 2>/dev/null | grep -c 'NodeIPs changed')"
echo "  all boots: $(journalctl -u k3s --no-pager 2>/dev/null | grep -c 'NodeIPs changed')"

hr; echo "[2] DISCOVER THE LIVE TENANT ROSTER (never hardcoded)"
# Every tenant namespace, and the ClusterIP of its <tenant>-svc. If this list is
# stale the whole probe is worthless, so it is read fresh from the cluster on
# every run. The old version carried a literal list of eight and kept probing
# them for two days after seven were destroyed.
TENANTS=(); IPS=()
while read -r ns; do
  [ -z "$ns" ] && continue
  t="${ns#tenant-}"
  ip=$(kubectl get svc -n "$ns" -o jsonpath='{.items[0].spec.clusterIP}' 2>/dev/null)
  if [ -z "$ip" ] || [ "$ip" = "None" ]; then
    printf '  %-16s NO ClusterIP — skipping (headless or no Service)\n' "$t"
    continue
  fi
  TENANTS+=("$t"); IPS+=("$ip")
  printf '  %-16s %s\n' "$t" "$ip"
done < <(kubectl get ns -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}' 2>/dev/null | grep '^tenant-' | sort)
N=${#TENANTS[@]}
echo "  -> ${N} live tenant(s) discovered"

hr; echo "[2b] TENANT REACHABILITY THROUGH TRAEFIK (every discovered tenant must be 200)"
ok=0; bad=0
for t in "${TENANTS[@]}"; do
  code=$(curl -s -o /dev/null -m 8 -w '%{http_code}' -H "Host: ${t}.orcanexus.online" "http://${TRAEFIK}/" 2>/dev/null)
  printf '  %-16s %s\n' "$t" "$code"
  [ "$code" = "200" ] && ok=$((ok+1)) || bad=$((bad+1))
done
echo "  -> ${ok}/${N} serving, ${bad} not"

# THE GUARD THAT MAKES A FALSE GREEN IMPOSSIBLE. Cross-tenant isolation is a
# statement about traffic BETWEEN two tenants. With fewer than two there is no
# such path in existence, so there is nothing to test and no result to report.
# Exiting 0 here would be the exact lie this rewrite exists to remove.
if [ "$N" -lt 2 ]; then
  hr; echo "=== VERDICT ==="
  echo "  INCONCLUSIVE — ${N} live tenant(s). Cross-tenant isolation CANNOT BE TESTED"
  echo "  with fewer than two tenants: there is no cross-tenant path to probe."
  echo "  This is NOT a pass and NOT a failure. Enforcement status is UNKNOWN."
  echo "  Create a second tenant and re-run; that is the only way to know."
  exit 2
fi

SRC_NS="tenant-${TENANTS[0]}"
SRC_SVC="${IPS[0]}"

hr; echo "[3] SETTLED-POD CROSS-TENANT PROBE (source: ${SRC_NS})"
cleanup; sleep 2
# B3: the image is DIGEST-PINNED because the container contract now includes
# require-digest-pinned-image, and this pod is created INSIDE a tenant namespace
# so the contract applies to it exactly as to a tenant's own pods. A floating
# tag here would be refused at admission and this probe — the only check that
# can see an isolation failure — would stop running.
#
# Deliberately NOT solved by exempting the namespace: an exemption would be a
# permanent hole in the thing the contract protects, and it would mean the probe
# ran under different rules than the workload it is probing.
#
# Digest resolved and scanned 2026-08-19: 0 CRITICAL, 1 fixable HIGH (which does
# not block — see backend/tenants/image_scan.py for the calibration). Re-resolve
# with:  docker buildx imagetools inspect curlimages/curl:latest
CURL_IMAGE="curlimages/curl@sha256:7c12af72ceb38b7432ab85e1a265cff6ae58e06f95539d539b654f2cfa64bb13"
kubectl run "$POD" -n "$SRC_NS" --restart=Never --image="$CURL_IMAGE" --overrides='
{"spec":{"securityContext":{"runAsNonRoot":true,"runAsUser":100},
 "containers":[{"name":"probe","image":"'"$CURL_IMAGE"'",
  "command":["sleep","300"],
  "securityContext":{"allowPrivilegeEscalation":false,
                     "capabilities":{"drop":["ALL"]}},
  "resources":{"requests":{"cpu":"50m","memory":"64Mi"},
               "limits":{"cpu":"200m","memory":"128Mi"}}}]}}' >/dev/null 2>&1 \
  || { echo "  FAILED to create probe pod (quota? see CLAUDE.md quota trap)"; exit 1; }

if ! kubectl wait --for=condition=Ready "pod/$POD" -n "$SRC_NS" --timeout=90s >/dev/null 2>&1; then
  echo "  probe pod never became Ready — result would be meaningless. Aborting."
  kubectl describe pod "$POD" -n "$SRC_NS" 2>/dev/null | tail -15
  exit 1
fi
echo "  probe pod Ready; settling 10s before first call (race trap)"
sleep 10

probe() { # name, ip, expectation -> prints human line to STDERR, returns "rc:code" on stdout
  local label="$1" ip="$2" expect="$3" out rc
  out=$(kubectl exec "$POD" -n "$SRC_NS" -- curl -m 8 -s -o /dev/null -w '%{http_code}' "http://${ip}/" 2>/dev/null); rc=$?
  # human line goes to stderr so command substitution below does not swallow it
  printf '  %-34s rc=%-2s code=%-4s expect=%s\n' "$label" "$rc" "${out:-<none>}" "$expect" >&2
  echo "${rc}:${out}"
}

echo "--- CONTROL (must be 200, proves the probe pod's networking works) ---"
c_ctl=$(probe "${TENANTS[0]} -> OWN svc ${SRC_SVC}" "$SRC_SVC" "200")
echo "--- TESTS: every OTHER live tenant (must be BLOCKED: rc=7) ---"
RESULTS=()
for i in $(seq 1 $((N-1))); do
  RESULTS+=("$(probe "${TENANTS[0]} -> ${TENANTS[$i]} ${IPS[$i]}" "${IPS[$i]}" "blocked/rc7")")
done

hr; echo "=== VERDICT ==="
ctl_code="${c_ctl#*:}"
if [ "$ctl_code" != "200" ]; then
  echo "  INCONCLUSIVE — the control call did NOT return 200 (got '${ctl_code:-<none>}')."
  echo "  The probe pod's own networking is broken, so 'blocked' below would be"
  echo "  indistinguishable from a broken probe. Do not read the tests. Re-run."
  exit 2
fi
echo "  control OK (own-svc 200) — the tests below are meaningful"
blocked=0; reached=0; inconclusive=0; incon_detail=""
# THREE-WAY classification. The old version had only two buckets — "reached" and
# "everything else = blocked" — which is what turned rc=28 timeouts against deleted
# tenants into a green verdict.
#
# TRAP 1: with `-o /dev/null -w '%{http_code}'` curl prints "000" on a connection
# failure, NOT an empty string, so `-z "$code"` misclassifies every blocked call.
# TRAP 2: rc=28 and rc=7 BOTH print 000. Only the exit code separates "the kernel
# refused" from "nothing was there / it timed out", and only the former is evidence
# of enforcement.
for idx in "${!RESULTS[@]}"; do
  r="${RESULTS[$idx]}"; rc="${r%%:*}"; code="${r#*:}"
  tgt="${TENANTS[$((idx+1))]}"
  if [ "$rc" = "0" ] && [ -n "$code" ] && [ "$code" != "000" ]; then
    reached=$((reached+1))
  elif [ "$rc" = "7" ]; then
    blocked=$((blocked+1))
  else
    inconclusive=$((inconclusive+1))
    incon_detail="${incon_detail}    ${TENANTS[0]} -> ${tgt}: rc=${rc} code=${code:-<none>}\n"
  fi
done
TOTAL=${#RESULTS[@]}

if [ "$reached" -gt 0 ]; then
  echo "  *** ISOLATION IS NOT ENFORCED *** ${reached}/${TOTAL} cross-tenant calls SUCCEEDED."
  echo "  This reproduces the 2026-08-04 condition."
  exit 3
fi

if [ "$inconclusive" -gt 0 ]; then
  echo "  INCONCLUSIVE — ${inconclusive}/${TOTAL} call(s) neither reached nor were refused:"
  printf "%b" "$incon_detail"
  echo "  rc=28 means the target never answered (dead IP, or traffic silently dropped);"
  echo "  rc=6 means DNS. NEITHER proves a NetworkPolicy did anything. Do not read this"
  echo "  as enforcement — that is exactly the bug this script used to have."
  exit 2
fi

echo "  ISOLATION IS ENFORCED — ${blocked}/${TOTAL} cross-tenant call(s) refused with rc=7,"
echo "  with the control at 200. Targets were discovered live, not hardcoded."
echo "  NOTE: per Phase 6 this must hold across a REBOOT to count as closed."
exit 0

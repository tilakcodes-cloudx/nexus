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
# Reading the result: a DENIED call fails to connect, so curl exits 7 and prints no
# http_code. A REACHABLE call prints 200. 200 on a cross-tenant call = NOT ENFORCED.
#
# Needs no sudo. Safe: creates and deletes one throwaway pod in tenant-tilak.

set -uo pipefail

SRC_NS="tenant-tilak"
POD="isoprobe"
TILAK_SVC="10.43.254.95"   # source's OWN service — the mandatory control
SSMRV_SVC="10.43.8.103"
DEMO2_SVC="10.43.65.54"
TRAEFIK="10.43.240.242"

cleanup() { kubectl delete pod "$POD" -n "$SRC_NS" --ignore-not-found --wait=false >/dev/null 2>&1 || true; }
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

hr; echo "[2] TENANT REACHABILITY THROUGH TRAEFIK (all 8 must be 200)"
ok=0; bad=0
for t in tilak chaitanya ssmrv demo2 testing jb rahul helpinghearts; do
  code=$(curl -s -o /dev/null -m 8 -w '%{http_code}' -H "Host: ${t}.orcanexus.online" "http://${TRAEFIK}/" 2>/dev/null)
  printf '  %-16s %s\n' "$t" "$code"
  [ "$code" = "200" ] && ok=$((ok+1)) || bad=$((bad+1))
done
echo "  -> ${ok}/8 serving, ${bad} not"

hr; echo "[3] SETTLED-POD CROSS-TENANT PROBE (source: ${SRC_NS})"
cleanup; sleep 2
kubectl run "$POD" -n "$SRC_NS" --restart=Never --image=curlimages/curl --overrides='
{"spec":{"containers":[{"name":"probe","image":"curlimages/curl",
  "command":["sleep","300"],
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
c_ctl=$(probe "tilak -> OWN svc ${TILAK_SVC}" "$TILAK_SVC" "200")
echo "--- TESTS (must be BLOCKED: rc=7, empty code) ---"
c_ssmrv=$(probe "tilak -> ssmrv ${SSMRV_SVC}" "$SSMRV_SVC" "blocked/rc7")
c_demo2=$(probe "tilak -> demo2 ${DEMO2_SVC}" "$DEMO2_SVC" "blocked/rc7")

hr; echo "=== VERDICT ==="
ctl_code="${c_ctl#*:}"
if [ "$ctl_code" != "200" ]; then
  echo "  INCONCLUSIVE — the control call did NOT return 200 (got '${ctl_code:-<none>}')."
  echo "  The probe pod's own networking is broken, so 'blocked' below would be"
  echo "  indistinguishable from a broken probe. Do not read the tests. Re-run."
  exit 2
fi
echo "  control OK (own-svc 200) — the tests below are meaningful"
blocked=0; reached=0
# TRAP: with `-o /dev/null -w '%{http_code}'` curl prints "000" on a connection failure,
# NOT an empty string. CLAUDE.md's probe recipe says it "prints NOTHING", which is true
# of the older bare form but NOT of this one. Testing `-z "$code"` therefore classifies
# every BLOCKED call as reached and reports enforced isolation as broken. Decide on the
# EXIT CODE plus an explicit 000 check, never on emptiness alone.
for r in "$c_ssmrv" "$c_demo2"; do
  rc="${r%%:*}"; code="${r#*:}"
  if [ "$rc" = "0" ] && [ -n "$code" ] && [ "$code" != "000" ]; then
    reached=$((reached+1))
  else
    blocked=$((blocked+1))
  fi
done
if [ "$reached" -gt 0 ]; then
  echo "  *** ISOLATION IS NOT ENFORCED *** ${reached}/2 cross-tenant calls SUCCEEDED."
  echo "  This reproduces the 2026-08-04 condition. The reboot did NOT fix it."
  exit 3
else
  echo "  ISOLATION IS ENFORCED — ${blocked}/2 cross-tenant calls blocked (rc=7),"
  echo "  with the control at 200. This is the first pass since 2026-08-03."
  echo "  NOTE: per Phase 6 this must hold across a REBOOT to count as closed."
  exit 0
fi

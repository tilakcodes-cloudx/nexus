#!/bin/bash
# Continuous availability probe for tilak through Traefik.
#
# TWO methods on purpose, and the split is deliberate:
#   HEAD at ~6Hz  — the failure detector. Same Traefik -> endpoint -> nginx path
#     a GET takes, so it sees 502/000 identically, but transfers 0 bytes. tilak's
#     body is 565,179 bytes; a 6Hz GET would pull ~3.2 MB/s, which is enough to
#     move a HPA sitting at 2%/50% and perturb the rollout being measured.
#   GET every ~2s   — proves the BODY still serves, at 1/12th the samples. A HEAD
#     cannot catch "200 with a broken or empty body", so it cannot be the only
#     signal.
#
# Runs until the stop file appears, with a safety cap so it can never outlive
# the session unattended.
OUT="$1"
STOP="$2"
CAP="${3:-3600}"
: > "$OUT"
i=0
end=$((SECONDS + CAP))
while [ ! -f "$STOP" ] && [ $SECONDS -lt $end ]; do
  code=$(curl -s -I -o /dev/null -m 5 -w '%{http_code}' \
           -H "Host: tilak.orcanexus.online" http://10.43.240.242/ 2>/dev/null)
  printf '%s HEAD %s\n' "$(date -u +%H:%M:%S.%2N)" "${code:-000}" >> "$OUT"
  i=$((i + 1))
  if [ $((i % 12)) -eq 0 ]; then
    read -r gcode gbytes <<<"$(curl -s -o /dev/null -m 8 -w '%{http_code} %{size_download}' \
           -H "Host: tilak.orcanexus.online" http://10.43.240.242/ 2>/dev/null)"
    printf '%s GET  %s bytes=%s\n' "$(date -u +%H:%M:%S.%2N)" "${gcode:-000}" "${gbytes:-0}" >> "$OUT"
  fi
  sleep 0.14
done
printf 'PROBE STOPPED %s samples at %s\n' "$(grep -c . "$OUT")" "$(date -u +%H:%M:%S)" >> "$OUT"

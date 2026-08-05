#!/bin/bash
# ~7Hz request probe through Traefik, same shape as the 2026-08-04 hardening
# measurement (710 samples / 3 failures). Records every sample with a timestamp
# so a failure can be placed inside the rollout rather than merely counted.
OUT="$1"
DURATION="${2:-180}"
: > "$OUT"
end=$((SECONDS + DURATION))
while [ $SECONDS -lt $end ]; do
  code=$(curl -s -o /dev/null -m 5 -w '%{http_code}' \
           -H "Host: testing.orcanexus.online" http://10.43.240.242/ 2>/dev/null)
  printf '%s %s\n' "$(date -u +%H:%M:%S.%2N)" "${code:-000}" >> "$OUT"
  sleep 0.14
done
echo "PROBE DONE $(wc -l < "$OUT") samples" >> "$OUT"

#!/usr/bin/env bash
# Refresh the Trivy vulnerability DB that the B3 image scan gate scans against.
#
# WHY THIS IS A SEPARATE, SCHEDULED JOB and not part of the scan:
# a scan that updates its own DB costs 60s (measured: 1.3 GB download) and would
# put that on the tenant-creation request path. So the create path runs with
# --skip-db-update and costs 4-13s instead.
#
# That trade has a failure mode and it is the dangerous kind: with nothing
# refreshing the DB, the gate keeps returning PASS as the database ages out from
# under it — green over a scanner that stopped knowing about new CVEs. Two
# things prevent that, and BOTH are needed:
#   1. this timer, which keeps the DB current, and
#   2. image_scan.assert_db_fresh(), which REFUSES to scan against an expired
#      DB rather than quietly using it.
# The timer alone is not enough: a laptop that is powered off for a week misses
# every window, and only the assertion notices.
#
# Trivy stamps its own freshness contract into db/metadata.json as NextUpdate
# (24h cadence), which is what assert_db_fresh reads. This script does not
# invent a schedule; it just keeps that contract satisfied.
#
# INSTALL (needs sudo — a human runs this):
#   sudo cp nexus-ops/nexus-trivy-db-refresh.{service,timer} /etc/systemd/system/
#   sudo systemctl daemon-reload
#   sudo systemctl enable --now nexus-trivy-db-refresh.timer
#
# Exit: 0 refreshed, 1 failed (and the gate will then refuse creates once the
# existing DB expires — which is the intended behaviour, not a second outage).

set -uo pipefail

CACHE_DIR="${TRIVY_CACHE_DIR:-/home/orcab/.cache/nexus-trivy}"
TRIVY_IMAGE="${TRIVY_IMAGE:-aquasec/trivy:latest}"
DOCKER_BIN="${DOCKER_BIN:-/usr/bin/docker}"

echo "=== NEXUS Trivy DB refresh — $(date -u +%Y-%m-%dT%H:%M:%SZ) ==="

[ -x "$DOCKER_BIN" ] || { echo "FATAL: docker not found at $DOCKER_BIN"; exit 1; }
mkdir -p "$CACHE_DIR" || { echo "FATAL: cannot create $CACHE_DIR"; exit 1; }

META="$CACHE_DIR/db/metadata.json"
if [ -r "$META" ]; then
  echo "  before: $(python3 -c "import json;print(json.load(open('$META')).get('NextUpdate','?'))" 2>/dev/null || echo unreadable)"
else
  echo "  before: no DB present (first run)"
fi

# --download-db-only fetches the vulnerability DB and nothing else: no image is
# pulled and no scan runs, so this job cannot be confused with a scan and cannot
# report a verdict.
if ! "$DOCKER_BIN" run --rm \
      --network host \
      -v "$CACHE_DIR:/root/.cache/trivy" \
      "$TRIVY_IMAGE" image --download-db-only --no-progress; then
  echo "FATAL: DB refresh failed. The existing DB is untouched and remains valid"
  echo "       until its NextUpdate; after that the scan gate REFUSES creates"
  echo "       with a custom image rather than scanning against a stale DB."
  exit 1
fi

[ -r "$META" ] || { echo "FATAL: refresh reported success but $META is absent"; exit 1; }
NEXT=$(python3 -c "import json;print(json.load(open('$META'))['NextUpdate'])" 2>/dev/null) \
  || { echo "FATAL: $META is unparseable after refresh"; exit 1; }
echo "  after : $NEXT"
echo "=== OK ==="
exit 0

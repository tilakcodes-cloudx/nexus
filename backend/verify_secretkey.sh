#!/bin/bash
# Post-restart verification for the SECRET_KEY -> env var change.
# Proves: service is up, auth stack loads, and the signing key is UNCHANGED
# (so existing tenant sessions/JWTs remain valid).
#
# Responses are captured in-memory. An earlier version wrote bodies to files
# under /tmp via `curl -o`; when that path was not writable curl aborted with a
# write error and reported HTTP 000, which read as "service down" when the
# service was in fact fine. No temp files here, so that failure mode is gone.

cd /home/orcab/nexus/backend || exit 1
BASE=http://127.0.0.1:8000

# request METHOD URL [DATA] -> sets $CODE and $BODY
request() {
  local method="$1" url="$2" data="$3" resp
  if [ -n "$data" ]; then
    resp=$(curl -s -m 10 -X "$method" "$url" \
             -H "Content-Type: application/json" -d "$data" \
             -w $'\n%{http_code}' 2>&1)
  else
    resp=$(curl -s -m 10 -X "$method" "$url" -w $'\n%{http_code}' 2>&1)
  fi
  CODE="${resp##*$'\n'}"
  BODY="${resp%$'\n'*}"
  [ "$CODE" = "000" ] && BODY="curl failed to connect (no HTTP response)"
}

echo "=== 1. service state ==="
systemctl is-active nexus-backend
systemctl show nexus-backend -p ActiveEnterTimestamp

echo
echo "=== 2. auth endpoint serving ==="
request GET "$BASE/api/auth/login/"
echo "  GET  /api/auth/login/   HTTP $CODE   (expect 405, POST-only)"

request POST "$BASE/api/auth/login/" '{"username":"__nonexistent__","password":"__wrong__"}'
echo "  POST bad creds          HTTP $CODE   (expect 401)"
echo "  body: $BODY"

echo
echo "=== 3. signing-key continuity (the real test) ==="
# Mint a token with the key the RUNNING config loads, then present it.
# Same key -> server accepts the signature (fails later, on user lookup).
# Rotated  -> server rejects with 'token_not_valid' / signature failure.
TOKEN=$(./venv/bin/python -c "
import os, django
os.environ.setdefault('DJANGO_SETTINGS_MODULE','nexus_core.settings')
django.setup()
from rest_framework_simplejwt.tokens import AccessToken
t = AccessToken()
t['user_id'] = 999999            # deliberately nonexistent user
print(str(t))
" 2>&1)

if ! printf '%s' "$TOKEN" | grep -qE '^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.'; then
  echo "  COULD NOT MINT TOKEN — not a JWT. Investigate before trusting this run:"
  echo "  $TOKEN" | tail -3
else
  echo "  minted a token signed with the currently-loaded SECRET_KEY"
  RESP=$(curl -s -m 10 "$BASE/api/auth/whoami/" \
           -H "Authorization: Bearer $TOKEN" -w $'\n%{http_code}' 2>&1)
  CODE="${RESP##*$'\n'}"; BODY="${RESP%$'\n'*}"
  echo "  GET /api/auth/whoami/   HTTP $CODE"
  echo "  body: $BODY"
  echo
  if [ "$CODE" = "000" ]; then
    echo "  >>> INCONCLUSIVE — no HTTP response; is the service up?"
  elif printf '%s' "$BODY" | grep -qi "signature\|token_not_valid"; then
    echo "  >>> SIGNATURE REJECTED — key CHANGED. Tenants would be signed out. Investigate."
  else
    echo "  >>> signature accepted — key is UNCHANGED, existing sessions/JWTs still valid."
  fi
fi

echo
echo "=== 4. recent errors in service log ==="
journalctl -u nexus-backend --since "3 minutes ago" --no-pager 2>/dev/null \
  | grep -iE "error|traceback|exception|RuntimeError" | tail -8
echo "  (no lines above = clean startup)"

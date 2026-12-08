#!/usr/bin/env bash
# Dump the platform database, restore-test it in a throwaway postgres, keep 14 copies.
# Exits non-zero on any failure so systemd marks the run failed.
set -euo pipefail
umask 077
dir="/var/backups/nexus"; mkdir -p "$dir"; chmod 700 "$dir"; ts=$(date +%Y%m%d-%H%M%S); f="$dir/nexus-db-$ts.dump"
KUBECTL="/usr/local/bin/k3s kubectl"
$KUBECTL exec -n nexus deploy/postgres -- sh -c 'pg_dump -U "$POSTGRES_USER" -h 127.0.0.1 -Fc "$POSTGRES_DB"' > "$f.part"
[ -s "$f.part" ] || { echo "FAILED: empty dump"; rm -f "$f.part"; exit 1; }
want=$($KUBECTL exec -n nexus deploy/postgres -- sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -h 127.0.0.1 -Atc "select count(*) from information_schema.tables where table_schema not in ('"'"'pg_catalog'"'"','"'"'information_schema'"'"')"')
want="${NEXUS_BACKUP_EXPECT_OVERRIDE:-$want}"
c="nexus-restore-test-$$"
docker run -d --rm --name "$c" -e POSTGRES_PASSWORD=x postgres:16 >/dev/null
trap 'docker rm -f "$c" >/dev/null 2>&1 || true' EXIT
for i in $(seq 1 30); do docker exec "$c" pg_isready -U postgres >/dev/null 2>&1 && break; sleep 2; done
docker exec "$c" createdb -U postgres restoretest
docker exec -i "$c" pg_restore -U postgres -d restoretest --no-owner --role=postgres < "$f.part" 2>/var/backups/nexus/last-restore.err || true
got=$(docker exec "$c" psql -U postgres -d restoretest -Atc "select count(*) from information_schema.tables where table_schema not in ('pg_catalog','information_schema')")
rq="select sum((xpath('/row/c/text()', query_to_xml('select count(*) as c from '||quote_ident(table_schema)||'.'||quote_ident(table_name), false, true, '')))[1]::text::bigint) from information_schema.tables where table_schema='public' and table_type='BASE TABLE'"
rows_want=$($KUBECTL exec -n nexus deploy/postgres -- sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -h 127.0.0.1 -Atc \"$rq\"")
rows_got=$(docker exec "$c" psql -U postgres -d restoretest -Atc "$rq")
rows_want="${NEXUS_BACKUP_ROWS_OVERRIDE:-$rows_want}"
[ "$rows_got" = "$rows_want" ] || { echo "FAILED: restored $rows_got rows, live has $rows_want"; rm -f "$f.part"; exit 1; }
[ "$got" = "$want" ] || { echo "FAILED: restored $got tables, live has $want"; rm -f "$f.part"; exit 1; }
mv "$f.part" "$f"
ls -1t "$dir"/nexus-db-*.dump | tail -n +15 | xargs -r rm -f
# Tenant database logins (app_<name>) are cluster-level roles, so a single-database dump does not contain them.
r="$dir/nexus-roles-$ts.sql"
$KUBECTL exec -n nexus deploy/postgres -- sh -c 'pg_dumpall -U "$POSTGRES_USER" -h 127.0.0.1 --roles-only' > "$r.part"
if [ -s "$r.part" ] && grep -q 'CREATE ROLE' "$r.part"; then mv "$r.part" "$r"; else echo "FAILED: roles dump empty or contains no roles"; rm -f "$r.part"; exit 1; fi
ls -1t "$dir"/nexus-roles-*.sql | tail -n +15 | xargs -r rm -f
find "$dir" -name '*.part' -mmin +60 -delete
sum=$(sha256sum "$f" | cut -d' ' -f1)
SSHK="ssh -i /root/.ssh/orca_backup -o BatchMode=yes -o ConnectTimeout=15 -o StrictHostKeyChecking=yes"
REMOTE="${NEXUS_BACKUP_REMOTE:-orca@172.17.6.149}"
rsync -e "$SSHK" "$f" "$REMOTE:./" || { echo "FAILED: copy to $REMOTE"; exit 1; }
left=$(rsync -e "$SSHK" -c -n --itemize-changes "$f" "$REMOTE:./" | wc -l)
[ "$left" = "0" ] || { echo "FAILED: remote copy differs from local ($left changes pending)"; exit 1; }
rsync -e "$SSHK" "$r" "$REMOTE:./" || { echo "FAILED: copy of roles file to $REMOTE"; exit 1; }
echo "OK $f tables=$got roles=$(basename "$r") sha256=$sum copied-to=$REMOTE"

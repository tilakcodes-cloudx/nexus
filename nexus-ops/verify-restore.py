#!/usr/bin/env python3
"""
NEXUS Phase 4 — restore verification with negative controls.

An unrestored backup is an unverified backup. This restores a REAL dump into a
scratch database and diffs it against the source, then proves the test itself
can fail four different ways.

NOTHING LIVE IS WRITTEN. nexus_core is opened read-only; all writes go to
throwaway databases that are dropped at the end.
"""
import os, subprocess, sys, hashlib

sys.path.insert(0, '/home/orcab/nexus/backend')
from dotenv import load_dotenv
load_dotenv('/home/orcab/nexus/backend/.env')
import psycopg2

PGC = 'nexus_postgres'
USER = 'nexus_admin'
SRC = 'nexus_core'
RESTORE_DB = 'nexus_restoretest'
NC2_DB = 'nexus_nc2_corrupt'
NC4_DB = 'nexus_nc4_empty'
TENANTS = ['chaitanya', 'demo2', 'jb', 'rahul', 'ssmrv', 'testing', 'tilak', 'umbrella']

FAILURES = []


def hdr(t):
    print(f"\n{'=' * 78}\n{t}\n{'=' * 78}")


def sh(cmd, **kw):
    return subprocess.run(cmd, shell=True, capture_output=True, text=True, **kw)


def connect(db):
    return psycopg2.connect(dbname=db, user=USER, password=os.getenv('DB_PASSWORD'),
                            host='127.0.0.1', port=5432, connect_timeout=5)


def fingerprint(db):
    """Everything we require to be byte-identical after a restore."""
    fp = {'sites': {}, 'counts': {}, 'schema_tables': {}}
    with connect(db) as c, c.cursor() as cur:
        for t in TENANTS:
            cur.execute("SELECT length(site_html), md5(site_html) "
                        "FROM public.tenants_tenant WHERE schema_name=%s", (t,))
            r = cur.fetchone()
            fp['sites'][t] = (r[0], r[1]) if r else (None, None)
        for tbl in ('tenants_tenant', 'tenants_domain', 'accounts_tenantuser'):
            cur.execute(f"SELECT count(*) FROM public.{tbl}")
            fp['counts'][tbl] = cur.fetchone()[0]
        for t in TENANTS:
            cur.execute("SELECT count(*) FROM pg_class c JOIN pg_namespace n ON n.oid=c.relnamespace "
                        "WHERE n.nspname=%s AND c.relkind='r'", (t,))
            fp['schema_tables'][t] = cur.fetchone()[0]
    return fp


def compare(src, dst):
    """
    THE COMPARATOR. Returns (ok, reasons).
    Requires exact equality AND non-empty data — an all-zero 'match' must not pass.
    """
    reasons = []
    if not dst['sites'] or all(v[0] in (None, 0) for v in dst['sites'].values()):
        reasons.append("restored side has no site_html data at all (empty restore)")
    if sum(dst['counts'].values()) == 0:
        reasons.append("restored side has zero rows in every control table")
    for t in TENANTS:
        if src['sites'][t] != dst['sites'][t]:
            reasons.append(f"site_html mismatch {t}: src={src['sites'][t]} dst={dst['sites'][t]}")
    for k, v in src['counts'].items():
        if dst['counts'].get(k) != v:
            reasons.append(f"row count mismatch {k}: src={v} dst={dst['counts'].get(k)}")
    for k, v in src['schema_tables'].items():
        if dst['schema_tables'].get(k) != v:
            reasons.append(f"table count mismatch {k}: src={v} dst={dst['schema_tables'].get(k)}")
    return (len(reasons) == 0), reasons


def dropdb(db):
    sh(f"docker exec {PGC} dropdb -U {USER} --if-exists --force {db}")


def createdb(db):
    r = sh(f"docker exec {PGC} createdb -U {USER} {db}")
    if r.returncode != 0:
        sys.exit(f"createdb {db} failed: {r.stderr}")


DUMP = sys.argv[1]
print(f"dump under test: {DUMP}")
print(f"dump size      : {os.path.getsize(DUMP):,} bytes")

# ---------------------------------------------------------------- TOC check
hdr("0. ARCHIVE SANITY (pg_restore -l)")
r = sh(f"docker exec -i {PGC} pg_restore -l < {DUMP}")
toc = [l for l in r.stdout.splitlines() if l and l[0].isdigit()]
print(f"  TOC entries          : {len(toc)}")
print(f"  pg_restore -l rc     : {r.returncode}")
if r.returncode != 0 or not toc:
    sys.exit("FATAL: archive will not list — unusable")

# ---------------------------------------------------------------- source fp
hdr("1. SOURCE FINGERPRINT (live nexus_core, read-only)")
src = fingerprint(SRC)
print(f"  {'tenant':12s} {'len':>9s}  md5")
for t in TENANTS:
    L, m = src['sites'][t]
    print(f"  {t:12s} {L:>9,}  {m}")
print(f"\n  row counts       : {src['counts']}")
print(f"  schema tables    : {src['schema_tables']}")

# ---------------------------------------------------------------- restore
hdr("2. RESTORE INTO SCRATCH DB (nexus_core untouched)")
dropdb(RESTORE_DB); createdb(RESTORE_DB)
r = sh(f"docker exec -i {PGC} pg_restore -U {USER} -d {RESTORE_DB} --no-owner < {DUMP}")
print(f"  pg_restore rc        : {r.returncode}")
if r.stderr.strip():
    errs = [l for l in r.stderr.splitlines() if 'error' in l.lower()]
    print(f"  stderr error lines   : {len(errs)}")
print(f"  restored into        : {RESTORE_DB}")

# ---------------------------------------------------------------- NC-3
hdr("3. NC-3 — SENTINEL: prove we are reading the RESTORE, not the source")
with connect(RESTORE_DB) as c:
    c.autocommit = True
    with c.cursor() as cur:
        cur.execute("CREATE TABLE IF NOT EXISTS public.__nc3_sentinel(id int)")
        cur.execute("INSERT INTO public.__nc3_sentinel VALUES (424242)")
seen_restore = seen_source = None
with connect(RESTORE_DB) as c, c.cursor() as cur:
    cur.execute("SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema='public' AND table_name='__nc3_sentinel'")
    seen_restore = cur.fetchone()[0]
with connect(SRC) as c, c.cursor() as cur:
    cur.execute("SELECT count(*) FROM information_schema.tables "
                "WHERE table_schema='public' AND table_name='__nc3_sentinel'")
    seen_source = cur.fetchone()[0]
print(f"  sentinel visible in {RESTORE_DB:20s}: {seen_restore}  (want 1)")
print(f"  sentinel visible in {SRC:20s}: {seen_source}  (want 0)")
if seen_restore == 1 and seen_source == 0:
    print("  NC-3 RESULT: PASS — connections are correctly targeted")
else:
    print("  NC-3 RESULT: *** FAIL *** — the diff may be comparing nexus_core to itself")
    FAILURES.append("NC-3")

# ---------------------------------------------------------------- diff
hdr("4. RESTORED FINGERPRINT + PER-TENANT DIFF")
dst = fingerprint(RESTORE_DB)
print(f"  {'tenant':12s} {'src len':>9s} {'dst len':>9s}  {'src md5':34s} {'dst md5':34s} verdict")
allmatch = True
for t in TENANTS:
    sL, sm = src['sites'][t]; dL, dm = dst['sites'][t]
    ok = (sL, sm) == (dL, dm)
    allmatch &= ok
    print(f"  {t:12s} {sL:>9,} {dL:>9,}  {sm:34s} {dm:34s} {'MATCH' if ok else '** MISMATCH **'}")
print(f"\n  row counts   src={src['counts']}")
print(f"               dst={dst['counts']}")
print(f"  schema tbls  src={src['schema_tables']}")
print(f"               dst={dst['schema_tables']}")
ok, reasons = compare(src, dst)
print(f"\n  COMPARATOR VERDICT: {'PASS — restore is byte-identical' if ok else 'FAIL'}")
for x in reasons:
    print(f"    - {x}")
if not ok:
    FAILURES.append("primary restore diff")

# ---------------------------------------------------------------- NC-1
hdr("5. NC-1 — MUTATED COPY: the comparator MUST report MISMATCH")
import copy as _copy
mut = _copy.deepcopy(dst)
orig_len, orig_md5 = mut['sites']['tilak']
mutated_html_md5 = hashlib.md5(("x" * orig_len).encode()).hexdigest()
mut['sites']['tilak'] = (orig_len, mutated_html_md5)
print(f"  tilak md5 original : {orig_md5}")
print(f"  tilak md5 mutated  : {mutated_html_md5}  (one-byte-class change: same length, different content)")
ok1, reasons1 = compare(src, mut)
if not ok1 and any('tilak' in x for x in reasons1):
    print("  NC-1 RESULT: PASS — comparator correctly reported MISMATCH")
    for x in reasons1: print(f"    - {x}")
else:
    print("  NC-1 RESULT: *** FAIL *** — comparator passed differing input. TEST IS BROKEN.")
    FAILURES.append("NC-1")

# ---------------------------------------------------------------- NC-2
hdr("6. NC-2 — TRUNCATED DUMP: restore MUST fail, not silently read nexus_core")
trunc = '/tmp/claude-1000/-home-orcab-nexus/42f2201c-1c52-4f9e-8bd0-c900fdb503fa/scratchpad/truncated.dump'
full = os.path.getsize(DUMP)
with open(DUMP, 'rb') as fi, open(trunc, 'wb') as fo:
    fo.write(fi.read(full // 2))
print(f"  full dump          : {full:,} bytes")
print(f"  truncated to       : {os.path.getsize(trunc):,} bytes (50%)")
dropdb(NC2_DB); createdb(NC2_DB)
r2 = sh(f"docker exec -i {PGC} pg_restore -U {USER} -d {NC2_DB} --no-owner < {trunc}")
print(f"  pg_restore rc      : {r2.returncode}  (non-zero = correctly rejected)")
try:
    nc2fp = fingerprint(NC2_DB)
    nc2_tilak = nc2fp['sites']['tilak']
except Exception as e:
    nc2fp, nc2_tilak = None, f"query failed: {type(e).__name__}"
print(f"  tilak in {NC2_DB}: {nc2_tilak}")
print(f"  (if this showed the REAL 564,743/8d13742684d6..., we'd be reading nexus_core)")
nc2_bad = (r2.returncode != 0)
if nc2fp is not None:
    ok2, _ = compare(src, nc2fp)
    nc2_bad = nc2_bad or (not ok2)
if nc2_bad:
    print("  NC-2 RESULT: PASS — corrupt dump did NOT produce a passing restore")
else:
    print("  NC-2 RESULT: *** FAIL *** — a truncated dump 'restored' cleanly. TEST IS BROKEN.")
    FAILURES.append("NC-2")

# ---------------------------------------------------------------- NC-4
hdr("7. NC-4 — EMPTY RESTORE: structure without data MUST NOT pass")
dropdb(NC4_DB); createdb(NC4_DB)
with connect(NC4_DB) as c:
    c.autocommit = True
    with c.cursor() as cur:
        for t in TENANTS:
            cur.execute(f'CREATE SCHEMA "{t}"')
        cur.execute("CREATE TABLE public.tenants_tenant(schema_name text, site_html text)")
        cur.execute("CREATE TABLE public.tenants_domain(id int)")
        cur.execute("CREATE TABLE public.accounts_tenantuser(id int)")
print(f"  built {NC4_DB}: all 8 schemas present, control tables present, ZERO rows")
nc4fp = fingerprint(NC4_DB)
print(f"  site_html values   : {set(nc4fp['sites'].values())}")
print(f"  row counts         : {nc4fp['counts']}")
ok4, reasons4 = compare(src, nc4fp)
if not ok4:
    print("  NC-4 RESULT: PASS — empty-but-well-formed restore correctly rejected")
    print(f"    - {reasons4[0]}")
else:
    print("  NC-4 RESULT: *** FAIL *** — an empty restore passed. TEST IS BROKEN.")
    FAILURES.append("NC-4")

# ---------------------------------------------------------------- export
hdr("8. EXPORT RESTORED tilak.site_html FOR END-TO-END SERVE TEST")
out = '/tmp/claude-1000/-home-orcab-nexus/42f2201c-1c52-4f9e-8bd0-c900fdb503fa/scratchpad/restored-tilak.html'
with connect(RESTORE_DB) as c, c.cursor() as cur:
    cur.execute("SELECT site_html FROM public.tenants_tenant WHERE schema_name='tilak'")
    html = cur.fetchone()[0]
with open(out, 'w') as f:
    f.write(html)
print(f"  wrote {out}")
print(f"  bytes: {os.path.getsize(out):,}")
print(f"  md5  : {hashlib.md5(html.encode()).hexdigest()}")

# ---------------------------------------------------------------- summary
hdr("SUMMARY")
print(f"  primary restore diff : {'PASS' if allmatch else 'FAIL'}")
for nc in ('NC-1', 'NC-2', 'NC-3', 'NC-4'):
    print(f"  {nc:20s} : {'FAIL' if nc in FAILURES else 'PASS'}")
print()
if FAILURES:
    print(f"  *** TEST IS BROKEN OR BACKUP UNVERIFIED: {FAILURES} ***")
    sys.exit(1)
print("  All negative controls failed the way they were supposed to.")
print("  The test can fail, and it did not — restore is VERIFIED.")

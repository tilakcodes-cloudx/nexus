#!/usr/bin/env node
/**
 * Regression test for the /tenants fictional-companies fallback.
 *
 * THE BUG (fixed 2026-08-07)
 * -------------------------
 * `tenants` state was initialised to SEED — five fictional companies (Acme
 * Corp, Globex, Initech, Stark Industries, Wayne Enterprises) — and the load
 * effect only replaced it `if (res.data.length)`. So:
 *
 *   API ok, ZERO tenants  -> banner "backend connected · live provisioning"
 *                            count  "5 tenants live"
 *                            cards   five companies that do not exist
 *   API unreachable       -> same five cards, count still "5 tenants live"
 *
 * It was ONE deletion away from firing: nothing blocks deleting the last
 * tenant, and the platform had gone 8 -> 1 in three days.
 *
 * WHAT THIS TEST GUARDS
 * ---------------------
 * Two halves, because either alone is insufficient:
 *
 *   1. BEHAVIOUR — the state machine, over every response shape. An empty
 *      list must render zero cards; an unreachable backend must render no
 *      count at all.
 *   2. STATIC — the source and the shipped bundle must contain no fictional
 *      company data and no `if (res.data.length)` guard. A behaviour test
 *      alone would pass against a file that had quietly reintroduced SEED for
 *      some other code path.
 *
 * Run:  node nexus-ops/test-tenants-render.mjs
 * Exit: 0 all passed, 1 any failure.
 */

import { readFileSync, readdirSync, existsSync } from 'node:fs';
import { join } from 'node:path';

const ROOT = '/home/orcab/nexus/nexus-frontend';
const PAGE = join(ROOT, 'app/tenants/page.jsx');

let pass = 0, fail = 0;
const failures = [];

function check(label, cond, detail = '') {
  if (cond) { pass++; console.log(`  PASS  ${label}`); }
  else { fail++; failures.push(label); console.log(`  FAIL  ${label}   ${detail}`); }
}

// ---------------------------------------------------------------------------
// 1. BEHAVIOUR — the state machine as it now stands.
// ---------------------------------------------------------------------------
// Transcribed from app/tenants/page.jsx: initial state, the load effect, and
// the render's count + region selection. If the page changes, this must be
// updated in the same commit — the static half below is what catches drift.

const FICTIONAL = ['Acme Corp', 'Globex', 'Initech', 'Stark Industries', 'Wayne Enterprises'];

function loadEffect(res) {
  let tenants = [];                 // initial state — NOT seeded
  let backend = 'checking';
  let tenantsErr = null;
  if (res.ok && Array.isArray(res.data)) {
    backend = 'live';
    tenantsErr = null;
    tenants = res.data.map((t) => ({ n: t.name, s: t.schema_name, schema: t.schema_name }));
  } else {
    backend = 'demo';
    tenants = [];
    tenantsErr = res.error || 'backend not reachable';
  }
  return { backend, tenants, tenantsErr };
}

function render({ backend, tenants, tenantsErr }) {
  const count = backend === 'checking' ? '—'
    : tenantsErr ? '—'
    : `${tenants.length} tenant${tenants.length === 1 ? '' : 's'} live`;
  const region = backend === 'checking' ? 'checking'
    : tenantsErr ? 'error'
    : tenants.length === 0 ? 'empty'
    : 'cards';
  return { count, region, cards: region === 'cards' ? tenants.map((t) => t.n) : [] };
}

console.log('=== 1. BEHAVIOUR: every response shape ===');

// --- the bug case: successful call, zero tenants -------------------------
{
  const r = render(loadEffect({ ok: true, data: [] }));
  check('empty-live: renders the EMPTY region, not cards', r.region === 'empty', r.region);
  check('empty-live: zero cards', r.cards.length === 0, r.cards);
  check('empty-live: count says "0 tenants live"', r.count === '0 tenants live', r.count);
  check('empty-live: no fictional company anywhere',
    !FICTIONAL.some((f) => JSON.stringify(r).includes(f)), r);
}

// --- unreachable ----------------------------------------------------------
{
  const r = render(loadEffect({ ok: false, data: null, error: 'TypeError: fetch failed' }));
  check('unreachable: renders the ERROR region', r.region === 'error', r.region);
  check('unreachable: zero cards', r.cards.length === 0, r.cards);
  check('unreachable: count is an em-dash, NOT a number', r.count === '—', r.count);
  check('unreachable: no fictional company anywhere',
    !FICTIONAL.some((f) => JSON.stringify(r).includes(f)), r);
}

// --- in flight ------------------------------------------------------------
{
  const r = render({ backend: 'checking', tenants: [], tenantsErr: null });
  check('checking: renders the CHECKING region', r.region === 'checking', r.region);
  check('checking: count is an em-dash, claims no number', r.count === '—', r.count);
}

// --- real data ------------------------------------------------------------
{
  const r = render(loadEffect({ ok: true, data: [{ name: 'tilak', schema_name: 'tilak' }] }));
  check('one tenant: renders cards', r.region === 'cards', r.region);
  check('one tenant: count is SINGULAR ("1 tenant live")', r.count === '1 tenant live', r.count);
  check('one tenant: the real name is shown', r.cards[0] === 'tilak', r.cards);
}
{
  const r = render(loadEffect({ ok: true, data: [{ name: 'a' }, { name: 'b' }] }));
  check('two tenants: count is PLURAL ("2 tenants live")', r.count === '2 tenants live', r.count);
}

// --- deleting the LAST tenant: the reachable path to empty ---------------
{
  // Line ~227: setTenants(prev => prev.filter(x => x.id !== t.id))
  let st = loadEffect({ ok: true, data: [{ name: 'tilak', schema_name: 'tilak' }] });
  st.tenants = st.tenants.filter((x) => x.n !== 'tilak');     // delete the only one
  const r = render(st);
  check('delete last tenant: falls to the EMPTY region', r.region === 'empty', r.region);
  check('delete last tenant: count "0 tenants live", not "5"',
    r.count === '0 tenants live', r.count);
  check('delete last tenant: no fiction reappears',
    !FICTIONAL.some((f) => JSON.stringify(r).includes(f)), r);
}

// --- creating into an empty registry -------------------------------------
{
  // Line ~325: setTenants(prev => [newTenant, ...prev])
  let st = loadEffect({ ok: true, data: [] });
  st.tenants = [{ n: 'brandnew', s: 'brandnew' }, ...st.tenants];
  const r = render(st);
  check('create into empty: switches to cards', r.region === 'cards', r.region);
  check('create into empty: count "1 tenant live"', r.count === '1 tenant live', r.count);
}

// --- the specific regression: empty must OVERWRITE, never be skipped ------
{
  // Simulate the old buggy guard to prove this test would have caught it.
  function buggyLoad(res, seeded) {
    let tenants = seeded, backend = 'checking';
    if (res.ok && Array.isArray(res.data)) {
      backend = 'live';
      if (res.data.length) tenants = res.data.map((t) => ({ n: t.name }));
    } else backend = 'demo';
    return { backend, tenants, tenantsErr: null };
  }
  const seeded = FICTIONAL.map((n) => ({ n }));
  const buggy = render(buggyLoad({ ok: true, data: [] }, seeded));
  check('control: the OLD guard DOES leak fiction (test can detect it)',
    FICTIONAL.some((f) => buggy.cards.includes(f)) && buggy.count === '5 tenants live',
    buggy);
}

// ---------------------------------------------------------------------------
// 2. STATIC — the source and the shipped bundle.
// ---------------------------------------------------------------------------
console.log('\n=== 2. STATIC: source and shipped bundle ===');

const src = readFileSync(PAGE, 'utf8');

// The names may appear in the explanatory comment; they must NOT appear in code.
const codeOnly = src.split('\n')
  .filter((l) => !l.trim().startsWith('//') && !l.trim().startsWith('*') && !l.trim().startsWith('/*'))
  .join('\n');

for (const name of FICTIONAL) {
  check(`source: "${name}" absent from CODE (comments allowed)`,
    !codeOnly.includes(name), 'still present in a code line');
}
check('source: no `const SEED` declaration', !/const\s+SEED\s*=/.test(codeOnly), 'SEED redeclared');
check('source: no useState(SEED)', !/useState\(\s*SEED\s*\)/.test(codeOnly), 'seeded again');
check('source: the `if (res.data.length)` guard is GONE',
  !/if\s*\(\s*res\.data\.length\s*\)/.test(codeOnly), 'guard reintroduced');
check('source: tenants state starts as []',
  /const\s*\[\s*tenants\s*,\s*setTenants\s*\]\s*=\s*useState\(\s*\[\s*\]\s*\)/.test(codeOnly),
  'initial state is not []');
check('source: tenantsErr state exists',
  /const\s*\[\s*tenantsErr\s*,/.test(codeOnly), 'no error state');

// --- shipped bundle -------------------------------------------------------
const chunkDir = join(ROOT, '.next/static/chunks/app/tenants');
if (existsSync(chunkDir)) {
  const files = readdirSync(chunkDir).filter((f) => f.endsWith('.js'));
  const bundle = files.map((f) => readFileSync(join(chunkDir, f), 'utf8')).join('\n');
  check(`bundle: found ${files.length} chunk(s) to inspect`, files.length > 0, files);
  for (const name of FICTIONAL) {
    // Count matches rather than branching on a pipeline's exit status — the
    // mistake that produced a false alarm during the security-posture work.
    const hits = bundle.split(name).length - 1;
    check(`bundle: "${name}" shipped 0 times`, hits === 0, `${hits} hits`);
  }
  check('bundle: no acme/globex/initech/stark/wayne .nexus.local subdomains',
    !/(acme|globex|initech|stark|wayne)\.nexus\.local/.test(bundle), 'subdomain shipped');
} else {
  check('bundle: .next build present to inspect', false, `${chunkDir} missing — run npm run build`);
}

// ---------------------------------------------------------------------------
console.log('\n' + '='.repeat(62));
console.log(`  ${pass} passed, ${fail} failed`);
if (failures.length) {
  console.log('  FAILED:');
  for (const f of failures) console.log(`    - ${f}`);
}
console.log('='.repeat(62));
process.exit(fail ? 1 : 0);

#!/usr/bin/env python3
"""
Keeps B1-CONTAINER-CONTRACT.md honest against the LIVE Kyverno policy.

WHY THIS EXISTS
---------------
B1 documents what a tenant container must satisfy. A security document that
drifts from the control it describes is worse than no document: it is a
confident, specific, wrong answer, and everyone downstream believes it.

So B1 is not allowed to be maintained by hand alongside the policy. This test
reads the policy OUT OF THE CLUSTER and asserts that the two agree:

  * every rule enforced by the cluster is documented in B1
  * every rule documented in B1 is actually enforced by the cluster
  * B1 does not claim an action ("Enforce") the cluster is not applying
  * the webhook that makes any of it real is registered and fail-closed

The third and fourth matter most. A policy sitting at Audit while B1 says
containers are rejected is exactly the shape of every failure this project has
recorded: an object that exists, a document that asserts, and nothing that
actually blocks. See CLAUDE.md hard rule #2.

Run:  backend/venv/bin/python nexus-ops/test-container-contract.py
      (needs cluster access; KUBECONFIG must be set)
Exit: 0 all passed, 1 any failure.
"""

import json
import os
import re
import subprocess
import sys

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
B1 = os.path.join(REPO, 'nexus-ops', 'B1-CONTAINER-CONTRACT.md')
POLICY_FILE = os.path.join(REPO, 'nexus-ops', 'kyverno-tenant-baseline.yaml')
POLICY_NAME = 'nexus-tenant-baseline'
KUBECTL = '/usr/local/bin/kubectl'

PASS = FAIL = 0
FAILURES = []


def check(label, cond, detail=''):
    global PASS, FAIL
    if cond:
        PASS += 1
        print('  PASS  %s' % label)
    else:
        FAIL += 1
        FAILURES.append(label)
        print('  FAIL  %s   %s' % (label, detail))


def eq(label, actual, expected):
    check(label, actual == expected, 'got %r want %r' % (actual, expected))


def kubectl(args):
    env = dict(os.environ)
    env.setdefault('KUBECONFIG', '/home/orcab/.kube/config')
    return subprocess.run([KUBECTL] + args, capture_output=True, text=True,
                          timeout=30, env=env)


# ---------------------------------------------------------------------------
print('=== 1. THE LIVE POLICY (read from the cluster, not the file) ===')

r = kubectl(['get', 'clusterpolicy', POLICY_NAME, '-o', 'json'])
if r.returncode != 0:
    # Do NOT treat an unreachable cluster as a pass. Same three-state discipline
    # as the drift detector's signal 2: unknown is not clean.
    print('  FAIL  cannot read the live policy: %s' % (r.stderr or '').strip()[:200])
    print('        This is UNKNOWN, not CLEAN. The contract may or may not be')
    print('        enforced; this test cannot tell. Exiting non-zero.')
    sys.exit(1)

policy = json.loads(r.stdout)
rules = policy['spec']['rules']
live_names = sorted(x['name'] for x in rules)
actions = sorted({x['validate'].get('failureAction') for x in rules})

check('policy exists and has rules', bool(rules), len(rules))
print('  live rules: %s' % ', '.join(live_names))

eq('every rule is at Enforce (not Audit)', actions, ['Enforce'])
eq('policy is fail-closed', policy['spec'].get('failurePolicy'), 'Fail')

for x in rules:
    scope = x['match']['any'][0]['resources']
    eq('%-32s scoped to tenant-*' % x['name'], scope.get('namespaces'), ['tenant-*'])

# ---------------------------------------------------------------------------
print()
print('=== 2. B1 DOCUMENTS EXACTLY WHAT IS ENFORCED ===')

doc = open(B1).read()


def norm(text):
    """Collapse markdown into comparable prose.

    B1 wraps at ~76 columns and quotes rejection messages as blockquotes, so a
    phrase like "admitted unchecked" is split across a newline and prefixed
    with "> ". Naive `' '.join(text.split())` leaves the ">" tokens in place and
    every quote check fails for a formatting reason rather than a real
    disagreement. Strip the markers, then collapse whitespace.
    """
    lines = [re.sub(r'^\s*>\s?', '', ln) for ln in text.splitlines()]
    return ' '.join(' '.join(lines).split())


DOC = norm(doc)
# Rule names appear as `### 1.N \`rule-name\`` headings.
documented = sorted(set(re.findall(r'^###\s+\d+\.\d+\s+`([a-z0-9-]+)`', doc, re.M)))
print('  documented rules: %s' % ', '.join(documented))

eq('B1 documents every enforced rule', documented, live_names)

missing = [n for n in live_names if n not in documented]
extra = [n for n in documented if n not in live_names]
check('no enforced rule is undocumented', not missing, missing)
check('B1 claims no rule that is not enforced', not extra, extra)

# The literal rejection message must appear in B1, so the doc quotes what a
# caller actually sees rather than a paraphrase that ages badly.
for x in rules:
    msg = x['validate']['message']
    # First distinctive fragment of the message.
    frag = msg.split(':', 1)[1].strip().split('.')[0][:48]
    check('B1 quotes the real message for %s' % x['name'], frag in DOC, frag)

# ---------------------------------------------------------------------------
print()
print('=== 3. THE WEBHOOK — without it the policy is decoration ===')

r = kubectl(['get', 'validatingwebhookconfiguration',
             'kyverno-resource-validating-webhook-cfg', '-o', 'json'])
if r.returncode != 0:
    check('resource webhook is registered', False,
          'ABSENT — Kyverno deregisters it on graceful shutdown; see B1 5.2')
else:
    wh = json.loads(r.stdout).get('webhooks') or []
    check('resource webhook is registered', bool(wh), len(wh))
    if wh:
        h = wh[0]
        eq('webhook is fail-closed', h.get('failurePolicy'), 'Fail')
        sel = json.dumps(h.get('namespaceSelector', {}))
        check('webhook is scoped by the nexus-tenant label', 'nexus-tenant' in sel, sel)
        # The scoping claim in B1 3 is only true if the webhook carries it.
        check('B1 documents that scoping', 'nexus-tenant' in doc, '')
        kinds = [k for r_ in h.get('rules', []) for k in r_.get('resources', [])]
        check('webhook intercepts pods', 'pods' in kinds, kinds)
        check('webhook does NOT intercept replicasets (stale-history trap)',
              'replicasets' not in kinds, kinds)

# ---------------------------------------------------------------------------
print()
print('=== 4. B1 STATES ITS OWN LIMITS ===')
# A contract listing only what it enforces invites the reader to assume the
# rest. These are the four gaps that actually exist today; if one is ever
# closed, this test should be updated deliberately.
for phrase in ('No registry allowlist', 'No digest requirement',
               'No signature', 'No vulnerability scanning'):
    check('B1 states: %s' % phrase, phrase.lower() in doc.lower(), '')

check('B1 documents the graceful-shutdown gap (5.2)',
      'deregisters' in DOC and 'admitted unchecked' in DOC, '')
check('B1 says the host is out of scope',
      'nexus-backend' in DOC and 'None are pods' in DOC, '')

# ---------------------------------------------------------------------------
print()
print('=== 5. THE COMMITTED FILE MATCHES THE LIVE POLICY ===')
# The cluster is the source of truth for B1, but a committed file that has
# drifted from the cluster means the next `kubectl apply` silently changes
# enforcement. Compare rule names and actions.
src = open(POLICY_FILE).read()
file_names = sorted(set(re.findall(r'^\s*-\s+name:\s+([a-z0-9-]+)\s*$', src, re.M)))
eq('committed policy file lists the same rules', file_names, live_names)
check('committed file has no leftover Audit action',
      'failureAction: Audit' not in src, 'found Audit in the committed file')

print()
print('=' * 64)
print('  %d passed, %d failed' % (PASS, FAIL))
if FAILURES:
    print('  FAILED:')
    for f in FAILURES:
        print('    - %s' % f)
print('=' * 64)
sys.exit(1 if FAIL else 0)

#!/usr/bin/env python3
"""
Prove the Django provisioner emits the HARDENED tenant spec — the one Terraform
ran for ssmrv — WITHOUT touching a cluster.

This is step 1's verification in SSMRV-WORKLOAD-HANDOFF.md. The claim being
tested is narrow and specific:

    when the ssmrv workload is handed to Django, Django's patch must be INERT
    against the object Terraform leaves behind

If it is not inert, the handoff silently rolls ssmrv onto a weaker pod — which
is the failure this whole migration exists to prevent. So the emitted spec is
compared FIELD BY FIELD against the committed live baseline, not eyeballed.

Run:  backend/venv/bin/python nexus-ops/test-provisioner-spec.py
Exit: 0 all passed, 1 any failure.

No cluster contact, no Django settings needed — k8s_provisioner imports only the
kubernetes client, and building an object never calls the API.
"""
import os
import sys

import yaml
from kubernetes import client as k8s

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'backend'))

from tenants.k8s_provisioner import (  # noqa: E402
    POD_CPU_LIMIT_M, POD_CPU_REQUEST_M, POD_MEM_LIMIT_MI, POD_MEM_REQUEST_MI,
    QUOTA_MEM_LIMIT_PER_POD_MI, TENANT_CONTAINER_PORT, TENANT_IMAGE,
    TENANT_MAX_REPLICAS, TENANT_MIN_REPLICAS, TENANT_RUN_AS_UID,
    build_tenant_deployment, build_tenant_service,
)

BASELINE = os.path.join(REPO, 'nexus-ops', 'ssmrv-handoff-baseline')

# ---------------------------------------------------------------------------
# PATHS WHERE THE EMITTED SPEC IS KNOWINGLY AHEAD OF LIVE ssmrv.
#
# EMPTY AGAIN as of 2026-08-04, and that is the point of the mechanism rather
# than a sign it was unnecessary. The Checkov hardening (CKV_K8S_40/38/31) moved
# the provisioner and terraform/main.tf while live ssmrv still ran the old spec,
# so for that window this held five paths and the patch was deliberately NOT
# inert. `terraform apply` then closed it, the baseline below was re-captured
# from the live object, and the divergence went to zero.
#
# So the inertness claim is RESTORED: Django's patch against ssmrv is once again
# a no-op. Leave this empty until the next intentional divergence.
#
# It is an allowlist, not a suppression, and the check below reads it in BOTH
# directions: every path here must genuinely still diverge, and nothing outside
# it may diverge at all. A path that stops diverging fails just as loudly as one
# that appears — which is what makes it self-cleaning instead of rotting into a
# blanket exemption.
#
# ONE HONEST LIMIT, learned on 2026-08-04: this compares against the COMMITTED
# baseline file, not the live cluster. Applying to the cluster does NOT make
# this test fail on its own — re-capturing the baseline is what does. Do both in
# the same change, or the test will keep reporting a divergence that reality has
# already closed.
PENDING_APPLY = set()

PASS = FAIL = 0


def check(label, got, want):
    global PASS, FAIL
    if got == want:
        PASS += 1
        print(f"  PASS  {label}")
    else:
        FAIL += 1
        print(f"  FAIL  {label}\n          got:  {got!r}\n          want: {want!r}")


def _quantity(value):
    """
    Kubernetes NORMALISES resource quantities on write: the quota Terraform
    created as `2000m` is stored and read back as `2`. Comparing the strings
    reports a difference that does not exist.
    """
    if isinstance(value, str) and value.endswith('m'):
        try:
            return float(value[:-1]) / 1000.0
        except ValueError:
            return value
    try:
        return float(value)
    except (TypeError, ValueError):
        return value


def check_quantity(label, got, want):
    check(label, _quantity(got), _quantity(want))


def _subset(emitted, live, path=''):
    """
    Every field the provisioner SETS must already hold that value live.
    Returns the first mismatching path, or None.

    Subset, not equality, and the distinction is the whole point: a
    strategic-merge patch only writes the fields it carries. Fields the emitted
    spec OMITS are left untouched on the live object, so API-server defaults
    (scheme: HTTP, defaultMode: 420, mountPropagation: None, privileged: false)
    are NOT divergence — comparing for equality flags all of them and produces a
    test that cries wolf on its first run.
    """
    if isinstance(emitted, dict):
        if not isinstance(live, dict):
            return path or '.'
        for key, value in emitted.items():
            sub = _subset(value, live.get(key), f"{path}.{key}")
            if sub:
                return sub
        return None
    if isinstance(emitted, list):
        if not isinstance(live, list) or len(emitted) != len(live):
            return path or '.'
        for index, value in enumerate(emitted):
            sub = _subset(value, live[index], f"{path}[{index}]")
            if sub:
                return sub
        return None
    if _quantity(emitted) != _quantity(live):
        return path or '.'
    return None


def _all_diffs(emitted, live, path=''):
    """
    Like _subset, but collects EVERY divergent path instead of stopping at the
    first. _subset answers "is the patch inert"; once the answer is a deliberate
    "no", the useful question becomes "diverging exactly where we intended", and
    that needs the whole set.
    """
    if isinstance(emitted, dict):
        if not isinstance(live, dict):
            return [path or '.']
        out = []
        for key, value in emitted.items():
            out += _all_diffs(value, live.get(key), f"{path}.{key}" if path else key)
        return out
    if isinstance(emitted, list):
        if not isinstance(live, list) or len(emitted) != len(live):
            return [path or '.']
        out = []
        for index, value in enumerate(emitted):
            out += _all_diffs(value, live[index], f"{path}[{index}]")
        return out
    if _quantity(emitted) != _quantity(live):
        return [path or '.']
    return []


def check_inert(label, emitted, live):
    """The patch is inert for this field iff emitted is a subset of live."""
    global PASS, FAIL
    bad = _subset(emitted, live)
    if bad is None:
        PASS += 1
        print(f"  PASS  {label}")
    else:
        FAIL += 1
        print(f"  FAIL  {label}  (diverges at {bad})")
        print(f"          emitted: {emitted!r}")
        print(f"          live:    {live!r}")


def load(name):
    with open(os.path.join(BASELINE, name)) as fh:
        return yaml.safe_load(fh)


def serialize(obj):
    """kubernetes model -> plain camelCase dict, directly comparable to the YAML."""
    return k8s.ApiClient().sanitize_for_serialization(obj)


def by_name(items, name, key='name'):
    for item in items or []:
        if item.get(key) == name:
            return item
    return None


# ---------------------------------------------------------------------------
print("\n=== emitted Deployment vs live baseline (terraform-owned ssmrv) ===")

live = load('deploy.yaml')
live_pod = live['spec']['template']['spec']
live_ctr = live_pod['containers'][0]

emitted = serialize(build_tenant_deployment('ssmrv', 'deadbeefdeadbeef'))
emit_pod = emitted['spec']['template']['spec']
emit_ctr = emit_pod['containers'][0]

# --- the fields that MUST match, or the patch is not inert -----------------
check("image (digest-pinned)", emit_ctr['image'], live_ctr['image'])
check("imagePullPolicy", emit_ctr['imagePullPolicy'], live_ctr['imagePullPolicy'])
check("containerPort", emit_ctr['ports'][0]['containerPort'], live_ctr['ports'][0]['containerPort'])
check("port name", emit_ctr['ports'][0].get('name'), live_ctr['ports'][0].get('name'))
check_inert("resources", emit_ctr['resources'], live_ctr['resources'])
check_inert("livenessProbe", emit_ctr['livenessProbe'], live_ctr['livenessProbe'])
check_inert("readinessProbe", emit_ctr['readinessProbe'], live_ctr['readinessProbe'])
check("replicas", emitted['spec']['replicas'], live['spec']['replicas'])
check_inert("selector", emitted['spec']['selector'], live['spec']['selector'])

for vol in ('site', 'tmp', 'nginx-cache'):
    check_inert(f"volume {vol}", by_name(emit_pod['volumes'], vol), by_name(live_pod['volumes'], vol))
    check_inert(f"volumeMount {vol}", by_name(emit_ctr['volumeMounts'], vol),
                by_name(live_ctr['volumeMounts'], vol))

# --- the field that step 2 existed to close --------------------------------
print("\n=== container name: the step-2 gap, now CLOSED ===")
# Until step 2 (applied 2026-08-04) the live container was named `app` while the
# provisioner emits `{schema}-app`. Containers merge on `name`, so a patch would
# have ADDED a second container rather than replacing one, and the two would then
# fight over port 8080. Terraform renamed it while Terraform still owned the
# object, which is what makes Django's first patch inert.
#
# This assertion is the regression guard: if either name drifts again, the wedge
# comes back, and it comes back SILENTLY — the patch succeeds, the Deployment
# object is valid, and only the second container crashes.
check("live container name", live_ctr['name'], 'ssmrv-app')
check("emitted container name", emit_ctr['name'], 'ssmrv-app')
check("names MATCH -> patch replaces in place, does not add", emit_ctr['name'], live_ctr['name'])

# The whole claim in one assertion, rather than 17 field comparisons that a
# reader has to add up. Until 2026-08-04 this was "the patch is INERT" — the
# entire emitted spec being a subset of live. The Checkov hardening made that
# deliberately false, so the claim is now the tighter one:
#
#     the patch diverges from live ssmrv at EXACTLY the paths the hardening
#     moved, and nowhere else
#
# which is strictly stronger than the old assertion was, because it pins the
# divergence instead of only forbidding it. An unintended change to any other
# field still fails here, and so does an intended one that someone forgot to
# declare.
print("\n=== THE CLAIM: divergence from live ssmrv is EXACTLY the hardening ===")
diffs = set(_all_diffs(emit_ctr, live_ctr, 'container')) | set(_all_diffs(
    {k: v for k, v in emit_pod.items() if k != 'containers'},
    {k: v for k, v in live_pod.items() if k != 'containers'}, 'pod'))
check("divergence set == PENDING_APPLY", diffs, PENDING_APPLY)
if diffs != PENDING_APPLY:
    for extra in sorted(diffs - PENDING_APPLY):
        print(f"          UNEXPECTED divergence: {extra}")
    for gone in sorted(PENDING_APPLY - diffs):
        print(f"          no longer diverges (applied? empty it): {gone}")

# These were "the divergence hardens ssmrv rather than weakening it" while the
# apply was outstanding. Now that it has landed they assert the stronger thing:
# LIVE ssmrv carries all three controls. Keeping them pointed at the baseline
# (not at the emitted spec) is deliberate — it means a future re-capture that
# picks up a WEAKENED cluster fails here, instead of silently redefining the
# thing the rest of the file compares against.
print("\n=== live ssmrv actually carries the hardening (baseline, not emitted) ===")
check("live pod runs at the high uid", live_pod['securityContext']['runAsUser'], TENANT_RUN_AS_UID)
check("live pod fsGroup tracks it", live_pod['securityContext']['fsGroup'], TENANT_RUN_AS_UID)
check("live container runs at the high uid", live_ctr['securityContext']['runAsUser'], TENANT_RUN_AS_UID)
check("live uid is above the host-collision range",
      live_pod['securityContext']['runAsUser'] > 10000, True)
check("live pod has RuntimeDefault seccomp",
      live_pod['securityContext']['seccompProfile']['type'], 'RuntimeDefault')
check("live pod mounts NO ServiceAccount token",
      live_pod['automountServiceAccountToken'], False)

# ---------------------------------------------------------------------------
print("\n=== hardening present in its own right (not just 'matches baseline') ===")
sc = emit_ctr['securityContext']
check("allowPrivilegeEscalation false", sc['allowPrivilegeEscalation'], False)
check("readOnlyRootFilesystem true", sc['readOnlyRootFilesystem'], True)
check("runAsNonRoot true", sc['runAsNonRoot'], True)
check("runAsUser == TENANT_RUN_AS_UID", sc['runAsUser'], TENANT_RUN_AS_UID)
# The threshold, not the literal: CKV_K8S_40 is about the RANGE (uids under
# 10000 collide with host accounts), so asserting `== 10101` would pass a future
# edit to 9999 that re-breaks the check for the reason it exists.
check("runAsUser above the 10000 host-collision range", sc['runAsUser'] > 10000, True)
check("pod uid matches container uid", emit_pod['securityContext']['runAsUser'], sc['runAsUser'])
# The coupling that CrashLoopBackOffs the tenant if broken — Kubernetes
# group-owns the tmpfs emptyDirs to fsGroup, so a mismatch makes /tmp unwritable
# and nginx dies with `mkdir() "/tmp/proxy_temp" failed (13: Permission denied)`.
# Reproduced deliberately as a control before this was written.
check("fsGroup tracks runAsUser (or /tmp is unwritable)",
      emit_pod['securityContext']['fsGroup'], sc['runAsUser'])
check("capabilities drop ALL", sc['capabilities']['drop'], ['ALL'])
check("image is digest-pinned", '@sha256:' in emit_ctr['image'], True)
check("image is nginx-unprivileged", 'nginx-unprivileged' in emit_ctr['image'], True)
check("TENANT_IMAGE constant used", emit_ctr['image'], TENANT_IMAGE)

# ---------------------------------------------------------------------------
# TENANT-SUPPLIED IMAGE (added 2026-08-19). build_tenant_deployment() gained an
# optional `image`; every tenant created before that has image='' and must emit
# EXACTLY the spec it did before the parameter existed.
#
# The assertion that carries the weight is not "the custom image appears". It is
# that the custom spec and the default spec differ in the image field AND
# NOTHING ELSE. The hardening is what makes a tenant-supplied image tolerable to
# run at all, so a change that silently relaxed one securityContext field for
# custom images would be invisible to any per-field check written by hand.
# Diffing the whole rendered spec cannot miss a field nobody thought to assert.
print("\n=== tenant-supplied image: only the image field may differ ===")

CUSTOM = 'registry.example.com:5000/acme/web:v1.2.3'
emit_default = serialize(build_tenant_deployment('ssmrv', 'HASH'))
emit_custom = serialize(build_tenant_deployment('ssmrv', 'HASH', image=CUSTOM))

check("default path unchanged by the new parameter", emit_default, serialize(
      build_tenant_deployment('ssmrv', 'HASH', image=None)))
check("empty string is treated as 'use the default', not as an image",
      serialize(build_tenant_deployment('ssmrv', 'HASH', image=''))
      ['spec']['template']['spec']['containers'][0]['image'], TENANT_IMAGE)
check("custom image reaches the container",
      emit_custom['spec']['template']['spec']['containers'][0]['image'], CUSTOM)


def _diff_paths(a, b, pre=''):
    """Every leaf path where two rendered specs disagree."""
    out = []
    if isinstance(a, dict) or isinstance(b, dict):
        a, b = a or {}, b or {}
        for k in sorted(set(a) | set(b)):
            out += _diff_paths(a.get(k), b.get(k), pre + '.' + k)
    elif isinstance(a, list) or isinstance(b, list):
        a, b = a or [], b or []
        for i in range(max(len(a), len(b))):
            out += _diff_paths(a[i] if i < len(a) else None,
                               b[i] if i < len(b) else None, '%s[%d]' % (pre, i))
    elif a != b:
        out.append(pre)
    return out


# ONE deliberate exception to "only the image differs": the placeholder "site" page (ConfigMap volume + mount
# at nginx's docroot) belongs to the platform-default image only. A tenant that supplies its own image must not
# have it mounted over its own files. No security field is involved; everything ELSE must still be identical.
import copy
_exp = copy.deepcopy(emit_default)
_xpod = _exp['spec']['template']['spec']
_xpod['volumes'] = [v for v in _xpod['volumes'] if v['name'] != 'site']
_xpod['containers'][0]['volumeMounts'] = [m for m in _xpod['containers'][0]['volumeMounts'] if m['name'] != 'site']
diff = _diff_paths(_exp, emit_custom)
check("custom vs default differ in EXACTLY one leaf (placeholder aside)", len(diff), 1)
check("...and that leaf is the image",
      diff, ['.spec.template.spec.containers[0].image'])
_dpod = emit_default['spec']['template']['spec']
_cpod = emit_custom['spec']['template']['spec']
check("default image still mounts the placeholder page", 'site' in [v['name'] for v in _dpod['volumes']], True)
check("custom image does NOT get the placeholder volume", 'site' in [v['name'] for v in _cpod['volumes']], False)
check("custom image does NOT mount over nginx's docroot",
      '/usr/share/nginx/html' in [m['mountPath'] for m in _cpod['containers'][0]['volumeMounts']], False)
check("custom image keeps its writable tmp and nginx-cache",
      sorted(v['name'] for v in _cpod['volumes']), ['nginx-cache', 'tmp'])

# Spelled out individually as well, because the diff above is only as good as
# _diff_paths, and these are the fields whose loss would matter most.
cust_ctr = emit_custom['spec']['template']['spec']['containers'][0]
cust_pod = emit_custom['spec']['template']['spec']
check("custom image still runs as the high uid", cust_ctr['securityContext']['runAsUser'],
      TENANT_RUN_AS_UID)
check("custom image still has a read-only rootfs",
      cust_ctr['securityContext']['readOnlyRootFilesystem'], True)
check("custom image still drops ALL capabilities",
      cust_ctr['securityContext']['capabilities']['drop'], ['ALL'])
check("custom image still forbids privilege escalation",
      cust_ctr['securityContext']['allowPrivilegeEscalation'], False)
check("custom image still gets no ServiceAccount token",
      cust_pod['automountServiceAccountToken'], False)
check("custom image still gets RuntimeDefault seccomp",
      cust_pod['securityContext']['seccompProfile']['type'], 'RuntimeDefault')
check("custom image still confined to TENANT_CONTAINER_PORT",
      cust_ctr['ports'][0]['containerPort'], TENANT_CONTAINER_PORT)
check("custom image cannot change imagePullPolicy", cust_ctr['imagePullPolicy'], 'Always')

# HONEST: an unpinned custom image is ACCEPTED. This is the door, not the guard —
# the admission controller is what will decide whether to allow it. Asserting the
# current behaviour means a future change to it cannot pass unnoticed.
check("an unpinned custom tag IS accepted today (no digest requirement yet)",
      '@sha256:' in serialize(build_tenant_deployment('ssmrv', 'HASH', image='acme/web:latest'))
      ['spec']['template']['spec']['containers'][0]['image'], False)

# ---------------------------------------------------------------------------
print("\n=== Service: targetPort follows the container to 8080 ===")
live_svc = load('svc.yaml')
emit_svc = serialize(build_tenant_service('ssmrv'))
check("service port", emit_svc['spec']['ports'][0]['port'], live_svc['spec']['ports'][0]['port'])
check("service targetPort", emit_svc['spec']['ports'][0]['targetPort'],
      live_svc['spec']['ports'][0]['targetPort'])
check("targetPort == TENANT_CONTAINER_PORT", emit_svc['spec']['ports'][0]['targetPort'],
      TENANT_CONTAINER_PORT)
check("selector", emit_svc['spec']['selector'], live_svc['spec']['selector'])

# ---------------------------------------------------------------------------
print("\n=== quota arithmetic still admits what the pods declare ===")
# The constants block is the single source of truth for three things that must
# agree. A quota that does not admit its own pods fails SILENTLY: the Deployment
# is created fine and only the PODS are refused.
quota = load('resourcequota.yaml')['spec']['hard']
check("limits.memory", f"{TENANT_MAX_REPLICAS * QUOTA_MEM_LIMIT_PER_POD_MI}Mi", quota['limits.memory'])
check_quantity("limits.cpu", f"{TENANT_MAX_REPLICAS * POD_CPU_LIMIT_M}m", quota['limits.cpu'])
check("requests.memory", f"{TENANT_MAX_REPLICAS * POD_MEM_REQUEST_MI}Mi", quota['requests.memory'])
check_quantity("requests.cpu", f"{TENANT_MAX_REPLICAS * POD_CPU_REQUEST_M}m", quota['requests.cpu'])
check("pod mem limit fits quota at HPA max",
      TENANT_MAX_REPLICAS * POD_MEM_LIMIT_MI <= TENANT_MAX_REPLICAS * QUOTA_MEM_LIMIT_PER_POD_MI, True)
check("min<=max replicas", TENANT_MIN_REPLICAS <= TENANT_MAX_REPLICAS, True)

# ---------------------------------------------------------------------------
# CONTROL. Every check above is an equality that could pass by accident if the
# comparison were broken — e.g. if `serialize` silently returned {} and the
# baseline loader did too. A test that cannot fail proves nothing (see
# verify_secretkey.sh and the docker-exec password check in CLAUDE.md).
print("\n=== control: the assertions must REJECT an unhardened spec ===")
bad = serialize(k8s.V1Container(name='x', image='nginx:alpine'))
check("unhardened container has no securityContext", bad.get('securityContext'), None)
check("unhardened image is NOT digest-pinned", '@sha256:' in bad['image'], False)
check("baseline actually loaded (non-empty)", bool(live_ctr), True)
check("emitted actually built (non-empty)", bool(emit_ctr), True)

# The subset matcher replaced strict equality above, so it must be shown to
# REJECT things — otherwise the 8 real comparisons were traded for 8 that
# cannot fail, which is exactly the trap this project keeps hitting.
check("subset REJECTS a changed value",
      _subset({'runAsUser': 0}, {'runAsUser': 101}), '.runAsUser')
check("subset REJECTS a missing key",
      _subset({'readOnlyRootFilesystem': True}, {}), '.readOnlyRootFilesystem')
check("subset REJECTS a shorter list",
      _subset({'drop': ['ALL']}, {'drop': []}), '.drop')
check("subset ACCEPTS live-only defaults (the whole reason for subset)",
      _subset({'path': '/'}, {'path': '/', 'scheme': 'HTTP'}), None)
check("subset REJECTS an unhardened container against the live one",
      _subset(bad, live_ctr) is not None, True)

# _all_diffs is new and now carries the main claim, so it gets the same
# treatment: shown to find divergence, to find ALL of it rather than just the
# first, and to stay silent when there is none.
check("all_diffs finds a changed value", _all_diffs({'runAsUser': 0}, {'runAsUser': 101}),
      ['runAsUser'])
check("all_diffs finds EVERY divergence, not just the first",
      sorted(_all_diffs({'a': 1, 'b': 2}, {'a': 9, 'b': 9})), ['a', 'b'])
check("all_diffs finds a missing key", _all_diffs({'seccompProfile': {'type': 'x'}}, {}),
      ['seccompProfile'])
check("all_diffs ACCEPTS live-only defaults", _all_diffs({'path': '/'}, {'path': '/', 'scheme': 'HTTP'}), [])
check("all_diffs is silent on identical input", _all_diffs(emit_ctr, emit_ctr), [])

# ---------------------------------------------------------------------------
total = PASS + FAIL
print(f"\n{'=' * 60}")
if FAIL:
    print(f"FAILED — {PASS}/{total} passed, {FAIL} failed")
    sys.exit(1)
print(f"ALL CHECKS PASSED — {PASS}/{total}")
sys.exit(0)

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
    TENANT_MAX_REPLICAS, TENANT_MIN_REPLICAS,
    build_tenant_deployment, build_tenant_service,
)

BASELINE = os.path.join(REPO, 'nexus-ops', 'ssmrv-handoff-baseline')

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
check_inert("container securityContext", emit_ctr['securityContext'], live_ctr['securityContext'])
check_inert("pod securityContext", emit_pod['securityContext'], live_pod['securityContext'])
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
# reader has to add up. If the ENTIRE emitted container and pod spec are subsets
# of the live ones, then every field the patch carries already holds that value
# live — which is exactly what "the patch is inert" means.
print("\n=== THE CLAIM, in one assertion: Django's patch is INERT ===")
check_inert("whole container is a subset of live", emit_ctr, live_ctr)
check_inert("whole pod spec is a subset of live",
            {k: v for k, v in emit_pod.items() if k != 'containers'},
            {k: v for k, v in live_pod.items() if k != 'containers'})

# ---------------------------------------------------------------------------
print("\n=== hardening present in its own right (not just 'matches baseline') ===")
sc = emit_ctr['securityContext']
check("allowPrivilegeEscalation false", sc['allowPrivilegeEscalation'], False)
check("readOnlyRootFilesystem true", sc['readOnlyRootFilesystem'], True)
check("runAsNonRoot true", sc['runAsNonRoot'], True)
check("runAsUser 101", sc['runAsUser'], 101)
check("capabilities drop ALL", sc['capabilities']['drop'], ['ALL'])
check("image is digest-pinned", '@sha256:' in emit_ctr['image'], True)
check("image is nginx-unprivileged", 'nginx-unprivileged' in emit_ctr['image'], True)
check("TENANT_IMAGE constant used", emit_ctr['image'], TENANT_IMAGE)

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

# ---------------------------------------------------------------------------
total = PASS + FAIL
print(f"\n{'=' * 60}")
if FAIL:
    print(f"FAILED — {PASS}/{total} passed, {FAIL} failed")
    sys.exit(1)
print(f"ALL CHECKS PASSED — {PASS}/{total}")
sys.exit(0)

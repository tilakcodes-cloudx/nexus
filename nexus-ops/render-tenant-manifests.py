#!/usr/bin/env python3
"""
Render the tenant workload manifests the DJANGO provisioner emits, as plain
Kubernetes YAML, so a scanner can gate them.

WHY THIS EXISTS
---------------
Phase 6 proved a real CI security gate: Checkov scanned terraform/, and a
privileged container failed the build (run 5, 27 passed / 3 failed). That gate
worked because Terraform DESCRIBED the tenant workload.

The ssmrv handoff moves the workload to the Django provisioner, and measurement
showed the gate does not survive the move (SSMRV-WORKLOAD-HANDOFF finding 2):

    sections 4-8 left in main.tf, var.tenants empty -> 28 passed / 2 FAILED
    sections 4-8 deleted from main.tf               -> NO CHECKS AT ALL, exit 0

The second is the dangerous one. It is not reduced coverage, it is ZERO
coverage reported as success — the gate would pass over nothing, forever, and
nothing would say so. Hard rule #2.

So the gate follows the workload. This script renders what k8s_provisioner.py
actually builds, and CI scans THAT with `checkov --framework kubernetes`.

It imports the same builders the running code calls — build_tenant_deployment,
build_tenant_service, build_tenant_network_policy, build_tenant_resource_quota
— so there is no second copy of the spec to drift. If the provisioner is
weakened, this output weakens with it and the scan fails.

All FOUR objects the provisioner emits are rendered, not just the workload. The
two isolation objects are what let a scanner see that a tenant pod is covered by
a NetworkPolicy; rendering only the Deployment and Service reports that gap as a
finding when the gap is in the renderer.

NO cluster contact and NO Django needed: building an object never calls the API,
and tenants/__init__.py is empty. Requires only `kubernetes` and `pyyaml`.

Usage:
    python3 nexus-ops/render-tenant-manifests.py --out rendered/
    python3 nexus-ops/render-tenant-manifests.py            # stdout
"""
import argparse
import os
import sys

import yaml
from kubernetes import client as k8s

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'backend'))

from tenants.k8s_provisioner import (  # noqa: E402
    build_tenant_deployment, build_tenant_service,
    build_tenant_network_policy, build_tenant_resource_quota,
)

# apiVersion/kind are added HERE rather than in the builders. The kubernetes
# client sets them on the wire, so the API path does not need them — but a
# scanner reading YAML off disk cannot identify the object without them.
KINDS = {
    'deployment': ('apps/v1', 'Deployment'),
    'service': ('v1', 'Service'),
    'networkpolicy': ('networking.k8s.io/v1', 'NetworkPolicy'),
    'resourcequota': ('v1', 'ResourceQuota'),
}


def render(schema_name):
    api = k8s.ApiClient()
    # The namespace the provisioner derives internally. The isolation builders
    # take it explicitly because ensure_tenant_isolation() receives it as an
    # argument; this reproduces provision_tenant_namespace()'s line 336.
    namespace_name = f'tenant-{schema_name}'
    objects = {
        'deployment': build_tenant_deployment(schema_name, 'renderedforscanning'),
        'service': build_tenant_service(schema_name),
        # Rendering these two is what makes CKV2_K8S_6 answerable. Scanning a
        # directory holding only the workload reports "pod lacks an associated
        # NetworkPolicy" against a tenant that has always had one — a finding
        # that is an artefact of what was rendered, not of what is deployed.
        'networkpolicy': build_tenant_network_policy(namespace_name, schema_name),
        'resourcequota': build_tenant_resource_quota(namespace_name, schema_name),
    }
    out = {}
    for key, obj in objects.items():
        body = api.sanitize_for_serialization(obj)
        api_version, kind = KINDS[key]
        out[key] = {'apiVersion': api_version, 'kind': kind, **body}
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', help='directory to write manifests into')
    parser.add_argument('--tenant', default='example',
                        help='tenant name to render for (default: example)')
    args = parser.parse_args()

    manifests = render(args.tenant)

    if not args.out:
        print(yaml.dump_all([manifests[k] for k in sorted(manifests)],
                            default_flow_style=False, sort_keys=True))
        return 0

    os.makedirs(args.out, exist_ok=True)
    for name, body in sorted(manifests.items()):
        path = os.path.join(args.out, f'{name}.yaml')
        with open(path, 'w') as fh:
            yaml.dump(body, fh, default_flow_style=False, sort_keys=True)
        print(f'wrote {path}', file=sys.stderr)

    # A scanner pointed at an EMPTY directory passes. That is the same failure
    # this script exists to prevent, so refuse to produce one.
    written = [f for f in os.listdir(args.out) if f.endswith('.yaml')]
    if len(written) != len(manifests):
        print(f'FATAL: expected {len(manifests)} manifests, wrote {len(written)}',
              file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())

#!/usr/bin/env python3
"""
Render the tenant Kubernetes objects the Django provisioner emits, as YAML on
disk, so a STATIC scanner can read them.

Why this exists
---------------
The tenant workload is Django-owned, not Terraform-applied. CI's Checkov job
scans `terraform/`, which covers ssmrv's Terraform copy of the spec — and covers
nothing at all for the seven tenants whose Deployment/Service/NetworkPolicy/
ResourceQuota come out of backend/tenants/k8s_provisioner.py. That path is the
one the platform UI actually uses, so the majority of tenants were being
provisioned by code no security gate had ever looked at.

A scanner cannot import Python and inspect objects; it reads files. This turns
the builders' output into files.

No cluster contact, no Django settings
--------------------------------------
Same import path nexus-ops/test-provisioner-spec.py already uses: k8s_provisioner
imports only the kubernetes client, and BUILDING an object never calls the API.
The four functions used here are pure — they construct and return, and touch
nothing. `get_k8s_clients()` (the only thing that reads a kubeconfig) is never
called.

apiVersion/kind are injected HERE, and deliberately not in the provisioner
-------------------------------------------------------------------------
The builders never set apiVersion or kind, and that is correct: the Python SDK
carries the type in the object's class and in the API method being called, so
those fields are redundant on the wire. A static scanner has neither — it sees
only YAML, and without `kind` it cannot tell a Deployment from a ConfigMap and
silently scans nothing.

So the two fields are added at SERIALIZATION time, in the table below, and
k8s_provisioner.py is left alone. Adding them there would mean editing the real
API contract of the provisioning path — the code that runs against the live
cluster — to satisfy a linter. That trade is the wrong way round.

Usage
-----
    backend/venv/bin/python nexus-ops/render-tenant-spec.py --out rendered/

Exit 0 on success. Every file it writes is listed on stdout.
"""
import argparse
import os
import sys

import yaml
from kubernetes import client as k8s

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(REPO, 'backend'))

from tenants.k8s_provisioner import (  # noqa: E402
    build_tenant_deployment, build_tenant_network_policy,
    build_tenant_resource_quota, build_tenant_service,
)

# The spec is identical for every tenant apart from names, so the schema this
# renders under is arbitrary — but it must be STABLE, or the rendered YAML
# changes for reasons that have nothing to do with the spec and the diff stops
# being readable. A neutral name is used rather than a real tenant so nobody
# reads the CI artefact as a statement about that tenant's live state.
DEFAULT_SCHEMA = 'citenant'

# build_tenant_deployment stamps this onto the pod template as the
# `nexus/site-hash` annotation, which is what rolls pods when a tenant's HTML
# changes. Irrelevant to every security check here, so it is pinned to a
# constant: a real hash would make the output differ run to run.
HTML_HASH_PLACEHOLDER = '0' * 16

# builder -> (apiVersion, kind, filename).
#
# The three isolation/workload objects plus the Service. `kind` is what makes
# Checkov's kubernetes framework recognise the file at all; `apiVersion` is what
# makes it apply the right checks to it.
RESOURCES = [
    (lambda ns, schema: build_tenant_deployment(schema, HTML_HASH_PLACEHOLDER),
     'apps/v1', 'Deployment', 'deployment.yaml'),
    (lambda ns, schema: build_tenant_service(schema),
     'v1', 'Service', 'service.yaml'),
    (lambda ns, schema: build_tenant_network_policy(ns, schema),
     'networking.k8s.io/v1', 'NetworkPolicy', 'networkpolicy.yaml'),
    (lambda ns, schema: build_tenant_resource_quota(ns, schema),
     'v1', 'ResourceQuota', 'resourcequota.yaml'),
]


def render(obj, api_version, kind):
    """
    kubernetes model -> plain camelCase dict, with the two fields the SDK omits.

    sanitize_for_serialization is the same call the SDK makes on its way to the
    API server, so what is written here is what the provisioner would actually
    send — not a re-implementation of it that could drift.
    """
    body = k8s.ApiClient().sanitize_for_serialization(obj)
    # apiVersion/kind first so the file reads like a manifest someone wrote.
    return {'apiVersion': api_version, 'kind': kind, **body}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split('\n')[1])
    parser.add_argument('--out', default='rendered/',
                        help='directory to write the YAML into (default: rendered/)')
    parser.add_argument('--schema', default=DEFAULT_SCHEMA,
                        help=f'tenant schema name to render under (default: {DEFAULT_SCHEMA})')
    args = parser.parse_args()

    namespace = f"tenant-{args.schema}"
    os.makedirs(args.out, exist_ok=True)

    for build, api_version, kind, filename in RESOURCES:
        doc = render(build(namespace, args.schema), api_version, kind)
        path = os.path.join(args.out, filename)
        with open(path, 'w') as fh:
            # sort_keys=False keeps apiVersion/kind at the top; the SDK's own
            # field order is deterministic, so the output is stable run to run.
            # width is raised because the default (80) folds the digest-pinned
            # image across lines — still valid YAML, but unreadable in a CI log
            # and un-greppable.
            yaml.safe_dump(doc, fh, sort_keys=False, default_flow_style=False, width=1000)
        print(f"  wrote  {path}  ({kind} {doc['metadata']['name']})")

    print(f"\nrendered {len(RESOURCES)} objects for schema '{args.schema}' into {args.out}")
    return 0


if __name__ == '__main__':
    sys.exit(main())

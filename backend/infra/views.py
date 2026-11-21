import json
import time
import subprocess, shutil
KUBECTL_BIN = shutil.which('kubectl') or '/usr/local/bin/kubectl'
from rest_framework.decorators import api_view, permission_classes
from accounts.permissions import IsSuperAdmin
from rest_framework.response import Response


def _kubectl(args, timeout=15):
    try:
        return subprocess.run([KUBECTL_BIN] + args, capture_output=True, text=True, timeout=timeout)
    except Exception:
        return None


@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def metrics(request):
    node_usage = {}
    top = _kubectl(['top', 'nodes', '--no-headers'])
    if top and top.returncode == 0:
        for line in top.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 5:
                node_usage[parts[0]] = {'cpu_pct': int(parts[2].rstrip('%') or 0),
                                        'mem_pct': int(parts[4].rstrip('%') or 0)}

    pod_usage = {}
    tp = _kubectl(['top', 'pods', '-A', '--no-headers'])
    if tp and tp.returncode == 0:
        for line in tp.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 4:
                pod_usage[parts[0] + '/' + parts[1]] = {'cpu': parts[2], 'mem': parts[3]}

    nodes = []
    gn = _kubectl(['get', 'nodes', '-o', 'json'])
    if gn and gn.returncode == 0:
        data = json.loads(gn.stdout)
        for item in data.get('items', []):
            name = item['metadata']['name']
            labels = item['metadata'].get('labels', {})
            roles = [k.split('/')[1] for k in labels if k.startswith('node-role.kubernetes.io/')]
            ready = any(c['type'] == 'Ready' and c['status'] == 'True'
                        for c in item['status'].get('conditions', []))
            u = node_usage.get(name, {'cpu_pct': 0, 'mem_pct': 0})
            nodes.append({'name': name, 'roles': ','.join(roles) or 'worker',
                          'ready': ready, 'cpu_pct': u['cpu_pct'], 'mem_pct': u['mem_pct'], 'pods': []})

    pods_running = 0
    tenants = {}
    gp = _kubectl(['get', 'pods', '-A', '-o', 'json'])
    if gp and gp.returncode == 0:
        pdata = json.loads(gp.stdout)
        by_node = {n['name']: n for n in nodes}
        for p in pdata.get('items', []):
            ns = p['metadata']['namespace']
            nm = p['metadata']['name']
            nodename = p['spec'].get('nodeName')
            phase = p['status'].get('phase', 'Unknown')
            if phase == 'Running':
                pods_running += 1
            usage = pod_usage.get(ns + '/' + nm, {'cpu': '-', 'mem': '-'})
            entry = {'name': nm, 'ns': ns, 'status': phase,
                     'node': nodename, 'cpu': usage['cpu'], 'mem': usage['mem']}
            if nodename in by_node:
                by_node[nodename]['pods'].append(entry)
            if ns.startswith('tenant-'):
                schema = ns[len('tenant-'):]
                tenants.setdefault(schema, {'schema': schema, 'namespace': ns, 'pods': []})
                tenants[schema]['pods'].append(entry)

    if not nodes or gp is None or gp.returncode != 0:
        bad = gn if (not nodes or gn is None or gn.returncode != 0) else gp
        err = ((bad.stderr or '').strip() if bad else '') or 'kubectl returned no data or did not run'
        return Response({'ok': False, 'error': err}, status=502)
    cpu_avg = round(sum(n['cpu_pct'] for n in nodes) / len(nodes)) if nodes else 0
    mem_avg = round(sum(n['mem_pct'] for n in nodes) / len(nodes)) if nodes else 0
    nodes_ready = sum(1 for n in nodes if n['ready'])

    return Response({'cpu_pct': cpu_avg, 'mem_pct': mem_avg, 'pods_running': pods_running,
                     'nodes_ready': nodes_ready, 'nodes': nodes,
                     'tenants': sorted(tenants.values(), key=lambda t: t['schema'])})


@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def tenants_list(request):
    out = []
    r = _kubectl(['get', 'hpa', '-A', '--no-headers'])
    if r and r.returncode == 0:
        for line in r.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 7 and parts[0].startswith('tenant-'):
                out.append({'schema': parts[0][len('tenant-'):], 'namespace': parts[0],
                            'hpa': parts[1], 'targets': parts[3] if len(parts) > 3 else '-',
                            'replicas': parts[6] if len(parts) > 6 else '-'})
    return Response({'tenants': out})


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def kill_pod(request):
    ns = request.data.get('namespace')
    pod = request.data.get('pod')
    if not ns or not pod:
        return Response({'ok': False, 'error': 'namespace and pod required'}, status=400)
    if not ns.startswith('tenant-'):
        return Response({'ok': False, 'error': 'only tenant- namespaces allowed'}, status=403)
    r = _kubectl(['delete', 'pod', '-n', ns, pod, '--grace-period=0', '--ignore-not-found'])
    if r is None:
        return Response({'ok': False, 'error': 'kubectl unavailable'}, status=200)
    err = (r.stderr or '').lower()
    # already gone / mid-termination = fine, Kubernetes is already healing
    if r.returncode == 0 or 'not found' in err or 'notfound' in err:
        return Response({'ok': True, 'output': (r.stdout or '').strip() or 'pod already terminating'})
    # any other issue: report but DON'T 500 (keeps the UI smooth)
    return Response({'ok': False, 'error': r.stderr.strip()}, status=200)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def scale(request):
    """Assign a fixed pod count to a tenant. Because an HPA controls the deployment,
    we raise the HPA floor (minReplicas) so the pods actually persist, and scale now for instant effect."""
    schema = request.data.get('schema')
    try:
        replicas = int(request.data.get('replicas'))
    except (TypeError, ValueError):
        return Response({'ok': False, 'error': 'replicas must be a number'}, status=400)
    if not schema:
        return Response({'ok': False, 'error': 'schema required'}, status=400)
    if replicas < 1 or replicas > 20:
        return Response({'ok': False, 'error': 'replicas must be 1-20'}, status=400)
    ns = f'tenant-{schema}'
    hpa = f'{schema}-hpa'
    dep = f'{schema}-app'
    patch = {'spec': {'minReplicas': replicas, 'maxReplicas': max(replicas, 10)}}
    try:
        r = subprocess.run([KUBECTL_BIN, 'patch', 'hpa', hpa, '-n', ns, '--type', 'merge', '-p', json.dumps(patch)],
                           capture_output=True, text=True, timeout=15)
    except Exception as e:
        return Response({'ok': False, 'error': str(e)}, status=200)
    err = (r.stderr or '').lower()
    if r.returncode == 0:
        # HPA floor raised; scale now for instant effect
        _kubectl(['scale', 'deployment', dep, '-n', ns, f'--replicas={replicas}'])
        return Response({'ok': True, 'replicas': replicas, 'mode': 'hpa-floor',
                         'output': (r.stdout or '').strip()})
    if 'not found' in err:
        # No HPA for this tenant -> fall back to a plain deployment scale (still real pods).
        sr = _kubectl(['scale', 'deployment', dep, '-n', ns, f'--replicas={replicas}'])
        if sr and sr.returncode == 0:
            return Response({'ok': True, 'replicas': replicas, 'mode': 'scale-only',
                             'note': 'no HPA on this tenant; scaled deployment directly',
                             'output': sr.stdout.strip()})
        return Response({'ok': False, 'error': (sr.stderr.strip() if sr else 'scale failed')}, status=200)
    return Response({'ok': False, 'error': r.stderr.strip()}, status=200)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def reset_scale(request):
    """Return a tenant's HPA floor back to 2 (undo an assignment)."""
    schema = request.data.get('schema')
    if not schema:
        return Response({'ok': False, 'error': 'schema required'}, status=400)
    ns = f'tenant-{schema}'
    hpa = f'{schema}-hpa'
    patch = {'spec': {'minReplicas': 2, 'maxReplicas': 10}}
    r = subprocess.run([KUBECTL_BIN, 'patch', 'hpa', hpa, '-n', ns, '--type', 'merge', '-p', json.dumps(patch)],
                       capture_output=True, text=True, timeout=15)
    return Response({'ok': r.returncode == 0})


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def surge(request):
    """Launch a REAL load-generator Job against a tenant's Service.
    Real traffic -> real CPU -> real HPA scale-up."""
    schema = request.data.get('schema')
    if not schema:
        return Response({'ok': False, 'error': 'schema required'}, status=400)
    ns = f'tenant-{schema}'
    svc = f'{schema}-svc'
    job_name = f'surge-{schema}'
    try:
        duration = max(10, min(int(request.data.get('duration', 70)), 120))
    except (TypeError, ValueError):
        return Response({'ok': False, 'error': 'duration must be a number'}, status=400)

    _kubectl(['delete', 'job', job_name, '-n', ns, '--ignore-not-found'])

    manifest = {
        "apiVersion": "batch/v1", "kind": "Job",
        "metadata": {"name": job_name, "namespace": ns},
        "spec": {
            "backoffLimit": 0, "parallelism": 10, "ttlSecondsAfterFinished": 30,
            "template": {"spec": {"restartPolicy": "Never",
                                  "securityContext": {"runAsNonRoot": True,
                                                      "runAsUser": 65534},
                                  "containers": [{
                # B3 digest-pinned. The contract now also requires
                # require-digest-pinned-image, and `busybox:1.36` is a tag — so
                # this Job's pods would have been refused at admission while the
                # Job object itself applied cleanly, and the endpoint would have
                # reported a surge that generated nothing. That is the SAME
                # failure the ResourceQuota comment below describes, which is
                # why it is fixed here rather than by exempting the namespace.
                # Digest resolved and scanned 2026-08-19: 0 CRITICAL, 0 HIGH.
                "name": "load",
                "image": "busybox@sha256:73aaf090f3d85aa34ee199857f03fa3a95c8ede2ffd4cc2cdb5b94e566b11662",
                # Kyverno enforces the tenant container contract in this
                # namespace (nexus-ops/kyverno-tenant-baseline.yaml). These load
                # pods are created INSIDE a tenant namespace, so the contract
                # applies to them exactly as it does to the tenant's own pods —
                # deliberately not exempted, because an exemption would be a
                # permanent hole in the namespace the contract exists to protect.
                # busybox runs as root by default; 65534 is nobody.
                "securityContext": {
                    "allowPrivilegeEscalation": False,
                    "capabilities": {"drop": ["ALL"]},
                },
                # Every tenant namespace now carries a ResourceQuota (Phase 6
                # isolation). A quota that sets requests.* rejects any pod that
                # declares none — and it rejects the POD, not the Job, so the
                # apply below would still succeed and this endpoint would report
                # a surge that never generated a single request. Sized so all
                # `parallelism` pods fit alongside the tenant's app pods.
                "resources": {
                    "requests": {"cpu": "10m", "memory": "16Mi"},
                    "limits": {"cpu": "100m", "memory": "32Mi"},
                },
                "command": ["/bin/sh", "-c",
                            f"end=$(( $(date +%s) + {duration} )); "
                            f"while [ $(date +%s) -lt $end ]; do "
                            f"wget -q -O /dev/null http://{svc}.{ns}.svc.cluster.local/ 2>/dev/null; done"]
            }]}}
        }
    }
    r = subprocess.run([KUBECTL_BIN, 'apply', '-f', '-'],
                       input=json.dumps(manifest), capture_output=True, text=True, timeout=15)
    if r.returncode != 0:
        return Response({'ok': False, 'error': r.stderr.strip()}, status=500)

    # A created Job is not a running load generator. The scheduler, and the
    # namespace ResourceQuota, get their say afterwards — and they reject the
    # POD, leaving a perfectly healthy Job with zero pods behind it. Confirm at
    # least one pod actually came up before reporting success.
    active, reason = 0, ''
    for _ in range(6):
        time.sleep(0.5)
        got = _kubectl(['get', 'job', job_name, '-n', ns, '-o', 'json'], timeout=10)
        if not got or got.returncode != 0:
            continue
        status = json.loads(got.stdout).get('status', {})
        active = status.get('active', 0) or 0
        if active:
            break
        for cond in status.get('conditions', []):
            if cond.get('type') == 'Failed':
                reason = cond.get('message', '') or cond.get('reason', '')

    if not active:
        ev = _kubectl(['get', 'events', '-n', ns, '--field-selector',
                       f'involvedObject.name={job_name},reason=FailedCreate',
                       '-o', 'jsonpath={.items[-1:].message}'], timeout=10)
        if ev and ev.returncode == 0 and ev.stdout.strip():
            reason = ev.stdout.strip()
        return Response({'ok': False, 'job': job_name, 'namespace': ns,
                         'error': reason or 'Job created but no load pods started.'},
                        status=500)

    return Response({'ok': True, 'job': job_name, 'namespace': ns, 'pods': active,
                     'message': f'Load generator launched against {svc} for {duration}s.'})


@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def nodes(request):
    """Real cluster nodes with status, capacity, cordon state, and their pods."""
    node_usage = {}
    top = _kubectl(['top', 'nodes', '--no-headers'])
    if top and top.returncode == 0:
        for line in top.stdout.strip().splitlines():
            parts = line.split()
            if len(parts) >= 5:
                node_usage[parts[0]] = {'cpu_pct': int(parts[2].rstrip('%') or 0),
                                        'mem_pct': int(parts[4].rstrip('%') or 0)}

    out = []
    gn = _kubectl(['get', 'nodes', '-o', 'json'])
    if gn and gn.returncode == 0:
        data = json.loads(gn.stdout)
        for item in data.get('items', []):
            name = item['metadata']['name']
            labels = item['metadata'].get('labels', {})
            roles = [k.split('/')[1] for k in labels if k.startswith('node-role.kubernetes.io/')]
            ready = any(c['type'] == 'Ready' and c['status'] == 'True'
                        for c in item['status'].get('conditions', []))
            unschedulable = bool(item['spec'].get('unschedulable', False))
            cap = item['status'].get('capacity', {})
            ninfo = item['status'].get('nodeInfo', {})
            u = node_usage.get(name, {'cpu_pct': 0, 'mem_pct': 0})
            out.append({
                'name': name,
                'roles': ','.join(roles) or 'worker',
                'ready': ready,
                'cordoned': unschedulable,
                'cpu_pct': u['cpu_pct'], 'mem_pct': u['mem_pct'],
                'cores': cap.get('cpu', '?'),
                'memory': cap.get('memory', '?'),
                'kubelet': ninfo.get('kubeletVersion', ''),
                'os': ninfo.get('osImage', ''),
                'pods': [],
            })

    gp = _kubectl(['get', 'pods', '-A', '-o', 'json'])
    if gp and gp.returncode == 0:
        by = {n['name']: n for n in out}
        pdata = json.loads(gp.stdout)
        for p in pdata.get('items', []):
            nn = p['spec'].get('nodeName')
            if nn in by:
                by[nn]['pods'].append({
                    'name': p['metadata']['name'],
                    'ns': p['metadata']['namespace'],
                    'status': p['status'].get('phase', 'Unknown'),
                })

    if not out:
        err = ((gn.stderr or '').strip() if gn else '') or 'kubectl returned no nodes or did not run'
        return Response({'ok': False, 'error': err, 'nodes': [], 'node_count': 0}, status=502)
    return Response({'nodes': out, 'node_count': len(out)})


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def cordon(request):
    """Cordon or uncordon a real node (mark (un)schedulable)."""
    return Response({'ok': False, 'error': 'node actions are disabled: the database volume is pinned to one node, so draining it would take the whole platform down'}, status=403)
    node = request.data.get('node')
    action = request.data.get('action', 'cordon')  # 'cordon' | 'uncordon'
    if not node:
        return Response({'ok': False, 'error': 'node required'}, status=200)
    verb = 'uncordon' if action == 'uncordon' else 'cordon'
    r = _kubectl([verb, node])
    if r and r.returncode == 0:
        return Response({'ok': True, 'action': verb, 'output': r.stdout.strip()})
    return Response({'ok': False, 'error': (r.stderr.strip() if r else 'failed')}, status=200)


@api_view(['POST'])
@permission_classes([IsSuperAdmin])
def drain(request):
    """Really drain a node (evict pods). Runs in background; watch nodes poll for live eviction."""
    return Response({'ok': False, 'error': 'node actions are disabled: the database volume is pinned to one node, so draining it would take the whole platform down'}, status=403)
    node = request.data.get('node')
    if not node:
        return Response({'ok': False, 'error': 'node required'}, status=200)
    try:
        subprocess.Popen(['kubectl', 'drain', node, '--ignore-daemonsets',
                          '--delete-emptydir-data', '--force', '--grace-period=10', '--timeout=90s'],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return Response({'ok': True, 'message': f'draining {node} — watch pods evict live'})
    except Exception as e:
        return Response({'ok': False, 'error': str(e)}, status=200)


# ==============================================================================
# AWS cost comparison  (Phase 3, second half)
# ==============================================================================
# Design constraints that are NOT negotiable in this view — each one exists
# because getting it wrong makes the dashboard dishonest rather than merely
# wrong:
#
#   * Every comparison line records WHICH SIDE it prices from — 'reservation'
#     or 'measured'. A number without that label is not shippable.
#   * CPU and memory over-reservation travel together, always. CPU alone
#     (507x) implies headroom that memory (11.4x) will not support.
#   * No silent zeros. If Prometheus is unreachable this endpoint returns
#     ok:False with the real error. It never falls back to 0 and renders
#     green over nothing (hard rule #2).
#   * Egress is deliberately absent from every total. See EGRESS_NOTE.
# ==============================================================================

import os
import re
import datetime
import urllib.request
import urllib.parse

PRICES_PATH = os.path.join(os.path.dirname(__file__), 'aws_prices.json')

# Prometheus clusterIP. Overridable because a Service recreate changes it;
# the default is the address verified reachable from this host.
PROM_URL = os.environ.get('NEXUS_PROM_URL', 'http://10.43.187.234:9090')

# ---------------------------------------------------------------------------
# H13 — the tenant allowlist is EXPLICIT, not a 'tenant-' prefix match.
#
# Prometheus still carries series for tenant-coldtest (the Phase 3 cold-start
# throwaway) and tenant-restoretest (the Phase 4 restore proof). Both namespaces
# are long gone; their metrics are not. A prefix match would silently fold two
# dead tenants into every per-tenant aggregate and inflate the AWS-equivalent
# bill by 25%. Matching by name means a deleted tenant drops out and a NEW
# tenant is a visible one-line edit here rather than an invisible drift.
# ---------------------------------------------------------------------------
# 2026-08-05: seven tenants (ssmrv, demo2, chaitanya, testing, jb, rahul,
# helpinghearts) were torn down in full — namespace, Postgres schema, Django
# rows and Terraform state/declaration. Their Prometheus series outlive the
# namespaces for the 1-week retention, which is exactly the reason this list is
# an explicit allowlist and not a `tenant-` prefix match: leaving them here
# would bill seven dead tenants for another week.
#
# 2026-08-19: FOUR TENANTS WERE ADDED HERE LATE, AND THE DELAY IS THE LESSON.
# pratap, dinesh, paveen and vinay were created through the UI between roughly
# 2026-08-09 and 2026-08-13. This list stayed at ['tilak'] the whole time, so
# /cost aggregated ONE tenant out of five and understated every figure it
# rendered — for up to ten days, while reporting ok:true.
#
# Note WHICH WAY that failed, because it is the opposite of the failure the
# allowlist was built to prevent. A `tenant-` prefix match over-counts: it folds
# dead namespaces whose series outlive them into every aggregate. An allowlist
# UNDER-counts when someone forgets to edit it. H13 chose the second failure
# deliberately — undercounting known tenants is recoverable and visible, while
# silently billing dead ones is neither — but "fails safe" is not "fails
# quietly", and this one was quiet for ten days.
#
# It was NOT actually silent, and that distinction matters: the drift detector's
# signal 1 reported `missing_from_cost_allowlist` for all four the entire time.
# Nobody read it. The check worked; the habit of reading it did not.
#
# ADDING A TENANT IS STILL A MANUAL EDIT IN TWO PLACES — here, and
# `isolation_only_tenants` in terraform/terraform.tfvars (plus a
# `terraform import`). Both are caught by drift signal 1 if forgotten. Verify
# against the cluster, never against this file:
#     kubectl get ns | grep tenant-
def _tenant_schemas():
    """Tenant schemas from the database (the registry), never a hardcoded list.
    Raises on a database error so the caller reports it instead of showing an empty comparison."""
    from tenants.models import Tenant
    return sorted(Tenant.objects.exclude(schema_name='public').values_list('schema_name', flat=True))
# torn down; metrics outlive the namespace. umbrella was deleted 2026-08-03
# through the UI's type-to-confirm delete flow — a clean teardown (namespace,
# Django row and Postgres schema all gone), unlike the older demo tenants that
# left orphan schemas behind.
EXCLUDED_TENANTS = []  # tenants come from the registry; deleted tenants are not in it

EGRESS_NOTE = (
    'Egress is NOT in any total. Per-tenant byte counts exist '
    '(traefik_service_responses_bytes_total) but inherit every defect of the '
    'request counters — near-zero synthetic traffic, series destroyed on every '
    'reboot, 1-week retention. Pricing egress off unusable data would be worse '
    'than omitting it.'
)


def _load_prices():
    with open(PRICES_PATH, 'r') as fh:
        return json.load(fh)


def _prom(query):
    """One instant query. Raises on failure — callers must not swallow it."""
    url = PROM_URL + '/api/v1/query?' + urllib.parse.urlencode({'query': query})
    with urllib.request.urlopen(url, timeout=10) as r:
        payload = json.loads(r.read().decode())
    if payload.get('status') != 'success':
        raise RuntimeError('prometheus returned status=%s' % payload.get('status'))
    return payload['data']['result']


def _prom_by_namespace(query):
    out = {}
    for row in _prom(query):
        ns = row['metric'].get('namespace')
        if ns:
            out[ns] = float(row['value'][1])
    return out


def _boot_history():
    """Cluster node readiness from kubectl. The backend pod has no journal, so there is no
    boot history here and no availability percentage is claimed."""
    r = _kubectl(['get', 'nodes', '-o', 'json'], timeout=15)
    if not r or r.returncode != 0:
        raise RuntimeError('kubectl get nodes failed: %s' % ((r.stderr.strip()[:200]) if r else 'no result'))
    nodes = []
    for it in json.loads(r.stdout).get('items', []):
        c = [x for x in it['status'].get('conditions', []) if x['type'] == 'Ready']
        nodes.append({'name': it['metadata']['name'],
                      'ready': bool(c and c[0]['status'] == 'True'),
                      'since': c[0].get('lastTransitionTime') if c else None})
    if not nodes:
        raise RuntimeError('kubectl returned no nodes')
    return {'mode': 'current', 'nodes': nodes, 'source': 'kubectl get nodes (current state only; no uptime history is recorded yet)'}


def _declared_requests():
    """Declared CPU/memory requests per tenant, summed over replicas."""
    r = _kubectl(['get', 'deploy', '-A', '-o', 'json'], timeout=20)
    if not r or r.returncode != 0:
        raise RuntimeError('kubectl get deploy failed: %s'
                           % ((r.stderr.strip()[:200]) if r else 'no result'))
    out = {}
    for item in json.loads(r.stdout).get('items', []):
        ns = item['metadata']['namespace']
        if not ns.startswith('tenant-'):
            continue
        schema = ns[len('tenant-'):]
        if schema not in _tenant_schemas():            # H13
            continue
        replicas = item['spec'].get('replicas') or 0
        cpu_m = mem_mi = 0
        for c in item['spec']['template']['spec'].get('containers', []):
            req = (c.get('resources') or {}).get('requests') or {}
            cpu_m += _cpu_to_millicores(req.get('cpu', '0'))
            mem_mi += _mem_to_mib(req.get('memory', '0'))
        out[schema] = {
            'replicas': replicas,
            'cpu_millicores_per_pod': cpu_m,
            'mem_mib_per_pod': mem_mi,
            'cpu_millicores_total': cpu_m * replicas,
            'mem_mib_total': mem_mi * replicas,
        }
    return out


def _cpu_to_millicores(v):
    v = str(v)
    if v.endswith('m'):
        return float(v[:-1])
    return float(v or 0) * 1000


def _mem_to_mib(v):
    v = str(v)
    units = {'Ki': 1 / 1024.0, 'Mi': 1.0, 'Gi': 1024.0, 'K': 1 / 1024.0,
             'M': 1000000 / 1048576.0, 'G': 1000000000 / 1048576.0}
    for suf, mult in units.items():
        if v.endswith(suf):
            return float(v[:-len(suf)]) * mult
    return float(v or 0) / 1048576.0


@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def cost_report(request):
    """
    AWS-equivalent cost for the tenants actually running on this node.

    Returns LIVE measurements, dated list prices, and three separately-labelled
    models. Anything that cannot be measured is returned with an explicit
    status string rather than a number.
    """
    try:
        prices = _load_prices()
    except Exception as e:
        return Response({'ok': False, 'stage': 'prices',
                         'error': 'could not load aws_prices.json: %s' % e}, status=200)

    # ---- LIVE: measured usage -------------------------------------------
    try:
        REAL_TENANTS = _tenant_schemas()
    except Exception as e:
        return Response({'ok': False, 'stage': 'database', 'error': 'could not read the tenant registry: %s' % e}, status=200)
    if not REAL_TENANTS:
        return Response({'ok': False, 'stage': 'no-tenants', 'error': 'No tenants exist yet, so there is nothing to compare. Deploy a tenant first.'}, status=200)
    ns_filter = '|'.join('tenant-%s' % t for t in REAL_TENANTS)   # H13, explicit
    try:
        cpu = _prom_by_namespace(
            'sum by (namespace) (rate(container_cpu_usage_seconds_total{'
            'namespace=~"%s",container!=""}[5m]))' % ns_filter)
        mem = _prom_by_namespace(
            'sum by (namespace) (container_memory_working_set_bytes{'
            'namespace=~"%s",container!=""})' % ns_filter)
    except Exception as e:
        # No silent zeros. A dead Prometheus must look dead.
        return Response({'ok': False, 'stage': 'prometheus',
                         'prom_url': PROM_URL,
                         'error': 'Prometheus query failed: %s' % e}, status=200)

    try:
        declared = _declared_requests()
    except Exception as e:
        return Response({'ok': False, 'stage': 'kubectl', 'error': str(e)}, status=200)

    tenants = []
    for t in REAL_TENANTS:
        ns = 'tenant-%s' % t
        d = declared.get(t, {})
        m_cpu = cpu.get(ns)
        m_mem = mem.get(ns)
        tenants.append({
            'schema': t,
            'namespace': ns,
            'measured_cpu_cores': m_cpu,
            'measured_cpu_millicores': round(m_cpu * 1000, 4) if m_cpu is not None else None,
            'measured_mem_mib': round(m_mem / 1048576.0, 1) if m_mem is not None else None,
            'declared_replicas': d.get('replicas'),
            'declared_cpu_millicores': d.get('cpu_millicores_total'),
            'declared_mem_mib': d.get('mem_mib_total'),
        })

    n = len(REAL_TENANTS)
    meas_cpu_cores = sum(v for v in cpu.values())
    meas_mem_mib = sum(v for v in mem.values()) / 1048576.0
    decl_cpu_m = sum(d['cpu_millicores_total'] for d in declared.values())
    decl_mem_mib = sum(d['mem_mib_total'] for d in declared.values())

    # ---- H2: the two ratios, always together ----------------------------
    over = {
        'memory_x': round(decl_mem_mib / meas_mem_mib, 1) if meas_mem_mib else None,
        'cpu_x': round((decl_cpu_m / 1000.0) / meas_cpu_cores, 0) if meas_cpu_cores else None,
        'lead_with': 'memory',
        'note': (
            'Memory leads because memory is what actually sizes a real instance. '
            'The CPU ratio is the larger and more flattering number, and quoting it '
            'alone implies headroom that memory will not support: sizing from 507x '
            'suggests this node holds thousands of tenants. It does not.'
        ),
    }

    # ---- H3: the reservation ceiling ------------------------------------
    r = _kubectl(['get', 'node', '-o', 'json'], timeout=15)
    node_cpu_cores = node_mem_mib = None
    if r and r.returncode == 0:
        items = json.loads(r.stdout).get('items', [])
        if items:
            cap = items[0]['status']['capacity']
            node_cpu_cores = float(cap.get('cpu', 0))
            node_mem_mib = _mem_to_mib(cap.get('memory', '0'))

    hpa_max = 10
    per_pod_cpu_m = (decl_cpu_m / sum(d['replicas'] for d in declared.values())
                     if declared else 0)
    ceiling_cpu_cores = per_pod_cpu_m * hpa_max * n / 1000.0
    pct_of_node = round(ceiling_cpu_cores / node_cpu_cores * 100, 0) if node_cpu_cores else None
    max_tenants = (int(node_cpu_cores / (per_pod_cpu_m * hpa_max / 1000.0))
                   if node_cpu_cores and per_pod_cpu_m else None)

    # H3's finding is COMPUTED from the numbers beside it, never asserted in prose.
    #
    # It used to read "At HPA max the eight tenants declare exactly 100% of this
    # node's CPU". That was measured and true when written on 2026-08-03 at eight
    # tenants — and it went on rendering unchanged at one tenant and at five,
    # directly beside a `pct_of_node` of 12.0 and then 62.0 that contradicted it.
    # A sentence that does not read its own numbers is a hardcoded claim wearing a
    # measurement's clothes, which is the exact pattern H1-H13 exist to prevent.
    #
    # It also said "every projection past ~%d tenants" % n, where n is the CURRENT
    # tenant count. The bound is max_tenants_at_ceiling, not the population — at
    # five tenants it claimed the ceiling was five when the node is full at eight.
    if pct_of_node is None:
        finding = (
            'Node CPU capacity could not be read (kubectl failed), so the reservation '
            'ceiling is UNKNOWN. At HPA max these %d tenant(s) declare %.1f cores; '
            'what share of this node that is cannot be computed right now.'
            % (n, ceiling_cpu_cores)
        )
    elif max_tenants is None:
        finding = (
            'At HPA max these %d tenant(s) declare %.1f of this node\'s %.1f cores '
            '(%d%%). No per-pod CPU request is declared, so the maximum tenant count '
            'this node can carry is not computable.'
            % (n, ceiling_cpu_cores, node_cpu_cores, pct_of_node)
        )
    else:
        finding = (
            'At HPA max these %d tenant(s) declare %.1f of this node\'s %.1f cores '
            '(%d%%). The node is FULL at %d tenants — every projection past that is '
            'bounded by this ceiling, not by measured idle usage.'
            % (n, ceiling_cpu_cores, node_cpu_cores, pct_of_node, max_tenants)
        )
        # The autoscaling warning is the original H3 finding and it is still exactly
        # right — but only when the ceiling is actually reached. Printing it at 62%
        # would be crying wolf; suppressing it at 100% would be the silence H3 was
        # written to break.
        if pct_of_node >= 100:
            finding += (' NEXUS cannot currently honour its own autoscaling promise '
                        'for all tenants at once.')

    ceiling = {
        'hpa_max_replicas': hpa_max,
        'cpu_cores_required_at_hpa_max': round(ceiling_cpu_cores, 2),
        'node_cpu_cores': node_cpu_cores,
        'node_mem_mib': round(node_mem_mib) if node_mem_mib else None,
        'pct_of_node': pct_of_node,
        'max_tenants_at_ceiling': max_tenants,
        'finding': finding,
    }

    # ---- Models ----------------------------------------------------------
    H = prices['snapshot']['hours_per_month']
    ec2 = prices['ec2_ondemand_linux_usd_hr']['ap-south-1']
    fg = prices['fargate_usd']
    rds = prices['rds_postgresql_usd_hr']
    alb = prices['alb_usd']
    eks = prices['eks_usd']

    rds_mo = rds['db.t4g.micro']['single_az'] * H + 20 * rds['storage_gp3_usd_gb_month']['single_az']
    alb_mo = alb['per_alb_hour'] * H          # LCU ~ 0 at measured traffic
    eks_mo = eks['control_plane_cluster_hour'] * H

    # Model B: the Fargate floor (0.25 vCPU / 0.5 GB) is above what NEXUS
    # declares, so the floor sets the price. Recorded explicitly.
    pod_cpu_vcpu = per_pod_cpu_m / 1000.0
    pod_mem_gb = (decl_mem_mib / sum(d['replicas'] for d in declared.values())) / 1024.0 \
                 if declared else 0
    task_vcpu = max(fg['min_task_vcpu'], pod_cpu_vcpu)
    task_gb = max(fg['min_task_gb'], pod_mem_gb)
    floor_binds = task_vcpu > pod_cpu_vcpu or task_gb > pod_mem_gb
    replicas_total = sum(d['replicas'] for d in declared.values())

    def fargate_total(arch):
        per_task_hr = task_vcpu * fg[arch]['vcpu_hour'] + task_gb * fg[arch]['gb_hour']
        return per_task_hr * H * replicas_total, per_task_hr

    fg_arm_mo, fg_arm_hr = fargate_total('arm')
    fg_x86_mo, fg_x86_hr = fargate_total('x86')

    models = [
        {
            'id': 'A',
            'name': 'One small VM per tenant',
            'shape': '%d x t4g.nano (2 vCPU / 0.5 GiB)' % n,
            'priced_from': 'measured',                                   # H1
            'priced_from_label': 'vs AWS priced at measured actual',
            'priced_from_detail': (
                't4g.nano is chosen because 0.5 GiB comfortably covers the '
                '%.0f MiB this platform actually uses per tenant. This is the '
                'naive answer: it is not Kubernetes, so it carries no EKS fee.'
                % (meas_mem_mib / n)
            ),
            'compute_usd_mo': round(ec2['t4g.nano']['price'] * H * n, 2),
            'eks_usd_mo': 0.0,
            'eks_note': 'Not applicable — plain VMs, no Kubernetes control plane.',
            'shared_usd_mo': round(rds_mo + alb_mo, 2),
            'total_usd_mo': round(ec2['t4g.nano']['price'] * H * n + rds_mo + alb_mo, 2),
            'caveat': 'Cheapest defensible fit. It is also not what NEXUS does — '
                      'no orchestration, no autoscaling, no per-tenant isolation policy.',
        },
        {
            'id': 'B-arm',
            'name': 'Fargate at declared requests (ARM)',
            'shape': '%d tasks @ %.2f vCPU / %.1f GB' % (replicas_total, task_vcpu, task_gb),
            'priced_from': 'reservation',                                # H1
            'priced_from_label': 'vs AWS priced at reservation',
            'priced_from_detail': (
                'Prices what NEXUS DECLARES (%.0fm CPU / %.0f MiB per pod, %d pods), '
                'not what it uses. This is the fairest like-for-like: it is the '
                'shape NEXUS actually ships.' % (per_pod_cpu_m,
                                                 decl_mem_mib / replicas_total,
                                                 replicas_total)
            ),
            'compute_usd_mo': round(fg_arm_mo, 2),
            'eks_usd_mo': round(eks_mo, 2),
            'shared_usd_mo': round(rds_mo + alb_mo, 2),
            'total_usd_mo': round(fg_arm_mo + eks_mo + rds_mo + alb_mo, 2),
            'caveat': 'Fargate floor of %.2f vCPU / %.1f GB %s — the floor sets this '
                      'price, not the NEXUS spec.'
                      % (fg['min_task_vcpu'], fg['min_task_gb'],
                         'BINDS' if floor_binds else 'does not bind'),
        },
        {
            'id': 'B-x86',
            'name': 'Fargate at declared requests (x86)',
            'shape': '%d tasks @ %.2f vCPU / %.1f GB' % (replicas_total, task_vcpu, task_gb),
            'priced_from': 'reservation',                                # H1
            'priced_from_label': 'vs AWS priced at reservation',
            'priced_from_detail': 'Same shape as B-ARM on x86 rates — the upper bound '
                                  'of the honest range.',
            'compute_usd_mo': round(fg_x86_mo, 2),
            'eks_usd_mo': round(eks_mo, 2),
            'shared_usd_mo': round(rds_mo + alb_mo, 2),
            'total_usd_mo': round(fg_x86_mo + eks_mo + rds_mo + alb_mo, 2),
            'caveat': 'x86 is ~1.8x ARM for identical work. Quoting only this row '
                      'would be cherry-picking against AWS.',
        },
        {
            'id': 'C',
            'name': 'One consolidated instance',
            'shape': 't4g.large (2 vCPU / 8 GiB) — matches the node on memory',
            'priced_from': 'measured',                                   # H1
            'priced_from_label': 'vs AWS priced at measured actual',
            'priced_from_detail': (
                'Sized against what this node really is (%s vCPU / %s MiB) rather '
                'than per-tenant reservations. t4g.large matches on memory with half '
                'the vCPU; t4g.xlarge matches vCPU at $%.2f/mo.'
                % (node_cpu_cores, round(node_mem_mib) if node_mem_mib else '?',
                   ec2['t4g.xlarge']['price'] * H)
            ),
            'compute_usd_mo': round(ec2['t4g.large']['price'] * H, 2),
            'eks_usd_mo': round(eks_mo, 2),
            'shared_usd_mo': round(rds_mo + alb_mo, 2),
            'total_usd_mo': round(ec2['t4g.large']['price'] * H + eks_mo + rds_mo + alb_mo, 2),
            'caveat': 'Closest structural match to NEXUS today. Note the EKS control '
                      'plane alone ($%.2f) exceeds the whole compute line.' % eks_mo,
        },
    ]

    totals = [m['total_usd_mo'] for m in models]
    fx = prices['snapshot']['fx']['usd_inr']
    headline = {
        'low_usd': min(totals),
        'high_usd': max(totals),
        'low_model': min(models, key=lambda m: m['total_usd_mo'])['id'],
        'high_model': max(models, key=lambda m: m['total_usd_mo'])['id'],
        'spread_x': round(max(totals) / min(totals), 1),
        'low_inr': round(min(totals) * fx),
        'high_inr': round(max(totals) * fx),
        # "Same eight tenants" was hardcoded here and survived the teardown to one
        # tenant and the regrowth to five, rendering "eight" beside a live count of
        # 1 and then 5. CLAUDE.md had it logged as a known stale string for twelve
        # days. The tenant count is right there in `n` — read it.
        'driver': (
            'The spread is not measurement error — it is one modelling choice. '
            'Model A prices bare VMs against measured usage and skips the '
            'Kubernetes control plane entirely; Model B prices Fargate tasks '
            'against declared reservations and adds $%.2f/mo of EKS. Same %d '
            'tenant(s), same month, %sx apart.'
            % (eks_mo, n, round(max(totals) / min(totals), 1))
        ),
    }

    # ---- NEXUS side (declared inputs, not measurements) -----------------
    ni = prices['nexus_side_inputs']
    hw, el, net = ni['hardware'], ni['electricity'], ni['internet']
    kwh_mo = el['assumed_draw_watts'] * 24 * 30 / 1000.0
    nexus = {
        'hardware': {
            'capital_inr': hw['capital_cost_inr'],
            'months': hw['amortisation_months'],
            'monthly_inr': hw['monthly_inr'],
            'math': '₹%s ÷ %s months = ₹%s/month' % (
                format(hw['capital_cost_inr'], ','), hw['amortisation_months'], hw['monthly_inr']),
            'basis': hw['description'],
            'rationale': hw['amortisation_rationale'],
            'status': 'declared',
        },
        'electricity': {
            'watts_assumed': el['assumed_draw_watts'],
            'kwh_per_month': round(kwh_mo, 1),
            'low_inr': round(kwh_mo * el['tariff_inr_per_kwh_low']),
            'high_inr': round(kwh_mo * el['tariff_inr_per_kwh_high']),
            'math': '%s W × 24 h × 30 d = %.1f kWh/mo × ₹%s–₹%s/kWh = ₹%d–₹%d/month' % (
                el['assumed_draw_watts'], kwh_mo, el['tariff_inr_per_kwh_low'],
                el['tariff_inr_per_kwh_high'],
                round(kwh_mo * el['tariff_inr_per_kwh_low']),
                round(kwh_mo * el['tariff_inr_per_kwh_high'])),
            'tariff_basis': el['tariff_basis'],
            'draw_basis': el['assumed_draw_basis'],
            'status': el['estimated_note'],
        },
        'internet': {
            'monthly_inr': net['monthly_inr'],
            'wording': net['wording'],
            'caveat': net['caveat'],
            'status': 'declared',
        },
        'total_inr_low': hw['monthly_inr'] + round(kwh_mo * el['tariff_inr_per_kwh_low']),
        'total_inr_high': hw['monthly_inr'] + round(kwh_mo * el['tariff_inr_per_kwh_high']),
        'honesty': (
            'These are DECLARED inputs, not measurements. No exporter on this node '
            'reports wattage, and node-exporter is currently down. The wattage figure '
            'is an assumption; the tariff is a placeholder. Treat this column as an '
            'estimate with a stated method, not as a meter reading.'
        ),
    }
    nexus['total_usd_low'] = round(nexus['total_inr_low'] / fx, 2)
    nexus['total_usd_high'] = round(nexus['total_inr_high'] / fx, 2)

    # ---- H8: availability ------------------------------------------------
    try:
        avail = _boot_history()
        avail['ok'] = True
    except Exception as e:
        avail = {'ok': False, 'error': str(e)}
    avail['statement'] = ("AWS's price includes an SLA. NEXUS's price does not — "
                          "this runs on two servers with no SLA and no multi-site redundancy.")

    # ---- PARTIAL: what exists but must not drive cost --------------------
    try:
        req_series = _prom('traefik_service_requests_total')
        req_now = len(req_series)
    except Exception:
        req_now = None
    # host_utilisation was HARDCODED as BLOCKED, with "node-exporter scrape target
    # is DOWN (context deadline exceeded against 192.168.31.100:9100)" as literal
    # prose. It checked nothing. node-exporter recovered on 2026-08-05 when the
    # two-network-manager fix landed and the node stopped flipping between .100 and
    # .131, so this reported a WORKING capability as unavailable for two weeks.
    #
    # Same bug as ceiling.finding and headline.driver, inverted: those overstated,
    # this understated. Both directions are the same defect — a sentence asserting
    # a state nothing measured. Now computed.
    try:
        _hs = _prom('count({__name__=~"node_.+"})')
        # Prometheus returns an EMPTY result for count() over no series, not a 0.
        host_series = int(float(_hs[0]['value'][1])) if _hs else 0
        host_err = None
    except Exception as e:
        host_series = None
        host_err = '%s: %s' % (type(e).__name__, e)

    if host_series is None:
        host_utilisation = {
            'status': 'UNKNOWN',
            'series_present_now': None,
            'why': 'Could not query Prometheus for node_* series (%s), so whether '
                   'host-level metrics exist cannot be determined right now. This is '
                   'not a statement that they are missing.' % host_err,
        }
    elif host_series == 0:
        host_utilisation = {
            'status': 'BLOCKED',
            'series_present_now': 0,
            'why': 'No node_* series are being recorded, so there is no host CPU or '
                   'memory history. Check the scrape target health before assuming '
                   'node-exporter is at fault — the 2026-08-03 outage was pod->host-IP '
                   'routing (reachable from the host, timing out from inside the '
                   'Prometheus pod), not node-exporter, and restarting node-exporter '
                   'would have fixed nothing.',
        }
    else:
        host_utilisation = {
            'status': 'AVAILABLE — not yet used as a cost driver',
            'series_present_now': host_series,
            'why': 'Host CPU and memory series ARE being recorded (%d node_* series). '
                   'They are not yet wired into any figure on this page; doing so is a '
                   'Phase 3 follow-up. IMPORTANT FOR H5: this does NOT make wall power '
                   'measurable. node-exporter exposes battery and PSU voltage/current '
                   '(node_power_supply_*) but no system power draw, and on AC the '
                   'battery current reads ~0.001 A because it measures charge flow, '
                   'not consumption. The 25 W electricity input remains a DECLARED '
                   'assumption, not a measurement.' % host_series,
        }

    partial = {
        'request_counts': {
            'status': 'PARTIAL — NOT used as a cost driver',
            'series_present_now': req_now,
            'why': (
                'Peak observed is 10 requests per tenant per WEEK, and those are '
                'probe traffic from platform testing, not users. Traefik does not '
                'create the counter until a service receives its first request, so '
                'every reboot destroys the series rather than resetting it to zero — '
                'and this node reboots roughly daily. Retention is 1 week, so no '
                'monthly aggregate is even possible.'
            ),
        },
        'egress_bytes': {'status': 'PARTIAL — NOT used as a cost driver', 'why': EGRESS_NOTE},
        'host_utilisation': host_utilisation,
    }

    return Response({
        'ok': True,
        'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
        'region': {
            'primary': prices['snapshot']['primary_region'],
            'label': prices['snapshot']['primary_region_label'],
            'rationale': prices['snapshot']['primary_region_rationale'],
            'footnote_us_east_1': prices['ec2_ondemand_linux_usd_hr']['_region_comparison_note'],
        },
        'hours_per_month': H,
        'hours_note': prices['snapshot']['hours_per_month_note'],
        'fx': prices['snapshot']['fx'],
        'price_snapshot': {
            'fetched_at': prices['snapshot']['fetched_at'],
            'sources': prices['sources'],
        },
        'tenant_filter': {
            'counted': REAL_TENANTS,
            'excluded': EXCLUDED_TENANTS,
            'why': 'Tenants come from the registry, not a hardcoded list. Only tenants that exist now are counted.',
        },
        'live': {
            'tenants': tenants,
            'totals': {
                'measured_cpu_cores': round(meas_cpu_cores, 6),
                'measured_cpu_millicores': round(meas_cpu_cores * 1000, 3),
                'measured_mem_mib': round(meas_mem_mib, 1),
                'declared_cpu_millicores': round(decl_cpu_m),
                'declared_mem_mib': round(decl_mem_mib),
                'tenant_count': n,
            },
            'over_reservation': over,
            'ceiling': ceiling,
        },
        'models': models,
        'headline': headline,
        'shared_lines': {
            'rds_usd_mo': round(rds_mo, 2),
            'rds_detail': 'db.t4g.micro Single-AZ $%.3f/hr × %d h + 20 GiB gp3 × $%.3f/GB-mo'
                          % (rds['db.t4g.micro']['single_az'], H,
                             rds['storage_gp3_usd_gb_month']['single_az']),
            'rds_note': rds['az_note'],
            'alb_usd_mo': round(alb_mo, 2),
            'alb_detail': '$%.4f/ALB-hr × %d h; LCU ≈ $0 at measured traffic' % (
                alb['per_alb_hour'], H),
            'alb_note': alb['lcu_note'],
            'eks_usd_mo': round(eks_mo, 2),                              # H9
            'eks_detail': '$%.2f/cluster-hr × %d h' % (
                eks['control_plane_cluster_hour'], H),
            'eks_note': eks['line_item_note'],
            'egress_note': EGRESS_NOTE,
        },
        'free_tier': prices['free_tier'],                                # H4
        'nexus_cost': nexus,                                             # H5
        'availability': avail,                                           # H8
        'partial': partial,
    })


# ===========================================================================
# DRIFT DETECTOR — does Terraform still describe reality?
#
# Signal 1 (three-way set diff) runs LIVE on every request: it is three cheap
# reads and it is the only thing that can see an untracked tenant.
#
# Signal 2 (terraform plan) is served from the cache the hourly timer writes.
# It is NOT run inside the request: `terraform plan` takes ~15s, takes a state
# lock, and would contend with a human mid-apply. The cost of caching is
# staleness, so staleness is reported as a first-class finding rather than
# hidden — a detector that quietly stopped running must not look clean.
#
# This endpoint CANNOT reconcile anything. infra/drift.py permits exactly one
# terraform subcommand (`plan`) and refuses every mutating one by raising.
# ===========================================================================
@api_view(['GET'])
@permission_classes([IsSuperAdmin])
def drift_report(request):
    """Registry vs cluster. Raises-on-failure reads, so 'could not read' is never reported as 'clean'."""
    from . import drift as drift_mod
    payload = {'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()), 'read_only': True}
    try:
        live = drift_mod.live_tenant_namespaces()
        rows = drift_mod.django_tenant_rows()
    except Exception as e:
        return Response({'ok': False, 'stage': 'read', 'error': 'could not read the registry or the cluster: %s' % e, **payload}, status=200)
    only_registry = sorted(rows - live)
    only_cluster = sorted(live - rows)
    unhealthy = []
    r = _kubectl(['get', 'pods', '-A', '-o', 'json'], timeout=20)
    if not r or r.returncode != 0:
        return Response({'ok': False, 'stage': 'pods', 'error': 'kubectl get pods failed: %s' % ((r.stderr.strip()[:200]) if r else 'no result'), **payload}, status=200)
    by_ns = {}
    for it in json.loads(r.stdout).get('items', []):
        ns = it['metadata']['namespace']
        if ns.startswith('tenant-') and it['metadata'].get('labels', {}).get('app', '').endswith('-app'):
            by_ns.setdefault(ns[len('tenant-'):], []).append(it['status'].get('phase'))
    for t in sorted(rows & live):
        ph = by_ns.get(t, [])
        if not ph or any(x != 'Running' for x in ph):
            unhealthy.append({'tenant': t, 'pod_phases': ph})
    clean = not (only_registry or only_cluster or unhealthy)
    return Response({'ok': True, 'verdict': 'CLEAN' if clean else 'DRIFT', 'registry': sorted(rows), 'namespaces': sorted(live),
                     'only_in_registry': only_registry, 'only_in_cluster': only_cluster, 'unhealthy': unhealthy, **payload}, status=200)


def _drift_report_terraform(request):
    from . import drift as drift_mod

    payload = {
        'checked_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
        'read_only': True,
        'allowed_terraform_subcommands': sorted(drift_mod.TF_ALLOWED_SUBCOMMANDS),
    }

    # ---- Signal 1: live -------------------------------------------------
    try:
        payload['signal1'] = drift_mod.three_way_diff()
    except Exception as e:
        # No silent zeros: a failed kubectl would otherwise compare live={}
        # against everything and report the whole platform as phantom.
        return Response({
            'ok': False,
            'stage': 'signal1',
            'error': 'three-way diff failed: %s' % e,
            **payload,
        }, status=200)

    # ---- Signal 2: cached by the timer ----------------------------------
    cache = drift_mod.read_cache()
    payload['signal2_cache'] = cache

    if not cache.get('available'):
        return Response({
            'ok': False,
            'stage': 'signal2',
            'error': cache.get('error') or 'terraform plan result unavailable',
            'hint': 'systemctl status nexus-drift.timer nexus-drift.service',
            **payload,
        }, status=200)

    if cache.get('stale'):
        return Response({
            'ok': False,
            'stage': 'signal2',
            'error': 'terraform plan result is STALE: %ss old, limit %ss. The '
                     'detector has fallen behind reality and its verdict cannot '
                     'be trusted.' % (cache.get('age_seconds'),
                                      cache.get('stale_after_seconds')),
            'hint': 'systemctl status nexus-drift.timer nexus-drift.service',
            **payload,
        }, status=200)

    signal2 = cache.get('signal2') or {}
    if signal2.get('status') == 'UNKNOWN':
        return Response({
            'ok': False,
            'stage': 'signal2',
            'error': 'terraform plan could not be evaluated (exit=%s): %s'
                     % (signal2.get('exit_code'), signal2.get('error')),
            **payload,
        }, status=200)

    # ok=True means "this answer is trustworthy", NOT "everything is clean".
    # A confirmed DRIFT verdict is a successful detection.
    payload['verdict'] = drift_mod.combine([payload['signal1'].get('status'),
                                            signal2.get('status')])
    payload['signal2'] = signal2
    return Response({'ok': True, **payload})

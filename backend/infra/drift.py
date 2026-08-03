"""
NEXUS drift detector — READ ONLY.

Answers one question honestly: does Terraform still describe reality?

Two independent signals, because neither one alone is sufficient:

  SIGNAL 1 — three-way set diff (live namespaces / Django rows / Terraform state)
    This is the one that catches an UNTRACKED TENANT, and it exists because
    `terraform plan` structurally cannot. Plan compares CONFIGURED resources to
    reality; a tenant in neither `var.tenants` nor `var.isolation_only_tenants`
    is not a discrepancy to Terraform, it is simply not in its universe. On
    2026-08-03 plan reported "No changes" while `helpinghearts` — a complete
    live tenant with nine Kubernetes objects — was entirely invisible to it.
    A detector built on plan alone would have reported green over exactly the
    gap it was built to find.

  SIGNAL 2 — `terraform plan -detailed-exitcode`
    Catches config-vs-reality drift on the things Terraform DOES track: a
    hand-edited quota, a Helm upgrade that relabels Traefik, a phantom left by
    a UI delete.

Neither signal may ever report "clean" because it failed. See THREE-STATE
HANDLING below — that rule is the whole point of this file.

============================================================================
NO-APPLY GUARANTEE — structural, not merely unused.
============================================================================
Nothing in NEXUS's drift tooling may mutate infrastructure. That is enforced
here rather than promised in a comment:

  1. `_run_terraform()` is the ONLY place in this module that executes the
     terraform binary. Every other function goes through it.
  2. It refuses any subcommand not in `TF_ALLOWED_SUBCOMMANDS`, which contains
     exactly one entry: "plan".
  3. It additionally scans EVERY argument for a forbidden token
     (apply/destroy/import/state/taint/...), splitting on "=" first so that
     `-state=/tmp/x` is caught as "state" and not waved through as
     "state=/tmp/x".
  4. `shell=False` with an argv LIST, never a string, so there is no shell to
     inject a second command into via `;` or `&&`.
  5. A violation raises `DriftGuardError` — it does not warn and continue.

`assert_no_apply_path()` re-proves 2 and 3 at runtime, and is called by the
management command on every single run so the guarantee is exercised hourly
rather than believed. Run this file directly to see the proof:

    /home/orcab/nexus/backend/venv/bin/python backend/infra/drift.py
"""

import json
import os
import shutil
import subprocess
import time

# ---------------------------------------------------------------------------
# Paths and binaries. Absolute, because systemd units do not inherit the shell
# environment (hard rule #5) and `terraform` lives in /snap/bin, which is not
# on a stripped-down service PATH.
# ---------------------------------------------------------------------------
TERRAFORM_DIR = '/home/orcab/nexus/terraform'
TERRAFORM_BIN = shutil.which('terraform') or '/snap/bin/terraform'
KUBECTL_BIN = shutil.which('kubectl') or '/usr/local/bin/kubectl'
KUBECONFIG = '/home/orcab/.kube/config'
STATE_PATH = os.path.join(TERRAFORM_DIR, 'nexus.tfstate')

# Where the management command parks Signal 2 for the API to serve. Signal 2
# runs `terraform plan`, which takes ~15s and takes a state lock, so it is NOT
# run inside an HTTP request. Signal 1 is cheap and always runs live.
CACHE_PATH = '/home/orcab/nexus/nexus-ops/drift-state.json'

# The timer is hourly. Three hours allows two consecutive misses before the
# result is declared untrustworthy — deliberate slack on a laptop that is
# power-keyed off by hand most days and relies on Persistent=true to catch up.
STALE_AFTER_SECONDS = 3 * 3600

TF_ALLOWED_SUBCOMMANDS = frozenset({'plan'})

# Every terraform subcommand that can write state or mutate infrastructure.
# `state` is here because `terraform state rm` is a state mutation, and the
# detector has no business performing the very reconciliation it reports.
TF_FORBIDDEN_TOKENS = frozenset({
    'apply', 'destroy', 'import', 'state', 'taint', 'untaint',
    'force-unlock', 'workspace', 'init', 'login', 'console', 'refresh',
})


class DriftGuardError(RuntimeError):
    """Raised when something tries to run a terraform subcommand that is not `plan`."""


def _tf_env():
    """
    Terraform needs KUBECONFIG because main.tf's `kubernetes_manifest`
    (the cert) forces provider connectivity at PLAN time — there are no offline
    plans here. A stripped systemd environment would otherwise fail with a
    confusing provider error rather than an obvious missing-config one.
    """
    env = dict(os.environ)
    env['KUBECONFIG'] = KUBECONFIG
    env.setdefault('PATH', '/usr/local/bin:/usr/bin:/bin:/snap/bin')
    return env


def _guard_argv(subcommand, flags):
    """Enforce the no-apply guarantee. Raises DriftGuardError; never returns False."""
    if subcommand not in TF_ALLOWED_SUBCOMMANDS:
        raise DriftGuardError(
            'terraform subcommand %r is not permitted; allowed: %s'
            % (subcommand, sorted(TF_ALLOWED_SUBCOMMANDS)))
    for arg in (subcommand,) + tuple(flags):
        token = str(arg).split('=', 1)[0].lstrip('-').lower()
        if token in TF_FORBIDDEN_TOKENS:
            raise DriftGuardError(
                'forbidden terraform token %r in argument %r' % (token, arg))


def _run_terraform(subcommand, *flags, timeout=240):
    """
    The ONLY terraform invocation in NEXUS's drift tooling.

    argv is a LIST and shell=False, so `;`, `&&` and friends are inert data
    rather than shell metacharacters.
    """
    _guard_argv(subcommand, flags)
    argv = [TERRAFORM_BIN, subcommand, *flags]
    return subprocess.run(
        argv,
        cwd=TERRAFORM_DIR,
        env=_tf_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
        shell=False,
    )


def assert_no_apply_path():
    """
    Prove the guard rejects what it claims to reject. Called on every run of the
    management command, so this is exercised hourly instead of assumed.

    Returns the list of probes that were correctly refused.
    """
    probes = [
        ('apply', ()),
        ('destroy', ('-auto-approve',)),
        ('import', ('foo', 'bar')),
        ('state', ('rm', 'x')),
        ('plan', ('-state=/tmp/evil',)),
        ('plan', ('-refresh=false',)),
    ]
    refused = []
    for sub, flags in probes:
        try:
            _guard_argv(sub, flags)
        except DriftGuardError:
            refused.append('%s %s' % (sub, ' '.join(flags)))
        else:
            raise AssertionError(
                'NO-APPLY GUARANTEE BROKEN: guard permitted %r %r' % (sub, flags))
    # And the one thing that must still be allowed, or the detector is inert.
    _guard_argv('plan', ('-detailed-exitcode', '-no-color'))
    return refused


# ---------------------------------------------------------------------------
# SIGNAL 1 — three-way set diff
# ---------------------------------------------------------------------------

def live_tenant_namespaces():
    """Tenant keys with a live namespace. Raises on failure — never returns an empty set silently."""
    proc = subprocess.run(
        [KUBECTL_BIN, 'get', 'ns', '-o', 'json'],
        env=_tf_env(), capture_output=True, text=True, timeout=30, shell=False)
    if proc.returncode != 0:
        raise RuntimeError('kubectl get ns failed (rc=%s): %s'
                           % (proc.returncode, (proc.stderr or '').strip()[:300]))
    data = json.loads(proc.stdout)
    return {
        item['metadata']['name'][len('tenant-'):]
        for item in data.get('items', [])
        if item['metadata']['name'].startswith('tenant-')
    }


def django_tenant_rows():
    """Tenant keys Django believes exist. Imported lazily so this module stays importable standalone."""
    from tenants.models import Tenant
    return {
        t.schema_name for t in Tenant.objects.all()
        if t.schema_name and t.schema_name != 'public'
    }


def terraform_state_keys():
    """
    Tenant keys Terraform TRACKS, read straight from the state JSON.

    Deliberately parses the state file rather than shelling out to
    `terraform state list`: no binary, no state lock, no contention with a
    human mid-apply, and it works when the cluster is unreachable.
    """
    with open(STATE_PATH) as fh:
        state = json.load(fh)
    keys = set()
    for resource in state.get('resources', []):
        if resource.get('mode') == 'data':
            continue
        if not str(resource.get('type', '')).startswith('kubernetes_'):
            continue
        for instance in resource.get('instances', []):
            index_key = instance.get('index_key')
            if isinstance(index_key, str):
                keys.add(index_key)
    return keys


def cost_allowlist_keys():
    """
    The H13 allowlist in views.py. Not part of the classic three-way diff, but
    the same bug class and the same manual step: `helpinghearts` was live for a
    day while the cost dashboard was still billing the deleted `umbrella`.
    """
    from .views import REAL_TENANTS
    return set(REAL_TENANTS)


def three_way_diff():
    """
    Returns the diff plus a status. Any collection failure raises — a set diff
    computed from a failed kubectl call would compare live={} against
    everything and report the entire platform as phantom.
    """
    live = live_tenant_namespaces()
    django = django_tenant_rows()
    tfstate = terraform_state_keys()
    allowlist = cost_allowlist_keys()

    findings = {
        # The helpinghearts case: live and serving, invisible to Terraform.
        'untracked_by_terraform': sorted(live - tfstate),
        # The umbrella case: Terraform still holds resources for a dead tenant.
        'phantom_in_terraform': sorted(tfstate - live),
        # Django thinks it provisioned something the cluster does not have.
        'django_without_namespace': sorted(django - live),
        # A namespace with no Django row — hand-made, or a failed teardown.
        'namespace_without_django': sorted(live - django),
        # Cost dashboard billing the wrong set of tenants.
        'missing_from_cost_allowlist': sorted(live - allowlist),
        'stale_in_cost_allowlist': sorted(allowlist - live),
    }
    clean = not any(findings.values())
    return {
        'status': 'CLEAN' if clean else 'DRIFT',
        'live_namespaces': sorted(live),
        'django_rows': sorted(django),
        'terraform_state_keys': sorted(tfstate),
        'cost_allowlist': sorted(allowlist),
        'findings': findings,
    }


# ---------------------------------------------------------------------------
# SIGNAL 2 — terraform plan -detailed-exitcode
# ---------------------------------------------------------------------------

def terraform_plan_signal():
    """
    THREE-STATE HANDLING IS MANDATORY.

        0  -> CLEAN    no changes
        2  -> DRIFT    changes pending
        *  -> UNKNOWN  the check itself failed

    Exit code 1 is NOT exit code 0. Writing this as `if rc != 2: clean` would
    report a broken kubeconfig, an unreachable cluster, a corrupt state file or
    a lock held by a human mid-apply as "no drift" — green over nothing, which
    is the failure this project has already hit three times (verify_secretkey.sh,
    the docker-exec password check, the surge endpoint's ok:true).

    Unreachable-cluster is a ROUTINE condition here, not an exotic one: this
    node reboots most days, and `kubernetes_manifest` makes plan require a live
    API server. UNKNOWN will happen. It must never look like CLEAN.
    """
    try:
        proc = _run_terraform(
            'plan',
            '-detailed-exitcode',
            '-no-color',
            '-input=false',
            # Take the real lock, but give up rather than hang forever. A
            # timeout surfaces as a non-0/2 exit -> UNKNOWN, which is correct:
            # we could not tell, so we must not claim clean.
            '-lock-timeout=20s',
            timeout=240,
        )
    except DriftGuardError:
        raise
    except subprocess.TimeoutExpired:
        return {'status': 'UNKNOWN', 'exit_code': None,
                'error': 'terraform plan exceeded its 240s timeout', 'summary': None}
    except Exception as exc:
        return {'status': 'UNKNOWN', 'exit_code': None,
                'error': 'could not run terraform plan: %s' % exc, 'summary': None}

    rc = proc.returncode
    stdout = proc.stdout or ''
    summary = None
    for line in stdout.splitlines():
        stripped = line.strip()
        if stripped.startswith('Plan:') or stripped.startswith('No changes'):
            summary = stripped
            break

    if rc == 0:
        return {'status': 'CLEAN', 'exit_code': 0, 'error': None,
                'summary': summary or 'No changes.'}
    if rc == 2:
        return {'status': 'DRIFT', 'exit_code': 2, 'error': None,
                'summary': summary or 'changes pending',
                'detail': _plan_change_lines(stdout)}
    return {
        'status': 'UNKNOWN',
        'exit_code': rc,
        'error': ((proc.stderr or '').strip() or stdout.strip() or
                  'terraform exited %s with no output' % rc)[:1200],
        'summary': None,
    }


def _plan_change_lines(stdout):
    """The `# addr will be ...` headers, so the dashboard can name what drifted."""
    return [ln.strip().lstrip('# ').strip()
            for ln in stdout.splitlines()
            if ln.strip().startswith('#') and ' will be ' in ln][:40]


# ---------------------------------------------------------------------------
# Combined
# ---------------------------------------------------------------------------

def run_full_check():
    """Both signals. Used by the management command (the timer entry point)."""
    result = {'generated_at': time.time(), 'generated_at_iso': _iso(time.time())}

    try:
        result['signal1'] = three_way_diff()
    except Exception as exc:
        result['signal1'] = {'status': 'UNKNOWN', 'error': str(exc)[:600]}

    result['signal2'] = terraform_plan_signal()
    result['verdict'] = combine([result['signal1'].get('status'),
                                 result['signal2'].get('status')])
    return result


def combine(statuses):
    """UNKNOWN dominates DRIFT dominates CLEAN. Never optimistic."""
    if any(s == 'UNKNOWN' or s is None for s in statuses):
        return 'UNKNOWN'
    if any(s == 'DRIFT' for s in statuses):
        return 'DRIFT'
    return 'CLEAN'


def _iso(epoch):
    return time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime(epoch))


def read_cache():
    """
    Signal 2 as last computed by the timer, with its age.

    A missing or stale cache is a FINDING, not a blank — a detector that
    silently stops running is exactly the false confidence this is meant to
    prevent.
    """
    try:
        with open(CACHE_PATH) as fh:
            cached = json.load(fh)
    except FileNotFoundError:
        return {'available': False, 'stale': True,
                'error': 'no drift-state.json at %s — the timer has never '
                         'completed a run' % CACHE_PATH}
    except Exception as exc:
        return {'available': False, 'stale': True,
                'error': 'drift-state.json unreadable: %s' % exc}

    age = time.time() - float(cached.get('generated_at') or 0)
    return {
        'available': True,
        'age_seconds': int(age),
        'stale': age > STALE_AFTER_SECONDS,
        'stale_after_seconds': STALE_AFTER_SECONDS,
        'generated_at_iso': cached.get('generated_at_iso'),
        'signal2': cached.get('signal2'),
        'signal1_at_last_run': cached.get('signal1', {}).get('status'),
    }


if __name__ == '__main__':
    print('NO-APPLY GUARANTEE — probes that MUST be refused:')
    for probe in assert_no_apply_path():
        print('  refused: terraform %s' % probe)
    print('  allowed: terraform plan -detailed-exitcode -no-color')
    print('\nterraform binary : %s' % TERRAFORM_BIN)
    print('allowed subcommands: %s' % sorted(TF_ALLOWED_SUBCOMMANDS))

"""
Re-run of the load + command-registration verification for
roll_out_tenant_service, with NO cluster contact.

"No cluster contact" is PROVEN, not assumed: socket.socket is replaced with a
raiser before any nexus code is imported, so any attempt to reach the API
server (or anything else) is a hard failure rather than something we hope did
not happen. kubernetes.config.load_kube_config is also stubbed to raise, so a
call at import time is caught even if it never got as far as a socket.
"""
import os
import socket
import sys

FAILS = []
def check(label, ok, detail=""):
    print(f"  {'PASS' if ok else 'FAIL'}  {label}" + (f"  [{detail}]" if detail else ""))
    if not ok:
        FAILS.append(label)


class NoNetwork(RuntimeError):
    pass


def _blocked(*a, **k):
    raise NoNetwork("network access attempted during load")


# Block the CONNECT, not the socket class: ssl.SSLSocket subclasses socket.socket
# at import time, so replacing the class breaks the stdlib before we reach any
# nexus code. Blocking connect/connect_ex catches the thing we actually care
# about — an outbound call to the API server.
socket.socket.connect = _blocked
socket.socket.connect_ex = _blocked
socket.create_connection = _blocked

sys.path.insert(0, "/home/orcab/nexus/backend")
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "nexus_core.settings")

import django  # noqa: E402
django.setup()

import kubernetes.config as kconfig  # noqa: E402
kconfig.load_kube_config = _blocked
kconfig.load_incluster_config = _blocked

print("\n1. module import (no cluster contact)")
try:
    from tenants import k8s_provisioner
    check("import tenants.k8s_provisioner", True)
except NoNetwork as e:
    check("import tenants.k8s_provisioner", False, f"CONTACTED CLUSTER: {e}")
    raise SystemExit(1)

check("spawn_service_rollout is defined", hasattr(k8s_provisioner, "spawn_service_rollout"))
check("build_tenant_service still exported", hasattr(k8s_provisioner, "build_tenant_service"))

print("\n2. command registration")
from django.core.management import get_commands, load_command_class  # noqa: E402

cmds = get_commands()
check("roll_out_tenant_service registered", "roll_out_tenant_service" in cmds,
      cmds.get("roll_out_tenant_service", "ABSENT"))
check("registered under app 'tenants'", cmds.get("roll_out_tenant_service") == "tenants")

try:
    cmd = load_command_class("tenants", "roll_out_tenant_service")
    check("command class loads", True, type(cmd).__name__)
except NoNetwork as e:
    check("command class loads", False, f"CONTACTED CLUSTER: {e}")
    raise SystemExit(1)

print("\n3. argument parsing (parser only, handle() never called)")
parser = cmd.create_parser("manage.py", "roll_out_tenant_service")
opts = vars(parser.parse_args(["tilak"]))
check("positional schema_name", opts.get("schema_name") == "tilak", opts.get("schema_name"))
check("--timeout defaults to 60", opts.get("timeout") == 60.0, opts.get("timeout"))
check("--poll-interval defaults to 1.0", opts.get("poll_interval") == 1.0, opts.get("poll_interval"))
opts2 = vars(parser.parse_args(["ssmrv", "--timeout", "90", "--poll-interval", "0.5"]))
check("flags override", (opts2["timeout"], opts2["poll_interval"]) == (90.0, 0.5),
      f"{opts2['timeout']}/{opts2['poll_interval']}")

print("\n4. the spawn target actually resolves")
from pathlib import Path  # noqa: E402
manage_py = Path(k8s_provisioner.__file__).resolve().parents[1] / "manage.py"
check("manage.py path used by spawn_service_rollout exists", manage_py.is_file(), str(manage_py))

print("\n5. _rollout_complete rejects the pre-rollout steady state")
mod = sys.modules["tenants.management.commands.roll_out_tenant_service"]


class S:
    def __init__(self, **kw):
        self.__dict__.update(kw)


def dep(gen, obs, desired, updated, total, ready, avail):
    return S(metadata=S(generation=gen),
             spec=S(replicas=desired),
             status=S(observed_generation=obs, updated_replicas=updated, replicas=total,
                      ready_replicas=ready, available_replicas=avail))


stale, why = mod._rollout_complete(dep(5, 4, 2, 2, 2, 2, 2))
check("stale generation => NOT done", stale is False, why)
old, why = mod._rollout_complete(dep(5, 5, 2, 2, 4, 4, 4))
check("old pods still up => NOT done", old is False, why)
done, why = mod._rollout_complete(dep(5, 5, 2, 2, 2, 2, 2))
check("fully rolled => done", done is True, why)

print("\n6. standalone-invocation guard (_serves_target_port)")
from tenants.k8s_provisioner import TENANT_CONTAINER_PORT  # noqa: E402

check("TENANT_CONTAINER_PORT is 8080", TENANT_CONTAINER_PORT == 8080, TENANT_CONTAINER_PORT)


def dep_ports(*specs):
    """specs: (container_name, [ports]) tuples."""
    containers = [
        S(name=n, ports=[S(container_port=p) for p in ports]) for n, ports in specs
    ]
    return S(metadata=S(generation=1),
             spec=S(replicas=2, template=S(spec=S(containers=containers))),
             status=S(observed_generation=1, updated_replicas=2, replicas=2,
                      ready_replicas=2, available_replicas=2))


ok, observed = mod._serves_target_port(dep_ports(("tilak-app", [80])), TENANT_CONTAINER_PORT)
check("un-patched deployment (port 80) => REFUSED", ok is False, observed)

ok, observed = mod._serves_target_port(dep_ports(("tilak-app", [8080])), TENANT_CONTAINER_PORT)
check("patched deployment (port 8080) => allowed", ok is True, observed)

ok, observed = mod._serves_target_port(dep_ports(("tilak-app", [])), TENANT_CONTAINER_PORT)
check("no containerPort declared => REFUSED", ok is False, observed)

ok, observed = mod._serves_target_port(
    dep_ports(("sidecar", [9100]), ("tilak-app", [8080])), TENANT_CONTAINER_PORT)
check("port on a non-first container => allowed", ok is True, observed)

ok, observed = mod._serves_target_port(S(spec=None), TENANT_CONTAINER_PORT)
check("missing spec => REFUSED, no crash", ok is False, observed)

print("\n7. the guard's premise: _rollout_complete ALONE would wave the misuse through")
# This is the control. If this ever reports 'not done', the guard's reason for
# existing has changed and the comments above it are wrong.
settled_but_unpatched = dep_ports(("tilak-app", [80]))
done_wrong, why = mod._rollout_complete(settled_but_unpatched)
check("un-patched steady state reads as rollout-COMPLETE", done_wrong is True, why)
guard_ok, _ = mod._serves_target_port(settled_but_unpatched, TENANT_CONTAINER_PORT)
check("...and only the guard stops it", guard_ok is False)

print("\n8. the .bak backup is not picked up as a command")
check("only expected commands under tenants",
      sorted(n for n, a in cmds.items() if a == "tenants") ==
      ["roll_out_tenant_service", "seed_dev_data"],
      str(sorted(n for n, a in cmds.items() if a == "tenants")))

print("\n9. END-TO-END: the COMMAND refuses, and never touches the Service")
# Sections 6-7 test _serves_target_port in isolation. That proves the helper's
# arithmetic and NOTHING about whether handle() honours it — a guard that is
# computed and then ignored passes every check above. These drive the real
# handle() through call_command with fake clients and assert on what the
# Service client was actually asked to do.
from django.core.management import call_command  # noqa: E402
from django.core.management.base import CommandError  # noqa: E402


class FakeCore:
    def __init__(self):
        self.patches = []

    def patch_namespaced_service(self, name, namespace, body):
        self.patches.append((name, namespace, body))
        return body


class FakeApps:
    """Serves deps in order; the last one repeats for any further polls."""

    def __init__(self, deps):
        self.deps = list(deps)
        self.reads = 0

    def read_namespaced_deployment_status(self, name, namespace):
        dep = self.deps[min(self.reads, len(self.deps) - 1)]
        self.reads += 1
        return dep


def dep_at(ports, gen=1, obs=1, desired=2, updated=2, total=2, ready=2, avail=2):
    containers = [S(name="guardtest-app", ports=[S(container_port=p) for p in ports])]
    return S(metadata=S(generation=gen),
             spec=S(replicas=desired, template=S(spec=S(containers=containers))),
             status=S(observed_generation=obs, updated_replicas=updated, replicas=total,
                      ready_replicas=ready, available_replicas=avail))


def run_command(deps):
    core, apps = FakeCore(), FakeApps(deps)
    mod.get_k8s_clients = lambda: (core, apps, None, None, None)
    err = None
    try:
        call_command("roll_out_tenant_service", "guardtest",
                     "--timeout", "3", "--poll-interval", "0")
    except CommandError as e:
        err = str(e)
    return core, err


# THE CASE THAT MATTERS: settled, Ready, still on :80 — the standalone misuse.
core, err = run_command([dep_at([80])])
check("un-patched deployment => CommandError raised", err is not None,
      (err or "NO ERROR RAISED").splitlines()[0])
check("un-patched deployment => Service NEVER patched", core.patches == [],
      f"{len(core.patches)} patch call(s)")
check("error names the offending port", err is not None and "guardtest-app:80" in err)

# POSITIVE CONTROL. Without this the two checks above would also pass against a
# command that patches nothing ever — "not called" is only meaningful next to a
# case where it IS called.
core, err = run_command([dep_at([8080])])
check("patched deployment => no error", err is None, err or "clean")
check("patched deployment => Service IS patched once", len(core.patches) == 1,
      f"{len(core.patches)} patch call(s)")
if core.patches:
    name, ns, body = core.patches[0]
    check("patched the right Service", (name, ns) == ("guardtest-svc", "tenant-guardtest"),
          f"{name} in {ns}")
    check("body carries targetPort 8080",
          body.spec.ports[0].target_port == TENANT_CONTAINER_PORT,
          str(body.spec.ports[0].target_port))

# The SECOND call site: 8080 and mid-rollout on the first read, rolled back to
# :80 by the time it completes. Only the post-wait re-check can catch this.
core, err = run_command([
    dep_at([8080], gen=2, obs=1),   # first read: correct port, not yet observed
    dep_at([80]),                   # second read: complete, but rolled back to :80
])
check("rollback mid-wait => CommandError raised", err is not None,
      (err or "NO ERROR RAISED").splitlines()[0])
check("rollback mid-wait => Service NEVER patched", core.patches == [],
      f"{len(core.patches)} patch call(s)")
check("error says it changed mid-rollout", err is not None and "no longer does" in err)

print("\n10. the lock did not leak")
import glob  # noqa: E402
leaked = glob.glob("/tmp/nexus-rollout-guardtest.lock")
check("lock file released and unlinked", leaked == [], str(leaked))

print("\n11. CONTROL ON THE CONTROL: is the cluster block actually armed?")
# Every "no cluster contact" claim above rests on this. A block that silently
# stopped working would let a real API call through and every check would still
# report PASS — the check nobody has seen fail. So make it fail on purpose: the
# REAL get_k8s_clients (not the fake) must be unable to reach a cluster.
try:
    k8s_provisioner.get_k8s_clients()
    check("real get_k8s_clients() is blocked", False, "IT CONNECTED — block is not armed")
except NoNetwork:
    check("real get_k8s_clients() is blocked", True, "raised NoNetwork as intended")
except Exception as e:  # noqa: BLE001
    # Anything else means it failed for an unrelated reason (no kubeconfig,
    # etc), which does NOT prove the block works.
    check("real get_k8s_clients() is blocked", False,
          f"failed for the WRONG reason: {type(e).__name__}: {e}")

print("\n" + ("ALL CHECKS PASSED" if not FAILS else f"{len(FAILS)} FAILED: {FAILS}"))
raise SystemExit(1 if FAILS else 0)

"""
Move the Service's targetPort ONLY once pods are actually serving on it.

This exists because of the ordering hazard recorded in 6aea103 /
nexus-ops/SSMRV-WORKLOAD-HANDOFF.md. provision_tenant_namespace() patches the
Deployment and then the Service with no wait between them. The Deployment patch
returns as soon as the API server accepts it — long before any pod rolls — so
the Service's targetPort moves 80 -> 8080 while every running pod is still
listening on :80. Every endpoint then points at a closed port and the tenant is
HARD DOWN for the length of a rollout (7.16s measured floor, Phase 3).

The fix is not to add a blocking wait inside provision_tenant_namespace() —
that runs inside an HTTP request and would hold a worker for the whole rollout.
It is to take the Service patch OUT of the request path entirely: the request
patches the Deployment and returns; this command waits for the rollout and then
patches the Service. There is no window, because the Service only moves to 8080
after pods are already serving on 8080.

    manage.py roll_out_tenant_service <schema_name> [--timeout 60]

THIS COMMAND PATCHES THE SERVICE ONLY. It does NOT patch the Deployment, which
is a deliberate deviation from the shape sketched in the handoff doc (there the
command owns both patches). The Deployment patch stays in the request path so
that an HTTP 200 from a redeploy still means "the API server accepted the new
spec" rather than "a subprocess was spawned".

The cost of that split is an invariant this command MUST enforce for itself: it
is only safe to run once something has already patched the Deployment. Run
standalone against an un-patched tenant, the rollout wait finds the previous
steady state — every pod Ready, on the OLD port — declares it complete on the
first poll, and moves targetPort to a port nothing is serving. That is the exact
outage this file exists to prevent, reached through the command's own front
door. `_serves_target_port()` is the guard; see it before removing anything.

Exit codes: 0 = Service patched. Non-zero = it was NOT patched, and the message
says which of the failure modes it was.
"""

import errno
import fcntl
import os
import sys
import time

from django.core.management.base import BaseCommand, CommandError
from kubernetes.client.rest import ApiException

from tenants.k8s_provisioner import (
    TENANT_CONTAINER_PORT,
    build_tenant_service,
    get_k8s_clients,
)

# /tmp is tmpfs on this node, so a lock can never survive a reboot. That is a
# happy accident, not the mechanism — see the flock note in _acquire_lock().
LOCK_DIR = "/tmp"

# 7.16s is the MEASURED cold start (Phase 3), and it is a floor rather than an
# estimate: it is one pod, on a node that already has the image layer resident.
# A real rollout is several pods with maxUnavailable rounding to 0, so the
# default is deliberately many times the floor.
DEFAULT_TIMEOUT_SECONDS = 60
POLL_INTERVAL_SECONDS = 1.0


def _log(schema_name, message):
    """
    Prefixed so these lines are findable in logs/backend.log, which is where
    they land — the subprocess inherits the backend unit's stdout.
    """
    print(f"[nexus-rollout {schema_name}] {message}", flush=True)


def _acquire_lock(schema_name):
    """
    Refuse to run a second rollout for the same tenant while one is in flight.

    flock, not a bare PID file, and the difference is load-bearing: the kernel
    drops a flock when the holding process dies, however it dies. A PID file
    left behind by a SIGKILL or a power-key shutdown would wedge every future
    redeploy of that tenant until someone deleted it by hand — a permanent
    outage of the redeploy path, caused by the safety mechanism.

    Returns the open file object; the caller must keep it alive for the whole
    run. Raises CommandError if another copy holds the lock.
    """
    path = os.path.join(LOCK_DIR, f"nexus-rollout-{schema_name}.lock")
    fh = open(path, "a+")
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError as e:
        if e.errno not in (errno.EACCES, errno.EAGAIN):
            fh.close()
            raise
        fh.seek(0)
        holder = fh.read().strip() or "unknown pid"
        fh.close()
        raise CommandError(
            f"a rollout for '{schema_name}' is already in flight ({holder}, lock {path}) "
            f"— refusing to start a second one. The Service is that rollout's to patch."
        )

    fh.seek(0)
    fh.truncate()
    fh.write(f"pid {os.getpid()} started {time.strftime('%Y-%m-%dT%H:%M:%S%z')}\n")
    fh.flush()
    return fh


def _release_lock(fh):
    """
    Unlink then close. There is a known flock-plus-unlink race — a second
    process that opened the file just before the unlink can lock the orphaned
    inode while a third creates a fresh one — but it needs two rollouts landing
    inside the same few microseconds, and redeploys here are human-triggered
    seconds apart at best. Stated rather than pretended away.
    """
    try:
        os.unlink(fh.name)
    except FileNotFoundError:
        pass
    finally:
        fh.close()


def _serves_target_port(dep, port):
    """
    Does the Deployment's pod template declare `port` on any container?

    This is the standalone-invocation guard. `_rollout_complete()` cannot catch
    this case and is not supposed to: a tenant nobody has patched yet is in a
    perfectly complete steady state, so every one of its four conditions is
    satisfied on the first poll. Completeness is a statement about the ROLLOUT;
    this is a statement about WHAT WAS ROLLED, and only the second one licenses
    moving targetPort.

    HONEST LIMIT: containerPort is declarative. It says the spec intends to
    serve there, not that a process is bound to it — that would need a probe
    into a pod. It is nevertheless the right check, because the failure this
    guards is a spec mismatch (Deployment still on 80, Service about to move to
    8080), and a spec mismatch is exactly what a spec read detects.

    Returns (ok: bool, observed: str) — observed lists every declared
    container:port so the error message names what was actually found rather
    than only what was missing.
    """
    template = dep.spec.template if dep.spec else None
    containers = (template.spec.containers or []) if template and template.spec else []
    declared = [(c.name, p.container_port) for c in containers for p in (c.ports or [])]

    ok = any(container_port == port for _, container_port in declared)
    observed = ", ".join(f"{n}:{cp}" for n, cp in declared) or "none declared"
    return ok, observed


def _rollout_complete(dep):
    """
    The same four conditions `kubectl rollout status` uses, and all four are
    needed here.

    `ready_replicas == replicas` ALONE IS NOT SUFFICIENT AND WOULD REPRODUCE THE
    EXACT BUG THIS COMMAND EXISTS TO FIX. Immediately after the Deployment patch
    the status block still describes the PREVIOUS steady state — old pods, all
    Ready, all on :80 — so that comparison is true before the rollout has
    started, the Service would be patched at once, and the outage window is back.

    observed_generation is what closes it: the controller has not looked at the
    new spec until it catches up to metadata.generation. updated_replicas proves
    the new pods exist; replicas == updated_replicas proves the OLD ones are
    gone (otherwise pods on :80 are still in the endpoint list).

    Returns (done: bool, description: str).
    """
    st = dep.status
    generation = dep.metadata.generation or 0
    observed = st.observed_generation or 0
    desired = dep.spec.replicas if dep.spec.replicas is not None else 0
    updated = st.updated_replicas or 0
    total = st.replicas or 0
    ready = st.ready_replicas or 0
    available = st.available_replicas or 0

    detail = (
        f"gen={generation} observed={observed} desired={desired} "
        f"updated={updated} total={total} ready={ready} available={available}"
    )

    if observed < generation:
        return False, f"controller has not observed the new spec yet ({detail})"
    if updated < desired:
        return False, f"{updated}/{desired} pods updated ({detail})"
    if total > updated:
        return False, f"{total - updated} old pods still running ({detail})"
    if ready < updated:
        return False, f"{ready}/{updated} updated pods Ready ({detail})"
    if available < updated:
        return False, f"{available}/{updated} updated pods Available ({detail})"
    return True, detail


class Command(BaseCommand):
    help = (
        "Wait for a tenant Deployment's rollout to finish, THEN patch its Service. "
        "Run out of the HTTP request path — see the ordering hazard in "
        "nexus-ops/SSMRV-WORKLOAD-HANDOFF.md."
    )

    def add_arguments(self, parser):
        parser.add_argument("schema_name", help="tenant schema, e.g. 'tilak'")
        parser.add_argument(
            "--timeout",
            type=float,
            default=DEFAULT_TIMEOUT_SECONDS,
            help=f"seconds to wait for the rollout (default {DEFAULT_TIMEOUT_SECONDS})",
        )
        parser.add_argument(
            "--poll-interval",
            type=float,
            default=POLL_INTERVAL_SECONDS,
            help=f"seconds between status reads (default {POLL_INTERVAL_SECONDS})",
        )

    def handle(self, *args, **options):
        schema_name = options["schema_name"].lower().strip()
        timeout = options["timeout"]
        poll_interval = options["poll_interval"]

        from tenants.models import Tenant
        _t = Tenant.objects.filter(schema_name=schema_name).first()
        if _t is None:
            raise CommandError(f"tenant {schema_name} not found in the registry; nothing was patched")
        tenant_port = _t.container_port or TENANT_CONTAINER_PORT
        namespace = f"tenant-{schema_name}"
        deployment_name = f"{schema_name}-app"
        service_name = f"{schema_name}-svc"

        lock = _acquire_lock(schema_name)
        try:
            core_v1, apps_v1, _autoscaling_v1, _networking_v1, _custom_api = get_k8s_clients()

            _log(schema_name, f"waiting for rollout of {deployment_name} in {namespace} (timeout {timeout}s)")
            deadline = time.monotonic() + timeout
            last_detail = "no status read yet"
            done = False
            guard_checked = False

            while True:
                try:
                    dep = apps_v1.read_namespaced_deployment_status(
                        name=deployment_name, namespace=namespace
                    )
                except ApiException as e:
                    if e.status == 404:
                        # Not our job to create it — this command only ever runs
                        # behind a redeploy, where the Deployment already exists.
                        raise CommandError(
                            f"deployment {deployment_name} not found in {namespace}: "
                            f"nothing was rolled out and the Service was NOT patched"
                        )
                    raise CommandError(f"reading {deployment_name} status failed: {e}")

                if not guard_checked:
                    # On the FIRST read, not after the wait: a misuse should
                    # fail in under a second rather than after a full timeout,
                    # and it costs no extra API call to check it here.
                    guard_checked = True
                    ok, observed = _serves_target_port(dep, tenant_port)
                    if not ok:
                        raise CommandError(
                            f"REFUSING to patch {service_name}: deployment {deployment_name} "
                            f"does not declare containerPort {tenant_port} "
                            f"(declared: {observed}).\n"
                            f"This command patches the SERVICE ONLY — it never patches the "
                            f"Deployment. Patching now would move targetPort to "
                            f"{tenant_port} while the pods serve something else, "
                            f"pointing every endpoint at a closed port and taking a tenant "
                            f"that is currently UP hard DOWN.\n"
                            f"Patch the Deployment first — a redeploy through the platform "
                            f"does that and spawns this command itself — then re-run:\n"
                            f"  manage.py roll_out_tenant_service {schema_name}"
                        )

                done, last_detail = _rollout_complete(dep)
                if done:
                    break
                if time.monotonic() >= deadline:
                    break
                _log(schema_name, f"not ready: {last_detail}")
                time.sleep(poll_interval)

            if not done:
                # NOT patching is the safe direction and is a deliberate choice.
                # A stuck rollout means the OLD pods are still Ready and still
                # serving on the old port; moving targetPort now would take a
                # working tenant down. Leaving it alone keeps the tenant up and
                # leaves a real error for a human.
                raise CommandError(
                    f"rollout of {deployment_name} did not complete within {timeout}s "
                    f"({last_detail}). Service {service_name} was NOT patched — the old "
                    f"pods are still serving, so the tenant is UP but its Service still "
                    f"targets the old port. Investigate with:\n"
                    f"  kubectl rollout status deploy/{deployment_name} -n {namespace}\n"
                    f"  kubectl get pods -n {namespace}\n"
                    f"then re-run: manage.py roll_out_tenant_service {schema_name}"
                )

            # Re-assert the invariant against the LAST status read, not the
            # first. Free — `dep` is already in hand — and it catches a
            # Deployment rolled back by a human or by `terraform apply` during
            # our wait, which on this box is a real event rather than a
            # theoretical one.
            ok, observed = _serves_target_port(dep, tenant_port)
            if not ok:
                raise CommandError(
                    f"REFUSING to patch {service_name}: deployment {deployment_name} "
                    f"declared containerPort {tenant_port} when this command "
                    f"started but no longer does (now: {observed}) — something changed it "
                    f"mid-rollout. The Service was NOT patched, so the tenant is unaffected. "
                    f"Find out what rolled it back before re-running."
                )

            _log(schema_name, f"rollout complete ({last_detail}) — patching {service_name}")

            # Patched exactly as the 409 branch in provision_tenant_namespace()
            # did, and for the same reasons: the python client drops None fields,
            # so the body carries only selector + ports. clusterIP is never sent
            # and never clobbered. Service ports merge on `port`, so the existing
            # port-80 entry has its targetPort updated in place rather than
            # duplicated.
            service = build_tenant_service(schema_name, port=tenant_port)
            try:
                core_v1.patch_namespaced_service(
                    name=service_name, namespace=namespace, body=service
                )
            except ApiException as e:
                if e.status == 404:
                    raise CommandError(
                        f"service {service_name} not found in {namespace} — this command "
                        f"only patches an EXISTING Service; creation is the provisioner's job"
                    )
                raise CommandError(f"patching {service_name} failed: {e}")

            _log(schema_name, f"{service_name} patched — targetPort now matches the running pods")
            self.stdout.write(self.style.SUCCESS(f"rolled out {schema_name}: service patched"))
        finally:
            _release_lock(lock)
            _log(schema_name, "lock released")

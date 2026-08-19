# B1 — The NEXUS Container Contract

**What a container must satisfy to run in a NEXUS tenant namespace, and what
happens if it does not.**

Written 2026-08-19, **from the live cluster** — every clause below was read out
of `ClusterPolicy/nexus-tenant-baseline` with
`kubectl get clusterpolicy nexus-tenant-baseline -o json`, not from a design
document. The rule names are the real ones; the rejection text is the real text
a caller receives.

`nexus-ops/test-container-contract.py` asserts that every rule in the live
policy appears in this file and vice versa. If they disagree, that test fails.
This document cannot quietly go stale.

---

## 0. In one paragraph

A tenant workload runs **unprivileged, unable to gain privilege, with no Linux
capabilities, in its own namespaces, with no access to the node's filesystem,
and with a declared ceiling on CPU and memory.** Those seven conditions are
checked by an admission webhook at the moment a pod is created. A pod that
fails any of them is **rejected** — it does not start degraded, and it does not
start and get killed later. It never exists.

---

## 1. The seven conditions

Each is enforced by the named Kyverno rule. The **Rejected because** column is
the literal message text.

### 1.1 `require-run-as-non-root`

    spec.securityContext.runAsNonRoot: true

Required at **pod level**, not per container, so it covers every container in
the pod including any added later.

> NEXUS container contract [require-run-as-non-root]: the pod must set
> spec.securityContext.runAsNonRoot=true. Required at POD level so it covers
> every container including ones added later.

**Why:** a container running as uid 0 that escapes its namespace lands on the
host as root. Everything else in this contract is weaker if this is not true.

### 1.2 `require-drop-all-capabilities`

    securityContext.capabilities.drop: ["ALL"]

on **every** container, init container and ephemeral container.

> NEXUS container contract [require-drop-all-capabilities]: every container
> must set securityContext.capabilities.drop to include ALL.

**Why:** the default capability set includes `CAP_NET_RAW` (packet spoofing on
the pod network, which is how a tenant would attack the isolation boundary) and
`CAP_CHOWN`/`CAP_SETUID`. A web server needs none of them.

### 1.3 `disallow-privilege-escalation`

    securityContext.allowPrivilegeEscalation: false

on every container, init container and ephemeral container.

> NEXUS container contract [disallow-privilege-escalation]: every container
> must set securityContext.allowPrivilegeEscalation=false.

**Why:** without it a setuid binary inside the image can regain what 1.1 and
1.2 took away. Non-root plus capability-dropping is only durable if the process
cannot climb back.

### 1.4 `disallow-privileged`

    securityContext.privileged: false   (or absent)

> NEXUS container contract [disallow-privileged]: privileged containers are
> never permitted in a tenant namespace.

**Why:** `privileged: true` voids every other rule on this list at once. This
is the exact flag NEXUS's CI gate was built around — Checkov CKV_K8S_16, the
finding that failed PR #1 on 2026-08-02.

### 1.5 `disallow-host-namespaces`

    spec.hostNetwork: false   (or absent)
    spec.hostPID:     false   (or absent)
    spec.hostIPC:     false   (or absent)

> NEXUS container contract [disallow-host-namespaces]: hostNetwork, hostPID and
> hostIPC are not permitted. A tenant sharing a host namespace can see or reach
> every other tenant on this node.

**Why:** this is the rule that protects the isolation story directly. A pod on
`hostNetwork` bypasses the NetworkPolicy entirely — the deny-by-default rules
that make cross-tenant traffic fail with `rc=7` operate on the pod network, and
a host-network pod is not on it. `hostPID` exposes every process on the node.

### 1.6 `disallow-host-path`

    no volume may have a `hostPath` source

> NEXUS container contract [disallow-host-path]: hostPath volumes are not
> permitted. Tenant workloads are stateless — use emptyDir or a ConfigMap. A
> hostPath mount reaches the node's filesystem and every other tenant's data
> on it.

**Why:** a `hostPath` of `/` is a complete bypass of every other control here.
Permitted volume types in practice: `configMap`, `emptyDir`, `secret`,
`projected`, `downwardAPI`.

### 1.7 `require-resource-limits`

    resources.limits.cpu     must be set
    resources.limits.memory  must be set

on every container and init container.

> NEXUS container contract [require-resource-limits]: every container must
> declare resources.limits.cpu and resources.limits.memory. Without them one
> tenant can starve the node and every other tenant.

**Why:** this is a **multi-tenancy** control, not a hardening one. NEXUS runs
every tenant on one 4-core node. An unbounded container is a denial of service
against every other tenant on the box.

Partly redundant with the per-namespace `ResourceQuota`, which already refuses
a pod declaring no limits. Kept because the quota's rejection says "exceeded
quota" while this names the missing field, and because the quota can be changed
independently of this contract.

### 1.8 `require-digest-pinned-image`

    image  must match  *@sha256:*

on every container, init container and ephemeral container.

> NEXUS container contract [require-digest-pinned-image]: every container image
> in a tenant namespace must be pinned by digest (name@sha256:...), not by a
> floating tag. A tag can resolve to different bytes than the ones the image
> scan gate examined, which would make the scan verdict describe an image that
> is not the one running. Tenant images are pinned automatically by the
> provisioner after scanning — see backend/tenants/image_scan.py.

**Why: this rule is the other half of B3, and it deliberately does no scanning.**
The vulnerability scan lives in `backend/tenants/image_scan.py` and runs
synchronously in the Django provisioner, before the Deployment exists. It cannot
live at admission:

* **Kyverno has no scanner.** Its rule types are `validate / mutate / generate /
  verifyImages / context / imageExtractors`, and `verifyImages` checks
  Cosign/Notary *signatures and attestations*, not vulnerabilities. Gating on
  CVEs here would need a signed scan attestation, which an arbitrary
  tenant-supplied public image will never carry.
* **The time budget is off by an order of magnitude.** Measured on this node
  2026-08-19: **60.5 s cold** (1.3 GB DB download), **12.6 s** warm-DB but new
  image, **4.1–4.7 s** fully warm. The webhook timeout is **10 s**; Kubernetes
  caps it at **30 s**.
* **Admission fires far more often than deploys.** Every HPA scale-up,
  ReplicaSet replacement, eviction and reboot re-admits pods. A scan here would
  gate pod *recovery* on a 1.3 GB network fetch, on a laptop that is power-keyed
  off daily and that has a measured window at every boot where Kyverno is not
  even up (§5.2).

So the split is **expensive check at the door, cheap invariant at admission**.
This rule costs a string comparison and guarantees the one property that makes
the scan mean anything: *what runs is what was scanned*. Without it a floating
tag could resolve to different bytes between the scan and the pull, and the
stored verdict would describe an image that is not the one running.

**Honest limit: digest-pinned is not the same as scanned.** This proves the
image is immutable, not that this platform ever looked at it — someone with
`kubectl` can pin a digest the gate never saw. Closing that needs a
scanned-digest allowlist ConfigMap read via Kyverno `context`, deliberately out
of scope: it adds a GC and lifecycle burden, and on a single node anyone with
`kubectl` can disable Kyverno outright anyway. The threat model this addresses
is the tenant arriving through the API.

**What this rule broke, and how it was fixed rather than exempted.** Two
platform paths create pods *inside* tenant namespaces and both used floating
tags:

| path | image | fixed to |
|---|---|---|
| `backend/infra/views.py` surge load generator | `busybox:1.36` | `busybox@sha256:73aaf090…` |
| `nexus-ops/probe-isolation.sh` probe pod | `curlimages/curl` | `curlimages/curl@sha256:7c12af72…` |

Neither was exempted, for the reason already recorded against the surge Job: an
exemption is a permanent hole in the namespace the contract exists to protect,
and it would mean the isolation probe ran under different rules than the
workload it probes. Both digests were resolved *and scanned* on 2026-08-19 —
busybox 0 CRITICAL / 0 HIGH, curl 0 CRITICAL / 1 fixable HIGH (which does not
block; see the calibration in `image_scan.py`).

The surge path is the more dangerous of the two, and in exactly the way its own
comment already warned about: the **Job** object would have applied cleanly
while every **pod** it created was refused, so `/api/infra/surge` would have
reported a surge that generated nothing.

---

## 2. What a compliant pod looks like

Minimum viable, and this exact spec was admitted during rollout verification:

```yaml
apiVersion: v1
kind: Pod
metadata: {name: example, namespace: tenant-<schema>}
spec:
  securityContext:                       # 1.1
    runAsNonRoot: true
    runAsUser: 65534
  containers:
    - name: app
      image: <your image>
      securityContext:
        allowPrivilegeEscalation: false  # 1.3
        capabilities: {drop: ["ALL"]}    # 1.2
      resources:                         # 1.7
        requests: {cpu: 10m, memory: 16Mi}
        limits:   {cpu: 50m, memory: 32Mi}
```

`requests` are not required by this contract but **are** required by the
namespace's ResourceQuota, so declare both.

**Your image must listen on port 8080**, not 80. That is not part of this
contract — it is the platform's Service `targetPort`, enforced by nothing and
failing as an unreachable site rather than a rejected pod. A container that
cannot bind a privileged port is the reason 8080 was chosen.

---

## 3. Scope — where the contract applies, and where it does not

**Applies to:** namespaces matching `tenant-*` and carrying the label
`nexus-tenant`, which the Django provisioner stamps at namespace creation
(`k8s_provisioner.py:501`).

**Does NOT apply to:** `kube-system`, `monitoring`, `cert-manager`,
`kube-public`, `kube-node-lease`, `default`, `kyverno`, or the host.

That exclusion is a measurement, not an oversight. Audited 2026-08-19:

| namespace group | pods | verdict |
|---|---|---|
| `tenant-*` | 10/10 | satisfy all seven rules |
| `kube-system`, `monitoring`, `cert-manager` | 14/14 | violate at least one |

`node-exporter` requires `hostNetwork` + `hostPID` + `hostPath` and could not
function without them. `svclb-traefik`, which fronts every tenant site, runs as
root with privilege escalation. `coredns` runs as root. A cluster-wide version
of this contract would break nothing on the day it was applied — running pods
are not re-admitted — and would take the platform down on the **next reboot**,
with the cause a file applied the day before.

**The host is out of scope by construction.** `nexus-backend` and
`nexus-frontend` are systemd units, and Postgres and Redis are Docker
containers under Docker's own containerd. None are pods; no admission webhook
can reach them under any configuration.

---

## 4. What this contract does NOT do

Stated explicitly, because a security document that lists only what it enforces
invites the reader to assume the rest.

- **No registry allowlist.** A tenant image may come from any registry.
- **No digest requirement.** A floating tag such as `:latest` is accepted, so
  two deploys of "the same" tenant can run different code. The platform default
  image *is* digest-pinned; a tenant-supplied one need not be.
- **No signature or provenance verification.** Nothing checks who built the
  image.
- **No vulnerability scanning.** A knowingly-CVE-ridden image is admitted.
- **No read-only root filesystem requirement.** NEXUS's own tenant pods seal
  their rootfs, but the contract does not require it of a tenant-supplied image.
- **No seccomp requirement.** NEXUS's own pods set `RuntimeDefault`; the
  contract does not demand it.
- **No egress restriction.** The NetworkPolicy is `policyTypes: [Ingress]`, so
  a tenant pod may make outbound connections.

Items 1-4 are the natural next layer and would be an image-policy change, not
an edit to this one.

---

## 5. Failure modes — how this control itself can fail

The contract is only as good as the webhook enforcing it.

### 5.1 Kyverno crashes → enforcement HOLDS (fail-closed)

`failurePolicy: Fail`. If the API server cannot reach Kyverno, pod creation in
a tenant namespace is **rejected**. Tenant pods are delayed, not stranded —
ReplicaSet controllers retry indefinitely, so it self-heals when Kyverno
returns. Nothing outside `tenant-*` is affected, proven below.

### 5.2 Kyverno shuts down GRACEFULLY → enforcement STOPS SILENTLY

**This is the important one and it was found by testing, not by reading docs.**

Kyverno *deregisters* `kyverno-resource-validating-webhook-cfg` when the
admission controller exits cleanly, and recreates it on startup
(`autoUpdateWebhooks.enabled: true`, the chart default). With the webhook
absent there is nothing to fail closed against, so **pods are admitted
unchecked and nothing announces it.**

Measured 2026-08-19 by scaling the admission controller to 0:

| | result |
|---|---|
| webhook config after graceful shutdown | **deleted** |
| pod creation in `tenant-tilak` | **admitted, unchecked** |
| webhook after restart | recreated, `failurePolicy=Fail`, correct selector |
| enforcement after restart | violation rejected again |

So `failurePolicy: Fail` protects against **abrupt** failure (crash, OOM,
partition — the webhook config survives) and **not** against orderly shutdown
(`helm uninstall`, `kubectl scale --replicas=0`, node shutdown).

**Practical consequence: there is a window at every boot** — this node is
power-keyed off roughly daily — between the API server accepting pods and
Kyverno registering its webhook, during which a pod created in a tenant
namespace is admitted unchecked.

**The window has NOT been measured yet, and this section will not carry a
number until it has.** `nexus-ops/kyverno-boot-window-results.md` is the ledger,
**currently n = 0**. It fixes the methodology in advance: minimum three boots
before any figure lands here, report the range and the max rather than the mean,
and treat a single sample as provisional. The rules were written before any data
existed, so a convenient first result cannot become "the number".

> **⚠ CORRECTION 2026-08-19 — the deregistration above does NOT reproduce on a
> real reboot, and the first measurement attempt was lost to a broken method.**
> The node rebooted at 20:03:59, the first Kyverno-era reboot. Two things came
> out of it and neither is a window figure:
>
> 1. **The webhook object SURVIVED the reboot.** Its `creationTimestamp` is
>    still `2026-08-19T15:19:11Z`, from the previous boot, while `generation` is
>    4 and its `managedFields` time is `20:06:57Z` on this boot. Kyverno
>    **patched** the existing object rather than deleting and recreating it. So
>    the table above — measured by `kubectl scale --replicas=0`, and correct for
>    that scenario — does **not** describe what a power-key shutdown does. A
>    surviving webhook config with `failurePolicy: Fail` and its rules intact
>    would fail *closed* during the boot gap, not admit unchecked. **That is a
>    materially different exposure and it is now an open question, not a
>    finding.** The probe distinguishes the two cases explicitly; do not assume
>    either until n ≥ 3 says so.
> 2. **The measurement itself was not taken**, because the script computed
>    `webhook.creationTimestamp − api_ready`, and that quantity is frozen at
>    first install forever. It would have produced a negative number and exited
>    1 rather than publishing a false one, but it could never have produced a
>    right one. Recorded as a methodology failure in the ledger, **not** as a
>    data point.

`nexus-ops/measure-kyverno-boot-window.sh` was rewritten to a **direct
behavioural probe**: from boot it applies
`nexus-ops/kyverno-violation-control.yaml` every second, timestamping and
classifying each attempt, and the window is the gap between api-ready and the
first attempt Kyverno actually rejects — bracketed by the last attempt that was
not enforced. It uses server-side dry run by default (the webhook declares
`sideEffects=NoneOnDryRun`, so it is invoked exactly as on a real create) so the
probe cannot itself create a privileged pod during the very window in which
nothing is policing one.

Each attempt lands in one of five states, not two: **ENFORCED**, **UNCHECKED**
(admitted — the exposure, caught in the act), **FAIL_CLOSED** (webhook
registered but unreachable: nothing admitted, nothing evaluated either),
**BLOCKED_OTHER** (the namespace ResourceQuota also rejects this pod, and a
probe scoring "rejected" as "enforced" would report protection that is not
there), and **API_DOWN**. It **refuses** rather than reporting when the
measurement would be invalid — exit 2 if Kyverno post-dates the boot *or if the
probe started after the window had already closed*, exit 3 if enforcement never
returns, exit 1 if an endpoint cannot be established.

**It must be started at boot, not by hand.** Enforcement returned ~33s after
api-ready on the 20:03:59 boot; a human power-keying the laptop on and opening a
terminal is minutes late and the script will correctly refuse every time (it
did, at +1074s, on 2026-08-19). `nexus-ops/nexus-kyverno-boot-window.service`
is the one-shot unit that starts it early enough; installing it needs sudo and
is the outstanding human step. Branch coverage:
`nexus-ops/test-boot-window-measure.sh`, **77 checks**, with four targeted
mutants of the script confirmed to break it (and 57 failures against the
withdrawn `creationTimestamp` version) — so it is known able to fail.

**The exposure is narrower than "a window exists" suggests, and this part IS
measured.** Admission happens only on CREATE, and a reboot does not re-create
pod objects — the kubelet restarts containers inside pods that already exist in
the datastore. Verified 2026-08-19: every one of the ten tenant pods predated
the running boot, `tilak`'s by fourteen days and several reboots. So **the
existing fleet is never re-admitted and is not exposed by this window at all.**
What is exposed is anything genuinely created during it: a UI-provisioned
tenant, a ReplicaSet replacing a lost pod, an HPA scale-up, a surge Job. The
measurement script counts exactly those and names them, and reports zero as
"nothing was created then" rather than as "the gap is harmless".

**Not mitigated.** `autoUpdateWebhooks: false` would make the webhook
persistent and close the gap, at the cost of tenant pods being unable to start
at all whenever Kyverno is down — including permanently, if Kyverno ever fails
to start. That trade has not been taken and should be a deliberate decision.

### 5.3 Verifying the control is actually live

Never infer enforcement from the policy object existing — that is the same
mistake as reading `kubectl get netpol` and concluding isolation works, which
this project has already made once. Check the webhook, then prove it:

    kubectl get validatingwebhookconfiguration kyverno-resource-validating-webhook-cfg \
      -o jsonpath='{.webhooks[0].failurePolicy}{"\n"}'      # want: Fail

    kubectl apply -f nexus-ops/kyverno-violation-control.yaml   # want: REJECTED

A control that has only ever been seen passing proves nothing. The second
command must fail; if it succeeds, enforcement is off.

---

## 6. Verification performed at rollout (2026-08-19)

| check | result |
|---|---|
| Audit-phase background scan | **105 pass, 0 fail** over 10 Pods + 5 Deployments |
| deliberate violation in `tenant-tilak` | **REJECTED**, 7/7 rules named the failing path |
| compliant pod in `tenant-tilak` | **ADMITTED** |
| same violation shape in `default` | **ADMITTED** — correctly out of scope |
| Kyverno down: `default`/`monitoring`/`kube-system`/`cert-manager` | pod creation **still worked** |
| Kyverno down: tenant sites | 200 — running pods unaffected |
| Kyverno down: `nexus-backend` | `active`, API 200 — not a pod, unreachable by webhooks |
| isolation probe under Enforce | **ENFORCED**, 4/4 `rc=7`, control 200 |
| all five tenants after rollout | 200, 2/2 pods each |

---

## 7. Consequences for platform tooling

Anything that creates a pod **inside a tenant namespace** is bound by this
contract. Two NEXUS tools were not compliant and were fixed rather than
exempted, because an exemption is a permanent hole in the namespace the
contract exists to protect:

- **`nexus-ops/probe-isolation.sh`** — the settled-pod isolation probe. This is
  the only signal that can detect the 2026-08-04 inert-NetworkPolicy failure,
  so breaking it would have been the most expensive possible casualty.
- **`/api/infra/surge`** — the busybox load generator behind the surge demo.

Both now declare `runAsNonRoot`, `drop: ["ALL"]` and
`allowPrivilegeEscalation: false`.

**If you add tooling that creates pods in a tenant namespace, it must satisfy
this contract.** There is no exemption mechanism configured — Kyverno's
`PolicyException` feature is disabled in this install.

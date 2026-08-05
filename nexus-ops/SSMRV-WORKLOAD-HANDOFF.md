# SSMRV WORKLOAD HANDOFF — Terraform → Django

**Goal (Option C in the convergence discussion, decided 2026-08-04):** Django owns the
WORKLOAD for all eight tenants including ssmrv — Deployment, Service, HPA, Ingress,
Certificate. Terraform owns ISOLATION only — NetworkPolicy and ResourceQuota (and,
later, the namespace) — for all eight.

After this migration, `ssmrv` sits in `var.isolation_only_tenants` alongside the other
seven, and `var.tenants` is empty.

**Pod-spec decision: OPTION A — harden Django's provisioner UP to ssmrv's spec.**
Rejected: option B, letting ssmrv fall to Django's current weaker spec. B was a real
security regression (loses non-root, read-only rootfs, cap-drop, digest pin) on the one
tenant that passes the CI gate today, and it would have happened as a *side effect* of a
state migration rather than as a decision. A converges upward: the other seven tenants
inherit the hardening at their next redeploy.

**STATUS: steps 0, 1 and 2 DONE. The workload has NOT been handed over yet** — Terraform
still owns all five ssmrv workload resources. Step 2 aligned the live container name so
that when the handover happens, Django's patch is inert; it did not move ownership.

**NEXT: Step 3 (re-point the CI security gate).** It is a PREREQUISITE for step 4, not a
follow-up — see finding 2.

**DO NOT restart nexus-backend yet.** The hardened provisioner is committed but not
loaded. Step 2 disarmed the ssmrv wedge; the OTHER SEVEN tenants are still armed for the
ordering hazard below, and a restart makes an ordinary UI redeploy of any of them take
that tenant down for several seconds.

---

## THIS IS NOT A STATE-ONLY OPERATION

Five findings, all measured on 2026-08-04 before any change. Each one changes the shape
of the migration. Do not re-derive these.

### 1. Django cannot rebuild ssmrv's workload — it builds a weaker, structurally incompatible one

| | Terraform (live ssmrv) | Django provisioner (today) |
|---|---|---|
| container name | `app` | `ssmrv-app` |
| image | `nginx-unprivileged@sha256:a718212f…` | `nginx:alpine`, unpinned |
| container port | 8080 | 80 |
| pod securityContext | runAsNonRoot, uid 101, fsGroup 101 | **none** |
| container securityContext | readOnlyRootFS, drop ALL, no-escalation | **none** |
| tmpfs volumes | `/tmp`, `/var/cache/nginx` (16Mi each) | none |
| memory limit | 256Mi | 128Mi |

**The container-name mismatch is the live trap.** `serializers.py:79` →
`provision_tenant_namespace()` → `apps_v1.patch_namespaced_deployment`
(`k8s_provisioner.py:260`) is a **strategic-merge patch, and `containers` merges on
`name`**. Patching a container called `ssmrv-app` into a Deployment whose container is
called `app` does not replace it — it **adds a second container**, which inherits the
pod-level `runAsUser: 101` and CrashLoopBackOffs.

That is exactly the 2026-07-30..08-02 wedge, and it fires on the first redeploy after a
naive handoff. Step 2 exists to defuse it.

### 2. The CI security gate breaks — both ways. MEASURED, not predicted.

Baseline reproduces the documented Phase 6 number exactly:

    docker run --rm -v "$PWD:/src" -w /src ghcr.io/bridgecrewio/checkov:3.3.8 \
      -d terraform/ --framework terraform --quiet --compact
    -> Passed checks: 30, Failed checks: 0

Two variants, each run against a throwaway copy of `terraform/`:

| variant | result |
|---|---|
| ssmrv moved to `isolation_only_tenants`, sections 4-8 **left in main.tf** | **28 passed / 2 FAILED** — CKV_K8S_14, CKV_K8S_43 |
| sections 4-8 **deleted from main.tf** | **no checks at all**, exit 0 |

The first is the trap `terraform.tfvars` already documents: with an empty `for_each`,
Checkov cannot resolve `each.value.image`, sees a blank image, and fails the digest
checks. **CI goes red and blocks merge.**

The second is worse and quieter. It is not "28 passed" — Checkov emits **no results
section whatsoever**. The five surviving resources (namespace, 2 quotas, 2 netpols)
attract zero Kubernetes policies. The gate that was proven with a real red→green cycle
would pass over **nothing**, forever, and nothing would say so.

**That is hard rule #2 in its purest form, and it is why Step 3 is a PREREQUISITE and
not a follow-up.** The security gate must follow the workload to Django, or this
migration silently retires Phase 6's headline result.

### 3. An empty `var.tenants` plans to DESTROY `tenant-ssmrv`

`kubernetes_namespace.tenant` (`main.tf:26`) is `for_each = var.tenants`. Emptying that
map removes the namespace resource from config, and namespace deletion **cascades to the
entire tenant**. This must be handled explicitly in the same change — never discovered
at apply time. See Step 4.

### 4. The certificate is a ONE-WAY DOOR

`kubernetes_manifest.tenant_certificate` (`main.tf:388`) **cannot be `terraform
import`ed** — a known blocker from the convergence scoping. Once forgotten, it cannot be
put back into state while the live object exists.

Rollback is therefore **not symmetric**. Reversing after Step 4 means deleting the live
`ssmrv-tls` Certificate and letting Terraform recreate it. Blast radius is small — that
cert covers only `ssmrv.nexus.local`; the public `ssmrv.orcanexus.online` host is
Cloudflare-terminated and needs no in-cluster cert — but it is a live delete and it must
be a decision, not a surprise.

### 5. Hardening the provisioner NAIVELY breaks the other seven tenants

If the provisioner starts emitting `containerPort: 8080`, the other seven tenants'
Services still target port 80 — and `create_namespaced_service` is a **409 no-op**
(`k8s_provisioner.py:277`), so Django will never fix them. Each of the seven would break
at its **next redeploy**, not at deploy time, which is the hardest kind of breakage to
attribute. Step 1 must make the Service call patch on 409.

### Two things that came out CLEAN

- **IngressClass:** `traefik` is the cluster's default IngressClass
  (`is-default-class: true`), so Django's class-less Ingress is mutated to `traefik` by
  admission. Verified on all four sampled tenants. No gap.
- **Drift detector needs no change:** `drift.py:208` harvests `index_key` across every
  `kubernetes_*` resource, so ssmrv stays visible to Signal 1 through its netpol/quota.
- `nexus-tenant` (the Django namespace label) is decorative — nothing reads it
  (`grep` across .py/.js/.jsx/.tf/.sh/.yaml). Dropping it later is safe.

---

## STEP 0 — Backups and baseline (NO CHANGES)

Establishes the evidence a later diff is judged against. Everything here is read-only
except the `cp`s.

```bash
cd /home/orcab/nexus/terraform
cp nexus.tfstate    nexus.tfstate.bak-$(date +%Y%m%d-%H%M%S)-prehandoff
cp main.tf          main.tf.bak-$(date +%Y%m%d-%H%M%S)
cp terraform.tfvars terraform.tfvars.bak-$(date +%Y%m%d-%H%M%S)

# Live baseline of every object about to change hands
B=/home/orcab/nexus/nexus-ops/ssmrv-handoff-baseline
kubectl get deploy ssmrv-app  -n tenant-ssmrv -o yaml > $B/deploy.yaml
kubectl get svc    ssmrv-svc  -n tenant-ssmrv -o yaml > $B/svc.yaml
# …hpa, ingress, certificate, netpol, quota, namespace

terraform state list            > $B/tfstate-list.txt
terraform plan -detailed-exitcode      # MUST be exit 0 before starting
```

**Baselines are committed to the repo on purpose.** `/tmp` is wrong here: this node is a
laptop that is power-keyed off most days, so `/tmp` does not survive the migration
window. The repo is pushed to GitHub, which makes the baseline off-box too.

**Do not start from a dirty plan.** A non-zero `-detailed-exitcode` here means there is
pre-existing drift, and you will not be able to attribute any later diff to this
migration. Reconcile first.

Also run a fresh off-box backup — `nexus.tfstate` is in the 4-file backup set, and it is
the file this migration edits:

    sudo systemctl start nexus-backup.service

### Step 0 RESULT — executed 2026-08-04 19:54, CLEAN

Backups, all three verified **byte-identical to source** with `cmp` (a backup nobody
compared is not a backup):

    terraform/nexus.tfstate.bak-20260804-195447-prehandoff   85007 B, 11 resources, serial 52
    terraform/main.tf.bak-20260804-195447                    19260 B
    terraform/terraform.tfvars.bak-20260804-195447            6508 B

The state backup was additionally asserted to parse as JSON and hold **>0 resources** —
a truncated state file restores as confidently as a good one.

Baseline artefacts in `nexus-ops/ssmrv-handoff-baseline/`:

| file | contents |
|---|---|
| `deploy.yaml` … `configmap-site.yaml` | 9 live manifests, 412 lines total |
| `tfstate-list.txt` | 23 addresses — 7 ssmrv workload + 1 data source + 15 isolation |
| `tenant-http-baseline.txt` | **8/8 tenants HTTP 200** through Traefik |
| `plan-baseline.txt` | `terraform plan -detailed-exitcode` → **exit 0, "No changes"** |
| `checkov-baseline.txt` | **30 passed / 0 failed** — the number Step 3 must preserve |

`managedFields` is absent from all nine manifests (kubectl omits it by default since
1.21), which is what keeps the Step 5 diff readable.

**Gate satisfied: the plan is CLEAN at exit 0**, so any diff from here is attributable to
this migration.

**OUTSTANDING — needs a human, sudo cannot authenticate from the agent shell:**

    sudo systemctl start nexus-backup.service
    journalctl -u nexus-backup.service -n 20 --no-pager   # want: off-box OK: 4 files … on gdrive2

The three `.bak` files above all live on the same laptop disk as the originals. Until
that runs, this migration's rollback material has **no off-box copy**.

---

## STEP 1 — Harden the provisioner (code only, no cluster change)

Make `k8s_provisioner.py`'s Deployment byte-equivalent to `main.tf` section 4:
digest-pinned `nginx-unprivileged`, `containerPort: 8080`, pod + container
securityContext, both memory-backed emptyDirs, memory limit **256Mi** (matching
`QUOTA_MEM_LIMIT_PER_POD_MI`, so the quota arithmetic stays coherent — see the constants
block at the top of that file).

Three things that MUST land in the same edit:

1. **Container name: adopt `f"{schema_name}-app"`** as the target, and align ssmrv to it
   in Step 2. Do **NOT** switch the provisioner to `app` — that is finding 1 inverted,
   and it would add a second container to all seven Django tenants on redeploy.
2. **Service must PATCH on 409**, not no-op, or the port move to 8080 strands the seven
   (finding 5).
3. **Roll out deliberately.** These take effect per-tenant at next redeploy. Rehearse on
   a throwaway tenant, per the `hosttest` / `coldtest` precedent.

Verify with no cluster contact: render the provisioner's Deployment body to YAML and
diff it against `ssmrv-handoff-baseline/deploy.yaml`.

### Step 1 RESULT — executed 2026-08-04 20:06, 46/46

Backup: `backend/tenants/k8s_provisioner.py.bak-20260804-200453`.

`build_tenant_deployment()` and `build_tenant_service()` were extracted as PURE
functions — they construct and return the object and talk to nothing. That is what
makes the emitted spec verifiable without a cluster; `provision_tenant_namespace()`
now calls them and is otherwise unchanged.

Changes:

| | before | after |
|---|---|---|
| image | `nginx:alpine` | `TENANT_IMAGE` — digest-pinned nginx-unprivileged |
| imagePullPolicy | unset | `Always` |
| container port | 80 | `TENANT_CONTAINER_PORT` = 8080, named `http` |
| pod securityContext | none | runAsNonRoot, uid 101, fsGroup 101 |
| container securityContext | none | no-escalation, read-only rootfs, non-root, drop ALL |
| volumes | site | site + tmp + nginx-cache (emptyDir, Memory, 16Mi) |
| memory limit | 128Mi | 256Mi |
| Service targetPort | 80 | 8080 |
| Service on 409 | **silent no-op** | **PATCH** |

**`POD_MEM_LIMIT_MI` 128Mi → 256Mi is a real consequence, not a tidy-up.** It matches
ssmrv's live spec, which is what makes the patch inert, but it ends the 2x headroom the
constant used to carry: at HPA max the quota's `limits.memory` is now consumed EXACTLY
(10 x 256Mi = 2560Mi). That is the same shape already documented for demo2's
requests.cpu/requests.memory, and it is what ssmrv has run with all along. The `pods`
ceiling (max + 5) still binds first in practice. Recorded in the constants block.

Verification — `nexus-ops/test-provisioner-spec.py`, **46/46**, no cluster contact:

    backend/venv/bin/python nexus-ops/test-provisioner-spec.py

It compares the emitted spec field-by-field against the committed baseline, asserts the
hardening in its own right, checks the quota arithmetic still admits the pods it sizes,
and carries controls proving the comparison can fail.

**Two test-design traps worth keeping, both hit on the first run (33/41):**

1. **Equality is the WRONG assertion.** The baseline is a POST-admission object and the
   emitted spec is PRE-admission, so the API server's defaults — `scheme: HTTP`,
   `successThreshold: 1`, `timeoutSeconds: 1`, `defaultMode: 420`, `optional: false`,
   `mountPropagation: None`, `privileged: false` — all read as differences. They are
   not. A strategic-merge patch only writes the fields it CARRIES, so a field the
   provisioner omits is left untouched. The correct assertion is **emitted ⊆ live**,
   which is what `check_inert()` does.
2. **Kubernetes NORMALISES quantities.** The quota Terraform created as `2000m` is
   stored and read back as `2`. Comparing the strings reports a difference that does not
   exist — hence `check_quantity()`.
   
   Both would have produced a test that cries wolf on every run, and a check everyone
   learns to ignore is worse than no check.

Because the subset matcher is laxer than equality, it is itself controlled: five checks
prove it REJECTS a changed value, a missing key and a shorter list, ACCEPTS live-only
defaults, and rejects an unhardened container outright.

**Nothing running changed, verified rather than assumed:**

    manage.py check                      -> 0 issues
    live ssmrv Deployment vs baseline    -> byte-identical (no cluster change)
    k8s_provisioner.py mtime  20:06:03   >  nexus-backend start 16:54:39

**The running backend still holds the OLD provisioner**, and that is a safety property
here, not an oversight — this code cannot take effect by accident. It goes live only
when a human runs `sudo systemctl restart nexus-backend`, which should happen as part of
Step 5, NOT now. Restarting it before Step 2 renames the live container would arm
exactly the second-container wedge finding 1 describes.

## STEP 2 — Align the live Deployment WHILE TERRAFORM STILL OWNS IT

The key to a clean handoff. Change `main.tf:185` from `name = "app"` to
`name = "${each.key}-app"` and apply from a saved plan (hard rule #3):

```bash
terraform plan -out=align.tfplan
terraform show -json align.tfplan | <leaf-by-leaf walk>   # the helpinghearts review method
terraform apply align.tfplan && rm align.tfplan
kubectl rollout status deploy/ssmrv-app -n tenant-ssmrv
```

Terraform performs the last mutation, reviewably, and hands Django an object its patch
is **structurally inert** against. Rolling update at 2 replicas (maxSurge 1,
maxUnavailable 0) — zero downtime.

**Review the plan as JSON, not as prose.** `terraform plan`'s human-readable output hides
blocks behind `# (N unchanged … hidden)`. That is what let the helpinghearts drift sit
open for a session.

### Step 2 RESULT — applied 2026-08-04 20:17, CLEAN

Backup: `terraform/main.tf.bak-20260804-201645-prealign`.

Pre-flight established the blast radius before editing: of the five `app` occurrences in
main.tf, **only line 185 is a container name**. Lines 157, 164 and 325 are the `app`
LABEL — what the Service selector and the deployment selector key on — and were
untouched, which is why the Service kept routing throughout. The HPA targets the
Deployment by name, also unchanged.

**Plan reviewed leaf-by-leaf from `terraform show -json`, and it was exactly one leaf:**

    kubernetes_deployment.tenant_app["ssmrv"]
      actions:       ['update']      <- in place, not replace
      replace_paths: []              <- nothing forces recreation
      .spec[0].template[0].spec[0].container[0].name
          'app'  ->  'ssmrv-app'

    TOTAL CHANGED LEAVES: 1     deletes: 0   creates: 0   replace_paths set: 0

Cleaner than the helpinghearts relabel, which had 7 leaves and one of them inside `spec`
rather than `metadata`. **The prose summary had hidden 26 blocks behind
`# (N unchanged … hidden)`** — the JSON walk is what makes "one leaf" a fact instead of
a hope.

Applied from the saved plan per hard rule #3. A second invocation was correctly refused
with `Error: Saved plan is stale` rather than double-applying; the plan file was then
deleted.

Verified after (all seven):

    kubectl rollout status deploy/ssmrv-app   -> successfully rolled out
    pods                                      -> 2/2, ONE container each, named
                                                 ssmrv-app, 0 restarts
    replicasets                               -> new RS 2/2, all FOUR old RSs at 0
    8/8 tenants through Traefik               -> 200
    ssmrv content                             -> "<h1>Welcome to SSMRV</h1>…" (its own
                                                 page, not stock nginx)
    terraform plan -detailed-exitcode         -> 0, "No changes"
    manage.py check_drift                     -> signal1 CLEAN, signal2 CLEAN, exit 0

**Independent confirmation the apply did only what the plan said:** the refreshed live
Deployment differs from the Step 0 baseline by **exactly one line of pod spec**
(`name: app` → `name: ssmrv-app`). Nothing else in the pod spec moved.

**`ssmrv-handoff-baseline/deploy.yaml` was REFRESHED to the post-step-2 object.** Its
purpose is "the object Django's patch must be inert against", and that object changed —
a stale baseline would make the step-5 diff meaningless. The Step 0 version is preserved
in git at commit 7640149; it was never the thing being protected, the *comparison* was.

`test-provisioner-spec.py` went **46 → 49** and its step-2 section INVERTED: it used to
assert the gap existed (`live container is still named 'app'`), it now asserts the gap is
closed and the names match. That assertion is the regression guard — **if either name
drifts again the wedge returns SILENTLY**: the patch succeeds, the Deployment stays
valid, and only the second container crashes.

Two checks were added that state the whole claim in one line instead of asking a reader
to add up 17 field comparisons:

    whole container is a subset of live   -> PASS
    whole pod spec is a subset of live    -> PASS

That is what "Django's patch is inert" means, asserted directly.

## STEP 3 — Re-point the security gate (BEFORE the handoff)

Add a CI step that renders the provisioner's Deployment to YAML and scans it with
`checkov --framework kubernetes`. The gate then follows the workload instead of
evaporating with it.

**Prove it the way Phase 6 was proven: a deliberate RED run first.** Strip the
securityContext, confirm the build fails, restore it, confirm green. A gate that has
only ever been seen passing has not been tested.

Without this step, Step 4 is the change that silently retires the CI security gate.

## STEP 4 — The state handoff (mutates NOTHING in the cluster)

Delete sections 4-8 from `main.tf` (Deployment, Service, HPA, Certificate, Ingress, and
the `tenant_site` data source), then declare the forgetting explicitly:

```hcl
removed {
  from = kubernetes_deployment.tenant_app
  lifecycle { destroy = false }     # FORGET, not delete. Omitting this destroys ssmrv.
}
# …same for tenant_svc, tenant_hpa, tenant_ingress, tenant_certificate,
#   and kubernetes_namespace.tenant  (see the namespace note below)

moved {
  from = kubernetes_resource_quota.tenant["ssmrv"]
  to   = kubernetes_resource_quota.tenant_isolation_only["ssmrv"]
}
moved {
  from = kubernetes_network_policy.tenant_isolation["ssmrv"]
  to   = kubernetes_network_policy.tenant_isolation_only["ssmrv"]
}
```

Then move ssmrv's block from `tenants` to `isolation_only_tenants` in `terraform.tfvars`
(`display_name` + `max_replicas = 10`).

**Use `removed`/`moved` blocks, not `terraform state rm`/`mv`.** They are declarative,
visible in the plan, reviewable in a PR, and CI can scan them. Terraform is v1.15.8, so
both are available.

**PREDICTED PLAN — verify, do not assume: `0 to add, 1 to change, 0 to destroy`.**
The one change is the NetworkPolicy's intra-namespace selector moving from
`nexus.io/tenant` (section 3) to `kubernetes.io/metadata.name` (section 9). The quota
should show **no change** — sections 2 and 9 compute identical values at
`max_replicas = 10`. **Anything else in that plan means STOP and re-read.**

That netpol edit is a live write to an isolation control, so re-run both probes with the
**settled-pod method**, including the own-service control call. A bad podSelector
strangles the tenant's own pod-to-pod traffic while the site still serves 200 through
Traefik — a failure that looks perfectly healthy from outside.

**On the namespace:** forget it here too, so ssmrv is exactly uniform with the other
seven. Add namespace management for all eight later, as its own change with eight
imports. The alternative — a `moved` block into a new
`kubernetes_namespace.tenant_isolation_only` now — forces importing the other seven in
the same commit (or Terraform tries to create namespaces that already exist) and
rewrites labels on seven live namespaces. Doable, but it is a second concern riding
along on this one.

## STEP 5 — Prove Django can actually own it

State forgetting is not ownership. Redeploy ssmrv through the Django path
(`POST /api/tenants/` with `subdomain=ssmrv` — the existing-tenant branch at
`serializers.py:39`) and confirm the patch is a genuine no-op on structure:

```bash
kubectl get deploy ssmrv-app -n tenant-ssmrv -o yaml > /tmp/deploy-after.yaml
diff nexus-ops/ssmrv-handoff-baseline/deploy.yaml /tmp/deploy-after.yaml
    # expect: site-hash annotation + rollout metadata ONLY
kubectl get pod -n tenant-ssmrv          # expect 2/2, ONE container each
curl -s -o /dev/null -w '%{http_code}\n' \
  -H "Host: ssmrv.orcanexus.online" http://10.43.240.242/
```

The `nexus/site-hash` annotation **will** change — Django hashes `site_html`, Terraform
hashed the ConfigMap JSON — so pods roll once. Content is unaffected: verified
2026-08-04 that `md5(ssmrv-site ConfigMap) == md5(Tenant.site_html) ==
4da48c5fc9a7cfb3016b654243a238e1`, so the ConfigMap replace is a no-op on content.

**Rehearse on a throwaway tenant first.** If the patch misbehaves, the failure mode is a
stalled rollout with the old pods still serving (the 2026-07-30 signature) — survivable,
but see it on a disposable tenant, not on ssmrv.

## STEP 6 — Cleanup and record

ssmrv's Deployment still carries `app.kubernetes.io/managed-by: terraform` and
`nexus.io/provisioned-by: gitops`, and Django's patch does not strip them — so
`kubectl get all -l managed-by=terraform` would lie about what is code-managed. Relabel
to match the Django path (Django-owned deployments carry no labels at all today).

Then update: `main.tf` section 9's header (note 1 currently asserts no namespace is
Terraform-owned), the `terraform.tfvars` registry comments, CLAUDE.md, and re-run the
drift detector to a CLEAN verdict.

---

## DOWNTIME

| step | cluster mutation | downtime |
|---|---|---|
| 0 | none (reads + `cp`) | none |
| 1, 3 | none (code + CI only) | none |
| 2 | rolling update, maxUnavailable 0 | none |
| 4 | **none** — `removed`/`moved` touch state only; one netpol selector update | none |
| 5 | one rolling update from the annotation change | none |
| 6 | label patch | none |

The only irreversible moment is Step 4's certificate (finding 4). Everything else rolls
back by restoring the state backup and reverting `main.tf` / `terraform.tfvars`; the
Deployment, Service, HPA and Ingress can all be re-imported.

## OUT OF SCOPE — deliberately

- **Namespace management for all eight tenants.** Its own change: eight imports, seven
  live label rewrites. Benefits from ssmrv having gone first.
- **Rolling the hardened provisioner across the other seven.** Step 1 makes it possible;
  actually redeploying seven live tenants is a separate, staged decision. **It carries an
  ordering hazard that must be designed around — see below.**
- **Auto-reconcile in the drift detector.** Still waiting on drift-frequency data.

---

## ORDERING HAZARD — the port move causes a HARD OUTAGE on a live redeploy

Found 2026-08-04 while checking what a backend restart would arm. It applies to the SEVEN
Django-owned tenants, **not** to ssmrv and **not** to brand-new tenants.

**Container names split the seven from ssmrv, and that is what makes this a live issue:**

| tenant | live container | live image | live port |
|---|---|---|---|
| ssmrv | `app` | nginx-unprivileged | 8080 |
| the other 7 | `<t>-app` | `nginx:alpine` | 80 |

The hardened provisioner emits `<t>-app`, so for the seven the name **matches** and a
strategic-merge patch lands **in place** — image, port, securityContext, volumes and
memory limit all update on the existing container. That is the intended hardening. The
hazard is the ORDER in which it reaches the cluster.

`provision_tenant_namespace()` patches the **Deployment (section 2), then the Service
(section 3), with no wait between them.** The Deployment patch returns as soon as the API
server accepts it — long before any pod rolls. So:

    t+0ms    Deployment patched  -> rollout STARTS, every running pod still listens on :80
    t+~10ms  Service patched     -> targetPort 80 -> 8080
    …        every endpoint now points at :8080 on pods that are listening on :80
             -> connection refused -> the tenant is DOWN
    t+~7s    first new pod passes readiness on :8080 -> traffic resumes

**This is a multi-second HARD OUTAGE, not a blip**, and it fires from an ordinary UI
redeploy — someone editing their site HTML, with no reason to think they are touching
infrastructure. Cold start was measured at **7.16 s** (Phase 3), and that is the floor,
not the estimate.

Reversing the order is strictly WORSE: patching the Service first takes every pod out of
service immediately, with the rollout not yet started.

**Mitigating factor, worth knowing but not worth relying on:** the nginx-unprivileged
layer is already resident on this node because ssmrv runs it, so `imagePullPolicy: Always`
costs a registry HEAD rather than a download. On a fresh node it would be a real pull and
the window would be longer.

**The fix is to take the rollout OUT of the request path.** A management command that,
per tenant, patches the Deployment → **waits for `rollout status`** → then patches the
Service, has no window at all: the Service only moves to 8080 once pods are serving on
8080.
> **⚠ "HAS NO WINDOW AT ALL" IS DISPROVEN — MEASURED 2026-08-05 ON `testing`, ~7 SECONDS
> OF 502. The sentence above is left as written because it is the reasoning the work was
> built on, and it was wrong for a reason worth understanding.** It removes the ORIGINAL
> outage (patching at t+10ms) and is a real improvement over it, but the port move itself
> carries a window that ordering cannot close. See "REHEARSAL RESULT" below before relying
> on any zero-downtime claim. That also gives a natural per-tenant stop point. Do NOT solve it by adding a
blocking rollout-wait inside `provision_tenant_namespace()` — that runs inside an HTTP
request and would hold a worker for the length of a rollout.

**Consequences for the steps above:**

1. **"Rehearse on a throwaway tenant" is a REQUIREMENT, not a nicety.** A throwaway
   tenant has nothing serving, so it exercises the new spec with no window to observe —
   which means the rehearsal proves the SPEC works and proves nothing about the ROLLOUT.
   Both need testing, and only the second one needs a maintenance window.
2. **The deferred backend restart is deferred for a BROADER reason than step 1 recorded.**
   It arms this rollout across seven live tenants, not just the ssmrv second-container
   wedge. Restarting after step 2 makes ssmrv safe; **the seven stay armed until their
   rollout is planned properly.**

### IMPLEMENTED 2026-08-05 — with ONE DEVIATION from the shape sketched above

Two files, no cluster contact, no backend restart:

- `backend/tenants/management/commands/roll_out_tenant_service.py` (new)
- `backend/tenants/k8s_provisioner.py` — the 409 branch no longer patches the Service
  inline; it calls `spawn_service_rollout()`, which spawns the command detached
  (`start_new_session=True`) and returns at once.

**THE DEVIATION: the command patches the SERVICE ONLY. It does not patch the Deployment.**
The sketch above has the command owning both patches. The Deployment patch instead stays
in `provision_tenant_namespace()`, inside the HTTP request.

Why, because this is the kind of thing that gets "fixed" back: if the command owned both
patches, an ordinary UI redeploy would return **HTTP 200 having patched nothing** — the
200 would mean "a subprocess was spawned", not "the API server accepted the new spec".
That is the green-over-nothing shape of hard rule #2, and it is worse than the problem
being solved, because it converts a rare multi-second outage into a permanently
untrustworthy success signal. Splitting it keeps the 200 meaning what it means today
while still removing the window: the Service moves only after pods serve the new port.
The doc's other constraint is unaffected — there is still no blocking wait in the request
path, because the wait happens in the detached child.

**THE DEVIATION HAS A COST, AND IT IS PAID BY A GUARD — do not remove it.** Because the
command no longer patches the Deployment, it is only safe once something else has.
Running it standalone — which is exactly how the "natural per-tenant stop point" above
invites you to use it — against a tenant nobody has patched finds the PREVIOUS steady
state: every pod Ready, on the old port, so `_rollout_complete()` declares the rollout
finished on the first poll and targetPort moves to a port nothing serves. **That is this
document's own outage, reached through the command's front door.** `_serves_target_port()`
refuses unless the Deployment's pod template already declares `TENANT_CONTAINER_PORT`,
checked on the first status read (fails in <1s, not after a 60s timeout) and again on the
last one before patching (catches a rollback by a human or by `terraform apply` mid-wait,
at zero extra API cost).
Honest limit, stated in the code too: `containerPort` is declarative. It proves the spec
intends to serve there, not that a process is bound — that needs a probe into a pod. It
is still the right check, because the failure guarded IS a spec mismatch.

Verification — **24/24, exit 0, no cluster contact**, sockets blocked and
`load_kube_config`/`load_incluster_config` stubbed to raise before any nexus import, so
"no cluster contact" is proven rather than hoped. Module load, command registration under
app `tenants`, arg parsing, the spawn target resolving, `_rollout_complete`'s four
conditions, and the guard's five cases. **The control that matters:** an assertion that
`_rollout_complete` ALONE reports the un-patched steady state as COMPLETE — if that ever
stops being true, the guard's reason for existing has changed and its comments are wrong.

**NOT done, and both matter before this goes anywhere near the seven:**
  - **The backend is still NOT restarted.** Until it is, none of this is in the running
    process — and restarting is what ARMS the rollout across the seven, so it stays a
    staged decision with a window, per consequence 2 above.
  - **Nothing has ever run against a cluster.** The guard is proven against synthetic
    objects only; no `V1Deployment` from a live API server has been through it. Per
    consequence 1 above, a throwaway tenant would prove the SPEC and still not the
    ROLLOUT.

### REHEARSAL RESULT 2026-08-05 — `testing` rolled, mechanism works, "no window" DISPROVEN

Run deliberately at 12:13 with a ~5.6Hz probe through Traefik. **The rollout mechanism did
exactly what it was designed to do, and the measurement refuted the claim it was designed
around.** Both halves are the finding; neither cancels the other.

**First, the context nobody chose: THE PLATFORM WAS ALREADY ARMED.** The node rebooted at
11:15:07 and `nexus-backend` came up at 11:17:22 loading the provisioner from disk, which
by then carried both the hardened spec and the detached-rollout change. Every "the backend
has deliberately not been restarted" statement in this document and in CLAUDE.md was stale
from that moment. A UI redeploy of any remaining tenant now hardens it and fires the
detached Service patch unsupervised.

**WHAT WORKED:**
  - the request returned **201 in 281 ms** — no worker held for the rollout;
  - the guard passed correctly against a REAL live Deployment (and had refused correctly
    against `testing` shortly before, while it was still on `:80` — both directions of the
    guard are therefore observed against live objects, not just fakes);
  - **the four-condition check earned its keep on the first real run.** One poll read
    `updated=1 total=3 ready=3` — a naive `ready_replicas == replicas` is **true** there
    and would have patched the Service with two old `:80` pods still serving. Only
    `updated < desired` caught it. The condition documented as necessary was necessary;
  - runtime hardening confirmed in-pod: `uid=10101`, `Seccomp: 2`, `/etc/probe` read-only;
  - 8/8 tenants 200 afterwards, `site_html` md5 unchanged, tenant `active`.

**WHAT WAS DISPROVEN — 1087 samples, 27 failures (2.48%):**

    12:13:37.41-37.77   502 x2         old pod killed — the known preStop gap
    12:13:43.13-50.23   502 x24 SOLID  <- ~7 SECONDS CONTINUOUSLY DOWN

Compare 2026-08-04's Terraform-applied ssmrv hardening: 710 samples, 3 failures (0.42%),
every one isolated between 200s. **This is a sustained outage, not blips.** The window ENDS
at the Service patch, so it happened BEFORE it — traffic going to `:80` on pods that only
listen on `:8080`.

**STRUCTURAL CAUSE — one Service, one `targetPort`, two ReplicaSets.** `testing-svc`'s
selector is `app: testing-app` and BOTH ReplicaSets' pod templates carry that label
(verified by reading both). Mid-roll the endpoint list therefore holds old pods (`:80`) and
new pods (`:8080`) simultaneously against a single `targetPort`. **Whichever value it
holds, the other set is a broken endpoint.** A port change on a rolling Deployment behind
one Service is not atomic. Ordering cannot fix that; only the port move being unnecessary,
or resolvable per-pod, can.

**HONEST LIMIT — well-supported, NOT proven.** The endpoint list was not instrumented, and
the clean stretch 12:13:38-42.9 is not explained by the simple form of the story (~50%
failures would be expected from 12:13:37, when the first new pod went Ready). **Capture
`kubectl get endpoints -w` across the next one** — that is the missing artefact, and it is
the same lesson as the working-state iptables capture.

**UNTESTED HYPOTHESIS — named `targetPort`.** `targetPort: http` resolves per-pod against
each pod's own port name, so old and new pods could each map correctly within one roll.
**It may not apply retroactively to the remaining six:** their currently-running
old-generation pods declare `containerPort: 80` with **no name**, so there is nothing for a
named port to resolve against until they have already been rolled once — after they have
already paid the window it would have avoided. Nobody has tested any part of this.

### CONFIRMED ON `tilak` 2026-08-05 13:57 — mechanism proven, metric corrected

Second roll, same shape, this time with the endpoint watch the entry above said was
missing. Evidence: `nexus-ops/rollout-evidence-20260805/` (raw capture + both probes).

**THE MECHANISM IS NO LONGER INFERRED.** From `tilak-endpoints.txt`:

    13:53:44  10.42.0.196:80, 10.42.0.211:80          baseline, both old
    13:57:38  ... , 10.42.0.221:80                    NEW pod added — AT :80
    13:57:49  10.42.0.221:80, 10.42.0.222:80          BOTH new pods, still :80
    13:57:50  10.42.0.221:8080, 10.42.0.222:8080      Service patched

`.221`/`.222` listen on **8080 only**. The endpoints controller renders every Ready pod at
the SERVICE's `targetPort`, so while that was still 80 the list carried dead ports — and
flipped to `:8080` the instant the Service moved. That is the shared-selector /
single-targetPort story observed directly.

**METRIC CORRECTION — quote the outage DURATION, not the failure rate.** tilak read
22/3076 = **0.71%** against testing's **2.48%**, which looks like a 3.5x improvement and is
not one: tilak's probe ran ~3x longer and diluted the rate. Windows: **tilak ~5.6s
(13:57:44.25-49.87)**, **testing ~7.1s**. Use duration.

**What else this run established:** the request returned 201 in 795ms; the flock fired for
the first time outside a test (the manual run was refused by pid/start-time/lock-path while
the auto-spawned rollout held it); the manual re-run after completion passed the guard and
patched idempotently at exit 0; runtime `uid=10101`; all 565,179 bytes still served;
`site_html` md5 unchanged; 8/8 tenants 200.

**STILL OPEN, and the capture did NOT close it:** failures do not track the endpoint list
one-for-one. 13:57:38.4-44.2 was one good pod plus one dead port (expect ~50% failure,
observed ~0%); from 13:57:44.25 it was ~100% while a good old pod was still listed. The
13:57:43.98 event carries byte-identical `ENDPOINTS` content, so something changed that
this view does not render — most plausibly `.196` marked terminating in the EndpointSlice,
which Traefik would honour by dropping. **Hypothesis, not a finding.** Next artefact:
`kubectl get endpointslices -n tenant-<t> -w -o yaml`.

**`tilak` IS OFF HOLD. FIVE REMAIN.**

**THE OTHER SIX ARE ON HOLD.** *(Superseded by the section directly above — `tilak` was
rolled 2026-08-05 13:57, so this is now FIVE: chaitanya, demo2, jb, rahul, helpinghearts.
Text kept as written.)* tilak, chaitanya, demo2, jb, rahul, helpinghearts remain
`nginx:alpine` / port 80 / targetPort 80 and internally consistent. **Do NOT roll this
mechanism to them as a closed fix.** Each will cost ~7s whenever it is redeployed —
including by a tenant editing their own site HTML, unsupervised. Settle the named-targetPort
question, or accept the window deliberately per tenant with a probe running; do not let it
happen by accident.

## CHANGE LOG

- **2026-08-04** — Document created. Option A chosen. Step 0 executed; steps 1-6 not
  started. Findings 1-5 measured before any change.
- **2026-08-04** — Step 1 executed (commit 7e9a332), 46/46, no cluster contact and no
  backend restart. Two test-design traps recorded (post- vs pre-admission equality;
  Kubernetes quantity normalisation).
- **2026-08-04** — ORDERING HAZARD recorded. Found by asking what a backend restart would
  arm, not by any test.
- **2026-08-04** — Step 2 APPLIED (commit pending), one changed leaf, zero downtime, plan
  back to clean and drift CLEAN. The ssmrv half of the second-container wedge is now
  disarmed; the other seven remain armed until their rollout is planned. Baseline
  deploy.yaml refreshed to the post-step-2 object; spec test 46 -> 49 with its step-2
  assertion inverted into a regression guard.
- **2026-08-05** — ORDERING HAZARD fix IMPLEMENTED, 24/24 with no cluster contact, no
  backend restart. Deviates from the sketched shape: the command patches the Service
  only, not the Deployment — see the section above for why, and for the standalone-
  invocation guard that deviation made necessary. The guard was found by asking how the
  command behaves when run the way this document recommends running it, not by any test.
- **2026-08-05** — Platform ARMED without a decision: the 11:15:07 reboot restarted the
  backend at 11:17:22 with the hardened + detached-rollout provisioner loaded. Stale
  "not restarted" claims corrected here and in CLAUDE.md.
- **2026-08-05** — `testing` rolled as a watched rehearsal. Mechanism works (201 in 281ms,
  guard correct against a live object, four-condition check caught a state a naive check
  would have missed). **"No window at all" DISPROVEN: ~7s sustained outage, 27/1087
  samples (2.48%).** Cause is structural — shared selector across both ReplicaSets against
  a single targetPort. A real improvement over the original ordering bug, NOT a zero-outage
  fix. Named-targetPort logged as untested and possibly not retroactive. **Remaining six on
  HOLD — do not roll this as a closed fix.**
- **2026-08-05** — `tilak` rolled, with the endpoint watch that was missing last time.
  **Mechanism CONFIRMED rather than inferred**: the endpoint list carried the new pods at
  `:80` while they listened on 8080 only, flipping to `:8080` at the Service patch. **Metric
  corrected — quote outage DURATION, not failure rate**; tilak's 0.71% vs testing's 2.48% is
  probe length, not severity (windows ~5.6s and ~7.1s). flock fired for real for the first
  time. `tilak` OFF HOLD; **five remain**. EndpointSlice-terminating logged as the next
  hypothesis and the next missing artefact. Raw capture in
  `nexus-ops/rollout-evidence-20260805/`.

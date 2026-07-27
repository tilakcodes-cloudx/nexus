# NEXUS — Infrastructure as Code

**The dashboard doesn't create infrastructure. Terraform does. The dashboard is a window onto what Terraform built.**

---

## What this is

NEXUS is a multi-tenant Kubernetes platform. This directory is its **control plane**: every tenant that exists on the platform exists because it is declared here, in code, and applied by a pipeline.

No human runs `kubectl`. No human clicks a button. Infrastructure is described, reviewed, scanned, and applied automatically.

## The flow

```
  Engineer edits terraform/terraform.tfvars
            │
            ▼
      git push  ─────►  Pull Request opened
                              │
                              ▼
              ┌───────────────────────────────┐
              │   GitHub Actions pipeline     │
              ├───────────────────────────────┤
              │  1. terraform fmt + validate  │  ← is it well-formed?
              │  2. Checkov IaC scan          │  ← is it SECURE?
              │  3. Trivy config + image scan │  ← known vulnerabilities?
              │  4. terraform plan            │  ← what will change?
              │     └─► posted to the PR      │
              └───────────────────────────────┘
                              │
                     Reviewer approves
                              │
                        merge to main
                              │
                              ▼
                     terraform apply
                              │
                              ▼
              Namespace + ResourceQuota + NetworkPolicy
              + Deployment + Service + HPA  →  live cluster
                              │
                              ▼
                  NEXUS dashboard displays it
```

**A misconfiguration never reaches the cluster.** It is caught at step 2, before the infrastructure exists.

## Why this matters

| Property | Before (imperative) | After (GitOps) |
|---|---|---|
| **Source of truth** | The cluster's current state | `terraform.tfvars` in Git |
| **Audit trail** | None | `git log` — who, what, when, why |
| **Review** | None | Pull request, before apply |
| **Rollback** | Manual, from memory | `git revert` → apply |
| **Security** | Detected after breach | Blocked before creation |
| **Disaster recovery** | Rebuild by hand | `terraform apply` |

The audit trail is not a nice-to-have. In regulated domains — healthcare, finance — being able to prove *who changed what infrastructure and when* is a compliance requirement.

## What a tenant is

Adding six lines to `terraform.tfvars` provisions:

| Resource | Purpose |
|---|---|
| **Namespace** | Compute isolation boundary |
| **ResourceQuota** | Noisy-neighbour protection — a tenant cannot starve its neighbours |
| **NetworkPolicy** | Deny-by-default; tenant A cannot reach tenant B |
| **Deployment** | The workload — non-root, no privilege escalation, all capabilities dropped |
| **Service** | Stable address, internal load balancing |
| **HorizontalPodAutoscaler** | Elasticity: 2–10 replicas at 50% CPU target |

## Onboarding a tenant

```hcl
# terraform/terraform.tfvars
umbrella = {
  display_name = "Umbrella Corporation"
  min_replicas = 3
  max_replicas = 12
  cpu_target   = 60
  tier         = "enterprise"
}
```

```bash
git add terraform/terraform.tfvars
git commit -m "feat: onboard Umbrella Corporation"
git push
```

That's the entire onboarding process. The pipeline does the rest.

## Running it

```bash
cd terraform
terraform init
terraform plan     # shows what would change — changes nothing
terraform apply    # reconciles the cluster to match the code
```

## Verifying it's real

```bash
terraform state list
kubectl get ns -l app.kubernetes.io/managed-by=terraform
kubectl get all -A -l app.kubernetes.io/managed-by=terraform
kubectl get networkpolicy,resourcequota -A
```

Every resource carries `app.kubernetes.io/managed-by=terraform`. If it isn't in the code, it isn't on the platform.

## Design decisions worth defending

**`lifecycle { ignore_changes = [spec[0].replicas] }` on the Deployment.**
The HorizontalPodAutoscaler owns replica count at runtime. Without this, Terraform would reset replicas to `min_replicas` on every apply, the HPA would scale them back, and every plan would show phantom drift. The fix is to hand ownership of that field to the controller designed to own it. Terraform declares the *shape*; the HPA manages the *count*.

**Local state backend.**
Correct for a single-node, single-operator platform. A team would need a remote backend (S3 + DynamoDB locking, or Terraform Cloud) so state is shared and concurrent applies cannot corrupt it. Stated as a known boundary, not an oversight.

**`soft_fail: false` on Checkov.**
A security scanner that warns but does not block is decoration. If a critical finding cannot fail the build, the gate isn't a gate.

**Base image scanned but non-blocking.**
`nginx:alpine` is upstream-controlled; a CRITICAL CVE there is reported, not blocked, because failing the build on a dependency you cannot patch produces alert fatigue and teaches engineers to ignore the pipeline.

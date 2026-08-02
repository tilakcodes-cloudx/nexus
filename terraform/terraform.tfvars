# ============================================================================
#  THE TENANT REGISTRY — this file is the source of truth for NEXUS.
# ----------------------------------------------------------------------------
#  To onboard a company: add a block below and open a pull request.
#  CI scans it (Checkov), plans it (terraform plan), a reviewer approves,
#  and merge applies it. The tenant exists because this file says so.
#
#  To offboard: delete the block. Terraform destroys exactly what it created.
#
#  No human runs kubectl. No human clicks a button. The infrastructure that
#  exists is, by construction, the infrastructure described here.
# ============================================================================

tenants = {

  # Offboarded 2026-07-26: the tenant-stark namespace was deleted from the
  # cluster outside Terraform, leaving state describing a tenant that no
  # longer existed. Removing the block here makes the registry agree with
  # reality — the tenant is gone because this file no longer declares it.

  ssmrv = {
    display_name = "SSMRV College"
    min_replicas = 2
    max_replicas = 10
    cpu_target   = 50
    tier         = "standard"
  }

  # ---- Onboarding a new tenant ------------------------------------------
  # Uncomment, open a PR, and the pipeline provisions it end to end:
  # namespace, quota, network policy, deployment, service, autoscaler.
  #
  # umbrella = {
  #   display_name = "Umbrella Corporation"
  #   min_replicas = 3
  #   max_replicas = 12
  #   cpu_target   = 60
  #   tier         = "enterprise"
  # }
}

# ============================================================================
#  ISOLATION-ONLY TENANTS
# ----------------------------------------------------------------------------
#  These tenants' workloads were created by the Django provisioner and are still
#  owned by it. Listing one here places its NetworkPolicy and ResourceQuota
#  under Terraform without Terraform claiming the workload. See section 9 of
#  main.tf.
#
#  Rollout status (Phase 6 isolation): demo2 is the proven canary. tilak,
#  chaitanya, umbrella, testing and jb still have neither control and are added
#  here one at a time, re-running both probes after each.
# ============================================================================

isolation_only_tenants = {

  # Canary, isolated 2026-07-27. Its NetworkPolicy was first applied
  # imperatively and verified, then imported into state so this file reproduces
  # it. max_replicas mirrors the live demo2-hpa ceiling of 10.
  demo2 = {
    display_name = "Demo Tenant 2"
    max_replicas = 10
  }
}

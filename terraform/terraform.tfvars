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

    # Pinned here, literally, and not left to the default in variables.tf.
    # Checkov cannot resolve an `optional()` default through a for_each over a
    # map variable — with the default alone it sees a blank image and fails
    # CKV_K8S_14 and CKV_K8S_43. Spelling the digest out in the registry is what
    # makes the pin machine-verifiable, which is the whole point of the gate.
    # Consequence, and a good one: a tenant added without an image fails the
    # scan, so every tenant must pin what it runs.
    image = "nginxinc/nginx-unprivileged:alpine@sha256:a718212f9cf21e241f14067333000a3f0930292f5354fe0db269e9a2a2596b9e"

    # The ssmrv-site ConfigMap was created by the Django provisioner and holds
    # the tenant's index.html. Declaring it here means the Terraform-owned
    # deployment serves that content instead of the stock nginx welcome page.
    site_configmap = "ssmrv-site"
  }

  # ---- Onboarding a new tenant ------------------------------------------
  # Uncomment, open a PR, and the pipeline provisions it end to end:
  # namespace, quota, network policy, deployment, service, autoscaler.
  #
  # NOTE: use a name that is not already live. A key present in both this map
  # and isolation_only_tenants fails validation by design — the two would fight
  # over the same NetworkPolicy and ResourceQuota.
  #
  # acme = {
  #   display_name   = "Acme Corporation"
  #   min_replicas   = 3
  #   max_replicas   = 12
  #   cpu_target     = 60
  #   tier           = "enterprise"
  #   image          = "repo/image:tag@sha256:..."  # REQUIRED: the scan fails
  #                                                 # without an explicit digest
  #   site_configmap = "acme-site"   # optional: serve this ConfigMap as the site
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
#  Rollout status (Phase 6 isolation): COMPLETE as of 2026-08-02. demo2 was the
#  canary; chaitanya, umbrella, testing, jb and tilak followed one at a time, in
#  that order, with both probes re-run after each. rahul was added later the same
#  day, after it was created by hand through the platform UI and arrived with
#  neither control. Every tenant on the platform now has a NetworkPolicy and a
#  ResourceQuota — 8/8.
#
#  That 8/8 is NOT self-maintaining. The Django provisioning path never creates
#  these two objects, so any tenant onboarded through the UI lands un-isolated
#  until someone adds it here. Check `kubectl get netpol,resourcequota -A` when a
#  new tenant appears.
# ============================================================================

isolation_only_tenants = {

  # Canary, isolated 2026-07-27. Its NetworkPolicy was first applied
  # imperatively and verified, then imported into state so this file reproduces
  # it. max_replicas mirrors the live demo2-hpa ceiling of 10.
  demo2 = {
    display_name = "Demo Tenant 2"
    max_replicas = 10
  }

  # Isolated 2026-08-02. max_replicas mirrors the live chaitanya-hpa ceiling.
  chaitanya = {
    display_name = "Chaitanya"
    max_replicas = 10
  }

  # Isolated 2026-08-02. max_replicas mirrors the live testing-hpa ceiling.
  testing = {
    display_name = "Testing"
    max_replicas = 10
  }

  # Isolated 2026-08-02. max_replicas mirrors the live jb-hpa ceiling.
  jb = {
    display_name = "JB"
    max_replicas = 10
  }

  # Isolated 2026-08-02, last of the rollout — tilak carries the /my-site demo
  # login and the live game, so it was canaried behind the other six.
  tilak = {
    display_name = "tilak"
    max_replicas = 10
  }

  # Isolated 2026-08-02, AFTER the original seven-tenant rollout had closed.
  # rahul was created by hand through the platform UI that day and arrived with
  # NO NetworkPolicy and NO ResourceQuota — a probe from tenant-tilak reached
  # rahul on HTTP 200 before this block existed. That is not a rahul-specific
  # slip: the Django provisioning path never creates these two objects, so
  # EVERY tenant onboarded through the UI lands here un-isolated until it is
  # added to this map. max_replicas mirrors the live rahul-hpa ceiling of 10.
  rahul = {
    display_name = "Rahul"
    max_replicas = 10
  }

  # Created through the platform UI 2026-08-03 and, unlike rahul above, it
  # arrived ALREADY ISOLATED — the Django provisioner now emits both controls
  # itself (commit 1cd1070). So this block does NOT create anything: the two
  # objects were imported into state on 2026-08-03 and planned at 0 changes,
  # which is what proves the provisioner reproduces section 9 exactly.
  #
  # The reason to codify it anyway is that Terraform is the accurate record of
  # infrastructure state. Without this block the tenant is invisible here, and
  # `terraform plan` reports "No changes" over a completely untracked tenant —
  # which is exactly what it did before this entry existed.
  helpinghearts = {
    display_name = "Helping Hearts"
    max_replicas = 10
  }
}

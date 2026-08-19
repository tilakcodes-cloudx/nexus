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

  # Offboarded 2026-08-05: ssmrv was torn down along with six other tenants.
  # `tenants` is now EMPTY, which has a consequence worth knowing before adding
  # the next one — see the Checkov note under "Onboarding a new tenant" below.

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

  # Isolated 2026-08-02, last of the rollout — tilak carries the /my-site demo
  # login and the live game, so it was canaried behind the other six.
  tilak = {
    display_name = "tilak"
    max_replicas = 10
  }

  # ---------------------------------------------------------------------------
  # Imported 2026-08-19. All four were created through the platform UI between
  # roughly 2026-08-09 and 2026-08-13 and ran untracked by Terraform for up to
  # ten days — invisible to `terraform plan`, which compares CONFIGURED
  # resources to reality and so cannot see a tenant that is in no map at all.
  # The drift detector's signal 1 is what found them.
  #
  # Their NetworkPolicy and ResourceQuota ALREADY EXIST, emitted by the Django
  # provisioner. These entries are IMPORT TARGETS, not creation requests — each
  # was `terraform import`ed, never applied into being. Verified before the
  # import rather than after:
  #   - all four quota specs are byte-identical to tilak's and match this
  #     module's arithmetic at max_replicas = 10 exactly
  #     (500m / 640Mi / 2 / 2560Mi / 15 pods), so nothing is resized;
  #   - all four netpol specs are byte-identical to tilak's modulo namespace,
  #     including the Traefik exception's SINGLE from{} block (AND, not OR) and
  #     an already-normalised `podSelector: {}`.
  # The only post-import diff is provenance labels — see the relabel note in
  # CLAUDE.md under Known issues, and the helpinghearts precedent.
  # ---------------------------------------------------------------------------
  pratap = {
    display_name = "pratap"
    max_replicas = 10
  }

  dinesh = {
    display_name = "dinesh"
    max_replicas = 10
  }

  paveen = {
    display_name = "paveen"
    max_replicas = 10
  }

  vinay = {
    display_name = "vinay"
    max_replicas = 10
  }

}

# ============================================================================
#  NEXUS — Tenant Infrastructure as Code
# ----------------------------------------------------------------------------
#  Every tenant on the platform is declared in tenants.tf and reconciled by
#  Terraform. This file defines WHAT a tenant is; tenants.tf defines WHICH
#  tenants exist.
#
#  Design note: these resources are intentionally identical to what the Django
#  provisioner creates at runtime, so the platform has one consistent shape
#  whether a tenant arrives via self-service or via a Git commit.
# ============================================================================

locals {
  # Common labels applied to every resource so `kubectl get all -l managed-by=terraform`
  # can prove, live, which infrastructure is code-managed.
  common_labels = {
    "app.kubernetes.io/part-of"    = "nexus"
    "app.kubernetes.io/managed-by" = "terraform"
    "nexus.io/provisioned-by"      = "gitops"
  }
}

# ---------------------------------------------------------------------------
# 1. NAMESPACE — the compute isolation boundary for a tenant
# ---------------------------------------------------------------------------
resource "kubernetes_namespace" "tenant" {
  for_each = var.tenants

  metadata {
    name = "tenant-${each.key}"

    labels = merge(local.common_labels, {
      "nexus.io/tenant" = each.key
      "nexus.io/tier"   = each.value.tier
    })

    annotations = {
      "nexus.io/display-name" = each.value.display_name
    }
  }
}

# ---------------------------------------------------------------------------
# 2. RESOURCE QUOTA — a tenant cannot starve its neighbours
#    (This is the "secure, scalable platform" requirement made real:
#     noisy-neighbour protection enforced by the control plane, not by trust.)
# ---------------------------------------------------------------------------
resource "kubernetes_resource_quota" "tenant" {
  for_each = var.tenants

  metadata {
    name      = "${each.key}-quota"
    namespace = kubernetes_namespace.tenant[each.key].metadata[0].name
    labels    = local.common_labels
  }

  spec {
    hard = {
      "requests.cpu"    = "${each.value.max_replicas * 50}m"
      "requests.memory" = "${each.value.max_replicas * 64}Mi"
      "limits.cpu"      = "${each.value.max_replicas * 200}m"
      "limits.memory"   = "${each.value.max_replicas * 256}Mi"
      "pods"            = each.value.max_replicas + 5
    }
  }
}

# ---------------------------------------------------------------------------
# 3. NETWORK POLICY — deny-by-default between tenants
#    Tenant A cannot reach Tenant B. Ingress is allowed only from within the
#    tenant's own namespace, plus the Traefik ingress controller so the tenant
#    stays publicly reachable. This is enforced isolation, not asserted isolation.
# ---------------------------------------------------------------------------
resource "kubernetes_network_policy" "tenant_isolation" {
  for_each = var.tenants

  metadata {
    name      = "${each.key}-deny-cross-tenant"
    namespace = kubernetes_namespace.tenant[each.key].metadata[0].name
    labels    = local.common_labels
  }

  spec {
    pod_selector {}

    policy_types = ["Ingress"]

    ingress {
      from {
        namespace_selector {
          match_labels = {
            "nexus.io/tenant" = each.key
          }
        }
      }
    }

    # Traefik terminates every {tenant}.orcanexus.online route and lives in
    # kube-system, which carries no nexus.io/tenant label — without this the
    # deny-by-default rule above blocks the ingress controller and the tenant
    # serves 502 from outside. Both selectors sit in ONE from{} block so they
    # AND together: only Traefik pods in kube-system are admitted, and
    # cross-tenant deny stays intact.
    ingress {
      from {
        namespace_selector {
          match_labels = {
            "kubernetes.io/metadata.name" = "kube-system"
          }
        }
        pod_selector {
          match_labels = {
            "app.kubernetes.io/name" = "traefik"
          }
        }
      }
    }
  }
}

# ---------------------------------------------------------------------------
# 4. DEPLOYMENT — the tenant's workload
# ---------------------------------------------------------------------------
#  Site content: a tenant may point at an existing ConfigMap (site_configmap)
#  holding its index.html. Terraform READS it rather than owning it — for
#  tenants that came from the Django path the ConfigMap is still written by
#  the provisioner, and claiming it here would start a second ownership fight
#  on top of the dual-path problem. Reading it also gives us a content hash to
#  hang on the pod template, so a content change actually rolls pods instead of
#  updating a mounted volume that nginx has already read.
# ---------------------------------------------------------------------------
data "kubernetes_config_map" "tenant_site" {
  for_each = { for k, v in var.tenants : k => v if v.site_configmap != null }

  metadata {
    name      = each.value.site_configmap
    namespace = kubernetes_namespace.tenant[each.key].metadata[0].name
  }
}

resource "kubernetes_deployment" "tenant_app" {
  for_each = var.tenants

  metadata {
    name      = "${each.key}-app"
    namespace = kubernetes_namespace.tenant[each.key].metadata[0].name
    labels    = merge(local.common_labels, { "nexus.io/tenant" = each.key })
  }

  spec {
    # The HPA owns replica count after creation. Terraform sets the initial
    # value and then stops fighting the controller — see lifecycle block below.
    replicas = each.value.min_replicas

    selector {
      match_labels = {
        app = "${each.key}-app"
      }
    }

    template {
      metadata {
        labels = merge(local.common_labels, {
          app               = "${each.key}-app"
          "nexus.io/tenant" = each.key
        })

        # A ConfigMap edit does not restart a pod, and nginx has already read
        # the file it is serving. Hashing the content into the pod template
        # makes new content a new template, which is what actually rolls pods.
        annotations = each.value.site_configmap == null ? {} : {
          "nexus/site-hash" = substr(sha256(jsonencode(data.kubernetes_config_map.tenant_site[each.key].data)), 0, 16)
        }
      }

      spec {
        # A tenant's nginx never calls the Kubernetes API, so the projected
        # ServiceAccount token is pure downside: a real API credential mounted
        # into a pod serving attacker-supplied HTML (CKV_K8S_38).
        automount_service_account_token = false

        # Hardening: containers do not run as root and cannot escalate privilege.
        #
        # 10101, not the image's baked-in 101: uids under 10000 collide with
        # accounts a host distribution hands out (CKV_K8S_40). fs_group MUST
        # track it — Kubernetes group-owns the tmpfs volumes below to fs_group,
        # so raising one without the other makes /tmp unwritable and nginx dies
        # with `mkdir() "/tmp/proxy_temp" failed (13: Permission denied)`.
        # This value is mirrored by TENANT_RUN_AS_UID in
        # backend/tenants/k8s_provisioner.py and the two must not drift.
        security_context {
          run_as_non_root = true
          run_as_user     = 10101
          fs_group        = 10101

          # The FIELD, not the pre-1.25 annotation — that annotation is now
          # silently ignored and would satisfy a scanner while confining
          # nothing (CKV_K8S_31).
          seccomp_profile {
            type = "RuntimeDefault"
          }
        }

        container {
          # "${each.key}-app", NOT "app". Terraform is handing this workload to
          # the Django provisioner (nexus-ops/SSMRV-WORKLOAD-HANDOFF.md), and
          # Django names its container "{schema}-app". A strategic-merge patch
          # merges containers on `name`, so a mismatch here does not replace the
          # container — it ADDS a second one, which then fights the first for
          # port 8080 and CrashLoopBackOffs. Renaming it while TERRAFORM still
          # owns the object is what makes Django's first patch inert.
          name  = "${each.key}-app"
          image = each.value.image

          # The image is digest-pinned, so Always costs one registry HEAD per
          # pod start and guarantees the node never serves a stale cached layer
          # under a reused tag.
          image_pull_policy = "Always"

          port {
            container_port = 8080
            name           = "http"
          }

          # Read-only, per the ConfigMap rules: a mounted ConfigMap cannot accept
          # writes, and nginx has no reason to write into its own docroot.
          dynamic "volume_mount" {
            for_each = each.value.site_configmap == null ? [] : [1]
            content {
              name       = "site"
              mount_path = "/usr/share/nginx/html"
              read_only  = true
            }
          }

          # The root filesystem is read-only (see security_context below), so the
          # two paths nginx genuinely writes to get their own tmpfs-backed
          # volumes. In nginxinc/nginx-unprivileged the pid file and every
          # *_temp_path already live under /tmp (verified in the running image:
          # `pid /tmp/nginx.pid`), and /var/cache/nginx is created at startup.
          # Nothing else on the root filesystem is written, so it can be sealed.
          volume_mount {
            name       = "tmp"
            mount_path = "/tmp"
          }

          volume_mount {
            name       = "nginx-cache"
            mount_path = "/var/cache/nginx"
          }

          # Requests drive HPA maths; limits cap the blast radius of one tenant.
          resources {
            requests = {
              cpu    = "50m"
              memory = "64Mi"
            }
            limits = {
              cpu    = "200m"
              memory = "256Mi"
            }
          }

          security_context {
            allow_privilege_escalation = false
            read_only_root_filesystem  = true
            run_as_non_root            = true
            run_as_user                = 10101 # see the pod security_context above

            capabilities {
              drop = ["ALL"]
            }
          }

          liveness_probe {
            http_get {
              path = "/"
              port = 8080
            }
            initial_delay_seconds = 5
            period_seconds        = 10
          }

          readiness_probe {
            http_get {
              path = "/"
              port = 8080
            }
            initial_delay_seconds = 3
            period_seconds        = 5
          }
        }

        dynamic "volume" {
          for_each = each.value.site_configmap == null ? [] : [1]
          content {
            name = "site"
            config_map {
              name = each.value.site_configmap
            }
          }
        }

        # Writable scratch for a container whose root filesystem is sealed.
        # Memory-backed and per-pod, so nothing survives a restart — which is
        # the point: no state should accumulate in a stateless web tier.
        # Sized explicitly: a tmpfs is charged against the container's memory
        # limit, so an unbounded one turns a runaway write into an OOM kill.
        volume {
          name = "tmp"
          empty_dir {
            medium     = "Memory"
            size_limit = "16Mi"
          }
        }

        volume {
          name = "nginx-cache"
          empty_dir {
            medium     = "Memory"
            size_limit = "16Mi"
          }
        }
      }
    }
  }

  # The HorizontalPodAutoscaler is the authority on replica count once the
  # deployment exists. Without this, `terraform apply` and the HPA would fight:
  # Terraform would reset replicas to min, the HPA would scale it back up, and
  # every plan would show spurious drift. Ignoring the field hands ownership
  # to the controller that is meant to own it.
  lifecycle {
    ignore_changes = [spec[0].replicas]
  }
}

# ---------------------------------------------------------------------------
# 5. SERVICE — stable address + internal load balancing across pods
# ---------------------------------------------------------------------------
resource "kubernetes_service" "tenant_svc" {
  for_each = var.tenants

  metadata {
    name      = "${each.key}-svc"
    namespace = kubernetes_namespace.tenant[each.key].metadata[0].name
    labels    = merge(local.common_labels, { "nexus.io/tenant" = each.key })
  }

  spec {
    selector = {
      app = "${each.key}-app"
    }

    port {
      port        = 80
      target_port = 8080
      protocol    = "TCP"
    }

    type = "ClusterIP"
  }
}

# ---------------------------------------------------------------------------
# 6. HORIZONTAL POD AUTOSCALER — elasticity, declared
# ---------------------------------------------------------------------------
resource "kubernetes_horizontal_pod_autoscaler_v2" "tenant_hpa" {
  for_each = var.tenants

  metadata {
    name      = "${each.key}-hpa"
    namespace = kubernetes_namespace.tenant[each.key].metadata[0].name
    labels    = merge(local.common_labels, { "nexus.io/tenant" = each.key })
  }

  spec {
    min_replicas = each.value.min_replicas
    max_replicas = each.value.max_replicas

    scale_target_ref {
      api_version = "apps/v1"
      kind        = "Deployment"
      name        = kubernetes_deployment.tenant_app[each.key].metadata[0].name
    }

    metric {
      type = "Resource"
      resource {
        name = "cpu"
        target {
          type                = "Utilization"
          average_utilization = each.value.cpu_target
        }
      }
    }
  }
}

# ---------------------------------------------------------------------------
# 7. CERTIFICATE — cert-manager watches this and mints the TLS secret
#    Deliberately identical in shape and naming to what the Django provisioner
#    creates (k8s_provisioner.py section 4.5), so a tenant looks the same
#    whether it arrived via self-service or via a Git commit:
#      Certificate {tenant}-tls  ->  Secret {tenant}-tls-secret
#
#    Only *.nexus.local is on the cert. The public {tenant}.orcanexus.online
#    host is fronted by the Cloudflare Tunnel, which terminates TLS itself and
#    forwards plain HTTP to Traefik — so that host needs no in-cluster cert.
#
#    NOTE: kubernetes_manifest is resolved against the live API at PLAN time.
#    For a brand-new tenant whose namespace does not exist yet, `terraform plan`
#    will fail here before `apply` ever runs. See the caveat in README/CLAUDE.md.
# ---------------------------------------------------------------------------
resource "kubernetes_manifest" "tenant_certificate" {
  for_each = var.tenants

  manifest = {
    apiVersion = "cert-manager.io/v1"
    kind       = "Certificate"

    metadata = {
      name = "${each.key}-tls"
      # Literal, not a reference to the namespace resource: kubernetes_manifest
      # requires every value to be known at plan time.
      namespace = "tenant-${each.key}"
      labels    = local.common_labels
    }

    spec = {
      secretName = "${each.key}-tls-secret"
      dnsNames   = ["${each.key}.nexus.local"]

      issuerRef = {
        name = "nexus-selfsigned-issuer"
        kind = "ClusterIssuer"
      }
    }
  }

  depends_on = [kubernetes_namespace.tenant]
}

# ---------------------------------------------------------------------------
# 8. INGRESS — subdomain routing into the tenant's Service
#    Two hosts, matching the Django path exactly:
#      {tenant}.nexus.local      — internal, TLS terminated in-cluster by Traefik
#      {tenant}.orcanexus.online — public, TLS terminated by Cloudflare Tunnel
# ---------------------------------------------------------------------------
resource "kubernetes_ingress_v1" "tenant_ingress" {
  for_each = var.tenants

  metadata {
    name      = "${each.key}-ingress"
    namespace = kubernetes_namespace.tenant[each.key].metadata[0].name
    labels    = merge(local.common_labels, { "nexus.io/tenant" = each.key })
  }

  spec {
    ingress_class_name = "traefik"

    tls {
      hosts       = ["${each.key}.nexus.local"]
      secret_name = "${each.key}-tls-secret"
    }

    rule {
      host = "${each.key}.nexus.local"
      http {
        path {
          path      = "/"
          path_type = "Prefix"
          backend {
            service {
              name = kubernetes_service.tenant_svc[each.key].metadata[0].name
              port {
                number = 80
              }
            }
          }
        }
      }
    }

    rule {
      host = "${each.key}.orcanexus.online"
      http {
        path {
          path      = "/"
          path_type = "Prefix"
          backend {
            service {
              name = kubernetes_service.tenant_svc[each.key].metadata[0].name
              port {
                number = 80
              }
            }
          }
        }
      }
    }
  }

  depends_on = [kubernetes_manifest.tenant_certificate]
}

# ============================================================================
# 9. ISOLATION CONTROLS FOR DJANGO-PROVISIONED TENANTS
# ----------------------------------------------------------------------------
#  Sections 1-8 above describe a tenant Terraform owns end to end. The tenants
#  in var.isolation_only_tenants are different: their namespace, deployment,
#  service, ingress and autoscaler were created by the Django provisioner and
#  are still owned by it. Only the two controls that isolation actually depends
#  on — the NetworkPolicy and the ResourceQuota — are declared here.
#
#  Two deliberate differences from sections 2-3, both forced by that ownership
#  split:
#
#  1. The namespace is referenced by literal name, not by
#     kubernetes_namespace.tenant[...]. There is no such resource for these
#     tenants; Terraform must not believe it owns the namespace, or a future
#     `terraform destroy` would take the tenant's whole workload with it.
#
#  2. The intra-namespace selector matches `kubernetes.io/metadata.name`, not
#     `nexus.io/tenant`. Django-provisioned namespaces carry Django's own label
#     (`nexus-tenant=<key>`) and do NOT carry `nexus.io/tenant`. Reusing the
#     section-3 selector here would match nothing, and the deny-by-default rule
#     would silently block the tenant's own pod-to-pod traffic while still
#     serving 200 through Traefik — a failure that looks healthy from outside.
#     `kubernetes.io/metadata.name` is set automatically by Kubernetes on every
#     namespace, so it is true regardless of which path created the tenant.
# ============================================================================

resource "kubernetes_resource_quota" "tenant_isolation_only" {
  for_each = var.isolation_only_tenants

  metadata {
    name      = "${each.key}-quota"
    namespace = "tenant-${each.key}"
    labels    = local.common_labels
  }

  # Same sizing rule as section 2, so a tenant's ceiling does not depend on
  # which path provisioned it: headroom for max_replicas pods at the platform
  # standard per-pod footprint, plus 5 spare pod slots for rollouts and jobs.
  spec {
    hard = {
      "requests.cpu"    = "${each.value.max_replicas * 50}m"
      "requests.memory" = "${each.value.max_replicas * 64}Mi"
      "limits.cpu"      = "${each.value.max_replicas * 200}m"
      "limits.memory"   = "${each.value.max_replicas * 256}Mi"
      "pods"            = each.value.max_replicas + 5
    }
  }
}

resource "kubernetes_network_policy" "tenant_isolation_only" {
  for_each = var.isolation_only_tenants

  metadata {
    name      = "${each.key}-deny-cross-tenant"
    namespace = "tenant-${each.key}"
    labels    = local.common_labels
  }

  spec {
    pod_selector {}

    policy_types = ["Ingress"]

    # The tenant's own namespace — see note 2 in the header for why this
    # selector differs from section 3.
    ingress {
      from {
        namespace_selector {
          match_labels = {
            "kubernetes.io/metadata.name" = "tenant-${each.key}"
          }
        }
      }
    }

    # Traefik exception. Both selectors sit in ONE from{} block so they AND
    # together: only Traefik pods in kube-system are admitted, and cross-tenant
    # deny stays intact. Two separate from{} entries would OR and admit all of
    # kube-system.
    ingress {
      from {
        namespace_selector {
          match_labels = {
            "kubernetes.io/metadata.name" = "kube-system"
          }
        }
        pod_selector {
          match_labels = {
            "app.kubernetes.io/name" = "traefik"
          }
        }
      }
    }
  }
}

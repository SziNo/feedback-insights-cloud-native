# ==========================================================================================
# External Secrets: copies the app's three secrets from AWS Secrets Manager into Kubernetes Secrets.
#
#   Secrets Manager ──(Pod Identity role, iam.tf)──► External Secrets ──► Secret in feedback-insights
#
# Who owns what, with GitOps (unlike the helpdesk project, where Terraform installed all of it):
#   - Terraform (here): the operator (CRDs, controller, webhook) and the ClusterSecretStore. Both are
#     cluster-wide, and the template's Argo CD project allows no cluster-wide object from git but a Namespace.
#   - git, Argo CD (phase E): the ExternalSecrets, namespaced objects in the app's namespace. They name the
#     secrets by their fixed names (secrets.tf), so git holds no ARN and no account id.
# ==========================================================================================

# ---------- The operator's namespace ----------
resource "kubernetes_namespace_v1" "external_secrets" {
  metadata {
    name = local.external_secrets_namespace # "external-secrets": the Pod Identity association expects it (iam.tf)

    labels = {
      # baseline: no privileged pods, no host network or host paths. The chart's pods are meant to meet
      # restricted too: warn shows it at install if they do not.
      "pod-security.kubernetes.io/enforce" = "baseline"
      "pod-security.kubernetes.io/warn"    = "restricted"
    }
  }
}

# ---------- The operator ----------
resource "helm_release" "external_secrets" {
  name       = "external-secrets"
  repository = "https://charts.external-secrets.io"
  chart      = "external-secrets"
  version    = var.external_secrets_chart_version # pinned: an upgrade is a tfvars change, seen in the plan
  namespace  = kubernetes_namespace_v1.external_secrets.metadata[0].name

  # Wait until every pod is ready (the webhook too): the ClusterSecretStore below is checked by that webhook.
  wait    = true
  timeout = 600 # seconds: a new Karpenter node may have to start first

  values = [yamlencode({
    # The CRDs (ClusterSecretStore, ExternalSecret...) come with the chart.
    installCRDs = true

    # The ServiceAccount the Pod Identity association names (iam.tf): the same name, or no AWS credentials.
    serviceAccount = {
      create = true
      name   = local.external_secrets_service_account
    }

    # On the Karpenter nodes (node-role=apps), like the platform's observability: the two system nodes are
    # full (at most 17 pods each). Three pods: the controller, its webhook, its cert controller.
    nodeSelector   = { "node-role" = "apps" }
    webhook        = { nodeSelector = { "node-role" = "apps" } }
    certController = { nodeSelector = { "node-role" = "apps" } }
  })]

  # The association first: a pod gets its Pod Identity credentials when it starts, not later.
  depends_on = [module.external_secrets_role]
}

# ---------- Our chart: the ClusterSecretStore ----------
# A local chart, not kubernetes_manifest: the CRD exists only after the release above (the same reason as the
# platform's Karpenter nodes and Gateway). chartHash: an edited template is a change of the values.
locals {
  secret_store_chart_dir  = "${path.module}/charts/cluster-secret-store"
  secret_store_chart_hash = sha1(join("", [for f in fileset(local.secret_store_chart_dir, "**") : filesha1("${local.secret_store_chart_dir}/${f}")]))
}

resource "helm_release" "cluster_secret_store" {
  name      = "cluster-secret-store"
  chart     = local.secret_store_chart_dir
  namespace = kubernetes_namespace_v1.external_secrets.metadata[0].name # the release's own records; the store is cluster-wide

  values = [yamlencode({
    chartHash = local.secret_store_chart_hash # unused by the templates: only to trigger an upgrade

    region     = var.region            # Secrets Manager in our region
    namespaces = [local.app_namespace] # only the app's namespace may use the store (worker-iam.tf: the project name)
  })]

  depends_on = [helm_release.external_secrets]
}

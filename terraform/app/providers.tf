provider "aws" {
  region = var.region

  # On every AWS resource of this root. Component tells the app's resources from the platform's:
  # the cost reports and teardown.sh filter by these tags.
  default_tags {
    tags = {
      Project   = var.project_name
      Owner     = var.owner
      ManagedBy = "terraform"
      Component = "app"
    }
  }
}

# ==========================================================================================
# How Terraform logs in to the cluster: exactly like terraform/platform/providers.tf.
# Every request gets a fresh token from `aws eks get-token`, made from the CURRENT AWS identity (me, locally).
# No stored token or kubeconfig file. The cluster comes from cluster.tf (data "aws_eks_cluster").
# ==========================================================================================
locals {
  cluster_auth = {
    host = data.aws_eks_cluster.this.endpoint
    # Trust the API server's TLS certificate: the cluster's own CA, not the operating system's list.
    cluster_ca_certificate = base64decode(data.aws_eks_cluster.this.certificate_authority[0].data)
    exec = {
      api_version = "client.authentication.k8s.io/v1beta1"
      command     = "aws"
      args        = ["eks", "get-token", "--cluster-name", var.cluster_name, "--region", var.region]
    }
  }
}

provider "kubernetes" {
  host                   = local.cluster_auth.host
  cluster_ca_certificate = local.cluster_auth.cluster_ca_certificate

  exec {
    api_version = local.cluster_auth.exec.api_version
    command     = local.cluster_auth.exec.command
    args        = local.cluster_auth.exec.args
  }
}

# helm provider 3.x: `kubernetes` is an attribute (an object), not a block
provider "helm" {
  kubernetes = local.cluster_auth
}

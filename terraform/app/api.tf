# ==========================================================================================
# The API: CloudFront sends /api/* to the platform's Gateway (Envoy) through a VPC origin.
# The Gateway's NLB is INTERNAL (platform tfvars: gateway.scheme = "internal"): it has no public
# address at all. CloudFront reaches it from inside the VPC, over AWS's own network, so nobody
# can skip CloudFront, and no secret has to be shared between CloudFront and the Gateway.
# ==========================================================================================

# The NLB is made by the AWS Load Balancer Controller for Envoy's Service, not by Terraform, so it is
# looked up by the tags the controller puts on every load balancer it makes. Envoy's is the only
# LoadBalancer Service in the cluster; if a second one ever appears, this lookup stops with an error
# ("multiple load balancers") instead of picking one of them.
data "aws_lb" "gateway" {
  tags = {
    "elbv2.k8s.aws/cluster"    = var.cluster_name
    "service.k8s.aws/resource" = "LoadBalancer"
  }
}

# The VPC origin: CloudFront puts its own network interfaces into the VPC and talks to the internal
# NLB through them. Creating and deleting it takes 10-15 minutes each (CloudFront deploys it everywhere).
resource "aws_cloudfront_vpc_origin" "gateway" {
  vpc_origin_endpoint_config {
    # Our own label, shown in the CloudFront console.
    name = "${var.project_name}-gateway"
    # Which load balancer: the internal NLB found above.
    arn = data.aws_lb.gateway.arn
    # The Gateway listens on HTTP 80 only (the template's listener). The traffic stays inside AWS.
    http_port              = 80
    https_port             = 443
    origin_protocol_policy = "http-only"

    # Required even with http-only: the TLS versions CloudFront would use towards the origin over HTTPS.
    origin_ssl_protocols {
      items    = ["TLSv1.2"]
      quantity = 1
    }
  }
}

# AWS's managed policies for an API: nothing cached, and every part of the request passed on.
data "aws_cloudfront_cache_policy" "caching_disabled" {
  name = "Managed-CachingDisabled"
}

# Every header (Host and Authorization too), every cookie, every query string goes to the backend.
# The session cookie (Path=/api) and the X-CSRF-Token header must reach the app: AllViewer passes both.
data "aws_cloudfront_origin_request_policy" "all_viewer" {
  name = "Managed-AllViewer"
}
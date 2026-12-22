# ==========================================================================================
# The worker's AWS rights, through EKS Pod Identity: the pod's ServiceAccount gets this role, and
# boto3 finds the temporary keys itself (the default credential chain). No access key, no secret:
# nothing to leak, nothing to rotate. Only the worker has these rights: the api never touches the
# queue or Bedrock (the dispatcher lives in the worker, apps/api settings.py).
# ==========================================================================================

data "aws_caller_identity" "current" {} # this account's id: for the inference profile's ARN

locals {
  # The app's namespace: Argo CD creates it from the folder name k8s/apps/<project_name> (phase E).
  app_namespace = var.project_name

  # The model without the geography prefix: eu.amazon.nova-lite-v1:0 -> amazon.nova-lite-v1:0.
  # The profile routes the call to this model in one of the EU regions.
  bedrock_model_id = regex("^[a-z]+\\.(.+)$", var.bedrock_inference_profile_id)[0]

  # The inference profile's ARN: in our region and our account (cross-region profiles are per account).
  bedrock_profile_arn = "arn:aws:bedrock:${var.region}:${data.aws_caller_identity.current.account_id}:inference-profile/${var.bedrock_inference_profile_id}"
}

data "aws_iam_policy_document" "worker" {
  # The main queue: the dispatcher sends, the loop receives, deletes and extends; the start check reads the redrive policy.
  statement {
    sid = "MainQueue" # a name for the statement (shown in the IAM console)
    actions = [
      "sqs:SendMessage",             # the dispatcher (send_message_batch needs the same permission)
      "sqs:ReceiveMessage",          # the loop
      "sqs:DeleteMessage",           # after a successful tagging (delete_message_batch)
      "sqs:ChangeMessageVisibility", # more time for a slow model call (change_message_visibility_batch)
      "sqs:GetQueueAttributes",      # the start check: RedrivePolicy.maxReceiveCount == SQS_MAX_RECEIVES
    ]
    resources = [aws_sqs_queue.main.arn] # this queue only
  }

  # The DLQ: the drain only reads and deletes. It cannot send: nothing can put a message there but SQS itself.
  statement {
    sid       = "DeadLetterQueue"
    actions   = ["sqs:ReceiveMessage", "sqs:DeleteMessage"] # receive the failed message, delete it once the item is "failed"
    resources = [aws_sqs_queue.dlq.arn]                     # this queue only
  }

  # Bedrock, step 1: the inference profile itself.
  statement {
    sid       = "BedrockInferenceProfile"
    actions   = ["bedrock:InvokeModel"]     # Converse needs InvokeModel (not a separate permission)
    resources = [local.bedrock_profile_arn] # this one profile only
  }

  # Bedrock, step 2: the model behind the profile, in whichever EU region the profile picks,
  # and ONLY through the profile: a direct call of the model (or of any other model) is denied.
  statement {
    sid       = "BedrockModelThroughProfile"
    actions   = ["bedrock:InvokeModel"]
    resources = ["arn:aws:bedrock:*::foundation-model/${local.bedrock_model_id}"] # any region: the profile decides

    condition {
      test     = "StringEquals"                # an exact match
      variable = "bedrock:InferenceProfileArn" # set by Bedrock when the call came through a profile
      values   = [local.bedrock_profile_arn]   # our profile
    }
  }
}

# The template's shared module: the Pod Identity trust, the role, the policy and the association,
# the same way the platform's controllers and the helpdesk's External Secrets got theirs.
module "worker_role" {
  source = "../modules/pod-identity-role"

  name = "${var.project_name}-worker" # the IAM role's name

  permissions = {
    policies = {
      queue-and-bedrock = data.aws_iam_policy_document.worker.json # the policy above
    }
  }

  # Which pods get the role: the ServiceAccount "worker" in the app's namespace. The namespace does
  # not have to exist yet: the association is only a name, checked when a pod starts.
  association = {
    cluster_name    = var.cluster_name
    namespace       = local.app_namespace
    service_account = "worker" # the worker Deployment's ServiceAccount (phase E)
  }
}

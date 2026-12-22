# ==========================================================================================
# The queue of the AI tagging: the worker's dispatcher sends one message per feedback item, the
# worker's loop receives them and calls Bedrock. A message that fails maxReceiveCount times goes to
# the dead-letter queue (DLQ); the worker drains it and marks the item "failed" (apps/api, worker/drain.py).
# ==========================================================================================

# The dead-letter queue: where SQS moves a message after max_receives failed deliveries.
resource "aws_sqs_queue" "dlq" {
  name                      = "${var.project_name}-feedback-dlq" # the queue's name (the end of its URL)
  message_retention_seconds = 1209600                            # 14 days, the maximum: a failed message waits here for the drain or a person
  sqs_managed_sse_enabled   = true                               # encrypted at rest with the SQS-owned key: free, nothing to manage
}

# The main queue.
resource "aws_sqs_queue" "main" {
  name                       = "${var.project_name}-feedback" # the queue's name (the end of its URL)
  visibility_timeout_seconds = var.queue_visibility_seconds   # a received message is hidden this long (the worker also sets it on every receive)
  message_retention_seconds  = 86400                          # 1 day: an item stuck longer gets a new message anyway (QUEUE_STALE_MINUTES)
  receive_wait_time_seconds  = 20                             # long polling: an empty receive waits up to 20 s instead of returning at once (fewer, cheaper calls)
  sqs_managed_sse_enabled    = true                           # encrypted at rest with the SQS-owned key

  # After max_receives deliveries without a delete, SQS moves the message to the DLQ.
  # The worker checks this number against its SQS_MAX_RECEIVES at start and refuses to run if they differ.
  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.dlq.arn  # where the message goes
    maxReceiveCount     = var.queue_max_receives # after how many deliveries
  })
}

# Only the main queue may use the DLQ as its dead-letter queue: another queue cannot send its
# failures here by mistake. A separate resource, because inside aws_sqs_queue.dlq it would refer to
# the main queue, which refers to the DLQ: a cycle.
resource "aws_sqs_queue_redrive_allow_policy" "dlq" {
  queue_url = aws_sqs_queue.dlq.id # the DLQ (for SQS queues, id is the URL)

  redrive_allow_policy = jsonencode({
    redrivePermission = "byQueue"                # only the queues listed below
    sourceQueueArns   = [aws_sqs_queue.main.arn] # the main queue only
  })
}

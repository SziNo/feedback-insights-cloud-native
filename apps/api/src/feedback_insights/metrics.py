"""Prometheus metrics.

The `route` label is the route template (`/api/items/{item_id}`), never the raw
path: raw paths would create a new time series for every id and overload
Prometheus. Requests that match no route share the label "unmatched".
"""

from prometheus_client import Counter, Histogram

HTTP_REQUESTS = Counter(
    "http_requests_total",
    "HTTP requests handled, by method, route template and status code.",
    ["method", "route", "status"],
)

HTTP_REQUEST_DURATION = Histogram(
    "http_request_duration_seconds",
    "Time to handle an HTTP request, by method and route template.",
    ["method", "route"],
    buckets=(0.005, 0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
)

# Login attempts by result (ok, bad_credentials, ip_limited): a jump in failures
# is the first sign of password guessing.
AUTH_LOGINS = Counter(
    "auth_logins_total",
    "Login attempts, by result.",
    ["result"],
)

# Imported rows by result (new, duplicate, invalid): a file that is mostly
# duplicates or invalid rows shows up here before anyone complains.
IMPORT_ROWS = Counter(
    "import_rows_total",
    "Rows of CSV imports, by result.",
    ["result"],
)

# Exports, counted; who exported what is in the export_log table.
EXPORTS = Counter(
    "exports_total",
    "CSV exports of the feedback list.",
)

# Changes people made to the AI's tags, by field (sentiment, urgency, topic): a
# field corrected often is where the prompt needs work. The details are in the
# tag_correction table.
TAG_CORRECTIONS = Counter(
    "tag_corrections_total",
    "Tag changes made by people, by field.",
    ["field"],
)

# Items an admin put back for tagging again: each costs a provider call share.
REPROCESSED_ITEMS = Counter(
    "reprocessed_items_total",
    "Feedback items put back for tagging by a reprocessing.",
)

# --- the worker ----------------------------------------------------------------

# Items the worker handled, by result: done (tagged), retry (an error, the
# message comes back), skipped (nothing to do: already done, reviewed by a
# person, or gone), busy (another worker holds it), failed (the dead-letter queue
# gave up on it).
WORKER_ITEMS = Counter(
    "worker_items_total",
    "Feedback items handled by the worker, by result.",
    ["result"],
)

WORKER_BATCH_DURATION = Histogram(
    "worker_batch_duration_seconds",
    "Time to handle one received batch: claim, tag, write.",
    buckets=(0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0, 120.0),
)

# One observation per provider call (one batch of items): with Bedrock (A6) this
# is the model's latency, the slowest part of the worker.
PROVIDER_CALL_DURATION = Histogram(
    "provider_call_duration_seconds",
    "Time of one provider call (one batch of items), by provider model.",
    ["model"],
    buckets=(0.01, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0, 60.0),
)

# Tokens the provider calls used, by model and direction (input, output): the
# cost of tagging, since Bedrock bills per token.
PROVIDER_TOKENS = Counter(
    "provider_tokens_total",
    "Tokens used by provider calls, by model and direction.",
    ["model", "direction"],
)

# Retried Bedrock attempts, by reason (ThrottlingException, network, ...). A
# steady rise of throttling means the account's quota is too small for the load.
PROVIDER_RETRIES = Counter(
    "provider_retries_total",
    "Retried provider attempts within one call, by model and reason.",
    ["model", "reason"],
)

# Failed queue calls, by operation (send, receive, delete, ...). A steady rise
# means SQS is unreachable or a permission is missing.
QUEUE_ERRORS = Counter(
    "queue_errors_total",
    "Failed calls to the message queue, by operation.",
    ["operation"],
)

# Messages the dispatcher sent, by kind: new (first message of an item) or stale
# (a new message for an item whose earlier one can no longer arrive).
DISPATCHED_ITEMS = Counter(
    "dispatcher_items_total",
    "Queue messages sent by the dispatcher, by kind.",
    ["kind"],
)

# Errors of a whole loop round (database or queue down, or a bug); the worker
# waits and tries again.
WORKER_LOOP_ERRORS = Counter(
    "worker_loop_errors_total",
    "Worker loop rounds that ended with an error.",
)

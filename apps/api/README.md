# Feedback Insights API

The backend: one Python package and one container image. The command decides what runs.

| Command                                           | What it runs                                                         | Phase |
| ------------------------------------------------- | -------------------------------------------------------------------- | ----- |
| `feedback-insights api`                           | the HTTP API on port 8080                                            | A1    |
| `feedback-insights migrate`                       | the database migrations (Alembic), then exits                        | A2    |
| `feedback-insights generate`                      | writes the sample CSV files (no database, local use)                 | A2    |
| `feedback-insights create-admin --username NAME`  | creates an admin (password from a prompt or `--password-stdin`)      | A3    |
| `feedback-insights cleanup`                       | deletes expired sessions and old failed-login rows (later a CronJob) | A3    |
| `feedback-insights import-csv FILE [--dry-run]`   | the API's CSV import from a file, without a login; prints the report | A4    |
| `feedback-insights eval [--sample N] [--seed S]`  | tags the sample files, compares with the ground truth (no database)  | A5    |
| `feedback-insights worker`                        | tags new items through the queue; health and metrics on port 8080    | A5    |
| `feedback-insights digest [--week D] [--weeks N]` | writes the weekly digest (a CronJob on Mondays); `--weeks` backfills | A7    |

## Endpoints

| Path                                 | What                                                                             |
| ------------------------------------ | -------------------------------------------------------------------------------- |
| `GET /healthz`                       | the process is alive; never checks the database                                  |
| `GET /readyz`                        | the database answers (`SELECT 1`); `503 {"status": "unavailable"}` otherwise     |
| `GET /metrics`                       | Prometheus metrics                                                               |
| `GET /api/docs`                      | the OpenAPI documentation                                                        |
| `POST /api/auth/login`               | log in (JSON only); sets the session cookie, returns the user and the CSRF token |
| `POST /api/auth/logout`              | end the session on the server                                                    |
| `GET /api/auth/me`                   | the logged-in user and the CSRF token (after a page reload)                      |
| `POST /api/auth/password`            | change one's own password; ends every other session                              |
| `GET /api/users`                     | admin: list users                                                                |
| `POST /api/users`                    | admin: create a user with a temporary password                                   |
| `PATCH /api/users/{id}`              | admin: change the role or disable/enable                                         |
| `POST /api/users/{id}/password`      | admin: set a new temporary password (also lifts a lock)                          |
| `POST /api/imports`                  | admin: import a CSV (`text/csv` body); `?dryRun=true` only checks and counts     |
| `GET /api/imports`                   | admin: the import jobs, newest first, paged                                      |
| `GET /api/imports/{id}`              | admin: one import job with its row errors                                        |
| `GET /api/feedback`                  | the list: filters, free-text search, sorting, paging                             |
| `GET /api/feedback/export.csv`       | the same list as a CSV file (every export is logged)                             |
| `GET /api/feedback/{id}`             | one item with its whole text and its topics                                      |
| `PUT /api/feedback/{id}/tags`        | correct the tags (sentiment, urgency, topics); the AI never changes them again   |
| `GET /api/feedback/{id}/corrections` | the item's corrections: who, when, from what to what                             |
| `GET /api/topics`                    | the fixed topic list, for the filter                                             |
| `GET /api/products`                  | the products that occur, for the filter                                          |
| `GET /api/tag-versions`              | the model and prompt versions that tagged the items, with counts                 |
| `POST /api/reprocess`                | admin: put selected items back for tagging; a dry run unless `confirm: true`     |
| `GET /api/digests`                   | the weekly digests, newest first (`?limit=`, default 12)                         |
| `GET /api/digests/{date}`            | the digest of the week that contains the date                                    |
| `GET /api/stats`                     | the dashboard's numbers for the list's filters (see below)                       |

`/healthz`, `/readyz` and `/metrics` are at the root on purpose: CloudFront forwards only `/api/*`, so they stay inside
the cluster.

Every error response has one shape:

```json
{
  "error": { "code": "not_found", "message": "Not Found", "requestId": "4f1c…" }
}
```

Every response carries an `X-Request-ID` header; the same id is in the request log line.

## Settings

Only environment variables; the app reads no file. A wrong value stops the start with one JSON line that names the
variable (never its value) and exit code 1.

| Variable               | Required | Default                     | Meaning                                                              |
| ---------------------- | -------- | --------------------------- | -------------------------------------------------------------------- |
| `DB_HOST`              | yes      |                             | MySQL host                                                           |
| `DB_PORT`              | no       | `3306`                      | MySQL port                                                           |
| `DB_NAME`              | yes      |                             | database name                                                        |
| `DB_USER`              | yes      |                             | database user                                                        |
| `DB_PASSWORD`          | yes      |                             | database password (from Secrets Manager on AWS)                      |
| `DB_TLS`               | no       | `false`                     | connect with TLS, verifying the certificate (RDS)                    |
| `DB_TLS_CA_PATH`       | no       | the system CA store         | path to a CA bundle, e.g. the RDS bundle                             |
| `TRUSTED_PROXY_CIDRS`  | no       | private and loopback ranges | comma list; `X-Forwarded-For` is believed only from these            |
| `COOKIE_SECURE`        | no       | `true`                      | send the session cookie over HTTPS only; `false` only for local http |
| `SESSION_IDLE_MINUTES` | no       | `120`                       | a session ends after this long without a request                     |
| `SESSION_MAX_HOURS`    | no       | `12`                        | a session ends this long after the login in any case                 |
| `IMPORT_MAX_BYTES`     | no       | `10485760` (10 MiB)         | the largest CSV an import accepts; `413 file_too_large` above it     |
| `IMPORT_MAX_ROWS`      | no       | `50000`                     | the most data rows in one CSV; `422 too_many_rows` above it          |
| `REPROCESS_MAX_ITEMS`  | no       | `5000`                      | the most items one reprocessing may put back; `422 too_many_items`   |
| `AI_PROVIDER`          | no       | `fake`                      | who tags the items: `fake` (free, local) or `bedrock` (paid)         |
| `MASK_PII`             | no       | `true`                      | mask e-mails and phone numbers before a text goes to the provider    |
| `AI_BATCH_SIZE`        | no       | `10`                        | items per provider call (1–20); the worker takes at most 10 at once  |
| `LOG_LEVEL`            | no       | `INFO`                      | `DEBUG`, `INFO`, `WARNING`, `ERROR`                                  |
| `PORT`                 | no       | `8080`                      | the HTTP port                                                        |

The worker needs these as well (the API does not: it never touches the queue):

| Variable                    | Required | Default | Meaning                                                                  |
| --------------------------- | -------- | ------- | ------------------------------------------------------------------------ |
| `SQS_QUEUE_URL`             | yes      |         | the main queue's URL                                                     |
| `SQS_DLQ_URL`               | yes      |         | the dead-letter queue's URL                                              |
| `AWS_REGION`                | yes      |         | the queues' region (and Bedrock's), e.g. `eu-west-1`                     |
| `SQS_VISIBILITY_SECONDS`    | no       | `120`   | how long a received message stays hidden; a batch must finish within it  |
| `SQS_MAX_RECEIVES`          | no       | `5`     | must equal the queue's `maxReceiveCount`; the worker checks it at start  |
| `QUEUE_STALE_MINUTES`       | no       | `30`    | an item stuck this long gets a new message; must exceed visibility × max |
| `DISPATCH_INTERVAL_SECONDS` | no       | `5`     | how often the dispatcher looks for new items                             |
| `AWS_ENDPOINT_URL_SQS`      | no       | AWS     | botocore's own variable: only for ElasticMQ (`http://elasticmq:9324`)    |

With `AI_PROVIDER=bedrock` (the worker and the eval; the api too, for the reprocessing estimate: give it the worker's
values):

| Variable                        | Required | Default                    | Meaning                                                |
| ------------------------------- | -------- | -------------------------- | ------------------------------------------------------ |
| `AWS_REGION`                    | yes      |                            | the source Region of the calls, e.g. `eu-west-1`       |
| `BEDROCK_MODEL_ID`              | no       | `eu.amazon.nova-lite-v1:0` | the model, as an inference profile                     |
| `BEDROCK_READ_TIMEOUT_SECONDS`  | no       | `30`                       | how long one attempt may wait for the answer           |
| `BEDROCK_CALL_BUDGET_SECONDS`   | no       | `90`                       | one call, every retry included, ends within this       |
| `BEDROCK_PRICE_INPUT_PER_MTOK`  | no       | `0.078`                    | USD per million input tokens, only for the eval's cost |
| `BEDROCK_PRICE_OUTPUT_PER_MTOK` | no       | `0.312`                    | USD per million output tokens, likewise                |

The provider is model-independent. **Claude Haiku 4.5** works too: an account owner first submits Anthropic's use
case form once (Bedrock console, model catalog, an Anthropic model), then set
`BEDROCK_MODEL_ID=eu.anthropic.claude-haiku-4-5-20251001-v1:0` and the prices to `1.10` / `5.50`. Nova Lite is the
default because it needs no such form.

The worker refuses to start unless `SQS_VISIBILITY_SECONDS` ≥ `BEDROCK_CALL_BUDGET_SECONDS` + 30, so a message is never
delivered again while its first provider call still runs (the defaults fit exactly: 90 + 30 = 120).

Credentials come only from boto3's default chain (Pod Identity on the platform); the app reads no key. For ElasticMQ,
which ignores the signature but still needs a signed request, compose sets dummy `AWS_ACCESS_KEY_ID` and
`AWS_SECRET_ACCESS_KEY` values for the local worker only.

## Login and roles

There is no public sign-up. The first admin is created on the command line; admins create every other user with a
temporary password, which the user must replace at the first login (until then every endpoint except `me`, `logout`
and `password` answers `403 password_change_required`).

| Role      | May                                                                   |
| --------- | --------------------------------------------------------------------- |
| `analyst` | read, filter, search, export; correct tags                            |
| `admin`   | everything an analyst may, plus import, reprocessing, user management |

- **Session:** a random token in the `fi_session` cookie (`HttpOnly`, `Secure`, `SameSite=Lax`, `Path=/api`). The
  database keeps only its SHA-256. Logout, a password change and disabling a user end sessions at once.
- **CSRF:** every request except GET/HEAD/OPTIONS must send the session's token in `X-CSRF-Token` (from the login
  response or `GET /api/auth/me`). Login accepts only `application/json`.
- **Passwords:** argon2id; 12–128 characters, not the username.
- **Failed logins:** 5 wrong passwords lock an account for 15 minutes; 20 failures from one client IP in 15 minutes
  give `429` with `Retry-After`. Every failure answers the same `401 invalid_credentials`.

> **Before going live on the platform:** the per-IP limit is only right if the app sees each client's real IP through
> CloudFront, the load balancer and the ingress (`X-Forwarded-For`, `TRUSTED_PROXY_CIDRS`). If every request seemed to
> come from the same proxy address, 20 failed logins by anyone would block everybody. Check it in the platform's live
> test: two different clients must appear with different `ip` values in the request log.

The first admin:

```bash
docker compose run --rm migrate create-admin --username admin           # asks for the password
printf '%s\n' "$PASSWORD" | feedback-insights create-admin --username admin --password-stdin
```

## Import

An admin sends the CSV itself as the request body (`Content-Type: text/csv`); the format is in
[`sample-data/README.md`](sample-data/README.md). The answer is a report: how many rows were new, duplicates or
invalid, and the first 100 row errors (line, `externalId`, `code`, `message`).

```bash
curl -b cookies.txt -H "X-CSRF-Token: $CSRF" -H 'Content-Type: text/csv' \
  --data-binary @feedback.csv 'localhost:8080/api/imports?dryRun=true&filename=feedback.csv'
```

- **Preview:** `?dryRun=true` checks everything and counts, but writes nothing (`200`, no job). The real import
  (`201`) checks the whole file again: the database may have changed in between, so only its report counts.
- **A refused file** (not UTF-8, a wrong header, too big, too many rows, broken CSV) gives `422` with one error code
  and writes nothing. **A bad row** is skipped and reported; the other rows are imported.
- **Duplicates:** an item with an `external_id` is the same item as an earlier one with that id (case does not
  matter); an item without one is a duplicate if its channel, time, product and text are all the same.
- **One import at a time** (a MySQL `GET_LOCK`): a second one meanwhile gets `409 import_in_progress`.
- **All or nothing:** the new items and the job's counts are written in one transaction; an import that fails half
  way leaves no items and a `failed` job.

From the command line (e.g. the sample data in compose; the image does not contain `sample-data/`, so it is mounted):

```bash
docker compose run --rm -v ./apps/api/sample-data:/data:ro migrate import-csv /data/feedback.csv
```

> **Before going live on the platform:** try a 10 MiB upload through the whole chain (CloudFront, the VPC origin,
> Envoy). Each of them has its own body-size limit and timeout; the app's `IMPORT_MAX_BYTES` only helps if the
> request reaches it.

## List, search, export

`GET /api/feedback` and `GET /api/feedback/export.csv` take the same parameters, so an export is exactly the list.

| Parameter                                              | Meaning                                                                                                                  |
| ------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------ |
| `from`, `to`                                           | `received_at` from (inclusive) and before (exclusive); a time without a zone is UTC                                      |
| `channel`, `product`, `sentiment`, `urgency`, `status` | repeatable: any of the given values                                                                                      |
| `topic`                                                | repeatable: items with any of these topics                                                                               |
| `humanReviewed`                                        | `true` or `false`                                                                                                        |
| `modelId`, `promptVersion`                             | repeatable: items tagged by these models or prompt versions                                                              |
| `mismatch`                                             | `true`: 4–5 stars with a negative sentiment, or 1–2 stars with a positive one                                            |
| `q`                                                    | words in the text (MySQL FULLTEXT): every word must occur, each as a prefix                                              |
| `sort`                                                 | `-receivedAt` (default), `receivedAt`, `rating`, `-rating`, `sentimentScore`, `-sentimentScore`, `relevance` (needs `q`) |
| `page`, `pageSize`                                     | paging; `pageSize` at most 100 (list only)                                                                               |

- **Search:** only letters and digits are used; words shorter than three letters and MySQL's stopwords (`the`, `is`,
  ...) are dropped, because the index does not contain them. A search with no usable word gives `422 bad_search`.
- **Export:** UTF-8 with a BOM (Excel opens it right), `\r\n` line ends. A text cell that starts with `=`, `+`, `-`,
  `@`, a tab or a carriage return gets a `'` in front, so a spreadsheet does not run it as a formula. Every export is
  written to `export_log` (who, which filters, how many rows) and to the `audit` log.

## Dashboard numbers

`GET /api/stats` takes the list's filter parameters (the same dependency, the same SQL conditions) and one more,
`bucket` (`auto`, `day` or `week`). Every number is what the list shows for the same filter with one condition added,
so a dashboard tile or bar can open the list, and the list's total is the number that was clicked (a test compares
them for ten filters).

| Field               | Meaning                                                                                                              |
| ------------------- | -------------------------------------------------------------------------------------------------------------------- |
| `kpis`              | `total`; `tagged` (`status=done`); `negative`; `highUrgency`; `mismatch`; `humanReviewed`                            |
| `bucket`            | the one used: `auto` is `week` for a range over 90 days, else `day`                                                  |
| `sentimentOverTime` | one point per UTC day or week (from Monday), empty ones as zeros: `positive`, `neutral`, `negative`, `untagged`      |
| `topics`            | every topic with items, the most mentioned first, with its sentiment split; with a `topic` filter, only those topics |

The range is the filter's `from`/`to`, or else the first and last matching item. Daily points over more than 366 days
or weekly points over more than 520 weeks give `422 range_too_long`.

## Corrections

`PUT /api/feedback/{id}/tags` (analysts and admins) takes the whole tag set as the person leaves it:

```json
{
  "sentiment": "negative",
  "urgency": "high",
  "topics": ["delivery", "returns"]
}
```

- Zero to three topics, each once; the summary is not a tag and is refused. The answer is the item, as stored.
- Only the differences are written, one row each in `tag_correction` (who, when, field, old and new value, and the
  `model_id` and `prompt_version` whose tag was replaced). Sending the same tags again changes nothing.
- The item becomes `humanReviewed`: the worker never overwrites it, and a reprocessing never selects it. A `new`,
  `queued` or `failed` item becomes `done` (it now has tags).
- A topic the AI set and the person kept stays `source: ai` with its confidence; an added one is `source: human`.
- A changed sentiment clears `sentimentScore`: the AI's score belonged to the AI's sentiment.

## Reprocessing

After a new prompt or model, an admin puts the items of the old version back for tagging. `POST /api/reprocess` takes
the list's filters as JSON (plural names: `channels`, `topics`, `modelIds`, `promptVersions`, `from`, `to`, `q`, ...)
and `confirm`:

```text
# a dry run: how many, and what it would cost with the configured provider
{"promptVersions": ["bedrock-2"]}
# -> {"confirmed": false, "count": 1200, "maxItems": 5000, "estimate": {"calls": 120, "costUsd": 0.0468, ...}}
{"promptVersions": ["bedrock-2"], "confirm": true}
# -> {"confirmed": true, "count": 1198, ...}   the items that really went back
```

- Only `done` and `failed` items that no person reviewed are ever selected, in the dry run too, so its estimate is
  for exactly those items. Items in flight are left alone; their tags arrive anyway.
- The confirmed run selects again under row locks and returns the number it really put back (an item may have been
  corrected since the dry run). Over `REPROCESS_MAX_ITEMS` it is refused (`422 too_many_items`) and the dry run gives
  no estimate.
- One reprocessing at a time (a MySQL `GET_LOCK`, across every api copy): a second gets `409 reprocess_busy`.
- The items go back to `new`, the worker's outbox; the dispatcher and the worker do the rest, and the old tags stay
  visible until the new ones are written. Every run is written to `reprocess_log` and the `audit` log.
- `GET /api/tag-versions` lists the versions with their item counts and how many a reprocessing would take.

## The weekly digest

`feedback-insights digest` writes what changed in a week (Monday to Sunday, UTC, by `received_at`) into
`weekly_digest`: the numbers as JSON and a few sentences, for example

```text
Week of 24 Nov 2025: 89 feedback items, 89 tagged.
Sentiment: 54% negative, 26% positive; negative up 3 points on the 4-week average (51%).
Delivery up 118.8%: 42 items against an average of 19.2 (71% of them negative).
```

- Each week is compared with the average of the four weeks before it; weeks before the first item are not counted.
  A topic is mentioned only with at least 10 items and a change of at least 20 %; at most three of them.
- Only tagged items count, with a person's corrections; under 90 % tagged, the text says the week is not finished.
- Running it again rewrites the same weeks (the latest data wins), so a CronJob that runs twice is harmless.
- **The sentences come from templates, not from a model.** The brief planned an AI-written digest; it is
  deliberately postponed to the optional A10 (see the notes, A7).

```bash
docker compose run --rm migrate digest --week 2026-11-29 --weeks 78   # backfill the sample's 18 months
```

## AI tagging

A provider gives each item a sentiment (with a score from −1 to 1), an urgency, zero to three topics from the fixed
list (each with a confidence) and a one-line summary. The schema is `ai/schema.py`; the values come from
`vocabulary.py`, so a provider cannot answer with anything the database refuses. Every item of a batch is checked on
its own: a missing or invalid answer fails that item only.

- **Providers:** `fake` (keyword-based, deterministic, free; for local runs and the tests) and `bedrock` (Amazon Nova
  Lite by default, or Claude Haiku 4.5, through the Converse API; one call per batch of up to 10, a forced tool whose
  schema is built from `ItemTags`, with only the JSON Schema keywords every model accepts).
- **The texts are data, not instructions:** they travel only in the user message, as JSON inside `<items>` tags; the
  system prompt says so, and the only way to answer is the tool. The eval's `injection` rows measure how well this
  holds.
- **Item errors have a kind** (`missing_item`, `extra_field`, `invalid_enum`, `bad_length`, `cut_off`, `no_tool`, …),
  then the field paths, never a value: `invalid_enum: sentiment`. The provider's warning and the worker's
  `batch processed` line count them (`errorKinds`); the eval report lists the failed items with their kind.
- **Retries** (bedrock): throttling, timeouts and 5xx errors are retried with exponential backoff (full jitter, at most
  20 s per wait), but only while the call still fits into `BEDROCK_CALL_BUDGET_SECONDS`. Access denied, an unknown
  model or a validation error is not retried: the worker puts the batch back, backs off, and after three such
  refusals in a row its `/readyz` answers `503 provider unavailable`.
- **The star rating is never sent:** the mismatch list compares the stars with the sentiment read from the text.
- **Masking** (`MASK_PII`, on by default): e-mail addresses become `[email]`, phone numbers `[phone]`, before the text
  leaves the app. The database keeps the original. Turning it off logs a warning at start.

> **Limits of the masking:** two regular expressions. A phone number is only recognised when it starts with `+` or `0`
> (international, or a national trunk prefix as in the UK); a North American `415-555-1234` is not masked, nor a
> number written with dots. Names, postal addresses and account numbers are not masked at all. It fits the sample
> data; real data, especially from other countries, needs more than this.

**Eval:** `feedback-insights eval` tags `feedback.csv` and compares the tags with `ground_truth.csv`: precision,
recall and F1 per topic (micro and macro), sentiment and urgency accuracy with confusion matrices, and the same split
by the item's kind (`normal`, `mismatch`, `injection`, `pii`). It reads files only and writes nothing. The `fake`
provider shares the generator's vocabulary, so its high score is not a benchmark; only a real model's numbers say
something.

```bash
uv run feedback-insights eval --sample 500 --seed 1      # one JSON report on stdout
docker compose run --rm -v ./apps/api/sample-data:/data:ro migrate eval --data-dir /data
```

`--split dev|test` draws the sample from one of two fixed, disjoint halves of the 4,000 items: tune a prompt on
`dev`, report the numbers of `test`, run once. With a paid provider the command is guarded:

- `--sample N` is required, with N at most 1,000;
- without `--yes` nothing is called: it prints the estimated calls, tokens and cost and exits;
- with `--yes` the report adds the real `usage` (calls, input and output tokens) and `costUsd`.

```bash
# from your own terminal, with your own AWS credentials (default chain); estimate first:
AI_PROVIDER=bedrock AWS_REGION=eu-west-1 uv run feedback-insights eval --split dev --sample 50 --seed 1
# then the same with --yes to really call Bedrock
```

**Final numbers** (Nova Lite, prompt `bedrock-3`, the `test` half, 500 items, run once): topics micro F1 0.886,
sentiment accuracy 0.904, urgency accuracy 0.798 (`high` recall 0.64, precision 0.58), 1 item error, $0.019. The
dev runs, the comparison and the known limits are in `docs/project-notes.md` (A6).

With Nova Lite the estimate is about $0.04 per 1,000 items (about 1,970 input and 800 output tokens per call of 10
items, calibrated on the paid runs; at $0.078 and $0.312 per million); with Haiku 4.5 about $0.70. The prices are not from an official page (AWS's
pricing page cannot be read by a program), so the real cost is checked in Cost Explorer.

## The worker

`feedback-insights worker` runs one loop in one thread; several copies share the work through the queue.

1. **Drain** (every 30 s): messages in the dead-letter queue mark their item `failed` (`last_error`), but only if it is
   still `queued` or `processing` and no person reviewed it.
2. **Dispatch** (every `DISPATCH_INTERVAL_SECONDS`): up to 500 `new` items, and items stuck in `queued` or
   `processing` for `QUEUE_STALE_MINUTES`, get a message each (`{"feedbackId": 123}`) and become `queued`. The rows
   are picked with `FOR UPDATE SKIP LOCKED`, so two workers never pick the same item.
3. **Receive and process:** up to 10 messages (5 s long poll). Each item is claimed (`processing`), the batch is
   tagged in one provider call, the tags are written (`done`), and the messages are deleted.

SQS delivers a message at least once, so the item's row decides, never the message:

| The item is ...                                    | The worker ...                                                |
| -------------------------------------------------- | ------------------------------------------------------------- |
| `queued`                                           | claims and tags it                                            |
| `processing`, claimed at least the visibility ago  | takes it over (the worker that held it died)                  |
| `processing`, claimed more recently                | leaves the message; it comes back later and finds it done     |
| `done`, `failed`, `new`, reviewed, or deleted      | deletes the message                                           |
| tagged with an error (or the provider call failed) | sets it back to `queued` with `last_error`; the message stays |

A person's topics are never touched; a review made while the provider runs wins. After `SQS_MAX_RECEIVES` failed
deliveries SQS moves the message to the dead-letter queue, and the drain marks the item `failed`.

- **Health:** `GET /healthz` (the loop started a round in the last `SQS_VISIBILITY_SECONDS` + 60 s), `GET /readyz`
  (the database answers, and the provider has not refused three batches in a row), `GET /metrics`, on `PORT` (8080;
  8081 on the host in compose).
- **Start check:** the worker reads the main queue's redrive policy and refuses to start if `maxReceiveCount` differs
  from `SQS_MAX_RECEIVES`.
- **Shutdown:** on SIGTERM the batch in hand is finished, messages received after the signal are handed back
  (visibility 0), and the worker exits; within about 10 seconds even when the database hangs.
- **Errors:** a database or queue outage does not stop the loop; it waits 1, 2, 4 ... up to 30 seconds and goes on.

> **IAM for the platform:** the worker's Pod Identity role needs, on the main queue, `sqs:SendMessage`,
> `sqs:ReceiveMessage`, `sqs:DeleteMessage`, `sqs:ChangeMessageVisibility` and `sqs:GetQueueAttributes` (the start
> check); on the dead-letter queue `sqs:ReceiveMessage` and `sqs:DeleteMessage`. The API's role needs no SQS permission.

## Database

Eleven tables.

| Table            | What                                                                                                                                                                  |
| ---------------- | --------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `feedback`       | one item: channel, product, text, `received_at` (UTC), `rating`; its status, `status_changed_at` and `last_error`; the AI's tags with `model_id` and `prompt_version` |
| `topic`          | the fixed topic list (10 rows, written by the migration)                                                                                                              |
| `app_user`       | a user: username, argon2id hash, role, active, must change password, failed-login counter and lock                                                                    |
| `user_session`   | a logged-in browser: SHA-256 of the token, CSRF token, idle and absolute expiry, IP, user agent                                                                       |
| `login_failure`  | one failed login by client IP, for the per-IP limit                                                                                                                   |
| `feedback_topic` | an item's topics, each with `source` (`ai` or `human`) and the AI's `confidence`                                                                                      |
| `import_job`     | one CSV import: who, from where (`api`/`cli`), status, the counts and the first 100 row errors                                                                        |
| `export_log`     | one export: who, the filters, how many rows                                                                                                                           |
| `tag_correction` | one change a person made to an item's tags: who, when, field, old and new value, the model and prompt whose tag was replaced                                          |
| `reprocess_log`  | one reprocessing: who, the filters, how many items went back, the estimated cost                                                                                      |
| `weekly_digest`  | one week's digest (unique on `week_start`): the numbers as JSON, the text                                                                                             |

The fixed values (channels, statuses, sentiments, urgencies, topics) are in `vocabulary.py`; the columns are `VARCHAR`
with a `CHECK` constraint, so the database itself refuses anything else. All times are UTC: every connection sets its
session time zone to `+00:00`.

**Migrations** run only with `feedback-insights migrate` (a Kubernetes Job on the platform, a one-off service in
compose), never at app start. A MySQL lock (`GET_LOCK`) makes a second run wait for the first. A new migration:

```bash
cd apps/api
# change models.py, then, against a database at the current head:
uv run --env-file .env alembic revision --autogenerate --rev-id 0006 -m "what changed"
# read and tidy the generated file; the tests check that models and migrations agree
```

## Sample data

`feedback-insights generate` writes `sample-data/`: the import CSV, its ground truth and a deliberately broken CSV.
Seeded and reproducible; the files and their columns are described in [`sample-data/README.md`](sample-data/README.md).

```bash
uv run feedback-insights generate                      # seed 42, end date 2026-11-30, 4,000 items
uv run feedback-insights generate --seed 7 --count 500 --end-date 2026-05-31 --out-dir /tmp/other
```

## Logs

JSON, one object per line, on stdout. Every line has `time`, `level`, `logger`, `message`.

The request log (`"logger": "http.request"`) is the basis of the Grafana dashboards; its fields are a contract:

| Field        | Example         |
| ------------ | --------------- |
| `method`     | `GET`           |
| `path`       | `/api/feedback` |
| `status`     | `200`           |
| `durationMs` | `12.4`          |
| `ip`         | `203.0.113.10`  |
| `requestId`  | `4f1c…`         |

`/healthz` and `/metrics` are not logged (probes and scrapes would bury the real traffic); they are still counted in
the metrics.

## Metrics

| Metric                          | Labels                                           |
| ------------------------------- | ------------------------------------------------ |
| `http_requests_total`           | `method`, `route`, `status`                      |
| `http_request_duration_seconds` | `method`, `route`                                |
| `auth_logins_total`             | `result` (`ok`, `bad_credentials`, `ip_limited`) |
| `import_rows_total`             | `result` (`new`, `duplicate`, `invalid`)         |
| `exports_total`                 |                                                  |
| `tag_corrections_total`         | `field` (`sentiment`, `urgency`, `topic`)        |
| `reprocessed_items_total`       |                                                  |

The worker's own (on its port 8080):

| Metric                           | Labels                                                     |
| -------------------------------- | ---------------------------------------------------------- |
| `worker_items_total`             | `result` (`done`, `retry`, `skipped`, `busy`, `failed`)    |
| `worker_batch_duration_seconds`  |                                                            |
| `provider_call_duration_seconds` | `model`                                                    |
| `provider_tokens_total`          | `model`, `direction` (`input`, `output`)                   |
| `provider_retries_total`         | `model`, `reason` (`ThrottlingException`, `network`, ...)  |
| `dispatcher_items_total`         | `kind` (`new`, `stale`)                                    |
| `queue_errors_total`             | `operation` (`send_message_batch`, `receive_message`, ...) |
| `worker_loop_errors_total`       |                                                            |

`route` is the route template (`/api/items/{item_id}`), or `unmatched`, never the raw path.

## Run it

With Docker, from the repository root (MySQL, ElasticMQ, the API and the worker):

```bash
cp .env.example .env        # then change the passwords
docker compose up --build   # migrate runs once, then the api and the worker start
curl localhost:8080/readyz  # the api
curl localhost:8081/healthz # the worker
```

Without Docker for the API (needs [uv](https://docs.astral.sh/uv/) and a MySQL, e.g. the compose one):

```bash
cd apps/api
cp .env.example .env
uv run --env-file .env feedback-insights migrate
uv run --env-file .env feedback-insights api
# the worker, with the compose ElasticMQ (uncomment the worker lines in .env first):
uv run --env-file .env feedback-insights worker
```

## Test it

The tests run against a real MySQL 9.7, the same version as production, and the queue tests against a real ElasticMQ
(visibility, redelivery and the dead-letter queue are not imitated; the worker's database tests use a recording queue
that lives in `tests/`, not in the image):

```bash
docker run -d --name feedback-insights-test-mysql -p 3307:3306 \
  -e MYSQL_ROOT_PASSWORD=test-only-password -e MYSQL_DATABASE=feedback_test mysql:9.7
docker run -d --name feedback-insights-test-elasticmq -p 9325:9324 softwaremill/elasticmq-native:1.7.1
export TEST_DATABASE_URL='mysql+pymysql://root:test-only-password@127.0.0.1:3307/feedback_test'
export TEST_SQS_ENDPOINT=http://127.0.0.1:9325

cd apps/api
uv sync
uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest
```

**The OpenAPI document.** `openapi.json` in this folder is a snapshot of the API's OpenAPI document; the frontend
generates its TypeScript types from it. A test fails when it no longer matches the code. After a change to a route or a
model, write it again, then regenerate the frontend's types:

```bash
uv run python -m feedback_insights.openapi_doc   # rewrites apps/api/openapi.json
cd ../frontend && npm run gen:api                 # rewrites src/api/schema.ts
```

Without `TEST_DATABASE_URL` or `TEST_SQS_ENDPOINT` those tests are skipped locally; in CI they fail instead, so they
can never be skipped silently.

The image's smoke test, for the api, the worker and the digest command (read-only filesystem, UID 10001, JSON logs,
graceful shutdown; the worker against ElasticMQ; the digest's exit code 1 when the database hangs):

```bash
docker build -t feedback-insights-api:dev apps/api
apps/api/scripts/smoke-test.sh feedback-insights-api:dev
```

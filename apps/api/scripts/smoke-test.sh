#!/usr/bin/env bash
# Smoke test of the built image, the way the platform will run it:
# read-only root filesystem, a writable /tmp only, no capabilities.
#
# Checks, for the api: it starts and answers /healthz; it runs as UID 10001; its
# logs are JSON; on SIGTERM it finishes a request in flight and exits within 25
# seconds. The digest command gives up on a hanging database with exit 1 and a
# JSON log. For the worker: it passes its start check against ElasticMQ, answers
# /healthz while the database hangs, logs JSON, and stops within 25 seconds.
#
# Usage: scripts/smoke-test.sh <image>   (needs docker, curl, python3)
set -euo pipefail

IMAGE="${1:?usage: $0 <image>}"
PREFIX="fi-smoke-$$"
NET="$PREFIX-net"
PORT="${SMOKE_PORT:-18080}"
WORKER_PORT="${SMOKE_WORKER_PORT:-18081}"
ELASTICMQ_IMAGE="softwaremill/elasticmq-native:1.7.1@sha256:e4580ab9ad1bd5cd37b4ba04911bc5ccc8cd2d9ab4de56ece65acee71c24e05c"
# The queues (and the redrive policy) the worker checks at start; next to this script.
ELASTICMQ_CONF="$(cd "$(dirname "$0")" && pwd)/elasticmq.conf"

cleanup() {
  docker rm -f "$PREFIX-app" "$PREFIX-db" "$PREFIX-worker" "$PREFIX-mq" >/dev/null 2>&1 || true
  docker network rm "$NET" >/dev/null 2>&1 || true
}
trap cleanup EXIT

fail() {
  echo "FAIL: $*" >&2
  docker logs "$PREFIX-app" >&2 || true
  docker logs "$PREFIX-worker" >&2 || true
  exit 1
}

docker network create "$NET" >/dev/null

# A "database" that accepts the connection and never answers: /readyz then waits
# for the driver's read timeout (10 s), which gives us a request in flight when
# the SIGTERM arrives. A real MySQL would answer too fast to test the drain.
docker run -d --name "$PREFIX-db" --network "$NET" --entrypoint python "$IMAGE" -c '
import socket
s = socket.socket(); s.bind(("0.0.0.0", 3306)); s.listen()
conns = []
while True:
    conns.append(s.accept()[0])
' >/dev/null

docker run -d --name "$PREFIX-app" --network "$NET" \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  -p "127.0.0.1:$PORT:8080" \
  -e DB_HOST="$PREFIX-db" -e DB_NAME=smoke -e DB_USER=smoke -e DB_PASSWORD=smoke-only \
  "$IMAGE" >/dev/null

for _ in $(seq 1 40); do
  curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null && break
  sleep 0.5
done
curl -fs "http://127.0.0.1:$PORT/healthz" >/dev/null || fail "/healthz did not answer"
echo "ok: /healthz answers"

uid="$(docker exec "$PREFIX-app" id -u)"
[[ "$uid" == "10001" ]] || fail "runs as UID $uid, not 10001"
echo "ok: runs as UID 10001"

docker logs "$PREFIX-app" 2>&1 | while read -r line; do
  python3 -c 'import json, sys; json.loads(sys.argv[1])' "$line" || fail "not a JSON log line: $line"
done
echo "ok: log lines are JSON"

result_file="$(mktemp)"
curl -s -o /dev/null -w '%{http_code}' "http://127.0.0.1:$PORT/readyz" >"$result_file" &
curl_pid=$!
sleep 0.5

start=$(date +%s)
docker stop --time 30 "$PREFIX-app" >/dev/null # sends SIGTERM, then waits
elapsed=$(($(date +%s) - start))
wait "$curl_pid" || true

status="$(cat "$result_file")"
exit_code="$(docker inspect "$PREFIX-app" --format '{{.State.ExitCode}}')"
[[ "$status" == "503" ]] || fail "the request in flight got '$status', expected a finished 503"
[[ "$elapsed" -lt 25 ]] || fail "shutdown took ${elapsed}s (limit 25s)"
[[ "$exit_code" == "0" ]] || fail "exit code $exit_code after SIGTERM"
echo "ok: SIGTERM finished the request in flight and exited 0 after ${elapsed}s"

# --- the digest command ----------------------------------------------------------

# A CronJob: against the hanging "database" it must give up (the driver's read
# timeout), exit 1 so the Job shows a failure, and log only JSON.
start=$(date +%s)
set +e
digest_out="$(docker run --rm --network "$NET" \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  -e DB_HOST="$PREFIX-db" -e DB_NAME=smoke -e DB_USER=smoke -e DB_PASSWORD=smoke-only \
  "$IMAGE" digest --week 2026-11-23 2>&1)"
digest_code=$?
set -e
elapsed=$(($(date +%s) - start))
[[ "$digest_code" == "1" ]] || fail "digest exit code $digest_code, expected 1: $digest_out"
[[ "$elapsed" -lt 25 ]] || fail "digest took ${elapsed}s to give up (limit 25s)"
while read -r line; do
  python3 -c 'import json, sys; json.loads(sys.argv[1])' "$line" || fail "not a JSON log line: $line"
done <<<"$digest_out"
grep -q '"message": "digest failed"' <<<"$digest_out" || fail "no 'digest failed' log line"
echo "ok: digest exits 1 with a JSON log when the database hangs (${elapsed}s)"

# --- the worker ---------------------------------------------------------------

docker run -d --name "$PREFIX-mq" --network "$NET" \
  -v "$ELASTICMQ_CONF:/opt/elasticmq.conf:ro" "$ELASTICMQ_IMAGE" >/dev/null
for _ in $(seq 1 40); do
  docker exec "$PREFIX-mq" wget -q -O /dev/null "http://127.0.0.1:9324/?Action=ListQueues" 2>/dev/null && break
  sleep 0.5
done

# The same hanging "database" as above: every worker round waits for the
# driver's read timeout, so the SIGTERM arrives in the middle of a database call.
# The AWS keys are dummies for ElasticMQ, as in docker-compose.yml.
docker run -d --name "$PREFIX-worker" --network "$NET" \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges \
  -p "127.0.0.1:$WORKER_PORT:8080" \
  -e DB_HOST="$PREFIX-db" -e DB_NAME=smoke -e DB_USER=smoke -e DB_PASSWORD=smoke-only \
  -e SQS_QUEUE_URL=http://elasticmq:9324/000000000000/feedback \
  -e SQS_DLQ_URL=http://elasticmq:9324/000000000000/feedback-dlq \
  -e AWS_REGION=eu-west-1 -e AWS_ENDPOINT_URL_SQS="http://$PREFIX-mq:9324" \
  -e AWS_ACCESS_KEY_ID=local -e AWS_SECRET_ACCESS_KEY=local \
  "$IMAGE" worker >/dev/null

for _ in $(seq 1 40); do
  curl -fs "http://127.0.0.1:$WORKER_PORT/healthz" >/dev/null && break
  sleep 0.5
done
curl -fs "http://127.0.0.1:$WORKER_PORT/healthz" >/dev/null || fail "worker /healthz did not answer"
echo "ok: worker passed its start check and answers /healthz"

uid="$(docker exec "$PREFIX-worker" id -u)"
[[ "$uid" == "10001" ]] || fail "worker runs as UID $uid, not 10001"
echo "ok: worker runs as UID 10001"

sleep 1
start=$(date +%s)
docker stop --time 30 "$PREFIX-worker" >/dev/null
elapsed=$(($(date +%s) - start))
exit_code="$(docker inspect "$PREFIX-worker" --format '{{.State.ExitCode}}')"
[[ "$elapsed" -lt 25 ]] || fail "worker shutdown took ${elapsed}s (limit 25s)"
[[ "$exit_code" == "0" ]] || fail "worker exit code $exit_code after SIGTERM"
echo "ok: worker stopped on SIGTERM and exited 0 after ${elapsed}s"

docker logs "$PREFIX-worker" 2>&1 | while read -r line; do
  python3 -c 'import json, sys; json.loads(sys.argv[1])' "$line" || fail "not a JSON log line: $line"
done
docker logs "$PREFIX-worker" 2>&1 | grep -q '"message": "worker stopped"' || fail "no 'worker stopped' log line"
echo "ok: worker log lines are JSON"

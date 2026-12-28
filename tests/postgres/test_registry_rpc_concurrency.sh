#!/usr/bin/env bash
set -euo pipefail

: "${PGHOST:?PGHOST is required}"
: "${PGUSER:?PGUSER is required}"
: "${PGDATABASE:?PGDATABASE is required}"

run_concurrency_case() {
  local name="$1"
  local lock_key="$2"
  local sql="$3"
  local first_expected="$4"
  local replay_expected="$5"
  local app_name="registry-lock-holder-${name}"
  local holder_log
  local holder_pid
  local lock_ready=0
  local first_status
  local replay_status
  local started_ms
  local finished_ms
  local elapsed_ms

  first_status="$(psql -X -v ON_ERROR_STOP=1 -Atqc "SET ROLE service_role; ${sql}")"
  if [[ "$first_status" != "$first_expected" ]]; then
    echo "$name: expected first status $first_expected; got: $first_status" >&2
    exit 1
  fi

  holder_log="$(mktemp)"
  PGAPPNAME="$app_name" psql -X -v ON_ERROR_STOP=1 \
    -c "BEGIN; SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('$lock_key', 0)); SELECT pg_catalog.pg_sleep(2); COMMIT;" \
    >"$holder_log" 2>&1 &
  holder_pid=$!
  trap 'if kill -0 "$holder_pid" 2>/dev/null; then kill "$holder_pid" 2>/dev/null || true; wait "$holder_pid" 2>/dev/null || true; fi; rm -f "$holder_log"' EXIT

  for attempt in $(seq 1 50); do
    lock_ready="$(psql -X -Atqc "SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE a.application_name = '$app_name' AND l.locktype = 'advisory' AND l.granted;")"
    if [[ "$lock_ready" == "1" ]]; then break; fi
    sleep 0.1
  done
  if [[ "$lock_ready" != "1" ]]; then
    cat "$holder_log"
    echo "$name: lock holder did not acquire its advisory lock." >&2
    exit 1
  fi

  started_ms="$(date +%s%3N)"
  replay_status="$(PGOPTIONS='-c lock_timeout=5000ms' psql -X -v ON_ERROR_STOP=1 -Atqc "SET ROLE service_role; ${sql}")"
  finished_ms="$(date +%s%3N)"
  elapsed_ms=$((finished_ms - started_ms))
  wait "$holder_pid"

  if [[ "$replay_status" != "$replay_expected" ]]; then
    echo "$name: expected concurrent replay status $replay_expected; got: $replay_status" >&2
    exit 1
  fi
  if (( elapsed_ms < 1500 )); then
    echo "$name: replay did not wait for the in-flight request lock (elapsed ${elapsed_ms} ms)." >&2
    exit 1
  fi

  rm -f "$holder_log"
  trap - EXIT
  echo "$name concurrency verified: replay waited ${elapsed_ms} ms and returned $replay_status."
}

source_collection_id="60000000-0000-0000-0000-000000000099"
source_payload="pg_catalog.jsonb_build_object(
  'collection',pg_catalog.jsonb_build_object(
    'collection_id','$source_collection_id','source_id','concurrency_test_source',
    'source_kind','secondary','contract_version','1.0-draft','connector_version','concurrency-test',
    'started_at','2026-12-28T16:00:00Z','finished_at','2026-12-28T16:00:01Z',
    'status','success','coverage','partial','scope','{}'::jsonb,
    'field_coverage','{}'::jsonb,'counters','{}'::jsonb,'pagination','{}'::jsonb,
    'errors','[]'::jsonb,'warnings','[]'::jsonb
  ),
  'observations','[]'::jsonb
)"
run_concurrency_case "source" "source-collection:$source_collection_id" \
  "SELECT public.record_source_batch_v1($source_payload) ->> 'status';" "recorded" "already_recorded"

identity_request_id="60000000-0000-0000-0000-000000000098"
identity_payload="pg_catalog.jsonb_build_object(
  'request_id','$identity_request_id','entities','[]'::jsonb,
  'identity_links','[]'::jsonb,'source_lineages','[]'::jsonb
)"
run_concurrency_case "identity" "registry:$identity_request_id" \
  "SELECT public.record_identity_batch_v1($identity_payload) ->> 'status';" "recorded" "already_recorded"

resolution_request_id="60000000-0000-0000-0000-000000000097"
resolution_payload="pg_catalog.jsonb_build_object(
  'request_id','$resolution_request_id','decisions','[]'::jsonb,
  'decision_observations','[]'::jsonb
)"
run_concurrency_case "resolution" "registry:$resolution_request_id" \
  "SELECT public.record_resolution_batch_v1($resolution_payload) ->> 'status';" "recorded" "already_recorded"

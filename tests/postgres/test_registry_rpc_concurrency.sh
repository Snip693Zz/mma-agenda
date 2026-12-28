#!/usr/bin/env bash
set -euo pipefail

: "${PGHOST:?PGHOST is required}"
: "${PGUSER:?PGUSER is required}"
: "${PGDATABASE:?PGDATABASE is required}"

request_id="60000000-0000-0000-0000-000000000099"
payload="'{\"request_id\":\"$request_id\",\"entities\":[],\"identity_links\":[],\"source_lineages\":[]}'::jsonb"

initial_status="$(psql -X -v ON_ERROR_STOP=1 -Atqc "SET ROLE service_role; SELECT public.record_identity_batch_v1($payload) ->> 'status';")"
if [[ "$initial_status" != "recorded" ]]; then
  echo "Expected first empty identity batch to be recorded; got: $initial_status"
  exit 1
fi

holder_log="$(mktemp)"
PGAPPNAME=registry-rpc-lock-holder psql -X -v ON_ERROR_STOP=1 -c "BEGIN; SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('registry:' || '$request_id', 0)); SELECT pg_catalog.pg_sleep(2); COMMIT;" >"$holder_log" 2>&1 &
holder_pid=$!
cleanup() {
  if kill -0 "$holder_pid" 2>/dev/null; then
    kill "$holder_pid" 2>/dev/null || true
    wait "$holder_pid" 2>/dev/null || true
  fi
  rm -f "$holder_log"
}
trap cleanup EXIT

lock_ready=0
for attempt in $(seq 1 50); do
  lock_ready="$(psql -X -Atqc "SELECT count(*) FROM pg_locks l JOIN pg_stat_activity a ON a.pid = l.pid WHERE a.application_name = 'registry-rpc-lock-holder' AND l.locktype = 'advisory' AND l.granted;")"
  if [[ "$lock_ready" == "1" ]]; then
    break
  fi
  sleep 0.1
done
if [[ "$lock_ready" != "1" ]]; then
  cat "$holder_log"
  echo "The test lock holder did not acquire its advisory lock."
  exit 1
fi

started_ms="$(date +%s%3N)"
replay_status="$(PGOPTIONS='-c lock_timeout=5000ms' psql -X -v ON_ERROR_STOP=1 -Atqc "SET ROLE service_role; SELECT public.record_identity_batch_v1($payload) ->> 'status';")"
finished_ms="$(date +%s%3N)"
elapsed_ms=$((finished_ms - started_ms))
wait "$holder_pid"

if [[ "$replay_status" != "already_recorded" ]]; then
  echo "Expected concurrent replay to return already_recorded; got: $replay_status"
  exit 1
fi
if (( elapsed_ms < 1500 )); then
  echo "The replay did not wait for the in-flight request lock (elapsed ${elapsed_ms} ms)."
  exit 1
fi

echo "Registry RPC concurrency verified: duplicate request waited ${elapsed_ms} ms and returned already_recorded."

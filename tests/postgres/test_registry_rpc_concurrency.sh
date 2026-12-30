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

# Two sessions start while a third holds an advisory lock. Both must be observed waiting in
# pg_locks (PostgreSQL-level blocking, not a timing guess) before the holder releases the lock.
# Results are left in PAIR_OUT_A, PAIR_OUT_B, PAIR_RC_A, PAIR_RC_B, PAIR_ERR_A and PAIR_ERR_B.
run_blocked_pair() {
  local name="$1"
  local lock_key="$2"
  local sql_a="$3"
  local sql_b="$4"
  local app_name="registry-pair-holder-${name}"
  local holder_log out_a out_b err_a err_b holder_pid pid_a pid_b
  local lock_ready=0
  local waiting=0

  holder_log="$(mktemp)"; out_a="$(mktemp)"; out_b="$(mktemp)"; err_a="$(mktemp)"; err_b="$(mktemp)"
  PGAPPNAME="$app_name" psql -X -v ON_ERROR_STOP=1 \
    -c "BEGIN; SELECT pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('$lock_key', 0)); SELECT pg_catalog.pg_sleep(3); COMMIT;" \
    >"$holder_log" 2>&1 &
  holder_pid=$!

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

  psql -X -v ON_ERROR_STOP=1 -Atqc "SET ROLE service_role; ${sql_a}" >"$out_a" 2>"$err_a" &
  pid_a=$!
  psql -X -v ON_ERROR_STOP=1 -Atqc "SET ROLE service_role; ${sql_b}" >"$out_b" 2>"$err_b" &
  pid_b=$!

  for attempt in $(seq 1 50); do
    waiting="$(psql -X -Atqc "SELECT count(*) FROM pg_locks WHERE locktype = 'advisory' AND NOT granted;")"
    if [[ "$waiting" -ge 2 ]]; then break; fi
    sleep 0.1
  done
  if [[ "$waiting" -lt 2 ]]; then
    echo "$name: the two sessions were not both blocked on the PostgreSQL advisory lock (waiting=$waiting)." >&2
    kill "$pid_a" "$pid_b" 2>/dev/null || true
    exit 1
  fi

  PAIR_RC_A=0; wait "$pid_a" || PAIR_RC_A=$?
  PAIR_RC_B=0; wait "$pid_b" || PAIR_RC_B=$?
  wait "$holder_pid"
  PAIR_OUT_A="$(cat "$out_a")"; PAIR_OUT_B="$(cat "$out_b")"
  PAIR_ERR_A="$(cat "$err_a")"; PAIR_ERR_B="$(cat "$err_b")"
  rm -f "$holder_log" "$out_a" "$out_b" "$err_a" "$err_b"
}

assert_eq() {
  if [[ "$2" != "$3" ]]; then
    echo "$1: expected '$3'; got '$2'" >&2
    exit 1
  fi
}

query() {
  psql -X -v ON_ERROR_STOP=1 -Atqc "$1"
}

identity_expr() {
  local request_id="$1"
  local entity_id="$2"
  local decision_id="$3"
  local key="$4"
  cat <<EXPR
pg_catalog.jsonb_build_object(
  'request_id','$request_id',
  'entities',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object('id','$entity_id','entity_type','event')),
  'identity_links',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
    'decision_id','$decision_id','source_id','ufcalendar_rest','entity_type','event','external_id','$key',
    'organization_scope','ufc','canonical_entity_id','$entity_id','status','candidate',
    'basis','provider_stable_identifier_candidate',
    'evidence',pg_catalog.jsonb_build_object('kind','source_record_observation','reference','conc:$key:a',
      'references',pg_catalog.jsonb_build_array('conc:$key:a','conc:$key:b'),
      'observation_ids',pg_catalog.jsonb_build_array('conc-$key-a','conc-$key-b'),
      'source_id','ufcalendar_rest','external_id','$key','organization_scope','ufc'),
    'rule_version','concurrency-test','decided_at','2026-12-30T12:00:00Z')),
  'source_lineages','[]'::jsonb)
EXPR
}

source_collection_id="61000000-0000-0000-0000-000000000099"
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

# Real observations for the identity cases: keys 99101 to 99106, two field observations each.
conc_collection_id="61000000-0000-0000-0000-0000000000a0"
conc_source_payload="pg_catalog.jsonb_build_object(
  'collection',pg_catalog.jsonb_build_object(
    'collection_id','$conc_collection_id','source_id','ufcalendar_rest','source_kind','secondary',
    'contract_version','1.0-draft','connector_version','concurrency-test',
    'started_at','2026-12-30T12:00:00Z','finished_at','2026-12-30T12:00:01Z',
    'status','success','coverage','partial','scope','{}'::jsonb,
    'field_coverage','{}'::jsonb,'counters','{}'::jsonb,'pagination','{}'::jsonb,
    'errors','[]'::jsonb,'warnings','[]'::jsonb
  ),
  'observations',(SELECT pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object(
      'observation_id','conc-' || k.n || '-' || s.part,'collection_id','$conc_collection_id',
      'observation_kind','field_value','contract_version','1.0-draft','source_id','ufcalendar_rest',
      'source_kind','secondary','entity_type','event','external_id',k.n::text,'organization_scope','ufc',
      'field_path','event.title','raw_value',pg_catalog.to_jsonb('x'::text),
      'normalized_value',pg_catalog.to_jsonb('x'::text),'value_state','value',
      'observed_at','2026-12-30T12:00:01Z',
      'evidence',pg_catalog.jsonb_build_object('kind','fixture','reference','conc:' || k.n || ':' || s.part)))
    FROM pg_catalog.generate_series(99101, 99106) AS k(n)
    CROSS JOIN pg_catalog.unnest(ARRAY['a','b']) AS s(part))
)"
assert_eq "identity observations" \
  "$(query "SET ROLE service_role; SELECT public.record_source_batch_v1($conc_source_payload) ->> 'status';")" "recorded"

# Case 1: valid candidate batch, replay waits behind the in-flight request lock (as before, with real data).
id_request="61000000-0000-0000-0000-000000000098"
id_entity="61000000-0000-0000-0000-0000000000b1"
id_decision="61000000-0000-0000-0000-0000000000b2"
identity_payload="$(identity_expr "$id_request" "$id_entity" "$id_decision" 99101)"
run_concurrency_case "identity" "registry:$id_request" \
  "SELECT public.record_identity_batch_v1($identity_payload) ->> 'status';" "recorded" "already_recorded"
assert_eq "identity rows after replay" \
  "$(query "SELECT (SELECT count(*) FROM private.identity_link_decisions WHERE decision_id = '$id_decision') || ':' || (SELECT count(*) FROM private.canonical_entities WHERE id = '$id_entity') || ':' || (SELECT count(*) FROM private.registry_write_requests WHERE request_id = '$id_request');")" "1:1:1"

# Case 2: two simultaneous calls with the same request id produce one logical write.
same_request="61000000-0000-0000-0000-0000000000c0"
same_entity="61000000-0000-0000-0000-0000000000c1"
same_decision="61000000-0000-0000-0000-0000000000c2"
same_sql="SELECT public.record_identity_batch_v1($(identity_expr "$same_request" "$same_entity" "$same_decision" 99102)) ->> 'status';"
run_blocked_pair "same-request" "registry:$same_request" "$same_sql" "$same_sql"
assert_eq "same-request exit codes" "$PAIR_RC_A:$PAIR_RC_B" "0:0"
assert_eq "same-request statuses" "$(printf '%s\n%s\n' "$PAIR_OUT_A" "$PAIR_OUT_B" | sort | tr '\n' ',')" "already_recorded,recorded,"
assert_eq "same-request rows" \
  "$(query "SELECT (SELECT count(*) FROM private.identity_link_decisions WHERE decision_id = '$same_decision') || ':' || (SELECT count(*) FROM private.canonical_entities WHERE id = '$same_entity') || ':' || (SELECT count(*) FROM private.registry_write_requests WHERE request_id = '$same_request');")" "1:1:1"
echo "same-request concurrency verified: both sessions blocked in pg_locks, one logical write."

# Case 3: two different requests claim one canonical uuid with two UFCalendar keys. Both sessions block
# on the canonical-uuid advisory lock; exactly one wins and the loser leaves nothing behind.
claim_entity="61000000-0000-0000-0000-0000000000d0"
claim_req_a="61000000-0000-0000-0000-0000000000d1"
claim_dec_a="61000000-0000-0000-0000-0000000000d2"
claim_req_b="61000000-0000-0000-0000-0000000000d3"
claim_dec_b="61000000-0000-0000-0000-0000000000d4"
claim_sql_a="SELECT public.record_identity_batch_v1($(identity_expr "$claim_req_a" "$claim_entity" "$claim_dec_a" 99103)) ->> 'status';"
claim_sql_b="SELECT public.record_identity_batch_v1($(identity_expr "$claim_req_b" "$claim_entity" "$claim_dec_b" 99104)) ->> 'status';"
run_blocked_pair "canonical-claim" "identity-canonical:$claim_entity" "$claim_sql_a" "$claim_sql_b"
if [[ "$PAIR_RC_A" == "0" && "$PAIR_RC_B" != "0" ]]; then
  winner_out="$PAIR_OUT_A"; loser_err="$PAIR_ERR_B"
elif [[ "$PAIR_RC_B" == "0" && "$PAIR_RC_A" != "0" ]]; then
  winner_out="$PAIR_OUT_B"; loser_err="$PAIR_ERR_A"
else
  echo "canonical-claim: expected exactly one winner; exit codes $PAIR_RC_A and $PAIR_RC_B." >&2
  exit 1
fi
assert_eq "canonical-claim winner status" "$winner_out" "recorded"
if ! grep -q 'already claimed by another UFCalendar key' <<<"$loser_err"; then
  echo "canonical-claim: the losing session failed for another reason: $loser_err" >&2
  exit 1
fi
assert_eq "canonical-claim rows" \
  "$(query "SELECT (SELECT count(*) FROM private.identity_link_decisions WHERE decision_id IN ('$claim_dec_a','$claim_dec_b')) || ':' || (SELECT count(*) FROM private.canonical_entities WHERE id = '$claim_entity') || ':' || (SELECT count(*) FROM private.registry_write_requests WHERE request_id IN ('$claim_req_a','$claim_req_b'));")" "1:1:1"
echo "canonical-claim concurrency verified: both sessions blocked in pg_locks, one winner, no residue."

# Case 4: identity writes require READ COMMITTED, which is also the default isolation level.
assert_eq "default isolation level" "$(query 'SHOW transaction_isolation;')" "read committed"
iso_request="61000000-0000-0000-0000-0000000000e0"
iso_payload="$(identity_expr "$iso_request" "61000000-0000-0000-0000-0000000000e1" "61000000-0000-0000-0000-0000000000e2" 99105)"
iso_out="$(psql -X -Atq -v ON_ERROR_STOP=1 \
  -c "BEGIN ISOLATION LEVEL REPEATABLE READ; SET LOCAL ROLE service_role; SELECT public.record_identity_batch_v1($iso_payload); COMMIT;" 2>&1 || true)"
if ! grep -q 'READ COMMITTED' <<<"$iso_out"; then
  echo "isolation: REPEATABLE READ identity write was not refused: $iso_out" >&2
  exit 1
fi
assert_eq "isolation rows" \
  "$(query "SELECT count(*) FROM private.registry_write_requests WHERE request_id = '$iso_request';")" "0"
echo "isolation guard verified."

resolution_request_id="61000000-0000-0000-0000-000000000097"
resolution_payload="pg_catalog.jsonb_build_object(
  'request_id','$resolution_request_id','decisions','[]'::jsonb,
  'decision_observations','[]'::jsonb
)"
run_concurrency_case "resolution" "registry:$resolution_request_id" \
  "SELECT public.record_resolution_batch_v1($resolution_payload) ->> 'status';" "recorded" "already_recorded"

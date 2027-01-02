#!/usr/bin/env bash
set -euo pipefail

# Rebuild the repository's complete migration history on a disposable PostgreSQL 17 database.
# This is a CI-only compatibility test. It never connects to Supabase or any hosted database.
DB_NAME="registry_migration_replay_test"

createdb -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" "$DB_NAME"
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-mma_agenda_migration_bootstrap}" -d "$DB_NAME" \
  -v ON_ERROR_STOP=1 -v bootstrap_password="${PGPASSWORD:-postgres}" <<'SQL'
DO $roles$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'anon') THEN
    CREATE ROLE anon NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'authenticated') THEN
    CREATE ROLE authenticated NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'service_role') THEN
    CREATE ROLE service_role NOLOGIN BYPASSRLS;
  ELSE
    -- Supabase service_role parity, confined to this disposable CI cluster.
    ALTER ROLE service_role BYPASSRLS;
  END IF;
  IF EXISTS (SELECT 1 FROM pg_catalog.pg_roles WHERE rolname = 'postgres') THEN
    RAISE EXCEPTION 'the disposable cluster must not use postgres as its bootstrap superuser';
  END IF;
END
$roles$;
CREATE ROLE postgres LOGIN CREATEROLE PASSWORD :'bootstrap_password';

-- Supabase supplies this helper in its managed database environment.
-- A no-op stub is sufficient because the historical migration only revokes its EXECUTE grant.
CREATE OR REPLACE FUNCTION public.rls_auto_enable()
RETURNS void
LANGUAGE plpgsql
AS $stub$ BEGIN RETURN; END; $stub$;
SQL

count=0
for migration in supabase/migrations/*.sql; do
  printf 'Rejouer %s\n' "$migration"
  if [[ "$migration" == *20261118013511_create_pfl_reconciliation_journal_v2_with_rollback_test.sql ]]; then
    # This historical migration embeds a rollback-only integration test that
    # requires a specific real PFL ingest_run fixture (24 proposals, 9 add_fight,
    # 14 blocked). That source row is not part of a clean schema reconstruction.
    # Replay the complete production DDL/RPC and omit only that data-dependent DO test.
    awk '/^DO \$integration_test\$/ { exit } { print }' "$migration" |
      psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1
  else
    if [[ "$migration" == *20261205033218_ufc_card_update_v1.sql ]]; then
      # Reconstruct a verified but unversioned precondition required by this
      # historical migration; the fixture is test-only and never reaches Supabase.
      psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/fixtures/registry_replay_ufc_update_event_precondition.sql
    fi
    if [[ "$migration" == *20261228234912_add_permanent_fight_id.sql ]]; then
      # Seed a legacy fight before the additive migration to verify backfill on pre-existing rows.
      psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 <<'BACKFILL_SEED'
      INSERT INTO public.events(id, org, title, event_date)
      VALUES ('pr1-backfill-fixture', 'UFC', 'PR1 backfill fixture', DATE '2027-01-01');
      INSERT INTO public.event_cards(event_id, position, name)
      VALUES ('pr1-backfill-fixture', 0, 'Main Card');
      INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
      VALUES ('pr1-backfill-fixture', 0, 0, 'Legacy Fighter A', 'Legacy Fighter B');
BACKFILL_SEED
    fi
    if [[ "$migration" == *20261230180000_restrict_identity_writes_to_rpc.sql ]]; then
      # Transfer only the schema and objects touched by the production migration to a
      # non-superuser role named postgres. REASSIGN OWNED is intentionally avoided because
      # it also targets system-required objects owned by the cluster bootstrap superuser.
      psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-mma_agenda_migration_bootstrap}" -d "$DB_NAME" \
        -v ON_ERROR_STOP=1 <<'TRANSFER_IDENTITY_OBJECTS'
GRANT CREATE ON DATABASE registry_migration_replay_test TO postgres;
ALTER SCHEMA public OWNER TO postgres;
ALTER SCHEMA private OWNER TO postgres;
ALTER TABLE private.canonical_entities OWNER TO postgres;
ALTER TABLE private.identity_link_decisions OWNER TO postgres;
ALTER TABLE private.registry_write_requests OWNER TO postgres;
ALTER TABLE private.source_lineages OWNER TO postgres;
ALTER TABLE private.source_collections OWNER TO postgres;
ALTER TABLE private.source_observations OWNER TO postgres;
ALTER VIEW private.current_identity_links OWNER TO postgres;
ALTER FUNCTION public.record_identity_batch_v1(jsonb) OWNER TO postgres;
TRANSFER_IDENTITY_OBJECTS
      psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-mma_agenda_migration_bootstrap}" -d "$DB_NAME" -v ON_ERROR_STOP=1 <<'NON_SUPERUSER_MIGRATION'
SET ROLE postgres;
DO $non_superuser_preflight$
BEGIN
  IF current_user <> 'postgres'
     OR session_user = current_user
     OR NOT (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = session_user)
     OR (SELECT rolsuper FROM pg_catalog.pg_roles WHERE rolname = current_user)
     OR NOT (SELECT rolcreaterole FROM pg_catalog.pg_roles WHERE rolname = current_user) THEN
    RAISE EXCEPTION 'identity migration is not running as non-superuser postgres with CREATEROLE';
  END IF;
END
$non_superuser_preflight$;
\i supabase/migrations/20261230180000_restrict_identity_writes_to_rpc.sql
RESET ROLE;
NON_SUPERUSER_MIGRATION
    else
      psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f "$migration"
    fi
    if [[ "$migration" == *20261228234912_add_permanent_fight_id.sql ]]; then
      # Verify the legacy row received a stable UUID, then remove only this disposable fixture.
      psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 <<'BACKFILL_CHECK'
      DO $backfill_check$
      BEGIN
        IF (SELECT count(*) FROM public.fights
            WHERE event_id = 'pr1-backfill-fixture' AND fight_id IS NOT NULL) <> 1 THEN
          RAISE EXCEPTION 'legacy fight did not receive a non-null fight_id during migration';
        END IF;
        IF (SELECT count(DISTINCT fight_id) FROM public.fights
            WHERE event_id = 'pr1-backfill-fixture') <> 1 THEN
          RAISE EXCEPTION 'legacy fight backfill did not produce a unique fight_id';
        END IF;
      END
      $backfill_check$;
      DELETE FROM public.events WHERE id = 'pr1-backfill-fixture';
BACKFILL_CHECK
    fi
  fi
  count=$((count + 1))
done

if [ "$count" -ne 45 ]; then
  echo "Nombre inattendu de migrations rejouées : $count (attendu : 45)." >&2
  exit 1
fi

psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 <<'SQL'
DO $registry_contract$
DECLARE
  v_table text;
  v_function regprocedure;
  v_expected_tables text[] := ARRAY[
    'source_collections',
    'source_observations',
    'canonical_entities',
    'identity_link_decisions',
    'source_lineages',
    'resolution_decisions',
    'resolution_decision_observations',
    'registry_write_requests',
    'resolver_context_snapshots'
  ];
  v_expected_functions regprocedure[] := ARRAY[
    'public.record_source_batch_v1(jsonb)'::regprocedure,
    'public.read_source_observations_v1(jsonb)'::regprocedure,
    'public.record_identity_batch_v1(jsonb)'::regprocedure,
    'public.record_resolution_batch_v1(jsonb)'::regprocedure,
    'public.read_resolver_context_v1(jsonb)'::regprocedure,
    'public.create_resolver_context_snapshot_v1(jsonb)'::regprocedure,
    'public.read_resolver_context_snapshot_v1(jsonb)'::regprocedure
  ];
BEGIN
  IF pg_catalog.to_regnamespace('private') IS NULL THEN
    RAISE EXCEPTION 'private schema was not created';
  END IF;
  IF NOT pg_catalog.has_schema_privilege('service_role', 'private', 'USAGE')
     OR pg_catalog.has_schema_privilege('anon', 'private', 'USAGE')
     OR pg_catalog.has_schema_privilege('authenticated', 'private', 'USAGE') THEN
    RAISE EXCEPTION 'private schema grants are not restricted to service_role';
  END IF;

  FOREACH v_table IN ARRAY v_expected_tables LOOP
    IF pg_catalog.to_regclass('private.' || v_table) IS NULL THEN
      RAISE EXCEPTION 'missing registry table: %', v_table;
    END IF;
    IF NOT (
      SELECT relrowsecurity FROM pg_catalog.pg_class
      WHERE oid = pg_catalog.to_regclass('private.' || v_table)
    ) THEN
      RAISE EXCEPTION 'RLS is not enabled on private.%', v_table;
    END IF;
    IF pg_catalog.has_table_privilege('anon', 'private.' || v_table, 'SELECT')
       OR pg_catalog.has_table_privilege('anon', 'private.' || v_table, 'INSERT')
       OR pg_catalog.has_table_privilege('authenticated', 'private.' || v_table, 'SELECT')
       OR pg_catalog.has_table_privilege('authenticated', 'private.' || v_table, 'INSERT') THEN
      RAISE EXCEPTION 'public role has direct access to private.%', v_table;
    END IF;
  END LOOP;

  FOREACH v_function IN ARRAY v_expected_functions LOOP
    IF v_function = 'public.record_identity_batch_v1(jsonb)'::regprocedure THEN
      IF NOT (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid = v_function)
         OR pg_catalog.pg_get_userbyid((SELECT proowner FROM pg_catalog.pg_proc WHERE oid = v_function))
            <> 'mma_agenda_identity_writer' THEN
        RAISE EXCEPTION 'identity RPC must use the dedicated SECURITY DEFINER owner';
      END IF;
    ELSIF (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid = v_function) THEN
      RAISE EXCEPTION 'non-identity registry RPC must remain SECURITY INVOKER: %', v_function;
    END IF;
    IF NOT pg_catalog.has_function_privilege('service_role', v_function, 'EXECUTE')
       OR pg_catalog.has_function_privilege('anon', v_function, 'EXECUTE')
       OR pg_catalog.has_function_privilege('authenticated', v_function, 'EXECUTE') THEN
      RAISE EXCEPTION 'registry RPC grants are not restricted to service_role: %', v_function;
    END IF;
    IF NOT (
      SELECT proconfig @> ARRAY['search_path=""']
      FROM pg_catalog.pg_proc WHERE oid = v_function
    ) THEN
      RAISE EXCEPTION 'registry RPC search_path must be empty: %', v_function;
    END IF;
  END LOOP;

  IF pg_catalog.to_regclass('public.events') IS NULL
     OR pg_catalog.to_regclass('public.event_cards') IS NULL
     OR pg_catalog.to_regclass('public.fights') IS NULL
     OR pg_catalog.to_regclass('public.fighters') IS NULL
     OR pg_catalog.to_regclass('public.proposals') IS NULL THEN
    RAISE EXCEPTION 'historical application tables are missing after migration replay';
  END IF;

  IF (SELECT count(*) FROM public.events) <> 0
     OR (SELECT count(*) FROM public.event_cards) <> 0
     OR (SELECT count(*) FROM public.fights) <> 0
     OR (SELECT count(*) FROM public.fighters) <> 0
     OR (SELECT count(*) FROM public.proposals) <> 0 THEN
    RAISE EXCEPTION 'migration replay unexpectedly left business fixture rows in legacy tables';
  END IF;
END
$registry_contract$;

SELECT
  (SELECT count(*) FROM pg_catalog.pg_tables WHERE schemaname = 'private') AS registry_tables,
  (SELECT count(*) FROM pg_catalog.pg_views WHERE schemaname = 'private') AS registry_views,
  '36 historical migration DDL + 8 registry/projection/guard/pilot-guard migrations replayed with explicit test-only compatibility fixtures' AS result;
SQL

# Verify that a multi-source resolution is excluded after only one selected identity is revoked.
# The SQL test rolls back all synthetic rows and snapshots before the PostgREST fixture is seeded.
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/resolution_evidence_consumers.sql

# Seed only this disposable database for PostgREST and direct migration-contract tests.
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/seed_registry_postgrest_migration_replay.sql
# The migration replay above already loaded the current identity writer migration.
# Shared contract cases must not reload the older pilot-guard definition; the standalone
# resolver_persistence_rpcs.sql harness loads its intended migration before including them.
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/registry_rpc_contract_cases.sql
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/registry_migration_contracts.sql
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/identity_rpc_privilege_hardening.sql
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/fight_projection_contracts.sql
psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -f tests/postgres/identity_qualification_context_rpc.sql

# The function tested in the first harness database must be the exact function produced by the real
# migrations. Compare md5 fingerprints of pg_get_functiondef; the harness database exists in CI only.
HARNESS_DB="source_observation_registry_test"
fingerprint_sql="SELECT pg_catalog.md5(pg_catalog.pg_get_functiondef('public.record_identity_batch_v1(jsonb)'::pg_catalog.regprocedure));"
replay_fingerprint="$(psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$DB_NAME" -v ON_ERROR_STOP=1 -Atqc "$fingerprint_sql")"
if psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d postgres -Atqc "SELECT 1 FROM pg_catalog.pg_database WHERE datname = '$HARNESS_DB'" | grep -q 1; then
  harness_fingerprint="$(psql -h "${PGHOST:-localhost}" -p "${PGPORT:-5432}" -U "${PGUSER:-postgres}" -d "$HARNESS_DB" -v ON_ERROR_STOP=1 -Atqc "$fingerprint_sql")"
  if [ "$replay_fingerprint" != "$harness_fingerprint" ]; then
    echo "record_identity_batch_v1 differs between $HARNESS_DB ($harness_fingerprint) and $DB_NAME ($replay_fingerprint)." >&2
    exit 1
  fi
  echo "record_identity_batch_v1 fingerprint identical in $HARNESS_DB and $DB_NAME: $replay_fingerprint"
else
  echo "Base $HARNESS_DB absente : comparaison d'empreinte ignorée (exécution locale hors CI)."
  echo "record_identity_batch_v1 fingerprint in $DB_NAME: $replay_fingerprint"
fi

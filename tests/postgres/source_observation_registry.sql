\set ON_ERROR_STOP on

-- PostgreSQL 17 jetable uniquement. Aucun accès Supabase ni aucune donnée métier.
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN
    CREATE ROLE anon NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN
    CREATE ROLE authenticated NOLOGIN;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN
    CREATE ROLE service_role NOLOGIN BYPASSRLS;
  END IF;
END
$$;

-- Les rôles sont globaux au cluster : un test PostgreSQL précédent peut les avoir créés.
ALTER ROLE service_role BYPASSRLS;

CREATE SCHEMA private;
REVOKE ALL ON SCHEMA private FROM PUBLIC, anon, authenticated;
GRANT USAGE ON SCHEMA private TO service_role;

CREATE TABLE private.source_collections (
  collection_id uuid PRIMARY KEY,
  source_id text NOT NULL CHECK (btrim(source_id) <> ''),
  source_kind text NOT NULL CHECK (source_kind IN ('official', 'secondary')),
  contract_version text NOT NULL CHECK (btrim(contract_version) <> ''),
  connector_version text NOT NULL CHECK (btrim(connector_version) <> ''),
  started_at timestamptz NOT NULL,
  finished_at timestamptz,
  status text NOT NULL CHECK (status IN ('success', 'partial', 'failed')),
  coverage text NOT NULL CHECK (coverage IN ('complete', 'partial', 'unknown')),
  scope jsonb NOT NULL CHECK (jsonb_typeof(scope) = 'object'),
  field_coverage jsonb NOT NULL CHECK (jsonb_typeof(field_coverage) = 'object'),
  coverage_note text,
  counters jsonb NOT NULL CHECK (jsonb_typeof(counters) = 'object'),
  pagination jsonb NOT NULL CHECK (jsonb_typeof(pagination) = 'object'),
  errors jsonb NOT NULL CHECK (jsonb_typeof(errors) = 'array'),
  warnings jsonb NOT NULL CHECK (jsonb_typeof(warnings) = 'array'),
  metadata jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(metadata) = 'object'),
  recorded_at timestamptz NOT NULL DEFAULT now(),
  CHECK (finished_at IS NULL OR finished_at >= started_at)
);

CREATE TABLE private.source_observations (
  observation_id text PRIMARY KEY CHECK (btrim(observation_id) <> ''),
  collection_id uuid NOT NULL
    REFERENCES private.source_collections(collection_id) ON DELETE RESTRICT,
  observation_kind text NOT NULL CHECK (observation_kind IN ('field_value', 'entity_relation')),
  source_record_id text,
  contract_version text NOT NULL CHECK (btrim(contract_version) <> ''),
  source_id text NOT NULL CHECK (btrim(source_id) <> ''),
  source_kind text NOT NULL CHECK (source_kind IN ('official', 'secondary')),
  entity_type text NOT NULL
    CHECK (entity_type IN ('organization', 'event', 'card', 'fight', 'fighter')),
  external_id text,
  organization_scope text,
  parent_external_ids jsonb NOT NULL DEFAULT '{}'::jsonb
    CHECK (jsonb_typeof(parent_external_ids) = 'object'),
  local_entity_id text,
  field_path text NOT NULL CHECK (btrim(field_path) <> ''),
  source_field_path text,
  raw_value jsonb,
  normalized_value jsonb,
  value_state text NOT NULL CHECK (value_state IN ('value', 'explicit_null', 'unreadable')),
  observed_at timestamptz NOT NULL,
  source_updated_at timestamptz,
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(evidence) = 'object'),
  extra jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(extra) = 'object'),
  recorded_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX source_collections_source_started_idx
  ON private.source_collections (source_id, started_at DESC);
CREATE INDEX source_collections_status_idx
  ON private.source_collections (status);
CREATE INDEX source_observations_collection_idx
  ON private.source_observations (collection_id);
CREATE INDEX source_observations_entity_source_external_idx
  ON private.source_observations (entity_type, source_id, external_id);
CREATE INDEX source_observations_field_observed_idx
  ON private.source_observations (field_path, observed_at DESC);

ALTER TABLE private.source_collections ENABLE ROW LEVEL SECURITY;
ALTER TABLE private.source_observations ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON private.source_collections, private.source_observations
  FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON private.source_collections, private.source_observations TO service_role;
REVOKE UPDATE, DELETE, TRUNCATE ON private.source_collections, private.source_observations
  FROM service_role;

CREATE FUNCTION private.reject_history_mutation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  RAISE EXCEPTION 'source history is append-only';
END;
$$;

CREATE TRIGGER source_collections_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.source_collections
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER source_collections_no_truncate
  BEFORE TRUNCATE ON private.source_collections
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER source_observations_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.source_observations
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER source_observations_no_truncate
  BEFORE TRUNCATE ON private.source_observations
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();

REVOKE ALL ON FUNCTION private.reject_history_mutation() FROM PUBLIC, anon, authenticated, service_role;

CREATE FUNCTION public.record_source_batch_v1(p_batch jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_collection_json jsonb;
  v_observations_json jsonb;
  v_collection private.source_collections%ROWTYPE;
  v_existing_collection private.source_collections%ROWTYPE;
  v_observation_json jsonb;
  v_observation private.source_observations%ROWTYPE;
  v_existing_observation private.source_observations%ROWTYPE;
  v_collection_inserted integer;
  v_observation_inserted integer;
  v_existing_count bigint;
  v_input_count bigint;
  v_distinct_count bigint;
  v_is_new boolean;
BEGIN
  IF p_batch IS NULL OR pg_catalog.jsonb_typeof(p_batch) IS DISTINCT FROM 'object'
     OR NOT (p_batch ? 'collection')
     OR NOT (p_batch ? 'observations') THEN
    RAISE EXCEPTION 'batch must contain collection and observations';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_object_keys(p_batch) AS keys(key)
    WHERE key NOT IN ('collection', 'observations')
  ) THEN
    RAISE EXCEPTION 'batch contains unsupported top-level keys';
  END IF;

  v_collection_json := p_batch -> 'collection';
  v_observations_json := p_batch -> 'observations';
  IF pg_catalog.jsonb_typeof(v_collection_json) IS DISTINCT FROM 'object'
     OR pg_catalog.jsonb_typeof(v_observations_json) IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'collection must be an object and observations an array';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_object_keys(v_collection_json) AS keys(key)
    WHERE key NOT IN (
      'collection_id', 'source_id', 'source_kind', 'contract_version',
      'connector_version', 'started_at', 'finished_at', 'status', 'coverage',
      'scope', 'field_coverage', 'coverage_note', 'counters', 'pagination',
      'errors', 'warnings', 'metadata'
    )
  ) THEN
    RAISE EXCEPTION 'collection contains unsupported keys; use metadata for extensions';
  END IF;

  v_collection := pg_catalog.jsonb_populate_record(
    NULL::private.source_collections, v_collection_json
  );
  v_collection.metadata := COALESCE(v_collection.metadata, '{}'::jsonb);
  v_collection.recorded_at := NULL;

  IF v_collection.collection_id IS NULL THEN
    RAISE EXCEPTION 'collection_id is required';
  END IF;

  -- Serialize all writes/replays for this immutable collection without granting
  -- UPDATE privileges merely to acquire a row lock.
  PERFORM pg_catalog.pg_advisory_xact_lock(
    pg_catalog.hashtextextended('source-collection:' || v_collection.collection_id::text, 0)
  );

  SELECT pg_catalog.count(*),
         pg_catalog.count(DISTINCT value ->> 'observation_id')
    INTO v_input_count, v_distinct_count
    FROM pg_catalog.jsonb_array_elements(v_observations_json);
  IF v_input_count <> v_distinct_count THEN
    RAISE EXCEPTION 'duplicate observation_id in batch';
  END IF;

  INSERT INTO private.source_collections (
    collection_id, source_id, source_kind, contract_version, connector_version,
    started_at, finished_at, status, coverage, scope, field_coverage,
    coverage_note, counters, pagination, errors, warnings, metadata
  ) VALUES (
    v_collection.collection_id, v_collection.source_id, v_collection.source_kind,
    v_collection.contract_version, v_collection.connector_version,
    v_collection.started_at, v_collection.finished_at, v_collection.status,
    v_collection.coverage, v_collection.scope, v_collection.field_coverage,
    v_collection.coverage_note, v_collection.counters, v_collection.pagination,
    v_collection.errors, v_collection.warnings, v_collection.metadata
  ) ON CONFLICT (collection_id) DO NOTHING;
  GET DIAGNOSTICS v_collection_inserted = ROW_COUNT;
  v_is_new := v_collection_inserted = 1;

  IF NOT v_is_new THEN
    SELECT * INTO v_existing_collection
      FROM private.source_collections
      WHERE collection_id = v_collection.collection_id;
    v_collection.recorded_at := v_existing_collection.recorded_at;
    IF v_existing_collection IS DISTINCT FROM v_collection THEN
      RAISE EXCEPTION 'collection_id already exists with different content';
    END IF;

    SELECT pg_catalog.count(*) INTO v_existing_count
      FROM private.source_observations
      WHERE collection_id = v_collection.collection_id;
    IF v_existing_count <> v_input_count THEN
      RAISE EXCEPTION 'existing collection has a different observation count';
    END IF;
  END IF;

  FOR v_observation_json IN
    SELECT value FROM pg_catalog.jsonb_array_elements(v_observations_json)
  LOOP
    IF pg_catalog.jsonb_typeof(v_observation_json) IS DISTINCT FROM 'object' THEN
      RAISE EXCEPTION 'each observation must be an object';
    END IF;

    IF EXISTS (
      SELECT 1 FROM pg_catalog.jsonb_object_keys(v_observation_json) AS keys(key)
      WHERE key NOT IN (
        'observation_id', 'collection_id', 'observation_kind', 'source_record_id',
        'contract_version', 'source_id', 'source_kind', 'entity_type', 'external_id',
        'organization_scope', 'parent_external_ids', 'local_entity_id', 'field_path',
        'source_field_path', 'raw_value', 'normalized_value', 'value_state',
        'observed_at', 'source_updated_at', 'evidence', 'extra'
      )
    ) THEN
      RAISE EXCEPTION 'observation contains unsupported keys; use extra for extensions';
    END IF;

    v_observation := pg_catalog.jsonb_populate_record(
      NULL::private.source_observations, v_observation_json
    );
    v_observation.parent_external_ids :=
      COALESCE(v_observation.parent_external_ids, '{}'::jsonb);
    v_observation.evidence := COALESCE(v_observation.evidence, '{}'::jsonb);
    v_observation.extra := COALESCE(v_observation.extra, '{}'::jsonb);
    v_observation.recorded_at := NULL;

    IF v_observation.collection_id IS DISTINCT FROM v_collection.collection_id THEN
      RAISE EXCEPTION 'observation collection_id does not match batch collection';
    END IF;
    IF v_observation.source_id IS DISTINCT FROM v_collection.source_id
       OR v_observation.source_kind IS DISTINCT FROM v_collection.source_kind
       OR v_observation.contract_version IS DISTINCT FROM v_collection.contract_version THEN
      RAISE EXCEPTION 'observation source metadata does not match collection';
    END IF;

    IF NOT v_is_new THEN
      -- A replay is a strict set comparison: it may not add, replace or mutate
      -- observations after the collection has been recorded.
      SELECT * INTO v_existing_observation
        FROM private.source_observations
        WHERE observation_id = v_observation.observation_id
          AND collection_id = v_collection.collection_id;
      IF NOT FOUND THEN
        RAISE EXCEPTION 'replayed collection observation set differs from recorded set';
      END IF;
      v_observation.recorded_at := v_existing_observation.recorded_at;
      IF v_existing_observation IS DISTINCT FROM v_observation THEN
        RAISE EXCEPTION 'replayed collection observation content differs from recorded content';
      END IF;
    ELSE
      INSERT INTO private.source_observations (
        observation_id, collection_id, observation_kind, source_record_id,
        contract_version, source_id, source_kind, entity_type, external_id,
        organization_scope, parent_external_ids, local_entity_id, field_path,
        source_field_path, raw_value, normalized_value, value_state, observed_at,
        source_updated_at, evidence, extra
      ) VALUES (
        v_observation.observation_id, v_observation.collection_id,
        v_observation.observation_kind, v_observation.source_record_id,
        v_observation.contract_version, v_observation.source_id,
        v_observation.source_kind, v_observation.entity_type,
        v_observation.external_id, v_observation.organization_scope,
        v_observation.parent_external_ids, v_observation.local_entity_id,
        v_observation.field_path, v_observation.source_field_path,
        v_observation.raw_value, v_observation.normalized_value,
        v_observation.value_state, v_observation.observed_at,
        v_observation.source_updated_at, v_observation.evidence, v_observation.extra
      ) ON CONFLICT (observation_id) DO NOTHING;
      GET DIAGNOSTICS v_observation_inserted = ROW_COUNT;
      IF v_observation_inserted = 0 THEN
        RAISE EXCEPTION 'observation_id is already attached to another collection';
      END IF;
    END IF;
  END LOOP;

  RETURN pg_catalog.jsonb_build_object(
    'status', CASE WHEN v_is_new THEN 'recorded' ELSE 'already_recorded' END,
    'collection_id', v_collection.collection_id,
    'observations', v_input_count
  );
END;
$$;

CREATE FUNCTION public.read_source_observations_v1(p_filter jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_limit integer;
  v_offset integer;
  v_result jsonb;
BEGIN
  IF p_filter IS NULL OR pg_catalog.jsonb_typeof(p_filter) IS DISTINCT FROM 'object' THEN
    RAISE EXCEPTION 'filter must be a JSON object';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_object_keys(p_filter) AS keys(key)
    WHERE key NOT IN ('collection_id', 'source_id', 'entity_type', 'external_id', 'field_path', 'limit', 'offset')
  ) THEN
    RAISE EXCEPTION 'filter contains unsupported keys';
  END IF;
  IF (p_filter ? 'collection_id' AND NULLIF(pg_catalog.btrim(p_filter ->> 'collection_id'), '') IS NULL)
     OR (p_filter ? 'source_id' AND NULLIF(pg_catalog.btrim(p_filter ->> 'source_id'), '') IS NULL)
     OR (p_filter ? 'entity_type' AND NULLIF(pg_catalog.btrim(p_filter ->> 'entity_type'), '') IS NULL) THEN
    RAISE EXCEPTION 'selector filters must have non-empty values';
  END IF;
  IF NOT (p_filter ? 'collection_id')
     AND NOT (p_filter ? 'source_id')
     AND NOT (p_filter ? 'entity_type') THEN
    RAISE EXCEPTION 'a collection_id, source_id or entity_type filter is required';
  END IF;

  v_limit := COALESCE((p_filter ->> 'limit')::integer, 100);
  v_offset := COALESCE((p_filter ->> 'offset')::integer, 0);
  IF v_limit < 1 OR v_limit > 500 OR v_offset < 0 THEN
    RAISE EXCEPTION 'invalid pagination bounds';
  END IF;

  SELECT COALESCE(
    pg_catalog.jsonb_agg(pg_catalog.to_jsonb(page_rows) ORDER BY page_rows.observed_at, page_rows.observation_id),
    '[]'::jsonb
  )
  INTO v_result
  FROM (
    SELECT o.*
    FROM private.source_observations AS o
    WHERE (NOT (p_filter ? 'collection_id')
           OR o.collection_id = (p_filter ->> 'collection_id')::uuid)
      AND (NOT (p_filter ? 'source_id')
           OR o.source_id = p_filter ->> 'source_id')
      AND (NOT (p_filter ? 'entity_type')
           OR o.entity_type = p_filter ->> 'entity_type')
      AND (NOT (p_filter ? 'external_id')
           OR o.external_id = p_filter ->> 'external_id')
      AND (NOT (p_filter ? 'field_path')
           OR o.field_path = p_filter ->> 'field_path')
    ORDER BY o.observed_at, o.observation_id
    LIMIT v_limit OFFSET v_offset
  ) AS page_rows;

  RETURN v_result;
END;
$$;

REVOKE ALL ON FUNCTION public.record_source_batch_v1(jsonb) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.read_source_observations_v1(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_source_batch_v1(jsonb) TO service_role;
GRANT EXECUTE ON FUNCTION public.read_source_observations_v1(jsonb) TO service_role;

-- Vérifie le contrat SQL, les droits et les RPC sous le rôle applicatif prévu.
SET ROLE service_role;
DO $$
DECLARE
  v_batch jsonb;
  v_result jsonb;
  v_rows jsonb;
  v_bad_batch jsonb;
  v_failed boolean;
  v_collection_id constant uuid := '10000000-0000-0000-0000-000000000001';
BEGIN
  v_batch := pg_catalog.jsonb_build_object(
    'collection', pg_catalog.jsonb_build_object(
      'collection_id', v_collection_id,
      'source_id', 'ufcalendar_rest',
      'source_kind', 'secondary',
      'contract_version', '1.0-draft',
      'connector_version', 'phase1-test',
      'started_at', '2026-12-27T10:00:00Z',
      'finished_at', '2026-12-27T10:00:01Z',
      'status', 'success',
      'coverage', 'partial',
      'scope', pg_catalog.jsonb_build_object('organizations', pg_catalog.jsonb_build_array('ufc')),
      'field_coverage', pg_catalog.jsonb_build_object('event', pg_catalog.jsonb_build_object('title', pg_catalog.jsonb_build_object('state', 'returned'))),
      'counters', pg_catalog.jsonb_build_object('received', 1, 'parsed', 1, 'retained', 1, 'rejected', 0),
      'pagination', pg_catalog.jsonb_build_object('pages', 1, 'has_more', false),
      'errors', '[]'::jsonb,
      'warnings', '[]'::jsonb,
      'metadata', pg_catalog.jsonb_build_object('test_fixture', true)
    ),
    'observations', pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object(
        'observation_id', 'ufcalendar_rest:10000000-0000-0000-0000-000000000001:event:3554:title',
        'collection_id', v_collection_id,
        'observation_kind', 'field_value',
        'contract_version', '1.0-draft',
        'source_id', 'ufcalendar_rest',
        'source_kind', 'secondary',
        'entity_type', 'event',
        'external_id', '3554',
        'parent_external_ids', '{}'::jsonb,
        'local_entity_id', NULL,
        'field_path', 'event.title',
        'source_field_path', 'event.title',
        'raw_value', '"UFC Fight Night — Example"'::jsonb,
        'normalized_value', '"UFC Fight Night — Example"'::jsonb,
        'value_state', 'value',
        'observed_at', '2026-12-27T10:00:01Z',
        'evidence', pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'synthetic')
      ),
      pg_catalog.jsonb_build_object(
        'observation_id', 'ufcalendar_rest:10000000-0000-0000-0000-000000000001:fighter:314521:identity_redirect',
        'collection_id', v_collection_id,
        'observation_kind', 'entity_relation',
        'source_record_id', '2422',
        'contract_version', '1.0-draft',
        'source_id', 'ufcalendar_rest',
        'source_kind', 'secondary',
        'entity_type', 'fighter',
        'external_id', '314521',
        'parent_external_ids', '{}'::jsonb,
        'local_entity_id', NULL,
        'field_path', 'fighter.identity_redirect',
        'source_field_path', 'change.fighter-merged',
        'raw_value', pg_catalog.jsonb_build_object('merged_from_id', '314521', 'merged_into_id', '33100'),
        'normalized_value', pg_catalog.jsonb_build_object('target_external_id', '33100'),
        'value_state', 'value',
        'observed_at', '2026-12-27T10:00:01Z',
        'evidence', pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'synthetic')
      )
    )
  );

  v_result := public.record_source_batch_v1(v_batch);
  IF v_result ->> 'status' <> 'recorded' OR (v_result ->> 'observations')::integer <> 2 THEN
    RAISE EXCEPTION 'first batch insert returned unexpected result: %', v_result;
  END IF;

  v_result := public.record_source_batch_v1(v_batch);
  IF v_result ->> 'status' <> 'already_recorded' THEN
    RAISE EXCEPTION 'identical replay was not idempotent: %', v_result;
  END IF;


  -- Replays must match the exact observation-ID set and every stored row.
  v_bad_batch := pg_catalog.jsonb_set(
    v_batch, '{observations,0,observation_id}', '"replacement-observation-id"'
  );
  v_failed := false;
  BEGIN PERFORM public.record_source_batch_v1(v_bad_batch);
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'replay accepted a replaced observation id'; END IF;

  v_bad_batch := pg_catalog.jsonb_set(
    v_batch, '{observations,0,normalized_value}', '"changed-value"'::jsonb
  );
  v_failed := false;
  BEGIN PERFORM public.record_source_batch_v1(v_bad_batch);
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'replay accepted modified observation content'; END IF;

  v_bad_batch := pg_catalog.jsonb_set(
    v_batch, '{observations}', (v_batch -> 'observations') - 0
  );
  v_failed := false;
  BEGIN PERFORM public.record_source_batch_v1(v_bad_batch);
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'replay accepted a removed observation'; END IF;

  v_bad_batch := pg_catalog.jsonb_set(
    v_batch, '{observations}',
    (v_batch -> 'observations') || pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_set(v_batch -> 'observations' -> 0, '{observation_id}', '"added-observation-id"')
    )
  );
  v_failed := false;
  BEGIN PERFORM public.record_source_batch_v1(v_bad_batch);
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'replay accepted an added observation'; END IF;

  -- A globally reused observation ID cannot be attached to a second collection.
  v_bad_batch := pg_catalog.jsonb_set(
    v_batch, '{collection,collection_id}', '"10000000-0000-0000-0000-000000000003"'
  );
  v_bad_batch := pg_catalog.jsonb_set(
    v_bad_batch, '{observations,0,collection_id}', '"10000000-0000-0000-0000-000000000003"'
  );
  v_bad_batch := pg_catalog.jsonb_set(
    v_bad_batch, '{observations,1,collection_id}', '"10000000-0000-0000-0000-000000000003"'
  );
  v_failed := false;
  BEGIN PERFORM public.record_source_batch_v1(v_bad_batch);
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'observation id collision across collections was accepted'; END IF;
  IF EXISTS (SELECT 1 FROM private.source_collections WHERE collection_id = '10000000-0000-0000-0000-000000000003') THEN
    RAISE EXCEPTION 'cross-collection collision left a partial collection';
  END IF;

  v_bad_batch := pg_catalog.jsonb_set(v_batch, '{collection,coverage_note}', '"changed"');
  v_failed := false;
  BEGIN
    PERFORM public.record_source_batch_v1(v_bad_batch);
  EXCEPTION WHEN OTHERS THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'same collection_id with different content was accepted';
  END IF;

  v_rows := public.read_source_observations_v1(
    pg_catalog.jsonb_build_object('collection_id', v_collection_id, 'limit', 1)
  );
  IF pg_catalog.jsonb_array_length(v_rows) <> 1 THEN
    RAISE EXCEPTION 'read RPC pagination returned an unexpected row count';
  END IF;

  v_rows := public.read_source_observations_v1(
    pg_catalog.jsonb_build_object('source_id', 'ufcalendar_rest', 'entity_type', 'fighter', 'limit', 10)
  );
  IF pg_catalog.jsonb_array_length(v_rows) <> 1 THEN
    RAISE EXCEPTION 'read RPC filters returned an unexpected row count';
  END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_source_observations_v1('{}'::jsonb);
  EXCEPTION WHEN OTHERS THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'read RPC accepted a request without a selector';
  END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_source_observations_v1(
      pg_catalog.jsonb_build_object('source_id', 'ufcalendar_rest', 'unexpected', 'ignored')
    );
  EXCEPTION WHEN OTHERS THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'read RPC silently ignored an unsupported filter';
  END IF;

  v_bad_batch := pg_catalog.jsonb_set(
    v_batch,
    '{collection,collection_id}',
    '"10000000-0000-0000-0000-000000000002"'
  );
  v_bad_batch := pg_catalog.jsonb_set(
    v_bad_batch,
    '{observations,0,collection_id}',
    '"10000000-0000-0000-0000-000000000002"'
  );
  v_bad_batch := pg_catalog.jsonb_set(
    v_bad_batch,
    '{observations,0,observation_id}',
    '"rollback-test:first"'
  );
  v_bad_batch := pg_catalog.jsonb_set(
    v_bad_batch,
    '{observations,1,collection_id}',
    '"10000000-0000-0000-0000-000000000002"'
  );
  v_bad_batch := pg_catalog.jsonb_set(
    v_bad_batch,
    '{observations,1,observation_id}',
    '"rollback-test:second"'
  );
  v_bad_batch := pg_catalog.jsonb_set(
    v_bad_batch,
    '{observations,1,value_state}',
    '"not_a_valid_state"'
  );
  v_failed := false;
  BEGIN
    PERFORM public.record_source_batch_v1(v_bad_batch);
  EXCEPTION WHEN OTHERS THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'malformed observation was accepted';
  END IF;
  IF EXISTS (
    SELECT 1 FROM private.source_collections
    WHERE collection_id = '10000000-0000-0000-0000-000000000002'
  ) OR EXISTS (
    SELECT 1 FROM private.source_observations
    WHERE collection_id = '10000000-0000-0000-0000-000000000002'
  ) THEN
    RAISE EXCEPTION 'failed batch left partial data behind';
  END IF;
END;
$$;
RESET ROLE;

-- Contrôle des permissions : aucun accès direct ou RPC pour les rôles publics.
DO $$
BEGIN
  IF has_schema_privilege('anon', 'private', 'USAGE')
     OR has_schema_privilege('authenticated', 'private', 'USAGE') THEN
    RAISE EXCEPTION 'private schema is accessible to public roles';
  END IF;
  IF has_table_privilege('anon', 'private.source_collections', 'SELECT')
     OR has_table_privilege('authenticated', 'private.source_observations', 'INSERT') THEN
    RAISE EXCEPTION 'public roles have direct table privileges';
  END IF;
  IF has_function_privilege('anon', 'public.record_source_batch_v1(jsonb)', 'EXECUTE')
     OR has_function_privilege('authenticated', 'public.read_source_observations_v1(jsonb)', 'EXECUTE') THEN
    RAISE EXCEPTION 'public roles can execute the RPC';
  END IF;
  IF NOT (SELECT rolbypassrls FROM pg_roles WHERE rolname = 'service_role') THEN
    RAISE EXCEPTION 'service_role must bypass RLS as it does in Supabase';
  END IF;
  IF NOT has_table_privilege('service_role', 'private.source_collections', 'SELECT')
     OR NOT has_table_privilege('service_role', 'private.source_observations', 'INSERT')
     OR NOT has_table_privilege('service_role', 'private.source_observations', 'SELECT') THEN
    RAISE EXCEPTION 'service_role lacks required minimal privileges';
  END IF;
  IF has_table_privilege('service_role', 'private.source_collections', 'UPDATE')
     OR has_table_privilege('service_role', 'private.source_collections', 'DELETE')
     OR has_table_privilege('service_role', 'private.source_collections', 'TRUNCATE') THEN
    RAISE EXCEPTION 'service_role has a forbidden mutation privilege';
  END IF;
  IF NOT (SELECT relrowsecurity FROM pg_class WHERE oid = 'private.source_collections'::regclass)
     OR NOT (SELECT relrowsecurity FROM pg_class WHERE oid = 'private.source_observations'::regclass) THEN
    RAISE EXCEPTION 'RLS is not enabled on both history tables';
  END IF;
  IF (SELECT prosecdef FROM pg_proc WHERE oid = 'public.record_source_batch_v1(jsonb)'::regprocedure)
     OR (SELECT prosecdef FROM pg_proc WHERE oid = 'public.read_source_observations_v1(jsonb)'::regprocedure) THEN
    RAISE EXCEPTION 'RPC must use SECURITY INVOKER';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM pg_constraint
    WHERE conrelid = 'private.source_observations'::regclass
      AND conname = 'source_observations_collection_id_fkey'
      AND confdeltype = 'r'
  ) THEN
    RAISE EXCEPTION 'collection foreign key is not ON DELETE RESTRICT';
  END IF;
  IF NOT (
    SELECT proconfig @> ARRAY['search_path=""']
    FROM pg_proc WHERE oid = 'public.record_source_batch_v1(jsonb)'::regprocedure
  ) OR NOT (
    SELECT proconfig @> ARRAY['search_path=""']
    FROM pg_proc WHERE oid = 'public.read_source_observations_v1(jsonb)'::regprocedure
  ) THEN
    RAISE EXCEPTION 'RPC search_path is not empty';
  END IF;
END;
$$;

-- Les déclencheurs bloquent aussi les mutations accidentelles du propriétaire de la base.
DO $$
DECLARE
  v_failed boolean;
BEGIN
  v_failed := false;
  BEGIN
    UPDATE private.source_collections SET coverage_note = 'tamper'
    WHERE collection_id = '10000000-0000-0000-0000-000000000001';
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'UPDATE was not blocked'; END IF;

  v_failed := false;
  BEGIN
    DELETE FROM private.source_observations
    WHERE observation_id = 'ufcalendar_rest:10000000-0000-0000-0000-000000000001:event:3554:title';
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'DELETE was not blocked'; END IF;

  v_failed := false;
  BEGIN
    EXECUTE 'TRUNCATE private.source_observations';
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'TRUNCATE was not blocked'; END IF;

  v_failed := false;
  BEGIN
    DELETE FROM private.source_collections
    WHERE collection_id = '10000000-0000-0000-0000-000000000001';
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'collection deletion was not blocked'; END IF;
END;
$$;

SELECT
  (SELECT count(*) FROM private.source_collections) AS collections,
  (SELECT count(*) FROM private.source_observations) AS observations,
  'source observation registry PostgreSQL checks passed' AS result;

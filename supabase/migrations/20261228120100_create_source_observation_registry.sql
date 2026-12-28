-- Registry Phase 1: immutable source collection and observation history.
-- Production DDL/RPC only.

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

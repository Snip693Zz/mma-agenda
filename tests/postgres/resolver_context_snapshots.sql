\set ON_ERROR_STOP on

-- Disposable PostgreSQL 17 contract test only.
-- This is NOT a Supabase migration and must never be applied to a hosted project.
-- Snapshot creation captures every registry section in one INSERT ... SELECT
-- statement, so all source tables and current views share one MVCC statement snapshot.

CREATE TABLE private.resolver_context_snapshots (
  snapshot_id uuid PRIMARY KEY,
  collection_id uuid NOT NULL
    REFERENCES private.source_collections(collection_id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL,
  expires_at timestamptz NOT NULL,
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  CHECK (expires_at > created_at)
);

CREATE INDEX resolver_context_snapshots_expiry_idx
  ON private.resolver_context_snapshots (expires_at);

ALTER TABLE private.resolver_context_snapshots ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON private.resolver_context_snapshots FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT, DELETE ON private.resolver_context_snapshots TO service_role;
REVOKE UPDATE, TRUNCATE ON private.resolver_context_snapshots FROM service_role;

CREATE TRIGGER resolver_context_snapshots_no_update
  BEFORE UPDATE OR TRUNCATE ON private.resolver_context_snapshots
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();

CREATE FUNCTION public.create_resolver_context_snapshot_v1(p_filter jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_collection_id uuid;
  v_snapshot_id uuid := pg_catalog.gen_random_uuid();
  v_created_at timestamptz := pg_catalog.clock_timestamp();
  v_ttl_seconds integer := 900;
  v_expires_at timestamptz;
  v_rows integer;
  v_payload jsonb;
  v_total bigint;
BEGIN
  IF p_filter IS NULL OR pg_catalog.jsonb_typeof(p_filter) IS DISTINCT FROM 'object'
     OR EXISTS (
       SELECT 1 FROM pg_catalog.jsonb_object_keys(p_filter) AS keys(key)
       WHERE key NOT IN ('collection_id','ttl_seconds')
     )
     OR NOT (p_filter ? 'collection_id')
     OR NULLIF(pg_catalog.btrim(p_filter ->> 'collection_id'),'') IS NULL THEN
    RAISE EXCEPTION 'snapshot filter requires collection_id and accepts only ttl_seconds';
  END IF;

  v_collection_id := (p_filter ->> 'collection_id')::uuid;
  IF p_filter ? 'ttl_seconds' THEN
    v_ttl_seconds := (p_filter ->> 'ttl_seconds')::integer;
  END IF;
  IF v_ttl_seconds < 1 OR v_ttl_seconds > 900 THEN
    RAISE EXCEPTION 'snapshot ttl_seconds must be between 1 and 900';
  END IF;
  v_expires_at := v_created_at + pg_catalog.make_interval(secs => v_ttl_seconds);

  -- Opportunistic cleanup: expired snapshots are removed on the next creation.
  DELETE FROM private.resolver_context_snapshots
    WHERE expires_at <= v_created_at;

  -- IMPORTANT: every table and current-view read below belongs to this single
  -- SQL statement and therefore uses one PostgreSQL MVCC statement snapshot.
  WITH observation_rows AS MATERIALIZED (
    SELECT o.*
    FROM private.source_observations o
    WHERE o.collection_id = v_collection_id
  ),
  identity_rows AS MATERIALIZED (
    SELECT i.*
    FROM private.current_identity_links i
    WHERE EXISTS (
      SELECT 1 FROM observation_rows o
      WHERE o.source_id = i.source_id
        AND o.entity_type = i.entity_type
        AND o.external_id = i.external_id
        AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
    )
  ),
  lineage_rows AS MATERIALIZED (
    SELECT l.*
    FROM private.current_source_lineages l
    WHERE EXISTS (
      SELECT 1 FROM observation_rows o
      WHERE (l.source_a_id = o.source_id OR l.source_b_id = o.source_id)
        AND (l.field_path IS NULL OR EXISTS (
          SELECT 1 FROM observation_rows op WHERE op.field_path = l.field_path
        ))
    )
  ),
  decision_rows AS MATERIALIZED (
    SELECT d.*
    FROM private.current_resolution_decisions d
    WHERE EXISTS (
      SELECT 1
      FROM identity_rows i
      JOIN observation_rows o
        ON o.source_id = i.source_id
       AND o.entity_type = i.entity_type
       AND o.external_id = i.external_id
       AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
      WHERE i.status = 'verified'
        AND i.canonical_entity_id = d.canonical_entity_id
    )
  ),
  decision_observation_rows AS MATERIALIZED (
    SELECT r.*
    FROM private.current_resolution_decision_observations r
    WHERE EXISTS (
      SELECT 1
      FROM identity_rows i
      JOIN observation_rows o
        ON o.source_id = i.source_id
       AND o.entity_type = i.entity_type
       AND o.external_id = i.external_id
       AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
      WHERE i.status = 'verified'
        AND i.canonical_entity_id = r.canonical_entity_id
    )
  )
  INSERT INTO private.resolver_context_snapshots (
    snapshot_id, collection_id, created_at, expires_at, payload
  )
  SELECT
    v_snapshot_id,
    c.collection_id,
    v_created_at,
    v_expires_at,
    pg_catalog.jsonb_build_object(
      'collection', pg_catalog.to_jsonb(c),
      'observations', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.to_jsonb(o)
                 ORDER BY o.observed_at, o.observation_id)
        FROM observation_rows o
      ), '[]'::jsonb),
      'identity_links', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.to_jsonb(i)
                 ORDER BY i.source_id, i.entity_type, i.external_id)
        FROM identity_rows i
      ), '[]'::jsonb),
      'source_lineages', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.to_jsonb(l)
                 ORDER BY l.source_a_id, l.source_b_id, l.field_path NULLS FIRST)
        FROM lineage_rows l
      ), '[]'::jsonb),
      'resolution_decisions', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.to_jsonb(d)
                 ORDER BY d.canonical_entity_id, d.field_path)
        FROM decision_rows d
      ), '[]'::jsonb),
      'resolution_decision_observations', COALESCE((
        SELECT pg_catalog.jsonb_agg(pg_catalog.to_jsonb(r)
                 ORDER BY r.canonical_entity_id, r.field_path, r.relation, r.position)
        FROM decision_observation_rows r
      ), '[]'::jsonb)
    )
  FROM private.source_collections c
  WHERE c.collection_id = v_collection_id;

  GET DIAGNOSTICS v_rows = ROW_COUNT;
  IF v_rows <> 1 THEN
    RAISE EXCEPTION 'collection_id does not exist';
  END IF;

  SELECT payload INTO v_payload
    FROM private.resolver_context_snapshots
    WHERE snapshot_id = v_snapshot_id;
  v_total := pg_catalog.jsonb_array_length(v_payload -> 'observations');
  IF v_total > 50000 THEN
    RAISE EXCEPTION 'resolver context exceeds the 50000 observation snapshot limit';
  END IF;

  RETURN pg_catalog.jsonb_build_object(
    'snapshot_id', v_snapshot_id,
    'collection_id', v_collection_id,
    'created_at', v_created_at,
    'expires_at', v_expires_at,
    'total_observations', v_total,
    'snapshot_version', 1
  );
END;
$$;

CREATE FUNCTION public.read_resolver_context_snapshot_v1(p_filter jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_snapshot_id uuid;
  v_collection_id uuid;
  v_limit integer;
  v_offset integer;
  v_snapshot private.resolver_context_snapshots%ROWTYPE;
  v_total integer;
  v_has_more boolean;
  v_observations jsonb;
BEGIN
  IF p_filter IS NULL OR pg_catalog.jsonb_typeof(p_filter) IS DISTINCT FROM 'object'
     OR EXISTS (
       SELECT 1 FROM pg_catalog.jsonb_object_keys(p_filter) AS keys(key)
       WHERE key NOT IN ('snapshot_id','collection_id','limit','offset')
     )
     OR NOT (p_filter ? 'snapshot_id')
     OR NOT (p_filter ? 'collection_id')
     OR NULLIF(pg_catalog.btrim(p_filter ->> 'snapshot_id'),'') IS NULL
     OR NULLIF(pg_catalog.btrim(p_filter ->> 'collection_id'),'') IS NULL THEN
    RAISE EXCEPTION 'snapshot read requires snapshot_id and collection_id';
  END IF;

  v_snapshot_id := (p_filter ->> 'snapshot_id')::uuid;
  v_collection_id := (p_filter ->> 'collection_id')::uuid;
  v_limit := COALESCE((p_filter ->> 'limit')::integer,100);
  v_offset := COALESCE((p_filter ->> 'offset')::integer,0);
  IF v_limit < 1 OR v_limit > 500 OR v_offset < 0 THEN
    RAISE EXCEPTION 'invalid snapshot pagination bounds';
  END IF;

  SELECT * INTO v_snapshot
    FROM private.resolver_context_snapshots
    WHERE snapshot_id = v_snapshot_id
      AND collection_id = v_collection_id
      AND expires_at > pg_catalog.clock_timestamp();

  IF NOT FOUND THEN
    IF EXISTS (
      SELECT 1 FROM private.resolver_context_snapshots
      WHERE snapshot_id = v_snapshot_id AND collection_id = v_collection_id
    ) THEN
      RAISE EXCEPTION 'resolver context snapshot has expired';
    END IF;
    RAISE EXCEPTION 'resolver context snapshot was not found for this collection';
  END IF;

  v_total := pg_catalog.jsonb_array_length(v_snapshot.payload -> 'observations');
  IF v_offset > v_total THEN
    RAISE EXCEPTION 'snapshot offset exceeds the observation count';
  END IF;
  v_has_more := v_offset + v_limit < v_total;

  SELECT COALESCE(
    pg_catalog.jsonb_agg(page.value ORDER BY page.ordinality),
    '[]'::jsonb
  )
  INTO v_observations
  FROM pg_catalog.jsonb_array_elements(v_snapshot.payload -> 'observations')
       WITH ORDINALITY AS page(value, ordinality)
  WHERE page.ordinality > v_offset
    AND page.ordinality <= v_offset + v_limit;

  RETURN pg_catalog.jsonb_build_object(
    'collection', v_snapshot.payload -> 'collection',
    'observations', v_observations,
    -- The complete context is sent once, on page zero, avoiding repeated
    -- payload transfer while preserving the same captured registry state.
    'identity_links', CASE WHEN v_offset = 0
      THEN v_snapshot.payload -> 'identity_links' ELSE '[]'::jsonb END,
    'source_lineages', CASE WHEN v_offset = 0
      THEN v_snapshot.payload -> 'source_lineages' ELSE '[]'::jsonb END,
    'resolution_decisions', CASE WHEN v_offset = 0
      THEN v_snapshot.payload -> 'resolution_decisions' ELSE '[]'::jsonb END,
    'resolution_decision_observations', CASE WHEN v_offset = 0
      THEN v_snapshot.payload -> 'resolution_decision_observations' ELSE '[]'::jsonb END,
    'pagination', pg_catalog.jsonb_build_object(
      'snapshot_id', v_snapshot.snapshot_id,
      'created_at', v_snapshot.created_at,
      'expires_at', v_snapshot.expires_at,
      'limit', v_limit,
      'offset', v_offset,
      'total_observations', v_total,
      'next_offset', CASE WHEN v_has_more THEN v_offset + v_limit ELSE NULL END,
      'has_more', v_has_more,
      'context_included', v_offset = 0
    )
  );
END;
$$;

REVOKE ALL ON FUNCTION public.create_resolver_context_snapshot_v1(jsonb),
  public.read_resolver_context_snapshot_v1(jsonb)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.create_resolver_context_snapshot_v1(jsonb),
  public.read_resolver_context_snapshot_v1(jsonb)
  TO service_role;

DO $snapshot_security$
DECLARE
  v_oid regprocedure;
BEGIN
  IF has_function_privilege('anon','public.create_resolver_context_snapshot_v1(jsonb)','EXECUTE')
     OR has_function_privilege('authenticated','public.read_resolver_context_snapshot_v1(jsonb)','EXECUTE')
     OR has_table_privilege('anon','private.resolver_context_snapshots','SELECT')
     OR has_table_privilege('authenticated','private.resolver_context_snapshots','INSERT') THEN
    RAISE EXCEPTION 'public roles unexpectedly have snapshot access';
  END IF;
  IF NOT has_function_privilege('service_role','public.create_resolver_context_snapshot_v1(jsonb)','EXECUTE')
     OR NOT has_function_privilege('service_role','public.read_resolver_context_snapshot_v1(jsonb)','EXECUTE')
     OR NOT has_table_privilege('service_role','private.resolver_context_snapshots','SELECT')
     OR NOT has_table_privilege('service_role','private.resolver_context_snapshots','INSERT')
     OR NOT has_table_privilege('service_role','private.resolver_context_snapshots','DELETE')
     OR has_table_privilege('service_role','private.resolver_context_snapshots','UPDATE')
     OR has_table_privilege('service_role','private.resolver_context_snapshots','TRUNCATE') THEN
    RAISE EXCEPTION 'service_role snapshot privileges do not match the contract';
  END IF;
  FOREACH v_oid IN ARRAY ARRAY[
    'public.create_resolver_context_snapshot_v1(jsonb)'::regprocedure,
    'public.read_resolver_context_snapshot_v1(jsonb)'::regprocedure
  ]
  LOOP
    IF (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid = v_oid)
       OR NOT (SELECT proconfig @> ARRAY['search_path=""']
                 FROM pg_catalog.pg_proc WHERE oid = v_oid) THEN
      RAISE EXCEPTION 'snapshot RPC must be SECURITY INVOKER with an empty search_path: %',v_oid;
    END IF;
  END LOOP;
END
$snapshot_security$;

-- Test fixtures: two observations, one verified identity and one resolution.
BEGIN;
INSERT INTO private.source_collections (
  collection_id, source_id, source_kind, contract_version, connector_version,
  started_at, finished_at, status, coverage, scope, field_coverage,
  counters, pagination, errors, warnings
) VALUES (
  '70000000-0000-0000-0000-000000000001', 'ufcalendar_rest', 'secondary',
  '1.0-draft', 'snapshot-test', '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z',
  'success', 'partial', '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb,
  '[]'::jsonb, '[]'::jsonb
);

INSERT INTO private.source_observations (
  observation_id, collection_id, observation_kind, contract_version, source_id,
  source_kind, entity_type, external_id, organization_scope, field_path,
  raw_value, normalized_value, value_state, observed_at
) VALUES
  ('snapshot-test-observation-1','70000000-0000-0000-0000-000000000001',
   'field_value','1.0-draft','ufcalendar_rest','secondary','event','9001','ufc',
   'event.date','"2027-01-15"'::jsonb,'"2027-01-15"'::jsonb,'value','2026-12-28T10:00:01Z'),
  ('snapshot-test-observation-2','70000000-0000-0000-0000-000000000001',
   'field_value','1.0-draft','ufcalendar_rest','secondary','event','9002','ufc',
   'event.date','"2027-02-15"'::jsonb,'"2027-02-15"'::jsonb,'value','2026-12-28T10:00:02Z');

INSERT INTO private.canonical_entities(id, entity_type)
VALUES ('70000000-0000-0000-0000-000000000010','event');

INSERT INTO private.identity_link_decisions (
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version, decided_at
) VALUES (
  '70000000-0000-0000-0000-000000000011','ufcalendar_rest','event','9001','ufc',
  '70000000-0000-0000-0000-000000000010','verified','stable_external_id_mapping',
  '{"kind":"direct_source_comparison","reference":"fixture:snapshot-before"}',
  'snapshot-test-v1','2026-12-28T10:00:03Z'
);

INSERT INTO private.resolution_decisions (
  decision_id, canonical_entity_id, field_path, status, reliability,
  resolved_value, reason_codes, rule_version, decided_at
) VALUES (
  '70000000-0000-0000-0000-000000000020',
  '70000000-0000-0000-0000-000000000010','event.date','RESOLVED',
  'NON_OFFICIAL_TO_CONFIRM','"2027-01-15"'::jsonb,
  ARRAY['SECONDARY_FALLBACK'],'snapshot-test-v1','2026-12-28T10:00:04Z'
);

INSERT INTO private.resolution_decision_observations (
  decision_id, observation_id, relation, position
) VALUES (
  '70000000-0000-0000-0000-000000000020',
  'snapshot-test-observation-1','selected',1
);

SET ROLE service_role;
DO $$
DECLARE
  v_created jsonb;
  v_first jsonb;
  v_second jsonb;
  v_repeated_first jsonb;
  v_after_created jsonb;
  v_after_page jsonb;
  v_snapshot uuid;
  v_after_snapshot uuid;
  v_collection constant uuid := '70000000-0000-0000-0000-000000000001';
BEGIN
  v_created := public.create_resolver_context_snapshot_v1(
    pg_catalog.jsonb_build_object('collection_id',v_collection,'ttl_seconds',120)
  );
  v_snapshot := (v_created ->> 'snapshot_id')::uuid;
  IF (v_created ->> 'total_observations')::integer <> 2 THEN
    RAISE EXCEPTION 'snapshot creation did not capture the expected observation count';
  END IF;

  v_first := public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'snapshot_id',v_snapshot,'collection_id',v_collection,'limit',1,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_first -> 'observations') <> 1
     OR v_first -> 'identity_links' -> 0 ->> 'status' <> 'verified'
     OR v_first -> 'resolution_decisions' -> 0 ->> 'decision_id'
          <> '70000000-0000-0000-0000-000000000020'
     OR (v_first -> 'resolution_decisions' -> 0 ->> 'evidence_is_current')::boolean IS NOT TRUE
     OR (v_first -> 'pagination' ->> 'has_more')::boolean IS NOT TRUE
     OR (v_first -> 'pagination' ->> 'context_included')::boolean IS NOT TRUE THEN
    RAISE EXCEPTION 'first snapshot page is incomplete: %',v_first;
  END IF;

  -- Mutate the current identity and resolution AFTER snapshot creation.
  -- The new decision uses the same still-valid selected observation.
  INSERT INTO private.resolution_decisions (
    decision_id, canonical_entity_id, field_path, status, reliability,
    resolved_value, reason_codes, rule_version, decided_at, supersedes_decision_id
  ) VALUES (
    '70000000-0000-0000-0000-000000000021',
    '70000000-0000-0000-0000-000000000010','event.date','RESOLVED',
    'NON_OFFICIAL_TO_CONFIRM','"2027-01-15"'::jsonb,
    ARRAY['SECONDARY_FALLBACK','RECHECKED'],'snapshot-test-v1','2026-12-28T10:00:06Z',
    '70000000-0000-0000-0000-000000000020'
  );
  INSERT INTO private.resolution_decision_observations (
    decision_id, observation_id, relation, position
  ) VALUES (
    '70000000-0000-0000-0000-000000000021',
    'snapshot-test-observation-1','selected',1
  );

  -- The identity is superseded only after the new decision's selected link
  -- has passed the current-identity trigger.
  -- This fixture mutation runs as the migration-test owner, not service_role:
  -- the candidate migration intentionally removes direct identity writes.
  RESET ROLE;
  INSERT INTO private.identity_link_decisions (
    decision_id, source_id, entity_type, external_id, organization_scope,
    canonical_entity_id, status, basis, evidence, rule_version,
    decided_at, supersedes_decision_id
  ) VALUES (
    '70000000-0000-0000-0000-000000000012','ufcalendar_rest','event','9001','ufc',
    '70000000-0000-0000-0000-000000000010','rejected','manual_review',
    '{"kind":"review_note","reference":"fixture:snapshot-after"}',
    'snapshot-test-v1','2026-12-28T10:00:08Z',
    '70000000-0000-0000-0000-000000000011'
  );
  SET ROLE service_role;

  IF NOT EXISTS (
    SELECT 1 FROM private.current_resolution_decisions
    WHERE canonical_entity_id = '70000000-0000-0000-0000-000000000010'
      AND field_path = 'event.date'
      AND decision_id = '70000000-0000-0000-0000-000000000021'
      AND evidence_is_current = false
  ) THEN
    RAISE EXCEPTION 'current resolution view did not mark the superseding decision as stale';
  END IF;

  v_after_created := public.create_resolver_context_snapshot_v1(
    pg_catalog.jsonb_build_object('collection_id',v_collection,'ttl_seconds',120)
  );
  v_after_snapshot := (v_after_created ->> 'snapshot_id')::uuid;
  v_after_page := public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'snapshot_id',v_after_snapshot,'collection_id',v_collection,'limit',1,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_after_page -> 'resolution_decisions') <> 0 THEN
    RAISE EXCEPTION 'new snapshot retained a resolution after its selected identity was rejected: %',v_after_page;
  END IF;
  IF EXISTS (
    SELECT 1 FROM private.current_identity_links
    WHERE source_id = 'ufcalendar_rest' AND entity_type = 'event'
      AND external_id = '9001' AND organization_scope = 'ufc'
      AND status = 'verified'
  ) THEN
    RAISE EXCEPTION 'current identity view did not expose the superseding rejection';
  END IF;

  v_second := public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'snapshot_id',v_snapshot,'collection_id',v_collection,'limit',1,'offset',1
  ));
  v_repeated_first := public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'snapshot_id',v_snapshot,'collection_id',v_collection,'limit',1,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_second -> 'observations') <> 1
     OR v_second -> 'observations' -> 0 ->> 'observation_id' <> 'snapshot-test-observation-2'
     OR pg_catalog.jsonb_array_length(v_second -> 'identity_links') <> 0
     OR (v_second -> 'pagination' ->> 'context_included')::boolean IS NOT FALSE
     OR (v_second -> 'pagination' ->> 'total_observations')::integer <> 2 THEN
    RAISE EXCEPTION 'second snapshot page changed after registry mutation: %',v_second;
  END IF;
  IF v_repeated_first -> 'identity_links' -> 0 ->> 'status' <> 'verified'
     OR v_repeated_first -> 'resolution_decisions' -> 0 ->> 'decision_id'
          <> '70000000-0000-0000-0000-000000000020'
     OR v_repeated_first -> 'resolution_decisions' -> 0 ->> 'resolved_value' <> '2027-01-15'
     OR (v_repeated_first -> 'resolution_decisions' -> 0 ->> 'evidence_is_current')::boolean IS NOT TRUE
     OR (v_repeated_first -> 'pagination' ->> 'total_observations')::integer <> 2 THEN
    RAISE EXCEPTION 'snapshot did not preserve the original identity, decision and observation set: %',v_repeated_first;
  END IF;

  -- Wrong collection and malformed pagination must fail closed.
  BEGIN
    PERFORM public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
      'snapshot_id',v_snapshot,'collection_id','70000000-0000-0000-0000-000000000099'
    ));
    RAISE EXCEPTION 'snapshot was readable under a different collection id';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'snapshot was readable under a different collection id' THEN RAISE; END IF;
  END;
  BEGIN
    PERFORM public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
      'snapshot_id',v_snapshot,'collection_id',v_collection,'limit',501,'offset',0
    ));
    RAISE EXCEPTION 'oversized snapshot page was accepted';
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'oversized snapshot page was accepted' THEN RAISE; END IF;
  END;
END
$$;
RESET ROLE;
COMMIT;

-- Expiry is tested by creating a one-second snapshot and waiting past its TTL.
SET ROLE service_role;
DO $$
DECLARE
  v_created jsonb;
  v_snapshot uuid;
  v_collection constant uuid := '70000000-0000-0000-0000-000000000001';
  v_failed boolean := false;
BEGIN
  v_created := public.create_resolver_context_snapshot_v1(
    pg_catalog.jsonb_build_object('collection_id',v_collection,'ttl_seconds',1)
  );
  v_snapshot := (v_created ->> 'snapshot_id')::uuid;
  PERFORM pg_catalog.pg_sleep(1.1);
  BEGIN
    PERFORM public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
      'snapshot_id',v_snapshot,'collection_id',v_collection,'limit',1,'offset',0
    ));
  EXCEPTION WHEN OTHERS THEN
    v_failed := SQLERRM LIKE '%expired%';
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'expired snapshot was not rejected'; END IF;
END
$$;
RESET ROLE;

SELECT
  (SELECT count(*) FROM private.resolver_context_snapshots WHERE expires_at > now()) AS active_snapshots,
  'resolver context snapshot PostgreSQL checks passed' AS result;

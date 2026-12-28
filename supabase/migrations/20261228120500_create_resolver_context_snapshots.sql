-- Registry Phase 5: coherent, short-lived resolver context snapshots.
-- Production DDL/RPC only.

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
    WHERE d.evidence_is_current IS TRUE
      AND EXISTS (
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
    WHERE r.evidence_is_current IS TRUE
      AND EXISTS (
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

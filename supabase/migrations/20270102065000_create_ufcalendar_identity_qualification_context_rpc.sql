-- Read-only UFCalendar identity qualification context.
-- This RPC supplies the exact, complete context contract consumed by
-- collector.ufcalendar_identity_qualification_context without snapshots or writes.

CREATE FUNCTION public.read_identity_qualification_context_v1(p_filter jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_collection_id uuid;
  v_collection jsonb;
  v_scope_json jsonb;
  v_organizations text[];
  v_official_source_ids text[];
  v_scoped_official_source_ids text[];
  v_observations jsonb;
  v_candidates jsonb;
  v_official_links jsonb;
  v_canonical_entities jsonb;
  v_source_lineages jsonb;
  v_observation_count bigint;
  v_candidate_count bigint;
  v_official_link_count bigint;
  v_canonical_entity_count bigint;
  v_source_lineage_count bigint;
  v_truncated boolean;
  v_invalid_count bigint;
BEGIN
  IF p_filter IS NULL
     OR pg_catalog.jsonb_typeof(p_filter) IS DISTINCT FROM 'object'
     OR (SELECT pg_catalog.count(*) FROM pg_catalog.jsonb_object_keys(p_filter)) <> 2
     OR NOT (p_filter ? 'collection_id')
     OR NOT (p_filter ? 'official_source_ids')
     OR pg_catalog.jsonb_typeof(p_filter -> 'official_source_ids') IS DISTINCT FROM 'array'
     OR NULLIF(pg_catalog.btrim(p_filter ->> 'collection_id'), '') IS NULL THEN
    RAISE EXCEPTION 'qualification filter requires collection_id and official_source_ids only';
  END IF;

  v_collection_id := (p_filter ->> 'collection_id')::uuid;

  IF pg_catalog.jsonb_array_length(p_filter -> 'official_source_ids') < 1
     OR pg_catalog.jsonb_array_length(p_filter -> 'official_source_ids') > 20
     OR EXISTS (
       SELECT 1
       FROM pg_catalog.jsonb_array_elements(p_filter -> 'official_source_ids') item
       WHERE pg_catalog.jsonb_typeof(item) IS DISTINCT FROM 'string'
          OR NULLIF(pg_catalog.btrim(item #>> '{}'), '') IS NULL
          OR item #>> '{}' <> pg_catalog.lower(pg_catalog.btrim(item #>> '{}'))
          OR item #>> '{}' = 'ufcalendar_rest'
     ) THEN
    RAISE EXCEPTION 'official_source_ids must be a non-empty allowlist of normalized official source ids';
  END IF;

  SELECT pg_catalog.array_agg(source_id ORDER BY source_id)
    INTO v_official_source_ids
    FROM (
      SELECT pg_catalog.jsonb_array_elements_text(p_filter -> 'official_source_ids') AS source_id
    ) supplied;

  SELECT pg_catalog.count(*), pg_catalog.count(DISTINCT source_id)
    INTO v_invalid_count,
         v_observation_count
    FROM pg_catalog.unnest(v_official_source_ids) AS supplied(source_id);
  IF v_invalid_count <> v_observation_count THEN
    RAISE EXCEPTION 'official_source_ids must not contain duplicates';
  END IF;

  SELECT pg_catalog.to_jsonb(c), c.scope
    INTO v_collection, v_scope_json
    FROM private.source_collections c
   WHERE c.collection_id = v_collection_id;

  IF v_collection IS NULL THEN
    RAISE EXCEPTION 'collection_id does not exist';
  END IF;
  IF v_collection ->> 'source_id' <> 'ufcalendar_rest'
     OR v_collection ->> 'source_kind' <> 'secondary' THEN
    RAISE EXCEPTION 'collection must be a secondary UFCalendar collection';
  END IF;
  IF pg_catalog.jsonb_typeof(v_scope_json -> 'organizations') IS DISTINCT FROM 'array'
     OR pg_catalog.jsonb_array_length(v_scope_json -> 'organizations') = 0
     OR EXISTS (
       SELECT 1
       FROM pg_catalog.jsonb_array_elements(v_scope_json -> 'organizations') item
       WHERE pg_catalog.jsonb_typeof(item) IS DISTINCT FROM 'string'
          OR pg_catalog.lower(pg_catalog.btrim(item #>> '{}')) NOT IN ('ufc','pfl')
          OR NULLIF(pg_catalog.btrim(item #>> '{}'), '') IS NULL
     ) THEN
    RAISE EXCEPTION 'collection organization scope must contain UFC and/or PFL only';
  END IF;

  SELECT pg_catalog.array_agg(organization ORDER BY organization)
    INTO v_organizations
    FROM (
      SELECT DISTINCT pg_catalog.lower(pg_catalog.btrim(item #>> '{}')) AS organization
      FROM pg_catalog.jsonb_array_elements(v_scope_json -> 'organizations') item
    ) scoped;
  IF pg_catalog.cardinality(v_organizations)
     <> pg_catalog.jsonb_array_length(v_scope_json -> 'organizations') THEN
    RAISE EXCEPTION 'collection organization scope must not contain duplicates';
  END IF;

  IF EXISTS (
    SELECT 1
      FROM private.source_observations o
     WHERE o.collection_id = v_collection_id
       AND (
         o.source_id <> 'ufcalendar_rest'
         OR o.source_kind <> 'secondary'
         OR (
           o.organization_scope IS NOT NULL
           AND (
             NULLIF(pg_catalog.btrim(o.organization_scope), '') IS NULL
             OR pg_catalog.lower(pg_catalog.btrim(o.organization_scope)) <> ALL(v_organizations)
           )
         )
       )
  ) THEN
    RAISE EXCEPTION 'collection contains observations outside the UFCalendar organization scope';
  END IF;

  SELECT pg_catalog.count(*) INTO v_observation_count
    FROM private.source_observations o
   WHERE o.collection_id = v_collection_id;

  SELECT pg_catalog.count(*) INTO v_candidate_count
    FROM private.current_identity_links i
   WHERE i.source_id = 'ufcalendar_rest'
     AND i.status = 'candidate'
     AND i.entity_type IN ('organization','event','card','fight')
     AND pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
     AND EXISTS (
       SELECT 1
       FROM private.source_observations o
       WHERE o.collection_id = v_collection_id
         AND o.source_id = i.source_id
         AND o.entity_type = i.entity_type
         AND o.external_id = i.external_id
         AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
         AND o.observation_id IN (
           SELECT pg_catalog.jsonb_array_elements_text(
             CASE WHEN pg_catalog.jsonb_typeof(i.evidence -> 'observation_ids') = 'array'
                  THEN i.evidence -> 'observation_ids'
                  ELSE '[]'::jsonb END
           )
         )
     );

  SELECT pg_catalog.count(*) INTO v_official_link_count
    FROM private.current_identity_links i
   WHERE i.source_id = ANY(v_official_source_ids)
     AND i.status = 'verified'
     AND i.entity_type IN ('organization','event','card','fight')
     AND (
       i.organization_scope IS NULL
       OR pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
     );

  SELECT COALESCE(
      pg_catalog.array_agg(DISTINCT i.source_id ORDER BY i.source_id),
      ARRAY[]::text[]
    )
    INTO v_scoped_official_source_ids
    FROM private.current_identity_links i
   WHERE i.source_id = ANY(v_official_source_ids)
     AND i.status = 'verified'
     AND i.entity_type IN ('organization','event','card','fight')
     AND (
       i.organization_scope IS NULL
       OR pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
     );

  SELECT pg_catalog.count(*) INTO v_source_lineage_count
    FROM private.current_source_lineages l
   WHERE l.field_path IS NOT NULL
     AND pg_catalog.btrim(l.field_path) <> ''
     AND (
       (l.source_a_id = 'ufcalendar_rest' AND l.source_b_id = ANY(v_scoped_official_source_ids))
       OR (l.source_b_id = 'ufcalendar_rest' AND l.source_a_id = ANY(v_scoped_official_source_ids))
     );

  SELECT pg_catalog.count(*) INTO v_canonical_entity_count
    FROM private.canonical_entities e
   WHERE e.id IN (
     SELECT i.canonical_entity_id
       FROM private.current_identity_links i
      WHERE i.source_id = 'ufcalendar_rest'
        AND i.status = 'candidate'
        AND i.entity_type IN ('organization','event','card','fight')
        AND pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
        AND EXISTS (
          SELECT 1
          FROM private.source_observations o
          WHERE o.collection_id = v_collection_id
            AND o.source_id = i.source_id
            AND o.entity_type = i.entity_type
            AND o.external_id = i.external_id
            AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
            AND o.observation_id IN (
              SELECT pg_catalog.jsonb_array_elements_text(
                CASE WHEN pg_catalog.jsonb_typeof(i.evidence -> 'observation_ids') = 'array'
                     THEN i.evidence -> 'observation_ids'
                     ELSE '[]'::jsonb END
              )
            )
        )
     UNION
     SELECT i.canonical_entity_id
       FROM private.current_identity_links i
      WHERE i.source_id = ANY(v_official_source_ids)
        AND i.status = 'verified'
        AND i.entity_type IN ('organization','event','card','fight')
        AND (
          i.organization_scope IS NULL
          OR pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
        )
   );

  v_truncated := v_observation_count > 5000
    OR v_candidate_count > 5000
    OR v_official_link_count > 5000
    OR v_canonical_entity_count > 5000
    OR v_source_lineage_count > 5000;

  SELECT COALESCE(
      pg_catalog.jsonb_agg(pg_catalog.to_jsonb(page_rows)
        ORDER BY page_rows.observed_at, page_rows.observation_id),
      '[]'::jsonb
    )
    INTO v_observations
    FROM (
      SELECT o.*
        FROM private.source_observations o
       WHERE o.collection_id = v_collection_id
       ORDER BY o.observed_at, o.observation_id
       LIMIT 5000
    ) page_rows;

  SELECT COALESCE(
      pg_catalog.jsonb_agg(pg_catalog.to_jsonb(page_rows)
        ORDER BY page_rows.source_id, page_rows.entity_type, page_rows.external_id),
      '[]'::jsonb
    )
    INTO v_candidates
    FROM (
      SELECT i.*
        FROM private.current_identity_links i
       WHERE i.source_id = 'ufcalendar_rest'
         AND i.status = 'candidate'
         AND i.entity_type IN ('organization','event','card','fight')
         AND pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
         AND EXISTS (
           SELECT 1
           FROM private.source_observations o
           WHERE o.collection_id = v_collection_id
             AND o.source_id = i.source_id
             AND o.entity_type = i.entity_type
             AND o.external_id = i.external_id
             AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
             AND o.observation_id IN (
               SELECT pg_catalog.jsonb_array_elements_text(
                 CASE WHEN pg_catalog.jsonb_typeof(i.evidence -> 'observation_ids') = 'array'
                      THEN i.evidence -> 'observation_ids'
                      ELSE '[]'::jsonb END
               )
             )
         )
       ORDER BY i.source_id, i.entity_type, i.external_id
       LIMIT 5000
    ) page_rows;

  SELECT COALESCE(
      pg_catalog.jsonb_agg(pg_catalog.to_jsonb(page_rows)
        ORDER BY page_rows.source_id, page_rows.entity_type, page_rows.external_id),
      '[]'::jsonb
    )
    INTO v_official_links
    FROM (
      SELECT i.*
        FROM private.current_identity_links i
       WHERE i.source_id = ANY(v_official_source_ids)
         AND i.status = 'verified'
         AND i.entity_type IN ('organization','event','card','fight')
         AND (
           i.organization_scope IS NULL
           OR pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
         )
       ORDER BY i.source_id, i.entity_type, i.external_id
       LIMIT 5000
    ) page_rows;

  SELECT COALESCE(
      pg_catalog.jsonb_agg(pg_catalog.jsonb_build_object('id', page_rows.id, 'entity_type', page_rows.entity_type)
        ORDER BY page_rows.id),
      '[]'::jsonb
    )
    INTO v_canonical_entities
    FROM (
      SELECT e.id, e.entity_type
        FROM private.canonical_entities e
       WHERE e.id IN (
         SELECT i.canonical_entity_id
           FROM private.current_identity_links i
          WHERE i.source_id = 'ufcalendar_rest'
            AND i.status = 'candidate'
            AND i.entity_type IN ('organization','event','card','fight')
            AND pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
            AND EXISTS (
              SELECT 1
              FROM private.source_observations o
              WHERE o.collection_id = v_collection_id
                AND o.source_id = i.source_id
                AND o.entity_type = i.entity_type
                AND o.external_id = i.external_id
                AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
                AND o.observation_id IN (
                  SELECT pg_catalog.jsonb_array_elements_text(
                    CASE WHEN pg_catalog.jsonb_typeof(i.evidence -> 'observation_ids') = 'array'
                         THEN i.evidence -> 'observation_ids'
                         ELSE '[]'::jsonb END
                  )
                )
            )
         UNION
         SELECT i.canonical_entity_id
           FROM private.current_identity_links i
          WHERE i.source_id = ANY(v_official_source_ids)
            AND i.status = 'verified'
            AND i.entity_type IN ('organization','event','card','fight')
            AND (
              i.organization_scope IS NULL
              OR pg_catalog.lower(pg_catalog.btrim(i.organization_scope)) = ANY(v_organizations)
            )
       )
       ORDER BY e.id
       LIMIT 5000
    ) page_rows;

  SELECT COALESCE(
      pg_catalog.jsonb_agg(pg_catalog.to_jsonb(page_rows)
        ORDER BY page_rows.source_a_id, page_rows.source_b_id, page_rows.field_path),
      '[]'::jsonb
    )
    INTO v_source_lineages
    FROM (
      SELECT l.*
        FROM private.current_source_lineages l
       WHERE l.field_path IS NOT NULL
         AND pg_catalog.btrim(l.field_path) <> ''
         AND (
           (l.source_a_id = 'ufcalendar_rest' AND l.source_b_id = ANY(v_scoped_official_source_ids))
           OR (l.source_b_id = 'ufcalendar_rest' AND l.source_a_id = ANY(v_scoped_official_source_ids))
         )
       ORDER BY l.source_a_id, l.source_b_id, l.field_path
       LIMIT 5000
    ) page_rows;

  RETURN pg_catalog.jsonb_build_object(
    'context_version', 1,
    'context_complete', NOT v_truncated,
    'truncated', v_truncated,
    'collection', v_collection,
    'observations', v_observations,
    'candidate_identity_links', v_candidates,
    'verified_official_links', v_official_links,
    'canonical_entities', v_canonical_entities,
    'source_lineages', v_source_lineages,
    'context_metadata', pg_catalog.jsonb_build_object(
      'collection_id', v_collection_id,
      'observation_count', v_observation_count,
      'candidate_identity_count', v_candidate_count,
      'verified_official_link_count', v_official_link_count,
      'canonical_entity_count', v_canonical_entity_count,
      'source_lineage_count', v_source_lineage_count,
      'maximum_rows_per_section', 5000
    )
  );
END;
$$;

REVOKE ALL ON FUNCTION public.read_identity_qualification_context_v1(jsonb)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.read_identity_qualification_context_v1(jsonb)
  TO service_role;

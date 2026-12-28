\set ON_ERROR_STOP on

-- RPC contract candidates for disposable PostgreSQL 17 only.
-- This file is deliberately not a Supabase migration and must never be
-- applied to a hosted project.

CREATE TABLE private.registry_write_requests (
  request_id uuid PRIMARY KEY,
  phase text NOT NULL CHECK (phase IN ('identity', 'resolution')),
  payload_hash text NOT NULL CHECK (payload_hash ~ '^[0-9a-f]{64}$'),
  result jsonb NOT NULL CHECK (jsonb_typeof(result) = 'object'),
  recorded_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE private.registry_write_requests ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON private.registry_write_requests FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON private.registry_write_requests TO service_role;
REVOKE UPDATE, DELETE, TRUNCATE ON private.registry_write_requests FROM service_role;
CREATE TRIGGER registry_write_requests_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.registry_write_requests
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER registry_write_requests_no_truncate
  BEFORE TRUNCATE ON private.registry_write_requests
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();

CREATE FUNCTION public.record_identity_batch_v1(p_batch jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_request_id uuid;
  v_hash text;
  v_existing private.registry_write_requests%ROWTYPE;
  v_entity_json jsonb;
  v_identity_json jsonb;
  v_lineage_json jsonb;
  v_entity private.canonical_entities%ROWTYPE;
  v_identity private.identity_link_decisions%ROWTYPE;
  v_lineage private.source_lineages%ROWTYPE;
  v_existing_identity private.identity_link_decisions%ROWTYPE;
  v_existing_lineage private.source_lineages%ROWTYPE;
  v_entity_count integer := 0;
  v_identity_count integer := 0;
  v_lineage_count integer := 0;
  v_result jsonb;
  v_rows integer;
BEGIN
  IF p_batch IS NULL OR pg_catalog.jsonb_typeof(p_batch) IS DISTINCT FROM 'object'
     OR (SELECT pg_catalog.count(*) FROM pg_catalog.jsonb_object_keys(p_batch))
        <> 4
     OR NOT (p_batch ? 'request_id')
     OR NOT (p_batch ? 'entities')
     OR NOT (p_batch ? 'identity_links')
     OR NOT (p_batch ? 'source_lineages') THEN
    RAISE EXCEPTION 'identity batch must contain exactly request_id, entities, identity_links and source_lineages';
  END IF;
  IF pg_catalog.jsonb_typeof(p_batch -> 'entities') IS DISTINCT FROM 'array'
     OR pg_catalog.jsonb_typeof(p_batch -> 'identity_links') IS DISTINCT FROM 'array'
     OR pg_catalog.jsonb_typeof(p_batch -> 'source_lineages') IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'identity batch members must be arrays';
  END IF;
  v_request_id := (p_batch ->> 'request_id')::uuid;
  v_hash := pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to((p_batch - 'request_id')::text, 'UTF8')), 'hex');
  PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('registry:' || v_request_id::text, 0));

  SELECT * INTO v_existing FROM private.registry_write_requests
    WHERE request_id = v_request_id;
  IF FOUND THEN
    IF v_existing.phase <> 'identity' OR v_existing.payload_hash <> v_hash THEN
      RAISE EXCEPTION 'request_id was already used with a different phase or payload';
    END IF;
    RETURN pg_catalog.jsonb_set(v_existing.result, '{status}', '"already_recorded"'::jsonb);
  END IF;

  FOR v_entity_json IN SELECT value FROM pg_catalog.jsonb_array_elements(p_batch -> 'entities')
  LOOP
    IF pg_catalog.jsonb_typeof(v_entity_json) IS DISTINCT FROM 'object'
       OR EXISTS (SELECT 1 FROM pg_catalog.jsonb_object_keys(v_entity_json) AS keys(key) WHERE key NOT IN ('id','entity_type')) THEN
      RAISE EXCEPTION 'canonical entity contains unsupported keys';
    END IF;
    v_entity := pg_catalog.jsonb_populate_record(NULL::private.canonical_entities, v_entity_json);
    IF v_entity.id IS NULL OR v_entity.entity_type IS NULL THEN
      RAISE EXCEPTION 'canonical entity requires id and entity_type';
    END IF;
    INSERT INTO private.canonical_entities(id, entity_type)
      VALUES (v_entity.id, v_entity.entity_type)
      ON CONFLICT (id) DO NOTHING;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows = 0 AND NOT EXISTS (
      SELECT 1 FROM private.canonical_entities
      WHERE id = v_entity.id AND entity_type = v_entity.entity_type
    ) THEN
      RAISE EXCEPTION 'canonical entity id already exists with different content';
    END IF;
    v_entity_count := v_entity_count + 1;
  END LOOP;

  FOR v_identity_json IN SELECT value FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links')
  LOOP
    IF pg_catalog.jsonb_typeof(v_identity_json) IS DISTINCT FROM 'object'
       OR EXISTS (
         SELECT 1 FROM pg_catalog.jsonb_object_keys(v_identity_json) AS keys(key)
         WHERE key NOT IN (
           'decision_id','source_id','entity_type','external_id','organization_scope',
           'canonical_entity_id','status','basis','evidence','rule_version',
           'redirect_target_source_id','redirect_target_external_id',
           'redirect_target_organization_scope','decided_at','supersedes_decision_id'
         )
       ) THEN
      RAISE EXCEPTION 'identity link contains unsupported keys';
    END IF;
    v_identity := pg_catalog.jsonb_populate_record(NULL::private.identity_link_decisions, v_identity_json);
    IF v_identity.decision_id IS NULL OR v_identity.decided_at IS NULL THEN
      RAISE EXCEPTION 'identity link requires stable decision_id and decided_at';
    END IF;
    v_identity.source_id := pg_catalog.lower(pg_catalog.btrim(v_identity.source_id));
    IF v_identity.redirect_target_source_id IS NOT NULL THEN
      v_identity.redirect_target_source_id := pg_catalog.lower(pg_catalog.btrim(v_identity.redirect_target_source_id));
    END IF;
    IF v_identity.organization_scope IS NOT NULL THEN
      v_identity.organization_scope := pg_catalog.lower(pg_catalog.btrim(v_identity.organization_scope));
    END IF;
    IF v_identity.redirect_target_organization_scope IS NOT NULL THEN
      v_identity.redirect_target_organization_scope := pg_catalog.lower(pg_catalog.btrim(v_identity.redirect_target_organization_scope));
    END IF;
    INSERT INTO private.identity_link_decisions (
      decision_id, source_id, entity_type, external_id, organization_scope,
      canonical_entity_id, status, basis, evidence, rule_version,
      redirect_target_source_id, redirect_target_external_id,
      redirect_target_organization_scope, decided_at, supersedes_decision_id
    ) VALUES (
      v_identity.decision_id, v_identity.source_id, v_identity.entity_type,
      v_identity.external_id, v_identity.organization_scope,
      v_identity.canonical_entity_id, v_identity.status, v_identity.basis,
      v_identity.evidence, v_identity.rule_version,
      v_identity.redirect_target_source_id, v_identity.redirect_target_external_id,
      CASE WHEN v_identity.redirect_target_organization_scope IS NULL THEN NULL
           ELSE pg_catalog.lower(pg_catalog.btrim(v_identity.redirect_target_organization_scope)) END,
      v_identity.decided_at, v_identity.supersedes_decision_id
    ) ON CONFLICT (decision_id) DO NOTHING;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows = 0 THEN
      SELECT * INTO v_existing_identity FROM private.identity_link_decisions
        WHERE decision_id = v_identity.decision_id;
      IF ROW(
        v_existing_identity.source_id, v_existing_identity.entity_type,
        v_existing_identity.external_id, v_existing_identity.organization_scope,
        v_existing_identity.canonical_entity_id, v_existing_identity.status,
        v_existing_identity.basis, v_existing_identity.evidence,
        v_existing_identity.rule_version, v_existing_identity.redirect_target_source_id,
        v_existing_identity.redirect_target_external_id,
        v_existing_identity.redirect_target_organization_scope,
        v_existing_identity.decided_at, v_existing_identity.supersedes_decision_id
      ) IS DISTINCT FROM ROW(
        v_identity.source_id, v_identity.entity_type, v_identity.external_id,
        v_identity.organization_scope, v_identity.canonical_entity_id, v_identity.status,
        v_identity.basis, v_identity.evidence, v_identity.rule_version,
        v_identity.redirect_target_source_id, v_identity.redirect_target_external_id,
        v_identity.redirect_target_organization_scope, v_identity.decided_at,
        v_identity.supersedes_decision_id
      ) THEN
        RAISE EXCEPTION 'identity decision_id already exists with different content';
      END IF;
    END IF;
    v_identity_count := v_identity_count + 1;
  END LOOP;

  FOR v_lineage_json IN SELECT value FROM pg_catalog.jsonb_array_elements(p_batch -> 'source_lineages')
  LOOP
    IF pg_catalog.jsonb_typeof(v_lineage_json) IS DISTINCT FROM 'object'
       OR EXISTS (
         SELECT 1 FROM pg_catalog.jsonb_object_keys(v_lineage_json) AS keys(key)
         WHERE key NOT IN (
           'lineage_decision_id','source_a_id','source_b_id','relationship',
           'field_path','upstream_source_id','basis','evidence','decided_at',
           'supersedes_decision_id'
         )
       ) THEN
      RAISE EXCEPTION 'source lineage contains unsupported keys';
    END IF;
    v_lineage := pg_catalog.jsonb_populate_record(NULL::private.source_lineages, v_lineage_json);
    IF v_lineage.lineage_decision_id IS NULL OR v_lineage.decided_at IS NULL THEN
      RAISE EXCEPTION 'source lineage requires stable lineage_decision_id and decided_at';
    END IF;
    v_lineage.source_a_id := pg_catalog.lower(pg_catalog.btrim(v_lineage.source_a_id));
    v_lineage.source_b_id := pg_catalog.lower(pg_catalog.btrim(v_lineage.source_b_id));
    IF v_lineage.upstream_source_id IS NOT NULL THEN
      v_lineage.upstream_source_id := pg_catalog.lower(pg_catalog.btrim(v_lineage.upstream_source_id));
    END IF;
    IF v_lineage.source_a_id > v_lineage.source_b_id THEN
      RAISE EXCEPTION 'source lineage source ids must be sorted';
    END IF;
    INSERT INTO private.source_lineages (
      lineage_decision_id, source_a_id, source_b_id, relationship,
      field_path, upstream_source_id, basis, evidence, decided_at,
      supersedes_decision_id
    ) VALUES (
      v_lineage.lineage_decision_id, v_lineage.source_a_id, v_lineage.source_b_id,
      v_lineage.relationship, v_lineage.field_path, v_lineage.upstream_source_id,
      v_lineage.basis, v_lineage.evidence, v_lineage.decided_at,
      v_lineage.supersedes_decision_id
    ) ON CONFLICT (lineage_decision_id) DO NOTHING;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows = 0 THEN
      SELECT * INTO v_existing_lineage FROM private.source_lineages
        WHERE lineage_decision_id = v_lineage.lineage_decision_id;
      IF ROW(
        v_existing_lineage.source_a_id, v_existing_lineage.source_b_id,
        v_existing_lineage.relationship, v_existing_lineage.field_path,
        v_existing_lineage.upstream_source_id, v_existing_lineage.basis,
        v_existing_lineage.evidence, v_existing_lineage.decided_at,
        v_existing_lineage.supersedes_decision_id
      ) IS DISTINCT FROM ROW(
        v_lineage.source_a_id, v_lineage.source_b_id, v_lineage.relationship,
        v_lineage.field_path, v_lineage.upstream_source_id, v_lineage.basis,
        v_lineage.evidence, v_lineage.decided_at, v_lineage.supersedes_decision_id
      ) THEN
        RAISE EXCEPTION 'lineage decision_id already exists with different content';
      END IF;
    END IF;
    v_lineage_count := v_lineage_count + 1;
  END LOOP;

  v_result := pg_catalog.jsonb_build_object(
    'status','recorded','request_id',v_request_id,
    'entities',v_entity_count,'identity_links',v_identity_count,
    'source_lineages',v_lineage_count
  );
  INSERT INTO private.registry_write_requests(request_id,phase,payload_hash,result)
    VALUES (v_request_id,'identity',v_hash,v_result);
  RETURN v_result;
END;
$$;

CREATE FUNCTION public.record_resolution_batch_v1(p_batch jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_request_id uuid;
  v_hash text;
  v_existing private.registry_write_requests%ROWTYPE;
  v_decision_json jsonb;
  v_link_json jsonb;
  v_decision private.resolution_decisions%ROWTYPE;
  v_link private.resolution_decision_observations%ROWTYPE;
  v_existing_decision private.resolution_decisions%ROWTYPE;
  v_existing_link private.resolution_decision_observations%ROWTYPE;
  v_decision_count integer := 0;
  v_link_count integer := 0;
  v_new_decision_ids uuid[] := ARRAY[]::uuid[];
  v_rows integer;
  v_result jsonb;
BEGIN
  IF p_batch IS NULL OR pg_catalog.jsonb_typeof(p_batch) IS DISTINCT FROM 'object'
     OR (SELECT pg_catalog.count(*) FROM pg_catalog.jsonb_object_keys(p_batch)) <> 3
     OR NOT (p_batch ? 'request_id')
     OR NOT (p_batch ? 'decisions')
     OR NOT (p_batch ? 'decision_observations')
     OR pg_catalog.jsonb_typeof(p_batch -> 'decisions') IS DISTINCT FROM 'array'
     OR pg_catalog.jsonb_typeof(p_batch -> 'decision_observations') IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'resolution batch must contain request_id, decisions and decision_observations arrays';
  END IF;
  v_request_id := (p_batch ->> 'request_id')::uuid;
  v_hash := pg_catalog.encode(pg_catalog.sha256(pg_catalog.convert_to((p_batch - 'request_id')::text, 'UTF8')), 'hex');
  PERFORM pg_catalog.pg_advisory_xact_lock(pg_catalog.hashtextextended('registry:' || v_request_id::text, 0));

  SELECT * INTO v_existing FROM private.registry_write_requests
    WHERE request_id = v_request_id;
  IF FOUND THEN
    IF v_existing.phase <> 'resolution' OR v_existing.payload_hash <> v_hash THEN
      RAISE EXCEPTION 'request_id was already used with a different phase or payload';
    END IF;
    RETURN pg_catalog.jsonb_set(v_existing.result, '{status}', '"already_recorded"'::jsonb);
  END IF;

  FOR v_decision_json IN SELECT value FROM pg_catalog.jsonb_array_elements(p_batch -> 'decisions')
  LOOP
    IF pg_catalog.jsonb_typeof(v_decision_json) IS DISTINCT FROM 'object'
       OR EXISTS (
         SELECT 1 FROM pg_catalog.jsonb_object_keys(v_decision_json) AS keys(key)
         WHERE key NOT IN (
           'decision_id','canonical_entity_id','field_path','status','reliability',
           'resolved_value','reason_codes','rule_version','decided_at','supersedes_decision_id'
         )
       ) THEN
      RAISE EXCEPTION 'resolution decision contains unsupported keys';
    END IF;
    v_decision := pg_catalog.jsonb_populate_record(NULL::private.resolution_decisions, v_decision_json);
    IF v_decision.decision_id IS NULL OR v_decision.decided_at IS NULL THEN
      RAISE EXCEPTION 'resolution decision requires stable decision_id and decided_at';
    END IF;
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at, supersedes_decision_id
    ) VALUES (
      v_decision.decision_id, v_decision.canonical_entity_id, v_decision.field_path,
      v_decision.status, v_decision.reliability, v_decision.resolved_value,
      v_decision.reason_codes, v_decision.rule_version, v_decision.decided_at,
      v_decision.supersedes_decision_id
    ) ON CONFLICT (decision_id) DO NOTHING;
    GET DIAGNOSTICS v_rows = ROW_COUNT;
    IF v_rows = 1 THEN
      v_new_decision_ids := pg_catalog.array_append(v_new_decision_ids,v_decision.decision_id);
    ELSE
      SELECT * INTO v_existing_decision FROM private.resolution_decisions
        WHERE decision_id = v_decision.decision_id;
      IF ROW(
        v_existing_decision.canonical_entity_id, v_existing_decision.field_path,
        v_existing_decision.status, v_existing_decision.reliability,
        v_existing_decision.resolved_value, v_existing_decision.reason_codes,
        v_existing_decision.rule_version, v_existing_decision.decided_at,
        v_existing_decision.supersedes_decision_id
      ) IS DISTINCT FROM ROW(
        v_decision.canonical_entity_id, v_decision.field_path, v_decision.status,
        v_decision.reliability, v_decision.resolved_value, v_decision.reason_codes,
        v_decision.rule_version, v_decision.decided_at, v_decision.supersedes_decision_id
      ) THEN
        RAISE EXCEPTION 'resolution decision_id already exists with different content';
      END IF;
    END IF;
    v_decision_count := v_decision_count + 1;
  END LOOP;

  FOR v_link_json IN SELECT value FROM pg_catalog.jsonb_array_elements(p_batch -> 'decision_observations')
  LOOP
    IF pg_catalog.jsonb_typeof(v_link_json) IS DISTINCT FROM 'object'
       OR EXISTS (
         SELECT 1 FROM pg_catalog.jsonb_object_keys(v_link_json) AS keys(key)
         WHERE key NOT IN ('decision_id','observation_id','relation','position')
       ) THEN
      RAISE EXCEPTION 'decision observation contains unsupported keys';
    END IF;
    v_link := pg_catalog.jsonb_populate_record(NULL::private.resolution_decision_observations, v_link_json);
    IF NOT (v_link.decision_id = ANY(v_new_decision_ids)) THEN
      -- Existing decisions are immutable snapshots: a later request may replay
      -- their exact links, but cannot append new evidence to an old decision.
      SELECT * INTO v_existing_link FROM private.resolution_decision_observations
        WHERE decision_id = v_link.decision_id AND observation_id = v_link.observation_id;
      IF NOT FOUND THEN
        RAISE EXCEPTION 'existing resolution decision cannot receive new observation links';
      END IF;
      IF ROW(v_existing_link.relation,v_existing_link.position)
         IS DISTINCT FROM ROW(v_link.relation,v_link.position) THEN
        RAISE EXCEPTION 'decision observation link already exists with different content';
      END IF;
    ELSE
      INSERT INTO private.resolution_decision_observations(
        decision_id, observation_id, relation, position
      ) VALUES (
        v_link.decision_id, v_link.observation_id, v_link.relation, v_link.position
      ) ON CONFLICT (decision_id, observation_id) DO NOTHING;
      GET DIAGNOSTICS v_rows = ROW_COUNT;
      IF v_rows = 0 THEN
        SELECT * INTO v_existing_link FROM private.resolution_decision_observations
          WHERE decision_id = v_link.decision_id AND observation_id = v_link.observation_id;
        IF ROW(v_existing_link.relation,v_existing_link.position)
           IS DISTINCT FROM ROW(v_link.relation,v_link.position) THEN
          RAISE EXCEPTION 'decision observation link already exists with different content';
        END IF;
      END IF;
    END IF;
    v_link_count := v_link_count + 1;
  END LOOP;

  v_result := pg_catalog.jsonb_build_object(
    'status','recorded','request_id',v_request_id,
    'decisions',v_decision_count,'decision_observations',v_link_count
  );
  INSERT INTO private.registry_write_requests(request_id,phase,payload_hash,result)
    VALUES (v_request_id,'resolution',v_hash,v_result);
  RETURN v_result;
END;
$$;

CREATE FUNCTION public.read_resolver_context_v1(p_filter jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = ''
AS $$
DECLARE
  v_collection_id uuid;
  v_limit integer;
  v_offset integer;
  v_collection jsonb;
  v_observations jsonb;
  v_identity_links jsonb;
  v_source_lineages jsonb;
  v_resolution_decisions jsonb;
  v_resolution_observations jsonb;
  v_has_more boolean;
BEGIN
  IF p_filter IS NULL OR pg_catalog.jsonb_typeof(p_filter) IS DISTINCT FROM 'object'
     OR EXISTS (
       SELECT 1 FROM pg_catalog.jsonb_object_keys(p_filter) AS keys(key)
       WHERE key NOT IN ('collection_id','limit','offset')
     )
     OR NOT (p_filter ? 'collection_id')
     OR NULLIF(pg_catalog.btrim(p_filter ->> 'collection_id'),'') IS NULL THEN
    RAISE EXCEPTION 'read filter requires collection_id and accepts only limit and offset';
  END IF;
  v_collection_id := (p_filter ->> 'collection_id')::uuid;
  v_limit := COALESCE((p_filter ->> 'limit')::integer,100);
  v_offset := COALESCE((p_filter ->> 'offset')::integer,0);
  IF v_limit < 1 OR v_limit > 500 OR v_offset < 0 THEN
    RAISE EXCEPTION 'invalid pagination bounds';
  END IF;

  SELECT pg_catalog.to_jsonb(c) INTO v_collection
    FROM private.source_collections c WHERE c.collection_id = v_collection_id;
  IF v_collection IS NULL THEN
    RAISE EXCEPTION 'collection_id does not exist';
  END IF;

  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(page_rows)
           ORDER BY page_rows.observed_at,page_rows.observation_id),'[]'::jsonb)
    INTO v_observations
    FROM (
      SELECT o.* FROM private.source_observations o
      WHERE o.collection_id = v_collection_id
      ORDER BY o.observed_at,o.observation_id
      LIMIT v_limit OFFSET v_offset
    ) page_rows;

  SELECT EXISTS (
    SELECT 1 FROM private.source_observations o
    WHERE o.collection_id = v_collection_id
    ORDER BY o.observed_at,o.observation_id
    OFFSET v_offset + v_limit LIMIT 1
  ) INTO v_has_more;

  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(i)
           ORDER BY i.source_id,i.entity_type,i.external_id), '[]'::jsonb)
    INTO v_identity_links
    FROM private.current_identity_links i
    WHERE EXISTS (
      SELECT 1 FROM private.source_observations o
      WHERE o.collection_id = v_collection_id
        AND o.source_id = i.source_id
        AND o.entity_type = i.entity_type
        AND o.external_id = i.external_id
        AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
      ORDER BY o.observed_at,o.observation_id
      LIMIT v_limit OFFSET v_offset
    );

  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(l)
           ORDER BY l.source_a_id,l.source_b_id,l.field_path NULLS FIRST), '[]'::jsonb)
    INTO v_source_lineages
    FROM private.current_source_lineages l
    WHERE EXISTS (
      SELECT 1
      FROM private.source_observations o
      WHERE o.collection_id = v_collection_id
        AND (l.source_a_id = o.source_id OR l.source_b_id = o.source_id)
        AND (l.field_path IS NULL OR EXISTS (
          SELECT 1 FROM private.source_observations op
          WHERE op.collection_id = v_collection_id
            AND op.field_path = l.field_path
        ))
      ORDER BY o.observed_at,o.observation_id
      LIMIT v_limit OFFSET v_offset
    );

  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(d)
           ORDER BY d.canonical_entity_id,d.field_path), '[]'::jsonb)
    INTO v_resolution_decisions
    FROM private.current_resolution_decisions d
    WHERE EXISTS (
      SELECT 1 FROM private.current_identity_links i
      JOIN (
        SELECT o.source_id,o.entity_type,o.external_id,o.organization_scope
        FROM private.source_observations o
        WHERE o.collection_id=v_collection_id
        ORDER BY o.observed_at,o.observation_id
        LIMIT v_limit OFFSET v_offset
      ) o
        ON o.source_id=i.source_id AND o.entity_type=i.entity_type
       AND o.external_id=i.external_id
       AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
      WHERE i.status='verified'
        AND i.canonical_entity_id=d.canonical_entity_id
    );

  SELECT COALESCE(pg_catalog.jsonb_agg(pg_catalog.to_jsonb(r)
           ORDER BY r.canonical_entity_id,r.field_path,r.relation,r.position), '[]'::jsonb)
    INTO v_resolution_observations
    FROM private.current_resolution_decision_observations r
    WHERE EXISTS (
      SELECT 1 FROM private.current_identity_links i
      JOIN (
        SELECT o.source_id,o.entity_type,o.external_id,o.organization_scope
        FROM private.source_observations o
        WHERE o.collection_id=v_collection_id
        ORDER BY o.observed_at,o.observation_id
        LIMIT v_limit OFFSET v_offset
      ) o
        ON o.source_id=i.source_id AND o.entity_type=i.entity_type
       AND o.external_id=i.external_id
       AND o.organization_scope IS NOT DISTINCT FROM i.organization_scope
      WHERE i.status='verified'
        AND i.canonical_entity_id=r.canonical_entity_id
    );

  RETURN pg_catalog.jsonb_build_object(
    'collection',v_collection,'observations',v_observations,
    'identity_links',v_identity_links,'source_lineages',v_source_lineages,
    'resolution_decisions',v_resolution_decisions,
    'resolution_decision_observations',v_resolution_observations,
    'pagination',pg_catalog.jsonb_build_object(
      'limit',v_limit,'offset',v_offset,
      'next_offset',CASE WHEN v_has_more THEN v_offset + v_limit ELSE NULL END,
      'has_more',v_has_more
    )
  );
END;
$$;

REVOKE ALL ON FUNCTION public.record_identity_batch_v1(jsonb),
  public.record_resolution_batch_v1(jsonb),
  public.read_resolver_context_v1(jsonb)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_identity_batch_v1(jsonb),
  public.record_resolution_batch_v1(jsonb),
  public.read_resolver_context_v1(jsonb)
  TO service_role;

-- Permission boundary checks: public roles cannot execute the wrappers.
DO $$
BEGIN
  IF pg_catalog.has_function_privilege('anon','public.record_identity_batch_v1(jsonb)','EXECUTE')
     OR pg_catalog.has_function_privilege('authenticated','public.record_resolution_batch_v1(jsonb)','EXECUTE')
     OR pg_catalog.has_function_privilege('anon','public.read_resolver_context_v1(jsonb)','EXECUTE') THEN
    RAISE EXCEPTION 'public roles unexpectedly have registry RPC execution';
  END IF;
  IF NOT pg_catalog.has_function_privilege('service_role','public.record_identity_batch_v1(jsonb)','EXECUTE')
     OR NOT pg_catalog.has_function_privilege('service_role','public.record_resolution_batch_v1(jsonb)','EXECUTE')
     OR NOT pg_catalog.has_function_privilege('service_role','public.read_resolver_context_v1(jsonb)','EXECUTE') THEN
    RAISE EXCEPTION 'service_role is missing registry RPC execution';
  END IF;
END
$;

-- Verify the security contract of every RPC wrapper, not just its grants.
DO $
DECLARE
  v_oid regprocedure;
BEGIN
  FOREACH v_oid IN ARRAY ARRAY[
    'public.record_identity_batch_v1(jsonb)'::regprocedure,
    'public.record_resolution_batch_v1(jsonb)'::regprocedure,
    'public.read_resolver_context_v1(jsonb)'::regprocedure
  ]
  LOOP
    IF (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid = v_oid)
       OR NOT (SELECT proconfig @> ARRAY['search_path=""']
                 FROM pg_catalog.pg_proc WHERE oid = v_oid) THEN
      RAISE EXCEPTION 'registry RPC must be SECURITY INVOKER with an empty search_path: %',v_oid;
    END IF;
  END LOOP;
  IF has_function_privilege('anon','public.record_identity_batch_v1(jsonb)','EXECUTE')
     OR has_function_privilege('authenticated','public.record_identity_batch_v1(jsonb)','EXECUTE')
     OR has_function_privilege('anon','public.record_resolution_batch_v1(jsonb)','EXECUTE')
     OR has_function_privilege('authenticated','public.record_resolution_batch_v1(jsonb)','EXECUTE')
     OR has_function_privilege('anon','public.read_resolver_context_v1(jsonb)','EXECUTE')
     OR has_function_privilege('authenticated','public.read_resolver_context_v1(jsonb)','EXECUTE') THEN
    RAISE EXCEPTION 'public roles unexpectedly have registry RPC execution';
  END IF;
  IF NOT has_function_privilege('service_role','public.record_identity_batch_v1(jsonb)','EXECUTE')
     OR NOT has_function_privilege('service_role','public.record_resolution_batch_v1(jsonb)','EXECUTE')
     OR NOT has_function_privilege('service_role','public.read_resolver_context_v1(jsonb)','EXECUTE') THEN
    RAISE EXCEPTION 'service_role is missing registry RPC execution';
  END IF;
END
$;

SET ROLE service_role;
DO $
DECLARE
  v_identity_batch jsonb;
  v_identity_result jsonb;
  v_resolution_batch jsonb;
  v_resolution_result jsonb;
  v_source_batch jsonb;
  v_read jsonb;
  v_bad jsonb;
  v_failed boolean := false;
  v_request_identity constant uuid := '60000000-0000-0000-0000-000000000001';
  v_request_resolution constant uuid := '60000000-0000-0000-0000-000000000002';
  v_entity constant uuid := '60000000-0000-0000-0000-000000000010';
  v_identity_decision constant uuid := '60000000-0000-0000-0000-000000000011';
  v_lineage_decision constant uuid := '60000000-0000-0000-0000-000000000012';
  v_collection constant uuid := '60000000-0000-0000-0000-000000000020';
  v_resolution_decision constant uuid := '60000000-0000-0000-0000-000000000030';
BEGIN
  v_identity_batch := pg_catalog.jsonb_build_object(
    'request_id',v_request_identity,
    'entities',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object('id',v_entity,'entity_type','event')),
    'identity_links',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'decision_id',v_identity_decision,'source_id','ufcalendar_rest','entity_type','event',
      'external_id','3554','organization_scope','UFC','canonical_entity_id',v_entity,
      'status','verified','basis','stable_external_id_mapping',
      'evidence',pg_catalog.jsonb_build_object('kind','direct_source_comparison','reference','fixture:verified-event'),
      'rule_version','identity-rules-test','decided_at','2026-12-28T13:00:00Z'
    )),
    'source_lineages',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'lineage_decision_id',v_lineage_decision,'source_a_id','rpc_official',
      'source_b_id','ufcalendar_rest','relationship','unknown','field_path',NULL,
      'basis','not_assessed','evidence',pg_catalog.jsonb_build_object('kind','review_note','reference','fixture:unknown-lineage'),
      'decided_at','2026-12-28T13:00:00Z'
    ))
  );
  v_identity_result := public.record_identity_batch_v1(v_identity_batch);
  IF v_identity_result ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'identity batch was not recorded'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM private.registry_write_requests
    WHERE request_id = v_request_identity
      AND payload_hash ~ '^[0-9a-f]{64}
  IF public.record_identity_batch_v1(v_identity_batch) ->> 'status' <> 'already_recorded' THEN
    RAISE EXCEPTION 'identity request replay was not idempotent';
  END IF;
  v_bad := pg_catalog.jsonb_set(v_identity_batch,'{entities,0,entity_type}','"fighter"');
  v_failed := false;
  BEGIN PERFORM public.record_identity_batch_v1(v_bad); EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'changed payload reused an identity request_id'; END IF;

  -- A failing Phase 2 batch must roll back earlier entity inserts and its request key.
  v_bad := pg_catalog.jsonb_set(v_identity_batch,'{request_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000003'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{entities,0,id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000040'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{source_lineages,0,lineage_decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000041'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{source_lineages,0,upstream_source_id}',
    pg_catalog.to_jsonb('unrelated_source'::text));
  v_failed := false;
  BEGIN
    PERFORM public.record_identity_batch_v1(v_bad);
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed
     OR EXISTS (SELECT 1 FROM private.canonical_entities
                WHERE id = '60000000-0000-0000-0000-000000000040')
     OR EXISTS (SELECT 1 FROM private.registry_write_requests
                WHERE request_id = '60000000-0000-0000-0000-000000000003') THEN
    RAISE EXCEPTION 'failed Phase 2 batch left partial registry writes';
  END IF;

  v_source_batch := pg_catalog.jsonb_build_object(
    'collection',pg_catalog.jsonb_build_object(
      'collection_id',v_collection,'source_id','ufcalendar_rest','source_kind','secondary',
      'contract_version','1.0-draft','connector_version','test','started_at','2026-12-28T13:00:00Z',
      'finished_at','2026-12-28T13:00:01Z','status','success','coverage','partial',
      'scope','{}'::jsonb,'field_coverage','{}'::jsonb,'counters','{}'::jsonb,
      'pagination','{}'::jsonb,'errors','[]'::jsonb,'warnings','[]'::jsonb
    ),
    'observations',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'observation_id','fixture-rpc-event-date','collection_id',v_collection,
      'observation_kind','field_value','contract_version','1.0-draft',
      'source_id','ufcalendar_rest','source_kind','secondary','entity_type','event',
      'external_id','3554','organization_scope','ufc','field_path','event.date',
      'raw_value','"2027-01-15"'::jsonb,'normalized_value','"2027-01-15"'::jsonb,
      'value_state','value','observed_at','2026-12-28T13:00:01Z'
    ))
  );
  PERFORM public.record_source_batch_v1(v_source_batch);

  v_resolution_batch := pg_catalog.jsonb_build_object(
    'request_id',v_request_resolution,
    'decisions',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'decision_id',v_resolution_decision,'canonical_entity_id',v_entity,
      'field_path','event.date','status','RESOLVED','reliability','NON_OFFICIAL_TO_CONFIRM',
      'resolved_value','"2027-01-15"'::jsonb,'reason_codes',pg_catalog.jsonb_build_array('SECONDARY_FALLBACK'),
      'rule_version','resolver-rules-test','decided_at','2026-12-28T13:00:02Z'
    )),
    'decision_observations',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'decision_id',v_resolution_decision,'observation_id','fixture-rpc-event-date',
      'relation','selected','position',1
    ))
  );
  v_resolution_result := public.record_resolution_batch_v1(v_resolution_batch);
  IF v_resolution_result ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'resolution batch was not recorded'; END IF;
  IF public.record_resolution_batch_v1(v_resolution_batch) ->> 'status' <> 'already_recorded' THEN
    RAISE EXCEPTION 'resolution request replay was not idempotent';
  END IF;
  v_bad := pg_catalog.jsonb_set(v_resolution_batch,'{decisions,0,rule_version}','"changed"');
  v_failed := false;
  BEGIN PERFORM public.record_resolution_batch_v1(v_bad); EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'changed payload reused a resolution request_id'; END IF;

  -- A failing Phase 3 batch must roll back the decision inserted before its bad FK.
  v_bad := pg_catalog.jsonb_set(v_resolution_batch,'{request_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000004'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{decisions,0,decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000042'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{decision_observations,0,decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000042'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{decision_observations,0,observation_id}',
    pg_catalog.to_jsonb('fixture-missing-observation'::text));
  v_failed := false;
  BEGIN
    PERFORM public.record_resolution_batch_v1(v_bad);
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed
     OR EXISTS (SELECT 1 FROM private.resolution_decisions
                WHERE decision_id = '60000000-0000-0000-0000-000000000042')
     OR EXISTS (SELECT 1 FROM private.registry_write_requests
                WHERE request_id = '60000000-0000-0000-0000-000000000004') THEN
    RAISE EXCEPTION 'failed Phase 3 batch left partial registry writes';
  END IF;

  v_read := public.read_resolver_context_v1(pg_catalog.jsonb_build_object('collection_id',v_collection,'limit',1,'offset',0));
  IF v_read -> 'collection' ->> 'source_id' <> 'ufcalendar_rest'
     OR pg_catalog.jsonb_array_length(v_read -> 'observations') <> 1
     OR pg_catalog.jsonb_array_length(v_read -> 'identity_links') <> 1
     OR pg_catalog.jsonb_array_length(v_read -> 'resolution_decisions') <> 1
     OR NOT EXISTS (
       SELECT 1 FROM pg_catalog.jsonb_array_elements(v_read -> 'source_lineages') AS lineage(value)
       WHERE lineage.value ->> 'lineage_decision_id' = v_lineage_decision::text
     )
     OR (v_read -> 'pagination' ->> 'has_more')::boolean THEN
    RAISE EXCEPTION 'resolver context read returned incomplete or unexpected data: %',v_read;
  END IF;
  v_failed := false;
  BEGIN
    PERFORM public.read_resolver_context_v1(pg_catalog.jsonb_build_object('limit',10));
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'unbounded resolver context read was accepted'; END IF;
END
$$;
RESET ROLE;

  ) THEN
    RAISE EXCEPTION 'registry request must store a 64-character SHA-256 digest';
  END IF;
  IF public.record_identity_batch_v1(v_identity_batch) ->> 'status' <> 'already_recorded' THEN
    RAISE EXCEPTION 'identity request replay was not idempotent';
  END IF;
  v_bad := pg_catalog.jsonb_set(v_identity_batch,'{entities,0,entity_type}','"fighter"');
  v_failed := false;
  BEGIN PERFORM public.record_identity_batch_v1(v_bad); EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'changed payload reused an identity request_id'; END IF;

  v_source_batch := pg_catalog.jsonb_build_object(
    'collection',pg_catalog.jsonb_build_object(
      'collection_id',v_collection,'source_id','ufcalendar_rest','source_kind','secondary',
      'contract_version','1.0-draft','connector_version','test','started_at','2026-12-28T13:00:00Z',
      'finished_at','2026-12-28T13:00:01Z','status','success','coverage','partial',
      'scope','{}'::jsonb,'field_coverage','{}'::jsonb,'counters','{}'::jsonb,
      'pagination','{}'::jsonb,'errors','[]'::jsonb,'warnings','[]'::jsonb
    ),
    'observations',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'observation_id','fixture-rpc-event-date','collection_id',v_collection,
      'observation_kind','field_value','contract_version','1.0-draft',
      'source_id','ufcalendar_rest','source_kind','secondary','entity_type','event',
      'external_id','3554','organization_scope','ufc','field_path','event.date',
      'raw_value','"2027-01-15"'::jsonb,'normalized_value','"2027-01-15"'::jsonb,
      'value_state','value','observed_at','2026-12-28T13:00:01Z'
    ))
  );
  PERFORM public.record_source_batch_v1(v_source_batch);

  v_resolution_batch := pg_catalog.jsonb_build_object(
    'request_id',v_request_resolution,
    'decisions',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'decision_id',v_resolution_decision,'canonical_entity_id',v_entity,
      'field_path','event.date','status','RESOLVED','reliability','NON_OFFICIAL_TO_CONFIRM',
      'resolved_value','"2027-01-15"'::jsonb,'reason_codes',pg_catalog.jsonb_build_array('SECONDARY_FALLBACK'),
      'rule_version','resolver-rules-test','decided_at','2026-12-28T13:00:02Z'
    )),
    'decision_observations',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'decision_id',v_resolution_decision,'observation_id','fixture-rpc-event-date',
      'relation','selected','position',1
    ))
  );
  v_resolution_result := public.record_resolution_batch_v1(v_resolution_batch);
  IF v_resolution_result ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'resolution batch was not recorded'; END IF;
  IF public.record_resolution_batch_v1(v_resolution_batch) ->> 'status' <> 'already_recorded' THEN
    RAISE EXCEPTION 'resolution request replay was not idempotent';
  END IF;
  v_bad := pg_catalog.jsonb_set(v_resolution_batch,'{decisions,0,rule_version}','"changed"');
  v_failed := false;
  BEGIN PERFORM public.record_resolution_batch_v1(v_bad); EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'changed payload reused a resolution request_id'; END IF;

  v_read := public.read_resolver_context_v1(pg_catalog.jsonb_build_object('collection_id',v_collection,'limit',1,'offset',0));
  IF v_read -> 'collection' ->> 'source_id' <> 'ufcalendar_rest'
     OR pg_catalog.jsonb_array_length(v_read -> 'observations') <> 1
     OR pg_catalog.jsonb_array_length(v_read -> 'identity_links') <> 1
     OR pg_catalog.jsonb_array_length(v_read -> 'resolution_decisions') <> 1
     OR NOT EXISTS (
       SELECT 1 FROM pg_catalog.jsonb_array_elements(v_read -> 'source_lineages') AS lineage(value)
       WHERE lineage.value ->> 'lineage_decision_id' = v_lineage_decision::text
     )
     OR (v_read -> 'pagination' ->> 'has_more')::boolean THEN
    RAISE EXCEPTION 'resolver context read returned incomplete or unexpected data: %',v_read;
  END IF;
  v_failed := false;
  BEGIN
    PERFORM public.read_resolver_context_v1(pg_catalog.jsonb_build_object('limit',10));
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'unbounded resolver context read was accepted'; END IF;
END
$$;
RESET ROLE;

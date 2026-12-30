-- Registry hardening: record_identity_batch_v1 enforces the UFCalendar phase-1 pilot contract.
-- Unchanged: signature, return shape, SECURITY INVOKER, empty search_path, ACL, request lock and hash.
-- No schema change. Verified identities, lineages, redirects and replacements are refused here.
-- Canonical claims: advisory locks 'identity-canonical:<uuid>' taken in sorted order, then current decisions are read.

CREATE OR REPLACE FUNCTION public.record_identity_batch_v1(p_batch jsonb)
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
  v_entity private.canonical_entities%ROWTYPE;
  v_identity private.identity_link_decisions%ROWTYPE;
  v_existing_identity private.identity_link_decisions%ROWTYPE;
  v_entity_count integer := 0;
  v_identity_count integer := 0;
  v_result jsonb;
  v_rows integer;
  v_n_entities integer;
  v_n_links integer;
  v_n_entity_ids integer;
  v_n_link_entities integer;
  v_n_decisions integer;
  v_n_keys integer;
  v_n_unmatched integer;
  v_canonical uuid;
  v_evidence jsonb;
  v_scope text;
  v_ext text;
  v_ids text[];
  v_refs text[];
  v_found integer;
  v_collections integer;
  v_bad_refs integer;
  v_found_refs text[];
  v_claims integer;
BEGIN
  IF p_batch IS NULL OR pg_catalog.jsonb_typeof(p_batch) IS DISTINCT FROM 'object'
     OR (SELECT pg_catalog.count(*) FROM pg_catalog.jsonb_object_keys(p_batch)) <> 4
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

  -- Pilot contract for a new batch.
  IF pg_catalog.current_setting('transaction_isolation') <> 'read committed' THEN
    RAISE EXCEPTION 'identity writes require READ COMMITTED isolation';
  END IF;
  IF pg_catalog.jsonb_array_length(p_batch -> 'entities') = 0
     OR pg_catalog.jsonb_array_length(p_batch -> 'identity_links') = 0 THEN
    RAISE EXCEPTION 'identity batch requires at least one entity and one identity link';
  END IF;
  IF pg_catalog.jsonb_array_length(p_batch -> 'source_lineages') <> 0 THEN
    RAISE EXCEPTION 'phase-1 identity batches cannot contain source lineages';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_array_elements(p_batch -> 'entities') AS e(value)
    WHERE pg_catalog.jsonb_typeof(e.value) IS DISTINCT FROM 'object'
       OR pg_catalog.jsonb_typeof(e.value -> 'id') IS DISTINCT FROM 'string'
       OR pg_catalog.jsonb_typeof(e.value -> 'entity_type') IS DISTINCT FROM 'string'
       OR (e.value ->> 'entity_type') NOT IN ('organization', 'event', 'card', 'fight')
  ) THEN
    RAISE EXCEPTION 'canonical entity must be an object with id and a pilot entity_type';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    WHERE pg_catalog.jsonb_typeof(l.value) IS DISTINCT FROM 'object'
       OR pg_catalog.jsonb_typeof(l.value -> 'evidence') IS DISTINCT FROM 'object'
       OR EXISTS (
         SELECT 1 FROM pg_catalog.unnest(ARRAY[
           'decision_id', 'source_id', 'entity_type', 'external_id', 'organization_scope',
           'canonical_entity_id', 'status', 'basis', 'rule_version', 'decided_at'
         ]) AS k(key)
         WHERE pg_catalog.jsonb_typeof(l.value -> k.key) IS DISTINCT FROM 'string'
            OR pg_catalog.btrim(l.value ->> k.key) = ''
       )
  ) THEN
    RAISE EXCEPTION 'identity link has missing or non-string fields';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    WHERE pg_catalog.lower(pg_catalog.btrim(l.value ->> 'source_id')) <> 'ufcalendar_rest'
  ) THEN
    RAISE EXCEPTION 'identity link source_id must be ufcalendar_rest';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    WHERE (l.value ->> 'entity_type') NOT IN ('organization', 'event', 'card', 'fight')
  ) THEN
    RAISE EXCEPTION 'identity link entity_type is not allowed in the pilot';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    WHERE pg_catalog.lower(pg_catalog.btrim(l.value ->> 'organization_scope')) NOT IN ('ufc', 'pfl')
  ) THEN
    RAISE EXCEPTION 'identity link organization_scope must be ufc or pfl';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    WHERE (l.value ->> 'status') <> 'candidate'
       OR (l.value ->> 'basis') <> 'provider_stable_identifier_candidate'
  ) THEN
    RAISE EXCEPTION 'identity link must be a candidate with the pilot basis';
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    WHERE EXISTS (
      SELECT 1 FROM pg_catalog.unnest(ARRAY[
        'supersedes_decision_id', 'redirect_target_source_id',
        'redirect_target_external_id', 'redirect_target_organization_scope'
      ]) AS k(key)
      WHERE COALESCE(pg_catalog.jsonb_typeof(l.value -> k.key), 'null') <> 'null'
    )
  ) THEN
    RAISE EXCEPTION 'identity link must not redirect or supersede';
  END IF;

  -- Strict one-to-one correspondence: cardinalities first, then a full outer join on (uuid, type).
  v_n_entities := pg_catalog.jsonb_array_length(p_batch -> 'entities');
  v_n_links := pg_catalog.jsonb_array_length(p_batch -> 'identity_links');
  SELECT pg_catalog.count(DISTINCT (e.value ->> 'id')::uuid) INTO v_n_entity_ids
    FROM pg_catalog.jsonb_array_elements(p_batch -> 'entities') AS e(value);
  SELECT pg_catalog.count(DISTINCT (l.value ->> 'canonical_entity_id')::uuid),
         pg_catalog.count(DISTINCT (l.value ->> 'decision_id')::uuid),
         pg_catalog.count(DISTINCT pg_catalog.concat_ws(pg_catalog.chr(31),
           l.value ->> 'entity_type',
           pg_catalog.lower(pg_catalog.btrim(l.value ->> 'source_id')),
           l.value ->> 'external_id',
           pg_catalog.lower(pg_catalog.btrim(l.value ->> 'organization_scope'))))
    INTO v_n_link_entities, v_n_decisions, v_n_keys
    FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value);
  SELECT pg_catalog.count(*) INTO v_n_unmatched
    FROM (
      SELECT (e.value ->> 'id')::uuid AS id, e.value ->> 'entity_type' AS entity_type
      FROM pg_catalog.jsonb_array_elements(p_batch -> 'entities') AS e(value)
    ) AS ents
    FULL OUTER JOIN (
      SELECT (l.value ->> 'canonical_entity_id')::uuid AS id, l.value ->> 'entity_type' AS entity_type
      FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    ) AS lnks ON lnks.id = ents.id AND lnks.entity_type = ents.entity_type
    WHERE ents.id IS NULL OR lnks.id IS NULL;
  IF v_n_entities <> v_n_entity_ids OR v_n_links <> v_n_link_entities
     OR v_n_entities <> v_n_links OR v_n_links <> v_n_decisions
     OR v_n_links <> v_n_keys OR v_n_unmatched <> 0 THEN
    RAISE EXCEPTION 'entities and identity links must correspond one to one';
  END IF;

  -- Serialize competing claims on the same canonical uuid (stable order avoids lock cycles).
  FOR v_canonical IN
    SELECT DISTINCT (l.value ->> 'canonical_entity_id')::uuid AS cid
    FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
    ORDER BY cid
  LOOP
    PERFORM pg_catalog.pg_advisory_xact_lock(
      pg_catalog.hashtextextended('identity-canonical:' || v_canonical::text, 0));
  END LOOP;

  FOR v_identity_json IN
    SELECT l.value FROM pg_catalog.jsonb_array_elements(p_batch -> 'identity_links') AS l(value)
  LOOP
    v_evidence := v_identity_json -> 'evidence';
    v_scope := pg_catalog.lower(pg_catalog.btrim(v_identity_json ->> 'organization_scope'));
    v_ext := v_identity_json ->> 'external_id';
    v_canonical := (v_identity_json ->> 'canonical_entity_id')::uuid;

    IF (SELECT pg_catalog.count(*) FROM pg_catalog.jsonb_object_keys(v_evidence)) <> 7
       OR NOT (v_evidence ?& ARRAY['kind', 'reference', 'references', 'observation_ids',
                                   'source_id', 'external_id', 'organization_scope'])
       OR pg_catalog.jsonb_typeof(v_evidence -> 'kind') IS DISTINCT FROM 'string'
       OR pg_catalog.jsonb_typeof(v_evidence -> 'reference') IS DISTINCT FROM 'string'
       OR pg_catalog.jsonb_typeof(v_evidence -> 'source_id') IS DISTINCT FROM 'string'
       OR pg_catalog.jsonb_typeof(v_evidence -> 'external_id') IS DISTINCT FROM 'string'
       OR pg_catalog.jsonb_typeof(v_evidence -> 'organization_scope') IS DISTINCT FROM 'string'
       OR pg_catalog.jsonb_typeof(v_evidence -> 'references') IS DISTINCT FROM 'array'
       OR pg_catalog.jsonb_typeof(v_evidence -> 'observation_ids') IS DISTINCT FROM 'array' THEN
      RAISE EXCEPTION 'identity link evidence has an invalid structure';
    END IF;
    IF (v_evidence ->> 'kind') <> 'source_record_observation'
       OR pg_catalog.lower(pg_catalog.btrim(v_evidence ->> 'source_id')) <> 'ufcalendar_rest'
       OR (v_evidence ->> 'external_id') <> v_ext
       OR pg_catalog.lower(pg_catalog.btrim(v_evidence ->> 'organization_scope')) <> v_scope
       OR pg_catalog.jsonb_array_length(v_evidence -> 'references') = 0
       OR pg_catalog.jsonb_array_length(v_evidence -> 'observation_ids') = 0
       OR EXISTS (
         SELECT 1 FROM pg_catalog.jsonb_array_elements(v_evidence -> 'references') AS x(value)
         WHERE pg_catalog.jsonb_typeof(x.value) IS DISTINCT FROM 'string'
            OR pg_catalog.btrim(x.value #>> '{}') = ''
       )
       OR EXISTS (
         SELECT 1 FROM pg_catalog.jsonb_array_elements(v_evidence -> 'observation_ids') AS x(value)
         WHERE pg_catalog.jsonb_typeof(x.value) IS DISTINCT FROM 'string'
            OR pg_catalog.btrim(x.value #>> '{}') = ''
       ) THEN
      RAISE EXCEPTION 'identity link evidence has an invalid structure';
    END IF;
    v_ids := ARRAY(SELECT x.value #>> '{}' FROM pg_catalog.jsonb_array_elements(v_evidence -> 'observation_ids') AS x(value));
    v_refs := ARRAY(SELECT x.value #>> '{}' FROM pg_catalog.jsonb_array_elements(v_evidence -> 'references') AS x(value));
    IF pg_catalog.cardinality(v_ids) <> (SELECT pg_catalog.count(DISTINCT i) FROM pg_catalog.unnest(v_ids) AS i)
       OR pg_catalog.cardinality(v_refs) <> (SELECT pg_catalog.count(DISTINCT r) FROM pg_catalog.unnest(v_refs) AS r)
       OR NOT ((v_evidence ->> 'reference') = ANY (v_refs)) THEN
      RAISE EXCEPTION 'identity link evidence has an invalid structure';
    END IF;

    SELECT pg_catalog.count(*),
           pg_catalog.count(DISTINCT o.collection_id),
           pg_catalog.count(*) FILTER (WHERE pg_catalog.jsonb_typeof(o.evidence -> 'reference') IS DISTINCT FROM 'string'
                                         OR pg_catalog.btrim(COALESCE(o.evidence ->> 'reference', '')) = ''),
           pg_catalog.array_agg(DISTINCT o.evidence ->> 'reference')
      INTO v_found, v_collections, v_bad_refs, v_found_refs
      FROM private.source_observations AS o
      JOIN private.source_collections AS c ON c.collection_id = o.collection_id
     WHERE o.observation_id = ANY (v_ids)
       AND o.observation_kind = 'field_value'
       AND o.source_id = 'ufcalendar_rest'
       AND o.source_kind = 'secondary'
       AND o.entity_type = v_identity_json ->> 'entity_type'
       AND o.external_id = v_ext
       AND pg_catalog.lower(pg_catalog.btrim(o.organization_scope)) = v_scope
       AND c.source_id = 'ufcalendar_rest'
       AND c.source_kind = 'secondary'
       AND c.contract_version = o.contract_version;
    IF v_found <> pg_catalog.cardinality(v_ids) OR v_collections <> 1 OR v_bad_refs <> 0
       OR NOT (v_found_refs <@ v_refs AND v_refs <@ v_found_refs) THEN
      RAISE EXCEPTION 'identity link evidence does not match its source observations';
    END IF;

    SELECT pg_catalog.count(*) INTO v_claims
      FROM private.current_identity_links AS c
     WHERE c.canonical_entity_id = v_canonical
       AND c.source_id = 'ufcalendar_rest'
       AND c.status IN ('candidate', 'verified')
       AND NOT (c.entity_type = v_identity_json ->> 'entity_type'
                AND c.external_id = v_ext
                AND c.organization_scope IS NOT DISTINCT FROM v_scope);
    IF v_claims <> 0 THEN
      RAISE EXCEPTION 'canonical entity is already claimed by another UFCalendar key';
    END IF;
  END LOOP;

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
    IF v_identity.organization_scope IS NOT NULL THEN
      v_identity.organization_scope := pg_catalog.lower(pg_catalog.btrim(v_identity.organization_scope));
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
      v_identity.redirect_target_organization_scope,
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
        v_existing_identity.rule_version, v_existing_identity.decided_at,
        v_existing_identity.supersedes_decision_id
      ) IS DISTINCT FROM ROW(
        v_identity.source_id, v_identity.entity_type, v_identity.external_id,
        v_identity.organization_scope, v_identity.canonical_entity_id, v_identity.status,
        v_identity.basis, v_identity.evidence, v_identity.rule_version,
        v_identity.decided_at, v_identity.supersedes_decision_id
      ) THEN
        RAISE EXCEPTION 'identity decision_id already exists with different content';
      END IF;
    END IF;
    v_identity_count := v_identity_count + 1;
  END LOOP;

  v_result := pg_catalog.jsonb_build_object(
    'status','recorded','request_id',v_request_id,
    'entities',v_entity_count,'identity_links',v_identity_count,
    'source_lineages',0
  );
  INSERT INTO private.registry_write_requests(request_id,phase,payload_hash,result)
    VALUES (v_request_id,'identity',v_hash,v_result);
  RETURN v_result;
END;
$$;

REVOKE ALL ON FUNCTION public.record_identity_batch_v1(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_identity_batch_v1(jsonb) TO service_role;

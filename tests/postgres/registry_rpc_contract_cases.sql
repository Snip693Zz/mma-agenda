-- Shared RPC behavior cases. Run only against disposable PostgreSQL databases.
-- The identity RPC under test is always the real hardening migration (loaded here), never a copy.
\ir ../../supabase/migrations/20261230160000_harden_record_identity_batch_v1_pilot_guard.sql

-- Resolver fixtures (owner level). The pilot RPC refuses verified identities and lineages, so the
-- verified identity and unknown lineage used by the resolver assertions are inserted directly.
-- registry_migration_contracts.sql relies on these exact ids.
INSERT INTO private.canonical_entities(id, entity_type)
VALUES ('60000000-0000-0000-0000-000000000010', 'event');
INSERT INTO private.identity_link_decisions (
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version, decided_at
) VALUES (
  '60000000-0000-0000-0000-000000000011', 'ufcalendar_rest', 'event', '3554', 'ufc',
  '60000000-0000-0000-0000-000000000010', 'verified', 'stable_external_id_mapping',
  pg_catalog.jsonb_build_object('kind', 'direct_source_comparison', 'reference', 'fixture:verified-event'),
  'identity-rules-test', '2026-12-28T13:00:00Z'
);
INSERT INTO private.source_lineages (
  lineage_decision_id, source_a_id, source_b_id, relationship, field_path,
  basis, evidence, decided_at
) VALUES (
  '60000000-0000-0000-0000-000000000012', 'rpc_official', 'ufcalendar_rest', 'unknown', NULL,
  'not_assessed',
  pg_catalog.jsonb_build_object('kind', 'review_note', 'reference', 'fixture:unknown-lineage'),
  '2026-12-28T13:00:00Z'
);

SET ROLE service_role;
DO $$
DECLARE
  v_identity_batch jsonb;
  v_identity_result jsonb;
  v_resolution_batch jsonb;
  v_resolution_result jsonb;
  v_source_batch jsonb;
  v_cand_source jsonb;
  v_read jsonb;
  v_bad jsonb;
  v_failed boolean := false;
  v_request_identity constant uuid := '60000000-0000-0000-0000-000000000001';
  v_request_resolution constant uuid := '60000000-0000-0000-0000-000000000002';
  v_entity constant uuid := '60000000-0000-0000-0000-000000000010';
  v_collection constant uuid := '60000000-0000-0000-0000-000000000020';
  v_resolution_decision constant uuid := '60000000-0000-0000-0000-000000000030';
  v_cand_entity constant uuid := '60000000-0000-0000-0000-000000000060';
  v_cand_decision constant uuid := '60000000-0000-0000-0000-000000000061';
  v_cand_collection constant uuid := '60000000-0000-0000-0000-000000000062';
BEGIN
  -- Candidate observations are recorded before the identity RPC is called.
  v_cand_source := pg_catalog.jsonb_build_object(
    'collection',pg_catalog.jsonb_build_object(
      'collection_id',v_cand_collection,'source_id','ufcalendar_rest','source_kind','secondary',
      'contract_version','1.0-draft','connector_version','test','started_at','2026-12-28T13:00:00Z',
      'finished_at','2026-12-28T13:00:01Z','status','success','coverage','partial',
      'scope','{}'::jsonb,'field_coverage','{}'::jsonb,'counters','{}'::jsonb,
      'pagination','{}'::jsonb,'errors','[]'::jsonb,'warnings','[]'::jsonb
    ),
    'observations',pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object(
        'observation_id','fixture-rpc-cand-1','collection_id',v_cand_collection,
        'observation_kind','field_value','contract_version','1.0-draft',
        'source_id','ufcalendar_rest','source_kind','secondary','entity_type','event',
        'external_id','3601','organization_scope','ufc','field_path','event.date',
        'raw_value','"2027-01-15"'::jsonb,'normalized_value','"2027-01-15"'::jsonb,
        'value_state','value','observed_at','2026-12-28T13:00:01Z',
        'evidence',pg_catalog.jsonb_build_object('kind','fixture','reference','fixture:rpc-cand-date')
      ),
      pg_catalog.jsonb_build_object(
        'observation_id','fixture-rpc-cand-2','collection_id',v_cand_collection,
        'observation_kind','field_value','contract_version','1.0-draft',
        'source_id','ufcalendar_rest','source_kind','secondary','entity_type','event',
        'external_id','3601','organization_scope','ufc','field_path','event.title',
        'raw_value','"Candidate fixture"'::jsonb,'normalized_value','"Candidate fixture"'::jsonb,
        'value_state','value','observed_at','2026-12-28T13:00:01Z',
        'evidence',pg_catalog.jsonb_build_object('kind','fixture','reference','fixture:rpc-cand-title')
      )
    )
  );
  PERFORM public.record_source_batch_v1(v_cand_source);

  v_identity_batch := pg_catalog.jsonb_build_object(
    'request_id',v_request_identity,
    'entities',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object('id',v_cand_entity,'entity_type','event')),
    'identity_links',pg_catalog.jsonb_build_array(pg_catalog.jsonb_build_object(
      'decision_id',v_cand_decision,'source_id','ufcalendar_rest','entity_type','event',
      'external_id','3601','organization_scope','ufc','canonical_entity_id',v_cand_entity,
      'status','candidate','basis','provider_stable_identifier_candidate',
      'evidence',pg_catalog.jsonb_build_object(
        'kind','source_record_observation','reference','fixture:rpc-cand-date',
        'references',pg_catalog.jsonb_build_array('fixture:rpc-cand-date','fixture:rpc-cand-title'),
        'observation_ids',pg_catalog.jsonb_build_array('fixture-rpc-cand-1','fixture-rpc-cand-2'),
        'source_id','ufcalendar_rest','external_id','3601','organization_scope','ufc'),
      'rule_version','identity-rules-test','decided_at','2026-12-28T13:00:00Z',
      'supersedes_decision_id',NULL::text
    )),
    'source_lineages','[]'::jsonb
  );
  v_identity_result := public.record_identity_batch_v1(v_identity_batch);
  IF v_identity_result ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'identity batch was not recorded'; END IF;
  IF NOT EXISTS (
    SELECT 1 FROM private.registry_write_requests
    WHERE request_id = v_request_identity
      AND payload_hash ~ '^[0-9a-f]{64}$'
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

  -- A batch that fails late (unknown observation in its proof) must leave no entity, link or request key.
  -- The former late failure on an invalid lineage is no longer reachable: the pilot RPC refuses lineages
  -- (covered by identity_pilot_rpc_cases.sql); lineage constraints stay covered at table level.
  v_bad := pg_catalog.jsonb_set(v_identity_batch,'{request_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000003'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{entities,0,id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000040'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{identity_links,0,canonical_entity_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000040'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{identity_links,0,decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000041'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{identity_links,0,evidence,observation_ids}',
    pg_catalog.jsonb_build_array('fixture-missing-observation'));
  v_failed := false;
  BEGIN
    PERFORM public.record_identity_batch_v1(v_bad);
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed
     OR EXISTS (SELECT 1 FROM private.canonical_entities
                WHERE id = '60000000-0000-0000-0000-000000000040')
     OR EXISTS (SELECT 1 FROM private.identity_link_decisions
                WHERE decision_id = '60000000-0000-0000-0000-000000000041')
     OR EXISTS (SELECT 1 FROM private.registry_write_requests
                WHERE request_id = '60000000-0000-0000-0000-000000000003') THEN
    RAISE EXCEPTION 'failed late identity batch left partial registry writes';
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
     OR (v_read -> 'resolution_decisions' -> 0 ->> 'evidence_is_current')::boolean IS NOT TRUE
     OR NOT EXISTS (
       SELECT 1 FROM pg_catalog.jsonb_array_elements(v_read -> 'source_lineages') AS lineage(value)
       WHERE lineage.value ->> 'lineage_decision_id' = '60000000-0000-0000-0000-000000000012'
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
  -- Source batches are immutable and strict replays are idempotent.
  IF public.record_source_batch_v1(v_source_batch) ->> 'status' <> 'already_recorded' THEN
    RAISE EXCEPTION 'source collection replay was not idempotent';
  END IF;
  v_bad := pg_catalog.jsonb_set(v_source_batch,'{collection,status}','"failed"'::jsonb);
  v_failed := false;
  BEGIN
    PERFORM public.record_source_batch_v1(v_bad);
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'source collection accepted changed content under an existing collection_id';
  END IF;

  -- A malformed source batch must not leave its collection row behind.
  v_bad := pg_catalog.jsonb_set(v_source_batch,'{collection,collection_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000021'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{observations,0,collection_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000099'::text));
  v_failed := false;
  BEGIN
    PERFORM public.record_source_batch_v1(v_bad);
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed OR EXISTS (
    SELECT 1 FROM private.source_collections
    WHERE collection_id = '60000000-0000-0000-0000-000000000021'
  ) THEN
    RAISE EXCEPTION 'failed source batch left a partial collection write';
  END IF;

  -- A second root for the same external identity is rejected atomically, after its entity insert started.
  v_bad := pg_catalog.jsonb_set(v_identity_batch,'{request_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000005'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{entities,0,id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000050'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{identity_links,0,decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000051'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{identity_links,0,canonical_entity_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000050'::text));
  v_failed := false;
  BEGIN
    PERFORM public.record_identity_batch_v1(v_bad);
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed
     OR EXISTS (SELECT 1 FROM private.canonical_entities WHERE id='60000000-0000-0000-0000-000000000050')
     OR EXISTS (SELECT 1 FROM private.registry_write_requests WHERE request_id='60000000-0000-0000-0000-000000000005') THEN
    RAISE EXCEPTION 'duplicate identity root was not rejected atomically';
  END IF;

  -- Incomplete payloads and unsupported resolver filters fail closed.
  v_failed := false;
  BEGIN
    PERFORM public.record_identity_batch_v1(
      '{"request_id":"60000000-0000-0000-0000-000000000006"}'::jsonb
    );
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'incomplete identity payload was accepted'; END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_resolver_context_v1(
      pg_catalog.jsonb_build_object('collection_id',v_collection,'unexpected',true)
    );
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'resolver accepted an unsupported filter key'; END IF;

  -- Identity supersession is refused by the pilot RPC and leaves no partial writes.
  v_bad := pg_catalog.jsonb_set(v_identity_batch,'{request_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000007'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{identity_links,0,decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000052'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{identity_links,0,supersedes_decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000099'::text));
  v_failed := false;
  BEGIN PERFORM public.record_identity_batch_v1(v_bad); EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed
     OR EXISTS (SELECT 1 FROM private.identity_link_decisions WHERE decision_id='60000000-0000-0000-0000-000000000052')
     OR EXISTS (SELECT 1 FROM private.registry_write_requests WHERE request_id='60000000-0000-0000-0000-000000000007') THEN
    RAISE EXCEPTION 'identity supersession was accepted or left partial writes';
  END IF;

  -- Resolution supersession chains must reference an existing predecessor.
  v_bad := pg_catalog.jsonb_set(v_resolution_batch,'{request_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000008'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{decisions,0,decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000053'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{decisions,0,status}','"UNKNOWN"'::jsonb);
  v_bad := pg_catalog.jsonb_set(v_bad,'{decisions,0,reliability}','null'::jsonb);
  v_bad := pg_catalog.jsonb_set(v_bad,'{decisions,0,resolved_value}','null'::jsonb);
  v_bad := pg_catalog.jsonb_set(v_bad,'{decisions,0,supersedes_decision_id}',
    pg_catalog.to_jsonb('60000000-0000-0000-0000-000000000098'::text));
  v_bad := pg_catalog.jsonb_set(v_bad,'{decision_observations}','[]'::jsonb);
  v_failed := false;
  BEGIN PERFORM public.record_resolution_batch_v1(v_bad); EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed
     OR EXISTS (SELECT 1 FROM private.resolution_decisions WHERE decision_id='60000000-0000-0000-0000-000000000053')
     OR EXISTS (SELECT 1 FROM private.registry_write_requests WHERE request_id='60000000-0000-0000-0000-000000000008') THEN
    RAISE EXCEPTION 'resolution supersession accepted a missing predecessor or left partial writes';
  END IF;

END
$$;

RESET ROLE;

\ir identity_pilot_rpc_cases.sql

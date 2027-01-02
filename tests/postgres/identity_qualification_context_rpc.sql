-- Qualification-context RPC contract tests.
-- Disposable PostgreSQL 17 migration-replay database only.
\set ON_ERROR_STOP on

-- Seed owner-level synthetic records. The test invokes the RPC as service_role.
INSERT INTO private.source_collections (
  collection_id, source_id, source_kind, contract_version, connector_version,
  started_at, finished_at, status, coverage, scope, field_coverage,
  counters, pagination, errors, warnings
) VALUES (
  '72000000-0000-0000-0000-000000000001',
  'ufcalendar_rest', 'secondary', '1.0-draft', 'qualification-context-test',
  '2027-01-02T00:00:00Z', '2027-01-02T00:00:01Z', 'partial', 'partial',
  '{"organizations":["UFC"]}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb,
  '[]'::jsonb, '[]'::jsonb
);

INSERT INTO private.source_observations (
  observation_id, collection_id, observation_kind, contract_version,
  source_id, source_kind, entity_type, external_id, organization_scope,
  field_path, raw_value, normalized_value, value_state, observed_at,
  evidence, extra
) VALUES (
  'qualification-context-ufc-event-title',
  '72000000-0000-0000-0000-000000000001',
  'field_value', '1.0-draft', 'ufcalendar_rest', 'secondary',
  'event', 'ufc-event-external-1', 'ufc', 'event.title',
  '"Fixture UFC Event"'::jsonb, '"Fixture UFC Event"'::jsonb, 'value',
  '2027-01-02T00:00:01Z', '{}'::jsonb, '{}'::jsonb
);

INSERT INTO private.canonical_entities(id, entity_type) VALUES
  ('72000000-0000-0000-0000-000000000010', 'event'),
  ('72000000-0000-0000-0000-000000000011', 'event'),
  ('72000000-0000-0000-0000-000000000012', 'event');

INSERT INTO private.identity_link_decisions (
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version, decided_at
) VALUES
(
  '72000000-0000-0000-0000-000000000020',
  'ufcalendar_rest', 'event', 'ufc-event-external-1', 'ufc',
  '72000000-0000-0000-0000-000000000011',
  'candidate', 'provider_stable_identifier_candidate',
  '{"kind":"source_record_observation","reference":"fixture:ufcalendar:event-1","observation_ids":["qualification-context-ufc-event-title"]}'::jsonb,
  'identity-rules-test', '2027-01-02T00:00:02Z'
),
(
  '72000000-0000-0000-0000-000000000021',
  'ufc_official', 'event', 'ufc-official-event-1', 'ufc',
  '72000000-0000-0000-0000-000000000010',
  'verified', 'stable_external_id_mapping',
  '{"kind":"direct_source_comparison","reference":"fixture:ufc:official-event-1"}'::jsonb,
  'identity-rules-test', '2027-01-02T00:00:02Z'
),
(
  '72000000-0000-0000-0000-000000000022',
  'pfl_official', 'event', 'pfl-official-event-1', 'pfl',
  '72000000-0000-0000-0000-000000000012',
  'verified', 'stable_external_id_mapping',
  '{"kind":"direct_source_comparison","reference":"fixture:pfl:official-event-1"}'::jsonb,
  'identity-rules-test', '2027-01-02T00:00:02Z'
);

INSERT INTO private.source_lineages (
  lineage_decision_id, source_a_id, source_b_id, relationship, field_path,
  basis, evidence, decided_at
) VALUES
(
  '72000000-0000-0000-0000-000000000030',
  'ufcalendar_rest', 'ufc_official', 'independent', 'event.identity',
  'direct_source_comparison',
  '{"kind":"direct_source_comparison","reference":"fixture:ufc:event-identity"}'::jsonb,
  '2027-01-02T00:00:03Z'
),
(
  '72000000-0000-0000-0000-000000000031',
  'pfl_official', 'ufcalendar_rest', 'independent', 'event.identity',
  'direct_source_comparison',
  '{"kind":"direct_source_comparison","reference":"fixture:pfl:event-identity"}'::jsonb,
  '2027-01-02T00:00:03Z'
);

SET ROLE service_role;
DO $qualification_context_contract$
DECLARE
  v_payload jsonb;
  v_failed boolean := false;
  v_snapshots_before bigint;
  v_snapshots_after bigint;
BEGIN
  SELECT pg_catalog.count(*) INTO v_snapshots_before
    FROM private.resolver_context_snapshots;

  v_payload := public.read_identity_qualification_context_v1(
    pg_catalog.jsonb_build_object(
      'collection_id', '72000000-0000-0000-0000-000000000001',
      'official_source_ids', pg_catalog.jsonb_build_array('pfl_official','ufc_official')
    )
  );

  IF v_payload ->> 'context_version' <> '1'
     OR v_payload ->> 'context_complete' <> 'true'
     OR v_payload ->> 'truncated' <> 'false' THEN
    RAISE EXCEPTION 'qualification RPC did not return a complete v1 context';
  END IF;
  IF v_payload -> 'collection' ->> 'collection_id'
       <> '72000000-0000-0000-0000-000000000001'
     OR v_payload -> 'collection' ->> 'source_id' <> 'ufcalendar_rest'
     OR v_payload -> 'collection' ->> 'source_kind' <> 'secondary' THEN
    RAISE EXCEPTION 'qualification RPC returned the wrong collection';
  END IF;
  IF pg_catalog.jsonb_array_length(v_payload -> 'observations') <> 1
     OR v_payload -> 'observations' -> 0 ->> 'observation_id'
       <> 'qualification-context-ufc-event-title' THEN
    RAISE EXCEPTION 'qualification RPC did not return the collection observations';
  END IF;
  IF pg_catalog.jsonb_array_length(v_payload -> 'candidate_identity_links') <> 1
     OR v_payload -> 'candidate_identity_links' -> 0 ->> 'decision_id'
       <> '72000000-0000-0000-0000-000000000020' THEN
    RAISE EXCEPTION 'qualification RPC did not return the matching UFCalendar candidate';
  END IF;
  IF pg_catalog.jsonb_array_length(v_payload -> 'verified_official_links') <> 1
     OR v_payload -> 'verified_official_links' -> 0 ->> 'source_id' <> 'ufc_official' THEN
    RAISE EXCEPTION 'qualification RPC leaked an official identity outside the collection scope';
  END IF;
  IF pg_catalog.jsonb_array_length(v_payload -> 'canonical_entities') <> 2
     OR NOT EXISTS (
       SELECT 1
       FROM pg_catalog.jsonb_array_elements(v_payload -> 'canonical_entities') item
       WHERE item ->> 'id' = '72000000-0000-0000-0000-000000000010'
     )
     OR NOT EXISTS (
       SELECT 1
       FROM pg_catalog.jsonb_array_elements(v_payload -> 'canonical_entities') item
       WHERE item ->> 'id' = '72000000-0000-0000-0000-000000000011'
     ) THEN
    RAISE EXCEPTION 'qualification RPC did not return exactly the relevant canonical entities';
  END IF;
  IF pg_catalog.jsonb_array_length(v_payload -> 'source_lineages') <> 1
     OR v_payload -> 'source_lineages' -> 0 ->> 'field_path' <> 'event.identity' THEN
    RAISE EXCEPTION 'qualification RPC did not return the scoped independent source lineage';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM pg_catalog.jsonb_array_elements(v_payload -> 'verified_official_links') item
    WHERE item ->> 'source_id' = 'pfl_official'
  ) OR EXISTS (
    SELECT 1
    FROM pg_catalog.jsonb_array_elements(v_payload -> 'source_lineages') item
    WHERE item ->> 'source_a_id' = 'pfl_official'
       OR item ->> 'source_b_id' = 'pfl_official'
  ) THEN
    RAISE EXCEPTION 'qualification RPC returned PFL context for a UFC-only collection';
  END IF;

  SELECT pg_catalog.count(*) INTO v_snapshots_after
    FROM private.resolver_context_snapshots;
  IF v_snapshots_after <> v_snapshots_before THEN
    RAISE EXCEPTION 'read-only qualification RPC created or removed a resolver snapshot';
  END IF;

  BEGIN
    PERFORM public.read_identity_qualification_context_v1(
      pg_catalog.jsonb_build_object(
        'collection_id', '72000000-0000-0000-0000-000000000001',
        'official_source_ids', pg_catalog.jsonb_build_array('ufc_official'),
        'unexpected', true
      )
    );
  EXCEPTION WHEN OTHERS THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'qualification RPC accepted an unsupported filter key';
  END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_identity_qualification_context_v1(
      pg_catalog.jsonb_build_object(
        'collection_id', '72000000-0000-0000-0000-000000000001',
        'official_source_ids', '[]'::jsonb
      )
    );
  EXCEPTION WHEN OTHERS THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'qualification RPC accepted an empty official-source allowlist';
  END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_identity_qualification_context_v1(
      pg_catalog.jsonb_build_object(
        'collection_id', '72000000-0000-0000-0000-000000000001',
        'official_source_ids', pg_catalog.jsonb_build_array('ufcalendar_rest')
      )
    );
  EXCEPTION WHEN OTHERS THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'qualification RPC accepted UFCalendar as an official source';
  END IF;
END
$qualification_context_contract$;
RESET ROLE;

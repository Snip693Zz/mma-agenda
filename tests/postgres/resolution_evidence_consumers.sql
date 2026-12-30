-- Regression contract: stale multi-source resolutions are never usable.
-- Disposable PostgreSQL 17 database only. This file must run inside the migration
-- replay test and must never be applied to a hosted Supabase project.

BEGIN;
SET ROLE service_role;

INSERT INTO private.source_collections (
  collection_id, source_id, source_kind, contract_version, connector_version,
  started_at, finished_at, status, coverage, scope, field_coverage,
  counters, pagination, errors, warnings
) VALUES
  ('80000000-0000-0000-0000-000000000001','secondary_a','secondary',
   '1.0-draft','evidence-consumer-test','2026-12-28T15:00:00Z',
   '2026-12-28T15:00:01Z','success','complete','{}'::jsonb,'{}'::jsonb,
   '{}'::jsonb,'{}'::jsonb,'[]'::jsonb,'[]'::jsonb),
  ('80000000-0000-0000-0000-000000000002','secondary_b','secondary',
   '1.0-draft','evidence-consumer-test','2026-12-28T15:00:00Z',
   '2026-12-28T15:00:01Z','success','complete','{}'::jsonb,'{}'::jsonb,
   '{}'::jsonb,'{}'::jsonb,'[]'::jsonb,'[]'::jsonb);

INSERT INTO private.source_observations (
  observation_id, collection_id, observation_kind, contract_version,
  source_id, source_kind, entity_type, external_id, organization_scope,
  field_path, raw_value, normalized_value, value_state, observed_at
) VALUES
  ('evidence-consumer-observation-a','80000000-0000-0000-0000-000000000001',
   'field_value','1.0-draft','secondary_a','secondary','event','event-a','ufc',
   'event.date','"2027-03-20"'::jsonb,'"2027-03-20"'::jsonb,'value',
   '2026-12-28T15:00:01Z'),
  ('evidence-consumer-observation-b','80000000-0000-0000-0000-000000000002',
   'field_value','1.0-draft','secondary_b','secondary','event','event-b','ufc',
   'event.date','"2027-03-20"'::jsonb,'"2027-03-20"'::jsonb,'value',
   '2026-12-28T15:00:01Z');

-- Identity rows are privileged fixtures in this resolver-consumer test.
-- service_role is intentionally no longer allowed to insert them directly.
RESET ROLE;

INSERT INTO private.canonical_entities (id, entity_type)
VALUES ('80000000-0000-0000-0000-000000000010','event');

INSERT INTO private.identity_link_decisions (
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version, decided_at
) VALUES
  ('80000000-0000-0000-0000-000000000011','secondary_a','event','event-a','ufc',
   '80000000-0000-0000-0000-000000000010','verified','stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:evidence-a"}',
   'evidence-consumer-v1','2026-12-28T15:00:02Z'),
  ('80000000-0000-0000-0000-000000000012','secondary_b','event','event-b','ufc',
   '80000000-0000-0000-0000-000000000010','verified','stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:evidence-b"}',
   'evidence-consumer-v1','2026-12-28T15:00:02Z');

INSERT INTO private.source_lineages (
  lineage_decision_id, source_a_id, source_b_id, relationship, field_path,
  basis, evidence, decided_at
) VALUES (
  '80000000-0000-0000-0000-000000000013','secondary_a','secondary_b',
  'independent','event.date','direct_source_comparison',
  '{"kind":"direct_source_comparison","reference":"fixture:evidence-independent"}',
  '2026-12-28T15:00:02Z'
);

INSERT INTO private.resolution_decisions (
  decision_id, canonical_entity_id, field_path, status, reliability,
  resolved_value, reason_codes, rule_version, decided_at
) VALUES (
  '80000000-0000-0000-0000-000000000020',
  '80000000-0000-0000-0000-000000000010','event.date','RESOLVED',
  'CONFIRMED','"2027-03-20"'::jsonb,
  ARRAY['INDEPENDENT_SECONDARY_CONFIRMATION'],
  'evidence-consumer-v1','2026-12-28T15:00:03Z'
);

INSERT INTO private.resolution_decision_observations (
  decision_id, observation_id, relation, position
) VALUES
  ('80000000-0000-0000-0000-000000000020',
   'evidence-consumer-observation-a','selected',1),
  ('80000000-0000-0000-0000-000000000020',
   'evidence-consumer-observation-b','selected',2);

SET CONSTRAINTS ALL IMMEDIATE;
SET CONSTRAINTS ALL DEFERRED;

SET ROLE service_role;
DO $before_revocation$
DECLARE
  v_read jsonb;
  v_created jsonb;
  v_page jsonb;
BEGIN
  v_read := public.read_resolver_context_v1(pg_catalog.jsonb_build_object(
    'collection_id','80000000-0000-0000-0000-000000000001','limit',10,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_read -> 'resolution_decisions') <> 1
     OR (v_read -> 'resolution_decisions' -> 0 ->> 'evidence_is_current')::boolean IS NOT TRUE
     OR pg_catalog.jsonb_array_length(v_read -> 'resolution_decision_observations') <> 2 THEN
    RAISE EXCEPTION 'valid two-source resolution was not returned before identity revocation: %',v_read;
  END IF;

  v_created := public.create_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'collection_id','80000000-0000-0000-0000-000000000001','ttl_seconds',120
  ));
  v_page := public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'snapshot_id',v_created ->> 'snapshot_id',
    'collection_id','80000000-0000-0000-0000-000000000001','limit',10,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_page -> 'resolution_decisions') <> 1
     OR (v_page -> 'resolution_decisions' -> 0 ->> 'evidence_is_current')::boolean IS NOT TRUE
     OR pg_catalog.jsonb_array_length(v_page -> 'resolution_decision_observations') <> 2 THEN
    RAISE EXCEPTION 'valid two-source resolution was not captured in the original snapshot: %',v_page;
  END IF;
  PERFORM pg_catalog.set_config('test.evidence_snapshot_id',v_created ->> 'snapshot_id',true);
END
$before_revocation$;

-- Revoke only source B. Source A remains verified, so the existing "any verified
-- identity" scope condition still matches this decision; only evidence_is_current
-- can prevent the stale resolution from being returned as usable.
-- This is another privileged identity-history fixture, not a service_role write.
RESET ROLE;
INSERT INTO private.identity_link_decisions (
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version,
  decided_at, supersedes_decision_id
) VALUES (
  '80000000-0000-0000-0000-000000000014','secondary_b','event','event-b','ufc',
  '80000000-0000-0000-0000-000000000010','rejected','manual_review',
  '{"kind":"review_note","reference":"fixture:evidence-b-revoked"}',
  'evidence-consumer-v1','2026-12-28T15:00:04Z',
  '80000000-0000-0000-0000-000000000012'
);
SET CONSTRAINTS ALL IMMEDIATE;
SET CONSTRAINTS ALL DEFERRED;

SET ROLE service_role;
DO $after_revocation$
DECLARE
  v_current boolean;
  v_read jsonb;
  v_created jsonb;
  v_page jsonb;
  v_old_page jsonb;
  v_old_snapshot text;
BEGIN
  SELECT evidence_is_current INTO v_current
  FROM private.current_resolution_decisions
  WHERE decision_id = '80000000-0000-0000-0000-000000000020';
  IF v_current IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'CONFIRMED decision did not become stale after revoking one of two selected identities';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM private.current_identity_links
    WHERE source_id='secondary_a' AND external_id='event-a'
      AND status='verified'
  ) OR NOT EXISTS (
    SELECT 1 FROM private.current_identity_links
    WHERE source_id='secondary_b' AND external_id='event-b'
      AND status='rejected'
  ) THEN
    RAISE EXCEPTION 'test precondition failed: one identity must remain verified and the other rejected';
  END IF;

  v_read := public.read_resolver_context_v1(pg_catalog.jsonb_build_object(
    'collection_id','80000000-0000-0000-0000-000000000001','limit',10,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_read -> 'resolution_decisions') <> 0
     OR pg_catalog.jsonb_array_length(v_read -> 'resolution_decision_observations') <> 0 THEN
    RAISE EXCEPTION 'RPC exposed a stale resolution or its evidence links as usable context: %',v_read;
  END IF;

  v_created := public.create_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'collection_id','80000000-0000-0000-0000-000000000001','ttl_seconds',120
  ));
  v_page := public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'snapshot_id',v_created ->> 'snapshot_id',
    'collection_id','80000000-0000-0000-0000-000000000001','limit',10,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_page -> 'resolution_decisions') <> 0
     OR pg_catalog.jsonb_array_length(v_page -> 'resolution_decision_observations') <> 0 THEN
    RAISE EXCEPTION 'new snapshot exposed a stale resolution or its evidence links: %',v_page;
  END IF;

  v_old_snapshot := pg_catalog.current_setting('test.evidence_snapshot_id');
  v_old_page := public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
    'snapshot_id',v_old_snapshot,
    'collection_id','80000000-0000-0000-0000-000000000001','limit',10,'offset',0
  ));
  IF pg_catalog.jsonb_array_length(v_old_page -> 'resolution_decisions') <> 1
     OR (v_old_page -> 'resolution_decisions' -> 0 ->> 'evidence_is_current')::boolean IS NOT TRUE
     OR pg_catalog.jsonb_array_length(v_old_page -> 'resolution_decision_observations') <> 2 THEN
    RAISE EXCEPTION 'pre-existing snapshot did not preserve its captured valid resolution: %',v_old_page;
  END IF;
END
$after_revocation$;

RESET ROLE;
ROLLBACK;

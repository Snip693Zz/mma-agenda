\set ON_ERROR_STOP on

-- Synthetic integration fixture for PostgREST against the real registry migrations.
-- Run only against registry_migration_replay_test in the disposable PostgreSQL 17 CI job.
-- The identity is a pilot candidate backed by the two recorded observations (the pilot RPC no longer
-- accepts verified identities); resolver tests that need verified identities use direct fixtures.

SET ROLE service_role;

SELECT public.record_source_batch_v1(
  pg_catalog.jsonb_build_object(
    'collection', pg_catalog.jsonb_build_object(
      'collection_id', '70000000-0000-0000-0000-000000000001',
      'source_id', 'ufcalendar_rest',
      'source_kind', 'secondary',
      'contract_version', '1.0-draft',
      'connector_version', 'migration-replay-test',
      'started_at', '2026-12-28T11:00:00Z',
      'finished_at', '2026-12-28T11:00:01Z',
      'status', 'success',
      'coverage', 'partial',
      'scope', pg_catalog.jsonb_build_object('organization', 'ufc'),
      'field_coverage', pg_catalog.jsonb_build_object('event', pg_catalog.jsonb_build_object('date', 'returned')),
      'counters', pg_catalog.jsonb_build_object('received', 2, 'parsed', 2, 'retained', 2, 'rejected', 0),
      'pagination', pg_catalog.jsonb_build_object('pages', 1, 'has_more', false),
      'errors', '[]'::jsonb,
      'warnings', '[]'::jsonb
    ),
    'observations', pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object(
        'observation_id', 'snapshot-test-observation-1',
        'collection_id', '70000000-0000-0000-0000-000000000001',
        'observation_kind', 'field_value',
        'contract_version', '1.0-draft',
        'source_id', 'ufcalendar_rest',
        'source_kind', 'secondary',
        'entity_type', 'event',
        'external_id', '9001',
        'organization_scope', 'ufc',
        'field_path', 'event.date',
        'source_field_path', 'event.date',
        'raw_value', '"2027-01-15"'::jsonb,
        'normalized_value', '"2027-01-15"'::jsonb,
        'value_state', 'value',
        'observed_at', '2026-12-28T11:00:01Z',
        'evidence', pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'fixture:migration-replay-date')
      ),
      pg_catalog.jsonb_build_object(
        'observation_id', 'snapshot-test-observation-2',
        'collection_id', '70000000-0000-0000-0000-000000000001',
        'observation_kind', 'field_value',
        'contract_version', '1.0-draft',
        'source_id', 'ufcalendar_rest',
        'source_kind', 'secondary',
        'entity_type', 'event',
        'external_id', '9001',
        'organization_scope', 'ufc',
        'field_path', 'event.title',
        'source_field_path', 'event.title',
        'raw_value', '"UFC Fight Night — Integration Test"'::jsonb,
        'normalized_value', '"UFC Fight Night — Integration Test"'::jsonb,
        'value_state', 'value',
        'observed_at', '2026-12-28T11:00:01Z',
        'evidence', pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'fixture:migration-replay-title')
      )
    )
  )
);

SELECT public.record_identity_batch_v1(
  pg_catalog.jsonb_build_object(
    'request_id', '70000000-0000-0000-0000-000000000030',
    'entities', pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object(
        'id', '70000000-0000-0000-0000-000000000010',
        'entity_type', 'event'
      )
    ),
    'identity_links', pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object(
        'decision_id', '70000000-0000-0000-0000-000000000011',
        'source_id', 'ufcalendar_rest',
        'entity_type', 'event',
        'external_id', '9001',
        'organization_scope', 'ufc',
        'canonical_entity_id', '70000000-0000-0000-0000-000000000010',
        'status', 'candidate',
        'basis', 'provider_stable_identifier_candidate',
        'evidence', pg_catalog.jsonb_build_object(
          'kind', 'source_record_observation',
          'reference', 'fixture:migration-replay-date',
          'references', pg_catalog.jsonb_build_array('fixture:migration-replay-date', 'fixture:migration-replay-title'),
          'observation_ids', pg_catalog.jsonb_build_array('snapshot-test-observation-1', 'snapshot-test-observation-2'),
          'source_id', 'ufcalendar_rest',
          'external_id', '9001',
          'organization_scope', 'ufc'
        ),
        'rule_version', 'migration-replay-test-v1',
        'decided_at', '2026-12-28T11:00:02Z'
      )
    ),
    'source_lineages', '[]'::jsonb
  )
);

-- The pilot RPC intentionally creates a candidate only. This synthetic owner-level
-- successor supplies the verified identity required by the resolver-observation guard.
RESET ROLE;
INSERT INTO private.identity_link_decisions (
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version,
  decided_at, supersedes_decision_id
) VALUES (
  '70000000-0000-0000-0000-000000000012',
  'ufcalendar_rest', 'event', '9001', 'ufc',
  '70000000-0000-0000-0000-000000000010',
  'verified', 'stable_external_id_mapping',
  pg_catalog.jsonb_build_object(
    'kind', 'direct_source_comparison',
    'reference', 'fixture:migration-replay-verified'
  ),
  'migration-replay-test-v1',
  '2026-12-28T11:00:03Z',
  '70000000-0000-0000-0000-000000000011'
);
SET ROLE service_role;

SELECT public.record_resolution_batch_v1(
  pg_catalog.jsonb_build_object(
    'request_id', '70000000-0000-0000-0000-000000000031',
    'decisions', pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object(
        'decision_id', '70000000-0000-0000-0000-000000000020',
        'canonical_entity_id', '70000000-0000-0000-0000-000000000010',
        'field_path', 'event.date',
        'status', 'RESOLVED',
        'reliability', 'NON_OFFICIAL_TO_CONFIRM',
        'resolved_value', '"2027-01-15"'::jsonb,
        'reason_codes', pg_catalog.jsonb_build_array('SECONDARY_FALLBACK'),
        'rule_version', 'migration-replay-test-v1',
        'decided_at', '2026-12-28T11:00:03Z'
      )
    ),
    'decision_observations', pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object(
        'decision_id', '70000000-0000-0000-0000-000000000020',
        'observation_id', 'snapshot-test-observation-1',
        'relation', 'selected',
        'position', 1
      )
    )
  )
);

RESET ROLE;

-- Pilot guard cases for public.record_identity_batch_v1. Disposable PostgreSQL only.
-- Fixtures are inserted at owner level; the RPC is always called as service_role.
-- Identifier range: 62000000-0000-0000-0000-<12 digits>. Observation ids start with 'pilot-'.
-- Everything runs in one transaction that is rolled back at the end, so no fixture row survives.

BEGIN;

CREATE FUNCTION pg_temp.u(p_n integer) RETURNS uuid LANGUAGE sql AS $f$
  SELECT ('62000000-0000-0000-0000-' || pg_catalog.lpad(p_n::text, 12, '0'))::uuid
$f$;

CREATE FUNCTION pg_temp.j(p_v text) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT pg_catalog.to_jsonb(p_v)
$f$;

CREATE FUNCTION pg_temp.fp() RETURNS text LANGUAGE sql AS $f$
  SELECT pg_catalog.md5(
    COALESCE((SELECT pg_catalog.string_agg(id::text, ',' ORDER BY id) FROM private.canonical_entities), '') || '|' ||
    COALESCE((SELECT pg_catalog.string_agg(decision_id::text, ',' ORDER BY decision_id) FROM private.identity_link_decisions), '') || '|' ||
    COALESCE((SELECT pg_catalog.string_agg(lineage_decision_id::text, ',' ORDER BY lineage_decision_id) FROM private.source_lineages), '') || '|' ||
    COALESCE((SELECT pg_catalog.string_agg(request_id::text, ',' ORDER BY request_id) FROM private.registry_write_requests), ''))
$f$;

CREATE FUNCTION pg_temp.put_collection(p_id uuid, p_source text, p_kind text, p_contract text)
RETURNS void LANGUAGE sql AS $f$
  INSERT INTO private.source_collections (
    collection_id, source_id, source_kind, contract_version, connector_version,
    started_at, finished_at, status, coverage, scope, field_coverage, counters, pagination, errors, warnings
  ) VALUES (
    p_id, p_source, p_kind, p_contract, 'pilot-test',
    '2026-12-30T10:00:00Z', '2026-12-30T10:00:01Z', 'success', 'partial',
    '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '[]'::jsonb, '[]'::jsonb)
$f$;

CREATE FUNCTION pg_temp.put_obs(
  p_id text, p_coll uuid, p_okind text, p_source text, p_skind text,
  p_etype text, p_ext text, p_scope text, p_evidence jsonb, p_contract text
) RETURNS void LANGUAGE sql AS $f$
  INSERT INTO private.source_observations (
    observation_id, collection_id, observation_kind, contract_version, source_id, source_kind,
    entity_type, external_id, organization_scope, field_path, value_state, observed_at, evidence
  ) VALUES (
    p_id, p_coll, p_okind, p_contract, p_source, p_skind,
    p_etype, p_ext, p_scope, 'event.title', 'value', '2026-12-30T10:00:01Z', p_evidence)
$f$;

CREATE FUNCTION pg_temp.seed(p_ext text, p_type text, p_scope text) RETURNS void LANGUAGE sql AS $f$
  SELECT pg_temp.put_obs('pilot-' || p_ext || '-a', pg_temp.u(9001), 'field_value', 'ufcalendar_rest', 'secondary',
    p_type, p_ext, p_scope, pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'pilot:' || p_ext || ':a'), '1.0-draft');
  SELECT pg_temp.put_obs('pilot-' || p_ext || '-b', pg_temp.u(9001), 'field_value', 'ufcalendar_rest', 'secondary',
    p_type, p_ext, p_scope, pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'pilot:' || p_ext || ':b'), '1.0-draft')
$f$;

CREATE FUNCTION pg_temp.put_entity(p_id uuid) RETURNS void LANGUAGE sql AS $f$
  INSERT INTO private.canonical_entities(id, entity_type) VALUES (p_id, 'event') ON CONFLICT DO NOTHING
$f$;

CREATE FUNCTION pg_temp.put_link(
  p_dec uuid, p_ent uuid, p_source text, p_ext text, p_status text, p_sup uuid, p_at timestamptz,
  p_rsrc text DEFAULT NULL, p_rext text DEFAULT NULL
) RETURNS void LANGUAGE sql AS $f$
  INSERT INTO private.identity_link_decisions (
    decision_id, source_id, entity_type, external_id, organization_scope, canonical_entity_id,
    status, basis, evidence, rule_version, redirect_target_source_id, redirect_target_external_id,
    decided_at, supersedes_decision_id
  ) VALUES (
    p_dec, p_source, 'event', p_ext, 'ufc', p_ent, p_status, 'stable_external_id_mapping',
    pg_catalog.jsonb_build_object('kind', 'direct_source_comparison', 'reference', 'pilot:fixture'),
    'pilot-fixture-v1', p_rsrc, p_rext, p_at, p_sup)
$f$;

CREATE FUNCTION pg_temp.link(
  p_dec uuid, p_ent uuid, p_type text, p_ext text, p_scope text, p_ids text[], p_refs text[]
) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT pg_catalog.jsonb_build_object(
    'decision_id', p_dec, 'source_id', 'ufcalendar_rest', 'entity_type', p_type,
    'external_id', p_ext, 'organization_scope', p_scope, 'canonical_entity_id', p_ent,
    'status', 'candidate', 'basis', 'provider_stable_identifier_candidate',
    'evidence', pg_catalog.jsonb_build_object(
      'kind', 'source_record_observation', 'reference', p_refs[1],
      'references', pg_catalog.to_jsonb(p_refs), 'observation_ids', pg_catalog.to_jsonb(p_ids),
      'source_id', 'ufcalendar_rest', 'external_id', p_ext, 'organization_scope', p_scope),
    'rule_version', 'pilot-test-v1', 'decided_at', '2026-12-30T11:00:00Z',
    'supersedes_decision_id', NULL::text)
$f$;

CREATE FUNCTION pg_temp.multi(p_req uuid, p_ns integer[], p_types text[], p_scope text)
RETURNS jsonb LANGUAGE sql AS $f$
  SELECT pg_catalog.jsonb_build_object(
    'request_id', p_req,
    'entities', (SELECT pg_catalog.jsonb_agg(
        pg_catalog.jsonb_build_object('id', pg_temp.u(2000000 + t.n), 'entity_type', t.ty) ORDER BY t.n)
      FROM unnest(p_ns, p_types) AS t(n, ty)),
    'identity_links', (SELECT pg_catalog.jsonb_agg(
        pg_temp.link(pg_temp.u(3000000 + t.n), pg_temp.u(2000000 + t.n), t.ty, t.n::text, p_scope,
          ARRAY['pilot-' || t.n || '-a', 'pilot-' || t.n || '-b'],
          ARRAY['pilot:' || t.n || ':a', 'pilot:' || t.n || ':b']) ORDER BY t.n)
      FROM unnest(p_ns, p_types) AS t(n, ty)),
    'source_lineages', '[]'::jsonb)
$f$;

CREATE FUNCTION pg_temp.s(p_req integer, p_n integer) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT pg_temp.multi(pg_temp.u(p_req), ARRAY[p_n], ARRAY['event'], 'ufc')
$f$;

CREATE FUNCTION pg_temp.ev(p_b jsonb, p_ids text[], p_refs text[]) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT pg_catalog.jsonb_set(pg_catalog.jsonb_set(pg_catalog.jsonb_set(p_b,
    '{identity_links,0,evidence,observation_ids}', pg_catalog.to_jsonb(p_ids)),
    '{identity_links,0,evidence,references}', pg_catalog.to_jsonb(p_refs)),
    '{identity_links,0,evidence,reference}', pg_catalog.to_jsonb(p_refs[1]))
$f$;

CREATE FUNCTION pg_temp.reuse(p_b jsonb, p_ent uuid) RETURNS jsonb LANGUAGE sql AS $f$
  SELECT pg_catalog.jsonb_set(pg_catalog.jsonb_set(p_b, '{entities,0,id}', pg_catalog.to_jsonb(p_ent)),
    '{identity_links,0,canonical_entity_id}', pg_catalog.to_jsonb(p_ent))
$f$;

CREATE FUNCTION pg_temp.expect_reject(p_label text, p_batch jsonb, p_fragment text)
RETURNS void LANGUAGE plpgsql AS $f$
DECLARE
  v_before text := pg_temp.fp();
  v_accepted boolean := false;
  v_msg text := '';
BEGIN
  BEGIN
    PERFORM public.record_identity_batch_v1(p_batch);
    v_accepted := true;
    RAISE EXCEPTION 'probe rollback';
  EXCEPTION WHEN OTHERS THEN
    GET STACKED DIAGNOSTICS v_msg = MESSAGE_TEXT;
  END;
  IF v_accepted THEN
    RAISE EXCEPTION '% was accepted', p_label;
  END IF;
  IF pg_catalog.strpos(v_msg, p_fragment) = 0 THEN
    RAISE EXCEPTION '% rejected for another reason: %', p_label, v_msg;
  END IF;
  IF pg_temp.fp() <> v_before THEN
    RAISE EXCEPTION '% left partial writes', p_label;
  END IF;
END
$f$;

-- Source fixtures (owner level). C1 is the valid UFCalendar collection.
SELECT pg_temp.put_collection(pg_temp.u(9001), 'ufcalendar_rest', 'secondary', '1.0-draft');
SELECT pg_temp.put_collection(pg_temp.u(9002), 'ufcalendar_rest', 'secondary', '1.0-draft');
SELECT pg_temp.put_collection(pg_temp.u(9003), 'other_source', 'secondary', '1.0-draft');
SELECT pg_temp.put_collection(pg_temp.u(9004), 'ufcalendar_rest', 'official', '1.0-draft');
SELECT pg_temp.put_collection(pg_temp.u(9005), 'other_source', 'secondary', '1.0-draft');
SELECT pg_temp.put_collection(pg_temp.u(9006), 'ufcalendar_rest', 'secondary', '2.0-draft');

-- A failed collection may still contain individually valid positive observations.
-- Its failure/partial coverage is not evidence that every retained observation is false.
INSERT INTO private.source_collections (
  collection_id, source_id, source_kind, contract_version, connector_version,
  started_at, finished_at, status, coverage, scope, field_coverage,
  counters, pagination, errors, warnings
) VALUES (
  pg_temp.u(9007), 'ufcalendar_rest', 'secondary', '1.0-draft', 'pilot-test',
  '2026-12-30T10:00:00Z', '2026-12-30T10:00:02Z', 'failed', 'partial',
  '{}'::jsonb, '{}'::jsonb, '{}'::jsonb, '{}'::jsonb,
  '[{"code":"fixture_timeout"}]'::jsonb, '[]'::jsonb
);
SELECT pg_temp.put_obs('pilot-5003-a', pg_temp.u(9007), 'field_value', 'ufcalendar_rest', 'secondary',
  'event', '5003', 'ufc', pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'pilot:5003:a'), '1.0-draft');
SELECT pg_temp.put_obs('pilot-5003-b', pg_temp.u(9007), 'field_value', 'ufcalendar_rest', 'secondary',
  'event', '5003', 'ufc', pg_catalog.jsonb_build_object('kind', 'fixture', 'reference', 'pilot:5003:b'), '1.0-draft');

SELECT pg_temp.seed(g.n::text, 'event', 'ufc') FROM pg_catalog.unnest(ARRAY[5001, 5101, 5201]) AS g(n);
SELECT pg_temp.seed(g.n::text, 'event', 'ufc') FROM pg_catalog.generate_series(5301, 5360) AS g(n);
SELECT pg_temp.seed(g.n::text, 'event', 'ufc') FROM pg_catalog.generate_series(7001, 7010) AS g(n);
SELECT pg_temp.seed(g.n::text, 'fight', 'ufc') FROM pg_catalog.unnest(ARRAY[6001]) AS g(n);
SELECT pg_temp.seed(g.n::text, 'fight', 'ufc') FROM pg_catalog.generate_series(8001, 8013) AS g(n);
SELECT pg_temp.seed(g.n::text, 'event', 'ufc') FROM pg_catalog.unnest(ARRAY[4998, 4999]) AS g(n);
SELECT pg_temp.seed('5002', 'event', 'pfl');

-- 5103: other source. 5104: other scope. 5105: entity_relation. 5106: two collections.
-- 5107: collection kind official. 5108: collection source other_source. 5109: contract mismatch.
-- 5110: observation without reference. 5111: non-string reference.
SELECT pg_temp.put_obs('pilot-5103-' || g.p, pg_temp.u(9003), 'field_value', 'other_source', 'secondary', 'event', '5103', 'ufc',
  pg_catalog.jsonb_build_object('reference', 'pilot:5103:' || g.p), '1.0-draft') FROM pg_catalog.unnest(ARRAY['a', 'b']) AS g(p);
SELECT pg_temp.put_obs('pilot-5104-' || g.p, pg_temp.u(9001), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5104', 'pfl',
  pg_catalog.jsonb_build_object('reference', 'pilot:5104:' || g.p), '1.0-draft') FROM pg_catalog.unnest(ARRAY['a', 'b']) AS g(p);
SELECT pg_temp.put_obs('pilot-5105-' || g.p, pg_temp.u(9001), 'entity_relation', 'ufcalendar_rest', 'secondary', 'event', '5105', 'ufc',
  pg_catalog.jsonb_build_object('reference', 'pilot:5105:' || g.p), '1.0-draft') FROM pg_catalog.unnest(ARRAY['a', 'b']) AS g(p);
SELECT pg_temp.put_obs('pilot-5106-a', pg_temp.u(9001), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5106', 'ufc',
  pg_catalog.jsonb_build_object('reference', 'pilot:5106:a'), '1.0-draft');
SELECT pg_temp.put_obs('pilot-5106-b', pg_temp.u(9002), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5106', 'ufc',
  pg_catalog.jsonb_build_object('reference', 'pilot:5106:b'), '1.0-draft');
SELECT pg_temp.put_obs('pilot-5107-' || g.p, pg_temp.u(9004), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5107', 'ufc',
  pg_catalog.jsonb_build_object('reference', 'pilot:5107:' || g.p), '1.0-draft') FROM pg_catalog.unnest(ARRAY['a', 'b']) AS g(p);
SELECT pg_temp.put_obs('pilot-5108-' || g.p, pg_temp.u(9005), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5108', 'ufc',
  pg_catalog.jsonb_build_object('reference', 'pilot:5108:' || g.p), '1.0-draft') FROM pg_catalog.unnest(ARRAY['a', 'b']) AS g(p);
SELECT pg_temp.put_obs('pilot-5109-' || g.p, pg_temp.u(9006), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5109', 'ufc',
  pg_catalog.jsonb_build_object('reference', 'pilot:5109:' || g.p), '1.0-draft') FROM pg_catalog.unnest(ARRAY['a', 'b']) AS g(p);
SELECT pg_temp.put_obs('pilot-5110-' || g.p, pg_temp.u(9001), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5110', 'ufc',
  '{}'::jsonb, '1.0-draft') FROM pg_catalog.unnest(ARRAY['a', 'b']) AS g(p);
SELECT pg_temp.put_obs('pilot-5111-a', pg_temp.u(9001), 'field_value', 'ufcalendar_rest', 'secondary', 'event', '5111', 'ufc',
  pg_catalog.jsonb_build_object('reference', 123), '1.0-draft');

-- Canonical-claim fixtures (owner level, direct inserts; the pilot RPC cannot write these states).
SELECT pg_temp.put_entity(pg_temp.u(2000000 + g.n))
  FROM pg_catalog.unnest(ARRAY[5321, 5324, 5326, 5328, 5330, 5331]) AS g(n);
-- 5321: same uuid already used by another source (legitimate sharing).
SELECT pg_temp.put_link(pg_temp.u(4321), pg_temp.u(2005321), 'other_source', 'o-5321', 'verified', NULL, '2026-12-30T09:00:00Z');
-- 5324: current verified UFCalendar claim.
SELECT pg_temp.put_link(pg_temp.u(4324), pg_temp.u(2005324), 'ufcalendar_rest', 'f-5324', 'verified', NULL, '2026-12-30T09:00:00Z');
-- 5326: candidate later rejected (no active claim).
SELECT pg_temp.put_link(pg_temp.u(4326), pg_temp.u(2005326), 'ufcalendar_rest', 'f-5326', 'candidate', NULL, '2026-12-30T09:00:00Z');
SELECT pg_temp.put_link(pg_temp.u(4327), pg_temp.u(2005326), 'ufcalendar_rest', 'f-5326', 'rejected', pg_temp.u(4326), '2026-12-30T09:30:00Z');
-- 5328: candidate later redirected (no active claim).
SELECT pg_temp.put_link(pg_temp.u(4328), pg_temp.u(2005328), 'ufcalendar_rest', 'f-5328', 'candidate', NULL, '2026-12-30T09:00:00Z');
SELECT pg_temp.put_link(pg_temp.u(4329), pg_temp.u(2005328), 'ufcalendar_rest', 'f-5328', 'redirected', pg_temp.u(4328), '2026-12-30T09:30:00Z', 'other_source', 'x-5328');
-- 5330/5331: candidate replaced by a successor on another uuid (5330 free, 5331 claimed).
SELECT pg_temp.put_link(pg_temp.u(4330), pg_temp.u(2005330), 'ufcalendar_rest', 'f-5330', 'candidate', NULL, '2026-12-30T09:00:00Z');
SELECT pg_temp.put_link(pg_temp.u(4331), pg_temp.u(2005331), 'ufcalendar_rest', 'f-5330', 'candidate', pg_temp.u(4330), '2026-12-30T09:30:00Z');

SET ROLE service_role;

DO $t$
DECLARE
  b jsonb;
  r jsonb;
  fp0 text;
  n_links integer;
  n_entities integer;
  lot_ns integer[];
  lot_types text[];
BEGIN
  -- Valid UFC event, strict replay and conflicting reuse of the request id.
  b := pg_temp.multi(pg_temp.u(1001), ARRAY[5001], ARRAY['event'], 'ufc');
  r := public.record_identity_batch_v1(b);
  IF r ->> 'status' <> 'recorded' OR (r ->> 'entities')::integer <> 1
     OR (r ->> 'identity_links')::integer <> 1 OR (r ->> 'source_lineages')::integer <> 0 THEN
    RAISE EXCEPTION 'valid UFC batch returned %', r;
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM private.identity_link_decisions
    WHERE decision_id = pg_temp.u(3005001) AND status = 'candidate'
      AND basis = 'provider_stable_identifier_candidate' AND source_id = 'ufcalendar_rest'
      AND organization_scope = 'ufc' AND supersedes_decision_id IS NULL
  ) THEN
    RAISE EXCEPTION 'valid UFC batch did not store the expected candidate link';
  END IF;
  fp0 := pg_temp.fp();
  IF public.record_identity_batch_v1(b) ->> 'status' <> 'already_recorded' OR pg_temp.fp() <> fp0 THEN
    RAISE EXCEPTION 'strict replay was not idempotent';
  END IF;
  PERFORM pg_temp.expect_reject('same request_id with other evidence',
    pg_catalog.jsonb_set(b, '{identity_links,0,evidence,reference}', pg_temp.j('pilot:5001:b')),
    'different phase or payload');

  -- A failed collection does not invalidate positive observations whose own evidence is valid.
  r := public.record_identity_batch_v1(pg_temp.s(1005, 5003));
  IF r ->> 'status' <> 'recorded' OR NOT EXISTS (
    SELECT 1 FROM private.identity_link_decisions
    WHERE decision_id = pg_temp.u(3005003) AND status = 'candidate'
  ) OR NOT EXISTS (
    SELECT 1 FROM private.source_collections
    WHERE collection_id = pg_temp.u(9007) AND status = 'failed'
  ) THEN
    RAISE EXCEPTION 'valid positive observations from a failed collection were not accepted';
  END IF;

  -- Valid PFL event and valid fight.
  r := public.record_identity_batch_v1(pg_temp.multi(pg_temp.u(1002), ARRAY[5002], ARRAY['event'], 'pfl'));
  IF r ->> 'status' <> 'recorded' OR NOT EXISTS (
    SELECT 1 FROM private.identity_link_decisions WHERE decision_id = pg_temp.u(3005002) AND organization_scope = 'pfl'
  ) THEN
    RAISE EXCEPTION 'valid PFL batch was not recorded';
  END IF;
  r := public.record_identity_batch_v1(pg_temp.multi(pg_temp.u(1003), ARRAY[6001], ARRAY['fight'], 'ufc'));
  IF r ->> 'status' <> 'recorded' THEN
    RAISE EXCEPTION 'valid fight batch was not recorded';
  END IF;

  -- Representative lot: 10 events and 13 fights (the shape of the 23 audited candidates).
  lot_ns := ARRAY(SELECT g FROM pg_catalog.generate_series(7001, 7010) AS g)
         || ARRAY(SELECT g FROM pg_catalog.generate_series(8001, 8013) AS g);
  lot_types := ARRAY(SELECT 'event'::text FROM pg_catalog.generate_series(1, 10))
            || ARRAY(SELECT 'fight'::text FROM pg_catalog.generate_series(1, 13));
  SELECT pg_catalog.count(*) INTO n_links FROM private.identity_link_decisions;
  SELECT pg_catalog.count(*) INTO n_entities FROM private.canonical_entities;
  r := public.record_identity_batch_v1(pg_temp.multi(pg_temp.u(1004), lot_ns, lot_types, 'ufc'));
  IF r ->> 'status' <> 'recorded' OR (r ->> 'entities')::integer <> 23 OR (r ->> 'identity_links')::integer <> 23
     OR (SELECT pg_catalog.count(*) FROM private.identity_link_decisions) <> n_links + 23
     OR (SELECT pg_catalog.count(*) FROM private.canonical_entities) <> n_entities + 23 THEN
    RAISE EXCEPTION 'representative 23-candidate lot returned %', r;
  END IF;
END
$t$;

DO $t$
DECLARE
  b jsonb;
  m jsonb;
BEGIN
  -- Empty or incomplete batches.
  PERFORM pg_temp.expect_reject('empty lot', pg_catalog.jsonb_build_object('request_id', pg_temp.u(1010),
    'entities', '[]'::jsonb, 'identity_links', '[]'::jsonb, 'source_lineages', '[]'::jsonb), 'at least one entity');
  b := pg_temp.s(1011, 5201);
  PERFORM pg_temp.expect_reject('entities empty', pg_catalog.jsonb_set(b, '{entities}', '[]'::jsonb), 'at least one entity');
  PERFORM pg_temp.expect_reject('links empty', pg_catalog.jsonb_set(b, '{identity_links}', '[]'::jsonb), 'at least one entity');
  PERFORM pg_temp.expect_reject('lineage present', pg_catalog.jsonb_set(b, '{source_lineages}', '[{}]'::jsonb), 'cannot contain source lineages');
  PERFORM pg_temp.expect_reject('entity fighter', pg_catalog.jsonb_set(b, '{entities,0,entity_type}', pg_temp.j('fighter')), 'pilot entity_type');
  PERFORM pg_temp.expect_reject('entity not an object', pg_catalog.jsonb_set(b, '{entities,0}', pg_temp.j('x')), 'pilot entity_type');

  -- Link shape and pilot contract.
  PERFORM pg_temp.expect_reject('missing status', b #- '{identity_links,0,status}', 'missing or non-string');
  PERFORM pg_temp.expect_reject('null scope', pg_catalog.jsonb_set(b, '{identity_links,0,organization_scope}', 'null'::jsonb), 'missing or non-string');
  PERFORM pg_temp.expect_reject('numeric external id', pg_catalog.jsonb_set(b, '{identity_links,0,external_id}', '5'::jsonb), 'missing or non-string');
  PERFORM pg_temp.expect_reject('missing evidence', b #- '{identity_links,0,evidence}', 'missing or non-string');
  PERFORM pg_temp.expect_reject('other source', pg_catalog.jsonb_set(b, '{identity_links,0,source_id}', pg_temp.j('other_source')), 'must be ufcalendar_rest');
  PERFORM pg_temp.expect_reject('link fighter', pg_catalog.jsonb_set(b, '{identity_links,0,entity_type}', pg_temp.j('fighter')), 'not allowed in the pilot');
  PERFORM pg_temp.expect_reject('scope bkfc', pg_catalog.jsonb_set(b, '{identity_links,0,organization_scope}', pg_temp.j('bkfc')), 'ufc or pfl');
  PERFORM pg_temp.expect_reject('scope rizin', pg_catalog.jsonb_set(b, '{identity_links,0,organization_scope}', pg_temp.j('rizin')), 'ufc or pfl');
  PERFORM pg_temp.expect_reject('status verified', pg_catalog.jsonb_set(b, '{identity_links,0,status}', pg_temp.j('verified')), 'candidate with the pilot basis');
  PERFORM pg_temp.expect_reject('status rejected', pg_catalog.jsonb_set(b, '{identity_links,0,status}', pg_temp.j('rejected')), 'candidate with the pilot basis');
  PERFORM pg_temp.expect_reject('status redirected', pg_catalog.jsonb_set(b, '{identity_links,0,status}', pg_temp.j('redirected')), 'candidate with the pilot basis');
  PERFORM pg_temp.expect_reject('other basis', pg_catalog.jsonb_set(b, '{identity_links,0,basis}', pg_temp.j('stable_external_id_mapping')), 'candidate with the pilot basis');
  PERFORM pg_temp.expect_reject('redirect target', pg_catalog.jsonb_set(b, '{identity_links,0,redirect_target_source_id}', pg_temp.j('other_source')), 'redirect or supersede');
  PERFORM pg_temp.expect_reject('supersedes', pg_catalog.jsonb_set(b, '{identity_links,0,supersedes_decision_id}', pg_catalog.to_jsonb(pg_temp.u(3999)::text)), 'redirect or supersede');

  -- Strict entity/link correspondence.
  PERFORM pg_temp.expect_reject('entity without link',
    pg_catalog.jsonb_set(b, '{entities}', (b -> 'entities') || pg_catalog.jsonb_build_array(
      pg_catalog.jsonb_build_object('id', pg_temp.u(2999), 'entity_type', 'event'))), 'one to one');
  m := pg_temp.multi(pg_temp.u(1012), ARRAY[5301, 5302], ARRAY['event', 'event'], 'ufc');
  PERFORM pg_temp.expect_reject('link without entity', m #- '{entities,1}', 'one to one');
  PERFORM pg_temp.expect_reject('two links for one entity',
    pg_catalog.jsonb_set(m, '{identity_links,1,canonical_entity_id}', pg_catalog.to_jsonb(pg_temp.u(2005301)::text)), 'one to one');
  PERFORM pg_temp.expect_reject('duplicate entity',
    pg_catalog.jsonb_set(m, '{entities,1,id}', pg_catalog.to_jsonb(pg_temp.u(2005301)::text)), 'one to one');
  PERFORM pg_temp.expect_reject('entity and link type mismatch',
    pg_catalog.jsonb_set(b, '{entities,0,entity_type}', pg_temp.j('card')), 'one to one');
  PERFORM pg_temp.expect_reject('duplicate decision id',
    pg_catalog.jsonb_set(m, '{identity_links,1,decision_id}', pg_catalog.to_jsonb(pg_temp.u(3005301)::text)), 'one to one');
  PERFORM pg_temp.expect_reject('duplicate source key',
    pg_catalog.jsonb_set(pg_catalog.jsonb_set(m, '{identity_links,1,external_id}', pg_temp.j('5301')),
      '{identity_links,1,evidence,external_id}', pg_temp.j('5301')), 'one to one');
  PERFORM pg_temp.expect_reject('two keys one uuid inside the lot',
    pg_catalog.jsonb_set(pg_catalog.jsonb_set(m, '{entities,1,id}', pg_catalog.to_jsonb(pg_temp.u(2005301)::text)),
      '{identity_links,1,canonical_entity_id}', pg_catalog.to_jsonb(pg_temp.u(2005301)::text)), 'one to one');

  -- Evidence structure.
  PERFORM pg_temp.expect_reject('evidence key missing', b #- '{identity_links,0,evidence,reference}', 'invalid structure');
  PERFORM pg_temp.expect_reject('evidence extra key', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,extra}', 'true'::jsonb), 'invalid structure');
  PERFORM pg_temp.expect_reject('evidence kind', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,kind}', pg_temp.j('fixture')), 'invalid structure');
  PERFORM pg_temp.expect_reject('evidence source', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,source_id}', pg_temp.j('other_source')), 'invalid structure');
  PERFORM pg_temp.expect_reject('evidence external id', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,external_id}', pg_temp.j('9')), 'invalid structure');
  PERFORM pg_temp.expect_reject('evidence scope', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,organization_scope}', pg_temp.j('pfl')), 'invalid structure');
  PERFORM pg_temp.expect_reject('observation ids empty', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,observation_ids}', '[]'::jsonb), 'invalid structure');
  PERFORM pg_temp.expect_reject('observation ids duplicated',
    pg_catalog.jsonb_set(b, '{identity_links,0,evidence,observation_ids}', pg_catalog.to_jsonb(ARRAY['pilot-5201-a', 'pilot-5201-a'])), 'invalid structure');
  PERFORM pg_temp.expect_reject('observation id not a string', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,observation_ids}', '[1]'::jsonb), 'invalid structure');
  PERFORM pg_temp.expect_reject('references empty', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,references}', '[]'::jsonb), 'invalid structure');
  PERFORM pg_temp.expect_reject('references duplicated',
    pg_catalog.jsonb_set(b, '{identity_links,0,evidence,references}', pg_catalog.to_jsonb(ARRAY['pilot:5201:a', 'pilot:5201:a'])), 'invalid structure');
  PERFORM pg_temp.expect_reject('reference outside references', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,reference}', pg_temp.j('pilot:other')), 'invalid structure');
  PERFORM pg_temp.expect_reject('references not an array', pg_catalog.jsonb_set(b, '{identity_links,0,evidence,references}', pg_temp.j('pilot:5201:a')), 'invalid structure');

  -- Evidence against the real observation and collection tables.
  PERFORM pg_temp.expect_reject('unknown observation',
    pg_temp.ev(b, ARRAY['pilot-5201-a', 'missing-observation'], ARRAY['pilot:5201:a', 'pilot:5201:b']), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('observations of another identity',
    pg_temp.ev(pg_temp.s(1013, 5102), ARRAY['pilot-5101-a', 'pilot-5101-b'], ARRAY['pilot:5101:a', 'pilot:5101:b']), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('observations of another source', pg_temp.s(1014, 5103), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('observations of another scope', pg_temp.s(1015, 5104), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('entity_relation observations', pg_temp.s(1016, 5105), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('observations from two collections', pg_temp.s(1017, 5106), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('collection of official kind', pg_temp.s(1018, 5107), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('collection of another source', pg_temp.s(1019, 5108), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('contract version mismatch', pg_temp.s(1020, 5109), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('observations without reference', pg_temp.s(1021, 5110), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('observation with numeric reference',
    pg_temp.ev(pg_temp.s(1022, 5111), ARRAY['pilot-5111-a'], ARRAY['123']), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('reference missing',
    pg_temp.ev(b, ARRAY['pilot-5201-a', 'pilot-5201-b'], ARRAY['pilot:5201:a']), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('reference added',
    pg_temp.ev(b, ARRAY['pilot-5201-a', 'pilot-5201-b'], ARRAY['pilot:5201:a', 'pilot:5201:b', 'pilot:extra']), 'does not match its source observations');
  PERFORM pg_temp.expect_reject('reference divergent',
    pg_temp.ev(b, ARRAY['pilot-5201-a', 'pilot-5201-b'], ARRAY['pilot:5201:a', 'pilot:5201:x']), 'does not match its source observations');
END
$t$;

DO $t$
DECLARE
  r jsonb;
  m jsonb;
BEGIN
  -- Canonical claims: another source may share a uuid, a second UFCalendar key may not.
  r := public.record_identity_batch_v1(pg_temp.s(1030, 5321));
  IF r ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'uuid shared with another source was refused'; END IF;
  r := public.record_identity_batch_v1(pg_temp.s(1031, 5322));
  IF r ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'first claim was refused'; END IF;
  PERFORM pg_temp.expect_reject('second key on a candidate claim in another lot',
    pg_temp.reuse(pg_temp.s(1032, 5323), pg_temp.u(2005322)), 'already claimed by another UFCalendar key');
  PERFORM pg_temp.expect_reject('second key on a verified claim',
    pg_temp.reuse(pg_temp.s(1033, 5325), pg_temp.u(2005324)), 'already claimed by another UFCalendar key');
  r := public.record_identity_batch_v1(pg_temp.reuse(pg_temp.s(1034, 5327), pg_temp.u(2005326)));
  IF r ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'a rejected claim blocked a new key'; END IF;
  r := public.record_identity_batch_v1(pg_temp.reuse(pg_temp.s(1035, 5329), pg_temp.u(2005328)));
  IF r ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'a redirected claim blocked a new key'; END IF;
  r := public.record_identity_batch_v1(pg_temp.reuse(pg_temp.s(1036, 5332), pg_temp.u(2005330)));
  IF r ->> 'status' <> 'recorded' THEN RAISE EXCEPTION 'a replaced claim blocked a new key'; END IF;
  PERFORM pg_temp.expect_reject('second key on the successor uuid of a replaced claim',
    pg_temp.reuse(pg_temp.s(1037, 5333), pg_temp.u(2005331)), 'already claimed by another UFCalendar key');

  -- Late failure before any insert: the last link has an unknown observation.
  m := pg_temp.multi(pg_temp.u(1040), ARRAY[5341, 5342, 5343], ARRAY['event', 'event', 'event'], 'ufc');
  PERFORM pg_temp.expect_reject('late invalid evidence',
    pg_catalog.jsonb_set(m, '{identity_links,2,evidence,observation_ids}', pg_catalog.to_jsonb(ARRAY['missing-observation'])),
    'does not match its source observations');

  -- Failure after inserts started: the third link reuses an existing root key (5001) with a fresh uuid.
  -- pg_temp.multi orders by external id; keep the existing root key 5001 third for a late unique-index failure.
m := pg_temp.multi(pg_temp.u(1041), ARRAY[4998, 4999, 5001], ARRAY['event', 'event', 'event'], 'ufc');
  m := pg_catalog.jsonb_set(m, '{entities,2,id}', pg_catalog.to_jsonb(pg_temp.u(2999)::text));
  m := pg_catalog.jsonb_set(m, '{identity_links,2,canonical_entity_id}', pg_catalog.to_jsonb(pg_temp.u(2999)::text));
  m := pg_catalog.jsonb_set(m, '{identity_links,2,decision_id}', pg_catalog.to_jsonb(pg_temp.u(3999)::text));
  PERFORM pg_temp.expect_reject('root conflict after inserts started', m, 'identity_link_one_root_idx');
END
$t$;

RESET ROLE;

-- Permissions: public API roles cannot execute the RPC at all.
SET ROLE anon;
DO $t$
BEGIN
  PERFORM public.record_identity_batch_v1('{}'::jsonb);
  RAISE EXCEPTION 'anon executed the identity RPC';
EXCEPTION WHEN insufficient_privilege THEN
  NULL;
END
$t$;
RESET ROLE;

SET ROLE authenticated;
DO $t$
BEGIN
  PERFORM public.record_identity_batch_v1('{}'::jsonb);
  RAISE EXCEPTION 'authenticated executed the identity RPC';
EXCEPTION WHEN insufficient_privilege THEN
  NULL;
END
$t$;
RESET ROLE;

ROLLBACK;

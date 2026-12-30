BEGIN;

-- Seed protected identity history as the database owner. The actual projection
-- writes and public fight mutations below run as service_role.
INSERT INTO public.events(id, org, title, event_date)
VALUES ('pr1-fight-identity-event', 'UFC', 'PR1 identity contract', DATE '2027-01-01');

INSERT INTO public.event_cards(event_id, position, name, level, source)
VALUES ('pr1-fight-identity-event', 0, 'Main Card', 'secondary', 'test');

INSERT INTO public.fights(fight_id, event_id, card_position, position, fighter_a, fighter_b)
VALUES
  ('73000000-0000-0000-0000-000000000001','pr1-fight-identity-event',0,0,'Fighter Alpha','Fighter Beta'),
  ('73000000-0000-0000-0000-000000000002','pr1-fight-identity-event',0,1,'Fighter Gamma','Fighter Delta');

INSERT INTO private.canonical_entities(id, entity_type)
VALUES
  ('71000000-0000-0000-0000-000000000001', 'event'),
  ('71000000-0000-0000-0000-000000000002', 'fight'),
  ('71000000-0000-0000-0000-000000000003', 'fight'),
  ('71000000-0000-0000-0000-000000000004', 'fight');

INSERT INTO private.identity_link_decisions(
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version
) VALUES
  (
    '72000000-0000-0000-0000-000000000001', 'ufcalendar', 'event',
    'pr1-event-external-1', 'UFC', '71000000-0000-0000-0000-000000000001',
    'verified', 'stable_external_id_mapping',
    '{"kind":"provider_attribution","reference":"pr1-test-fixture"}', 'pr1-test-v1'
  ),
  (
    '72000000-0000-0000-0000-000000000002', 'ufcalendar', 'fight',
    'pr1-fight-external-1', 'UFC', '71000000-0000-0000-0000-000000000002',
    'verified', 'stable_external_id_mapping',
    '{"kind":"provider_attribution","reference":"pr1-test-fixture"}', 'pr1-test-v1'
  ),
  (
    '72000000-0000-0000-0000-000000000003', 'ufcalendar', 'fight',
    'pr1-fight-candidate', 'UFC', '71000000-0000-0000-0000-000000000003',
    'candidate', 'name_pair_only', '{}', 'pr1-test-v1'
  ),
  (
    '72000000-0000-0000-0000-000000000004', 'ufcalendar', 'fight',
    'pr1-fight-external-2', 'UFC', '71000000-0000-0000-0000-000000000004',
    'verified', 'stable_external_id_mapping',
    '{"kind":"provider_attribution","reference":"pr1-test-fixture"}', 'pr1-test-v1'
  );

SET ROLE service_role;

DO $fight_projection_contract$
DECLARE
  v_fight_id uuid := '73000000-0000-0000-0000-000000000001';
  v_failed boolean := false;
BEGIN
  IF (SELECT count(*) FROM public.fights) <> 2
     OR (SELECT count(DISTINCT fight_id) FROM public.fights) <> 2
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE fight_id = v_fight_id) THEN
    RAISE EXCEPTION 'fight_id fixtures do not have distinct permanent identifiers';
  END IF;

  INSERT INTO private.event_projections(canonical_entity_id, event_id)
  VALUES ('71000000-0000-0000-0000-000000000001', 'pr1-fight-identity-event');

  INSERT INTO private.fight_projections(canonical_entity_id, fight_id)
  VALUES ('71000000-0000-0000-0000-000000000002', v_fight_id);

  -- Reordering the fight changes its legacy position key, never its permanent identity.
  UPDATE public.fights
  SET position = 7
  WHERE event_id = 'pr1-fight-identity-event'
    AND card_position = 0
    AND position = 0;

  IF (SELECT fight_id FROM public.fights
      WHERE event_id = 'pr1-fight-identity-event'
        AND card_position = 0 AND position = 7) IS DISTINCT FROM v_fight_id THEN
    RAISE EXCEPTION 'fight_id changed when the fight position changed';
  END IF;

  IF (SELECT fight_id FROM private.fight_projections
      WHERE canonical_entity_id = '71000000-0000-0000-0000-000000000002') IS DISTINCT FROM v_fight_id THEN
    RAISE EXCEPTION 'fight projection no longer points to the same fight after reordering';
  END IF;

  -- Direct identity mutation must fail.
  BEGIN
    UPDATE public.fights
    SET fight_id = pg_catalog.gen_random_uuid()
    WHERE event_id = 'pr1-fight-identity-event'
      AND card_position = 0 AND position = 7;
  EXCEPTION WHEN raise_exception THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'fight_id mutation was not rejected';
  END IF;

  -- A projected public fight cannot be deleted and silently lose its mapping.
  v_failed := false;
  BEGIN
    DELETE FROM public.fights
    WHERE event_id = 'pr1-fight-identity-event'
      AND card_position = 0 AND position = 7;
  EXCEPTION WHEN foreign_key_violation THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'deleting a projected fight was not restricted';
  END IF;

  -- A canonical event cannot be projected as a fight.
  v_failed := false;
  BEGIN
    INSERT INTO private.fight_projections(canonical_entity_id, fight_id)
    VALUES ('71000000-0000-0000-0000-000000000001', v_fight_id);
  EXCEPTION WHEN raise_exception THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'projection accepted a canonical entity of the wrong type';
  END IF;

  -- An unverified candidate identity is not sufficient to create a public projection.
  INSERT INTO private.canonical_entities(id, entity_type)
  VALUES ('71000000-0000-0000-0000-000000000003', 'fight');
  INSERT INTO private.identity_link_decisions(
    decision_id, source_id, entity_type, external_id, organization_scope,
    canonical_entity_id, status, basis, evidence, rule_version
  ) VALUES (
    '72000000-0000-0000-0000-000000000003', 'ufcalendar', 'fight',
    'pr1-fight-candidate', 'UFC', '71000000-0000-0000-0000-000000000003',
    'candidate', 'name_pair_only', '{}', 'pr1-test-v1'
  );

  v_failed := false;
  BEGIN
    INSERT INTO private.fight_projections(canonical_entity_id, fight_id)
    SELECT '71000000-0000-0000-0000-000000000003', fight_id
    FROM public.fights
    WHERE event_id = 'pr1-fight-identity-event'
      AND card_position = 0 AND position = 1;
  EXCEPTION WHEN raise_exception THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'projection accepted a candidate-only source identity';
  END IF;

  -- One public fight cannot be attached to two verified canonical fight identities.
  INSERT INTO private.canonical_entities(id, entity_type)
  VALUES ('71000000-0000-0000-0000-000000000004', 'fight');
  INSERT INTO private.identity_link_decisions(
    decision_id, source_id, entity_type, external_id, organization_scope,
    canonical_entity_id, status, basis, evidence, rule_version
  ) VALUES (
    '72000000-0000-0000-0000-000000000004', 'ufcalendar', 'fight',
    'pr1-fight-external-2', 'UFC', '71000000-0000-0000-0000-000000000004',
    'verified', 'stable_external_id_mapping',
    '{"kind":"provider_attribution","reference":"pr1-test-fixture"}', 'pr1-test-v1'
  );

  v_failed := false;
  BEGIN
    INSERT INTO private.fight_projections(canonical_entity_id, fight_id)
    VALUES ('71000000-0000-0000-0000-000000000004', v_fight_id);
  EXCEPTION WHEN unique_violation THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'one public fight was projected to multiple canonical identities';
  END IF;

  -- A public event cannot be deleted while its canonical projection exists.
  v_failed := false;
  BEGIN
    DELETE FROM public.events WHERE id = 'pr1-fight-identity-event';
  EXCEPTION WHEN foreign_key_violation THEN
    v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'deleting a projected event was not restricted';
  END IF;
END
$fight_projection_contract$;END
$fight_projection_contract$;

ROLLBACK;

DO $fight_projection_acl$
DECLARE
  v_table text;
BEGIN
  FOREACH v_table IN ARRAY ARRAY['event_projections', 'fight_projections'] LOOP
    IF NOT (SELECT relrowsecurity FROM pg_catalog.pg_class
            WHERE oid = pg_catalog.to_regclass('private.' || v_table)) THEN
      RAISE EXCEPTION 'RLS is not enabled on private.%', v_table;
    END IF;
    IF pg_catalog.has_table_privilege('anon', 'private.' || v_table, 'SELECT')
       OR pg_catalog.has_table_privilege('anon', 'private.' || v_table, 'INSERT')
       OR pg_catalog.has_table_privilege('authenticated', 'private.' || v_table, 'SELECT')
       OR pg_catalog.has_table_privilege('authenticated', 'private.' || v_table, 'INSERT') THEN
      RAISE EXCEPTION 'anon/authenticated unexpectedly has access to private.%', v_table;
    END IF;
    IF NOT pg_catalog.has_table_privilege('service_role', 'private.' || v_table, 'SELECT')
       OR NOT pg_catalog.has_table_privilege('service_role', 'private.' || v_table, 'INSERT')
       OR pg_catalog.has_table_privilege('service_role', 'private.' || v_table, 'UPDATE')
       OR pg_catalog.has_table_privilege('service_role', 'private.' || v_table, 'DELETE')
       OR pg_catalog.has_table_privilege('service_role', 'private.' || v_table, 'TRUNCATE') THEN
      RAISE EXCEPTION 'service_role privileges do not match append-only projection contract for private.%', v_table;
    END IF;
  END LOOP;

  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_constraint
    WHERE conrelid = 'public.fights'::regclass
      AND conname = 'fights_fight_id_key'
      AND contype = 'u'
  ) THEN
    RAISE EXCEPTION 'public.fights.fight_id unique constraint is missing';
  END IF;

  IF NOT EXISTS (
    SELECT 1
    FROM pg_catalog.pg_constraint c
    WHERE c.conrelid = 'public.fights'::regclass
      AND c.contype = 'p'
      AND (
        SELECT pg_catalog.array_agg(a.attname ORDER BY k.ordinality)
        FROM pg_catalog.unnest(c.conkey) WITH ORDINALITY AS k(attnum, ordinality)
        JOIN pg_catalog.pg_attribute a
          ON a.attrelid = c.conrelid AND a.attnum = k.attnum
      ) = ARRAY['event_id', 'card_position', 'position']::name[]
  ) THEN
    RAISE EXCEPTION 'historical fights composite primary key was changed';
  END IF;

  IF NOT (SELECT attnotnull FROM pg_catalog.pg_attribute
          WHERE attrelid = 'public.fights'::regclass
            AND attname = 'fight_id' AND NOT attisdropped) THEN
    RAISE EXCEPTION 'public.fights.fight_id must be NOT NULL';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_trigger
    WHERE tgrelid = 'public.fights'::regclass
      AND tgname = 'fights_fight_id_immutable'
      AND tgenabled <> 'D'
  ) THEN
    RAISE EXCEPTION 'fight_id immutability trigger is missing or disabled';
  END IF;
END
$fight_projection_acl$;

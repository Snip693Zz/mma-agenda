\set ON_ERROR_STOP on

BEGIN;

-- Phase 3 candidate: immutable, field-level resolution decision history.
-- Runs after source_observation_registry.sql and canonical_identity_lineage.sql
-- in the same disposable PostgreSQL 17 database.
-- NEVER apply this test script to a Supabase-hosted project.

CREATE TABLE private.resolution_decisions (
  decision_id uuid PRIMARY KEY,
  canonical_entity_id uuid NOT NULL
    REFERENCES private.canonical_entities(id) ON DELETE RESTRICT,
  field_path text NOT NULL CHECK (btrim(field_path) <> ''),
  status text NOT NULL CHECK (
    status IN ('RESOLVED', 'CONFLICT', 'AMBIGUOUS', 'UNKNOWN', 'NOT_ELIGIBLE')
  ),
  reliability text CHECK (
    reliability IN ('OFFICIAL', 'CONFIRMED', 'NON_OFFICIAL_TO_CONFIRM')
  ),
  resolved_value jsonb,
  reason_codes text[] NOT NULL CHECK (
    cardinality(reason_codes) > 0
    AND array_position(reason_codes, NULL) IS NULL
  ),
  rule_version text NOT NULL CHECK (btrim(rule_version) <> ''),
  decided_at timestamptz NOT NULL DEFAULT now(),
  supersedes_decision_id uuid
    REFERENCES private.resolution_decisions(decision_id) ON DELETE RESTRICT,
  CHECK (
    (status = 'RESOLVED' AND reliability IS NOT NULL AND resolved_value IS NOT NULL)
    OR
    (status <> 'RESOLVED' AND reliability IS NULL AND resolved_value IS NULL)
  )
);

-- A normalized relation is used instead of a single selected_observation_id or
-- an opaque JSON list: one decision may rely on several independent sources.
CREATE TABLE private.resolution_decision_observations (
  decision_id uuid NOT NULL
    REFERENCES private.resolution_decisions(decision_id) ON DELETE RESTRICT,
  observation_id text NOT NULL
    REFERENCES private.source_observations(observation_id) ON DELETE RESTRICT,
  relation text NOT NULL CHECK (relation IN ('selected', 'alternative')),
  position integer NOT NULL CHECK (position > 0),
  PRIMARY KEY (decision_id, observation_id),
  UNIQUE (decision_id, relation, position)
);

CREATE INDEX resolution_decisions_entity_field_idx
  ON private.resolution_decisions
    (canonical_entity_id, field_path, decided_at DESC);
CREATE INDEX resolution_decision_observations_observation_idx
  ON private.resolution_decision_observations (observation_id);

-- Each entity/field has one root and a single non-forking supersession chain.
CREATE UNIQUE INDEX resolution_decision_one_root_idx
  ON private.resolution_decisions (canonical_entity_id, field_path)
  WHERE supersedes_decision_id IS NULL;
CREATE UNIQUE INDEX resolution_decision_one_successor_idx
  ON private.resolution_decisions (supersedes_decision_id)
  WHERE supersedes_decision_id IS NOT NULL;

ALTER TABLE private.resolution_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE private.resolution_decision_observations ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON private.resolution_decisions, private.resolution_decision_observations
  FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON private.resolution_decisions,
  private.resolution_decision_observations TO service_role;
REVOKE UPDATE, DELETE, TRUNCATE ON private.resolution_decisions,
  private.resolution_decision_observations FROM service_role;

CREATE TRIGGER resolution_decisions_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.resolution_decisions
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER resolution_decisions_no_truncate
  BEFORE TRUNCATE ON private.resolution_decisions
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER resolution_decision_observations_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.resolution_decision_observations
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER resolution_decision_observations_no_truncate
  BEFORE TRUNCATE ON private.resolution_decision_observations
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();

CREATE FUNCTION private.validate_resolution_decision_chain()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_previous private.resolution_decisions%ROWTYPE;
BEGIN
  IF NEW.supersedes_decision_id IS NULL THEN
    RETURN NEW;
  END IF;
  IF NEW.supersedes_decision_id = NEW.decision_id THEN
    RAISE EXCEPTION 'resolution decision cannot supersede itself';
  END IF;
  SELECT * INTO v_previous
    FROM private.resolution_decisions
    WHERE decision_id = NEW.supersedes_decision_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'superseded resolution decision does not exist';
  END IF;
  IF ROW(NEW.canonical_entity_id, NEW.field_path)
     IS DISTINCT FROM
     ROW(v_previous.canonical_entity_id, v_previous.field_path) THEN
    RAISE EXCEPTION 'resolution decision can supersede only the same canonical entity and field';
  END IF;
  IF NEW.decided_at <= v_previous.decided_at THEN
    RAISE EXCEPTION 'superseding resolution decision must be later';
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION private.validate_resolution_decision_observation()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_decision private.resolution_decisions%ROWTYPE;
  v_observation private.source_observations%ROWTYPE;
  v_entity_type text;
BEGIN
  SELECT * INTO v_decision
    FROM private.resolution_decisions
    WHERE decision_id = NEW.decision_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'resolution decision does not exist';
  END IF;

  SELECT * INTO v_observation
    FROM private.source_observations
    WHERE observation_id = NEW.observation_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'source observation does not exist';
  END IF;

  SELECT entity_type INTO v_entity_type
    FROM private.canonical_entities
    WHERE id = v_decision.canonical_entity_id;

  IF v_observation.observation_kind <> 'field_value'
     OR v_observation.field_path <> v_decision.field_path
     OR v_observation.entity_type <> v_entity_type THEN
    RAISE EXCEPTION 'linked observation must be a field value for the same entity type and field';
  END IF;

  IF NOT EXISTS (
    SELECT 1
      FROM private.source_collections AS collection
      WHERE collection.collection_id = v_observation.collection_id
        AND collection.source_id = v_observation.source_id
        AND collection.source_kind = v_observation.source_kind
  ) THEN
    RAISE EXCEPTION 'observation source identity and kind must match its recorded collection';
  END IF;

  -- Never trust a connector-supplied local_entity_id. The source identity must
  -- have a current, positively verified link to this canonical entity.
  IF NOT EXISTS (
    SELECT 1
      FROM private.current_identity_links AS identity_link
      WHERE identity_link.source_id = v_observation.source_id
        AND identity_link.entity_type = v_observation.entity_type
        AND identity_link.external_id = v_observation.external_id
        AND identity_link.organization_scope IS NOT DISTINCT FROM v_observation.organization_scope
        AND identity_link.canonical_entity_id = v_decision.canonical_entity_id
        AND identity_link.status = 'verified'
  ) THEN
    RAISE EXCEPTION 'linked observation has no verified current canonical identity';
  END IF;

  IF NEW.relation = 'selected' THEN
    IF v_decision.status <> 'RESOLVED'
       OR v_observation.value_state NOT IN ('value', 'explicit_null')
       OR v_observation.normalized_value IS DISTINCT FROM v_decision.resolved_value THEN
      RAISE EXCEPTION 'selected observation must support the resolved value';
    END IF;
    IF v_decision.reliability = 'OFFICIAL'
       AND v_observation.source_kind <> 'official' THEN
      RAISE EXCEPTION 'OFFICIAL decision can select only official observations';
    END IF;
    IF v_decision.reliability IN ('CONFIRMED', 'NON_OFFICIAL_TO_CONFIRM')
       AND v_observation.source_kind <> 'secondary' THEN
      RAISE EXCEPTION 'secondary reliability decision can select only secondary observations';
    END IF;
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION private.validate_resolution_decision_evidence()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_decision_id uuid;
  v_decision private.resolution_decisions%ROWTYPE;
  v_selected_count bigint;
  v_selected_source_count bigint;
  v_selected_kind_count bigint;
BEGIN
  v_decision_id := NEW.decision_id;

  SELECT * INTO v_decision
    FROM private.resolution_decisions
    WHERE decision_id = v_decision_id;
  IF NOT FOUND THEN
    RETURN NULL;
  END IF;

  SELECT count(*),
         count(DISTINCT observation.source_id),
         count(*) FILTER (
           WHERE (v_decision.reliability = 'OFFICIAL' AND observation.source_kind = 'official')
              OR (v_decision.reliability IN ('CONFIRMED', 'NON_OFFICIAL_TO_CONFIRM')
                  AND observation.source_kind = 'secondary')
         )
    INTO v_selected_count, v_selected_source_count, v_selected_kind_count
    FROM private.resolution_decision_observations AS link
    JOIN private.source_observations AS observation
      ON observation.observation_id = link.observation_id
    WHERE link.decision_id = v_decision_id
      AND link.relation = 'selected';

  IF v_decision.status <> 'RESOLVED' THEN
    IF v_selected_count <> 0 THEN
      RAISE EXCEPTION 'non-resolved decision cannot have selected observations';
    END IF;
    RETURN NULL;
  END IF;

  IF v_selected_count = 0 OR v_selected_kind_count <> v_selected_count THEN
    RAISE EXCEPTION 'resolved decision must have selected observations matching its reliability';
  END IF;

  IF v_decision.reliability = 'CONFIRMED' THEN
    IF v_selected_source_count < 2 THEN
      RAISE EXCEPTION 'CONFIRMED decision requires at least two distinct secondary sources';
    END IF;
    IF EXISTS (
      SELECT 1
        FROM (
          SELECT DISTINCT observation.source_id
            FROM private.resolution_decision_observations AS link
            JOIN private.source_observations AS observation
              ON observation.observation_id = link.observation_id
            WHERE link.decision_id = v_decision_id
              AND link.relation = 'selected'
        ) AS source_a
        JOIN (
          SELECT DISTINCT observation.source_id
            FROM private.resolution_decision_observations AS link
            JOIN private.source_observations AS observation
              ON observation.observation_id = link.observation_id
            WHERE link.decision_id = v_decision_id
              AND link.relation = 'selected'
        ) AS source_b ON source_a.source_id < source_b.source_id
        WHERE NOT EXISTS (
          SELECT 1
            FROM private.current_source_lineages AS lineage
            WHERE lineage.source_a_id = source_a.source_id
              AND lineage.source_b_id = source_b.source_id
              AND lineage.field_path = v_decision.field_path
              AND lineage.relationship = 'independent'
        )
    ) THEN
      RAISE EXCEPTION 'CONFIRMED decision requires proven field-scoped independence for every selected source pair';
    END IF;

    -- Keep SQL acceptance aligned with the resolver: a global or field-scoped
    -- unknown/same-origin claim invalidates a field-specific independence claim.
    IF EXISTS (
      SELECT 1
        FROM (
          SELECT DISTINCT observation.source_id
            FROM private.resolution_decision_observations AS link
            JOIN private.source_observations AS observation
              ON observation.observation_id = link.observation_id
            WHERE link.decision_id = v_decision_id AND link.relation = 'selected'
        ) AS source_a
        JOIN (
          SELECT DISTINCT observation.source_id
            FROM private.resolution_decision_observations AS link
            JOIN private.source_observations AS observation
              ON observation.observation_id = link.observation_id
            WHERE link.decision_id = v_decision_id AND link.relation = 'selected'
        ) AS source_b ON source_a.source_id < source_b.source_id
        JOIN private.current_source_lineages AS lineage
          ON lineage.source_a_id = source_a.source_id
         AND lineage.source_b_id = source_b.source_id
        WHERE lineage.relationship IN ('same_origin', 'unknown')
          AND (lineage.field_path IS NULL OR lineage.field_path = v_decision.field_path)
    ) THEN
      RAISE EXCEPTION 'CONFIRMED decision conflicts with a current unknown or same-origin lineage claim';
    END IF;
  END IF;
  RETURN NULL;
END;
$$;

CREATE TRIGGER resolution_decisions_validate_chain
  BEFORE INSERT ON private.resolution_decisions
  FOR EACH ROW EXECUTE FUNCTION private.validate_resolution_decision_chain();
CREATE TRIGGER resolution_decision_observations_validate
  BEFORE INSERT ON private.resolution_decision_observations
  FOR EACH ROW EXECUTE FUNCTION private.validate_resolution_decision_observation();

-- Deferred checks see the complete decision plus all observation links at commit.
CREATE CONSTRAINT TRIGGER resolution_decisions_validate_evidence
  AFTER INSERT ON private.resolution_decisions
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION private.validate_resolution_decision_evidence();
CREATE CONSTRAINT TRIGGER resolution_decision_observations_validate_evidence
  AFTER INSERT ON private.resolution_decision_observations
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION private.validate_resolution_decision_evidence();

REVOKE ALL ON FUNCTION private.validate_resolution_decision_chain(),
  private.validate_resolution_decision_observation(),
  private.validate_resolution_decision_evidence()
  FROM PUBLIC, anon, authenticated, service_role;

CREATE VIEW private.current_resolution_decisions
WITH (security_invoker = true)
AS
SELECT
  decision.decision_id,
  decision.canonical_entity_id,
  decision.field_path,
  decision.status,
  decision.reliability,
  decision.resolved_value,
  decision.reason_codes,
  decision.rule_version,
  decision.decided_at,
  decision.supersedes_decision_id,
  CASE
    WHEN decision.status <> 'RESOLVED' THEN true
    WHEN NOT EXISTS (
      SELECT 1
      FROM private.resolution_decision_observations AS selected_link
      WHERE selected_link.decision_id = decision.decision_id
        AND selected_link.relation = 'selected'
    ) THEN false
    WHEN EXISTS (
      SELECT 1
      FROM private.resolution_decision_observations AS selected_link
      JOIN private.source_observations AS observation
        ON observation.observation_id = selected_link.observation_id
      WHERE selected_link.decision_id = decision.decision_id
        AND selected_link.relation = 'selected'
        AND NOT EXISTS (
          SELECT 1
          FROM private.current_identity_links AS identity_link
          WHERE identity_link.source_id = observation.source_id
            AND identity_link.entity_type = observation.entity_type
            AND identity_link.external_id = observation.external_id
            AND identity_link.organization_scope
                  IS NOT DISTINCT FROM observation.organization_scope
            AND identity_link.status = 'verified'
            AND identity_link.canonical_entity_id = decision.canonical_entity_id
        )
    ) THEN false
    WHEN decision.reliability = 'CONFIRMED' AND EXISTS (
      SELECT 1
      FROM private.resolution_decision_observations AS link_a
      JOIN private.source_observations AS observation_a
        ON observation_a.observation_id = link_a.observation_id
      JOIN private.resolution_decision_observations AS link_b
        ON link_b.decision_id = link_a.decision_id
       AND link_b.relation = 'selected'
      JOIN private.source_observations AS observation_b
        ON observation_b.observation_id = link_b.observation_id
      WHERE link_a.decision_id = decision.decision_id
        AND link_a.relation = 'selected'
        AND observation_a.source_id < observation_b.source_id
        AND (
          NOT EXISTS (
            SELECT 1
            FROM private.current_source_lineages AS independent_lineage
            WHERE independent_lineage.source_a_id = observation_a.source_id
              AND independent_lineage.source_b_id = observation_b.source_id
              AND independent_lineage.field_path = decision.field_path
              AND independent_lineage.relationship = 'independent'
          )
          OR EXISTS (
            SELECT 1
            FROM private.current_source_lineages AS conflicting_lineage
            WHERE conflicting_lineage.source_a_id = observation_a.source_id
              AND conflicting_lineage.source_b_id = observation_b.source_id
              AND conflicting_lineage.relationship IN ('same_origin', 'unknown')
              AND (
                conflicting_lineage.field_path IS NULL
                OR conflicting_lineage.field_path = decision.field_path
              )
          )
        )
    ) THEN false
    ELSE true
  END AS evidence_is_current
FROM (
  SELECT DISTINCT ON (canonical_entity_id, field_path) *
  FROM private.resolution_decisions
  ORDER BY canonical_entity_id, field_path, decided_at DESC, decision_id DESC
) AS decision;

CREATE VIEW private.current_resolution_decision_observations
WITH (security_invoker = true)
AS
SELECT
  current_decision.decision_id,
  current_decision.canonical_entity_id,
  current_decision.field_path,
  current_decision.evidence_is_current,
  link.observation_id,
  link.relation,
  link.position,
  observation.source_id,
  observation.source_kind,
  observation.external_id,
  observation.raw_value,
  observation.normalized_value,
  observation.value_state,
  observation.observed_at,
  observation.evidence,
  EXISTS (
    SELECT 1
    FROM private.current_identity_links AS identity_link
    WHERE identity_link.source_id = observation.source_id
      AND identity_link.entity_type = observation.entity_type
      AND identity_link.external_id = observation.external_id
      AND identity_link.organization_scope
            IS NOT DISTINCT FROM observation.organization_scope
      AND identity_link.status = 'verified'
      AND identity_link.canonical_entity_id = current_decision.canonical_entity_id
  ) AS identity_is_current
FROM private.current_resolution_decisions AS current_decision
JOIN private.resolution_decision_observations AS link
  ON link.decision_id = current_decision.decision_id
JOIN private.source_observations AS observation
  ON observation.observation_id = link.observation_id;

REVOKE ALL ON private.current_resolution_decisions,
  private.current_resolution_decision_observations
  FROM PUBLIC, anon, authenticated;
GRANT SELECT ON private.current_resolution_decisions,
  private.current_resolution_decision_observations TO service_role;

-- Deterministic contract tests. All records below are synthetic.
INSERT INTO private.canonical_entities (id, entity_type) VALUES
  ('30000000-0000-0000-0000-000000000001', 'event'),
  ('30000000-0000-0000-0000-000000000002', 'event'),
  ('30000000-0000-0000-0000-000000000003', 'event'),
  ('30000000-0000-0000-0000-000000000004', 'fighter');

INSERT INTO private.identity_link_decisions (
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version, decided_at
) VALUES
  ('30000000-0000-0000-0000-000000000011', 'official_ufc', 'event', 'evt-1', 'ufc',
   '30000000-0000-0000-0000-000000000001', 'verified', 'stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:official-event-1"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z'),
  ('30000000-0000-0000-0000-000000000012', 'secondary_calendar', 'event', 'evt-1b', 'ufc',
   '30000000-0000-0000-0000-000000000001', 'verified', 'stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:secondary-event-1"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z'),
  ('30000000-0000-0000-0000-000000000013', 'secondary_a', 'event', 'evt-2a', 'ufc',
   '30000000-0000-0000-0000-000000000002', 'verified', 'stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:secondary-a-event-2"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z'),
  ('30000000-0000-0000-0000-000000000014', 'secondary_b', 'event', 'evt-2b', 'ufc',
   '30000000-0000-0000-0000-000000000002', 'verified', 'stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:secondary-b-event-2"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z'),
  ('30000000-0000-0000-0000-000000000015', 'secondary_calendar', 'event', 'evt-3', 'ufc',
   '30000000-0000-0000-0000-000000000003', 'verified', 'stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:secondary-event-3"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z'),
  ('30000000-0000-0000-0000-000000000016', 'secondary_c', 'event', 'evt-2c', 'ufc',
   '30000000-0000-0000-0000-000000000002', 'verified', 'stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:secondary-c-event-2"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z'),
  ('30000000-0000-0000-0000-000000000017', 'secondary_unverified', 'event', 'evt-3-unverified', 'ufc',
   '30000000-0000-0000-0000-000000000003', 'candidate', 'provider_observation_candidate',
   '{"kind":"provider_attribution","reference":"fixture:unverified-identity"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z'),
  ('30000000-0000-0000-0000-000000000018', 'secondary_c', 'fighter', 'fighter-1', 'ufc',
   '30000000-0000-0000-0000-000000000004', 'verified', 'stable_external_id_mapping',
   '{"kind":"direct_source_comparison","reference":"fixture:verified-fighter-identity"}',
   'identity-rules-0.1.1', '2026-12-28T10:00:00Z');

INSERT INTO private.source_lineages (
  lineage_decision_id, source_a_id, source_b_id, relationship, field_path,
  basis, evidence, decided_at
) VALUES (
  '30000000-0000-0000-0000-000000000021', 'secondary_a', 'secondary_b',
  'independent', 'event.date', 'direct_source_comparison',
  '{"kind":"direct_source_comparison","reference":"fixture:independent-secondary-dates"}',
  '2026-12-28T10:00:00Z'
);

INSERT INTO private.source_collections (
  collection_id, source_id, source_kind, contract_version, connector_version,
  started_at, finished_at, status, coverage, scope, field_coverage,
  counters, pagination, errors, warnings, metadata
) VALUES
  ('30000000-0000-0000-0000-000000000031', 'official_ufc', 'official', '1.0-draft', 'fixture-1',
   '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z', 'success', 'complete',
   '{"organization":"ufc"}', '{}', '{}', '{}', '[]', '[]', '{}'),
  ('30000000-0000-0000-0000-000000000032', 'secondary_calendar', 'secondary', '1.0-draft', 'fixture-1',
   '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z', 'success', 'complete',
   '{"organization":"ufc"}', '{}', '{}', '{}', '[]', '[]', '{}'),
  ('30000000-0000-0000-0000-000000000033', 'secondary_a', 'secondary', '1.0-draft', 'fixture-1',
   '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z', 'success', 'complete',
   '{"organization":"ufc"}', '{}', '{}', '{}', '[]', '[]', '{}'),
  ('30000000-0000-0000-0000-000000000034', 'secondary_b', 'secondary', '1.0-draft', 'fixture-1',
   '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z', 'success', 'complete',
   '{"organization":"ufc"}', '{}', '{}', '{}', '[]', '[]', '{}'),
  ('30000000-0000-0000-0000-000000000035', 'secondary_calendar', 'secondary', '1.0-draft', 'fixture-1',
   '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z', 'success', 'complete',
   '{"organization":"ufc"}', '{}', '{}', '{}', '[]', '[]', '{}'),
  ('30000000-0000-0000-0000-000000000036', 'secondary_c', 'secondary', '1.0-draft', 'fixture-1',
   '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z', 'success', 'complete',
   '{"organization":"ufc"}', '{}', '{}', '{}', '[]', '[]', '{}'),
  ('30000000-0000-0000-0000-000000000037', 'secondary_unverified', 'secondary', '1.0-draft', 'fixture-1',
   '2026-12-28T10:00:00Z', '2026-12-28T10:00:01Z', 'success', 'complete',
   '{"organization":"ufc"}', '{}', '{}', '{}', '[]', '[]', '{}');

INSERT INTO private.source_observations (
  observation_id, collection_id, observation_kind, contract_version,
  source_id, source_kind, entity_type, external_id, organization_scope,
  local_entity_id, field_path, raw_value, normalized_value, value_state,
  observed_at, evidence
) VALUES
  ('fixture-official-event-date', '30000000-0000-0000-0000-000000000031',
   'field_value', '1.0-draft', 'official_ufc', 'official', 'event', 'evt-1', 'ufc',
   NULL, 'event.date', '"2027-01-10"', '"2027-01-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:official-date"}'),
  ('fixture-secondary-event-date', '30000000-0000-0000-0000-000000000032',
   'field_value', '1.0-draft', 'secondary_calendar', 'secondary', 'event', 'evt-1b', 'ufc',
   NULL, 'event.date', '"2027-01-11"', '"2027-01-11"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:secondary-date"}'),
  ('fixture-secondary-a-event-date', '30000000-0000-0000-0000-000000000033',
   'field_value', '1.0-draft', 'secondary_a', 'secondary', 'event', 'evt-2a', 'ufc',
   NULL, 'event.date', '"2027-02-10"', '"2027-02-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:secondary-a-date"}'),
  ('fixture-secondary-b-event-date', '30000000-0000-0000-0000-000000000034',
   'field_value', '1.0-draft', 'secondary_b', 'secondary', 'event', 'evt-2b', 'ufc',
   NULL, 'event.date', '"2027-02-10"', '"2027-02-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:secondary-b-date"}'),
  ('fixture-secondary-event-3-date', '30000000-0000-0000-0000-000000000035',
   'field_value', '1.0-draft', 'secondary_calendar', 'secondary', 'event', 'evt-3', 'ufc',
   NULL, 'event.date', '"2027-03-10"', '"2027-03-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:secondary-event-3-date"}'),
  ('fixture-official-event-date-updated', '30000000-0000-0000-0000-000000000031',
   'field_value', '1.0-draft', 'official_ufc', 'official', 'event', 'evt-1', 'ufc',
   NULL, 'event.date', '"2027-01-12"', '"2027-01-12"', 'value',
   '2026-12-28T12:00:00Z', '{"reference":"fixture:official-date-update"}'),
  ('fixture-secondary-c-event-date', '30000000-0000-0000-0000-000000000036',
   'field_value', '1.0-draft', 'secondary_c', 'secondary', 'event', 'evt-2c', 'ufc',
   NULL, 'event.date', '"2027-02-10"', '"2027-02-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:secondary-c-date"}'),
  ('fixture-secondary-a-event-date-duplicate', '30000000-0000-0000-0000-000000000033',
   'field_value', '1.0-draft', 'secondary_a', 'secondary', 'event', 'evt-2a', 'ufc',
   NULL, 'event.date', '"2027-02-10"', '"2027-02-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:secondary-a-date-duplicate"}'),
  ('fixture-secondary-event-venue', '30000000-0000-0000-0000-000000000035',
   'field_value', '1.0-draft', 'secondary_calendar', 'secondary', 'event', 'evt-3', 'ufc',
   NULL, 'event.venue', '"Arena"', '"Arena"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:secondary-event-venue"}'),
  ('fixture-wrong-entity-type', '30000000-0000-0000-0000-000000000036',
   'field_value', '1.0-draft', 'secondary_c', 'secondary', 'fighter', 'fighter-1', 'ufc',
   NULL, 'event.date', '"2027-03-10"', '"2027-03-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:wrong-entity-type"}'),
  ('fixture-unverified-event-date', '30000000-0000-0000-0000-000000000037',
   'field_value', '1.0-draft', 'secondary_unverified', 'secondary', 'event', 'evt-3-unverified', 'ufc',
   NULL, 'event.date', '"2027-03-10"', '"2027-03-10"', 'value',
   '2026-12-28T10:00:00Z', '{"reference":"fixture:unverified-event-date"}');

SET ROLE service_role;

INSERT INTO private.resolution_decisions (
  decision_id, canonical_entity_id, field_path, status, reliability,
  resolved_value, reason_codes, rule_version, decided_at
) VALUES (
  '30000000-0000-0000-0000-000000000101',
  '30000000-0000-0000-0000-000000000001', 'event.date', 'RESOLVED',
  'OFFICIAL', '"2027-01-10"', ARRAY['OFFICIAL_SOURCE_PRIORITY'],
  'resolution-rules-0.1.0', '2026-12-28T11:00:00Z'
);

INSERT INTO private.resolution_decision_observations
  (decision_id, observation_id, relation, position)
VALUES
  ('30000000-0000-0000-0000-000000000101', 'fixture-official-event-date', 'selected', 1),
  ('30000000-0000-0000-0000-000000000101', 'fixture-secondary-event-date', 'alternative', 1);

-- A confirmed secondary value requires two distinct sources and a proven,
-- field-scoped independent lineage between every selected source pair.
INSERT INTO private.resolution_decisions (
  decision_id, canonical_entity_id, field_path, status, reliability,
  resolved_value, reason_codes, rule_version, decided_at
) VALUES (
  '30000000-0000-0000-0000-000000000102',
  '30000000-0000-0000-0000-000000000002', 'event.date', 'RESOLVED',
  'CONFIRMED', '"2027-02-10"', ARRAY['INDEPENDENT_SECONDARY_CONFIRMATION'],
  'resolution-rules-0.1.0', '2026-12-28T11:00:00Z'
);
INSERT INTO private.resolution_decision_observations
  (decision_id, observation_id, relation, position)
VALUES
  ('30000000-0000-0000-0000-000000000102', 'fixture-secondary-a-event-date', 'selected', 1),
  ('30000000-0000-0000-0000-000000000102', 'fixture-secondary-b-event-date', 'selected', 2);

-- A single secondary source may resolve a field, but remains explicitly
-- non-official and to be confirmed.
INSERT INTO private.resolution_decisions (
  decision_id, canonical_entity_id, field_path, status, reliability,
  resolved_value, reason_codes, rule_version, decided_at
) VALUES (
  '30000000-0000-0000-0000-000000000103',
  '30000000-0000-0000-0000-000000000003', 'event.date', 'RESOLVED',
  'NON_OFFICIAL_TO_CONFIRM', '"2027-03-10"', ARRAY['SECONDARY_FALLBACK'],
  'resolution-rules-0.1.0', '2026-12-28T11:00:00Z'
);
INSERT INTO private.resolution_decision_observations
  (decision_id, observation_id, relation, position)
VALUES
  ('30000000-0000-0000-0000-000000000103', 'fixture-secondary-event-3-date', 'selected', 1);

-- A later decision supersedes the earlier snapshot without changing it.
INSERT INTO private.resolution_decisions (
  decision_id, canonical_entity_id, field_path, status, reliability,
  resolved_value, reason_codes, rule_version, decided_at, supersedes_decision_id
) VALUES (
  '30000000-0000-0000-0000-000000000104',
  '30000000-0000-0000-0000-000000000001', 'event.date', 'RESOLVED',
  'OFFICIAL', '"2027-01-12"', ARRAY['OFFICIAL_SOURCE_UPDATED'],
  'resolution-rules-0.1.1', '2026-12-28T12:00:00Z',
  '30000000-0000-0000-0000-000000000101'
);
INSERT INTO private.resolution_decision_observations
  (decision_id, observation_id, relation, position)
VALUES
  ('30000000-0000-0000-0000-000000000104', 'fixture-official-event-date-updated', 'selected', 1);

INSERT INTO private.resolution_decisions (
  decision_id, canonical_entity_id, field_path, status, reliability,
  resolved_value, reason_codes, rule_version, decided_at
) VALUES (
  '30000000-0000-0000-0000-000000000105',
  '30000000-0000-0000-0000-000000000001', 'event.venue', 'AMBIGUOUS',
  NULL, NULL, ARRAY['IDENTITY_OR_VALUE_AMBIGUOUS'],
  'resolution-rules-0.1.0', '2026-12-28T12:00:00Z'
);

DO $phase3_main$
DECLARE
  v_count integer;
  v_failed boolean;
  v_evidence_current boolean;
BEGIN
  SELECT evidence_is_current INTO v_evidence_current
    FROM private.current_resolution_decisions
    WHERE decision_id = '30000000-0000-0000-0000-000000000104';
  IF v_evidence_current IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'seeded official decision should begin with current evidence';
  END IF;

  SELECT evidence_is_current INTO v_evidence_current
    FROM private.current_resolution_decisions
    WHERE decision_id = '30000000-0000-0000-0000-000000000102';
  IF v_evidence_current IS DISTINCT FROM true THEN
    RAISE EXCEPTION 'seeded confirmed decision should begin with current identity and lineage evidence';
  END IF;

  SELECT count(*) INTO v_count
    FROM private.current_resolution_decisions
    WHERE canonical_entity_id = '30000000-0000-0000-0000-000000000001'
      AND field_path = 'event.date'
      AND decision_id = '30000000-0000-0000-0000-000000000104'
      AND resolved_value = '"2027-01-12"';
  IF v_count <> 1 THEN
    RAISE EXCEPTION 'current decision view did not select the latest field decision';
  END IF;

  SELECT count(*) INTO v_count
    FROM private.resolution_decisions
    WHERE canonical_entity_id = '30000000-0000-0000-0000-000000000001'
      AND field_path = 'event.date';
  IF v_count <> 2 THEN
    RAISE EXCEPTION 'previous resolution decision was not preserved';
  END IF;

  SELECT count(*) INTO v_count
    FROM private.current_resolution_decision_observations
    WHERE decision_id = '30000000-0000-0000-0000-000000000104'
      AND relation = 'selected';
  IF v_count <> 1 THEN
    RAISE EXCEPTION 'current decision observation view did not expose selected provenance';
  END IF;

  SELECT count(*) INTO v_count
    FROM private.current_resolution_decisions
    WHERE canonical_entity_id = '30000000-0000-0000-0000-000000000001'
      AND field_path = 'event.venue' AND status = 'AMBIGUOUS'
      AND resolved_value IS NULL AND reliability IS NULL;
  IF v_count <> 1 THEN
    RAISE EXCEPTION 'ambiguous decision was not retained without a selected value';
  END IF;

  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decision_observations
      (decision_id, observation_id, relation, position)
    VALUES
      ('30000000-0000-0000-0000-000000000104',
       'fixture-secondary-event-date', 'selected', 2);
  EXCEPTION WHEN SQLSTATE 'P0001' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'observation with a different value/source identity was accepted as selected';
  END IF;

  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at,
      supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000106',
      '30000000-0000-0000-0000-000000000002', 'event.date', 'RESOLVED',
      'CONFIRMED', '"2027-02-10"', ARRAY['UNPROVEN_INDEPENDENCE'],
      'resolution-rules-0.1.0', '2026-12-28T13:00:00Z',
      '30000000-0000-0000-0000-000000000102'
    );
    INSERT INTO private.resolution_decision_observations
      (decision_id, observation_id, relation, position)
    VALUES
      ('30000000-0000-0000-0000-000000000106',
       'fixture-secondary-a-event-date', 'selected', 1),
      ('30000000-0000-0000-0000-000000000106',
       'fixture-secondary-b-event-date', 'selected', 2),
      ('30000000-0000-0000-0000-000000000106',
       'fixture-secondary-c-event-date', 'selected', 3);
    SET CONSTRAINTS ALL IMMEDIATE;
  EXCEPTION WHEN SQLSTATE 'P0001' THEN
    v_failed := true;
    SET CONSTRAINTS ALL DEFERRED;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'CONFIRMED decision without pairwise independence for every selected source was accepted';
  END IF;

  -- A global unknown lineage contradicts the field-scoped independent claim.
  v_failed := false;
  BEGIN
    -- Flush earlier valid decisions before introducing a temporary conflicting lineage.
    SET CONSTRAINTS ALL IMMEDIATE;
    SET CONSTRAINTS ALL DEFERRED;
    INSERT INTO private.source_lineages (
      lineage_decision_id, source_a_id, source_b_id, relationship, field_path,
      basis, evidence, decided_at
    ) VALUES (
      '39000000-0000-0000-0000-000000000001', 'secondary_a', 'secondary_b',
      'unknown', NULL, 'not_assessed',
      '{"kind":"review_note","reference":"fixture:global-unknown-lineage"}',
      '2026-12-28T10:30:00Z'
    );
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at, supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000117',
      '30000000-0000-0000-0000-000000000002', 'event.date', 'RESOLVED',
      'CONFIRMED', '"2027-02-10"', ARRAY['GLOBAL_UNKNOWN_LINEAGE_CONFLICT'],
      'resolution-rules-0.1.0', '2026-12-28T16:00:00Z',
      '30000000-0000-0000-0000-000000000102'
    );
    INSERT INTO private.resolution_decision_observations (decision_id, observation_id, relation, position)
    VALUES
      ('30000000-0000-0000-0000-000000000117', 'fixture-secondary-a-event-date', 'selected', 1),
      ('30000000-0000-0000-0000-000000000117', 'fixture-secondary-b-event-date', 'selected', 2);
    SET CONSTRAINTS ALL IMMEDIATE;
  EXCEPTION WHEN SQLSTATE 'P0001' THEN
    v_failed := true;
    SET CONSTRAINTS ALL DEFERRED;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'field-scoped independence overrode a current global unknown lineage claim';
  END IF;

  -- Two observations from one provider are still only one source.
  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at,
      supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000116',
      '30000000-0000-0000-0000-000000000002', 'event.date', 'RESOLVED',
      'CONFIRMED', '"2027-02-10"', ARRAY['DUPLICATE_OBSERVATIONS_ONE_SOURCE'],
      'resolution-rules-0.1.0', '2026-12-28T15:00:00Z',
      '30000000-0000-0000-0000-000000000102'
    );
    INSERT INTO private.resolution_decision_observations
      (decision_id, observation_id, relation, position)
    VALUES
      ('30000000-0000-0000-0000-000000000116',
       'fixture-secondary-a-event-date', 'selected', 1),
      ('30000000-0000-0000-0000-000000000116',
       'fixture-secondary-a-event-date-duplicate', 'selected', 2);
    SET CONSTRAINTS ALL IMMEDIATE;
  EXCEPTION WHEN SQLSTATE 'P0001' THEN
    v_failed := true;
    SET CONSTRAINTS ALL DEFERRED;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'CONFIRMED decision using multiple observations from one source was accepted';
  END IF;

  -- A linked observation must match both the decision field and entity type.
  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at,
      supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000113',
      '30000000-0000-0000-0000-000000000001', 'event.venue', 'RESOLVED',
      'NON_OFFICIAL_TO_CONFIRM', '"Arena"', ARRAY['FIELD_MISMATCH_TEST'],
      'resolution-rules-0.1.0', '2026-12-28T15:10:00Z',
      '30000000-0000-0000-0000-000000000105'
    );
    INSERT INTO private.resolution_decision_observations
      (decision_id, observation_id, relation, position)
    VALUES
      ('30000000-0000-0000-0000-000000000113',
       'fixture-secondary-event-date', 'selected', 1);
  EXCEPTION WHEN SQLSTATE 'P0001' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'observation for a different field was accepted';
  END IF;

  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at,
      supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000114',
      '30000000-0000-0000-0000-000000000003', 'event.date', 'RESOLVED',
      'NON_OFFICIAL_TO_CONFIRM', '"2027-03-10"', ARRAY['ENTITY_TYPE_MISMATCH_TEST'],
      'resolution-rules-0.1.0', '2026-12-28T15:20:00Z',
      '30000000-0000-0000-0000-000000000103'
    );
    INSERT INTO private.resolution_decision_observations
      (decision_id, observation_id, relation, position)
    VALUES
      ('30000000-0000-0000-0000-000000000114',
       'fixture-wrong-entity-type', 'selected', 1);
  EXCEPTION WHEN SQLSTATE 'P0001' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'observation for a different entity type was accepted';
  END IF;

  -- A provider identity that is only a candidate cannot support a decision.
  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at,
      supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000115',
      '30000000-0000-0000-0000-000000000003', 'event.date', 'RESOLVED',
      'NON_OFFICIAL_TO_CONFIRM', '"2027-03-10"', ARRAY['UNVERIFIED_IDENTITY_TEST'],
      'resolution-rules-0.1.0', '2026-12-28T15:30:00Z',
      '30000000-0000-0000-0000-000000000103'
    );
    INSERT INTO private.resolution_decision_observations
      (decision_id, observation_id, relation, position)
    VALUES
      ('30000000-0000-0000-0000-000000000115',
       'fixture-unverified-event-date', 'selected', 1);
  EXCEPTION WHEN SQLSTATE 'P0001' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'observation without a verified current canonical identity was accepted';
  END IF;

  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at
    ) VALUES (
      '30000000-0000-0000-0000-000000000107',
      '30000000-0000-0000-0000-000000000003', 'event.venue', 'RESOLVED',
      'OFFICIAL', '"Arena"', ARRAY['MISSING_SELECTED_OBSERVATION'],
      'resolution-rules-0.1.0', '2026-12-28T13:00:00Z'
    );
    SET CONSTRAINTS ALL IMMEDIATE;
  EXCEPTION WHEN SQLSTATE 'P0001' THEN
    v_failed := true;
    SET CONSTRAINTS ALL DEFERRED;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'resolved decision without selected observation was accepted';
  END IF;

  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at,
      supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000108',
      '30000000-0000-0000-0000-000000000001', 'event.venue', 'AMBIGUOUS',
      NULL, NULL, ARRAY['INVALID_CHAIN'],
      'resolution-rules-0.1.0', '2026-12-28T13:00:00Z',
      '30000000-0000-0000-0000-000000000104'
    );
  EXCEPTION WHEN SQLSTATE 'P0001' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'decision superseding a different field was accepted';
  END IF;

  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at,
      supersedes_decision_id
    ) VALUES (
      '30000000-0000-0000-0000-000000000109',
      '30000000-0000-0000-0000-000000000001', 'event.date', 'RESOLVED',
      'OFFICIAL', '"2027-01-13"', ARRAY['FORK_ATTEMPT'],
      'resolution-rules-0.1.2', '2026-12-28T14:00:00Z',
      '30000000-0000-0000-0000-000000000101'
    );
  EXCEPTION WHEN unique_violation THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'forked resolution history was accepted';
  END IF;

  v_failed := false;
  BEGIN
    INSERT INTO private.resolution_decisions (
      decision_id, canonical_entity_id, field_path, status, reliability,
      resolved_value, reason_codes, rule_version, decided_at
    ) VALUES (
      '30000000-0000-0000-0000-000000000110',
      '30000000-0000-0000-0000-000000000001', 'event.date', 'UNKNOWN',
      NULL, NULL, ARRAY['DUPLICATE_ROOT_ATTEMPT'],
      'resolution-rules-0.1.2', '2026-12-28T14:00:00Z'
    );
  EXCEPTION WHEN unique_violation THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'duplicate resolution history root was accepted';
  END IF;

  -- Flush the deferred insertion-time validation while the original evidence
  -- is still current. The following lineage change models a later transaction.
  SET CONSTRAINTS ALL IMMEDIATE;
  SET CONSTRAINTS ALL DEFERRED;

  -- Replacing a field-scoped independent lineage with unknown must invalidate
  -- the existing CONFIRMED decision without mutating its append-only history.
  INSERT INTO private.source_lineages (
    lineage_decision_id, source_a_id, source_b_id, relationship, field_path,
    basis, evidence, decided_at, supersedes_decision_id
  ) VALUES (
    '30000000-0000-0000-0000-000000000022', 'secondary_a', 'secondary_b',
    'unknown', 'event.date', 'manual_review',
    '{"kind":"review_note","reference":"fixture:lineage-revoked"}',
    '2026-12-28T12:30:00Z', '30000000-0000-0000-0000-000000000021'
  );
  SELECT evidence_is_current INTO v_evidence_current
    FROM private.current_resolution_decisions
    WHERE decision_id = '30000000-0000-0000-0000-000000000102';
  IF v_evidence_current IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'CONFIRMED decision remained current after its independence evidence was revoked';
  END IF;

  -- Replacing the official source identity with rejected must also invalidate
  -- the latest decision that selected that observation.
  INSERT INTO private.identity_link_decisions (
    decision_id, source_id, entity_type, external_id, organization_scope,
    canonical_entity_id, status, basis, evidence, rule_version,
    decided_at, supersedes_decision_id
  ) VALUES (
    '30000000-0000-0000-0000-000000000019', 'official_ufc', 'event', 'evt-1', 'ufc',
    '30000000-0000-0000-0000-000000000001', 'rejected', 'manual_review',
    '{"kind":"review_note","reference":"fixture:official-identity-revoked"}',
    'identity-rules-0.1.2', '2026-12-28T12:40:00Z',
    '30000000-0000-0000-0000-000000000011'
  );
  SELECT evidence_is_current INTO v_evidence_current
    FROM private.current_resolution_decisions
    WHERE decision_id = '30000000-0000-0000-0000-000000000104';
  IF v_evidence_current IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'official decision remained current after its selected identity was rejected';
  END IF;

  SELECT identity_is_current INTO v_evidence_current
    FROM private.current_resolution_decision_observations
    WHERE decision_id = '30000000-0000-0000-0000-000000000104'
      AND observation_id = 'fixture-official-event-date-updated'
      AND relation = 'selected';
  IF v_evidence_current IS DISTINCT FROM false THEN
    RAISE EXCEPTION 'decision observation view did not expose the revoked selected identity';
  END IF;
END;
$phase3_main$;

RESET ROLE;

-- Public roles must not see the private decision tables or views.
SET ROLE anon;
DO $phase3_acl$
DECLARE
  v_decisions_oid oid;
  v_links_oid oid;
  v_current_decisions_oid oid;
  v_current_links_oid oid;
BEGIN
  SELECT relation.oid INTO v_decisions_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'resolution_decisions';
  SELECT relation.oid INTO v_links_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'resolution_decision_observations';
  SELECT relation.oid INTO v_current_decisions_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'current_resolution_decisions';
  SELECT relation.oid INTO v_current_links_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'current_resolution_decision_observations';
  IF has_table_privilege(current_user, v_decisions_oid, 'SELECT')
     OR has_table_privilege(current_user, v_decisions_oid, 'INSERT')
     OR has_table_privilege(current_user, v_links_oid, 'SELECT')
     OR has_table_privilege(current_user, v_links_oid, 'INSERT')
     OR has_table_privilege(current_user, v_current_decisions_oid, 'SELECT')
     OR has_table_privilege(current_user, v_current_links_oid, 'SELECT') THEN
    RAISE EXCEPTION 'anon unexpectedly has access to private resolution tables or views';
  END IF;
END;
$phase3_acl$;
RESET ROLE;

SET ROLE authenticated;
DO $phase3_acl$
DECLARE
  v_decisions_oid oid;
  v_links_oid oid;
  v_current_decisions_oid oid;
  v_current_links_oid oid;
BEGIN
  SELECT relation.oid INTO v_decisions_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'resolution_decisions';
  SELECT relation.oid INTO v_links_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'resolution_decision_observations';
  SELECT relation.oid INTO v_current_decisions_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'current_resolution_decisions';
  SELECT relation.oid INTO v_current_links_oid
    FROM pg_catalog.pg_class AS relation
    JOIN pg_catalog.pg_namespace AS namespace
      ON namespace.oid = relation.relnamespace
    WHERE namespace.nspname = 'private' AND relation.relname = 'current_resolution_decision_observations';
  IF has_table_privilege(current_user, v_decisions_oid, 'SELECT')
     OR has_table_privilege(current_user, v_decisions_oid, 'INSERT')
     OR has_table_privilege(current_user, v_links_oid, 'SELECT')
     OR has_table_privilege(current_user, v_links_oid, 'INSERT')
     OR has_table_privilege(current_user, v_current_decisions_oid, 'SELECT')
     OR has_table_privilege(current_user, v_current_links_oid, 'SELECT') THEN
    RAISE EXCEPTION 'authenticated unexpectedly has access to private resolution tables or views';
  END IF;
END;
$phase3_acl$;
RESET ROLE;

SET ROLE service_role;
DO $phase3_service_role$
BEGIN
  IF NOT has_schema_privilege(current_user, 'private', 'USAGE')
     OR NOT has_table_privilege(current_user, 'private.resolution_decisions', 'SELECT')
     OR NOT has_table_privilege(current_user, 'private.resolution_decisions', 'INSERT')
     OR has_table_privilege(current_user, 'private.resolution_decisions', 'UPDATE')
     OR has_table_privilege(current_user, 'private.resolution_decisions', 'DELETE')
     OR has_table_privilege(current_user, 'private.resolution_decisions', 'TRUNCATE')
     OR NOT has_table_privilege(current_user, 'private.resolution_decision_observations', 'SELECT')
     OR NOT has_table_privilege(current_user, 'private.resolution_decision_observations', 'INSERT')
     OR has_table_privilege(current_user, 'private.resolution_decision_observations', 'UPDATE')
     OR has_table_privilege(current_user, 'private.resolution_decision_observations', 'DELETE')
     OR has_table_privilege(current_user, 'private.resolution_decision_observations', 'TRUNCATE')
     OR NOT has_table_privilege(current_user, 'private.current_resolution_decisions', 'SELECT')
     OR NOT has_table_privilege(current_user, 'private.current_resolution_decision_observations', 'SELECT') THEN
    RAISE EXCEPTION 'service_role privileges are not minimal for both decision tables and read-only views';
  END IF;
END;
$phase3_service_role$;

DO $phase3_immutability$
DECLARE
  v_failed boolean;
BEGIN
  v_failed := false;
  BEGIN
    UPDATE private.resolution_decisions
      SET reason_codes = ARRAY['MUTATED']
      WHERE decision_id = '30000000-0000-0000-0000-000000000104';
  EXCEPTION WHEN SQLSTATE '42501' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'resolution decision UPDATE was accepted';
  END IF;

  v_failed := false;
  BEGIN
    DELETE FROM private.resolution_decisions
      WHERE decision_id = '30000000-0000-0000-0000-000000000104';
  EXCEPTION WHEN SQLSTATE '42501' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'resolution decision DELETE was accepted';
  END IF;

  v_failed := false;
  BEGIN
    TRUNCATE private.resolution_decisions;
  EXCEPTION WHEN SQLSTATE '42501' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'resolution decision TRUNCATE was accepted';
  END IF;

  v_failed := false;
  BEGIN
    UPDATE private.resolution_decision_observations
      SET position = 2
      WHERE decision_id = '30000000-0000-0000-0000-000000000104'
        AND observation_id = 'fixture-official-event-date-updated';
  EXCEPTION WHEN SQLSTATE '42501' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'resolution decision observation UPDATE was accepted';
  END IF;

  v_failed := false;
  BEGIN
    DELETE FROM private.resolution_decision_observations
      WHERE decision_id = '30000000-0000-0000-0000-000000000104';
  EXCEPTION WHEN SQLSTATE '42501' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'resolution decision observation DELETE was accepted';
  END IF;

  v_failed := false;
  BEGIN
    TRUNCATE private.resolution_decision_observations;
  EXCEPTION WHEN SQLSTATE '42501' THEN v_failed := true;
  END;
  IF NOT v_failed THEN
    RAISE EXCEPTION 'resolution decision observation TRUNCATE was accepted';
  END IF;
END;
$phase3_immutability$;
RESET ROLE;

SELECT 'Phase 3 resolution decision history tests passed.' AS result;

COMMIT;

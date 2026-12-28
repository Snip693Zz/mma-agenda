-- Registry Phase 3: immutable field-level resolution decision history.
-- Production DDL only.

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

-- Keep the latest decision for each field, but never imply that its
-- evidence remains valid merely because it was valid when inserted.
-- This flag is evaluated against the current identity and lineage histories.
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

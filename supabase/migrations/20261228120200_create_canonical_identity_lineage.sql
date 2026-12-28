-- Registry Phase 2: canonical identities and source lineage history.
-- Production DDL only.

CREATE TABLE private.canonical_entities (
  id uuid PRIMARY KEY,
  entity_type text NOT NULL CHECK (
    entity_type IN ('organization', 'event', 'card', 'fight', 'fighter')
  ),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE private.identity_link_decisions (
  decision_id uuid PRIMARY KEY,
  source_id text NOT NULL CHECK (btrim(source_id) <> ''),
  entity_type text NOT NULL CHECK (
    entity_type IN ('organization', 'event', 'card', 'fight', 'fighter')
  ),
  external_id text NOT NULL CHECK (btrim(external_id) <> ''),
  organization_scope text,
  canonical_entity_id uuid NOT NULL
    REFERENCES private.canonical_entities(id) ON DELETE RESTRICT,
  status text NOT NULL CHECK (
    status IN ('candidate', 'verified', 'rejected', 'redirected')
  ),
  basis text NOT NULL CHECK (btrim(basis) <> ''),
  evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence) = 'object'),
  rule_version text NOT NULL CHECK (btrim(rule_version) <> ''),
  redirect_target_source_id text,
  redirect_target_external_id text,
  redirect_target_organization_scope text,
  decided_at timestamptz NOT NULL DEFAULT now(),
  supersedes_decision_id uuid
    REFERENCES private.identity_link_decisions(decision_id) ON DELETE RESTRICT,
  CHECK (
    (status = 'redirected'
      AND redirect_target_source_id IS NOT NULL
      AND btrim(redirect_target_source_id) <> ''
      AND redirect_target_external_id IS NOT NULL
      AND btrim(redirect_target_external_id) <> '')
    OR
    (status <> 'redirected'
      AND redirect_target_source_id IS NULL
      AND redirect_target_external_id IS NULL
      AND redirect_target_organization_scope IS NULL)
  ),
  CHECK (
    status <> 'verified'
    OR (
      basis IN ('stable_external_id_mapping', 'verified_provider_relation')
      AND evidence ? 'kind'
      AND COALESCE(evidence ->> 'kind' IN ('provider_attribution', 'direct_source_comparison'), false)
      AND evidence ? 'reference'
      AND COALESCE(NULLIF(btrim(evidence ->> 'reference'), ''), '') <> ''
    )
  ),
  CHECK (
    redirect_target_source_id IS NULL OR redirect_target_source_id <> source_id
    OR redirect_target_external_id IS DISTINCT FROM external_id
  )
);

CREATE TABLE private.source_lineages (
  lineage_decision_id uuid PRIMARY KEY,
  source_a_id text NOT NULL CHECK (btrim(source_a_id) <> ''),
  source_b_id text NOT NULL CHECK (btrim(source_b_id) <> ''),
  relationship text NOT NULL CHECK (
    relationship IN ('independent', 'same_origin', 'unknown')
  ),
  field_path text,
  upstream_source_id text,
  basis text NOT NULL CHECK (btrim(basis) <> ''),
  evidence jsonb NOT NULL CHECK (jsonb_typeof(evidence) = 'object'),
  decided_at timestamptz NOT NULL DEFAULT now(),
  supersedes_decision_id uuid
    REFERENCES private.source_lineages(lineage_decision_id) ON DELETE RESTRICT,
  CHECK (source_a_id < source_b_id),
  CHECK (relationship <> 'independent' OR (
    field_path IS NOT NULL AND btrim(field_path) <> ''
    AND evidence ? 'kind'
    AND evidence ->> 'kind' IN ('provider_attribution', 'direct_source_comparison')
    AND evidence ? 'reference'
    AND btrim(evidence ->> 'reference') <> ''
  )),
  CHECK (relationship <> 'same_origin' OR (
    upstream_source_id IS NOT NULL
    AND upstream_source_id IN (source_a_id, source_b_id)
    AND COALESCE(evidence ->> 'kind' IN ('shared_origin_documentation', 'provider_attribution'), false)
    AND COALESCE(NULLIF(btrim(evidence ->> 'reference'), ''), '') <> ''
  )),
  CHECK (upstream_source_id IS NULL OR btrim(upstream_source_id) <> '')
);

CREATE INDEX identity_link_external_lookup_idx
  ON private.identity_link_decisions
    (source_id, entity_type, organization_scope, external_id, decided_at DESC);
CREATE INDEX identity_link_canonical_lookup_idx
  ON private.identity_link_decisions (canonical_entity_id, decided_at DESC);
CREATE INDEX source_lineage_pair_lookup_idx
  ON private.source_lineages (source_a_id, source_b_id, field_path, decided_at DESC);

-- Each history is a single, explicit supersession chain; forks are rejected.
CREATE UNIQUE INDEX identity_link_one_root_idx
  ON private.identity_link_decisions (source_id, entity_type, organization_scope, external_id)
  NULLS NOT DISTINCT
  WHERE supersedes_decision_id IS NULL;
CREATE UNIQUE INDEX source_lineage_one_root_idx
  ON private.source_lineages (source_a_id, source_b_id, field_path)
  NULLS NOT DISTINCT
  WHERE supersedes_decision_id IS NULL;
CREATE UNIQUE INDEX identity_link_one_successor_idx
  ON private.identity_link_decisions (supersedes_decision_id)
  WHERE supersedes_decision_id IS NOT NULL;
CREATE UNIQUE INDEX source_lineage_one_successor_idx
  ON private.source_lineages (supersedes_decision_id)
  WHERE supersedes_decision_id IS NOT NULL;

ALTER TABLE private.canonical_entities ENABLE ROW LEVEL SECURITY;
ALTER TABLE private.identity_link_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE private.source_lineages ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON private.canonical_entities, private.identity_link_decisions, private.source_lineages
  FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON private.canonical_entities, private.identity_link_decisions, private.source_lineages
  TO service_role;
REVOKE UPDATE, DELETE, TRUNCATE ON private.canonical_entities, private.identity_link_decisions, private.source_lineages
  FROM service_role;

CREATE TRIGGER canonical_entities_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.canonical_entities
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER canonical_entities_no_truncate
  BEFORE TRUNCATE ON private.canonical_entities
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER identity_link_decisions_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.identity_link_decisions
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER identity_link_decisions_no_truncate
  BEFORE TRUNCATE ON private.identity_link_decisions
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER source_lineages_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.source_lineages
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER source_lineages_no_truncate
  BEFORE TRUNCATE ON private.source_lineages
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();

CREATE FUNCTION private.validate_identity_entity_type()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_entity_type text;
BEGIN
  SELECT entity_type INTO v_entity_type
    FROM private.canonical_entities
    WHERE id = NEW.canonical_entity_id;
  IF v_entity_type IS DISTINCT FROM NEW.entity_type THEN
    RAISE EXCEPTION 'identity link entity_type must match canonical entity_type';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER identity_link_decisions_validate_entity_type
  BEFORE INSERT ON private.identity_link_decisions
  FOR EACH ROW EXECUTE FUNCTION private.validate_identity_entity_type();

REVOKE ALL ON FUNCTION private.validate_identity_entity_type()
  FROM PUBLIC, anon, authenticated, service_role;

CREATE FUNCTION private.validate_identity_decision_chain()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_previous private.identity_link_decisions%ROWTYPE;
BEGIN
  IF NEW.supersedes_decision_id IS NULL THEN
    RETURN NEW;
  END IF;
  IF NEW.supersedes_decision_id = NEW.decision_id THEN
    RAISE EXCEPTION 'identity decision cannot supersede itself';
  END IF;
  SELECT * INTO v_previous
    FROM private.identity_link_decisions
    WHERE decision_id = NEW.supersedes_decision_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'superseded identity decision does not exist';
  END IF;
  IF ROW(NEW.source_id, NEW.entity_type, NEW.external_id, NEW.organization_scope)
     IS DISTINCT FROM
     ROW(v_previous.source_id, v_previous.entity_type, v_previous.external_id, v_previous.organization_scope) THEN
    RAISE EXCEPTION 'identity decision can supersede only the same external identity key';
  END IF;
  IF NEW.decided_at <= v_previous.decided_at THEN
    RAISE EXCEPTION 'superseding identity decision must be later';
  END IF;
  RETURN NEW;
END;
$$;

CREATE FUNCTION private.validate_source_lineage_chain()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_previous private.source_lineages%ROWTYPE;
BEGIN
  IF NEW.supersedes_decision_id IS NULL THEN
    RETURN NEW;
  END IF;
  IF NEW.supersedes_decision_id = NEW.lineage_decision_id THEN
    RAISE EXCEPTION 'source lineage decision cannot supersede itself';
  END IF;
  SELECT * INTO v_previous
    FROM private.source_lineages
    WHERE lineage_decision_id = NEW.supersedes_decision_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'superseded source lineage decision does not exist';
  END IF;
  IF ROW(NEW.source_a_id, NEW.source_b_id, NEW.field_path)
     IS DISTINCT FROM
     ROW(v_previous.source_a_id, v_previous.source_b_id, v_previous.field_path) THEN
    RAISE EXCEPTION 'source lineage decision can supersede only the same source pair and field scope';
  END IF;
  IF NEW.decided_at <= v_previous.decided_at THEN
    RAISE EXCEPTION 'superseding source lineage decision must be later';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER identity_link_decisions_validate_chain
  BEFORE INSERT ON private.identity_link_decisions
  FOR EACH ROW EXECUTE FUNCTION private.validate_identity_decision_chain();
CREATE TRIGGER source_lineages_validate_chain
  BEFORE INSERT ON private.source_lineages
  FOR EACH ROW EXECUTE FUNCTION private.validate_source_lineage_chain();

REVOKE ALL ON FUNCTION private.validate_identity_decision_chain()
  FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION private.validate_source_lineage_chain()
  FROM PUBLIC, anon, authenticated, service_role;

CREATE VIEW private.current_identity_links
WITH (security_invoker = true)
AS
SELECT DISTINCT ON (source_id, entity_type, organization_scope, external_id)
  decision_id, source_id, entity_type, external_id, organization_scope,
  canonical_entity_id, status, basis, evidence, rule_version,
  redirect_target_source_id, redirect_target_external_id,
  redirect_target_organization_scope, decided_at, supersedes_decision_id
FROM private.identity_link_decisions
ORDER BY source_id, entity_type, organization_scope, external_id,
         decided_at DESC, decision_id DESC;

CREATE VIEW private.current_source_lineages
WITH (security_invoker = true)
AS
SELECT DISTINCT ON (source_a_id, source_b_id, field_path)
  lineage_decision_id, source_a_id, source_b_id, relationship, field_path,
  upstream_source_id, basis, evidence, decided_at, supersedes_decision_id
FROM private.source_lineages
ORDER BY source_a_id, source_b_id, field_path,
         decided_at DESC, lineage_decision_id DESC;

REVOKE ALL ON private.current_identity_links, private.current_source_lineages
  FROM PUBLIC, anon, authenticated;
GRANT SELECT ON private.current_identity_links, private.current_source_lineages TO service_role;

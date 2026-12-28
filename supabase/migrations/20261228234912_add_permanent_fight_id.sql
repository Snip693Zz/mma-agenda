-- PR1: stable public fight identity and canonical-to-public projections.
-- This migration is additive: the historical composite primary key remains unchanged.
-- It is intended for migration replay and review only; it is not applied to hosted Supabase.

ALTER TABLE public.fights
  ADD COLUMN fight_id uuid NOT NULL DEFAULT pg_catalog.gen_random_uuid();

ALTER TABLE public.fights
  ADD CONSTRAINT fights_fight_id_key UNIQUE (fight_id);

COMMENT ON COLUMN public.fights.fight_id IS
  'Permanent row identity independent of event/card/fight positions. Never change after insertion.';

CREATE FUNCTION private.reject_fight_id_change()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
BEGIN
  IF NEW.fight_id IS DISTINCT FROM OLD.fight_id THEN
    RAISE EXCEPTION 'fight_id is immutable';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER fights_fight_id_immutable
  BEFORE UPDATE OF fight_id ON public.fights
  FOR EACH ROW EXECUTE FUNCTION private.reject_fight_id_change();

REVOKE ALL ON FUNCTION private.reject_fight_id_change()
  FROM PUBLIC, anon, authenticated, service_role;

CREATE TABLE private.event_projections (
  canonical_entity_id uuid PRIMARY KEY
    REFERENCES private.canonical_entities(id) ON DELETE RESTRICT,
  event_id text NOT NULL UNIQUE
    REFERENCES public.events(id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE private.fight_projections (
  canonical_entity_id uuid PRIMARY KEY
    REFERENCES private.canonical_entities(id) ON DELETE RESTRICT,
  fight_id uuid NOT NULL UNIQUE
    REFERENCES public.fights(fight_id) ON DELETE RESTRICT,
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE FUNCTION private.validate_projection_entity_type()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $$
DECLARE
  v_entity_type text;
BEGIN
  SELECT entity_type
    INTO v_entity_type
    FROM private.canonical_entities
    WHERE id = NEW.canonical_entity_id;

  IF v_entity_type IS DISTINCT FROM TG_ARGV[0] THEN
    RAISE EXCEPTION 'projection canonical entity must have type %', TG_ARGV[0];
  END IF;

  IF NOT EXISTS (
    SELECT 1
    FROM private.current_identity_links
    WHERE canonical_entity_id = NEW.canonical_entity_id
      AND entity_type = TG_ARGV[0]
      AND status = 'verified'
  ) THEN
    RAISE EXCEPTION 'projection requires a verified source identity';
  END IF;
  RETURN NEW;
END;
$$;

CREATE TRIGGER event_projections_validate_entity_type
  BEFORE INSERT ON private.event_projections
  FOR EACH ROW EXECUTE FUNCTION private.validate_projection_entity_type('event');

CREATE TRIGGER fight_projections_validate_entity_type
  BEFORE INSERT ON private.fight_projections
  FOR EACH ROW EXECUTE FUNCTION private.validate_projection_entity_type('fight');

REVOKE ALL ON FUNCTION private.validate_projection_entity_type()
  FROM PUBLIC, anon, authenticated, service_role;

ALTER TABLE private.event_projections ENABLE ROW LEVEL SECURITY;
ALTER TABLE private.fight_projections ENABLE ROW LEVEL SECURITY;

REVOKE ALL ON private.event_projections, private.fight_projections
  FROM PUBLIC, anon, authenticated;
GRANT SELECT, INSERT ON private.event_projections, private.fight_projections
  TO service_role;
REVOKE UPDATE, DELETE, TRUNCATE ON private.event_projections, private.fight_projections
  FROM service_role;

CREATE TRIGGER event_projections_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.event_projections
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER event_projections_no_truncate
  BEFORE TRUNCATE ON private.event_projections
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER fight_projections_no_row_mutation
  BEFORE UPDATE OR DELETE ON private.fight_projections
  FOR EACH ROW EXECUTE FUNCTION private.reject_history_mutation();
CREATE TRIGGER fight_projections_no_truncate
  BEFORE TRUNCATE ON private.fight_projections
  FOR EACH STATEMENT EXECUTE FUNCTION private.reject_history_mutation();

COMMENT ON TABLE private.event_projections IS
  'Immutable mapping from a verified canonical event identity to the legacy public events row.';
COMMENT ON TABLE private.fight_projections IS
  'Immutable mapping from a verified canonical fight identity to public.fights.fight_id; never keyed by card position.';

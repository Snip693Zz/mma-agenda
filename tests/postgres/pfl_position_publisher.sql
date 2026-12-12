\set ON_ERROR_STOP on

-- Environnement PostgreSQL jetable : aucune connexion ni donnée Supabase.
CREATE SCHEMA extensions;
DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'anon') THEN CREATE ROLE anon NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'authenticated') THEN CREATE ROLE authenticated NOLOGIN; END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'service_role') THEN CREATE ROLE service_role NOLOGIN; END IF;
END $$;

CREATE TABLE public.events (
  id text PRIMARY KEY, org text NOT NULL, official boolean NOT NULL,
  event_date date NOT NULL, updated_at timestamptz NOT NULL,
  url text, official_card_url text
);
CREATE TABLE public.event_cards (
  event_id text NOT NULL, position integer NOT NULL, is_active boolean NOT NULL,
  name text NOT NULL, level text NOT NULL DEFAULT 'secondary'
    CHECK (level = ANY (ARRAY['official','confirmed','secondary'])),
  source text NOT NULL DEFAULT '', extra jsonb NOT NULL DEFAULT '{}'::jsonb,
  PRIMARY KEY(event_id, position), CHECK(position >= 0),
  FOREIGN KEY(event_id) REFERENCES public.events(id)
);
CREATE TABLE public.fights (
  event_id text NOT NULL, card_position integer NOT NULL, position integer NOT NULL,
  fighter_a text NOT NULL CHECK (length(btrim(fighter_a)) > 0),
  fighter_b text NOT NULL CHECK (length(btrim(fighter_b)) > 0),
  PRIMARY KEY(event_id, card_position, position), CHECK(position >= 0),
  FOREIGN KEY(event_id, card_position) REFERENCES public.event_cards(event_id, position)
);
CREATE TABLE public.ingest_runs (
  id uuid PRIMARY KEY, status text NOT NULL CHECK (status = ANY (ARRAY['running','success','failed'])),
  source_report text NOT NULL, extra jsonb NOT NULL,
  source_sha256 text NOT NULL, started_at timestamptz NOT NULL,
  finished_at timestamptz, events_observed integer NOT NULL DEFAULT 0,
  fights_observed integer NOT NULL DEFAULT 0, errors integer NOT NULL DEFAULT 0
);
CREATE TABLE public.proposals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(), ingest_run_id uuid NOT NULL, kind text NOT NULL,
  status text NOT NULL, source_url text NOT NULL, source_kind text, event_id text NOT NULL,
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(evidence) = 'object'),
  reason text NOT NULL DEFAULT '', auto_publishable boolean NOT NULL DEFAULT false,
  expires_at timestamptz, journal_key text, updated_at timestamptz NOT NULL DEFAULT now(),
  CHECK (kind = ANY (ARRAY['create_event','add_fight','update_event','review_discrepancy','watch_only','card_update'])),
  CHECK (status = ANY (ARRAY['pending','auto_publishable','published','rejected','blocked'])),
  CHECK (source_kind = ANY (ARRAY['official','secondary'])),
  CONSTRAINT proposals_journal_key_guard CHECK (
    journal_key IS NULL OR (
      journal_key ~ '^[0-9a-f]{64}
);
CREATE UNIQUE INDEX proposals_event_kind_journal_key_uq
  ON public.proposals(event_id, kind, journal_key) WHERE journal_key IS NOT NULL;
CREATE TABLE public.proposal_decisions (
  proposal_id uuid NOT NULL, decision text NOT NULL, decided_by text NOT NULL,
  reason text NOT NULL DEFAULT '', evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  CHECK (decision = ANY (ARRAY['accepted','rejected','blocked','published'])),
  FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);
CREATE TABLE public.publication_log (
  proposal_id uuid NOT NULL, target_table text NOT NULL, target_key text NOT NULL,
  operation text NOT NULL CHECK (operation = ANY (ARRAY['insert','update'])),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  source_sha256 text NOT NULL, FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);

CREATE FUNCTION public.publication_url_v1(p_url text, p_keep_query boolean)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_url IS NULL THEN NULL
    ELSE regexp_replace(lower(btrim(p_url)), '/+$', '') END
$$;

\ir ../../docs/proposals/pfl_position_reconciliation_v1.sql

-- Construit un rapport réaliste avec deux combats à permuter et un nouveau combat.
CREATE FUNCTION public.test_seed_event(p_event_id text, p_run_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_url text := 'https://pflmma.com/event/pfl-test-2099';
  v_generated timestamptz := clock_timestamp();
  v_report jsonb;
  v_plan jsonb;
  v_a jsonb;
  v_b jsonb;
  v_c jsonb;
BEGIN
  INSERT INTO public.events(id, org, official, event_date, updated_at, url)
  VALUES (p_event_id, 'PFL', true, DATE '2099-01-01', v_generated - interval '1 minute', v_url);

  INSERT INTO public.event_cards(event_id, position, is_active, name)
  VALUES (p_event_id, 0, true, 'Early Card'), (p_event_id, 1, true, 'Main Card');

  INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
  VALUES (p_event_id, 1, 0, 'Fighter Alpha', 'Fighter Bravo'),
         (p_event_id, 1, 1, 'Fighter Charlie', 'Fighter Delta');

  v_a := jsonb_build_object(
    'fighter_a','Fighter Alpha','fighter_b','Fighter Bravo',
    'card_position',1,'position',1,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',0)
  );
  v_b := jsonb_build_object(
    'fighter_a','Fighter Charlie','fighter_b','Fighter Delta',
    'card_position',1,'position',0,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',1)
  );
  v_c := jsonb_build_object(
    'fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot',
    'card_position',1,'position',2,'allocation','main_card','existing',false,
    'current',NULL
  );

  v_plan := jsonb_build_object(
    'event_id',p_event_id,'status','ready','write_plan_valid',true,
    'final_positions_unique',true,'write_implemented',false,
    'desired_fights',jsonb_build_array(v_a,v_b,v_c),
    'position_updates',jsonb_build_array(
      jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
      jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta')
    ),
    'new_fights',jsonb_build_array(v_c),
    'card_snapshot',jsonb_build_array(
      jsonb_build_object('position',0,'name','Early Card','is_active',true),
      jsonb_build_object('position',1,'name','Main Card','is_active',true)
    )
  );

  v_report := jsonb_build_object(
    'mode','pfl_reconciliation_report','automatic_publication',false,
    'errors','[]'::jsonb,'coverage',jsonb_build_object('complete',true),
    'generated_at',v_generated,
    'reports',jsonb_build_array(jsonb_build_object(
      'event_id',p_event_id,'source_url',v_url,
      'source_validation',jsonb_build_object('can_reconcile',true),
      'section_detection',jsonb_build_object('complete',true,'allocation','complete'),
      'observed_fights',jsonb_build_array(
        jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
        jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta'),
        jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot')
      ),
      'position_reconciliation',v_plan
    ))
  );

  INSERT INTO public.ingest_runs(id,status,source_report,extra,source_sha256,started_at)
  VALUES (
    p_run_id,'success','pfl_reconciliation_journal_v2',
    jsonb_build_object('report',v_report),
    encode(sha256(convert_to(v_report::text,'UTF8')),'hex'),
    v_generated
  );

  INSERT INTO public.proposals(ingest_run_id,event_id,kind,status,source_url,source_kind,payload,evidence,reason)
  VALUES (
    p_run_id,p_event_id,'add_fight','pending',
    jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot'),
    '{}'::jsonb,'test proposal'
  );
END;
$$;

-- La politique est désactivée par défaut : une demande d'application doit être refusée.
SELECT public.test_seed_event('pfl-test-disabled','00000000-0000-0000-0000-000000000001');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',true);
  IF r->>'status' <> 'disabled' THEN RAISE EXCEPTION 'Expected disabled, got %', r; END IF;
END $$;

-- La prévisualisation est permise mais ne doit rien écrire.
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',false);
  IF r->>'status' <> 'preview' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Preview failed or wrote data: %', r;
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-disabled') <> 2 THEN
    RAISE EXCEPTION 'Preview changed fights';
  END IF;
END $$;

UPDATE public.pfl_position_publication_policy SET enabled = true
WHERE policy_key = 'position_reconciliation_v1';

-- Publication réelle dans la base jetable : collision, permutation et ajout atomiques.
SELECT public.test_seed_event('pfl-test-success','00000000-0000-0000-0000-000000000002');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Publication failed: %', r;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Alpha' AND card_position=1 AND position=1) THEN
    RAISE EXCEPTION 'Alpha not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Charlie' AND card_position=1 AND position=0) THEN
    RAISE EXCEPTION 'Charlie not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Echo' AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'New fight not inserted';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-success') <> 3 THEN
    RAISE EXCEPTION 'Unexpected final fight count';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-success' AND kind='card_update')) <> 3 THEN
    RAISE EXCEPTION 'Publication log incomplete';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM public.proposals
    WHERE event_id='pfl-test-success' AND kind='card_update'
      AND journal_key = encode(sha256(convert_to(
        'pfl-position-v1:pfl-test-success:00000000-0000-0000-0000-000000000002', 'UTF8'
      )), 'hex')
      AND journal_key ~ '^[0-9a-f]{64}
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-success' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Add-fight proposal not marked published';
  END IF;
  -- Retry after events.updated_at changed must be idempotent and perform no writes.
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Idempotent retry failed: %', r;
  END IF;
END $$;

-- Une erreur injectée après les déplacements et l'ajout doit annuler toute la transaction.
SELECT public.test_seed_event('pfl-test-rollback','00000000-0000-0000-0000-000000000003');
CREATE FUNCTION public.test_fail_publication_log()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.operation = 'insert' AND NEW.payload->>'fighter_a' = 'Fighter Echo' THEN
    RAISE EXCEPTION 'injected rollback test failure';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER test_fail_publication_log
BEFORE INSERT ON public.publication_log
FOR EACH ROW EXECUTE FUNCTION public.test_fail_publication_log();

DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    PERFORM public.publish_pfl_position_reconciliation_v1(
      '00000000-0000-0000-0000-000000000003','pfl-test-rollback',true);
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'injected rollback test failure' THEN
      failed := true;
    ELSE
      RAISE;
    END IF;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'Expected injected failure did not occur'; END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-rollback') <> 2
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Alpha' AND position=0)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Charlie' AND position=1) THEN
    RAISE EXCEPTION 'Rollback did not restore original fight positions';
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id='pfl-test-rollback'
             AND kind='card_update') THEN
    RAISE EXCEPTION 'Rollback left a publication parent proposal';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-rollback'
      AND kind='add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Rollback did not restore add-fight proposal';
  END IF;
END $$;

SELECT 'PFL PostgreSQL integration tests passed' AS result;

      AND event_id IS NOT NULL
      AND source_url ~ '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+/?
);
CREATE UNIQUE INDEX proposals_event_kind_journal_key_uq
  ON public.proposals(event_id, kind, journal_key) WHERE journal_key IS NOT NULL;
CREATE TABLE public.proposal_decisions (
  proposal_id uuid NOT NULL, decision text NOT NULL, decided_by text NOT NULL,
  reason text NOT NULL DEFAULT '', evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  CHECK (decision = ANY (ARRAY['accepted','rejected','blocked','published'])),
  FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);
CREATE TABLE public.publication_log (
  proposal_id uuid NOT NULL, target_table text NOT NULL, target_key text NOT NULL,
  operation text NOT NULL CHECK (operation = ANY (ARRAY['insert','update'])),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  source_sha256 text NOT NULL, FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);

CREATE FUNCTION public.publication_url_v1(p_url text, p_keep_query boolean)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_url IS NULL THEN NULL
    ELSE regexp_replace(lower(btrim(p_url)), '/+$', '') END
$$;

\ir ../../docs/proposals/pfl_position_reconciliation_v1.sql

-- Construit un rapport réaliste avec deux combats à permuter et un nouveau combat.
CREATE FUNCTION public.test_seed_event(p_event_id text, p_run_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_url text := 'https://pflmma.com/event/pfl-test-2099';
  v_generated timestamptz := clock_timestamp();
  v_report jsonb;
  v_plan jsonb;
  v_a jsonb;
  v_b jsonb;
  v_c jsonb;
BEGIN
  INSERT INTO public.events(id, org, official, event_date, updated_at, url)
  VALUES (p_event_id, 'PFL', true, DATE '2099-01-01', v_generated - interval '1 minute', v_url);

  INSERT INTO public.event_cards(event_id, position, is_active, name)
  VALUES (p_event_id, 0, true, 'Early Card'), (p_event_id, 1, true, 'Main Card');

  INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
  VALUES (p_event_id, 1, 0, 'Fighter Alpha', 'Fighter Bravo'),
         (p_event_id, 1, 1, 'Fighter Charlie', 'Fighter Delta');

  v_a := jsonb_build_object(
    'fighter_a','Fighter Alpha','fighter_b','Fighter Bravo',
    'card_position',1,'position',1,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',0)
  );
  v_b := jsonb_build_object(
    'fighter_a','Fighter Charlie','fighter_b','Fighter Delta',
    'card_position',1,'position',0,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',1)
  );
  v_c := jsonb_build_object(
    'fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot',
    'card_position',1,'position',2,'allocation','main_card','existing',false,
    'current',NULL
  );

  v_plan := jsonb_build_object(
    'event_id',p_event_id,'status','ready','write_plan_valid',true,
    'final_positions_unique',true,'write_implemented',false,
    'desired_fights',jsonb_build_array(v_a,v_b,v_c),
    'position_updates',jsonb_build_array(
      jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
      jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta')
    ),
    'new_fights',jsonb_build_array(v_c),
    'card_snapshot',jsonb_build_array(
      jsonb_build_object('position',0,'name','Early Card','is_active',true),
      jsonb_build_object('position',1,'name','Main Card','is_active',true)
    )
  );

  v_report := jsonb_build_object(
    'mode','pfl_reconciliation_report','automatic_publication',false,
    'errors','[]'::jsonb,'coverage',jsonb_build_object('complete',true),
    'generated_at',v_generated,
    'reports',jsonb_build_array(jsonb_build_object(
      'event_id',p_event_id,'source_url',v_url,
      'source_validation',jsonb_build_object('can_reconcile',true),
      'section_detection',jsonb_build_object('complete',true,'allocation','complete'),
      'observed_fights',jsonb_build_array(
        jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
        jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta'),
        jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot')
      ),
      'position_reconciliation',v_plan
    ))
  );

  INSERT INTO public.ingest_runs(id,status,source_report,extra,source_sha256,started_at)
  VALUES (
    p_run_id,'success','pfl_reconciliation_journal_v2',
    jsonb_build_object('report',v_report),
    encode(sha256(convert_to(v_report::text,'UTF8')),'hex'),
    v_generated
  );

  INSERT INTO public.proposals(event_id,kind,status,source_url,source_kind,payload,evidence,reason)
  VALUES (
    p_event_id,'add_fight','pending',v_url,'official',
    jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot'),
    '{}'::jsonb,'test proposal'
  );
END;
$$;

-- La politique est désactivée par défaut : une demande d'application doit être refusée.
SELECT public.test_seed_event('pfl-test-disabled','00000000-0000-0000-0000-000000000001');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',true);
  IF r->>'status' <> 'disabled' THEN RAISE EXCEPTION 'Expected disabled, got %', r; END IF;
END $$;

-- La prévisualisation est permise mais ne doit rien écrire.
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',false);
  IF r->>'status' <> 'preview' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Preview failed or wrote data: %', r;
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-disabled') <> 2 THEN
    RAISE EXCEPTION 'Preview changed fights';
  END IF;
END $$;

UPDATE public.pfl_position_publication_policy SET enabled = true
WHERE policy_key = 'position_reconciliation_v1';

-- Publication réelle dans la base jetable : collision, permutation et ajout atomiques.
SELECT public.test_seed_event('pfl-test-success','00000000-0000-0000-0000-000000000002');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Publication failed: %', r;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Alpha' AND card_position=1 AND position=1) THEN
    RAISE EXCEPTION 'Alpha not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Charlie' AND card_position=1 AND position=0) THEN
    RAISE EXCEPTION 'Charlie not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Echo' AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'New fight not inserted';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-success') <> 3 THEN
    RAISE EXCEPTION 'Unexpected final fight count';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-success' AND kind='card_update')) <> 3 THEN
    RAISE EXCEPTION 'Publication log incomplete';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-success' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Add-fight proposal not marked published';
  END IF;
  -- Retry after events.updated_at changed must be idempotent and perform no writes.
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Idempotent retry failed: %', r;
  END IF;
END $$;

-- Une erreur injectée après les déplacements et l'ajout doit annuler toute la transaction.
SELECT public.test_seed_event('pfl-test-rollback','00000000-0000-0000-0000-000000000003');
CREATE FUNCTION public.test_fail_publication_log()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.operation = 'insert' AND NEW.payload->>'fighter_a' = 'Fighter Echo' THEN
    RAISE EXCEPTION 'injected rollback test failure';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER test_fail_publication_log
BEFORE INSERT ON public.publication_log
FOR EACH ROW EXECUTE FUNCTION public.test_fail_publication_log();

DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    PERFORM public.publish_pfl_position_reconciliation_v1(
      '00000000-0000-0000-0000-000000000003','pfl-test-rollback',true);
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'injected rollback test failure' THEN
      failed := true;
    ELSE
      RAISE;
    END IF;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'Expected injected failure did not occur'; END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-rollback') <> 2
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Alpha' AND position=0)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Charlie' AND position=1) THEN
    RAISE EXCEPTION 'Rollback did not restore original fight positions';
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id='pfl-test-rollback'
             AND kind='card_update') THEN
    RAISE EXCEPTION 'Rollback left a publication parent proposal';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-rollback'
      AND kind='add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Rollback did not restore add-fight proposal';
  END IF;
END $$;

SELECT 'PFL PostgreSQL integration tests passed' AS result;

      AND auto_publishable = false
    )
  ),
  FOREIGN KEY(ingest_run_id) REFERENCES public.ingest_runs(id)
);
CREATE UNIQUE INDEX proposals_event_kind_journal_key_uq
  ON public.proposals(event_id, kind, journal_key) WHERE journal_key IS NOT NULL;
CREATE TABLE public.proposal_decisions (
  proposal_id uuid NOT NULL, decision text NOT NULL, decided_by text NOT NULL,
  reason text NOT NULL DEFAULT '', evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  CHECK (decision = ANY (ARRAY['accepted','rejected','blocked','published'])),
  FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);
CREATE TABLE public.publication_log (
  proposal_id uuid NOT NULL, target_table text NOT NULL, target_key text NOT NULL,
  operation text NOT NULL CHECK (operation = ANY (ARRAY['insert','update'])),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  source_sha256 text NOT NULL, FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);

CREATE FUNCTION public.publication_url_v1(p_url text, p_keep_query boolean)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_url IS NULL THEN NULL
    ELSE regexp_replace(lower(btrim(p_url)), '/+$', '') END
$$;

\ir ../../docs/proposals/pfl_position_reconciliation_v1.sql

-- Construit un rapport réaliste avec deux combats à permuter et un nouveau combat.
CREATE FUNCTION public.test_seed_event(p_event_id text, p_run_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_url text := 'https://pflmma.com/event/pfl-test-2099';
  v_generated timestamptz := clock_timestamp();
  v_report jsonb;
  v_plan jsonb;
  v_a jsonb;
  v_b jsonb;
  v_c jsonb;
BEGIN
  INSERT INTO public.events(id, org, official, event_date, updated_at, url)
  VALUES (p_event_id, 'PFL', true, DATE '2099-01-01', v_generated - interval '1 minute', v_url);

  INSERT INTO public.event_cards(event_id, position, is_active, name)
  VALUES (p_event_id, 0, true, 'Early Card'), (p_event_id, 1, true, 'Main Card');

  INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
  VALUES (p_event_id, 1, 0, 'Fighter Alpha', 'Fighter Bravo'),
         (p_event_id, 1, 1, 'Fighter Charlie', 'Fighter Delta');

  v_a := jsonb_build_object(
    'fighter_a','Fighter Alpha','fighter_b','Fighter Bravo',
    'card_position',1,'position',1,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',0)
  );
  v_b := jsonb_build_object(
    'fighter_a','Fighter Charlie','fighter_b','Fighter Delta',
    'card_position',1,'position',0,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',1)
  );
  v_c := jsonb_build_object(
    'fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot',
    'card_position',1,'position',2,'allocation','main_card','existing',false,
    'current',NULL
  );

  v_plan := jsonb_build_object(
    'event_id',p_event_id,'status','ready','write_plan_valid',true,
    'final_positions_unique',true,'write_implemented',false,
    'desired_fights',jsonb_build_array(v_a,v_b,v_c),
    'position_updates',jsonb_build_array(
      jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
      jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta')
    ),
    'new_fights',jsonb_build_array(v_c),
    'card_snapshot',jsonb_build_array(
      jsonb_build_object('position',0,'name','Early Card','is_active',true),
      jsonb_build_object('position',1,'name','Main Card','is_active',true)
    )
  );

  v_report := jsonb_build_object(
    'mode','pfl_reconciliation_report','automatic_publication',false,
    'errors','[]'::jsonb,'coverage',jsonb_build_object('complete',true),
    'generated_at',v_generated,
    'reports',jsonb_build_array(jsonb_build_object(
      'event_id',p_event_id,'source_url',v_url,
      'source_validation',jsonb_build_object('can_reconcile',true),
      'section_detection',jsonb_build_object('complete',true,'allocation','complete'),
      'observed_fights',jsonb_build_array(
        jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
        jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta'),
        jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot')
      ),
      'position_reconciliation',v_plan
    ))
  );

  INSERT INTO public.ingest_runs(id,status,source_report,extra,source_sha256,started_at)
  VALUES (
    p_run_id,'success','pfl_reconciliation_journal_v2',
    jsonb_build_object('report',v_report),
    encode(sha256(convert_to(v_report::text,'UTF8')),'hex'),
    v_generated
  );

  INSERT INTO public.proposals(event_id,kind,status,source_url,source_kind,payload,evidence,reason)
  VALUES (
    p_event_id,'add_fight','pending',v_url,'official',
    jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot'),
    '{}'::jsonb,'test proposal'
  );
END;
$$;

-- La politique est désactivée par défaut : une demande d'application doit être refusée.
SELECT public.test_seed_event('pfl-test-disabled','00000000-0000-0000-0000-000000000001');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',true);
  IF r->>'status' <> 'disabled' THEN RAISE EXCEPTION 'Expected disabled, got %', r; END IF;
END $$;

-- La prévisualisation est permise mais ne doit rien écrire.
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',false);
  IF r->>'status' <> 'preview' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Preview failed or wrote data: %', r;
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-disabled') <> 2 THEN
    RAISE EXCEPTION 'Preview changed fights';
  END IF;
END $$;

UPDATE public.pfl_position_publication_policy SET enabled = true
WHERE policy_key = 'position_reconciliation_v1';

-- Publication réelle dans la base jetable : collision, permutation et ajout atomiques.
SELECT public.test_seed_event('pfl-test-success','00000000-0000-0000-0000-000000000002');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Publication failed: %', r;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Alpha' AND card_position=1 AND position=1) THEN
    RAISE EXCEPTION 'Alpha not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Charlie' AND card_position=1 AND position=0) THEN
    RAISE EXCEPTION 'Charlie not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Echo' AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'New fight not inserted';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-success') <> 3 THEN
    RAISE EXCEPTION 'Unexpected final fight count';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-success' AND kind='card_update')) <> 3 THEN
    RAISE EXCEPTION 'Publication log incomplete';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-success' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Add-fight proposal not marked published';
  END IF;
  -- Retry after events.updated_at changed must be idempotent and perform no writes.
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Idempotent retry failed: %', r;
  END IF;
END $$;

-- Une erreur injectée après les déplacements et l'ajout doit annuler toute la transaction.
SELECT public.test_seed_event('pfl-test-rollback','00000000-0000-0000-0000-000000000003');
CREATE FUNCTION public.test_fail_publication_log()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.operation = 'insert' AND NEW.payload->>'fighter_a' = 'Fighter Echo' THEN
    RAISE EXCEPTION 'injected rollback test failure';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER test_fail_publication_log
BEFORE INSERT ON public.publication_log
FOR EACH ROW EXECUTE FUNCTION public.test_fail_publication_log();

DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    PERFORM public.publish_pfl_position_reconciliation_v1(
      '00000000-0000-0000-0000-000000000003','pfl-test-rollback',true);
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'injected rollback test failure' THEN
      failed := true;
    ELSE
      RAISE;
    END IF;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'Expected injected failure did not occur'; END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-rollback') <> 2
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Alpha' AND position=0)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Charlie' AND position=1) THEN
    RAISE EXCEPTION 'Rollback did not restore original fight positions';
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id='pfl-test-rollback'
             AND kind='card_update') THEN
    RAISE EXCEPTION 'Rollback left a publication parent proposal';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-rollback'
      AND kind='add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Rollback did not restore add-fight proposal';
  END IF;
END $$;

SELECT 'PFL PostgreSQL integration tests passed' AS result;

  ) THEN
    RAISE EXCEPTION 'Publication journal key does not match the production 64-hex contract';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-success' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Add-fight proposal not marked published';
  END IF;
  -- Retry after events.updated_at changed must be idempotent and perform no writes.
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Idempotent retry failed: %', r;
  END IF;
END $$;

-- Une erreur injectée après les déplacements et l'ajout doit annuler toute la transaction.
SELECT public.test_seed_event('pfl-test-rollback','00000000-0000-0000-0000-000000000003');
CREATE FUNCTION public.test_fail_publication_log()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.operation = 'insert' AND NEW.payload->>'fighter_a' = 'Fighter Echo' THEN
    RAISE EXCEPTION 'injected rollback test failure';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER test_fail_publication_log
BEFORE INSERT ON public.publication_log
FOR EACH ROW EXECUTE FUNCTION public.test_fail_publication_log();

DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    PERFORM public.publish_pfl_position_reconciliation_v1(
      '00000000-0000-0000-0000-000000000003','pfl-test-rollback',true);
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'injected rollback test failure' THEN
      failed := true;
    ELSE
      RAISE;
    END IF;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'Expected injected failure did not occur'; END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-rollback') <> 2
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Alpha' AND position=0)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Charlie' AND position=1) THEN
    RAISE EXCEPTION 'Rollback did not restore original fight positions';
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id='pfl-test-rollback'
             AND kind='card_update') THEN
    RAISE EXCEPTION 'Rollback left a publication parent proposal';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-rollback'
      AND kind='add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Rollback did not restore add-fight proposal';
  END IF;
END $$;

SELECT 'PFL PostgreSQL integration tests passed' AS result;

      AND event_id IS NOT NULL
      AND source_url ~ '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+/?
);
CREATE UNIQUE INDEX proposals_event_kind_journal_key_uq
  ON public.proposals(event_id, kind, journal_key) WHERE journal_key IS NOT NULL;
CREATE TABLE public.proposal_decisions (
  proposal_id uuid NOT NULL, decision text NOT NULL, decided_by text NOT NULL,
  reason text NOT NULL DEFAULT '', evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  CHECK (decision = ANY (ARRAY['accepted','rejected','blocked','published'])),
  FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);
CREATE TABLE public.publication_log (
  proposal_id uuid NOT NULL, target_table text NOT NULL, target_key text NOT NULL,
  operation text NOT NULL CHECK (operation = ANY (ARRAY['insert','update'])),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  source_sha256 text NOT NULL, FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);

CREATE FUNCTION public.publication_url_v1(p_url text, p_keep_query boolean)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_url IS NULL THEN NULL
    ELSE regexp_replace(lower(btrim(p_url)), '/+$', '') END
$$;

\ir ../../docs/proposals/pfl_position_reconciliation_v1.sql

-- Construit un rapport réaliste avec deux combats à permuter et un nouveau combat.
CREATE FUNCTION public.test_seed_event(p_event_id text, p_run_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_url text := 'https://pflmma.com/event/pfl-test-2099';
  v_generated timestamptz := clock_timestamp();
  v_report jsonb;
  v_plan jsonb;
  v_a jsonb;
  v_b jsonb;
  v_c jsonb;
BEGIN
  INSERT INTO public.events(id, org, official, event_date, updated_at, url)
  VALUES (p_event_id, 'PFL', true, DATE '2099-01-01', v_generated - interval '1 minute', v_url);

  INSERT INTO public.event_cards(event_id, position, is_active, name)
  VALUES (p_event_id, 0, true, 'Early Card'), (p_event_id, 1, true, 'Main Card');

  INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
  VALUES (p_event_id, 1, 0, 'Fighter Alpha', 'Fighter Bravo'),
         (p_event_id, 1, 1, 'Fighter Charlie', 'Fighter Delta');

  v_a := jsonb_build_object(
    'fighter_a','Fighter Alpha','fighter_b','Fighter Bravo',
    'card_position',1,'position',1,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',0)
  );
  v_b := jsonb_build_object(
    'fighter_a','Fighter Charlie','fighter_b','Fighter Delta',
    'card_position',1,'position',0,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',1)
  );
  v_c := jsonb_build_object(
    'fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot',
    'card_position',1,'position',2,'allocation','main_card','existing',false,
    'current',NULL
  );

  v_plan := jsonb_build_object(
    'event_id',p_event_id,'status','ready','write_plan_valid',true,
    'final_positions_unique',true,'write_implemented',false,
    'desired_fights',jsonb_build_array(v_a,v_b,v_c),
    'position_updates',jsonb_build_array(
      jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
      jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta')
    ),
    'new_fights',jsonb_build_array(v_c),
    'card_snapshot',jsonb_build_array(
      jsonb_build_object('position',0,'name','Early Card','is_active',true),
      jsonb_build_object('position',1,'name','Main Card','is_active',true)
    )
  );

  v_report := jsonb_build_object(
    'mode','pfl_reconciliation_report','automatic_publication',false,
    'errors','[]'::jsonb,'coverage',jsonb_build_object('complete',true),
    'generated_at',v_generated,
    'reports',jsonb_build_array(jsonb_build_object(
      'event_id',p_event_id,'source_url',v_url,
      'source_validation',jsonb_build_object('can_reconcile',true),
      'section_detection',jsonb_build_object('complete',true,'allocation','complete'),
      'observed_fights',jsonb_build_array(
        jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
        jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta'),
        jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot')
      ),
      'position_reconciliation',v_plan
    ))
  );

  INSERT INTO public.ingest_runs(id,status,source_report,extra,source_sha256,started_at)
  VALUES (
    p_run_id,'success','pfl_reconciliation_journal_v2',
    jsonb_build_object('report',v_report),
    encode(sha256(convert_to(v_report::text,'UTF8')),'hex'),
    v_generated
  );

  INSERT INTO public.proposals(event_id,kind,status,source_url,source_kind,payload,evidence,reason)
  VALUES (
    p_event_id,'add_fight','pending',v_url,'official',
    jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot'),
    '{}'::jsonb,'test proposal'
  );
END;
$$;

-- La politique est désactivée par défaut : une demande d'application doit être refusée.
SELECT public.test_seed_event('pfl-test-disabled','00000000-0000-0000-0000-000000000001');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',true);
  IF r->>'status' <> 'disabled' THEN RAISE EXCEPTION 'Expected disabled, got %', r; END IF;
END $$;

-- La prévisualisation est permise mais ne doit rien écrire.
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',false);
  IF r->>'status' <> 'preview' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Preview failed or wrote data: %', r;
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-disabled') <> 2 THEN
    RAISE EXCEPTION 'Preview changed fights';
  END IF;
END $$;

UPDATE public.pfl_position_publication_policy SET enabled = true
WHERE policy_key = 'position_reconciliation_v1';

-- Publication réelle dans la base jetable : collision, permutation et ajout atomiques.
SELECT public.test_seed_event('pfl-test-success','00000000-0000-0000-0000-000000000002');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Publication failed: %', r;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Alpha' AND card_position=1 AND position=1) THEN
    RAISE EXCEPTION 'Alpha not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Charlie' AND card_position=1 AND position=0) THEN
    RAISE EXCEPTION 'Charlie not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Echo' AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'New fight not inserted';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-success') <> 3 THEN
    RAISE EXCEPTION 'Unexpected final fight count';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-success' AND kind='card_update')) <> 3 THEN
    RAISE EXCEPTION 'Publication log incomplete';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-success' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Add-fight proposal not marked published';
  END IF;
  -- Retry after events.updated_at changed must be idempotent and perform no writes.
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Idempotent retry failed: %', r;
  END IF;
END $$;

-- Une erreur injectée après les déplacements et l'ajout doit annuler toute la transaction.
SELECT public.test_seed_event('pfl-test-rollback','00000000-0000-0000-0000-000000000003');
CREATE FUNCTION public.test_fail_publication_log()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.operation = 'insert' AND NEW.payload->>'fighter_a' = 'Fighter Echo' THEN
    RAISE EXCEPTION 'injected rollback test failure';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER test_fail_publication_log
BEFORE INSERT ON public.publication_log
FOR EACH ROW EXECUTE FUNCTION public.test_fail_publication_log();

DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    PERFORM public.publish_pfl_position_reconciliation_v1(
      '00000000-0000-0000-0000-000000000003','pfl-test-rollback',true);
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'injected rollback test failure' THEN
      failed := true;
    ELSE
      RAISE;
    END IF;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'Expected injected failure did not occur'; END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-rollback') <> 2
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Alpha' AND position=0)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Charlie' AND position=1) THEN
    RAISE EXCEPTION 'Rollback did not restore original fight positions';
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id='pfl-test-rollback'
             AND kind='card_update') THEN
    RAISE EXCEPTION 'Rollback left a publication parent proposal';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-rollback'
      AND kind='add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Rollback did not restore add-fight proposal';
  END IF;
END $$;

SELECT 'PFL PostgreSQL integration tests passed' AS result;

      AND auto_publishable = false
    )
  ),
  FOREIGN KEY(ingest_run_id) REFERENCES public.ingest_runs(id)
);
CREATE UNIQUE INDEX proposals_event_kind_journal_key_uq
  ON public.proposals(event_id, kind, journal_key) WHERE journal_key IS NOT NULL;
CREATE TABLE public.proposal_decisions (
  proposal_id uuid NOT NULL, decision text NOT NULL, decided_by text NOT NULL,
  reason text NOT NULL DEFAULT '', evidence jsonb NOT NULL DEFAULT '{}'::jsonb,
  CHECK (decision = ANY (ARRAY['accepted','rejected','blocked','published'])),
  FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);
CREATE TABLE public.publication_log (
  proposal_id uuid NOT NULL, target_table text NOT NULL, target_key text NOT NULL,
  operation text NOT NULL CHECK (operation = ANY (ARRAY['insert','update'])),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  source_sha256 text NOT NULL, FOREIGN KEY(proposal_id) REFERENCES public.proposals(id)
);

CREATE FUNCTION public.publication_url_v1(p_url text, p_keep_query boolean)
RETURNS text LANGUAGE sql IMMUTABLE AS $$
  SELECT CASE WHEN p_url IS NULL THEN NULL
    ELSE regexp_replace(lower(btrim(p_url)), '/+$', '') END
$$;

\ir ../../docs/proposals/pfl_position_reconciliation_v1.sql

-- Construit un rapport réaliste avec deux combats à permuter et un nouveau combat.
CREATE FUNCTION public.test_seed_event(p_event_id text, p_run_id uuid)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_url text := 'https://pflmma.com/event/pfl-test-2099';
  v_generated timestamptz := clock_timestamp();
  v_report jsonb;
  v_plan jsonb;
  v_a jsonb;
  v_b jsonb;
  v_c jsonb;
BEGIN
  INSERT INTO public.events(id, org, official, event_date, updated_at, url)
  VALUES (p_event_id, 'PFL', true, DATE '2099-01-01', v_generated - interval '1 minute', v_url);

  INSERT INTO public.event_cards(event_id, position, is_active, name)
  VALUES (p_event_id, 0, true, 'Early Card'), (p_event_id, 1, true, 'Main Card');

  INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
  VALUES (p_event_id, 1, 0, 'Fighter Alpha', 'Fighter Bravo'),
         (p_event_id, 1, 1, 'Fighter Charlie', 'Fighter Delta');

  v_a := jsonb_build_object(
    'fighter_a','Fighter Alpha','fighter_b','Fighter Bravo',
    'card_position',1,'position',1,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',0)
  );
  v_b := jsonb_build_object(
    'fighter_a','Fighter Charlie','fighter_b','Fighter Delta',
    'card_position',1,'position',0,'allocation','main_card','existing',true,
    'current',jsonb_build_object('card_position',1,'position',1)
  );
  v_c := jsonb_build_object(
    'fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot',
    'card_position',1,'position',2,'allocation','main_card','existing',false,
    'current',NULL
  );

  v_plan := jsonb_build_object(
    'event_id',p_event_id,'status','ready','write_plan_valid',true,
    'final_positions_unique',true,'write_implemented',false,
    'desired_fights',jsonb_build_array(v_a,v_b,v_c),
    'position_updates',jsonb_build_array(
      jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
      jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta')
    ),
    'new_fights',jsonb_build_array(v_c),
    'card_snapshot',jsonb_build_array(
      jsonb_build_object('position',0,'name','Early Card','is_active',true),
      jsonb_build_object('position',1,'name','Main Card','is_active',true)
    )
  );

  v_report := jsonb_build_object(
    'mode','pfl_reconciliation_report','automatic_publication',false,
    'errors','[]'::jsonb,'coverage',jsonb_build_object('complete',true),
    'generated_at',v_generated,
    'reports',jsonb_build_array(jsonb_build_object(
      'event_id',p_event_id,'source_url',v_url,
      'source_validation',jsonb_build_object('can_reconcile',true),
      'section_detection',jsonb_build_object('complete',true,'allocation','complete'),
      'observed_fights',jsonb_build_array(
        jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
        jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta'),
        jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot')
      ),
      'position_reconciliation',v_plan
    ))
  );

  INSERT INTO public.ingest_runs(id,status,source_report,extra,source_sha256,started_at)
  VALUES (
    p_run_id,'success','pfl_reconciliation_journal_v2',
    jsonb_build_object('report',v_report),
    encode(sha256(convert_to(v_report::text,'UTF8')),'hex'),
    v_generated
  );

  INSERT INTO public.proposals(event_id,kind,status,source_url,source_kind,payload,evidence,reason)
  VALUES (
    p_event_id,'add_fight','pending',v_url,'official',
    jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot'),
    '{}'::jsonb,'test proposal'
  );
END;
$$;

-- La politique est désactivée par défaut : une demande d'application doit être refusée.
SELECT public.test_seed_event('pfl-test-disabled','00000000-0000-0000-0000-000000000001');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',true);
  IF r->>'status' <> 'disabled' THEN RAISE EXCEPTION 'Expected disabled, got %', r; END IF;
END $$;

-- La prévisualisation est permise mais ne doit rien écrire.
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000001','pfl-test-disabled',false);
  IF r->>'status' <> 'preview' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Preview failed or wrote data: %', r;
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-disabled') <> 2 THEN
    RAISE EXCEPTION 'Preview changed fights';
  END IF;
END $$;

UPDATE public.pfl_position_publication_policy SET enabled = true
WHERE policy_key = 'position_reconciliation_v1';

-- Publication réelle dans la base jetable : collision, permutation et ajout atomiques.
SELECT public.test_seed_event('pfl-test-success','00000000-0000-0000-0000-000000000002');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Publication failed: %', r;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Alpha' AND card_position=1 AND position=1) THEN
    RAISE EXCEPTION 'Alpha not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Charlie' AND card_position=1 AND position=0) THEN
    RAISE EXCEPTION 'Charlie not moved to target slot';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-success'
                 AND fighter_a='Fighter Echo' AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'New fight not inserted';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-success') <> 3 THEN
    RAISE EXCEPTION 'Unexpected final fight count';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-success' AND kind='card_update')) <> 3 THEN
    RAISE EXCEPTION 'Publication log incomplete';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-success' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Add-fight proposal not marked published';
  END IF;
  -- Retry after events.updated_at changed must be idempotent and perform no writes.
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000002','pfl-test-success',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Idempotent retry failed: %', r;
  END IF;
END $$;

-- Une erreur injectée après les déplacements et l'ajout doit annuler toute la transaction.
SELECT public.test_seed_event('pfl-test-rollback','00000000-0000-0000-0000-000000000003');
CREATE FUNCTION public.test_fail_publication_log()
RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
  IF NEW.operation = 'insert' AND NEW.payload->>'fighter_a' = 'Fighter Echo' THEN
    RAISE EXCEPTION 'injected rollback test failure';
  END IF;
  RETURN NEW;
END $$;
CREATE TRIGGER test_fail_publication_log
BEFORE INSERT ON public.publication_log
FOR EACH ROW EXECUTE FUNCTION public.test_fail_publication_log();

DO $$
DECLARE failed boolean := false;
BEGIN
  BEGIN
    PERFORM public.publish_pfl_position_reconciliation_v1(
      '00000000-0000-0000-0000-000000000003','pfl-test-rollback',true);
  EXCEPTION WHEN OTHERS THEN
    IF SQLERRM = 'injected rollback test failure' THEN
      failed := true;
    ELSE
      RAISE;
    END IF;
  END;
  IF NOT failed THEN RAISE EXCEPTION 'Expected injected failure did not occur'; END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-rollback') <> 2
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Alpha' AND position=0)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-rollback'
                    AND fighter_a='Fighter Charlie' AND position=1) THEN
    RAISE EXCEPTION 'Rollback did not restore original fight positions';
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id='pfl-test-rollback'
             AND kind='card_update') THEN
    RAISE EXCEPTION 'Rollback left a publication parent proposal';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-rollback'
      AND kind='add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Rollback did not restore add-fight proposal';
  END IF;
END $$;

SELECT 'PFL PostgreSQL integration tests passed' AS result;

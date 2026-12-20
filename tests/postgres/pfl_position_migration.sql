\set ON_ERROR_STOP on

-- Environnement PostgreSQL jetable : aucune connexion ni donnée Supabase.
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
      journal_key ~ '^[0-9a-f]{64}$'
      AND event_id IS NOT NULL
      AND source_url ~ '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+/?$'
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

-- Reproduit la définition de production de public.publication_url_v1 (relevée en lecture seule) :
-- retire le préfixe https://www. et les barres finales ; ni minuscules ni suppression d'espaces.
CREATE FUNCTION public.publication_url_v1(u text, year_alias boolean)
RETURNS text
LANGUAGE sql
IMMUTABLE
SET search_path TO 'pg_catalog', 'public'
AS $$
  select case when year_alias then regexp_replace(rtrim(regexp_replace(u,'^https://www[.]','https://'),'/'),'-20[0-9]{2}$','')
         else rtrim(regexp_replace(u,'^https://www[.]','https://'),'/') end;
$$;

\ir ../../supabase/migrations/20261219235512_pfl_position_reconciliation_v1.sql

-- Les résultats SQL doivent correspondre aux vecteurs Python de normalize_name().
DO $$
DECLARE
  v_pair jsonb;
BEGIN
  v_pair := public.pfl_position_pair_v1(jsonb_build_object(
    'fighter_a', 'Élodie Yañez', 'fighter_b', 'Straße'
  ));
  IF v_pair <> '["elodie yanez", "strae"]'::jsonb THEN
    RAISE EXCEPTION 'NFKD/ASCII normalization mismatch for accents and sharp-s: %', v_pair;
  END IF;

  v_pair := public.pfl_position_pair_v1(jsonb_build_object(
    'fighter_a', 'Æneas O’Flannagan', 'fighter_b', 'Łukasz Brzeski'
  ));
  IF v_pair <> '["neas oflannagan", "ukasz brzeski"]'::jsonb THEN
    RAISE EXCEPTION 'NFKD/ASCII normalization mismatch for ligatures and non-ASCII letters: %', v_pair;
  END IF;

  v_pair := public.pfl_position_pair_v1(jsonb_build_object(
    'fighter_a', 'ﬀernandez', 'fighter_b', 'Ødegaard'
  ));
  IF v_pair <> '["degaard", "ffernandez"]'::jsonb THEN
    RAISE EXCEPTION 'NFKD compatibility decomposition mismatch: %', v_pair;
  END IF;
END;
$$;

-- Construit un rapport réaliste avec deux combats à permuter et un nouveau combat.
-- p_mode fait varier les preuves de collecte : verified (défaut), absent, invalid, missing,
-- algorithm, http_503, fetched_bad, fetched_stale, fetched_future.
CREATE FUNCTION public.test_seed_event(p_event_id text, p_run_id uuid, p_mode text DEFAULT 'verified')
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  v_url text := 'https://pflmma.com/event/pfl-test-2099';
  v_generated timestamptz := clock_timestamp();
  v_report jsonb;
  v_plan jsonb;
  v_entry jsonb;
  v_evidence jsonb;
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

  v_evidence := jsonb_build_object(
    'status','verified','reason','','algorithm','sha256_utf8_after_redact',
    'received',jsonb_build_object(
      'card_html_sha256',repeat('a',64),'page_html_sha256',repeat('b',64),'http_status',200,
      'fetched_at',to_char((v_generated - interval '1 minute') AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')
    ),
    'computed',jsonb_build_object('card_html_sha256',repeat('a',64),'page_html_sha256',repeat('b',64))
  );
  IF p_mode = 'absent' THEN
    v_evidence := jsonb_build_object('status','absent','reason','evidence_absent');
  ELSIF p_mode = 'invalid' THEN
    v_evidence := jsonb_build_object('status','invalid','reason','card_fingerprint_mismatch','received','{}'::jsonb);
  ELSIF p_mode = 'algorithm' THEN
    v_evidence := jsonb_set(v_evidence, '{algorithm}', '"sha1_utf8_after_redact"'::jsonb);
  ELSIF p_mode = 'http_503' THEN
    v_evidence := jsonb_set(v_evidence, '{received,http_status}', '503'::jsonb);
  ELSIF p_mode = 'fetched_bad' THEN
    v_evidence := jsonb_set(v_evidence, '{received,fetched_at}', '"now"'::jsonb);
  ELSIF p_mode = 'fetched_stale' THEN
    v_evidence := jsonb_set(v_evidence, '{received,fetched_at}',
      to_jsonb(to_char((v_generated - interval '2 days') AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')));
  ELSIF p_mode = 'fetched_future' THEN
    v_evidence := jsonb_set(v_evidence, '{received,fetched_at}',
      to_jsonb(to_char((v_generated + interval '1 minute') AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')));
  END IF;

  v_entry := jsonb_build_object(
    'event_id',p_event_id,'source_url',v_url,
    'source_validation',jsonb_build_object('can_reconcile',true),
    'section_detection',jsonb_build_object('complete',true,'allocation','complete'),
    'observed_fights',jsonb_build_array(
      jsonb_build_object('fighter_a','Fighter Alpha','fighter_b','Fighter Bravo'),
      jsonb_build_object('fighter_a','Fighter Charlie','fighter_b','Fighter Delta'),
      jsonb_build_object('fighter_a','Fighter Echo','fighter_b','Fighter Foxtrot')
    ),
    'position_reconciliation',v_plan
  );
  IF p_mode <> 'missing' THEN
    v_entry := v_entry || jsonb_build_object('source_evidence', v_evidence);
  END IF;

  v_report := jsonb_build_object(
    'mode','pfl_reconciliation_report','automatic_publication',false,
    'errors','[]'::jsonb,'coverage',jsonb_build_object('complete',true),
    'generated_at',v_generated,
    'reports',jsonb_build_array(v_entry)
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
    p_run_id,p_event_id,'add_fight','pending',v_url,'official',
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
      AND journal_key ~ '^[0-9a-f]{64}$'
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

-- Empreinte de l'état complet des tables : un refus ne doit modifier aucune ligne, journal compris.
CREATE FUNCTION public.test_state_digest()
RETURNS text LANGUAGE sql AS $$
  SELECT md5(concat_ws('|',
    (SELECT coalesce(string_agg(t::text, ';' ORDER BY t::text), '') FROM public.events t),
    (SELECT coalesce(string_agg(t::text, ';' ORDER BY t::text), '') FROM public.event_cards t),
    (SELECT coalesce(string_agg(t::text, ';' ORDER BY t::text), '') FROM public.fights t),
    (SELECT coalesce(string_agg(t::text, ';' ORDER BY t::text), '') FROM public.ingest_runs t),
    (SELECT coalesce(string_agg(t::text, ';' ORDER BY t::text), '') FROM public.proposals t),
    (SELECT coalesce(string_agg(t::text, ';' ORDER BY t::text), '') FROM public.proposal_decisions t),
    (SELECT coalesce(string_agg(t::text, ';' ORDER BY t::text), '') FROM public.publication_log t)
  ));
$$;

-- Refus : chaque cas doit renvoyer review_required avec le motif attendu et ne rien écrire.
-- Le mode repeated_fighter place « Fighter Alpha » dans deux combats observés (le plan, le rapport et la
-- proposition d'ajout restent cohérents entre eux) : la fonction doit refuser avec fighter_appears_in_multiple_fights.
CREATE FUNCTION public.test_expect_refusal(p_event text, p_run uuid, p_mode text, p_reason text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  r jsonb;
  v_before text;
  v_seed_mode text := CASE WHEN p_mode IN ('hash_mismatch','snapshot_changed','stale_report','url_case','repeated_fighter')
                           THEN 'verified' ELSE p_mode END;
BEGIN
  PERFORM public.test_seed_event(p_event, p_run, v_seed_mode);
  IF p_mode = 'hash_mismatch' THEN
    UPDATE public.ingest_runs SET source_sha256 = repeat('0',64) WHERE id = p_run;
  ELSIF p_mode = 'snapshot_changed' THEN
    UPDATE public.fights SET position = 5 WHERE event_id = p_event AND fighter_a = 'Fighter Alpha';
  ELSIF p_mode = 'stale_report' THEN
    UPDATE public.ingest_runs
    SET extra = jsonb_set(extra, '{report,generated_at}',
      to_jsonb(to_char((clock_timestamp() - interval '2 days') AT TIME ZONE 'UTC', 'YYYY-MM-DD"T"HH24:MI:SS.MS"Z"')))
    WHERE id = p_run;
    UPDATE public.ingest_runs
    SET source_sha256 = encode(sha256(convert_to((extra->'report')::text,'UTF8')),'hex')
    WHERE id = p_run;
  ELSIF p_mode = 'url_case' THEN
    UPDATE public.events SET url = 'https://pflmma.com/event/PFL-test-2099' WHERE id = p_event;
  ELSIF p_mode = 'repeated_fighter' THEN
    UPDATE public.ingest_runs
    SET extra = jsonb_set(jsonb_set(jsonb_set(extra,
      '{report,reports,0,observed_fights,2,fighter_a}', '"Fighter Alpha"'::jsonb),
      '{report,reports,0,position_reconciliation,desired_fights,2,fighter_a}', '"Fighter Alpha"'::jsonb),
      '{report,reports,0,position_reconciliation,new_fights,0,fighter_a}', '"Fighter Alpha"'::jsonb)
    WHERE id = p_run;
    UPDATE public.ingest_runs
    SET source_sha256 = encode(sha256(convert_to((extra->'report')::text,'UTF8')),'hex')
    WHERE id = p_run;
    UPDATE public.proposals
    SET payload = jsonb_set(payload, '{fighter_a}', '"Fighter Alpha"'::jsonb)
    WHERE event_id = p_event AND kind = 'add_fight';
  END IF;

  v_before := public.test_state_digest();
  r := public.publish_pfl_position_reconciliation_v1(p_run, p_event, true);
  IF r->>'status' <> 'review_required' OR r->>'reason' <> p_reason
     OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Expected review_required/% for mode %, got %', p_reason, p_mode, r;
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id = p_event) <> 2 THEN
    RAISE EXCEPTION 'Refusal % changed the number of fights', p_mode;
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id = p_event AND kind = 'card_update') THEN
    RAISE EXCEPTION 'Refusal % left a publication parent proposal', p_mode;
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id = p_event AND kind = 'add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Refusal % changed the add-fight proposal', p_mode;
  END IF;
  IF EXISTS (SELECT 1 FROM public.publication_log WHERE proposal_id IN
             (SELECT id FROM public.proposals WHERE event_id = p_event)) THEN
    RAISE EXCEPTION 'Refusal % wrote a publication log entry', p_mode;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before THEN
    RAISE EXCEPTION 'Refusal % modified at least one table', p_mode;
  END IF;
END;
$$;

SELECT public.test_expect_refusal('pfl-test-ev-absent',     '00000000-0000-0000-0000-000000000004', 'absent',         'source_evidence_not_verified');
SELECT public.test_expect_refusal('pfl-test-ev-invalid',    '00000000-0000-0000-0000-000000000005', 'invalid',        'source_evidence_not_verified');
SELECT public.test_expect_refusal('pfl-test-ev-missing',    '00000000-0000-0000-0000-000000000006', 'missing',        'source_evidence_not_verified');
SELECT public.test_expect_refusal('pfl-test-ev-algorithm',  '00000000-0000-0000-0000-000000000007', 'algorithm',      'source_evidence_not_verified');
SELECT public.test_expect_refusal('pfl-test-ev-http',       '00000000-0000-0000-0000-000000000008', 'http_503',       'source_evidence_http_status_invalid');
SELECT public.test_expect_refusal('pfl-test-ev-badtime',    '00000000-0000-0000-0000-000000000009', 'fetched_bad',    'source_evidence_fetched_at_invalid');
SELECT public.test_expect_refusal('pfl-test-ev-stale',      '00000000-0000-0000-0000-00000000000a', 'fetched_stale',  'source_evidence_stale');
SELECT public.test_expect_refusal('pfl-test-ev-future',     '00000000-0000-0000-0000-00000000000b', 'fetched_future', 'source_evidence_fetched_after_report');
SELECT public.test_expect_refusal('pfl-test-hash',          '00000000-0000-0000-0000-00000000000c', 'hash_mismatch',  'report_hash_mismatch');
SELECT public.test_expect_refusal('pfl-test-snapshot',      '00000000-0000-0000-0000-00000000000d', 'snapshot_changed', 'active_fight_snapshot_changed');
SELECT public.test_expect_refusal('pfl-test-stale-report',  '00000000-0000-0000-0000-00000000000e', 'stale_report',   'report_stale_or_event_changed');
SELECT public.test_expect_refusal('pfl-test-url-case',      '00000000-0000-0000-0000-00000000000f', 'url_case',       'official_source_event_mismatch');
SELECT public.test_expect_refusal('pfl-test-repeat',        '00000000-0000-0000-0000-000000000010', 'repeated_fighter', 'fighter_appears_in_multiple_fights');

-- ===========================================================================
-- Cartes inactives : seul un combat d'une carte active est un combat déjà présent (comme active_card_fights()).
-- Ces scénarios s'exécutent avant l'injection d'erreur ci-dessous, qui ferait échouer toute insertion de « Fighter Echo ».
-- ===========================================================================
CREATE FUNCTION public.test_add_inactive_card(p_event text, p_card integer)
RETURNS void LANGUAGE sql AS $$
  INSERT INTO public.event_cards(event_id, position, is_active, name)
  VALUES (p_event, p_card, false, 'Old Card');
$$;

-- Redirige le nouveau combat du plan (desired_fights[2] et new_fights[0]) vers une autre carte,
-- puis recalcule l'empreinte du rapport comme le font les autres cas de test.
CREATE FUNCTION public.test_retarget_new_fight(p_run uuid, p_card integer)
RETURNS void LANGUAGE plpgsql AS $$
BEGIN
  UPDATE public.ingest_runs
  SET extra = jsonb_set(jsonb_set(extra,
    '{report,reports,0,position_reconciliation,desired_fights,2,card_position}', to_jsonb(p_card)),
    '{report,reports,0,position_reconciliation,new_fights,0,card_position}', to_jsonb(p_card))
  WHERE id = p_run;
  UPDATE public.ingest_runs
  SET source_sha256 = encode(sha256(convert_to((extra->'report')::text,'UTF8')),'hex')
  WHERE id = p_run;
END;
$$;

-- Refus sur un état déjà préparé : motif exact, aucune écriture, aucun journal, proposition intacte.
CREATE FUNCTION public.test_expect_prepared_refusal(p_event text, p_run uuid, p_reason text)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  r jsonb;
  v_before text := public.test_state_digest();
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(p_run, p_event, true);
  IF r->>'status' <> 'review_required' OR r->>'reason' <> p_reason
     OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Expected review_required/% for %, got %', p_reason, p_event, r;
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id = p_event AND kind = 'card_update') THEN
    RAISE EXCEPTION 'Refusal for % left a publication parent proposal', p_event;
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id = p_event AND kind = 'add_fight') <> 'pending' THEN
    RAISE EXCEPTION 'Refusal for % changed the add-fight proposal', p_event;
  END IF;
  IF EXISTS (SELECT 1 FROM public.publication_log WHERE proposal_id IN
             (SELECT id FROM public.proposals WHERE event_id = p_event)) THEN
    RAISE EXCEPTION 'Refusal for % wrote a publication log entry', p_event;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before THEN
    RAISE EXCEPTION 'Refusal for % modified at least one table', p_event;
  END IF;
END;
$$;

-- Scénario A : le combat n'existe que sur une carte inactive -> prévisualisation et publication réussissent.
SELECT public.test_seed_event('pfl-test-inactive-ok', '00000000-0000-0000-0000-000000000011');
SELECT public.test_add_inactive_card('pfl-test-inactive-ok', 2);
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-inactive-ok', 2, 0, 'Fighter Echo', 'Fighter Foxtrot');
DO $$
DECLARE
  r jsonb;
  v_before text;
BEGIN
  v_before := public.test_state_digest();
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000011','pfl-test-inactive-ok',false);
  IF r->>'status' <> 'preview' OR (r->>'new_fights')::integer <> 1 OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Scenario A preview failed: %', r;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before THEN
    RAISE EXCEPTION 'Scenario A preview wrote data';
  END IF;
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000011','pfl-test-inactive-ok',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Scenario A publication failed: %', r;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-inactive-ok'
                 AND fighter_a='Fighter Echo' AND fighter_b='Fighter Foxtrot'
                 AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'Scenario A: new fight not inserted on the active card';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-ok'
      AND card_position=2 AND position=0
      AND fighter_a='Fighter Echo' AND fighter_b='Fighter Foxtrot') <> 1 THEN
    RAISE EXCEPTION 'Scenario A: inactive-card fight was modified';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-ok') <> 4 THEN
    RAISE EXCEPTION 'Scenario A: unexpected fight count';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-inactive-ok' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Scenario A: add-fight proposal not published';
  END IF;
  IF (SELECT count(*) FROM public.proposal_decisions WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-inactive-ok')) <> 2 THEN
    RAISE EXCEPTION 'Scenario A: proposal decisions incomplete';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-inactive-ok' AND kind='card_update')) <> 3 THEN
    RAISE EXCEPTION 'Scenario A: publication log incomplete';
  END IF;
  IF EXISTS (SELECT 1 FROM public.publication_log
             WHERE target_key = jsonb_build_array('pfl-test-inactive-ok', 2, 0)::text) THEN
    RAISE EXCEPTION 'Scenario A: the inactive-card slot was journaled';
  END IF;
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000011','pfl-test-inactive-ok',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Scenario A: retry is not idempotent: %', r;
  END IF;
END $$;

-- Scénario B : le même combat existe déjà sur une carte active -> refus conservé, sans aucune écriture.
-- B1 : même ordre des combattants.
SELECT public.test_seed_event('pfl-test-active-dup', '00000000-0000-0000-0000-000000000012');
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-active-dup', 0, 0, 'Fighter Echo', 'Fighter Foxtrot');
SELECT public.test_expect_prepared_refusal('pfl-test-active-dup',
  '00000000-0000-0000-0000-000000000012', 'new_fight_already_exists_in_event');

-- B2 : ordre inversé des combattants.
SELECT public.test_seed_event('pfl-test-active-dup-rev', '00000000-0000-0000-0000-000000000013');
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-active-dup-rev', 0, 0, 'Fighter Foxtrot', 'Fighter Echo');
SELECT public.test_expect_prepared_refusal('pfl-test-active-dup-rev',
  '00000000-0000-0000-0000-000000000013', 'new_fight_already_exists_in_event');

-- B3 : la même paire existe à la fois sur une carte inactive et sur une carte active.
SELECT public.test_seed_event('pfl-test-dup-both', '00000000-0000-0000-0000-000000000014');
SELECT public.test_add_inactive_card('pfl-test-dup-both', 2);
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-dup-both', 2, 0, 'Fighter Echo', 'Fighter Foxtrot'),
       ('pfl-test-dup-both', 0, 0, 'Fighter Echo', 'Fighter Foxtrot');
SELECT public.test_expect_prepared_refusal('pfl-test-dup-both',
  '00000000-0000-0000-0000-000000000014', 'new_fight_already_exists_in_event');

-- Scénario C : non-régression des gardes existantes (ils ne prouvent pas directement le correctif A).
-- C1 : le plan vise une carte inactive, où le combat existe déjà.
SELECT public.test_seed_event('pfl-test-target-inactive', '00000000-0000-0000-0000-000000000015');
SELECT public.test_add_inactive_card('pfl-test-target-inactive', 2);
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-target-inactive', 2, 0, 'Fighter Echo', 'Fighter Foxtrot');
SELECT public.test_retarget_new_fight('00000000-0000-0000-0000-000000000015', 2);
SELECT public.test_expect_prepared_refusal('pfl-test-target-inactive',
  '00000000-0000-0000-0000-000000000015', 'target_card_not_active');

-- C2 : le plan vise une carte qui n'existe pas.
SELECT public.test_seed_event('pfl-test-target-missing', '00000000-0000-0000-0000-000000000016');
SELECT public.test_retarget_new_fight('00000000-0000-0000-0000-000000000016', 9);
SELECT public.test_expect_prepared_refusal('pfl-test-target-missing',
  '00000000-0000-0000-0000-000000000016', 'target_card_not_active');

-- C3 : une carte active du rapport est désactivée après la génération du rapport.
SELECT public.test_seed_event('pfl-test-card-deactivated', '00000000-0000-0000-0000-000000000017');
SELECT public.test_add_inactive_card('pfl-test-card-deactivated', 2);
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-card-deactivated', 2, 0, 'Fighter Echo', 'Fighter Foxtrot');
UPDATE public.event_cards SET is_active = false
WHERE event_id = 'pfl-test-card-deactivated' AND position = 1;
SELECT public.test_expect_prepared_refusal('pfl-test-card-deactivated',
  '00000000-0000-0000-0000-000000000017', 'active_card_count_changed');

-- Scénario D : un combat historique à noms non latins sur une carte inactive ne doit pas faire lever
-- « Invalid fighter pair » dans le contrôle des doublons (prévisualisation).
SELECT public.test_seed_event('pfl-test-inactive-nonlatin', '00000000-0000-0000-0000-000000000018');
SELECT public.test_add_inactive_card('pfl-test-inactive-nonlatin', 2);
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-inactive-nonlatin', 2, 0, 'Νίκος Παπαδόπουλος', 'Γιώργος Ιωάννου');
DO $$
DECLARE
  r jsonb;
  v_before text;
BEGIN
  v_before := public.test_state_digest();
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000018','pfl-test-inactive-nonlatin',false);
  IF r->>'status' <> 'preview' OR (r->>'new_fights')::integer <> 1 OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Scenario D preview failed: %', r;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before THEN
    RAISE EXCEPTION 'Scenario D preview wrote data';
  END IF;
END $$;

-- Scénario E : publication réelle avec un combat à noms grecs sur une carte inactive.
-- Exerce le contrôle des doublons (correction A) et le repositionnement des combats existants (correction B).
SELECT public.test_seed_event('pfl-test-inactive-nonlatin-apply', '00000000-0000-0000-0000-000000000019');
SELECT public.test_add_inactive_card('pfl-test-inactive-nonlatin-apply', 2);
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-inactive-nonlatin-apply', 2, 0, 'Νίκος Παπαδόπουλος', 'Γιώργος Ιωάννου');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000019','pfl-test-inactive-nonlatin-apply',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Scenario E publication failed: %', r;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-inactive-nonlatin-apply'
                 AND fighter_a='Fighter Alpha' AND card_position=1 AND position=1)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-inactive-nonlatin-apply'
                    AND fighter_a='Fighter Charlie' AND card_position=1 AND position=0)
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-inactive-nonlatin-apply'
                    AND fighter_a='Fighter Echo' AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'Scenario E: active fights not repositioned as planned';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-nonlatin-apply'
      AND card_position=2 AND position=0
      AND fighter_a='Νίκος Παπαδόπουλος' AND fighter_b='Γιώργος Ιωάννου') <> 1 THEN
    RAISE EXCEPTION 'Scenario E: inactive-card fight was modified';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-nonlatin-apply') <> 4 THEN
    RAISE EXCEPTION 'Scenario E: unexpected fight count';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-inactive-nonlatin-apply' AND kind='card_update')) <> 3 THEN
    RAISE EXCEPTION 'Scenario E: publication log incomplete';
  END IF;
  IF (SELECT status FROM public.proposals WHERE event_id='pfl-test-inactive-nonlatin-apply' AND kind='add_fight') <> 'published' THEN
    RAISE EXCEPTION 'Scenario E: add-fight proposal not published';
  END IF;
END $$;

-- Scénario F : la même paire existe sur une carte inactive et sur une carte active ; seule la copie active est déplacée.
SELECT public.test_seed_event('pfl-test-inactive-copy', '00000000-0000-0000-0000-00000000001a');
SELECT public.test_add_inactive_card('pfl-test-inactive-copy', 2);
INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
VALUES ('pfl-test-inactive-copy', 2, 0, 'Fighter Alpha', 'Fighter Bravo');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-00000000001a','pfl-test-inactive-copy',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Scenario F publication failed: %', r;
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-copy'
      AND card_position=2 AND position=0
      AND fighter_a='Fighter Alpha' AND fighter_b='Fighter Bravo') <> 1 THEN
    RAISE EXCEPTION 'Scenario F: inactive copy was moved or modified';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-copy'
      AND card_position=1 AND position=1
      AND fighter_a='Fighter Alpha' AND fighter_b='Fighter Bravo') <> 1 THEN
    RAISE EXCEPTION 'Scenario F: active copy not repositioned';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-copy'
      AND fighter_a='Fighter Alpha') <> 2
     OR (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-inactive-copy') <> 4 THEN
    RAISE EXCEPTION 'Scenario F: unexpected fight count';
  END IF;
END $$;

-- Scénario G : propositions add_fight historiques dont le payload n'a pas la structure attendue.
-- Elles remplissent toutes les autres conditions de la recherche (même événement, même source officielle,
-- add_fight, pending) : seule la structure du payload les distingue des propositions PFL valides.
CREATE FUNCTION public.test_add_legacy_proposals(p_event text, p_run uuid)
RETURNS void LANGUAGE plpgsql AS $$
DECLARE v_payload jsonb;
BEGIN
  FOR v_payload IN SELECT value FROM jsonb_array_elements($j$[
    {},
    {"fighter_a": "Fighter Echo"},
    {"fighter_b": "Fighter Foxtrot"},
    {"fighter_a": 1, "fighter_b": "Fighter Foxtrot"},
    {"fighter_a": "Fighter Echo", "fighter_b": true},
    {"fighter_a": null, "fighter_b": null},
    {"fighter_a": ["Fighter Echo"], "fighter_b": {"name": "Fighter Foxtrot"}},
    {"fighter_a": "", "fighter_b": "Fighter Foxtrot"},
    {"fighter_a": "   ", "fighter_b": "   "},
    {"fighter_a": "Fighter Echo", "fighter_b": "Fighter Echo"},
    {"fighter_a": "Νίκος Παπαδόπουλος", "fighter_b": "Γιώργος Ιωάννου"},
    {"observed_fights": [["Fighter Echo", "Fighter Foxtrot"]], "new_pairs": [["Fighter Echo", "Fighter Foxtrot"]]}
  ]$j$::jsonb) LOOP
    INSERT INTO public.proposals(ingest_run_id, event_id, kind, status, source_url, source_kind, payload, evidence, reason)
    VALUES (p_run, p_event, 'add_fight', 'pending', 'https://pflmma.com/event/pfl-test-2099', 'official',
            v_payload, '{}'::jsonb, 'legacy proposal');
  END LOOP;
END;
$$;

CREATE FUNCTION public.test_legacy_digest(p_event text)
RETURNS text LANGUAGE sql AS $$
  SELECT md5(count(*)::text || coalesce(string_agg(t::text, ';' ORDER BY t.payload::text), ''))
  FROM public.proposals t WHERE t.event_id = p_event AND t.reason = 'legacy proposal';
$$;

-- G0 : la variante tolérante renvoie NULL pour tout payload incompatible, la même valeur que
-- pfl_position_pair_v1 pour un payload valide, et pfl_position_pair_v1 lui-même reste strict.
DO $$
DECLARE
  v_payload jsonb;
  v_failed boolean;
BEGIN
  FOR v_payload IN SELECT value FROM jsonb_array_elements($j$[
    {}, {"fighter_a": "A"}, {"fighter_b": "B"}, {"fighter_a": 1, "fighter_b": "B"},
    {"fighter_a": "A", "fighter_b": false}, {"fighter_a": null, "fighter_b": null},
    {"fighter_a": [], "fighter_b": {}}, {"fighter_a": "", "fighter_b": "B"}, {"fighter_a": " ", "fighter_b": " "},
    {"fighter_a": "A", "fighter_b": "a"}, {"fighter_a": "Νίκος", "fighter_b": "Γιώργος"},
    {"new_pairs": [["A", "B"]]}
  ]$j$::jsonb) LOOP
    IF public.pfl_position_pair_or_null_v1(v_payload) IS NOT NULL THEN
      RAISE EXCEPTION 'Scenario G0: expected NULL for payload %', v_payload;
    END IF;
    v_failed := false;
    BEGIN
      PERFORM public.pfl_position_pair_v1(v_payload);
    EXCEPTION WHEN raise_exception THEN
      v_failed := true;
    END;
    IF NOT v_failed THEN
      RAISE EXCEPTION 'Scenario G0: pfl_position_pair_v1 must stay strict for payload %', v_payload;
    END IF;
  END LOOP;
  IF public.pfl_position_pair_or_null_v1('{"fighter_a": "  Bob Roy ", "fighter_b": "Ana Lee"}'::jsonb)
     IS DISTINCT FROM public.pfl_position_pair_v1('{"fighter_a": "Ana Lee", "fighter_b": "Bob Roy"}'::jsonb)
     OR public.pfl_position_pair_or_null_v1('{"fighter_a": "Ana Lee", "fighter_b": "Bob Roy"}'::jsonb)
        <> '["ana lee", "bob roy"]'::jsonb THEN
    RAISE EXCEPTION 'Scenario G0: valid payload not handled like pfl_position_pair_v1';
  END IF;
END $$;

-- G0 (suite) : les messages et le SQLSTATE émis par la fonction d'origine sont exactement ceux que le wrapper convertit.
DO $$
DECLARE
  v_case record;
  v_state text;
  v_message text;
BEGIN
  FOR v_case IN SELECT * FROM (VALUES
    ('{}'::jsonb, 'Invalid fighter names'),
    ('{"fighter_a": 1, "fighter_b": "B"}'::jsonb, 'Invalid fighter names'),
    ('{"fighter_a": "A", "fighter_b": null}'::jsonb, 'Invalid fighter names'),
    ('{"fighter_a": "", "fighter_b": "B"}'::jsonb, 'Invalid fighter pair'),
    ('{"fighter_a": "A", "fighter_b": "a"}'::jsonb, 'Invalid fighter pair'),
    ('{"fighter_a": "Νίκος", "fighter_b": "Γιώργος"}'::jsonb, 'Invalid fighter pair')
  ) AS t(payload, expected) LOOP
    BEGIN
      PERFORM public.pfl_position_pair_v1(v_case.payload);
      RAISE EXCEPTION 'Scenario G0: no exception for payload %', v_case.payload;
    EXCEPTION WHEN OTHERS THEN
      GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_message = MESSAGE_TEXT;
      IF v_state <> 'P0001' OR v_message <> v_case.expected THEN
        RAISE EXCEPTION 'Scenario G0: unexpected error % / % for payload % (expected P0001 / %)',
          v_state, v_message, v_case.payload, v_case.expected;
      END IF;
    END;
  END LOOP;
END $$;

-- G1 : la proposition PFL valide reste reconnue et publiée ; les propositions historiques ne provoquent
-- aucune exception (prévisualisation puis publication) et restent strictement inchangées.
SELECT public.test_seed_event('pfl-test-legacy-ok', '00000000-0000-0000-0000-00000000001b');
SELECT public.test_add_legacy_proposals('pfl-test-legacy-ok', '00000000-0000-0000-0000-00000000001b');
DO $$
DECLARE
  r jsonb;
  v_before text;
  v_legacy text;
BEGIN
  v_before := public.test_state_digest();
  v_legacy := public.test_legacy_digest('pfl-test-legacy-ok');
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-00000000001b','pfl-test-legacy-ok',false);
  IF r->>'status' <> 'preview' OR (r->>'new_fights')::integer <> 1 OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Scenario G1 preview failed: %', r;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before THEN
    RAISE EXCEPTION 'Scenario G1 preview wrote data';
  END IF;
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-00000000001b','pfl-test-legacy-ok',true);
  IF r->>'status' <> 'published' OR (r->>'new_fights')::integer <> 1
     OR (r->>'repositioned_fights')::integer <> 2 THEN
    RAISE EXCEPTION 'Scenario G1 publication failed: %', r;
  END IF;
  IF (SELECT count(*) FROM public.proposals WHERE event_id='pfl-test-legacy-ok'
      AND kind='add_fight' AND reason='test proposal' AND status='published') <> 1 THEN
    RAISE EXCEPTION 'Scenario G1: the valid add-fight proposal was not published exactly once';
  END IF;
  IF public.test_legacy_digest('pfl-test-legacy-ok') IS DISTINCT FROM v_legacy
     OR (SELECT count(*) FROM public.proposals WHERE event_id='pfl-test-legacy-ok'
         AND reason='legacy proposal' AND status='pending') <> 12 THEN
    RAISE EXCEPTION 'Scenario G1: a legacy proposal was modified or published';
  END IF;
  IF (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-legacy-ok') <> 3
     OR NOT EXISTS (SELECT 1 FROM public.fights WHERE event_id='pfl-test-legacy-ok'
                    AND fighter_a='Fighter Echo' AND fighter_b='Fighter Foxtrot'
                    AND card_position=1 AND position=2) THEN
    RAISE EXCEPTION 'Scenario G1: unexpected fights';
  END IF;
  IF (SELECT count(*) FROM public.publication_log WHERE proposal_id IN
      (SELECT id FROM public.proposals WHERE event_id='pfl-test-legacy-ok' AND kind='card_update')) <> 3
     OR (SELECT count(*) FROM public.proposal_decisions WHERE proposal_id IN
         (SELECT id FROM public.proposals WHERE event_id='pfl-test-legacy-ok')) <> 2 THEN
    RAISE EXCEPTION 'Scenario G1: journal inconsistent';
  END IF;
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-00000000001b','pfl-test-legacy-ok',true);
  IF r->>'status' <> 'already_published' OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Scenario G1: retry is not idempotent: %', r;
  END IF;
END $$;

-- G2 : sans proposition valide, seules des propositions historiques existent : refus conservé, sans exception ni écriture.
SELECT public.test_seed_event('pfl-test-legacy-missing', '00000000-0000-0000-0000-00000000001c');
DELETE FROM public.proposals WHERE event_id = 'pfl-test-legacy-missing' AND reason = 'test proposal';
SELECT public.test_add_legacy_proposals('pfl-test-legacy-missing', '00000000-0000-0000-0000-00000000001c');
DO $$
DECLARE
  r jsonb;
  v_before text := public.test_state_digest();
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-00000000001c','pfl-test-legacy-missing',true);
  IF r->>'status' <> 'review_required' OR r->>'reason' <> 'new_fight_proposal_missing_or_ambiguous'
     OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Scenario G2: expected the missing-proposal refusal, got %', r;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before
     OR EXISTS (SELECT 1 FROM public.proposals WHERE event_id='pfl-test-legacy-missing' AND kind='card_update')
     OR (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-legacy-missing') <> 2 THEN
    RAISE EXCEPTION 'Scenario G2: the refusal wrote data';
  END IF;
END $$;

-- G3 : deux propositions valides pour la même paire (ordre inversé) en présence de propositions historiques : refus d'ambiguïté conservé.
SELECT public.test_seed_event('pfl-test-legacy-ambiguous', '00000000-0000-0000-0000-00000000001d');
INSERT INTO public.proposals(ingest_run_id, event_id, kind, status, source_url, source_kind, payload, evidence, reason)
VALUES ('00000000-0000-0000-0000-00000000001d', 'pfl-test-legacy-ambiguous', 'add_fight', 'pending',
        'https://pflmma.com/event/pfl-test-2099', 'official',
        '{"fighter_a": "Fighter Foxtrot", "fighter_b": "Fighter Echo"}'::jsonb, '{}'::jsonb, 'test proposal');
SELECT public.test_add_legacy_proposals('pfl-test-legacy-ambiguous', '00000000-0000-0000-0000-00000000001d');
DO $$
DECLARE
  r jsonb;
  v_before text := public.test_state_digest();
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-00000000001d','pfl-test-legacy-ambiguous',true);
  IF r->>'status' <> 'review_required' OR r->>'reason' <> 'new_fight_proposal_missing_or_ambiguous'
     OR (r->>'agenda_writes')::boolean THEN
    RAISE EXCEPTION 'Scenario G3: expected the ambiguity refusal, got %', r;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before
     OR (SELECT count(*) FROM public.fights WHERE event_id='pfl-test-legacy-ambiguous') <> 2 THEN
    RAISE EXCEPTION 'Scenario G3: the refusal wrote data';
  END IF;
END $$;

-- G4 : une erreur P0001 inattendue, ou d'un autre SQLSTATE, n'est jamais masquée par le wrapper.
-- La fonction d'origine est remplacée UNIQUEMENT à l'intérieur d'une transaction, puis restaurée par ROLLBACK
-- (le DDL de PostgreSQL est transactionnel). Aucun changement ne subsiste après le ROLLBACK.
BEGIN;
CREATE OR REPLACE FUNCTION public.pfl_position_pair_v1(p jsonb)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SET search_path = ''
AS $f$
BEGIN
  IF p->>'fighter_a' = '__names__' THEN RAISE EXCEPTION 'Invalid fighter names'; END IF;
  IF p->>'fighter_a' = '__pair__' THEN RAISE EXCEPTION 'Invalid fighter pair'; END IF;
  IF p->>'fighter_a' = '__other_p0001__' THEN RAISE EXCEPTION 'Unexpected PFL test error'; END IF;
  IF p->>'fighter_a' = '__near_message__' THEN RAISE EXCEPTION 'Invalid fighter pair (variant)'; END IF;
  IF p->>'fighter_a' = '__zero__' THEN PERFORM 1 / 0; END IF;
  RETURN jsonb_build_array('stub');
END;
$f$;
DO $$
DECLARE
  v_case record;
  v_state text;
  v_message text;
BEGIN
  IF public.pfl_position_pair_or_null_v1('{"fighter_a": "__names__"}'::jsonb) IS NOT NULL
     OR public.pfl_position_pair_or_null_v1('{"fighter_a": "__pair__"}'::jsonb) IS NOT NULL THEN
    RAISE EXCEPTION 'Scenario G4: the two expected business errors must give NULL';
  END IF;
  IF public.pfl_position_pair_or_null_v1('{"fighter_a": "ok"}'::jsonb) IS DISTINCT FROM '["stub"]'::jsonb THEN
    RAISE EXCEPTION 'Scenario G4: a successful result must be returned unchanged';
  END IF;
  FOR v_case IN SELECT * FROM (VALUES
    ('__other_p0001__', 'P0001', 'Unexpected PFL test error'),
    ('__near_message__', 'P0001', 'Invalid fighter pair (variant)'),
    ('__zero__', '22012', 'division by zero')
  ) AS t(name, state, message) LOOP
    BEGIN
      PERFORM public.pfl_position_pair_or_null_v1(jsonb_build_object('fighter_a', v_case.name));
      RAISE EXCEPTION 'Scenario G4: % was masked by the wrapper', v_case.name;
    EXCEPTION WHEN OTHERS THEN
      GET STACKED DIAGNOSTICS v_state = RETURNED_SQLSTATE, v_message = MESSAGE_TEXT;
      IF v_state <> v_case.state OR v_message <> v_case.message THEN
        RAISE EXCEPTION 'Scenario G4: % was not propagated unchanged (got % / %)', v_case.name, v_state, v_message;
      END IF;
    END;
  END LOOP;
END $$;
ROLLBACK;

-- G4 (suite) : la fonction d'origine est bien restaurée après le ROLLBACK.
DO $$
DECLARE v_failed boolean := false;
BEGIN
  IF public.pfl_position_pair_v1('{"fighter_a": "__other_p0001__", "fighter_b": "Fighter Zulu"}'::jsonb)
     <> '["fighter zulu", "other p0001"]'::jsonb THEN
    RAISE EXCEPTION 'Scenario G4: the original pfl_position_pair_v1 was not restored';
  END IF;
  BEGIN
    PERFORM public.pfl_position_pair_v1('{}'::jsonb);
  EXCEPTION WHEN raise_exception THEN
    v_failed := true;
  END;
  IF NOT v_failed OR public.pfl_position_pair_or_null_v1('{}'::jsonb) IS NOT NULL THEN
    RAISE EXCEPTION 'Scenario G4: the original behaviour was not restored';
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


-- H : la migration versionnée refuse les positions JSON fractionnaires, négatives,
-- hors plage ou d'un type incorrect, avant tout cast vers integer.
CREATE FUNCTION public.test_expect_position_refusal(
  p_event text, p_run uuid, p_path text[], p_value jsonb, p_reason text
) RETURNS void LANGUAGE plpgsql AS $$
DECLARE
  r jsonb;
  v_before text;
BEGIN
  PERFORM public.test_seed_event(p_event, p_run);
  UPDATE public.ingest_runs
    SET extra = jsonb_set(extra, p_path, p_value, false)
    WHERE id = p_run;
  UPDATE public.ingest_runs
    SET source_sha256 = encode(sha256(convert_to((extra->'report')::text,'UTF8')),'hex')
    WHERE id = p_run;

  v_before := public.test_state_digest();
  r := public.publish_pfl_position_reconciliation_v1(p_run, p_event, false);
  IF r->>'status' <> 'review_required' OR r->>'reason' <> p_reason
     OR coalesce((r->>'agenda_writes')::boolean, true) THEN
    RAISE EXCEPTION 'Expected position refusal % at %, got %', p_reason, p_path, r;
  END IF;
  IF public.test_state_digest() IS DISTINCT FROM v_before THEN
    RAISE EXCEPTION 'Invalid position payload changed data at %', p_path;
  END IF;
END;
$$;

SELECT public.test_expect_position_refusal(
  'pfl-test-pos-fraction-card','00000000-0000-0000-0000-000000000021',
  ARRAY['report','reports','0','position_reconciliation','card_snapshot','0','position'],
  '0.5'::jsonb,'active_card_snapshot_invalid');
SELECT public.test_expect_position_refusal(
  'pfl-test-pos-negative-card','00000000-0000-0000-0000-000000000022',
  ARRAY['report','reports','0','position_reconciliation','card_snapshot','0','position'],
  '-1'::jsonb,'active_card_snapshot_invalid');
SELECT public.test_expect_position_refusal(
  'pfl-test-pos-overflow-card','00000000-0000-0000-0000-000000000023',
  ARRAY['report','reports','0','position_reconciliation','card_snapshot','0','position'],
  '2147483648'::jsonb,'active_card_snapshot_invalid');
SELECT public.test_expect_position_refusal(
  'pfl-test-pos-fraction-target','00000000-0000-0000-0000-000000000024',
  ARRAY['report','reports','0','position_reconciliation','desired_fights','0','position'],
  '1.5'::jsonb,'desired_position_invalid');
SELECT public.test_expect_position_refusal(
  'pfl-test-pos-negative-target','00000000-0000-0000-0000-000000000025',
  ARRAY['report','reports','0','position_reconciliation','desired_fights','0','card_position'],
  '-1'::jsonb,'desired_position_invalid');
SELECT public.test_expect_position_refusal(
  'pfl-test-pos-overflow-target','00000000-0000-0000-0000-000000000026',
  ARRAY['report','reports','0','position_reconciliation','desired_fights','0','position'],
  '2147483648'::jsonb,'desired_position_invalid');
SELECT public.test_expect_position_refusal(
  'pfl-test-pos-fraction-current','00000000-0000-0000-0000-000000000027',
  ARRAY['report','reports','0','position_reconciliation','desired_fights','0','current','position'],
  '0.5'::jsonb,'existing_fight_snapshot_missing');
SELECT public.test_expect_position_refusal(
  'pfl-test-pos-string-current','00000000-0000-0000-0000-000000000028',
  ARRAY['report','reports','0','position_reconciliation','desired_fights','0','current','card_position'],
  '"1"'::jsonb,'existing_fight_snapshot_missing');

-- I : une prévisualisation ne prend aucun verrou global SHARE ROW EXCLUSIVE.
SELECT public.test_seed_event('pfl-test-preview-locks','00000000-0000-0000-0000-000000000029');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-000000000029','pfl-test-preview-locks',false);
  IF r->>'status' <> 'preview' THEN
    RAISE EXCEPTION 'Expected preview for lock test, got %', r;
  END IF;
  IF EXISTS (
    SELECT 1 FROM pg_locks
    WHERE pid = pg_backend_pid()
      AND relation = ANY (ARRAY[
        'public.events'::regclass,'public.event_cards'::regclass,'public.fights'::regclass,
        'public.proposals'::regclass,'public.proposal_decisions'::regclass,
        'public.publication_log'::regclass
      ])
      AND mode = 'ShareRowExclusiveLock' AND granted
  ) THEN
    RAISE EXCEPTION 'Preview unexpectedly acquired a global ShareRowExclusiveLock';
  END IF;
END $$;

DROP TRIGGER test_fail_publication_log ON public.publication_log;
DROP FUNCTION public.test_fail_publication_log();

-- J : une publication en base jetable prend les six verrous attendus jusqu'à la fin
-- de la transaction appelante. Ce test vérifie l'acquisition, pas encore la contention
-- entre deux sessions indépendantes.
SELECT public.test_seed_event('pfl-test-apply-locks','00000000-0000-0000-0000-00000000002a');
DO $$
DECLARE r jsonb;
BEGIN
  r := public.publish_pfl_position_reconciliation_v1(
    '00000000-0000-0000-0000-00000000002a','pfl-test-apply-locks',true);
  IF r->>'status' <> 'published' THEN
    RAISE EXCEPTION 'Expected publication for lock test, got %', r;
  END IF;
  IF (
    SELECT count(*) FROM pg_locks
    WHERE pid = pg_backend_pid()
      AND relation = ANY (ARRAY[
        'public.events'::regclass,'public.event_cards'::regclass,'public.fights'::regclass,
        'public.proposals'::regclass,'public.proposal_decisions'::regclass,
        'public.publication_log'::regclass
      ])
      AND mode = 'ShareRowExclusiveLock' AND granted
  ) <> 6 THEN
    RAISE EXCEPTION 'Apply did not retain all six expected global locks';
  END IF;
END $$;


-- K : contention réelle entre deux sessions indépendantes.
-- Le publieur distant conserve ses verrous jusqu'au ROLLBACK explicite ; une écriture
-- locale sur fights doit alors échouer rapidement sur lock_timeout.
CREATE EXTENSION IF NOT EXISTS dblink;
SELECT public.test_seed_event('pfl-test-contention','00000000-0000-0000-0000-00000000002b');
SELECT dblink_connect(
  'pfl_lock_test',
  'host=127.0.0.1 port=5432 dbname=' || current_database() ||
  ' user=' || current_user || ' password=postgres'
);
SELECT dblink_exec('pfl_lock_test','BEGIN');
SELECT result FROM dblink(
  'pfl_lock_test',
  'SELECT public.publish_pfl_position_reconciliation_v1(''00000000-0000-0000-0000-00000000002b'',''pfl-test-contention'',true)'
) AS remote_result(result jsonb);
DO LANGUAGE plpgsql '
DECLARE
  v_blocked boolean := false;
BEGIN
  PERFORM set_config(''lock_timeout'',''250ms'',true);
  BEGIN
    UPDATE public.fights SET position = position
    WHERE event_id = ''pfl-test-contention'';
  EXCEPTION WHEN lock_not_available THEN
    v_blocked := true;
  END;
  IF NOT v_blocked THEN
    RAISE EXCEPTION ''Concurrent write was not blocked by the publication transaction'';
  END IF;
END';
SELECT dblink_exec('pfl_lock_test','ROLLBACK');
SELECT dblink_disconnect('pfl_lock_test');

SELECT 'PFL migration PostgreSQL integration tests passed' AS result;

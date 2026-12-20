-- MIGRATION SUPABASE — publication atomique des positions PFL (v1).
-- Cette migration crée les objets SQL nécessaires ; elle n'active pas la publication.
-- La politique est créée désactivée par défaut. Aucune publication métier n'est déclenchée ici.
-- qui entrent en collision avec la clé primaire (event_id, card_position, position).

-- Validation stricte des positions JSON avant toute conversion vers integer.
-- Le CASE empêche de caster une valeur JSON d'un autre type en numeric.
CREATE OR REPLACE FUNCTION public.pfl_position_is_int32_v1(p jsonb)
RETURNS boolean
LANGUAGE sql
IMMUTABLE
SET search_path = ''
AS $function$
  SELECT CASE
    WHEN jsonb_typeof(p) = 'number' THEN
      (p::text)::numeric = trunc((p::text)::numeric)
      AND (p::text)::numeric BETWEEN 0 AND 2147483647
    ELSE false
  END;
$function$;

REVOKE ALL ON FUNCTION public.pfl_position_is_int32_v1(jsonb) FROM PUBLIC, anon, authenticated, service_role;

-- Reproduit exactement normalize_name() côté Python : NFKD, suppression des caractères
-- non ASCII (sans translitération), minuscules ASCII, puis séparateurs alphanumériques.
CREATE OR REPLACE FUNCTION public.pfl_position_pair_v1(p jsonb)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SET search_path = ''
AS $function$
DECLARE
  v_a text;
  v_b text;
BEGIN
  IF jsonb_typeof(p->'fighter_a') IS DISTINCT FROM 'string'
     OR jsonb_typeof(p->'fighter_b') IS DISTINCT FROM 'string' THEN
    RAISE EXCEPTION 'Invalid fighter names';
  END IF;
  v_a := btrim(regexp_replace(
    lower(regexp_replace(normalize(btrim(p->>'fighter_a'), NFKD), '[^[:ascii:]]', '', 'g') COLLATE "C"),
    '[^a-z0-9]+', ' ', 'g'
  ));
  v_b := btrim(regexp_replace(
    lower(regexp_replace(normalize(btrim(p->>'fighter_b'), NFKD), '[^[:ascii:]]', '', 'g') COLLATE "C"),
    '[^a-z0-9]+', ' ', 'g'
  ));
  IF v_a = '' OR v_b = '' OR v_a = v_b THEN
    RAISE EXCEPTION 'Invalid fighter pair';
  END IF;
  RETURN jsonb_build_array(
    least(v_a COLLATE "C", v_b COLLATE "C"),
    greatest(v_a COLLATE "C", v_b COLLATE "C")
  );
END;
$function$;

REVOKE ALL ON FUNCTION public.pfl_position_pair_v1(jsonb) FROM PUBLIC, anon, authenticated, service_role;

-- Variante tolérante pour les payloads de propositions d'origine inconnue (propositions historiques sans
-- fighter_a / fighter_b, types incorrects, chaînes vides, noms sans clé ASCII...). Elle renvoie NULL au lieu de
-- lever l'exception de pfl_position_pair_v1. Le bloc EXCEPTION s'exécute dans la fonction elle-même : il protège
-- l'appel quel que soit l'ordre dans lequel PostgreSQL évalue les conditions d'un WHERE, ce qu'un simple filtre
-- supplémentaire ne garantit pas. Seules les deux erreurs métier attendues (SQLSTATE P0001, messages exacts « Invalid fighter names » et
-- « Invalid fighter pair ») sont converties en NULL ; toute autre erreur, y compris un autre P0001, est propagée.
CREATE OR REPLACE FUNCTION public.pfl_position_pair_or_null_v1(p jsonb)
RETURNS jsonb
LANGUAGE plpgsql
STABLE
SET search_path = ''
AS $function$
DECLARE
  v_message text;
BEGIN
  RETURN public.pfl_position_pair_v1(p);
EXCEPTION WHEN raise_exception THEN
  GET STACKED DIAGNOSTICS v_message = MESSAGE_TEXT;
  -- Seules les deux erreurs métier de pfl_position_pair_v1 sont converties ; toute autre erreur P0001 est relancée.
  IF v_message IN ('Invalid fighter names', 'Invalid fighter pair') THEN
    RETURN NULL;
  END IF;
  RAISE;
END;
$function$;

REVOKE ALL ON FUNCTION public.pfl_position_pair_or_null_v1(jsonb) FROM PUBLIC, anon, authenticated, service_role;

CREATE TABLE IF NOT EXISTS public.pfl_position_publication_policy (
  policy_key text PRIMARY KEY CHECK (policy_key = 'position_reconciliation_v1'),
  enabled boolean NOT NULL DEFAULT false,
  max_age_seconds integer NOT NULL DEFAULT 86400
    CHECK (max_age_seconds BETWEEN 1 AND 86400),
  official_url_pattern text NOT NULL DEFAULT '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+/?$',
  updated_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE public.pfl_position_publication_policy ENABLE ROW LEVEL SECURITY;
REVOKE ALL ON TABLE public.pfl_position_publication_policy FROM PUBLIC, anon, authenticated, service_role;
INSERT INTO public.pfl_position_publication_policy(policy_key, enabled)
VALUES ('position_reconciliation_v1', false)
ON CONFLICT (policy_key) DO NOTHING;

CREATE OR REPLACE FUNCTION public.publish_pfl_position_reconciliation_v1(
  p_run_id uuid,
  p_event_id text,
  p_apply boolean DEFAULT false
)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = ''
SET TimeZone = 'UTC'
SET lock_timeout = '3s'
AS $function$
DECLARE
  v_policy public.pfl_position_publication_policy%ROWTYPE;
  v_run public.ingest_runs%ROWTYPE;
  v_event public.events%ROWTYPE;
  v_report jsonb;
  v_entry jsonb;
  v_plan jsonb;
  v_fight jsonb;
  v_desired jsonb;
  v_current jsonb;
  v_token jsonb;
  v_seen_pairs jsonb[] := ARRAY[]::jsonb[];
  v_seen_slots text[] := ARRAY[]::text[];
  v_seen_names text[] := ARRAY[]::text[];
  v_seen_cards integer[] := ARRAY[]::integer[];
  v_source text;
  v_generated_at timestamptz;
  v_now timestamptz := clock_timestamp();
  v_report_sha text;
  v_plan_sha text;
  v_journal_key text;
  v_parent_id uuid;
  v_parent_status text;
  v_add_proposal_id uuid;
  v_n integer;
  v_rows integer;
  v_current_count integer := 0;
  v_card_count integer := 0;
  v_existing_count integer := 0;
  v_new_count integer := 0;
  v_move_count integer := 0;
  v_max_position bigint := 0;
  v_max_target bigint := 0;
  v_offset bigint;
  v_card integer;
  v_position integer;
  v_name text;
  v_parent_plan_sha text;
  v_evidence jsonb;
  v_received jsonb;
  v_fetched_at timestamptz;
  v_http numeric;
BEGIN
  IF p_run_id IS NULL OR p_event_id IS NULL OR btrim(p_event_id) = '' OR p_apply IS NULL THEN
    RAISE EXCEPTION 'Missing or invalid arguments';
  END IF;

  IF p_apply THEN
    SELECT * INTO v_policy
    FROM public.pfl_position_publication_policy
    WHERE policy_key = 'position_reconciliation_v1'
    FOR SHARE;
  ELSE
    SELECT * INTO v_policy
    FROM public.pfl_position_publication_policy
    WHERE policy_key = 'position_reconciliation_v1';
  END IF;

  IF NOT FOUND THEN
    RETURN jsonb_build_object('status', 'disabled', 'reason', 'publication_policy_missing',
                              'agenda_writes', false, 'journal_writes', false);
  END IF;
  IF p_apply AND NOT v_policy.enabled THEN
    RETURN jsonb_build_object('status', 'disabled', 'reason', 'publication_policy_disabled',
                              'agenda_writes', false, 'journal_writes', false);
  END IF;

  -- Même ordre de verrouillage que les publieurs déjà présents. Aucun accès réseau sous verrou.
  -- Une prévisualisation est strictement en lecture seule : elle ne prend pas les verrous globaux.
  -- En mode apply, les verrous restent conservés jusqu'à la fin de la transaction pour protéger
  -- le déplacement temporaire des positions et les écritures du journal.
  IF p_apply THEN
    -- Bloque les insertions de nouveaux rapports pendant la validation et la publication.
    -- Ce verrou global peut retarder les collectes : la transaction doit rester courte.
    -- Il est pris avant les verrous de l'agenda pour éviter un ordre inversé avec les collecteurs.
    LOCK TABLE public.ingest_runs IN SHARE MODE;
    LOCK TABLE public.events, public.event_cards, public.fights IN SHARE ROW EXCLUSIVE MODE;
    LOCK TABLE public.proposals, public.proposal_decisions, public.publication_log IN SHARE ROW EXCLUSIVE MODE;
    SELECT * INTO v_event FROM public.events WHERE id = p_event_id FOR UPDATE;
  ELSE
    -- Une prévisualisation ne prend aucun verrou de ligne sur les données métier.
    SELECT * INTO v_event FROM public.events WHERE id = p_event_id;
  END IF;
  IF NOT FOUND OR v_event.org IS DISTINCT FROM 'PFL' OR NOT v_event.official THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'event_missing_or_not_official_pfl',
                              'agenda_writes', false);
  END IF;
  IF v_event.event_date < (v_now AT TIME ZONE 'UTC')::date THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'event_already_passed',
                              'agenda_writes', false);
  END IF;

  IF p_apply THEN
    SELECT * INTO v_run FROM public.ingest_runs WHERE id = p_run_id FOR SHARE;
  ELSE
    SELECT * INTO v_run FROM public.ingest_runs WHERE id = p_run_id;
  END IF;
  IF NOT FOUND OR v_run.status IS DISTINCT FROM 'success'
     OR v_run.source_report IS DISTINCT FROM 'pfl_reconciliation_journal_v2' THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'successful_pfl_reconciliation_run_required',
                              'agenda_writes', false);
  END IF;

  v_report := v_run.extra->'report';
  IF jsonb_typeof(v_report) IS DISTINCT FROM 'object'
     OR v_report->>'mode' IS DISTINCT FROM 'pfl_reconciliation_report'
     OR v_report->'automatic_publication' IS DISTINCT FROM 'false'::jsonb
     OR v_report->'errors' IS DISTINCT FROM '[]'::jsonb
     OR v_report#>'{coverage,complete}' IS DISTINCT FROM 'true'::jsonb
     OR jsonb_typeof(v_report->'reports') IS DISTINCT FROM 'array' THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'report_incomplete_or_invalid',
                              'agenda_writes', false);
  END IF;

  v_report_sha := encode(sha256(convert_to(v_report::text, 'UTF8')), 'hex');
  IF v_run.source_sha256 IS DISTINCT FROM v_report_sha THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'report_hash_mismatch',
                              'agenda_writes', false);
  END IF;

  BEGIN
    v_generated_at := (v_report->>'generated_at')::timestamptz;
  EXCEPTION WHEN OTHERS THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'report_timestamp_invalid',
                              'agenda_writes', false);
  END;
  IF v_generated_at IS NULL
     OR v_generated_at < v_now - make_interval(secs => v_policy.max_age_seconds)
     OR v_generated_at > v_now + interval '5 minutes' THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'report_stale_or_event_changed',
                              'agenda_writes', false);
  END IF;

  SELECT count(*) INTO v_n
  FROM jsonb_array_elements(v_report->'reports') AS item(value)
  WHERE item.value->>'event_id' = p_event_id;
  IF v_n <> 1 THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'event_report_missing_or_ambiguous',
                              'agenda_writes', false);
  END IF;
  SELECT item.value INTO v_entry
  FROM jsonb_array_elements(v_report->'reports') AS item(value)
  WHERE item.value->>'event_id' = p_event_id;

  IF v_entry#>'{source_validation,can_reconcile}' IS DISTINCT FROM 'true'::jsonb
     OR v_entry#>'{section_detection,complete}' IS DISTINCT FROM 'true'::jsonb
     OR v_entry#>'{section_detection,allocation}' IS DISTINCT FROM '"complete"'::jsonb THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_or_section_validation_failed',
                              'agenda_writes', false);
  END IF;

  -- Les preuves de collecte doivent avoir été vérifiées côté collecteur. Elles ne sont jamais
  -- recalculées ni corrigées ici : le HTML n'est pas dans le rapport, et l'intégrité du rapport
  -- est déjà protégée par source_sha256.
  v_evidence := v_entry->'source_evidence';
  IF jsonb_typeof(v_evidence) IS DISTINCT FROM 'object'
     OR v_evidence->>'status' IS DISTINCT FROM 'verified'
     OR v_evidence->>'algorithm' IS DISTINCT FROM 'sha256_utf8_after_redact'
     OR jsonb_typeof(v_evidence->'received') IS DISTINCT FROM 'object' THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_evidence_not_verified',
                              'agenda_writes', false);
  END IF;
  v_received := v_evidence->'received';
  IF jsonb_typeof(v_received->'http_status') IS DISTINCT FROM 'number' THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_evidence_http_status_invalid',
                              'agenda_writes', false);
  END IF;
  v_http := (v_received->>'http_status')::numeric;
  IF v_http <> trunc(v_http) OR v_http < 200 OR v_http > 299 THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_evidence_http_status_invalid',
                              'agenda_writes', false);
  END IF;
  IF jsonb_typeof(v_received->'fetched_at') IS DISTINCT FROM 'string'
     OR v_received->>'fetched_at' !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}([.][0-9]+)?(Z|[+-][0-9]{2}:[0-9]{2})$' THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_evidence_fetched_at_invalid',
                              'agenda_writes', false);
  END IF;
  BEGIN
    v_fetched_at := (v_received->>'fetched_at')::timestamptz;
  EXCEPTION WHEN OTHERS THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_evidence_fetched_at_invalid',
                              'agenda_writes', false);
  END;
  IF v_fetched_at > v_generated_at THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_evidence_fetched_after_report',
                              'agenda_writes', false);
  END IF;
  IF v_fetched_at < v_now - make_interval(secs => v_policy.max_age_seconds) THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_evidence_stale',
                              'agenda_writes', false);
  END IF;

  v_source := v_entry->>'source_url';
  IF coalesce(v_source, '') !~ v_policy.official_url_pattern
     OR NOT (
       public.publication_url_v1(v_event.url, false) = public.publication_url_v1(v_source, false)
       OR coalesce(public.publication_url_v1(v_event.official_card_url, false) =
                   public.publication_url_v1(v_source, false), false)
     ) THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'official_source_event_mismatch',
                              'agenda_writes', false);
  END IF;

  IF EXISTS (
    SELECT 1
    FROM public.ingest_runs newer
    WHERE newer.source_report = 'pfl_reconciliation_journal_v2'
      AND newer.started_at > v_run.started_at
      AND EXISTS (
        SELECT 1
        FROM jsonb_array_elements(coalesce(newer.extra->'report'->'reports', '[]'::jsonb)) newer_entry(value)
        WHERE newer_entry.value->>'event_id' = p_event_id
      )
  ) THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'newer_reconciliation_report_exists',
                              'agenda_writes', false);
  END IF;

  v_plan := v_entry->'position_reconciliation';
  IF jsonb_typeof(v_plan) IS DISTINCT FROM 'object'
     OR v_plan->>'event_id' IS DISTINCT FROM p_event_id
     OR (v_plan->>'status' IS DISTINCT FROM 'ready'
         AND v_plan->>'status' IS DISTINCT FROM 'no_changes')
     OR v_plan->'write_plan_valid' IS DISTINCT FROM 'true'::jsonb
     OR v_plan->'final_positions_unique' IS DISTINCT FROM 'true'::jsonb
     OR v_plan->'write_implemented' IS DISTINCT FROM 'false'::jsonb
     OR jsonb_typeof(v_plan->'desired_fights') IS DISTINCT FROM 'array'
     OR jsonb_typeof(v_plan->'new_fights') IS DISTINCT FROM 'array'
     OR jsonb_typeof(v_plan->'position_updates') IS DISTINCT FROM 'array'
     OR jsonb_typeof(v_plan->'card_snapshot') IS DISTINCT FROM 'array'
     OR jsonb_array_length(v_plan->'desired_fights') NOT BETWEEN 1 AND 100
     OR jsonb_typeof(v_entry->'observed_fights') IS DISTINCT FROM 'array'
     OR jsonb_array_length(v_entry->'observed_fights') <> jsonb_array_length(v_plan->'desired_fights') THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'position_plan_invalid',
                              'agenda_writes', false);
  END IF;

  v_plan_sha := encode(sha256(convert_to(v_plan::text, 'UTF8')), 'hex');

  -- Idempotence avant les contrôles de fraîcheur du snapshot : une relance après publication
  -- doit être reconnue comme telle, même si la publication a actualisé events.updated_at.
  IF p_apply THEN
    v_journal_key := encode(sha256(convert_to('pfl-position-v1:' || p_event_id || ':' || p_run_id::text, 'UTF8')), 'hex');
    SELECT id, status, payload->>'plan_sha256'
      INTO v_parent_id, v_parent_status, v_parent_plan_sha
    FROM public.proposals
    WHERE event_id = p_event_id AND kind = 'card_update' AND journal_key = v_journal_key
    FOR UPDATE;
    IF FOUND THEN
      IF v_parent_status = 'published' AND v_parent_plan_sha = v_plan_sha THEN
        RETURN jsonb_build_object('status', 'already_published', 'event_id', p_event_id,
                                  'agenda_writes', false, 'journal_writes', false);
      END IF;
      RETURN jsonb_build_object('status', 'review_required',
                                'reason', 'publication_parent_in_unexpected_state',
                                'agenda_writes', false);
    END IF;
  END IF;

  -- Hors relance idempotente, toute modification de l'événement après le rapport bloque.
  IF v_event.updated_at > v_generated_at THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'report_stale_or_event_changed',
                              'agenda_writes', false);
  END IF;

  -- Vérifier que les cartes actives n'ont ni changé de nom, ni changé de position depuis le rapport.
  IF jsonb_typeof(v_plan->'card_snapshot') IS DISTINCT FROM 'array' THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'active_card_snapshot_missing',
                              'agenda_writes', false);
  END IF;
  SELECT count(*) INTO v_card_count
  FROM public.event_cards
  WHERE event_id = p_event_id AND is_active;
  IF v_card_count <> jsonb_array_length(v_plan->'card_snapshot') THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'active_card_count_changed',
                              'agenda_writes', false);
  END IF;
  FOR v_desired IN SELECT value FROM jsonb_array_elements(v_plan->'card_snapshot') LOOP
    IF NOT public.pfl_position_is_int32_v1(v_desired->'position')
       OR jsonb_typeof(v_desired->'name') IS DISTINCT FROM 'string'
       OR v_desired->'is_active' IS DISTINCT FROM 'true'::jsonb THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'active_card_snapshot_invalid',
                                'agenda_writes', false);
    END IF;
    v_card := (v_desired->>'position')::integer;
    IF v_card = ANY(v_seen_cards) THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'duplicate_active_card_snapshot',
                                'agenda_writes', false);
    END IF;
    v_seen_cards := array_append(v_seen_cards, v_card);
    PERFORM 1 FROM public.event_cards
    WHERE event_id = p_event_id AND position = v_card
      AND is_active AND name = v_desired->>'name';
    IF NOT FOUND THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'active_card_snapshot_changed',
                                'agenda_writes', false);
    END IF;
  END LOOP;

  -- Vérifier que le plan reproduit exactement la source, que les positions sont uniques,
  -- que les cartes cibles sont actives et qu'aucun combattant n'apparaît deux fois.
  FOR v_fight IN SELECT value FROM jsonb_array_elements(v_entry->'observed_fights') LOOP
    v_token := public.pfl_position_pair_v1(v_fight);
    IF v_token = ANY(v_seen_pairs) THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'duplicate_observed_fight',
                                'agenda_writes', false);
    END IF;
    v_seen_pairs := array_append(v_seen_pairs, v_token);

    FOR v_name IN SELECT value FROM jsonb_array_elements_text(v_token) LOOP
      IF v_name = ANY(v_seen_names) THEN
        RETURN jsonb_build_object('status', 'review_required', 'reason', 'fighter_appears_in_multiple_fights',
                                  'agenda_writes', false);
      END IF;
      v_seen_names := array_append(v_seen_names, v_name);
    END LOOP;

    SELECT count(*) INTO v_n
    FROM jsonb_array_elements(v_plan->'desired_fights') AS item(value)
    WHERE public.pfl_position_pair_v1(item.value) = v_token;
    IF v_n <> 1 THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'source_and_plan_fight_mismatch',
                                'agenda_writes', false);
    END IF;
    SELECT item.value INTO v_desired
    FROM jsonb_array_elements(v_plan->'desired_fights') AS item(value)
    WHERE public.pfl_position_pair_v1(item.value) = v_token;

    IF NOT public.pfl_position_is_int32_v1(v_desired->'card_position')
       OR NOT public.pfl_position_is_int32_v1(v_desired->'position')
       OR jsonb_typeof(v_desired->'existing') IS DISTINCT FROM 'boolean' THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'desired_position_invalid',
                                'agenda_writes', false);
    END IF;

    v_card := (v_desired->>'card_position')::integer;
    v_position := (v_desired->>'position')::integer;
    IF format('%s:%s', v_card, v_position) = ANY(v_seen_slots) THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'duplicate_target_slot',
                                'agenda_writes', false);
    END IF;
    v_seen_slots := array_append(v_seen_slots, format('%s:%s', v_card, v_position));
    v_max_target := greatest(v_max_target, v_position);

    PERFORM 1 FROM public.event_cards
    WHERE event_id = p_event_id AND position = v_card AND is_active;
    IF NOT FOUND THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'target_card_not_active',
                                'agenda_writes', false);
    END IF;

    IF (v_desired->>'existing')::boolean THEN
      v_existing_count := v_existing_count + 1;
      IF jsonb_typeof(v_desired->'current') IS DISTINCT FROM 'object'
         OR NOT public.pfl_position_is_int32_v1(v_desired#>'{current,card_position}')
         OR NOT public.pfl_position_is_int32_v1(v_desired#>'{current,position}') THEN
        RETURN jsonb_build_object('status', 'review_required', 'reason', 'existing_fight_snapshot_missing',
                                  'agenda_writes', false);
      END IF;
      IF (v_desired#>>'{current,card_position}')::integer <> v_card
         OR (v_desired#>>'{current,position}')::integer <> v_position THEN
        v_move_count := v_move_count + 1;
      END IF;
    ELSE
      v_new_count := v_new_count + 1;
      IF v_desired->'current' IS DISTINCT FROM 'null'::jsonb THEN
        RETURN jsonb_build_object('status', 'review_required', 'reason', 'new_fight_has_existing_snapshot',
                                  'agenda_writes', false);
      END IF;
      -- Seul un combat d'une carte active de l'événement est un combat déjà présent, comme dans
      -- active_card_fights() côté Python. CASE garantit l'ordre d'évaluation : la paire n'est calculée
      -- que pour les cartes actives, donc un nom d'une carte inactive ne peut pas lever « Invalid fighter pair ».
      IF EXISTS (
        SELECT 1 FROM public.fights existing
        WHERE existing.event_id = p_event_id
          AND CASE
                WHEN EXISTS (
                  SELECT 1 FROM public.event_cards existing_card
                  WHERE existing_card.event_id = existing.event_id
                    AND existing_card.position = existing.card_position
                    AND existing_card.is_active
                )
                THEN public.pfl_position_pair_v1(to_jsonb(existing)) = v_token
                ELSE false
              END
      ) THEN
        RETURN jsonb_build_object('status', 'review_required', 'reason', 'new_fight_already_exists_in_event',
                                  'agenda_writes', false);
      END IF;
      SELECT count(*) INTO v_n
      FROM public.proposals proposal
      WHERE proposal.event_id = p_event_id
        AND proposal.kind = 'add_fight'
        AND proposal.source_kind = 'official'
        AND proposal.status = 'pending'
        AND public.publication_url_v1(proposal.source_url, false) =
            public.publication_url_v1(v_source, false)
        AND public.pfl_position_pair_or_null_v1(proposal.payload) = v_token;
      IF v_n <> 1 THEN
        RETURN jsonb_build_object('status', 'review_required', 'reason', 'new_fight_proposal_missing_or_ambiguous',
                                  'agenda_writes', false);
      END IF;
    END IF;
  END LOOP;

  IF jsonb_array_length(v_plan->'new_fights') <> v_new_count
     OR jsonb_array_length(v_plan->'position_updates') <> v_move_count THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'plan_change_counts_mismatch',
                              'agenda_writes', false);
  END IF;

  -- En publication, verrouiller les combats avant de comparer leur snapshot.
  -- En prévisualisation, la lecture reste non bloquante et ne prend aucun verrou de ligne.
  IF p_apply THEN
    PERFORM 1
    FROM public.fights f
    JOIN public.event_cards c
      ON c.event_id = f.event_id AND c.position = f.card_position AND c.is_active
    WHERE f.event_id = p_event_id
    FOR UPDATE OF f;
  END IF;

  -- Comparer le snapshot courant de tous les combats actifs avec les positions de départ du plan.
  FOR v_current IN
    SELECT to_jsonb(f)
    FROM public.fights f
    JOIN public.event_cards c
      ON c.event_id = f.event_id AND c.position = f.card_position AND c.is_active
    WHERE f.event_id = p_event_id
  LOOP
    v_token := public.pfl_position_pair_v1(v_current);
    SELECT item.value INTO v_desired
    FROM jsonb_array_elements(v_plan->'desired_fights') AS item(value)
    WHERE public.pfl_position_pair_v1(item.value) = v_token
      AND item.value->'existing' = 'true'::jsonb;
    IF NOT FOUND THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'active_fight_not_in_plan',
                                'agenda_writes', false);
    END IF;
    IF (v_desired#>>'{current,card_position}')::integer <> (v_current->>'card_position')::integer
       OR (v_desired#>>'{current,position}')::integer <> (v_current->>'position')::integer THEN
      RETURN jsonb_build_object('status', 'review_required', 'reason', 'active_fight_snapshot_changed',
                                'agenda_writes', false);
    END IF;
    v_current_count := v_current_count + 1;
  END LOOP;

  IF v_current_count <> v_existing_count THEN
    RETURN jsonb_build_object('status', 'review_required', 'reason', 'active_fight_count_changed',
                              'agenda_writes', false);
  END IF;

  IF v_plan->>'status' = 'no_changes' THEN
    RETURN jsonb_build_object('status', 'already_present', 'event_id', p_event_id,
                              'agenda_writes', false, 'journal_writes', false);
  END IF;

  IF NOT p_apply THEN
    RETURN jsonb_build_object(
      'status', 'preview', 'event_id', p_event_id, 'run_id', p_run_id,
      'existing_fights', v_existing_count, 'new_fights', v_new_count,
      'repositioned_fights', v_move_count, 'final_positions_unique', true,
      'policy_enabled', v_policy.enabled, 'agenda_writes', false
    );
  END IF;

  INSERT INTO public.proposals(
    ingest_run_id, kind, status, source_url, source_kind, event_id,
    payload, evidence, reason, auto_publishable, expires_at, journal_key
  )
  VALUES (
    p_run_id, 'card_update', 'pending', v_source, 'official', p_event_id,
    jsonb_build_object('type', 'pfl_position_reconciliation_v1', 'plan_sha256', v_plan_sha,
                       'new_fights', v_new_count, 'repositioned_fights', v_move_count),
    jsonb_build_object('report_sha256', v_report_sha, 'source_url', v_source,
                       'publication_version', 1, 'automatic_publication', true),
    'Répartition complète des combats selon les sections officielles PFL.',
    false, v_now + interval '24 hours', v_journal_key
  )
  RETURNING id INTO v_parent_id;

  SELECT coalesce(max(position), -1)::bigint INTO v_max_position
  FROM public.fights WHERE event_id = p_event_id;
  v_offset := greatest(v_max_position, v_max_target) + v_existing_count + v_new_count + 1;
  IF v_max_position + v_offset > 2147483647 THEN
    RAISE EXCEPTION 'Temporary position offset would overflow integer';
  END IF;

  -- Décaler temporairement tous les combats des cartes actives pour libérer les clés occupées.
  UPDATE public.fights f
  SET position = (f.position::bigint + v_offset)::integer
  FROM public.event_cards c
  WHERE f.event_id = p_event_id
    AND c.event_id = f.event_id AND c.position = f.card_position AND c.is_active;

  FOR v_fight IN SELECT value FROM jsonb_array_elements(v_plan->'desired_fights') LOOP
    v_token := public.pfl_position_pair_v1(v_fight);
    v_card := (v_fight->>'card_position')::integer;
    v_position := (v_fight->>'position')::integer;

    IF (v_fight->>'existing')::boolean THEN
      UPDATE public.fights f
      SET card_position = v_card,
          position = v_position,
          fighter_a = btrim(v_fight->>'fighter_a'),
          fighter_b = btrim(v_fight->>'fighter_b')
      WHERE f.event_id = p_event_id
        AND CASE
              WHEN EXISTS (
                SELECT 1 FROM public.event_cards c
                WHERE c.event_id = f.event_id AND c.position = f.card_position AND c.is_active
              )
              THEN public.pfl_position_pair_v1(to_jsonb(f)) = v_token
              ELSE false
            END;
      GET DIAGNOSTICS v_rows = ROW_COUNT;
      IF v_rows <> 1 THEN
        RAISE EXCEPTION 'Existing fight could not be repositioned exactly once';
      END IF;

      INSERT INTO public.publication_log(
        proposal_id, target_table, target_key, operation, payload, source_sha256
      )
      VALUES (
        v_parent_id, 'fights', jsonb_build_array(p_event_id, v_card, v_position)::text, 'update',
        jsonb_build_object(
          'fighter_a', v_fight->>'fighter_a', 'fighter_b', v_fight->>'fighter_b',
          'from', v_fight->'current', 'to', jsonb_build_object('card_position', v_card, 'position', v_position),
          'source_url', v_source, 'run_id', p_run_id
        ), v_run.source_sha256
      );
    ELSE
      INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b)
      VALUES (p_event_id, v_card, v_position, btrim(v_fight->>'fighter_a'), btrim(v_fight->>'fighter_b'));

      SELECT id INTO v_add_proposal_id
      FROM public.proposals proposal
      WHERE proposal.event_id = p_event_id
        AND proposal.kind = 'add_fight'
        AND proposal.source_kind = 'official'
        AND proposal.status = 'pending'
        AND public.publication_url_v1(proposal.source_url, false) =
            public.publication_url_v1(v_source, false)
        AND public.pfl_position_pair_or_null_v1(proposal.payload) = v_token
      FOR UPDATE;

      UPDATE public.proposals
      SET status = 'published', auto_publishable = false, updated_at = clock_timestamp(),
          payload = payload || jsonb_build_object('card_position', v_card, 'position', v_position,
                                                   'allocation', v_fight->>'allocation'),
          evidence = evidence || jsonb_build_object(
            'publication_parent_id', v_parent_id, 'publication_run_id', p_run_id,
            'publication_report_sha256', v_run.source_sha256
          )
      WHERE id = v_add_proposal_id;

      INSERT INTO public.proposal_decisions(proposal_id, decision, decided_by, reason, evidence)
      VALUES (
        v_add_proposal_id, 'published', 'pfl-position-reconciliation-v1',
        'Combat ajouté dans la répartition officielle transactionnelle.',
        jsonb_build_object('parent_proposal_id', v_parent_id, 'report_sha256', v_run.source_sha256,
                           'card_position', v_card, 'position', v_position)
      );

      INSERT INTO public.publication_log(
        proposal_id, target_table, target_key, operation, payload, source_sha256
      )
      VALUES (
        v_parent_id, 'fights', jsonb_build_array(p_event_id, v_card, v_position)::text, 'insert',
        jsonb_build_object('fighter_a', v_fight->>'fighter_a', 'fighter_b', v_fight->>'fighter_b',
                           'source_url', v_source, 'run_id', p_run_id, 'proposal_id', v_add_proposal_id),
        v_run.source_sha256
      );
    END IF;
  END LOOP;

  UPDATE public.proposals
  SET status = 'published', auto_publishable = false, updated_at = clock_timestamp()
  WHERE id = v_parent_id;

  INSERT INTO public.proposal_decisions(proposal_id, decision, decided_by, reason, evidence)
  VALUES (
    v_parent_id, 'published', 'pfl-position-reconciliation-v1',
    'Répartition complète validée et appliquée dans une transaction atomique.',
    jsonb_build_object('report_sha256', v_run.source_sha256, 'plan_sha256', v_plan_sha,
                       'event_id', p_event_id, 'new_fights', v_new_count,
                       'repositioned_fights', v_move_count)
  );

  UPDATE public.events SET updated_at = clock_timestamp() WHERE id = p_event_id;

  RETURN jsonb_build_object(
    'status', 'published', 'event_id', p_event_id, 'run_id', p_run_id,
    'new_fights', v_new_count, 'repositioned_fights', v_move_count,
    'final_positions_unique', true, 'agenda_writes', true, 'journal_writes', true
  );
END;
$function$;

REVOKE ALL ON FUNCTION public.publish_pfl_position_reconciliation_v1(uuid, text, boolean)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.publish_pfl_position_reconciliation_v1(uuid, text, boolean)
  TO service_role;

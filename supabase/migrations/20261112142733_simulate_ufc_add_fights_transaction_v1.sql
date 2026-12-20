CREATE FUNCTION public.ufc_canonical_json_v1(p_value jsonb) RETURNS text
LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, public AS $fn$
DECLARE v_result text; v_key text; v_item jsonb;
BEGIN
  CASE jsonb_typeof(p_value)
    WHEN 'object' THEN
      v_result := '';
      FOR v_key, v_item IN SELECT key, value FROM jsonb_each(p_value) ORDER BY key COLLATE "C" LOOP
        IF v_result <> '' THEN v_result := v_result || ','; END IF;
        v_result := v_result || to_jsonb(v_key)::text || ':' || public.ufc_canonical_json_v1(v_item);
      END LOOP;
      RETURN '{' || v_result || '}';
    WHEN 'array' THEN
      v_result := '';
      FOR v_item IN SELECT value FROM jsonb_array_elements(p_value) LOOP
        IF v_result <> '' THEN v_result := v_result || ','; END IF;
        v_result := v_result || public.ufc_canonical_json_v1(v_item);
      END LOOP;
      RETURN '[' || v_result || ']';
    ELSE RETURN p_value::text;
  END CASE;
END;
$fn$;

CREATE FUNCTION public.ufc_pair_token_v1(p_pair jsonb) RETURNS jsonb
LANGUAGE plpgsql IMMUTABLE SET search_path = pg_catalog, public AS $fn$
BEGIN
  IF jsonb_typeof(p_pair) IS DISTINCT FROM 'array' THEN RAISE EXCEPTION 'Paire invalide'; END IF;
  IF jsonb_array_length(p_pair) <> 2 OR jsonb_typeof(p_pair->0) IS DISTINCT FROM 'string' OR jsonb_typeof(p_pair->1) IS DISTINCT FROM 'string' THEN RAISE EXCEPTION 'Paire invalide'; END IF;
  IF btrim(p_pair->>0) = '' OR btrim(p_pair->>1) = '' OR p_pair->>0 = p_pair->>1 THEN RAISE EXCEPTION 'Noms invalides'; END IF;
  RETURN jsonb_build_array(least((p_pair->>0) COLLATE "C", (p_pair->>1) COLLATE "C"), greatest((p_pair->>0) COLLATE "C", (p_pair->>1) COLLATE "C"));
END;
$fn$;

CREATE FUNCTION public.simulate_ufc_add_fights_v1(p_proposal_id uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY DEFINER
SET search_path = pg_catalog, public SET timezone = 'UTC' SET lock_timeout = '3s'
AS $fn$
DECLARE
  v_p public.proposals%ROWTYPE; v_r public.ingest_runs%ROWTYPE; v_e public.events%ROWTYPE;
  v_report jsonb; v_payload jsonb; v_snapshot jsonb; v_cards jsonb; v_pair jsonb; v_token jsonb;
  v_observed jsonb[] := ARRAY[]::jsonb[]; v_new jsonb[] := ARRAY[]::jsonb[]; v_current jsonb[] := ARRAY[]::jsonb[];
  v_remaining jsonb := '[]'::jsonb; v_result jsonb; v_inserted jsonb := '[]'::jsonb;
  v_seen timestamptz; v_now timestamptz := clock_timestamp();
  v_count integer; v_distinct integer; v_card integer; v_position integer; v_snapshot_sha text;
BEGIN
  LOCK TABLE public.events, public.event_cards, public.fights IN SHARE ROW EXCLUSIVE MODE;
  SELECT * INTO STRICT v_p FROM public.proposals WHERE id = p_proposal_id FOR UPDATE;
  IF v_p.status = 'published' THEN RETURN jsonb_build_object('status', 'already_published', 'agenda_writes', false); END IF;
  IF v_p.kind <> 'add_fight' OR v_p.status <> 'pending' OR v_p.source_kind <> 'official' OR v_p.source_url !~ '^https://www[.]ufc[.]com/event/[a-zA-Z0-9-]+$' THEN RAISE EXCEPTION 'Proposition non admissible'; END IF;
  SELECT * INTO STRICT v_r FROM public.ingest_runs WHERE id = v_p.ingest_run_id FOR SHARE;
  v_report := v_r.extra->'report'; v_payload := v_p.payload;
  IF v_r.status <> 'success' OR v_r.extra->>'hash_format' IS DISTINCT FROM 'postgres_jsonb_text_sha256' OR v_p.evidence->>'report_sha256' IS DISTINCT FROM v_r.source_sha256 OR encode(sha256(convert_to(v_report::text, 'UTF8')), 'hex') IS DISTINCT FROM v_r.source_sha256 THEN RAISE EXCEPTION 'Provenance incoherente'; END IF;
  IF v_report->>'mode' IS DISTINCT FROM 'read_only' OR v_report->'database_read' IS DISTINCT FROM 'true'::jsonb OR v_report->'database_writes' IS DISTINCT FROM 'false'::jsonb OR v_report->'fallback_writes' IS DISTINCT FROM 'false'::jsonb OR v_report->'automatic_publication' IS DISTINCT FROM 'false'::jsonb OR v_report->'published' IS DISTINCT FROM '[]'::jsonb OR v_report->'errors' IS DISTINCT FROM '[]'::jsonb THEN RAISE EXCEPTION 'Rapport non admissible'; END IF;
  v_seen := (v_report->>'cards_generated_at')::timestamptz;
  IF v_seen IS NULL OR v_seen < v_now - interval '24 hours' OR v_seen > v_now + interval '5 minutes' OR v_p.expires_at IS NULL OR v_p.expires_at <= v_now OR v_p.expires_at > v_seen + interval '24 hours' THEN RAISE EXCEPTION 'Proposition expiree ou horodatage invalide'; END IF;
  IF NOT EXISTS (SELECT 1 FROM jsonb_array_elements(v_report->'entries') x WHERE x.value = v_payload) OR v_payload->>'type' IS DISTINCT FROM 'add_fights_proposal' OR v_payload->>'source_url' IS DISTINCT FROM v_p.source_url OR v_payload->>'existing_id' IS DISTINCT FROM v_p.event_id OR v_payload->'existing_not_observed' IS DISTINCT FROM '[]'::jsonb OR v_payload->'deletions_allowed' IS DISTINCT FROM 'false'::jsonb OR v_payload->'ready_to_publish' IS DISTINCT FROM 'false'::jsonb OR v_payload->'auto_publishable' IS DISTINCT FROM 'false'::jsonb THEN RAISE EXCEPTION 'Contenu non justifie par le rapport'; END IF;
  SELECT count(*) INTO v_count FROM public.events WHERE url = v_p.source_url OR official_card_url = v_p.source_url;
  IF v_count <> 1 THEN RAISE EXCEPTION 'Rapprochement ambigu'; END IF;
  SELECT * INTO STRICT v_e FROM public.events WHERE id = v_p.event_id;
  IF v_e.org <> 'UFC' OR (v_e.url IS DISTINCT FROM v_p.source_url AND v_e.official_card_url IS DISTINCT FROM v_p.source_url) OR v_e.event_date < (v_now AT TIME ZONE 'UTC')::date THEN RAISE EXCEPTION 'Soiree non admissible'; END IF;
  IF jsonb_typeof(v_payload->'observed_fights') IS DISTINCT FROM 'array' OR jsonb_typeof(v_payload->'new_pairs') IS DISTINCT FROM 'array' THEN RAISE EXCEPTION 'Listes invalides'; END IF;
  IF jsonb_array_length(v_payload->'observed_fights') NOT BETWEEN 1 AND 100 OR jsonb_array_length(v_payload->'new_pairs') NOT BETWEEN 1 AND 100 THEN RAISE EXCEPTION 'Nombre de combats invalide'; END IF;
  FOR v_pair IN SELECT value FROM jsonb_array_elements(v_payload->'observed_fights') LOOP
    v_token := public.ufc_pair_token_v1(v_pair);
    IF v_token = ANY(v_observed) THEN RAISE EXCEPTION 'Doublon observe'; END IF;
    v_observed := array_append(v_observed, v_token);
  END LOOP;
  SELECT count(*), count(DISTINCT lower(normalize(regexp_replace(btrim(n.name), '[[:space:]]+', ' ', 'g'), NFC))) INTO v_count, v_distinct FROM jsonb_array_elements(v_payload->'observed_fights') x CROSS JOIN LATERAL jsonb_array_elements_text(x.value) n(name);
  IF v_count <> v_distinct THEN RAISE EXCEPTION 'Combattant annonce plusieurs fois'; END IF;
  FOR v_pair IN SELECT jsonb_build_array(fighter_a, fighter_b) FROM public.fights WHERE event_id = v_e.id LOOP
    v_token := public.ufc_pair_token_v1(v_pair);
    IF v_token = ANY(v_current) OR NOT (v_token = ANY(v_observed)) THEN RAISE EXCEPTION 'Carte existante divergente'; END IF;
    v_current := array_append(v_current, v_token);
  END LOOP;
  FOR v_pair IN SELECT value FROM jsonb_array_elements(v_payload->'new_pairs') LOOP
    v_token := public.ufc_pair_token_v1(v_pair);
    IF v_token = ANY(v_new) OR NOT (v_token = ANY(v_observed)) THEN RAISE EXCEPTION 'Ajout non justifie ou duplique'; END IF;
    v_new := array_append(v_new, v_token);
    IF NOT (v_token = ANY(v_current)) THEN v_remaining := v_remaining || jsonb_build_array(v_pair); END IF;
  END LOOP;
  FOREACH v_token IN ARRAY v_observed LOOP
    IF NOT (v_token = ANY(v_new)) AND NOT (v_token = ANY(v_current)) THEN RAISE EXCEPTION 'Combat anterieur absent de la base'; END IF;
  END LOOP;
  IF jsonb_array_length(v_remaining) = 0 THEN RETURN jsonb_build_object('status', 'already_present', 'agenda_writes', false); END IF;
  SELECT coalesce(jsonb_agg(c.extra || jsonb_build_object('position', c.position, 'name', c.name, 'start', c.start_at, 'level', c.level, 'source', c.source, 'fights', (SELECT coalesce(jsonb_agg(jsonb_build_array(f.fighter_a, f.fighter_b) ORDER BY f.position), '[]'::jsonb) FROM public.fights f WHERE f.event_id = c.event_id AND f.card_position = c.position)) ORDER BY c.position), '[]'::jsonb) INTO v_cards FROM public.event_cards c WHERE c.event_id = v_e.id;
  v_snapshot := to_jsonb(v_e) || jsonb_build_object('date', v_e.event_date, 'officialCardUrl', v_e.official_card_url, 'cards', v_cards);
  v_snapshot_sha := encode(sha256(convert_to(public.ufc_canonical_json_v1(v_snapshot), 'UTF8')), 'hex');
  IF v_snapshot_sha IS DISTINCT FROM v_payload->>'existing_sha256' THEN RAISE EXCEPTION 'La soiree a change depuis le rapport'; END IF;
  SELECT count(*), min(position) INTO v_count, v_card FROM public.event_cards WHERE event_id = v_e.id AND extra->>'allocation' = 'unassigned' AND start_at IS NULL AND level = 'official' AND (source = v_p.source_url OR extra->>'source_url' = v_p.source_url);
  IF v_count > 1 THEN RAISE EXCEPTION 'Plusieurs rubriques non attribuees'; END IF;
  BEGIN
    IF v_count = 0 THEN
      SELECT coalesce(max(position), -1) + 1 INTO v_card FROM public.event_cards WHERE event_id = v_e.id;
      INSERT INTO public.event_cards(event_id, position, name, start_at, level, source, extra) VALUES(v_e.id, v_card, 'Combats officiels — répartition à confirmer', NULL, 'official', v_p.source_url, jsonb_build_object('allocation', 'unassigned', 'source_url', v_p.source_url, 'order_note', 'Ordre de source sans horaire individuel deduit'));
      INSERT INTO public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256) VALUES(v_p.id, 'event_cards', jsonb_build_object('event_id', v_e.id, 'position', v_card)::text, 'insert', jsonb_build_object('allocation', 'unassigned', 'start_at', NULL, 'source_url', v_p.source_url), v_r.source_sha256);
    END IF;
    SELECT coalesce(max(position), -1) + 1 INTO v_position FROM public.fights WHERE event_id = v_e.id AND card_position = v_card;
    FOR v_pair IN SELECT value FROM jsonb_array_elements(v_remaining) LOOP
      INSERT INTO public.fights(event_id, card_position, position, fighter_a, fighter_b) VALUES(v_e.id, v_card, v_position, v_pair->>0, v_pair->>1);
      INSERT INTO public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256) VALUES(v_p.id, 'fights', jsonb_build_object('event_id', v_e.id, 'card_position', v_card, 'position', v_position)::text, 'insert', jsonb_build_object('fighters', v_pair, 'source_url', v_p.source_url), v_r.source_sha256);
      v_inserted := v_inserted || jsonb_build_array(jsonb_build_object('position', v_position, 'fighters', v_pair));
      v_position := v_position + 1;
    END LOOP;
    UPDATE public.proposals SET status = 'published', auto_publishable = false, updated_at = clock_timestamp() WHERE id = v_p.id;
    INSERT INTO public.proposal_decisions(proposal_id, decision, decided_by, reason, evidence) VALUES(v_p.id, 'published', 'ufc-simulation-v1', 'Simulation annulee systematiquement', jsonb_build_object('report_sha256', v_r.source_sha256));
    v_result := jsonb_build_object('status', 'simulated_and_rolled_back', 'proposal_id', v_p.id, 'event_id', v_e.id, 'card_position', v_card, 'attempted_inserts', v_inserted, 'agenda_writes', false, 'journal_writes', false);
    RAISE SQLSTATE 'ZX001' USING MESSAGE = 'Annulation obligatoire de la simulation';
  EXCEPTION WHEN SQLSTATE 'ZX001' THEN
    IF v_result IS NULL THEN RAISE; END IF;
  END;
  RETURN v_result;
END;
$fn$;
REVOKE ALL ON FUNCTION public.ufc_canonical_json_v1(jsonb) FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.ufc_pair_token_v1(jsonb) FROM PUBLIC, anon, authenticated, service_role;
REVOKE ALL ON FUNCTION public.simulate_ufc_add_fights_v1(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.simulate_ufc_add_fights_v1(uuid) TO service_role;
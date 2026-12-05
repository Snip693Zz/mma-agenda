CREATE OR REPLACE FUNCTION public.record_update_event_report_v1(p_report jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public'
AS $function$
DECLARE
 v_org text; v_pol public.create_event_policy%ROWTYPE; v_seen timestamptz; v_sha text; v_run uuid;
 v_item jsonb; v_upd jsonb; v_id uuid; v_ids jsonb := '[]'::jsonb; v_skipped integer := 0; v_total integer;
 v_e public.events%ROWTYPE; v_fld text; v_val text; v_cur text; v_fields text[]; v_changed boolean; v_stale boolean;
 v_events text[] := '{}'; v_n integer; v_today date;
BEGIN
 IF jsonb_typeof(p_report) IS DISTINCT FROM 'object'
    OR p_report->>'mode' IS DISTINCT FROM 'update_event_proposal_report'
    OR p_report->'database_writes' IS DISTINCT FROM 'false'::jsonb
    OR p_report->'automatic_publication' IS DISTINCT FROM 'false'::jsonb
    OR jsonb_typeof(p_report->'proposals') IS DISTINCT FROM 'array' THEN
  RAISE EXCEPTION 'Rapport de mise a jour invalide';
 END IF;
 v_org := p_report->>'org';
 SELECT * INTO v_pol FROM public.create_event_policy WHERE org = v_org;
 IF NOT FOUND THEN RAISE EXCEPTION 'Organisation inconnue'; END IF;
 v_seen := (p_report->>'generated_at')::timestamptz;
 IF v_seen IS NULL OR v_seen > now() + interval '5 minutes' OR v_seen < now() - interval '6 hours' THEN
  RAISE EXCEPTION 'Horodatage absent, futur ou trop ancien';
 END IF;
 v_today := (now() AT TIME ZONE 'UTC')::date;
 v_total := jsonb_array_length(p_report->'proposals');
 IF v_total = 0 THEN
  RETURN jsonb_build_object('run_id', NULL, 'already_recorded', false, 'proposals_recorded', 0, 'proposals_skipped', 0, 'proposal_ids', '[]'::jsonb, 'agenda_writes', false);
 END IF;
 v_sha := encode(sha256(convert_to(p_report::text, 'UTF8')), 'hex');
 PERFORM pg_advisory_xact_lock(hashtextextended('update-event-report:' || v_org, 0));
 SELECT id INTO v_run FROM public.ingest_runs WHERE source_report = 'update-event-proposals.json' AND source_sha256 = v_sha ORDER BY started_at LIMIT 1;
 IF v_run IS NOT NULL THEN
  RETURN jsonb_build_object('run_id', v_run, 'already_recorded', true, 'proposals_recorded', 0, 'proposals_skipped', 0,
    'proposal_ids', coalesce((SELECT jsonb_agg(id) FROM public.proposals WHERE ingest_run_id = v_run AND status = 'pending'), '[]'::jsonb), 'agenda_writes', false);
 END IF;
 INSERT INTO public.ingest_runs(started_at, status, source_report, source_sha256, errors, extra)
 VALUES (v_seen, 'running', 'update-event-proposals.json', v_sha, 0, jsonb_build_object('mode', 'update_event_record', 'report', p_report))
 RETURNING id INTO v_run;
 FOR v_item IN SELECT value FROM jsonb_array_elements(p_report->'proposals') LOOP
  IF v_item->>'kind' IS DISTINCT FROM 'update_event' OR v_item->>'org' IS DISTINCT FROM v_org
     OR coalesce(v_item->>'source_url', '') !~ v_pol.official_url_pattern
     OR jsonb_typeof(v_item->'event_id') IS DISTINCT FROM 'string' OR btrim(v_item->>'event_id') = ''
     OR jsonb_typeof(v_item->'updates') IS DISTINCT FROM 'array'
     OR jsonb_array_length(v_item->'updates') NOT BETWEEN 1 AND 3
     OR jsonb_typeof(v_item->'expected_current') IS DISTINCT FROM 'object'
     OR jsonb_typeof(v_item->'date_status') IS DISTINCT FROM 'string' THEN
   RAISE EXCEPTION 'Proposition de mise a jour invalide';
  END IF;
  IF v_item->>'event_id' = ANY(v_events) THEN RAISE EXCEPTION 'Evenement en double dans le rapport'; END IF;
  v_events := v_events || (v_item->>'event_id');
  SELECT count(*) INTO v_n FROM public.events WHERE url = v_item->>'source_url' OR official_card_url = v_item->>'source_url';
  IF v_n <> 1 THEN RAISE EXCEPTION 'Rapprochement ambigu'; END IF;
  SELECT * INTO v_e FROM public.events WHERE id = v_item->>'event_id' AND org = v_org
    AND (url = v_item->>'source_url' OR official_card_url = v_item->>'source_url');
  IF NOT FOUND THEN RAISE EXCEPTION 'Identite invalide'; END IF;
  v_fields := '{}'; v_changed := false; v_stale := false;
  FOR v_upd IN SELECT value FROM jsonb_array_elements(v_item->'updates') LOOP
   v_fld := v_upd->>'field'; v_val := btrim(coalesce(v_upd->>'proposed_value', ''));
   IF v_fld IS NULL OR v_fld NOT IN ('event_date','place','title') OR v_fld = ANY(v_fields) OR v_val = '' THEN
    RAISE EXCEPTION 'Champ non admissible';
   END IF;
   v_fields := v_fields || v_fld;
   IF v_fld = 'event_date' THEN
    IF v_val !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RAISE EXCEPTION 'Date invalide'; END IF;
    PERFORM v_val::date;
   ELSIF v_fld = 'title' THEN
    IF length(v_val) > 300 OR v_val !~* v_pol.title_pattern THEN RAISE EXCEPTION 'Titre invalide'; END IF;
   ELSE
    IF length(v_val) > 200 THEN RAISE EXCEPTION 'Lieu invalide'; END IF;
   END IF;
   v_cur := CASE v_fld WHEN 'event_date' THEN v_e.event_date::text WHEN 'place' THEN v_e.place ELSE v_e.title END;
   IF v_item->'expected_current'->>v_fld IS DISTINCT FROM v_cur THEN v_stale := true; END IF;
   IF v_val IS DISTINCT FROM v_cur THEN v_changed := true; END IF;
  END LOOP;
  IF v_item->>'date_status' <> 'official' OR v_stale OR (NOT v_changed AND v_e.official) OR v_e.event_date < v_today
     OR EXISTS (SELECT 1 FROM public.proposals WHERE event_id = v_e.id AND kind = 'update_event' AND status = 'pending'
                AND expires_at > now() AND payload->'updates' = v_item->'updates') THEN
   v_skipped := v_skipped + 1;
   CONTINUE;
  END IF;
  INSERT INTO public.proposals(ingest_run_id, kind, status, source_url, source_kind, event_id, payload, evidence, reason, auto_publishable, expires_at)
  VALUES (v_run, 'update_event', 'pending', v_item->>'source_url', 'official', v_e.id,
          jsonb_build_object('type', 'update_event_v1', 'org', v_org, 'event_id', v_e.id, 'updates', v_item->'updates',
                             'expected_current', v_item->'expected_current', 'date_status', v_item->>'date_status', 'source', v_item),
          jsonb_build_object('report_sha256', v_sha, 'observed_at', v_seen, 'source_url', v_item->>'source_url'),
          'Mise a jour officielle detectee', false, v_seen + interval '24 hours')
  RETURNING id INTO v_id;
  v_ids := v_ids || to_jsonb(v_id);
 END LOOP;
 UPDATE public.ingest_runs SET finished_at = now(), status = 'success', events_observed = v_total WHERE id = v_run;
 RETURN jsonb_build_object('run_id', v_run, 'already_recorded', false, 'proposals_recorded', jsonb_array_length(v_ids),
   'proposals_skipped', v_skipped, 'proposal_ids', v_ids, 'report_sha256', v_sha, 'agenda_writes', false);
END;
$function$;

CREATE FUNCTION public.record_ufc_report_v1(p_report jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY INVOKER
SET search_path = pg_catalog, public
AS $function$
DECLARE
  v_sha text;
  v_run uuid;
  v_proposal uuid;
  v_item jsonb;
  v_type text;
  v_kind text;
  v_status text;
  v_seen timestamptz;
  v_started timestamptz;
  v_fights integer := 0;
  v_count integer := 0;
  v_error_count integer;
  v_blocked boolean := false;
BEGIN
  IF jsonb_typeof(p_report) IS DISTINCT FROM 'object'
     OR p_report->>'mode' IS DISTINCT FROM 'read_only'
     OR p_report->'database_read' IS DISTINCT FROM 'true'::jsonb
     OR p_report->'database_writes' IS DISTINCT FROM 'false'::jsonb
     OR p_report->'fallback_writes' IS DISTINCT FROM 'false'::jsonb
     OR p_report->'automatic_publication' IS DISTINCT FROM 'false'::jsonb
     OR p_report->'published' IS DISTINCT FROM '[]'::jsonb
     OR jsonb_typeof(p_report->'entries') IS DISTINCT FROM 'array'
     OR jsonb_typeof(p_report->'errors') IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'Rapport de lecture seule invalide';
  END IF;
  IF jsonb_array_length(p_report->'entries') = 0 THEN
    RAISE EXCEPTION 'Rapport sans fiche comparee';
  END IF;
  v_seen := (p_report->>'cards_generated_at')::timestamptz;
  v_started := (p_report->>'generated_at')::timestamptz;
  IF v_seen IS NULL OR v_started IS NULL OR v_seen > now() + interval '5 minutes' OR v_started > now() + interval '5 minutes' THEN
    RAISE EXCEPTION 'Horodatages absents ou futurs';
  END IF;
  IF (SELECT count(DISTINCT value->>'source_url') FROM jsonb_array_elements(p_report->'entries')) <> jsonb_array_length(p_report->'entries') THEN
    RAISE EXCEPTION 'Sources absentes ou dupliquees';
  END IF;
  v_sha := encode(sha256(convert_to(p_report::text, 'UTF8')), 'hex');
  PERFORM pg_advisory_xact_lock(hashtextextended('ufc-report:' || v_sha, 0));
  SELECT id INTO v_run FROM public.ingest_runs WHERE source_sha256 = v_sha AND source_report = 'daily-refresh.json' ORDER BY started_at LIMIT 1;
  IF v_run IS NOT NULL THEN
    RETURN jsonb_build_object('run_id', v_run, 'already_recorded', true, 'report_sha256', v_sha, 'agenda_writes', false);
  END IF;
  v_error_count := jsonb_array_length(p_report->'errors');
  INSERT INTO public.ingest_runs(started_at, status, source_report, source_sha256, errors, extra)
  VALUES(v_started, 'running', 'daily-refresh.json', v_sha, v_error_count, jsonb_build_object('mode', 'journal_only', 'hash_format', 'postgres_jsonb_text_sha256', 'report', p_report))
  RETURNING id INTO v_run;
  FOR v_item IN SELECT value FROM jsonb_array_elements(p_report->'entries') LOOP
    v_type := v_item->>'type';
    IF coalesce(v_type, '') NOT IN ('unchanged', 'watch_only', 'blocked', 'review_discrepancy', 'add_fights_proposal', 'create_event_proposal')
       OR coalesce(v_item->>'source_url', '') !~ '^https://www[.]ufc[.]com/event/[a-zA-Z0-9-]+$'
       OR v_item->'auto_publishable' IS DISTINCT FROM 'false'::jsonb
       OR v_item->'ready_to_publish' IS DISTINCT FROM 'false'::jsonb
       OR v_item->'requires_review' IS DISTINCT FROM 'true'::jsonb
       OR v_item->'deletions_allowed' IS DISTINCT FROM 'false'::jsonb THEN
      RAISE EXCEPTION 'Entree de rapport invalide';
    END IF;
    IF v_item ? 'observed_fights' THEN
      IF jsonb_typeof(v_item->'observed_fights') IS DISTINCT FROM 'array' THEN
        RAISE EXCEPTION 'Liste de combats invalide';
      END IF;
      v_fights := v_fights + jsonb_array_length(v_item->'observed_fights');
    END IF;
    IF v_type = 'unchanged' THEN CONTINUE; END IF;
    v_kind := CASE v_type WHEN 'create_event_proposal' THEN 'create_event' WHEN 'add_fights_proposal' THEN 'add_fight' WHEN 'watch_only' THEN 'watch_only' ELSE 'review_discrepancy' END;
    v_status := CASE WHEN v_type IN ('blocked', 'review_discrepancy') OR v_error_count > 0 THEN 'blocked' ELSE 'pending' END;
    v_blocked := v_blocked OR v_status = 'blocked';
    INSERT INTO public.proposals(ingest_run_id, kind, status, source_url, source_kind, event_id, payload, evidence, reason, auto_publishable, expires_at)
    VALUES(v_run, v_kind, v_status, v_item->>'source_url', 'official', coalesce(v_item->>'existing_id', v_item#>>'{draft_event,id}'), v_item, jsonb_build_object('report_sha256', v_sha, 'observed_at', v_seen, 'existing_sha256', v_item->>'existing_sha256', 'source_url', v_item->>'source_url'), coalesce(v_item->>'reason', 'Publication desactivee pendant la validation'), false, v_seen + interval '24 hours')
    RETURNING id INTO v_proposal;
    v_count := v_count + 1;
    IF v_status = 'blocked' THEN
      INSERT INTO public.proposal_decisions(proposal_id, decision, decided_by, reason, evidence)
      VALUES(v_proposal, 'blocked', 'ufc-report-journal-v1', coalesce(v_item->>'reason', 'Rapport contenant des erreurs'), jsonb_build_object('report_sha256', v_sha, 'agenda_writes', false));
    END IF;
  END LOOP;
  UPDATE public.ingest_runs SET finished_at = now(), status = CASE WHEN v_error_count > 0 OR v_blocked THEN 'failed' ELSE 'success' END, events_observed = jsonb_array_length(p_report->'entries'), fights_observed = v_fights WHERE id = v_run;
  RETURN jsonb_build_object('run_id', v_run, 'already_recorded', false, 'proposals_recorded', v_count, 'report_sha256', v_sha, 'agenda_writes', false);
END;
$function$;
REVOKE ALL ON FUNCTION public.record_ufc_report_v1(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_ufc_report_v1(jsonb) TO service_role;
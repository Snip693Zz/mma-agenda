-- Enregistrement des propositions de creation d'evenements officiels (PFL d'abord).
-- N'ecrit que dans ingest_runs et proposals ; ne cree aucun evenement et ne publie rien.
CREATE OR REPLACE FUNCTION public.record_create_event_report_v1(p_report jsonb)
 RETURNS jsonb
 LANGUAGE plpgsql
 SET search_path TO 'pg_catalog', 'public'
AS $function$
DECLARE
 v_org text; v_pol public.create_event_policy%ROWTYPE; v_seen timestamptz; v_sha text; v_run uuid;
 v_item jsonb; v_eid text; v_id uuid; v_ids jsonb := '[]'::jsonb; v_skipped integer := 0; v_total integer;
BEGIN
 IF jsonb_typeof(p_report) IS DISTINCT FROM 'object'
    OR p_report->>'mode' IS DISTINCT FROM 'create_event_proposal_report'
    OR p_report->'database_writes' IS DISTINCT FROM 'false'::jsonb
    OR p_report->'automatic_publication' IS DISTINCT FROM 'false'::jsonb
    OR jsonb_typeof(p_report->'proposals') IS DISTINCT FROM 'array' THEN
  RAISE EXCEPTION 'Rapport de creation invalide';
 END IF;
 v_org := p_report->>'org';
 SELECT * INTO v_pol FROM public.create_event_policy WHERE org = v_org;
 IF NOT FOUND THEN RAISE EXCEPTION 'Organisation inconnue'; END IF;
 v_seen := (p_report->>'generated_at')::timestamptz;
 IF v_seen IS NULL OR v_seen > now() + interval '5 minutes' OR v_seen < now() - interval '6 hours' THEN
  RAISE EXCEPTION 'Horodatage absent, futur ou trop ancien';
 END IF;
 v_total := jsonb_array_length(p_report->'proposals');
 IF v_total = 0 THEN
  RETURN jsonb_build_object('run_id', NULL, 'already_recorded', false, 'proposals_recorded', 0, 'proposals_skipped', 0, 'proposal_ids', '[]'::jsonb, 'agenda_writes', false);
 END IF;
 v_sha := encode(sha256(convert_to(p_report::text, 'UTF8')), 'hex');
 PERFORM pg_advisory_xact_lock(hashtextextended('create-event-report:' || v_org, 0));
 SELECT id INTO v_run FROM public.ingest_runs WHERE source_report = 'create-event-proposals.json' AND source_sha256 = v_sha ORDER BY started_at LIMIT 1;
 IF v_run IS NOT NULL THEN
  RETURN jsonb_build_object('run_id', v_run, 'already_recorded', true, 'proposals_recorded', 0, 'proposals_skipped', 0,
    'proposal_ids', coalesce((SELECT jsonb_agg(id) FROM public.proposals WHERE ingest_run_id = v_run AND status = 'pending'), '[]'::jsonb), 'agenda_writes', false);
 END IF;
 INSERT INTO public.ingest_runs(started_at, status, source_report, source_sha256, errors, extra)
 VALUES (v_seen, 'running', 'create-event-proposals.json', v_sha, 0, jsonb_build_object('mode', 'create_event_record', 'report', p_report))
 RETURNING id INTO v_run;
 FOR v_item IN SELECT value FROM jsonb_array_elements(p_report->'proposals') LOOP
  IF v_item->>'kind' IS DISTINCT FROM 'create_event' OR v_item->>'org' IS DISTINCT FROM v_org
     OR coalesce(v_item->>'source_url', '') !~ v_pol.official_url_pattern
     OR jsonb_typeof(v_item->'title') IS DISTINCT FROM 'string' OR length(btrim(v_item->>'title')) NOT BETWEEN 1 AND 300
     OR v_item->>'title' !~* v_pol.title_pattern
     OR coalesce(v_item->>'date', '') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN
   RAISE EXCEPTION 'Proposition de creation invalide';
  END IF;
  v_eid := v_pol.id_prefix || '-auto-' || substr(encode(sha256(convert_to(v_item->>'source_url', 'UTF8')), 'hex'), 1, 12);
  IF v_item->>'event_id' IS DISTINCT FROM v_eid THEN RAISE EXCEPTION 'Identite invalide'; END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE event_id = v_eid AND kind = 'create_event'
             AND (status = 'published' OR (status = 'pending' AND expires_at > now()))) THEN
   v_skipped := v_skipped + 1;
   CONTINUE;
  END IF;
  INSERT INTO public.proposals(ingest_run_id, kind, status, source_url, source_kind, event_id, payload, evidence, reason, auto_publishable, expires_at)
  VALUES (v_run, 'create_event', 'pending', v_item->>'source_url', 'official', v_eid,
          jsonb_build_object('draft_event', jsonb_build_object('id', v_eid, 'org', v_org, 'title', v_item->>'title', 'date', v_item->>'date',
                             'place', v_item->>'place', 'url', v_item->>'source_url', 'date_status', coalesce(v_item->>'date_status', 'official')),
                             'source', v_item),
          jsonb_build_object('report_sha256', v_sha, 'observed_at', v_seen, 'source_url', v_item->>'source_url'),
          'Nouvel evenement officiel detecte', false, v_seen + interval '24 hours')
  RETURNING id INTO v_id;
  v_ids := v_ids || to_jsonb(v_id);
 END LOOP;
 UPDATE public.ingest_runs SET finished_at = now(), status = 'success', events_observed = v_total WHERE id = v_run;
 RETURN jsonb_build_object('run_id', v_run, 'already_recorded', false, 'proposals_recorded', jsonb_array_length(v_ids),
   'proposals_skipped', v_skipped, 'proposal_ids', v_ids, 'report_sha256', v_sha, 'agenda_writes', false);
END;
$function$;

REVOKE ALL ON FUNCTION public.record_create_event_report_v1(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_create_event_report_v1(jsonb) TO service_role;

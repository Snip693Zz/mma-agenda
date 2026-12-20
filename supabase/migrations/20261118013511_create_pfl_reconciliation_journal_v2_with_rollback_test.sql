SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '30s';
CREATE OR REPLACE FUNCTION public.record_pfl_reconciliation_v2(p_report jsonb) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER SET search_path = pg_catalog, public AS $function$
DECLARE
  r jsonb := p_report #> '{extra,report}';
  e jsonb; p jsonb; v_payload jsonb; v_evidence jsonb; v_identity jsonb; v_receipt jsonb;
  v_run uuid; v_proposal uuid; v_sha text; v_source text; v_event text;
  v_kind text; v_status text; v_original_kind text; v_key text; a text; b text;
  v_created int := 0; v_skipped int := 0; v_blocked int := 0;
BEGIN
  IF jsonb_typeof(p_report) IS DISTINCT FROM 'object'
     OR p_report->>'source_report' IS DISTINCT FROM 'pfl_reconciliation_report'
     OR r->>'mode' IS DISTINCT FROM 'pfl_reconciliation_report'
     OR r->'automatic_publication' IS DISTINCT FROM 'false'::jsonb
     OR r->'errors' IS DISTINCT FROM '[]'::jsonb
     OR jsonb_typeof(r->'reports') IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'Invalid PFL journal report';
  END IF;
  IF jsonb_array_length(r->'reports') = 0 THEN RAISE EXCEPTION 'Empty PFL report'; END IF;
  v_sha := encode(sha256(convert_to(r::text,'UTF8')),'hex');
  PERFORM pg_advisory_xact_lock(hashtextextended('pfl-journal-v2:' || v_sha,0));
  SELECT id, extra->'journal_receipt' INTO v_run, v_receipt
  FROM public.ingest_runs WHERE source_report='pfl_reconciliation_journal_v2' AND source_sha256=v_sha
  ORDER BY started_at LIMIT 1;
  IF v_run IS NOT NULL THEN
    IF v_receipt IS NULL THEN RAISE EXCEPTION 'Incomplete prior PFL journal'; END IF;
    RETURN v_receipt || jsonb_build_object('already_recorded',true,'proposals_created',0,'blocked',0);
  END IF;
  INSERT INTO public.ingest_runs(status,source_report,source_sha256,events_observed,fights_observed,errors,extra)
  VALUES ('running','pfl_reconciliation_journal_v2',v_sha,jsonb_array_length(r->'reports'),
          coalesce((r->>'fights_observed')::int,0),0,jsonb_build_object('report',r,'mode','journal_only'))
  RETURNING id INTO v_run;
  FOR e IN SELECT value FROM jsonb_array_elements(r->'reports') LOOP
    v_source := e->>'source_url'; v_event := e->>'event_id';
    IF coalesce(v_source,'') !~ '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+/?$'
       OR NOT EXISTS (SELECT 1 FROM public.events WHERE id=v_event AND org='PFL')
       OR jsonb_typeof(e->'proposals') IS DISTINCT FROM 'array' THEN
      RAISE EXCEPTION 'Invalid PFL event or source';
    END IF;
    IF jsonb_array_length(e->'proposals') > 0 AND e#>'{source_validation,can_reconcile}' IS DISTINCT FROM 'true'::jsonb THEN
      RAISE EXCEPTION 'Unvalidated PFL source';
    END IF;
    FOR p IN SELECT value FROM jsonb_array_elements(e->'proposals') LOOP
      v_original_kind := p->>'kind';
      v_kind := CASE WHEN v_original_kind='blocked' THEN 'review_discrepancy' ELSE v_original_kind END;
      v_status := CASE WHEN v_original_kind='blocked' THEN 'blocked' ELSE p->>'status' END;
      v_payload := p->'payload';
      IF p->>'event_id' IS DISTINCT FROM v_event
         OR coalesce(v_kind,'') NOT IN ('add_fight','update_event','review_discrepancy','watch_only')
         OR coalesce(v_status,'') NOT IN ('pending','blocked')
         OR coalesce(p->>'source_kind','') NOT IN ('official','secondary')
         OR jsonb_typeof(v_payload) IS DISTINCT FROM 'object'
         OR jsonb_typeof(coalesce(p->'evidence','{}'::jsonb)) IS DISTINCT FROM 'object' THEN
        RAISE EXCEPTION 'Invalid PFL proposal';
      END IF;
      IF v_kind='add_fight' THEN
        IF jsonb_typeof(v_payload->'fighter_a') IS DISTINCT FROM 'string' OR jsonb_typeof(v_payload->'fighter_b') IS DISTINCT FROM 'string' THEN RAISE EXCEPTION 'Missing fighter names'; END IF;
        a := lower(regexp_replace(btrim(normalize(v_payload->>'fighter_a',NFC)),'\s+',' ','g'));
        b := lower(regexp_replace(btrim(normalize(v_payload->>'fighter_b',NFC)),'\s+',' ','g'));
        IF a='' OR b='' OR a=b THEN RAISE EXCEPTION 'Invalid fighter pair'; END IF;
        v_identity := jsonb_build_array(least(a,b),greatest(a,b));
      ELSE v_identity := v_payload; END IF;
      v_key := encode(sha256(convert_to(jsonb_build_array(1,v_event,v_kind,v_identity)::text,'UTF8')),'hex');
      v_evidence := coalesce(p->'evidence','{}'::jsonb) || jsonb_build_object(
        'reported_source_url',p->>'source_url','source_url',v_source,'original_kind',v_original_kind,
        'comparator_auto_publishable',p->'auto_publishable','journal_only',true,
        'proposal_key_version',1,'proposal_key',v_key,'report_sha256',v_sha);
      v_proposal := NULL;
      INSERT INTO public.proposals(ingest_run_id,kind,status,source_url,source_kind,event_id,payload,evidence,reason,auto_publishable,journal_key)
      VALUES (v_run,v_kind,v_status,v_source,p->>'source_kind',v_event,v_payload,v_evidence,coalesce(p->>'reason',''),false,v_key)
      ON CONFLICT (event_id,kind,journal_key) WHERE journal_key IS NOT NULL DO NOTHING RETURNING id INTO v_proposal;
      IF v_proposal IS NULL THEN v_skipped := v_skipped+1; CONTINUE; END IF;
      v_created := v_created+1;
      IF v_status='blocked' THEN
        INSERT INTO public.proposal_decisions(proposal_id,decision,decided_by,reason,evidence)
        VALUES (v_proposal,'blocked','pfl-journal-v2',coalesce(p->>'reason','Manual review required'),jsonb_build_object('report_sha256',v_sha,'agenda_writes',false));
        v_blocked := v_blocked+1;
      END IF;
    END LOOP;
  END LOOP;
  v_receipt := jsonb_build_object('ingest_run_id',v_run,'proposals_created',v_created,
    'proposals_skipped',v_skipped,'blocked',v_blocked,'already_recorded',false,
    'agenda_writes',false,'automatic_publication',false,'report_sha256',v_sha);
  UPDATE public.ingest_runs SET status='success',finished_at=now(),extra=extra || jsonb_build_object('journal_receipt',v_receipt) WHERE id=v_run;
  RETURN v_receipt;
END;
$function$;
REVOKE ALL ON FUNCTION public.record_pfl_reconciliation_v2(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_pfl_reconciliation_v2(jsonb) TO service_role;

DO $integration_test$
DECLARE
  input_report jsonb; first_receipt jsonb; replay_receipt jsonb; variant_receipt jsonb;
  before_counts bigint[]; after_counts bigint[]; passed boolean := false;
BEGIN
  SELECT to_jsonb(t) INTO input_report FROM public.ingest_runs t
  WHERE source_report='pfl_reconciliation_report'
    AND extra#>>'{report,summary,total}'='24'
    AND extra#>>'{report,summary,add_fight}'='9'
    AND extra#>>'{report,summary,blocked}'='14'
    AND extra#>'{report,errors}'='[]'::jsonb
  ORDER BY started_at DESC LIMIT 1;
  IF input_report IS NULL THEN RAISE EXCEPTION 'Required real PFL fixture not found'; END IF;
  before_counts := ARRAY[(SELECT count(*) FROM public.ingest_runs),(SELECT count(*) FROM public.proposals),(SELECT count(*) FROM public.proposal_decisions)];
  BEGIN
    first_receipt := public.record_pfl_reconciliation_v2(input_report);
    IF first_receipt->>'proposals_created' IS DISTINCT FROM '24' OR first_receipt->>'blocked' IS DISTINCT FROM '14' THEN RAISE EXCEPTION 'Unexpected real-report journal counts'; END IF;
    IF (SELECT count(*) FROM public.proposals WHERE ingest_run_id=(first_receipt->>'ingest_run_id')::uuid AND auto_publishable=false) <> 24
       OR (SELECT count(*) FROM public.proposals WHERE ingest_run_id=(first_receipt->>'ingest_run_id')::uuid AND event_id='pfl-lyon' AND source_url='https://pflmma.com/event/pfl-lyon-2026') <> 9 THEN RAISE EXCEPTION 'Safety or provenance regression'; END IF;
    replay_receipt := public.record_pfl_reconciliation_v2(input_report);
    IF replay_receipt->>'already_recorded' IS DISTINCT FROM 'true' OR replay_receipt->>'proposals_created' IS DISTINCT FROM '0'
       OR replay_receipt->>'ingest_run_id' IS DISTINCT FROM first_receipt->>'ingest_run_id' THEN RAISE EXCEPTION 'Same-report replay regression'; END IF;
    input_report := jsonb_set(input_report,'{extra,report,journal_test_variant}','true'::jsonb);
    variant_receipt := public.record_pfl_reconciliation_v2(input_report);
    IF variant_receipt->>'proposals_created' IS DISTINCT FROM '0' OR variant_receipt->>'proposals_skipped' IS DISTINCT FROM '24' THEN RAISE EXCEPTION 'Cross-run deduplication regression'; END IF;
    passed := true;
    RAISE EXCEPTION 'PFL_INTEGRATION_TEST_ROLLBACK';
  EXCEPTION WHEN raise_exception THEN
    IF SQLERRM <> 'PFL_INTEGRATION_TEST_ROLLBACK' THEN RAISE; END IF;
  END;
  after_counts := ARRAY[(SELECT count(*) FROM public.ingest_runs),(SELECT count(*) FROM public.proposals),(SELECT count(*) FROM public.proposal_decisions)];
  IF NOT passed OR before_counts IS DISTINCT FROM after_counts THEN RAISE EXCEPTION 'Journal test rollback failed'; END IF;
END;
$integration_test$;
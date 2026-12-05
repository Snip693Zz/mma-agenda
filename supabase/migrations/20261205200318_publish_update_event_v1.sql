CREATE OR REPLACE FUNCTION public.publish_update_event_v1(p_proposal_id uuid)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public'
 SET "TimeZone" TO 'UTC'
 SET lock_timeout TO '3s'
AS $function$
DECLARE
 p public.proposals%ROWTYPE; r public.ingest_runs%ROWTYPE;
 pol public.create_event_policy%ROWTYPE; e public.events%ROWTYPE;
 org_code text; moment timestamptz; seen timestamptz; today date; n integer;
 item jsonb; fld text; val text; expected text; cur_val text;
 changes jsonb := '[]'::jsonb; seen_fields text[] := '{}';
 v_date date; v_place text; v_title text;
 max_gap constant integer := 60;
BEGIN
 IF p_proposal_id IS NULL THEN
  RETURN jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false);
 END IF;
 moment := clock_timestamp();
 today := (moment AT TIME ZONE 'UTC')::date;
 SELECT * INTO STRICT p FROM public.proposals WHERE id = p_proposal_id FOR UPDATE;
 IF p.status = 'published' THEN
  RETURN jsonb_build_object('status','already_published','agenda_writes',false,'journal_writes',false);
 END IF;
 org_code := p.payload->>'org';
 SELECT * INTO pol FROM public.create_event_policy WHERE org = org_code AND enabled FOR SHARE;
 IF NOT FOUND THEN
  RETURN jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false);
 END IF;
 LOCK TABLE public.events IN SHARE ROW EXCLUSIVE MODE;
 IF p.kind IS DISTINCT FROM 'update_event' OR p.status IS DISTINCT FROM 'pending'
    OR p.source_kind IS DISTINCT FROM 'official'
    OR p.payload->>'type' IS DISTINCT FROM 'update_event_v1'
    OR coalesce(p.source_url,'') !~ pol.official_url_pattern THEN
  RAISE EXCEPTION 'Proposition non admissible';
 END IF;
 SELECT * INTO STRICT r FROM public.ingest_runs WHERE id = p.ingest_run_id FOR SHARE;
 seen := coalesce(r.finished_at, r.started_at);
 IF r.status IS DISTINCT FROM 'success'
    OR p.evidence->>'report_sha256' IS DISTINCT FROM r.source_sha256
    OR seen < moment - interval '24 hours'
    OR p.expires_at IS NULL OR p.expires_at <= moment THEN
  RAISE EXCEPTION 'Provenance ou fraicheur invalide';
 END IF;
 SELECT count(*) INTO n FROM public.events
  WHERE url = p.source_url OR official_card_url = p.source_url;
 IF n <> 1 THEN RAISE EXCEPTION 'Rapprochement ambigu'; END IF;
 SELECT * INTO STRICT e FROM public.events
  WHERE url = p.source_url OR official_card_url = p.source_url;
 IF e.id IS DISTINCT FROM p.event_id OR e.org IS DISTINCT FROM org_code
    OR p.payload->>'event_id' IS DISTINCT FROM e.id THEN
  RAISE EXCEPTION 'Identite invalide';
 END IF;
 IF e.event_date < today THEN
  RETURN jsonb_build_object('status','review_required','reason','Evenement passe : aucune modification','agenda_writes',false,'journal_writes',false);
 END IF;
 IF jsonb_typeof(p.payload->'updates') IS DISTINCT FROM 'array'
    OR jsonb_array_length(p.payload->'updates') NOT BETWEEN 1 AND 3
    OR jsonb_typeof(p.payload->'expected_current') IS DISTINCT FROM 'object' THEN
  RAISE EXCEPTION 'Mises a jour invalides';
 END IF;
 v_date := e.event_date; v_place := e.place; v_title := e.title;
 FOR item IN SELECT value FROM jsonb_array_elements(p.payload->'updates') LOOP
  fld := item->>'field';
  val := btrim(coalesce(item->>'proposed_value',''));
  IF fld IS NULL OR fld NOT IN ('event_date','place','title')
     OR fld = ANY(seen_fields) OR val = '' THEN
   RAISE EXCEPTION 'Champ non admissible';
  END IF;
  seen_fields := seen_fields || fld;
  expected := p.payload->'expected_current'->>fld;
  cur_val := CASE fld WHEN 'event_date' THEN e.event_date::text WHEN 'place' THEN e.place ELSE e.title END;
  IF expected IS DISTINCT FROM cur_val THEN
   RETURN jsonb_build_object('status','review_required','reason','L evenement a change depuis le rapport','agenda_writes',false,'journal_writes',false);
  END IF;
  IF fld = 'event_date' THEN
   IF val !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RAISE EXCEPTION 'Date invalide'; END IF;
   v_date := val::date;
   IF v_date < today THEN
    RETURN jsonb_build_object('status','review_required','reason','Nouvelle date passee','agenda_writes',false,'journal_writes',false);
   END IF;
   IF abs(v_date - e.event_date) > max_gap THEN
    RETURN jsonb_build_object('status','review_required','reason','Ecart de date superieur a 60 jours','agenda_writes',false,'journal_writes',false);
   END IF;
  ELSIF fld = 'title' THEN
   IF length(val) > 300 OR val !~* pol.title_pattern THEN RAISE EXCEPTION 'Titre invalide'; END IF;
   v_title := val;
  ELSE
   IF length(val) > 200 THEN RAISE EXCEPTION 'Lieu invalide'; END IF;
   v_place := val;
  END IF;
  IF val IS DISTINCT FROM cur_val THEN
   changes := changes || jsonb_build_object('field',fld,'from',cur_val,'to',val);
  END IF;
 END LOOP;
 IF NOT e.official THEN
  changes := changes || jsonb_build_object('field','official','from','false','to','true');
 END IF;
 IF jsonb_array_length(changes) = 0 THEN
  RETURN jsonb_build_object('status','already_present','agenda_writes',false,'journal_writes',false);
 END IF;
 UPDATE public.events SET
  event_date = v_date, place = v_place, title = v_title, official = true,
  verified = (seen AT TIME ZONE 'UTC')::date,
  extra = e.extra || jsonb_build_object('source_url',p.source_url,'report_sha256',r.source_sha256,
          'date_status',coalesce(p.payload->>'date_status','official'),'date_observed_at',p.evidence->>'observed_at'),
  updated_at = clock_timestamp()
 WHERE id = e.id;
 FOR item IN SELECT value FROM jsonb_array_elements(changes) LOOP
  INSERT INTO public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256)
  VALUES (p.id,'events',e.id,'update',
   jsonb_build_object('field',item->>'field','from',item->>'from','to',item->>'to','source_url',p.source_url),
   r.source_sha256);
 END LOOP;
 UPDATE public.proposals SET status='published', auto_publishable=false, updated_at=clock_timestamp() WHERE id = p.id;
 INSERT INTO public.proposal_decisions(proposal_id,decision,decided_by,reason,evidence)
 VALUES (p.id,'published','update-event-v1','Mise a jour officielle revalidee dans la transaction',
         jsonb_build_object('report_sha256',r.source_sha256,'event_id',e.id,'changes',changes));
 RETURN jsonb_build_object('status','published','proposal_id',p.id,'event_id',e.id,'applied_updates',changes,'agenda_writes',true,'journal_writes',true);
END;
$function$;

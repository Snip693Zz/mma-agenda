ALTER TABLE public.ufc_publication_policy DROP CONSTRAINT ufc_publication_policy_policy_key_check;
ALTER TABLE public.ufc_publication_policy ADD CONSTRAINT ufc_publication_policy_policy_key_check CHECK (policy_key IN ('add_fights_v1','update_event_v1','create_event_v1'));
INSERT INTO public.ufc_publication_policy(policy_key,enabled) VALUES ('create_event_v1',false) ON CONFLICT (policy_key) DO NOTHING;
CREATE OR REPLACE FUNCTION public.publish_ufc_create_event_v1(p_proposal_id uuid) RETURNS jsonb
LANGUAGE plpgsql SECURITY INVOKER
SET search_path TO pg_catalog,public SET "TimeZone" TO 'UTC' SET lock_timeout TO '3s'
AS $fn$
DECLARE
 p public.proposals%ROWTYPE; r public.ingest_runs%ROWTYPE;
 report jsonb; payload jsonb; draft jsonb; meta jsonb; pairs jsonb; pair jsonb; cards jsonb;
 seen timestamptz; moment timestamptz; event_day date; eid text; total integer; distinct_names integer; pos integer:=0;
BEGIN
 IF p_proposal_id IS NULL THEN RETURN jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false); END IF;
 PERFORM 1 FROM public.ufc_publication_policy WHERE policy_key='create_event_v1' AND enabled FOR SHARE;
 IF NOT FOUND THEN RETURN jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false); END IF;
 LOCK TABLE public.events,public.event_cards,public.fights IN SHARE ROW EXCLUSIVE MODE;
 moment:=clock_timestamp();
 SELECT * INTO STRICT p FROM public.proposals WHERE id=p_proposal_id FOR UPDATE;
 IF p.status='published' THEN RETURN jsonb_build_object('status','already_published','agenda_writes',false,'journal_writes',false); END IF;
 IF p.kind IS DISTINCT FROM 'create_event' OR p.status IS DISTINCT FROM 'pending' OR p.source_kind IS DISTINCT FROM 'official' OR coalesce(p.source_url,'') !~ '^https://www[.]ufc[.]com/event/[a-zA-Z0-9-]+$' THEN RAISE EXCEPTION 'Proposition non admissible'; END IF;
 SELECT * INTO STRICT r FROM public.ingest_runs WHERE id=p.ingest_run_id FOR SHARE;
 report:=r.extra->'report'; payload:=p.payload; draft:=payload->'draft_event'; meta:=payload->'metadata_evidence'; pairs:=payload->'observed_fights'; cards:=draft->'cards';
 IF r.status IS DISTINCT FROM 'success' OR r.extra->>'hash_format' IS DISTINCT FROM 'postgres_jsonb_text_sha256' OR p.evidence->>'report_sha256' IS DISTINCT FROM r.source_sha256 OR encode(sha256(convert_to(report::text,'UTF8')),'hex') IS DISTINCT FROM r.source_sha256 THEN RAISE EXCEPTION 'Provenance incoherente'; END IF;
 IF report->>'mode' IS DISTINCT FROM 'read_only' OR report->'database_read' IS DISTINCT FROM 'true'::jsonb OR report->'database_writes' IS DISTINCT FROM 'false'::jsonb OR report->'fallback_writes' IS DISTINCT FROM 'false'::jsonb OR report->'automatic_publication' IS DISTINCT FROM 'false'::jsonb OR report->'published' IS DISTINCT FROM '[]'::jsonb OR report->'errors' IS DISTINCT FROM '[]'::jsonb THEN RAISE EXCEPTION 'Rapport non admissible'; END IF;
 seen:=(report->>'cards_generated_at')::timestamptz;
 IF seen IS NULL OR seen<moment-interval '24 hours' OR seen>moment+interval '5 minutes' OR p.expires_at IS NULL OR p.expires_at<=moment OR p.expires_at>seen+interval '24 hours' THEN RAISE EXCEPTION 'Proposition expiree'; END IF;
 IF NOT EXISTS (SELECT 1 FROM jsonb_array_elements(report->'entries') x WHERE x.value=payload) OR payload->>'type' IS DISTINCT FROM 'create_event_proposal' OR payload->>'source_url' IS DISTINCT FROM p.source_url OR payload->'deletions_allowed' IS DISTINCT FROM 'false'::jsonb OR payload->'ready_to_publish' IS DISTINCT FROM 'false'::jsonb OR payload->'auto_publishable' IS DISTINCT FROM 'false'::jsonb OR payload->'requires_review' IS DISTINCT FROM 'true'::jsonb OR payload ? 'existing_id' THEN RAISE EXCEPTION 'Contenu non justifie'; END IF;
 eid:='ufc-auto-'||substr(encode(sha256(convert_to(p.source_url,'UTF8')),'hex'),1,12);
 IF draft->>'id' IS DISTINCT FROM eid OR p.event_id IS DISTINCT FROM eid OR draft->>'org' IS DISTINCT FROM 'UFC' OR draft->>'url' IS DISTINCT FROM p.source_url OR draft->>'officialCardUrl' IS DISTINCT FROM p.source_url OR draft->'official' IS DISTINCT FROM 'false'::jsonb THEN RAISE EXCEPTION 'Identite invalide'; END IF;
 IF meta->>'source_kind' IS DISTINCT FROM 'official' OR meta->>'method' IS DISTINCT FROM 'ufc_hero_timestamp' OR meta->>'source_url' IS DISTINCT FROM p.source_url OR meta->>'date' IS DISTINCT FROM draft->>'date' OR meta->>'title' IS DISTINCT FROM draft->>'title' THEN RAISE EXCEPTION 'Metadonnees non justifiees'; END IF;
 IF jsonb_typeof(draft->'title') IS DISTINCT FROM 'string' OR length(btrim(draft->>'title')) NOT BETWEEN 1 AND 300 OR draft->>'title' !~* '\mUFC\M' OR coalesce(draft->>'date','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RAISE EXCEPTION 'Titre ou date invalide'; END IF;
 event_day:=(draft->>'date')::date;
 IF event_day<(moment AT TIME ZONE 'UTC')::date OR event_day::text IS DISTINCT FROM draft->>'date' THEN RAISE EXCEPTION 'Date passee ou invalide'; END IF;
 IF draft->>'place' IS DISTINCT FROM coalesce(nullif(meta->>'place',''),'Lieu à confirmer') THEN RAISE EXCEPTION 'Lieu non justifie'; END IF;
 IF jsonb_typeof(pairs) IS DISTINCT FROM 'array' OR jsonb_typeof(cards) IS DISTINCT FROM 'array' OR payload->'existing_not_observed' IS DISTINCT FROM '[]'::jsonb OR payload->'new_pairs' IS DISTINCT FROM pairs THEN RAISE EXCEPTION 'Listes invalides'; END IF;
 IF jsonb_array_length(pairs)>100 THEN RAISE EXCEPTION 'Trop de combats'; END IF;
 IF jsonb_array_length(pairs)=0 THEN
  IF cards IS DISTINCT FROM '[]'::jsonb OR payload#>>'{pending_evidence,visible_placeholder}' IS DISTINCT FROM 'TBD vs TBD' OR payload#>'{pending_evidence,event_metadata_checked}' IS DISTINCT FROM 'true'::jsonb OR payload#>'{pending_evidence,athlete_links_found}' IS DISTINCT FROM 'false'::jsonb OR payload#>'{pending_evidence,structured_fighter_fields_found}' IS DISTINCT FROM 'false'::jsonb THEN RAISE EXCEPTION 'Annonce sans combats non verifiee'; END IF;
 ELSE
  IF jsonb_array_length(cards)<>1 OR cards#>'{0,fights}' IS DISTINCT FROM pairs OR cards#>'{0,start}' IS DISTINCT FROM 'null'::jsonb OR cards#>>'{0,source}' IS DISTINCT FROM p.source_url OR cards#>>'{0,level}' IS DISTINCT FROM 'official' THEN RAISE EXCEPTION 'Carte non justifiee'; END IF;
  FOR pair IN SELECT value FROM jsonb_array_elements(pairs) LOOP
   IF jsonb_typeof(pair) IS DISTINCT FROM 'array' OR jsonb_array_length(pair)<>2 THEN RAISE EXCEPTION 'Paire invalide'; END IF;
   IF jsonb_typeof(pair->0) IS DISTINCT FROM 'string' OR jsonb_typeof(pair->1) IS DISTINCT FROM 'string' OR length(btrim(pair->>0)) NOT BETWEEN 1 AND 160 OR length(btrim(pair->>1)) NOT BETWEEN 1 AND 160 THEN RAISE EXCEPTION 'Noms invalides'; END IF;
  END LOOP;
  SELECT count(*),count(DISTINCT lower(normalize(regexp_replace(btrim(n.name),'[[:space:]]+',' ','g'),NFC))) INTO total,distinct_names FROM jsonb_array_elements(pairs) x CROSS JOIN LATERAL jsonb_array_elements_text(x.value) n(name);
  IF total<>distinct_names THEN RAISE EXCEPTION 'Combattant annonce plusieurs fois'; END IF;
 END IF;
 IF EXISTS (SELECT 1 FROM public.events e WHERE e.id=eid OR e.url=p.source_url OR e.official_card_url=p.source_url OR (e.org='UFC' AND e.event_date=event_day)) THEN
  RETURN jsonb_build_object('status','duplicate_requires_review','agenda_writes',false,'journal_writes',false);
 END IF;
 INSERT INTO public.events(id,org,title,event_date,place,official,url,official_card_url,note,verified,extra) VALUES(eid,'UFC',draft->>'title',event_day,draft->>'place',false,p.source_url,p.source_url,'Annonce officielle UFC ; répartition et horaires des cartes à confirmer.',(seen AT TIME ZONE 'UTC')::date,jsonb_build_object('source_url',p.source_url,'report_sha256',r.source_sha256,'metadata_evidence',meta));
 INSERT INTO public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256) VALUES(p.id,'events',eid,'insert',jsonb_build_object('event_id',eid,'source_url',p.source_url,'title',draft->>'title','date',event_day),r.source_sha256);
 IF jsonb_array_length(pairs)>0 THEN
  INSERT INTO public.event_cards(event_id,position,name,start_at,level,source,extra) VALUES(eid,0,'Combats officiels — répartition à confirmer',NULL,'official',p.source_url,jsonb_build_object('allocation','unassigned','source_url',p.source_url));
  INSERT INTO public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256) VALUES(p.id,'event_cards',jsonb_build_object('event_id',eid,'position',0)::text,'insert',jsonb_build_object('allocation','unassigned','start_at',NULL),r.source_sha256);
  FOR pair IN SELECT value FROM jsonb_array_elements(pairs) LOOP
   INSERT INTO public.fights(event_id,card_position,position,fighter_a,fighter_b) VALUES(eid,0,pos,pair->>0,pair->>1);
   INSERT INTO public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256) VALUES(p.id,'fights',jsonb_build_object('event_id',eid,'card_position',0,'position',pos)::text,'insert',jsonb_build_object('fighters',pair,'source_url',p.source_url),r.source_sha256);
   pos:=pos+1;
  END LOOP;
 END IF;
 UPDATE public.proposals SET status='published',auto_publishable=false,updated_at=clock_timestamp() WHERE id=p.id;
 INSERT INTO public.proposal_decisions(proposal_id,decision,decided_by,reason,evidence) VALUES(p.id,'published','ufc-create-event-v1','Creation officielle revalidee dans la transaction',jsonb_build_object('report_sha256',r.source_sha256,'event_id',eid));
 RETURN jsonb_build_object('status','published','proposal_id',p.id,'event_id',eid,'inserted_fights',pairs,'agenda_writes',true,'journal_writes',true);
END;
$fn$;
REVOKE ALL ON FUNCTION public.publish_ufc_create_event_v1(uuid) FROM PUBLIC,anon,authenticated;
GRANT EXECUTE ON FUNCTION public.publish_ufc_create_event_v1(uuid) TO service_role;
DO $test$ BEGIN
 IF EXISTS (SELECT 1 FROM public.ufc_publication_policy WHERE policy_key='create_event_v1' AND enabled) THEN RAISE EXCEPTION 'La nouvelle politique doit rester desactivee'; END IF;
 IF public.publish_ufc_create_event_v1(gen_random_uuid())->>'status' IS DISTINCT FROM 'disabled' THEN RAISE EXCEPTION 'Echec du controle desactivation'; END IF;
END $test$;
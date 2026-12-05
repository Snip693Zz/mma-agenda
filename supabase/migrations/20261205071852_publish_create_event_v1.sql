-- Creation generique d'evenements (PFL d'abord). Fonction non activee : la politique est desactivee.
-- A appliquer manuellement apres relecture ; ne publie rien tant que enabled = false.
CREATE TABLE IF NOT EXISTS public.create_event_policy (
  org text PRIMARY KEY,
  enabled boolean NOT NULL DEFAULT false,
  id_prefix text NOT NULL,
  official_url_pattern text NOT NULL,
  title_pattern text NOT NULL,
  updated_at timestamptz NOT NULL DEFAULT now()
);
ALTER TABLE public.create_event_policy ENABLE ROW LEVEL SECURITY;

INSERT INTO public.create_event_policy(org, enabled, id_prefix, official_url_pattern, title_pattern)
VALUES ('PFL', false, 'pfl', '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+$', '(PFL|Professional Fighters League)')
ON CONFLICT (org) DO NOTHING;

CREATE OR REPLACE FUNCTION public.publish_create_event_v1(p_proposal_id uuid)
 RETURNS jsonb
 LANGUAGE plpgsql
 SECURITY DEFINER
 SET search_path TO 'pg_catalog', 'public'
 SET "TimeZone" TO 'UTC'
 SET lock_timeout TO '3s'
AS $function$
DECLARE
 p public.proposals%ROWTYPE; r public.ingest_runs%ROWTYPE; pol public.create_event_policy%ROWTYPE;
 draft jsonb; org_code text; eid text; event_day date; moment timestamptz; seen timestamptz;
 provisional boolean; note_text text;
BEGIN
 IF p_proposal_id IS NULL THEN RETURN jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false); END IF;
 moment := clock_timestamp();
 SELECT * INTO STRICT p FROM public.proposals WHERE id = p_proposal_id FOR UPDATE;
 IF p.status = 'published' THEN RETURN jsonb_build_object('status','already_published','agenda_writes',false,'journal_writes',false); END IF;
 draft := p.payload->'draft_event';
 org_code := draft->>'org';
 SELECT * INTO pol FROM public.create_event_policy WHERE org = org_code AND enabled FOR SHARE;
 IF NOT FOUND THEN RETURN jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false); END IF;
 LOCK TABLE public.events IN SHARE ROW EXCLUSIVE MODE;
 IF p.kind IS DISTINCT FROM 'create_event' OR p.status IS DISTINCT FROM 'pending' OR p.source_kind IS DISTINCT FROM 'official'
    OR coalesce(p.source_url,'') !~ pol.official_url_pattern THEN RAISE EXCEPTION 'Proposition non admissible'; END IF;
 SELECT * INTO STRICT r FROM public.ingest_runs WHERE id = p.ingest_run_id FOR SHARE;
 seen := coalesce(r.finished_at, r.started_at);
 IF r.status IS DISTINCT FROM 'success' OR p.evidence->>'report_sha256' IS DISTINCT FROM r.source_sha256
    OR seen < moment - interval '24 hours' OR p.expires_at IS NULL OR p.expires_at <= moment THEN RAISE EXCEPTION 'Provenance ou fraicheur invalide'; END IF;
 eid := pol.id_prefix || '-auto-' || substr(encode(sha256(convert_to(p.source_url,'UTF8')),'hex'),1,12);
 IF draft->>'id' IS DISTINCT FROM eid OR p.event_id IS DISTINCT FROM eid OR draft->>'url' IS DISTINCT FROM p.source_url THEN RAISE EXCEPTION 'Identite invalide'; END IF;
 IF jsonb_typeof(draft->'title') IS DISTINCT FROM 'string' OR length(btrim(draft->>'title')) NOT BETWEEN 1 AND 300
    OR draft->>'title' !~* pol.title_pattern OR coalesce(draft->>'date','') !~ '^[0-9]{4}-[0-9]{2}-[0-9]{2}$' THEN RAISE EXCEPTION 'Titre ou date invalide'; END IF;
 event_day := (draft->>'date')::date;
 IF event_day < (moment AT TIME ZONE 'UTC')::date THEN RAISE EXCEPTION 'Date passee'; END IF;
 IF EXISTS (SELECT 1 FROM public.events e WHERE e.id = eid OR e.url = p.source_url OR e.official_card_url = p.source_url
            OR (e.org = org_code AND e.event_date = event_day)) THEN
  RETURN jsonb_build_object('status','duplicate_requires_review','agenda_writes',false,'journal_writes',false);
 END IF;
 provisional := coalesce(draft->>'date_status','official') = 'provisional';
 note_text := 'Annonce officielle ' || org_code || ' ; horaires et cartes à confirmer.' || CASE WHEN provisional THEN ' Date provisoire.' ELSE '' END;
 INSERT INTO public.events(id,org,title,event_date,place,official,url,official_card_url,note,verified,extra)
 VALUES (eid, org_code, draft->>'title', event_day, coalesce(nullif(draft->>'place',''),'Lieu à confirmer'), false, p.source_url, p.source_url, note_text,
         (seen AT TIME ZONE 'UTC')::date,
         jsonb_build_object('source_url',p.source_url,'report_sha256',r.source_sha256,'date_status',coalesce(draft->>'date_status','official'),'date_observed_at',p.evidence->>'observed_at'));
 INSERT INTO public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256)
 VALUES (p.id,'events',eid,'insert',jsonb_build_object('event_id',eid,'source_url',p.source_url,'title',draft->>'title','date',event_day),r.source_sha256);
 UPDATE public.proposals SET status='published', auto_publishable=false, updated_at=clock_timestamp() WHERE id = p.id;
 INSERT INTO public.proposal_decisions(proposal_id,decision,decided_by,reason,evidence)
 VALUES (p.id,'published','create-event-v1','Creation officielle revalidee dans la transaction',jsonb_build_object('report_sha256',r.source_sha256,'event_id',eid));
 RETURN jsonb_build_object('status','published','proposal_id',p.id,'event_id',eid,'agenda_writes',true,'journal_writes',true);
END;
$function$;

REVOKE ALL ON FUNCTION public.publish_create_event_v1(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.publish_create_event_v1(uuid) TO service_role;

create or replace function public.card_report_item_error_v1(p_item jsonb)
returns text
language plpgsql stable
set search_path to 'pg_catalog', 'public'
as $fn$
declare
 s jsonb; f jsonb; side text; positions integer[] := '{}'; pos integer; names text[] := '{}'; nm text; u text; rec text; nc text;
begin
 if jsonb_typeof(p_item->'sections') is distinct from 'array'
    or jsonb_array_length(p_item->'sections') not between 1 and 2 then
  return 'sections';
 end if;
 for s in select value from jsonb_array_elements(p_item->'sections') loop
  if jsonb_typeof(s->'position') is distinct from 'number' then return 'position'; end if;
  pos := (s->>'position')::integer;
  if pos not between 0 and 1 or pos = any(positions) then return 'position'; end if;
  positions := positions || pos;
  if btrim(coalesce(s->>'name', '')) = '' or length(s->>'name') > 80 then return 'nom de section'; end if;
  begin
   perform (s->>'start_at')::timestamptz;
  exception when others then
   return 'heure de section';
  end;
  if s->>'start_at' is null then return 'heure de section'; end if;
  if jsonb_typeof(s->'fights') is distinct from 'array'
     or jsonb_array_length(s->'fights') not between 1 and 30 then
   return 'combats';
  end if;
  for f in select value from jsonb_array_elements(s->'fights') loop
   if btrim(coalesce(f->>'fighter_a', '')) = '' or btrim(coalesce(f->>'fighter_b', '')) = ''
      or f->>'fighter_a' = f->>'fighter_b' then
    return 'combattants';
   end if;
   foreach side in array array['a', 'b'] loop
    nm := f->>('fighter_' || side);
    u := coalesce(f->>('fighter_' || side || '_url'), '');
    rec := f->>('record_' || side);
    nc := f->>('nc_' || side);
    if length(nm) > 120 or nm = any(names) then return 'combattant en double ou trop long'; end if;
    names := names || nm;
    if u !~ '^https://(www[.])?pflmma[.]com/([a-z]+-)?fighter/[A-Za-z0-9._-]+/?$' then return 'adresse de fiche'; end if;
    if rec is not null and rec !~ '^[0-9]{1,3}-[0-9]{1,3}-[0-9]{1,3}$' then return 'palmares'; end if;
    if nc is not null and nc !~ '^[0-9]{1,2}$' then return 'nc'; end if;
   end loop;
  end loop;
 end loop;
 return null;
end;
$fn$;

create or replace function public.record_card_create_report_v1(p_report jsonb)
returns jsonb
language plpgsql
set search_path to 'pg_catalog', 'public'
as $fn$
declare
 v_org text; v_pol public.create_event_policy%rowtype; v_seen timestamptz; v_sha text; v_run uuid;
 v_item jsonb; v_id uuid; v_ids jsonb := '[]'::jsonb; v_skipped integer := 0; v_total integer;
 v_e public.events%rowtype; v_today date; v_events text[] := '{}'; v_n integer; v_err text;
begin
 if jsonb_typeof(p_report) is distinct from 'object'
    or p_report->>'mode' is distinct from 'pfl_card_create_report'
    or p_report->'database_writes' is distinct from 'false'::jsonb
    or p_report->'automatic_publication' is distinct from 'false'::jsonb
    or jsonb_typeof(p_report->'events') is distinct from 'array' then
  raise exception 'Rapport de cartes invalide';
 end if;
 v_org := p_report->>'org';
 select * into v_pol from public.create_event_policy where org = v_org;
 if not found then raise exception 'Organisation inconnue'; end if;
 v_seen := (p_report->>'generated_at')::timestamptz;
 if v_seen is null or v_seen > now() + interval '5 minutes' or v_seen < now() - interval '6 hours' then
  raise exception 'Horodatage absent, futur ou trop ancien';
 end if;
 v_today := (now() at time zone 'UTC')::date;
 select count(*) into v_total from jsonb_array_elements(p_report->'events') x where x->>'status' = 'card_candidate';
 if v_total = 0 then
  return jsonb_build_object('run_id', null, 'already_recorded', false, 'proposals_recorded', 0, 'proposals_skipped', 0,
    'proposal_ids', '[]'::jsonb, 'agenda_writes', false);
 end if;
 v_sha := encode(sha256(convert_to(p_report::text, 'UTF8')), 'hex');
 perform pg_advisory_xact_lock(hashtextextended('card-create-report:' || v_org, 0));
 select id into v_run from public.ingest_runs
  where source_report = 'card-create-report.json' and source_sha256 = v_sha order by started_at limit 1;
 if v_run is not null then
  return jsonb_build_object('run_id', v_run, 'already_recorded', true, 'proposals_recorded', 0, 'proposals_skipped', 0,
    'proposal_ids', coalesce((select jsonb_agg(id) from public.proposals where ingest_run_id = v_run and status = 'pending'), '[]'::jsonb),
    'agenda_writes', false);
 end if;
 insert into public.ingest_runs(started_at, status, source_report, source_sha256, errors, extra)
 values (v_seen, 'running', 'card-create-report.json', v_sha, 0, jsonb_build_object('mode', 'card_create_record', 'report', p_report))
 returning id into v_run;
 for v_item in select value from jsonb_array_elements(p_report->'events') loop
  if v_item->>'status' is distinct from 'card_candidate' then continue; end if;
  if jsonb_typeof(v_item->'event_id') is distinct from 'string' or btrim(v_item->>'event_id') = ''
     or coalesce(v_item->>'source_url', '') !~ v_pol.official_url_pattern then
   raise exception 'Proposition de carte invalide';
  end if;
  v_err := public.card_report_item_error_v1(v_item);
  if v_err is not null then raise exception 'Proposition de carte invalide : %', v_err; end if;
  if v_item->>'event_id' = any(v_events) then raise exception 'Evenement en double dans le rapport'; end if;
  v_events := v_events || (v_item->>'event_id');
  select count(*) into v_n from public.events where url = v_item->>'source_url' or official_card_url = v_item->>'source_url';
  if v_n <> 1 then raise exception 'Rapprochement ambigu'; end if;
  select * into v_e from public.events where id = v_item->>'event_id' and org = v_org
    and (url = v_item->>'source_url' or official_card_url = v_item->>'source_url');
  if not found then raise exception 'Identite invalide'; end if;
  if not v_e.official or v_e.event_date < v_today
     or exists (select 1 from public.event_cards where event_id = v_e.id)
     or exists (select 1 from public.proposals where event_id = v_e.id and kind = 'card_update' and status = 'pending' and expires_at > now()) then
   v_skipped := v_skipped + 1;
   continue;
  end if;
  insert into public.proposals(ingest_run_id, kind, status, source_url, source_kind, event_id, payload, evidence, reason, auto_publishable, expires_at)
  values (v_run, 'card_update', 'pending', v_item->>'source_url', 'official', v_e.id,
          jsonb_build_object('type', 'create_card_v1', 'org', v_org, 'event_id', v_e.id, 'sections', v_item->'sections', 'source', v_item),
          jsonb_build_object('report_sha256', v_sha, 'observed_at', v_seen, 'source_url', v_item->>'source_url'),
          'Carte officielle detectee', false, v_seen + interval '24 hours')
  returning id into v_id;
  v_ids := v_ids || to_jsonb(v_id);
 end loop;
 update public.ingest_runs set finished_at = now(), status = 'success', events_observed = v_total where id = v_run;
 return jsonb_build_object('run_id', v_run, 'already_recorded', false, 'proposals_recorded', jsonb_array_length(v_ids),
   'proposals_skipped', v_skipped, 'proposal_ids', v_ids, 'report_sha256', v_sha, 'agenda_writes', false);
end;
$fn$;

create or replace function public.publish_card_create_v1(p_proposal_id uuid)
returns jsonb
language plpgsql
security definer
set search_path to 'pg_catalog', 'public'
set "TimeZone" to 'UTC'
set lock_timeout to '3s'
as $fn$
declare
 p public.proposals%rowtype; r public.ingest_runs%rowtype; pol public.create_event_policy%rowtype; e public.events%rowtype;
 ex public.fighters%rowtype; org_code text; moment timestamptz; seen timestamptz; today date; n integer; err text;
 s jsonb; f jsonb; k integer; side text; fname text; furl text; frec text; fnc integer; note_text text; extra_card jsonb;
 cards_n integer := 0; fights_n integer := 0; seen_names text[] := '{}';
 f_new text[] := '{}'; f_upd text[] := '{}'; f_kept jsonb := '[]'::jsonb;
begin
 if p_proposal_id is null then
  return jsonb_build_object('status', 'disabled', 'agenda_writes', false, 'journal_writes', false);
 end if;
 moment := clock_timestamp();
 today := (moment at time zone 'UTC')::date;
 select * into strict p from public.proposals where id = p_proposal_id for update;
 if p.status = 'published' then
  return jsonb_build_object('status', 'already_published', 'agenda_writes', false, 'journal_writes', false);
 end if;
 org_code := p.payload->>'org';
 select * into pol from public.create_event_policy where org = org_code and enabled for share;
 if not found then
  return jsonb_build_object('status', 'disabled', 'agenda_writes', false, 'journal_writes', false);
 end if;
 if p.kind is distinct from 'card_update' or p.status is distinct from 'pending'
    or p.source_kind is distinct from 'official'
    or p.payload->>'type' is distinct from 'create_card_v1'
    or coalesce(p.source_url, '') !~ pol.official_url_pattern then
  raise exception 'Proposition non admissible';
 end if;
 select * into strict r from public.ingest_runs where id = p.ingest_run_id for share;
 seen := coalesce(r.finished_at, r.started_at);
 if r.status is distinct from 'success'
    or p.evidence->>'report_sha256' is distinct from r.source_sha256
    or seen < moment - interval '24 hours'
    or p.expires_at is null or p.expires_at <= moment then
  raise exception 'Provenance ou fraicheur invalide';
 end if;
 select count(*) into n from public.events where url = p.source_url or official_card_url = p.source_url;
 if n <> 1 then raise exception 'Rapprochement ambigu'; end if;
 select * into strict e from public.events where url = p.source_url or official_card_url = p.source_url;
 if e.id is distinct from p.event_id or e.org is distinct from org_code
    or p.payload->>'event_id' is distinct from e.id then
  raise exception 'Identite invalide';
 end if;
 if not e.official then
  return jsonb_build_object('status', 'review_required', 'reason', 'Evenement non officiel', 'agenda_writes', false, 'journal_writes', false);
 end if;
 if e.event_date < today then
  return jsonb_build_object('status', 'review_required', 'reason', 'Evenement passe : aucune modification', 'agenda_writes', false, 'journal_writes', false);
 end if;
 perform 1 from public.events where id = e.id for update;
 if exists (select 1 from public.event_cards where event_id = e.id) then
  return jsonb_build_object('status', 'review_required', 'reason', 'Cartes deja presentes', 'agenda_writes', false, 'journal_writes', false);
 end if;
 err := public.card_report_item_error_v1(p.payload->'source');
 if err is not null then raise exception 'Carte invalide : %', err; end if;
 if p.payload->'sections' is distinct from p.payload->'source'->'sections' then
  raise exception 'Sections incoherentes';
 end if;
 note_text := 'Palmarès lu sur la page de l''événement PFL le ' || today::text || ' ; la fiche PFL peut afficher un total différent.';
 for s in select value from jsonb_array_elements(p.payload->'sections') order by (value->>'position')::integer loop
  extra_card := jsonb_build_object('revision', today::text, 'official_release', true);
  if s->'start_probable' = 'true'::jsonb then
   extra_card := extra_card || jsonb_build_object('start_at_probable', true, 'start_source', 'Heure lue dans l''en-tête de la page PFL, à confirmer');
  end if;
  insert into public.event_cards(event_id, position, name, start_at, level, source, extra, is_active)
  values (e.id, (s->>'position')::integer, s->>'name', (s->>'start_at')::timestamptz, 'official', p.source_url, extra_card, true);
  cards_n := cards_n + 1;
  insert into public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256)
  values (p.id, 'event_cards', e.id || ':' || (s->>'position'), 'insert',
          jsonb_build_object('name', s->>'name', 'start_at', s->>'start_at', 'fights', jsonb_array_length(s->'fights'), 'source_url', p.source_url),
          r.source_sha256);
  for f, k in select t.value, (t.ord - 1)::integer from jsonb_array_elements(s->'fights') with ordinality as t(value, ord) order by t.ord loop
   insert into public.fights(event_id, card_position, position, fighter_a, fighter_b)
   values (e.id, (s->>'position')::integer, k, f->>'fighter_a', f->>'fighter_b');
   fights_n := fights_n + 1;
   foreach side in array array['a', 'b'] loop
    fname := f->>('fighter_' || side);
    furl := f->>('fighter_' || side || '_url');
    frec := f->>('record_' || side);
    fnc := (f->>('nc_' || side))::integer;
    if fname = any(seen_names) then continue; end if;
    seen_names := seen_names || fname;
    select * into ex from public.fighters where name = fname for update;
    if not found then
     insert into public.fighters(name, record, nc, url, source, note, extra)
     values (fname, coalesce(frec, ''), fnc, furl, 'PFL officiel', note_text, '{}'::jsonb);
     f_new := f_new || fname;
     insert into public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256)
     values (p.id, 'fighters', fname, 'insert', jsonb_build_object('record', frec, 'url', furl), r.source_sha256);
    elsif coalesce(ex.extra->>'manual_override', '') = 'true'
          or ex.source not in ('PFL officiel', 'Fiche PFL') then
     f_kept := f_kept || jsonb_build_object('name', fname, 'reason', 'fiche_manuelle_ou_autre_source', 'record_page', frec, 'record_base', ex.record);
    elsif regexp_replace(ex.url, '^.*/', '') is distinct from regexp_replace(furl, '^.*/', '') then
     f_kept := f_kept || jsonb_build_object('name', fname, 'reason', 'adresse_differente', 'url_page', furl, 'url_base', ex.url);
    elsif frec is not null and (ex.record is distinct from frec or (fnc is not null and ex.nc is distinct from fnc)) then
     update public.fighters set record = frec, nc = coalesce(fnc, nc), note = note_text, updated_at = clock_timestamp()
      where name = fname;
     f_upd := f_upd || fname;
     insert into public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256)
     values (p.id, 'fighters', fname, 'update',
             jsonb_build_object('field', 'record', 'from', ex.record, 'to', frec, 'source_url', p.source_url), r.source_sha256);
    end if;
   end loop;
  end loop;
 end loop;
 update public.proposals set status = 'published', auto_publishable = false, updated_at = clock_timestamp() where id = p.id;
 insert into public.proposal_decisions(proposal_id, decision, decided_by, reason, evidence)
 values (p.id, 'published', 'create-card-v1', 'Carte officielle revalidee dans la transaction',
         jsonb_build_object('report_sha256', r.source_sha256, 'event_id', e.id, 'cards', cards_n, 'fights', fights_n,
                            'fighters_created', to_jsonb(f_new), 'fighters_updated', to_jsonb(f_upd), 'fighters_kept', f_kept));
 return jsonb_build_object('status', 'published', 'proposal_id', p.id, 'event_id', e.id, 'cards', cards_n, 'fights', fights_n,
   'fighters_created', to_jsonb(f_new), 'fighters_updated', to_jsonb(f_upd), 'fighters_kept', f_kept,
   'agenda_writes', true, 'journal_writes', true);
end;
$fn$;

revoke all on function public.card_report_item_error_v1(jsonb) from public, anon, authenticated;
revoke all on function public.record_card_create_report_v1(jsonb) from public, anon, authenticated;
revoke all on function public.publish_card_create_v1(uuid) from public, anon, authenticated;
grant execute on function public.card_report_item_error_v1(jsonb) to service_role;
grant execute on function public.record_card_create_report_v1(jsonb) to service_role;
grant execute on function public.publish_card_create_v1(uuid) to service_role;

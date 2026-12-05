create or replace function public.publish_ufc_card_update_v1(p_proposal_id uuid)
returns jsonb language plpgsql security definer set search_path to 'pg_catalog','public' set "TimeZone" to 'UTC' set lock_timeout to '3s'
as $fn$
declare
  v_p public.proposals%rowtype; v_r public.ingest_runs%rowtype; v_e public.events%rowtype;
  v_report jsonb; v_pl jsonb; v_snapshot jsonb; v_cards jsonb; v_sec jsonb; v_pair jsonb; v_tok jsonb; v_up jsonb;
  v_obs jsonb[] := array[]::jsonb[]; v_cur jsonb[] := array[]::jsonb[];
  v_seen_names text[] := array[]::text[]; v_new_names text[] := array[]::text[];
  v_now timestamptz; v_seen timestamptz; v_start timestamptz;
  v_n int; v_d int; v_pos int; v_next int; v_i int; v_sha text; v_dbname text;
  v_plan jsonb := '[]'::jsonb; v_item jsonb; v_before jsonb; v_after jsonb; v_existing jsonb;
  v_unconf jsonb := '[]'::jsonb; v_dropped jsonb := '[]'::jsonb;
  v_changed boolean := false; v_title text; v_place text; v_date date; v_ev jsonb := '[]'::jsonb; v_card record;
  v_unc_name constant text := 'Combat non confirmé sur la fiche officielle';
begin
  if p_proposal_id is null then return jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false); end if;
  perform 1 from public.ufc_publication_policy where policy_key = 'card_update_v1' and enabled for share;
  if not found then return jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false); end if;
  lock table public.events, public.event_cards, public.fights in share row exclusive mode;
  v_now := clock_timestamp();
  select * into strict v_p from public.proposals where id = p_proposal_id for update;
  if v_p.status = 'published' then return jsonb_build_object('status','already_published','agenda_writes',false,'journal_writes',false); end if;
  if v_p.kind <> 'card_update' or v_p.status <> 'pending' or v_p.source_kind <> 'official' or v_p.source_url !~ '^https://www[.]ufc[.]com/event/[a-zA-Z0-9-]+$' then raise exception 'Proposition non admissible'; end if;
  select * into strict v_r from public.ingest_runs where id = v_p.ingest_run_id for share;
  v_report := v_r.extra->'report'; v_pl := v_p.payload;
  if v_r.status <> 'success' or v_r.extra->>'hash_format' is distinct from 'postgres_jsonb_text_sha256' or v_p.evidence->>'report_sha256' is distinct from v_r.source_sha256 or encode(sha256(convert_to(v_report::text,'UTF8')),'hex') is distinct from v_r.source_sha256 then raise exception 'Provenance incoherente'; end if;
  if v_report->>'mode' is distinct from 'read_only' or v_report->'database_read' is distinct from 'true'::jsonb or v_report->'database_writes' is distinct from 'false'::jsonb or v_report->'fallback_writes' is distinct from 'false'::jsonb or v_report->'automatic_publication' is distinct from 'false'::jsonb or v_report->'published' is distinct from '[]'::jsonb then raise exception 'Rapport non admissible'; end if;
  v_seen := (v_report->>'cards_generated_at')::timestamptz;
  if v_seen is null or v_seen < v_now - interval '24 hours' or v_seen > v_now + interval '5 minutes' or v_p.expires_at is null or v_p.expires_at <= v_now or v_p.expires_at > v_seen + interval '24 hours' then raise exception 'Proposition expiree ou horodatage invalide'; end if;
  if not exists (select 1 from jsonb_array_elements(v_report->'entries') x where x.value = v_pl) or v_pl->>'type' is distinct from 'card_update_proposal' or v_pl->>'source_url' is distinct from v_p.source_url or v_pl->>'existing_id' is distinct from v_p.event_id or v_pl->'ready_to_publish' is distinct from 'false'::jsonb or v_pl->'auto_publishable' is distinct from 'false'::jsonb or v_pl->'requires_review' is distinct from 'true'::jsonb then raise exception 'Contenu non justifie par le rapport'; end if;
  select count(*) into v_n from public.events where url = v_p.source_url or official_card_url = v_p.source_url;
  if v_n <> 1 then raise exception 'Rapprochement ambigu'; end if;
  select * into strict v_e from public.events where id = v_p.event_id;
  if v_e.org <> 'UFC' or (v_e.url is distinct from v_p.source_url and v_e.official_card_url is distinct from v_p.source_url) or v_e.event_date < (v_now at time zone 'UTC')::date then raise exception 'Soiree non admissible'; end if;
  select coalesce(jsonb_agg(c.extra || jsonb_build_object('position', c.position, 'name', c.name, 'start', c.start_at, 'level', c.level, 'source', c.source, 'fights', (select coalesce(jsonb_agg(jsonb_build_array(f.fighter_a, f.fighter_b) order by f.position), '[]'::jsonb) from public.fights f where f.event_id = c.event_id and f.card_position = c.position)) order by c.position), '[]'::jsonb) into v_cards from public.event_cards c where c.event_id = v_e.id;
  v_snapshot := to_jsonb(v_e) || jsonb_build_object('date', v_e.event_date, 'officialCardUrl', v_e.official_card_url, 'cards', v_cards);
  v_sha := encode(sha256(convert_to(public.ufc_canonical_json_v1(v_snapshot),'UTF8')),'hex');
  if v_sha is distinct from v_pl->>'existing_sha256' then raise exception 'La soiree a change depuis le rapport'; end if;
  if jsonb_typeof(v_pl->'sections') is distinct from 'array' or jsonb_array_length(v_pl->'sections') not between 1 and 3 then raise exception 'Sections invalides'; end if;
  for v_sec in select value from jsonb_array_elements(v_pl->'sections') loop
    v_dbname := case v_sec->>'name' when 'Main Card' then 'Carte principale' when 'Prelims' then 'Preliminaries' when 'Early Prelims' then 'Early Preliminaries' else null end;
    if v_dbname is null or v_dbname = any(v_seen_names) or jsonb_typeof(v_sec->'fights') is distinct from 'array' or jsonb_array_length(v_sec->'fights') > 100 then raise exception 'Section invalide'; end if;
    v_seen_names := array_append(v_seen_names, v_dbname);
    v_start := null;
    if v_sec->>'start_at' is not null then v_start := (v_sec->>'start_at')::timestamptz; end if;
    for v_pair in select value from jsonb_array_elements(v_sec->'fights') loop
      v_tok := public.ufc_pair_token_v1(v_pair);
      if v_tok = any(v_obs) then raise exception 'Doublon observe'; end if;
      v_obs := array_append(v_obs, v_tok);
    end loop;
    select count(*), min(position) into v_n, v_pos from public.event_cards where event_id = v_e.id and level = 'official' and is_active and name = v_dbname;
    if v_n > 1 then raise exception 'Rubrique ambigue'; end if;
    v_plan := v_plan || jsonb_build_array(jsonb_build_object('pos', v_pos, 'create', v_n = 0, 'name', v_dbname, 'start', v_start, 'fights', v_sec->'fights', 'kind', 'section'));
  end loop;
  if cardinality(v_obs) < 1 then raise exception 'Aucun combat observe'; end if;
  select count(*), count(distinct public.ufc_norm_name_v1(n.name)) into v_n, v_d from jsonb_array_elements(v_pl->'sections') s cross join lateral jsonb_array_elements(s.value->'fights') x cross join lateral jsonb_array_elements_text(x.value) n(name);
  if v_n <> v_d then raise exception 'Combattant annonce plusieurs fois'; end if;
  select coalesce(jsonb_agg(jsonb_build_array(f.fighter_a, f.fighter_b) order by c.position, f.position), '[]'::jsonb) into v_existing from public.fights f join public.event_cards c on c.event_id = f.event_id and c.position = f.card_position where f.event_id = v_e.id and c.level in ('official','confirmed');
  for v_pair in select value from jsonb_array_elements(v_existing) loop
    v_tok := public.ufc_pair_token_v1(v_pair);
    if not (v_tok = any(v_cur)) then v_cur := array_append(v_cur, v_tok); end if;
  end loop;
  foreach v_tok in array v_obs loop
    if not (v_tok = any(v_cur)) then v_new_names := v_new_names || public.ufc_norm_name_v1(v_tok->>0) || public.ufc_norm_name_v1(v_tok->>1); end if;
  end loop;
  for v_pair in select value from jsonb_array_elements(v_existing) loop
    v_tok := public.ufc_pair_token_v1(v_pair);
    continue when v_tok = any(v_obs);
    if public.ufc_norm_name_v1(v_pair->>0) = any(v_new_names) or public.ufc_norm_name_v1(v_pair->>1) = any(v_new_names) then v_dropped := v_dropped || jsonb_build_array(v_pair);
    else v_unconf := v_unconf || jsonb_build_array(v_pair); end if;
  end loop;
  if jsonb_array_length(v_dropped) > 3 then raise exception 'Trop de remplacements'; end if;
  if cardinality(v_cur) >= 4 and (jsonb_array_length(v_dropped) + jsonb_array_length(v_unconf)) * 2 > cardinality(v_cur) then raise exception 'Divergence trop importante'; end if;
  if jsonb_array_length(v_unconf) > 0 then
    select count(*), min(position) into v_n, v_pos from public.event_cards where event_id = v_e.id and level = 'official' and name = v_unc_name;
    if v_n > 1 then raise exception 'Rubrique non confirmee ambigue'; end if;
    v_plan := v_plan || jsonb_build_array(jsonb_build_object('pos', v_pos, 'create', v_n = 0, 'name', v_unc_name, 'start', null, 'fights', v_unconf, 'kind', 'unconfirmed'));
  end if;
  select coalesce(max(position), -1) + 1 into v_next from public.event_cards where event_id = v_e.id;
  for v_i in 0 .. jsonb_array_length(v_plan) - 1 loop
    if (v_plan->v_i->>'create')::boolean then
      v_plan := jsonb_set(v_plan, array[v_i::text, 'pos'], to_jsonb(v_next));
      v_next := v_next + 1;
    end if;
  end loop;
  select coalesce(jsonb_object_agg(c.position::text, coalesce((select jsonb_agg(jsonb_build_array(f.fighter_a, f.fighter_b) order by f.position) from public.fights f where f.event_id = c.event_id and f.card_position = c.position), '[]'::jsonb)), '{}'::jsonb) into v_before from public.event_cards c where c.event_id = v_e.id and c.level in ('official','confirmed');
  v_after := '{}'::jsonb;
  for v_item in select value from jsonb_array_elements(v_plan) loop
    if (v_item->>'create')::boolean then v_changed := true;
    else
      v_after := v_after || jsonb_build_object(v_item->>'pos', v_item->'fights');
      if v_item->>'start' is not null and exists (select 1 from public.event_cards where event_id = v_e.id and position = (v_item->>'pos')::int and start_at is distinct from (v_item->>'start')::timestamptz) then v_changed := true; end if;
    end if;
  end loop;
  for v_card in select position from public.event_cards where event_id = v_e.id and level in ('official','confirmed') loop
    if not (v_after ? v_card.position::text) then v_after := v_after || jsonb_build_object(v_card.position::text, '[]'::jsonb); end if;
  end loop;
  if v_before is distinct from v_after then v_changed := true; end if;
  v_up := v_pl->'event_updates';
  if v_up is not null and jsonb_typeof(v_up) = 'object' then
    if v_up->>'title' is not null then
      v_title := btrim(v_up->>'title');
      if length(v_title) not between 1 and 300 or v_title !~* '\mUFC\M' then raise exception 'Titre invalide'; end if;
      if v_title is distinct from v_e.title then v_ev := v_ev || jsonb_build_object('field','title','from',v_e.title,'to',v_title); end if;
    end if;
    if v_up->>'place' is not null then
      v_place := btrim(v_up->>'place');
      if length(v_place) not between 1 and 200 or v_place = 'Lieu à confirmer' then raise exception 'Lieu invalide'; end if;
      if v_place is distinct from v_e.place then v_ev := v_ev || jsonb_build_object('field','place','from',v_e.place,'to',v_place); end if;
    end if;
    if v_up->>'date' is not null then
      v_date := (v_up->>'date')::date;
      if v_date::text is distinct from v_up->>'date' or v_date < (v_now at time zone 'UTC')::date then raise exception 'Date invalide'; end if;
      if v_date is distinct from v_e.event_date then v_ev := v_ev || jsonb_build_object('field','date','from',v_e.event_date,'to',v_date); end if;
    end if;
  end if;
  if jsonb_array_length(v_ev) > 0 then v_changed := true; end if;
  if not v_changed then return jsonb_build_object('status','already_present','agenda_writes',false,'journal_writes',false); end if;
  delete from public.fights f using public.event_cards c where f.event_id = v_e.id and c.event_id = f.event_id and c.position = f.card_position and c.level in ('official','confirmed');
  for v_item in select value from jsonb_array_elements(v_plan) loop
    v_pos := (v_item->>'pos')::int;
    if (v_item->>'create')::boolean then
      insert into public.event_cards(event_id, position, name, start_at, level, source, extra) values (v_e.id, v_pos, v_item->>'name', (v_item->>'start')::timestamptz, 'official', case when v_item->>'kind' = 'unconfirmed' then 'Relevé UFC antérieur ; absent de la fiche officielle du ' || to_char(v_now,'DD/MM/YYYY') else 'Fiche officielle UFC' end, case when v_item->>'kind' = 'unconfirmed' then jsonb_build_object('allocation','unconfirmed','source_url',v_p.source_url,'checked_on',to_char(v_now,'YYYY-MM-DD')) else '{}'::jsonb end);
    elsif v_item->>'kind' = 'unconfirmed' then
      update public.event_cards set extra = extra || jsonb_build_object('allocation','unconfirmed','source_url',v_p.source_url,'checked_on',to_char(v_now,'YYYY-MM-DD')) where event_id = v_e.id and position = v_pos;
    elsif v_item->>'start' is not null then
      update public.event_cards set start_at = (v_item->>'start')::timestamptz where event_id = v_e.id and position = v_pos;
    end if;
    insert into public.fights(event_id, card_position, position, fighter_a, fighter_b) select v_e.id, v_pos, (t.ord - 1)::int, t.pair->>0, t.pair->>1 from jsonb_array_elements(v_item->'fights') with ordinality t(pair, ord);
    insert into public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256) values (v_p.id, 'fights', jsonb_build_object('event_id', v_e.id, 'card_position', v_pos)::text, case when (v_item->>'create')::boolean then 'insert' else 'update' end, jsonb_build_object('card', v_item->>'name', 'previous', coalesce(v_before->(v_pos::text), '[]'::jsonb), 'current', v_item->'fights', 'start_at', v_item->>'start', 'source_url', v_p.source_url), v_r.source_sha256);
  end loop;
  if jsonb_array_length(v_dropped) > 0 then
    insert into public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256) values (v_p.id, 'fights', v_e.id, 'update', jsonb_build_object('removed', v_dropped, 'reason', 'remplace par un combat officiel', 'source_url', v_p.source_url), v_r.source_sha256);
  end if;
  for v_item in select value from jsonb_array_elements(v_ev) loop
    if v_item->>'field' = 'title' then update public.events set title = v_item->>'to' where id = v_e.id;
    elsif v_item->>'field' = 'place' then update public.events set place = v_item->>'to' where id = v_e.id;
    else update public.events set event_date = (v_item->>'to')::date where id = v_e.id; end if;
    insert into public.publication_log(proposal_id, target_table, target_key, operation, payload, source_sha256) values (v_p.id, 'events', v_e.id, 'update', jsonb_build_object('field', v_item->>'field', 'from', v_item->>'from', 'to', v_item->>'to', 'source_url', v_p.source_url), v_r.source_sha256);
  end loop;
  update public.events set updated_at = clock_timestamp() where id = v_e.id;
  update public.proposals set status = 'published', auto_publishable = false, updated_at = clock_timestamp() where id = v_p.id;
  insert into public.proposal_decisions(proposal_id, decision, decided_by, reason, evidence) values (v_p.id, 'published', 'ufc-card-update-v1', 'Mise a jour officielle de carte revalidee dans la transaction', jsonb_build_object('report_sha256', v_r.source_sha256, 'dropped', v_dropped, 'unconfirmed', v_unconf, 'event_updates', v_ev));
  return jsonb_build_object('status','published','proposal_id',v_p.id,'event_id',v_e.id,'replaced',v_dropped,'unconfirmed',v_unconf,'event_updates',v_ev,'agenda_writes',true,'journal_writes',true);
end;
$fn$;

revoke all on function public.publish_ufc_card_update_v1(uuid) from public, anon, authenticated;
grant execute on function public.publish_ufc_card_update_v1(uuid) to service_role;

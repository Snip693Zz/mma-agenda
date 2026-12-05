create table if not exists public.pfl_card_refresh_policy (
  policy_key text primary key check (policy_key = 'card_refresh_v1'),
  enabled boolean not null default false,
  updated_at timestamptz not null default now()
);
alter table public.pfl_card_refresh_policy enable row level security;
insert into public.pfl_card_refresh_policy(policy_key, enabled)
values ('card_refresh_v1', false) on conflict do nothing;

create or replace function public.publish_pfl_card_refresh_v1(p_proposal_id uuid)
returns jsonb
language plpgsql
security definer
set search_path to 'pg_catalog', 'public'
set "TimeZone" to 'UTC'
set lock_timeout to '3s'
as $fn$
declare
  v_p public.proposals%rowtype; v_e public.events%rowtype;
  v_pl jsonb; v_act jsonb; v_f jsonb; v_pair jsonb;
  v_pos int; v_next int; v_sha text; v_n int;
  v_changed int := 0; v_total int; v_done jsonb := '[]'::jsonb;
begin
  if p_proposal_id is null then
    return jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false);
  end if;
  perform 1 from public.pfl_card_refresh_policy where policy_key='card_refresh_v1' and enabled for share;
  if not found then
    return jsonb_build_object('status','disabled','agenda_writes',false,'journal_writes',false);
  end if;
  lock table public.events, public.event_cards, public.fights in share row exclusive mode;

  select * into strict v_p from public.proposals where id = p_proposal_id for update;
  if v_p.status = 'published' then
    return jsonb_build_object('status','already_published','agenda_writes',false,'journal_writes',false);
  end if;
  if v_p.kind <> 'update_event' or v_p.status <> 'pending' or v_p.source_kind <> 'official'
     or v_p.source_url !~ '^https://pflmma[.]com/news/[a-z0-9-]+$' then
    raise exception 'Proposition non admissible';
  end if;
  v_sha := v_p.evidence->>'source_sha256';
  if v_sha is null or v_sha !~ '^[0-9a-f]{64}$' then raise exception 'Preuve de source absente'; end if;

  select * into strict v_e from public.events where id = v_p.event_id;
  if v_e.org <> 'PFL' or v_e.event_date < (clock_timestamp() at time zone 'UTC')::date then
    raise exception 'Soiree non admissible';
  end if;

  v_pl := v_p.payload;
  if v_pl->>'status' is distinct from 'apply' or jsonb_typeof(v_pl->'actions') is distinct from 'array'
     or jsonb_array_length(v_pl->'actions') not between 1 and 4 then
    raise exception 'Plan invalide';
  end if;
  v_total := (v_pl->>'fights_total')::int;
  v_changed := (v_pl->>'fights_changed')::int;
  if v_total < 1 or v_changed::numeric / v_total > 0.5 then raise exception 'Changement trop important'; end if;

  for v_act in select value from jsonb_array_elements(v_pl->'actions') loop
    v_pos := (v_act->>'position')::int;
    perform 1 from public.event_cards where event_id = v_e.id and position = v_pos and is_active;
    if not found then raise exception 'Carte active introuvable'; end if;

    for v_pair in select value from jsonb_array_elements(v_act->'remove') loop
      select count(*) into v_n from public.fights
       where event_id = v_e.id and card_position = v_pos
         and lower(btrim(fighter_a)) in (lower(btrim(v_pair->>0)), lower(btrim(v_pair->>1)))
         and lower(btrim(fighter_b)) in (lower(btrim(v_pair->>0)), lower(btrim(v_pair->>1)));
      if v_n <> 1 then raise exception 'Combat a retirer introuvable ou ambigu'; end if;
      insert into public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256)
      select v_p.id,'fights',jsonb_build_object('event_id',v_e.id,'card_position',v_pos,'position',f.position)::text,
             'update', jsonb_build_object('removed',true,'previous',jsonb_build_array(f.fighter_a,f.fighter_b)), v_sha
        from public.fights f
       where f.event_id = v_e.id and f.card_position = v_pos
         and lower(btrim(f.fighter_a)) in (lower(btrim(v_pair->>0)), lower(btrim(v_pair->>1)))
         and lower(btrim(f.fighter_b)) in (lower(btrim(v_pair->>0)), lower(btrim(v_pair->>1)));
      delete from public.fights
       where event_id = v_e.id and card_position = v_pos
         and lower(btrim(fighter_a)) in (lower(btrim(v_pair->>0)), lower(btrim(v_pair->>1)))
         and lower(btrim(fighter_b)) in (lower(btrim(v_pair->>0)), lower(btrim(v_pair->>1)));
    end loop;

    select coalesce(max(position),-1)+1 into v_next from public.fights where event_id = v_e.id and card_position = v_pos;
    for v_f in select value from jsonb_array_elements(v_act->'add') loop
      select count(*) into v_n from public.fights
       where event_id = v_e.id and card_position = v_pos
         and lower(btrim(fighter_a)) in (lower(btrim(v_f->>'fighter_a')), lower(btrim(v_f->>'fighter_b')))
         and lower(btrim(fighter_b)) in (lower(btrim(v_f->>'fighter_a')), lower(btrim(v_f->>'fighter_b')));
      if v_n > 0 then raise exception 'Combat deja present'; end if;
      insert into public.fights(event_id,card_position,position,fighter_a,fighter_b)
      values (v_e.id, v_pos, v_next, btrim(v_f->>'fighter_a'), btrim(v_f->>'fighter_b'));
      insert into public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256)
      values (v_p.id,'fights',jsonb_build_object('event_id',v_e.id,'card_position',v_pos,'position',v_next)::text,
              'insert', jsonb_build_object('fighters',jsonb_build_array(v_f->>'fighter_a',v_f->>'fighter_b'),'source_url',v_p.source_url), v_sha);
      v_next := v_next + 1;
    end loop;

    if (v_act->>'time_changed')::boolean then
      insert into public.publication_log(proposal_id,target_table,target_key,operation,payload,source_sha256)
      select v_p.id,'event_cards',jsonb_build_object('event_id',v_e.id,'position',v_pos)::text,'update',
             jsonb_build_object('previous_start_at',c.start_at,'start_at',v_act->>'start_at'), v_sha
        from public.event_cards c where c.event_id = v_e.id and c.position = v_pos;
      update public.event_cards set start_at = (v_act->>'start_at')::timestamptz
       where event_id = v_e.id and position = v_pos;
    end if;
    v_done := v_done || jsonb_build_array(v_pos);
  end loop;

  update public.events set updated_at = clock_timestamp() where id = v_e.id;
  update public.proposals set status='published', auto_publishable=false, updated_at=clock_timestamp() where id = v_p.id;
  insert into public.proposal_decisions(proposal_id,decision,decided_by,reason,evidence)
  values (v_p.id,'published','pfl-publisher-v1','Mise a jour officielle revalidee dans la transaction',
          jsonb_build_object('source_sha256', v_sha));
  return jsonb_build_object('status','published','proposal_id',v_p.id,'event_id',v_e.id,
                            'cards_updated',v_done,'agenda_writes',true,'journal_writes',true);
end;
$fn$;

revoke all on function public.publish_pfl_card_refresh_v1(uuid) from public, anon, authenticated;
grant execute on function public.publish_pfl_card_refresh_v1(uuid) to service_role;

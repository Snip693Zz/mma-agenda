-- UFC card_update_v1 : remplacement de combats, repartition par section, combats non confirmes, mises a jour officielles de titre/lieu/date.
-- Desactive par defaut (ufc_publication_policy.card_update_v1.enabled = false). Teste dans une transaction annulee.

alter table public.proposals drop constraint if exists proposals_kind_check;
alter table public.proposals add constraint proposals_kind_check check (kind = any (array['create_event','add_fight','update_event','review_discrepancy','watch_only','card_update']::text[]));
alter table public.ufc_publication_policy drop constraint if exists ufc_publication_policy_policy_key_check;
alter table public.ufc_publication_policy add constraint ufc_publication_policy_policy_key_check check (policy_key = any (array['add_fights_v1','update_event_v1','create_event_v1','card_update_v1']::text[]));
insert into public.ufc_publication_policy(policy_key, enabled) values ('card_update_v1', false) on conflict do nothing;

-- Isolation des erreurs : une erreur dans le rapport ne bloque plus les autres fiches.
do $p$
declare r record; d text; n text; x text;
begin
  for r in select p.oid, p.proname from pg_proc p where p.pronamespace = 'public'::regnamespace and p.proname in ('publish_ufc_add_fights_v1','publish_ufc_create_event_v1','publish_ufc_update_event_v1','simulate_ufc_add_fights_v1') loop
    d := pg_get_functiondef(r.oid);
    n := replace(replace(d, $a$ OR v_report->'errors' IS DISTINCT FROM '[]'::jsonb$a$, ''), $a$ OR report->'errors' IS DISTINCT FROM '[]'::jsonb$a$, '');
    if n = d then raise exception 'Patch sans effet: %', r.proname; end if;
    execute n;
  end loop;
  d := pg_get_functiondef('public.record_ufc_report_v1(jsonb)'::regprocedure);
  n := d;
  x := replace(n, $a$'update_event_proposal')$a$, $b$'update_event_proposal', 'card_update_proposal')$b$);
  if x = n then raise exception 'Patch record 1'; end if; n := x;
  x := replace(n, $a$WHEN 'update_event_proposal' THEN 'update_event'$a$, $b$WHEN 'update_event_proposal' THEN 'update_event' WHEN 'card_update_proposal' THEN 'card_update'$b$);
  if x = n then raise exception 'Patch record 2'; end if; n := x;
  x := replace(n, $a$IN ('blocked', 'review_discrepancy') OR v_error_count > 0 THEN 'blocked'$a$, $b$IN ('blocked', 'review_discrepancy') THEN 'blocked'$b$);
  if x = n then raise exception 'Patch record 3'; end if; n := x;
  x := replace(n, $a$status = CASE WHEN v_error_count > 0 OR v_blocked THEN 'failed' ELSE 'success' END$a$, $b$status = 'success'$b$);
  if x = n then raise exception 'Patch record 4'; end if; n := x;
  execute n;
end
$p$;

create or replace function public.ufc_norm_name_v1(p text) returns text language sql immutable set search_path to 'pg_catalog','public' as $$ select lower(normalize(regexp_replace(btrim(p), '[[:space:]]+', ' ', 'g'), NFC)) $$;

-- La fonction publish_ufc_card_update_v1 est ajoutee dans le commit suivant de cette PR.

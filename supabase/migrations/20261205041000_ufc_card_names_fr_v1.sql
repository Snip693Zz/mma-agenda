-- Noms de cartes UFC en francais (convention du projet) ; les anciens noms anglais sont reconnus puis renommes.
-- Teste dans une transaction annulee : une carte 'Preliminaries' existante est reutilisee et renommee 'Préliminaires'.
do $p$
declare d text; n text; x text;
begin
  d := pg_get_functiondef('public.publish_ufc_card_update_v1(uuid)'::regprocedure);
  n := d;
  x := replace(n, $a$when 'Prelims' then 'Preliminaries' when 'Early Prelims' then 'Early Preliminaries'$a$, $b$when 'Prelims' then 'Préliminaires' when 'Early Prelims' then 'Premiers préliminaires'$b$);
  if x = n then raise exception 'Patch noms 1'; end if; n := x;
  x := replace(n, $a$and is_active and name = v_dbname;$a$, $b$and is_active and name = any(case v_dbname when 'Préliminaires' then array['Préliminaires','Preliminaries'] when 'Premiers préliminaires' then array['Premiers préliminaires','Early Preliminaries'] else array[v_dbname] end);$b$);
  if x = n then raise exception 'Patch noms 2'; end if; n := x;
  x := replace(n, $a$insert into public.fights(event_id, card_position, position, fighter_a, fighter_b) select$a$, $b$update public.event_cards set name = v_item->>'name' where event_id = v_e.id and position = v_pos and v_item->>'kind' = 'section' and name is distinct from v_item->>'name';
    insert into public.fights(event_id, card_position, position, fighter_a, fighter_b) select$b$);
  if x = n then raise exception 'Patch noms 3'; end if; n := x;
  execute n;
end
$p$;

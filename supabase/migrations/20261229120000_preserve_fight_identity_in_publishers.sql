-- PR2: fail closed when an official publisher cannot prove fight identity.
-- Existing fights must never be deleted/recreated or matched by fighter names alone.
-- This migration changes SQL definitions only; it performs no business-data writes.

DO $fight_identity_guards$
DECLARE
  v_oid regprocedure;
  v_definition text;
  v_anchor text;
  v_replacement text;
  v_count integer;
BEGIN
  -- UFC card refresh currently rebuilds every official/confirmed fight row.
  -- Until provider fight IDs are collected and linked to existing public fights,
  -- refuse the entire card update whenever an existing fight would be replaced.
  v_oid := pg_catalog.to_regprocedure('public.publish_ufc_card_update_v1(uuid)');
  IF v_oid IS NULL THEN
    RAISE EXCEPTION 'Required publisher function missing: public.publish_ufc_card_update_v1(uuid)';
  END IF;
  IF v_oid IS NOT NULL THEN
    v_definition := pg_catalog.pg_get_functiondef(v_oid);
    IF pg_catalog.strpos(v_definition, 'stable_fight_identity_unavailable') = 0 THEN
      v_anchor := '  delete from public.fights f using public.event_cards c where f.event_id = v_e.id and c.event_id = f.event_id and c.position = f.card_position and c.level in (''official'',''confirmed'');';
      v_count := (pg_catalog.length(v_definition) - pg_catalog.length(pg_catalog.replace(v_definition, v_anchor, ''))) / pg_catalog.length(v_anchor);
      IF v_count <> 1 THEN
        RAISE EXCEPTION 'UFC card publisher patch anchor missing or ambiguous';
      END IF;
      v_replacement :=
        '  if exists (select 1 from public.fights f join public.event_cards c on c.event_id = f.event_id and c.position = f.card_position where f.event_id = v_e.id and c.level in (''official'',''confirmed'')) then' || E'\n' ||
        '    return jsonb_build_object(''status'',''review_required'',''reason'',''stable_fight_identity_unavailable'',''agenda_writes'',false,''journal_writes'',false);' || E'\n' ||
        '  end if;' || E'\n' || v_anchor;
      EXECUTE pg_catalog.replace(v_definition, v_anchor, v_replacement);
    END IF;
  END IF;

  -- PFL position reconciliation may still preview a report. An apply request is
  -- refused before locks if the event already has fights, then checked again
  -- after the publication locks to close the concurrent-insert race.
  v_oid := pg_catalog.to_regprocedure('public.publish_pfl_position_reconciliation_v1(uuid,text,boolean)');
  IF v_oid IS NULL THEN
    RAISE EXCEPTION 'Required publisher function missing: public.publish_pfl_position_reconciliation_v1(uuid,text,boolean)';
  END IF;
  IF v_oid IS NOT NULL THEN
    v_definition := pg_catalog.pg_get_functiondef(v_oid);
    IF pg_catalog.strpos(v_definition, 'stable_fight_identity_unavailable') = 0 THEN
      v_anchor := '  IF p_apply AND NOT v_policy.enabled THEN' || E'\n' ||
        '    RETURN jsonb_build_object(''status'', ''disabled'', ''reason'', ''publication_policy_disabled'',' || E'\n' ||
        '                              ''agenda_writes'', false, ''journal_writes'', false);' || E'\n' ||
        '  END IF;' || E'\n\n' ||
        '  -- Même ordre de verrouillage que les publieurs déjà présents. Aucun accès réseau sous verrou.';
      v_count := (pg_catalog.length(v_definition) - pg_catalog.length(pg_catalog.replace(v_definition, v_anchor, ''))) / pg_catalog.length(v_anchor);
      IF v_count <> 1 THEN
        RAISE EXCEPTION 'PFL position publisher early-guard patch anchor missing or ambiguous';
      END IF;
      v_replacement :=
        '  IF p_apply AND NOT v_policy.enabled THEN' || E'\n' ||
        '    RETURN jsonb_build_object(''status'', ''disabled'', ''reason'', ''publication_policy_disabled'',' || E'\n' ||
        '                              ''agenda_writes'', false, ''journal_writes'', false);' || E'\n' ||
        '  END IF;' || E'\n' ||
        '  IF p_apply AND EXISTS (SELECT 1 FROM public.fights WHERE event_id = p_event_id) THEN' || E'\n' ||
        '    RETURN jsonb_build_object(''status'', ''review_required'', ''reason'', ''stable_fight_identity_unavailable'',' || E'\n' ||
        '                              ''agenda_writes'', false, ''journal_writes'', false);' || E'\n' ||
        '  END IF;' || E'\n\n' ||
        '  -- Même ordre de verrouillage que les publieurs déjà présents. Aucun accès réseau sous verrou.';
      v_definition := pg_catalog.replace(v_definition, v_anchor, v_replacement);
      v_anchor := '  IF v_event.event_date < (v_now AT TIME ZONE ''UTC'')::date THEN' || E'\n' ||
        '    RETURN jsonb_build_object(''status'', ''review_required'', ''reason'', ''event_already_passed'',' || E'\n' ||
        '                              ''agenda_writes'', false);' || E'\n' ||
        '  END IF;' || E'\n\n' ||
        '  IF p_apply THEN' || E'\n' ||
        '    SELECT * INTO v_run FROM public.ingest_runs WHERE id = p_run_id FOR SHARE;';
      v_count := (pg_catalog.length(v_definition) - pg_catalog.length(pg_catalog.replace(v_definition, v_anchor, ''))) / pg_catalog.length(v_anchor);
      IF v_count <> 1 THEN
        RAISE EXCEPTION 'PFL position publisher locked-guard patch anchor missing or ambiguous';
      END IF;
      v_replacement :=
        '  IF v_event.event_date < (v_now AT TIME ZONE ''UTC'')::date THEN' || E'\n' ||
        '    RETURN jsonb_build_object(''status'', ''review_required'', ''reason'', ''event_already_passed'',' || E'\n' ||
        '                              ''agenda_writes'', false);' || E'\n' ||
        '  END IF;' || E'\n' ||
        '  IF p_apply AND EXISTS (SELECT 1 FROM public.fights WHERE event_id = p_event_id) THEN' || E'\n' ||
        '    RETURN jsonb_build_object(''status'', ''review_required'', ''reason'', ''stable_fight_identity_unavailable'',' || E'\n' ||
        '                              ''agenda_writes'', false, ''journal_writes'', false);' || E'\n' ||
        '  END IF;' || E'\n\n' ||
        '  IF p_apply THEN' || E'\n' ||
        '    SELECT * INTO v_run FROM public.ingest_runs WHERE id = p_run_id FOR SHARE;';
      EXECUTE pg_catalog.replace(v_definition, v_anchor, v_replacement);
    END IF;
  END IF;

  -- The legacy PFL card-refresh RPC removes fights by fighter-pair matching.
  -- Add-only actions remain possible; any action that removes an existing fight
  -- is refused until the source exposes a stable fight ID.
  v_oid := pg_catalog.to_regprocedure('public.publish_pfl_card_refresh_v1(uuid)');
  IF v_oid IS NULL THEN
    RAISE EXCEPTION 'Required publisher function missing: public.publish_pfl_card_refresh_v1(uuid)';
  END IF;
  IF v_oid IS NOT NULL THEN
    v_definition := pg_catalog.pg_get_functiondef(v_oid);
    IF pg_catalog.strpos(v_definition, 'stable_fight_identity_unavailable') = 0 THEN
      v_anchor := '  for v_act in select value from jsonb_array_elements(v_pl->''actions'') loop';
      v_count := (pg_catalog.length(v_definition) - pg_catalog.length(pg_catalog.replace(v_definition, v_anchor, ''))) / pg_catalog.length(v_anchor);
      IF v_count <> 1 THEN
        RAISE EXCEPTION 'Legacy PFL card-refresh patch anchor missing or ambiguous';
      END IF;
      v_replacement :=
        '  if exists (' || E'\n' ||
        '    select 1 from jsonb_array_elements(v_pl->''actions'') action(value)' || E'\n' ||
        '    where jsonb_typeof(action.value->''remove'') = ''array''' || E'\n' ||
        '      and jsonb_array_length(action.value->''remove'') > 0' || E'\n' ||
        '  ) then' || E'\n' ||
        '    return jsonb_build_object(''status'',''review_required'',''reason'',''stable_fight_identity_unavailable'',''agenda_writes'',false,''journal_writes'',false);' || E'\n' ||
        '  end if;' || E'\n' || v_anchor;
      EXECUTE pg_catalog.replace(v_definition, v_anchor, v_replacement);
    END IF;
  END IF;
END
$fight_identity_guards$;

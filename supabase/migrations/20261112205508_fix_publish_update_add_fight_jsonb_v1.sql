CREATE OR REPLACE FUNCTION public.publish_update_add_fight_v1(p_proposal_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
DECLARE
  v_proposal public.proposals%ROWTYPE;
  v_event public.events%ROWTYPE;
  v_payload jsonb;
  v_evidence jsonb;
  v_inserted int := 0;
BEGIN
  SELECT * INTO v_proposal FROM public.proposals WHERE id = p_proposal_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Proposition introuvable';
  END IF;

  v_payload := v_proposal.payload::jsonb;
  v_evidence := COALESCE(v_proposal.evidence, '{}'::jsonb)::jsonb;

  IF v_proposal.kind <> 'add_fight' OR v_proposal.status <> 'pending' OR v_proposal.auto_publishable IS NOT TRUE THEN
    UPDATE public.proposals SET status = 'blocked', reason = 'Publication non autorisée', updated_at = now()
    WHERE id = p_proposal_id;
    RETURN jsonb_build_object('status', 'blocked', 'proposal_id', p_proposal_id);
  END IF;

  SELECT * INTO v_event FROM public.events WHERE id = v_proposal.event_id;
  IF NOT FOUND THEN
    UPDATE public.proposals SET status = 'blocked', reason = 'Événement introuvable', updated_at = now()
    WHERE id = p_proposal_id;
    RETURN jsonb_build_object('status', 'blocked', 'proposal_id', p_proposal_id);
  END IF;

  IF v_payload->>'card_position' IS NULL OR v_payload->>'position' IS NULL THEN
    UPDATE public.proposals SET status = 'blocked', reason = 'Position de carte manquante', updated_at = now()
    WHERE id = p_proposal_id;
    RETURN jsonb_build_object('status', 'blocked', 'proposal_id', p_proposal_id);
  END IF;

  INSERT INTO public.fights (event_id, card_position, position, fighter_a, fighter_b)
  VALUES (
    v_proposal.event_id,
    (v_payload->>'card_position')::int,
    (v_payload->>'position')::int,
    v_payload->>'fighter_a',
    v_payload->>'fighter_b'
  )
  ON CONFLICT (event_id, card_position, position) DO NOTHING;

  GET DIAGNOSTICS v_inserted = ROW_COUNT;

  IF v_inserted = 0 THEN
    UPDATE public.proposals SET status = 'blocked', reason = 'Doublon détecté', updated_at = now()
    WHERE id = p_proposal_id;
    RETURN jsonb_build_object('status', 'blocked', 'proposal_id', p_proposal_id, 'inserted_fights', 0);
  END IF;

  UPDATE public.proposals SET status = 'published', updated_at = now() WHERE id = p_proposal_id;

  INSERT INTO public.proposal_decisions (proposal_id, decision, decided_by, reason, evidence)
  VALUES (p_proposal_id, 'published', 'automation', 'Ajout sûr publié', jsonb_build_object('source_url', v_proposal.source_url));

  INSERT INTO public.publication_log (proposal_id, target_table, target_key, operation, payload, source_sha256)
  VALUES (
    p_proposal_id,
    'fights',
    v_proposal.event_id || ':' || (v_payload->>'card_position') || ':' || (v_payload->>'position'),
    'insert',
    v_payload,
    v_evidence->>'report_sha256'
  );

  RETURN jsonb_build_object('status', 'published', 'proposal_id', p_proposal_id, 'inserted_fights', v_inserted);
END;
$fn$;

REVOKE ALL ON FUNCTION public.publish_update_add_fight_v1(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.publish_update_add_fight_v1(uuid) TO service_role;
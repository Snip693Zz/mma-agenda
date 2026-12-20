CREATE OR REPLACE FUNCTION public.record_update_reconciliation_v1(p_report jsonb)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
DECLARE
  v_run_id uuid;
  v_proposal jsonb;
  v_proposal_id uuid;
  v_existing uuid;
  v_created int := 0;
  v_skipped int := 0;
  v_blocked int := 0;
  v_source text;
  v_sha text;
BEGIN
  IF p_report IS NULL OR jsonb_typeof(p_report) <> 'object' THEN
    RAISE EXCEPTION 'Rapport invalide';
  END IF;

  v_source := COALESCE(p_report->>'source_report', 'update_reconciliation_report');
  v_sha := COALESCE(p_report->>'source_sha256', encode(digest(p_report::text, 'sha256'), 'hex'));

  INSERT INTO public.ingest_runs (status, source_report, source_sha256, events_observed, fights_observed, errors, extra)
  VALUES (
    COALESCE(p_report->>'status', 'success'),
    v_source,
    v_sha,
    COALESCE((p_report->>'events_observed')::int, 0),
    COALESCE((p_report->>'fights_observed')::int, 0),
    COALESCE((p_report->>'errors')::int, 0),
    COALESCE(p_report->'extra', '{}'::jsonb)
  )
  RETURNING id INTO v_run_id;

  IF p_report->'proposals' IS NOT NULL AND jsonb_typeof(p_report->'proposals') = 'array' THEN
    FOR v_proposal IN SELECT * FROM jsonb_array_elements(p_report->'proposals') LOOP
      SELECT id INTO v_existing
      FROM public.proposals
      WHERE kind = v_proposal->>'kind'
        AND event_id IS NOT DISTINCT FROM (v_proposal->>'event_id')::text
        AND status = 'pending'
        AND payload->>'fighter_a' = v_proposal->'payload'->>'fighter_a'
        AND payload->>'fighter_b' = v_proposal->'payload'->>'fighter_b'
      LIMIT 1;

      IF v_existing IS NOT NULL THEN
        v_skipped := v_skipped + 1;
        CONTINUE;
      END IF;

      INSERT INTO public.proposals (
        ingest_run_id, kind, status, source_url, source_kind, event_id, payload, evidence, reason, auto_publishable
      ) VALUES (
        v_run_id,
        v_proposal->>'kind',
        COALESCE(v_proposal->>'status', 'pending'),
        v_proposal->>'source_url',
        COALESCE(v_proposal->>'source_kind', 'official'),
        (v_proposal->>'event_id')::text,
        COALESCE(v_proposal->'payload', '{}'::jsonb),
        COALESCE(v_proposal->'evidence', '{}'::jsonb),
        COALESCE(v_proposal->>'reason', ''),
        COALESCE((v_proposal->>'auto_publishable')::boolean, false)
      )
      RETURNING id INTO v_proposal_id;

      v_created := v_created + 1;

      IF v_proposal->>'kind' = 'blocked' THEN
        INSERT INTO public.proposal_decisions (proposal_id, decision, decided_by, reason, evidence)
        VALUES (v_proposal_id, 'blocked', 'automation', COALESCE(v_proposal->>'reason', 'Suppression non autorisée'), '{}'::jsonb);
        v_blocked := v_blocked + 1;
      END IF;
    END LOOP;
  END IF;

  RETURN jsonb_build_object(
    'ingest_run_id', v_run_id,
    'proposals_created', v_created,
    'proposals_skipped', v_skipped,
    'blocked', v_blocked
  );
END;
$fn$;

CREATE OR REPLACE FUNCTION public.publish_update_add_fight_v1(p_proposal_id uuid)
RETURNS jsonb
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path = pg_catalog, public
AS $fn$
DECLARE
  v_proposal public.proposals%ROWTYPE;
  v_event public.events%ROWTYPE;
  v_inserted int := 0;
BEGIN
  SELECT * INTO v_proposal FROM public.proposals WHERE id = p_proposal_id;
  IF NOT FOUND THEN
    RAISE EXCEPTION 'Proposition introuvable';
  END IF;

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

  IF v_proposal.payload->>'card_position' IS NULL OR v_proposal.payload->>'position' IS NULL THEN
    UPDATE public.proposals SET status = 'blocked', reason = 'Position de carte manquante', updated_at = now()
    WHERE id = p_proposal_id;
    RETURN jsonb_build_object('status', 'blocked', 'proposal_id', p_proposal_id);
  END IF;

  INSERT INTO public.fights (event_id, card_position, position, fighter_a, fighter_b)
  VALUES (
    v_proposal.event_id,
    (v_proposal.payload->>'card_position')::int,
    (v_proposal.payload->>'position')::int,
    v_proposal.payload->>'fighter_a',
    v_proposal.payload->>'fighter_b'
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
    v_proposal.event_id || ':' || v_proposal.payload->>'card_position' || ':' || v_proposal.payload->>'position',
    'insert',
    v_proposal.payload,
    v_proposal.evidence->>'report_sha256'
  );

  RETURN jsonb_build_object('status', 'published', 'proposal_id', p_proposal_id, 'inserted_fights', v_inserted);
END;
$fn$;

REVOKE ALL ON FUNCTION public.record_update_reconciliation_v1(jsonb) FROM PUBLIC, anon, authenticated;
REVOKE ALL ON FUNCTION public.publish_update_add_fight_v1(uuid) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_update_reconciliation_v1(jsonb) TO service_role;
GRANT EXECUTE ON FUNCTION public.publish_update_add_fight_v1(uuid) TO service_role;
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
  v_sha := COALESCE(p_report->>'source_sha256', md5(p_report::text));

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

      IF v_proposal->>'status' = 'blocked' THEN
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

REVOKE ALL ON FUNCTION public.record_update_reconciliation_v1(jsonb) FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_update_reconciliation_v1(jsonb) TO service_role;
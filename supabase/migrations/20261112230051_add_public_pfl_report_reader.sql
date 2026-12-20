CREATE OR REPLACE FUNCTION public.pfl_reconciliation_reports_v1()
RETURNS jsonb
LANGUAGE sql
SECURITY DEFINER
SET search_path TO 'pg_catalog', 'public'
AS $$
  SELECT jsonb_build_object(
    'latest', (
      SELECT jsonb_build_object(
        'id', r.id,
        'started_at', r.started_at,
        'finished_at', r.finished_at,
        'status', r.status,
        'events_observed', r.events_observed,
        'fights_observed', r.fights_observed,
        'errors', r.errors,
        'summary', r.extra->'report'->'summary'
      )
      FROM public.ingest_runs r
      WHERE r.source_report = 'pfl_reconciliation_report'
      ORDER BY r.started_at DESC
      LIMIT 1
    ),
    'history', (
      SELECT coalesce(jsonb_agg(jsonb_build_object(
        'id', h.id,
        'started_at', h.started_at,
        'finished_at', h.finished_at,
        'status', h.status,
        'events_observed', h.events_observed,
        'fights_observed', h.fights_observed,
        'errors', h.errors,
        'summary', h.extra->'report'->'summary'
      ) ORDER BY h.started_at DESC), '[]'::jsonb)
      FROM (
        SELECT id, started_at, finished_at, status, events_observed, fights_observed, errors, extra
        FROM public.ingest_runs
        WHERE source_report = 'pfl_reconciliation_report'
        ORDER BY started_at DESC
        LIMIT 10
      ) h
    )
  );
$$;

REVOKE ALL ON FUNCTION public.pfl_reconciliation_reports_v1() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.pfl_reconciliation_reports_v1() TO anon, authenticated;
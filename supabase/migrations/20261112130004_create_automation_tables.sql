CREATE TABLE IF NOT EXISTS public.ingest_runs (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  started_at timestamptz NOT NULL DEFAULT now(),
  finished_at timestamptz,
  status text NOT NULL DEFAULT 'running' CHECK (status IN ('running','success','failed')),
  source_report text NOT NULL,
  source_sha256 text NOT NULL,
  events_observed integer NOT NULL DEFAULT 0,
  fights_observed integer NOT NULL DEFAULT 0,
  errors integer NOT NULL DEFAULT 0,
  extra jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(extra) = 'object')
);

CREATE TABLE IF NOT EXISTS public.proposals (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  ingest_run_id uuid NOT NULL REFERENCES public.ingest_runs(id) ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('create_event','add_fight','update_event','review_discrepancy','watch_only')),
  status text NOT NULL DEFAULT 'pending' CHECK (status IN ('pending','auto_publishable','published','rejected','blocked')),
  source_url text NOT NULL,
  source_kind text NOT NULL CHECK (source_kind IN ('official','secondary')),
  event_id text,
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(evidence) = 'object'),
  reason text NOT NULL DEFAULT '',
  auto_publishable boolean NOT NULL DEFAULT false,
  expires_at timestamptz,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (ingest_run_id, kind, source_url, event_id)
);

CREATE TABLE IF NOT EXISTS public.proposal_decisions (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  proposal_id uuid NOT NULL REFERENCES public.proposals(id) ON DELETE CASCADE,
  decision text NOT NULL CHECK (decision IN ('accepted','rejected','blocked','published')),
  decided_by text NOT NULL,
  reason text NOT NULL DEFAULT '',
  evidence jsonb NOT NULL DEFAULT '{}'::jsonb CHECK (jsonb_typeof(evidence) = 'object'),
  created_at timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS public.publication_log (
  id uuid PRIMARY KEY DEFAULT gen_random_uuid(),
  proposal_id uuid NOT NULL REFERENCES public.proposals(id) ON DELETE CASCADE,
  published_at timestamptz NOT NULL DEFAULT now(),
  target_table text NOT NULL,
  target_key text NOT NULL,
  operation text NOT NULL CHECK (operation IN ('insert','update')),
  payload jsonb NOT NULL CHECK (jsonb_typeof(payload) = 'object'),
  source_sha256 text NOT NULL
);

CREATE INDEX IF NOT EXISTS proposals_status_idx ON public.proposals (status);
CREATE INDEX IF NOT EXISTS proposals_source_url_idx ON public.proposals (source_url);
CREATE INDEX IF NOT EXISTS proposals_event_id_idx ON public.proposals (event_id);
CREATE INDEX IF NOT EXISTS proposals_auto_publishable_idx ON public.proposals (auto_publishable, status);
CREATE INDEX IF NOT EXISTS ingest_runs_status_idx ON public.ingest_runs (status);
CREATE INDEX IF NOT EXISTS publication_log_proposal_idx ON public.publication_log (proposal_id);

ALTER TABLE public.ingest_runs ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.proposals ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.proposal_decisions ENABLE ROW LEVEL SECURITY;
ALTER TABLE public.publication_log ENABLE ROW LEVEL SECURITY;

CREATE POLICY "service role manages automation" ON public.ingest_runs FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service role manages automation" ON public.proposals FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service role manages automation" ON public.proposal_decisions FOR ALL TO service_role USING (true) WITH CHECK (true);
CREATE POLICY "service role manages automation" ON public.publication_log FOR ALL TO service_role USING (true) WITH CHECK (true);
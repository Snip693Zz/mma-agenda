SET LOCAL lock_timeout = '3s';
SET LOCAL statement_timeout = '30s';

ALTER TABLE public.proposals ADD COLUMN journal_key text;

CREATE UNIQUE INDEX proposals_legacy_unkeyed_unique
ON public.proposals (ingest_run_id, kind, source_url, event_id)
WHERE journal_key IS NULL;

CREATE UNIQUE INDEX proposals_journal_key_unique
ON public.proposals (event_id, kind, journal_key)
WHERE journal_key IS NOT NULL;

ALTER TABLE public.proposals ADD CONSTRAINT proposals_journal_key_guard
CHECK (journal_key IS NULL OR (
  journal_key ~ '^[0-9a-f]{64}$'
  AND event_id IS NOT NULL
  AND source_url ~ '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+/?$'
  AND auto_publishable = false
));

ALTER TABLE public.proposals
DROP CONSTRAINT proposals_ingest_run_id_kind_source_url_event_id_key;

DO $verify$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_index WHERE indexrelid = 'public.proposals_legacy_unkeyed_unique'::regclass AND indisunique AND indisvalid)
     OR NOT EXISTS (SELECT 1 FROM pg_index WHERE indexrelid = 'public.proposals_journal_key_unique'::regclass AND indisunique AND indisvalid) THEN
    RAISE EXCEPTION 'Proposal uniqueness verification failed';
  END IF;
  IF EXISTS (SELECT 1 FROM public.proposals WHERE journal_key IS NOT NULL) THEN
    RAISE EXCEPTION 'Unexpected keyed rows during schema-only migration';
  END IF;
END;
$verify$;
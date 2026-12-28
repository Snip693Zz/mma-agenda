\set ON_ERROR_STOP on

-- Test-only reconstruction shim for an unversioned historical precondition.
-- The production function currently supports update_event_proposal, but neither
-- migration 20261112134208 nor 20261117212142 creates that branch. Migration
-- 20261205033218 assumes it already exists before adding card_update_proposal.
-- This fixture restores only that precondition in the disposable replay DB.
-- It is NOT a Supabase migration and must never be applied to a hosted project.

DO $baseline$
DECLARE
  v_definition text;
  v_updated text;
BEGIN
  v_definition := pg_catalog.pg_get_functiondef(
    'public.record_ufc_report_v1(jsonb)'::regprocedure
  );

  IF position('update_event_proposal' IN v_definition) > 0
     OR position('card_update_proposal' IN v_definition) > 0 THEN
    RAISE EXCEPTION 'Unexpected starting function state before the historical UFC card-update migration';
  END IF;

  v_updated := replace(
    v_definition,
    $old$'create_event_proposal')$old$,
    $new$'create_event_proposal', 'update_event_proposal')$new$
  );
  IF v_updated = v_definition THEN
    RAISE EXCEPTION 'Missing expected proposal-type precondition in record_ufc_report_v1';
  END IF;

  v_definition := v_updated;
  v_updated := replace(
    v_definition,
    $old$WHEN 'add_fights_proposal' THEN 'add_fight' WHEN 'watch_only' THEN 'watch_only'$old$,
    $new$WHEN 'add_fights_proposal' THEN 'add_fight' WHEN 'update_event_proposal' THEN 'update_event' WHEN 'watch_only' THEN 'watch_only'$new$
  );
  IF v_updated = v_definition THEN
    RAISE EXCEPTION 'Missing expected update_event_proposal CASE precondition in record_ufc_report_v1';
  END IF;

  IF position($required$status = CASE WHEN v_error_count > 0 OR v_blocked THEN 'failed' ELSE 'success' END$required$ IN v_updated) = 0
     OR position($required$v_status := CASE WHEN v_type IN ('blocked', 'review_discrepancy') OR v_error_count > 0 THEN 'blocked' ELSE 'pending' END;$required$ IN v_updated) = 0
     OR position($required$v_blocked := v_blocked OR v_type = 'blocked';$required$ IN v_updated) = 0 THEN
    RAISE EXCEPTION 'The remaining historical card-update migration preconditions do not match';
  END IF;

  EXECUTE v_updated;

  v_definition := pg_catalog.pg_get_functiondef(
    'public.record_ufc_report_v1(jsonb)'::regprocedure
  );
  IF position('update_event_proposal' IN v_definition) = 0
     OR position('card_update_proposal' IN v_definition) > 0 THEN
    RAISE EXCEPTION 'Test-only historical precondition reconstruction failed';
  END IF;
END;
$baseline$;

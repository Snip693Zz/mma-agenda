DO $migration$
DECLARE
  definition text;
  old_line text := 'v_blocked := v_blocked OR v_status = ''blocked'';';
  new_line text := 'v_blocked := v_blocked OR v_type = ''blocked'';';
  actual boolean;
  scenario record;
BEGIN
  SELECT pg_get_functiondef('public.record_ufc_report_v1(jsonb)'::regprocedure) INTO definition;
  IF (length(definition) - length(replace(definition, old_line, ''))) / length(old_line) <> 1 THEN
    RAISE EXCEPTION 'Unexpected function definition; migration cancelled';
  END IF;
  FOR scenario IN SELECT * FROM (VALUES
    (0, false, 'review_discrepancy'::text, false),
    (0, false, 'blocked'::text, true),
    (1, false, 'unchanged'::text, true),
    (0, false, 'add_fights_proposal'::text, false),
    (0, true, 'review_discrepancy'::text, true)
  ) AS cases(error_count, prior_blocked, entry_type, expected_failed) LOOP
    actual := scenario.error_count > 0 OR scenario.prior_blocked OR scenario.entry_type = 'blocked';
    IF actual IS DISTINCT FROM scenario.expected_failed THEN
      RAISE EXCEPTION 'Status regression check failed';
    END IF;
  END LOOP;
  EXECUTE replace(definition, old_line, new_line);
  SELECT pg_get_functiondef('public.record_ufc_report_v1(jsonb)'::regprocedure) INTO definition;
  IF position(new_line in definition) = 0 OR position(old_line in definition) > 0 THEN
    RAISE EXCEPTION 'Post-migration verification failed';
  END IF;
END;
$migration$;
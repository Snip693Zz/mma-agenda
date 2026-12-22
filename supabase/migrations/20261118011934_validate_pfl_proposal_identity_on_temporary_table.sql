DO $test$
DECLARE
  constraint_row record;
  test_run uuid := gen_random_uuid();
  count_before bigint;
  key_forward text;
  key_reverse text;
BEGIN
  CREATE TEMP TABLE pfl_proposal_storage_test (LIKE public.proposals INCLUDING ALL) ON COMMIT DROP;
  ALTER TABLE pg_temp.pfl_proposal_storage_test ADD COLUMN journal_key text;
  FOR constraint_row IN SELECT conname FROM pg_constraint WHERE conrelid = 'pg_temp.pfl_proposal_storage_test'::regclass AND contype = 'u' LOOP
    EXECUTE format('ALTER TABLE pg_temp.pfl_proposal_storage_test DROP CONSTRAINT %I', constraint_row.conname);
  END LOOP;
  CREATE UNIQUE INDEX pfl_test_legacy_uniqueness ON pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,source_url,event_id) WHERE journal_key IS NULL;
  CREATE UNIQUE INDEX pfl_test_key_uniqueness ON pg_temp.pfl_proposal_storage_test (event_id,kind,journal_key) WHERE journal_key IS NOT NULL;
  ALTER TABLE pg_temp.pfl_proposal_storage_test ADD CONSTRAINT pfl_test_key_guard CHECK (journal_key IS NULL OR (journal_key ~ '^[0-9a-f]{64}$' AND event_id IS NOT NULL AND source_url ~ '^https://(www[.])?pflmma[.]com/event/[A-Za-z0-9-]+/?$' AND auto_publishable = false));

  INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload,evidence,auto_publishable,journal_key)
  SELECT test_run,'add_fight','pending','https://pflmma.com/event/pfl-lyon-2026','official','pfl-test-lyon',jsonb_build_object('fighter_a','Test A ' || n,'fighter_b','Test B ' || n),'{}'::jsonb,false,encode(sha256(convert_to('lyon-add-' || n,'UTF8')),'hex') FROM generate_series(1,9) n;
  INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload,evidence,auto_publishable,journal_key)
  SELECT test_run,'review_discrepancy',CASE WHEN n <= 14 THEN 'blocked' ELSE 'pending' END,'https://pflmma.com/event/pfl-returns-to-dubai','official','pfl-test-dubai',jsonb_build_object('test_case',n),'{}'::jsonb,false,encode(sha256(convert_to('dubai-review-' || n,'UTF8')),'hex') FROM generate_series(1,15) n;
  IF (SELECT count(*) FROM pg_temp.pfl_proposal_storage_test) <> 24 OR (SELECT count(*) FROM pg_temp.pfl_proposal_storage_test WHERE status='blocked') <> 14 THEN
    RAISE EXCEPTION 'Distinct additions or blocked entries lost';
  END IF;

  SELECT count(*) INTO count_before FROM pg_temp.pfl_proposal_storage_test;
  INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload,evidence,auto_publishable,journal_key)
  SELECT gen_random_uuid(),kind,status,source_url,source_kind,event_id,payload,evidence,auto_publishable,journal_key FROM pg_temp.pfl_proposal_storage_test ON CONFLICT DO NOTHING;
  IF (SELECT count(*) FROM pg_temp.pfl_proposal_storage_test) <> count_before THEN
    RAISE EXCEPTION 'Replay created duplicates';
  END IF;

  key_forward := encode(sha256(convert_to(jsonb_build_array(least('alpha','beta'),greatest('alpha','beta'))::text,'UTF8')),'hex');
  key_reverse := encode(sha256(convert_to(jsonb_build_array(least('beta','alpha'),greatest('beta','alpha'))::text,'UTF8')),'hex');
  IF key_forward <> key_reverse THEN RAISE EXCEPTION 'Pair identity is directional'; END IF;
  INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload,evidence,auto_publishable,journal_key) VALUES (test_run,'add_fight','pending','https://pflmma.com/event/test','official','pfl-test-reverse','{"fighter_a":"Alpha","fighter_b":"Beta"}','{}',false,key_forward);
  INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload,evidence,auto_publishable,journal_key) VALUES (gen_random_uuid(),'add_fight','pending','https://pflmma.com/event/test','official','pfl-test-reverse','{"fighter_a":"Beta","fighter_b":"Alpha"}','{}',false,key_reverse) ON CONFLICT DO NOTHING;
  IF (SELECT count(*) FROM pg_temp.pfl_proposal_storage_test WHERE event_id='pfl-test-reverse') <> 1 THEN RAISE EXCEPTION 'Reversed pair duplicated'; END IF;

  INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload) VALUES (test_run,'watch_only','pending','https://www.ufc.com/event/test','official','ufc-test','{}');
  BEGIN
    INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload) VALUES (test_run,'watch_only','pending','https://www.ufc.com/event/test','official','ufc-test','{}');
    RAISE EXCEPTION 'Legacy uniqueness no longer enforced';
  EXCEPTION WHEN unique_violation THEN NULL;
  END;
  BEGIN
    INSERT INTO pg_temp.pfl_proposal_storage_test (ingest_run_id,kind,status,source_url,source_kind,event_id,payload,auto_publishable,journal_key) VALUES (test_run,'add_fight','pending','https://pflmma.com/event/test','official','pfl-test-unsafe','{}',true,key_forward);
    RAISE EXCEPTION 'Journal-only protection bypassed';
  EXCEPTION WHEN check_violation THEN NULL;
  END;
  DROP TABLE pg_temp.pfl_proposal_storage_test;
END;
$test$;
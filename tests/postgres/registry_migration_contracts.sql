-- Direct contracts against the objects created by the real migrations.
-- Disposable PostgreSQL 17 only. Never run against hosted Supabase.
\set ON_ERROR_STOP on

DO $registry_acl$
DECLARE
  v_table text;
  v_view text;
  v_function regprocedure;
  v_privilege text;
  v_relation regclass;
  v_expected_tables text[] := ARRAY[
    'source_collections','source_observations','canonical_entities',
    'identity_link_decisions','source_lineages','resolution_decisions',
    'resolution_decision_observations','registry_write_requests',
    'resolver_context_snapshots'
  ];
  v_expected_views text[] := ARRAY[
    'current_identity_links','current_source_lineages',
    'current_resolution_decisions','current_resolution_decision_observations'
  ];
  v_expected_functions regprocedure[] := ARRAY[
    'public.record_source_batch_v1(jsonb)'::regprocedure,
    'public.read_source_observations_v1(jsonb)'::regprocedure,
    'public.record_identity_batch_v1(jsonb)'::regprocedure,
    'public.record_resolution_batch_v1(jsonb)'::regprocedure,
    'public.read_resolver_context_v1(jsonb)'::regprocedure,
    'public.read_identity_qualification_context_v1(jsonb)'::regprocedure,
    'public.create_resolver_context_snapshot_v1(jsonb)'::regprocedure,
    'public.read_resolver_context_snapshot_v1(jsonb)'::regprocedure
  ];
BEGIN
  IF NOT pg_catalog.has_schema_privilege('service_role','private','USAGE')
     OR pg_catalog.has_schema_privilege('anon','private','USAGE')
     OR pg_catalog.has_schema_privilege('authenticated','private','USAGE') THEN
    RAISE EXCEPTION 'private schema usage is not restricted to service_role';
  END IF;

  FOREACH v_table IN ARRAY v_expected_tables LOOP
    v_relation := pg_catalog.to_regclass('private.' || v_table);
    IF v_relation IS NULL THEN
      RAISE EXCEPTION 'missing migrated registry table private.%',v_table;
    END IF;
    IF NOT (SELECT relrowsecurity FROM pg_catalog.pg_class WHERE oid=v_relation) THEN
      RAISE EXCEPTION 'RLS is not enabled on private.%',v_table;
    END IF;
    FOREACH v_privilege IN ARRAY ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'] LOOP
      IF pg_catalog.has_table_privilege('anon',v_relation,v_privilege)
         OR pg_catalog.has_table_privilege('authenticated',v_relation,v_privilege) THEN
        RAISE EXCEPTION 'public database role has % on private.%',v_privilege,v_table;
      END IF;
      IF EXISTS (
        SELECT 1
        FROM pg_catalog.pg_class c
        CROSS JOIN LATERAL pg_catalog.aclexplode(
          COALESCE(c.relacl,pg_catalog.acldefault('r',c.relowner))
        ) acl
        WHERE c.oid=v_relation AND acl.grantee=0
          AND acl.privilege_type=v_privilege
      ) THEN
        RAISE EXCEPTION 'PUBLIC has % on private.%',v_privilege,v_table;
      END IF;
    END LOOP;
    IF NOT pg_catalog.has_table_privilege('service_role',v_relation,'SELECT') THEN
      RAISE EXCEPTION 'service_role is missing SELECT on private.%',v_table;
    END IF;
    IF v_table IN ('canonical_entities','identity_link_decisions') THEN
      IF pg_catalog.has_table_privilege('service_role',v_relation,'INSERT')
         OR NOT pg_catalog.has_table_privilege('mma_agenda_identity_writer',v_relation,'INSERT') THEN
        RAISE EXCEPTION 'identity table INSERT must be reserved to the dedicated writer role: private.%',v_table;
      END IF;
    ELSIF v_table='source_lineages' THEN
      IF pg_catalog.has_table_privilege('service_role',v_relation,'INSERT')
         OR pg_catalog.has_table_privilege('mma_agenda_identity_writer',v_relation,'INSERT') THEN
        RAISE EXCEPTION 'source_lineages must not be writable by API or identity writer roles';
      END IF;
    ELSIF NOT pg_catalog.has_table_privilege('service_role',v_relation,'INSERT') THEN
      RAISE EXCEPTION 'service_role is missing INSERT on private.%',v_table;
    END IF;
    IF pg_catalog.has_table_privilege('service_role',v_relation,'UPDATE')
       OR pg_catalog.has_table_privilege('service_role',v_relation,'TRUNCATE')
       OR pg_catalog.has_table_privilege('service_role',v_relation,'REFERENCES')
       OR pg_catalog.has_table_privilege('service_role',v_relation,'TRIGGER') THEN
      RAISE EXCEPTION 'service_role has an unexpected mutation/administrative grant on private.%',v_table;
    END IF;
    IF v_table='resolver_context_snapshots' THEN
      IF NOT pg_catalog.has_table_privilege('service_role',v_relation,'DELETE') THEN
        RAISE EXCEPTION 'service_role needs DELETE for expired snapshot cleanup';
      END IF;
    ELSIF pg_catalog.has_table_privilege('service_role',v_relation,'DELETE') THEN
      RAISE EXCEPTION 'service_role unexpectedly has DELETE on append-only table private.%',v_table;
    END IF;
  END LOOP;

  FOREACH v_view IN ARRAY v_expected_views LOOP
    v_relation := pg_catalog.to_regclass('private.' || v_view);
    IF v_relation IS NULL THEN
      RAISE EXCEPTION 'missing migrated registry view private.%',v_view;
    END IF;
    FOREACH v_privilege IN ARRAY ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE','REFERENCES','TRIGGER'] LOOP
      IF pg_catalog.has_table_privilege('anon',v_relation,v_privilege)
         OR pg_catalog.has_table_privilege('authenticated',v_relation,v_privilege) THEN
        RAISE EXCEPTION 'public database role has % on private.%',v_privilege,v_view;
      END IF;
      IF EXISTS (
        SELECT 1
        FROM pg_catalog.pg_class c
        CROSS JOIN LATERAL pg_catalog.aclexplode(
          COALESCE(c.relacl,pg_catalog.acldefault('r',c.relowner))
        ) acl
        WHERE c.oid=v_relation AND acl.grantee=0
          AND acl.privilege_type=v_privilege
      ) THEN
        RAISE EXCEPTION 'PUBLIC has % on private.%',v_privilege,v_view;
      END IF;
    END LOOP;
    IF NOT pg_catalog.has_table_privilege('service_role',v_relation,'SELECT')
       OR pg_catalog.has_table_privilege('service_role',v_relation,'INSERT')
       OR pg_catalog.has_table_privilege('service_role',v_relation,'UPDATE')
       OR pg_catalog.has_table_privilege('service_role',v_relation,'DELETE')
       OR pg_catalog.has_table_privilege('service_role',v_relation,'TRUNCATE') THEN
      RAISE EXCEPTION 'private.% view grants do not match read-only service_role contract',v_view;
    END IF;
  END LOOP;

  FOREACH v_function IN ARRAY v_expected_functions LOOP
    IF v_function = 'public.record_identity_batch_v1(jsonb)'::regprocedure THEN
      IF NOT (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid=v_function)
         OR pg_catalog.pg_get_userbyid((SELECT proowner FROM pg_catalog.pg_proc WHERE oid=v_function))
            <> 'mma_agenda_identity_writer' THEN
        RAISE EXCEPTION 'identity RPC must use the dedicated SECURITY DEFINER owner';
      END IF;
    ELSIF (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid=v_function) THEN
      RAISE EXCEPTION 'non-identity registry RPC must remain SECURITY INVOKER: %',v_function;
    END IF;
    IF NOT (SELECT proconfig @> ARRAY['search_path=""']
            FROM pg_catalog.pg_proc WHERE oid=v_function) THEN
      RAISE EXCEPTION 'registry RPC search_path must be empty: %',v_function;
    END IF;
    IF NOT pg_catalog.has_function_privilege('service_role',v_function,'EXECUTE')
       OR pg_catalog.has_function_privilege('anon',v_function,'EXECUTE')
       OR pg_catalog.has_function_privilege('authenticated',v_function,'EXECUTE') THEN
      RAISE EXCEPTION 'registry RPC execute grants are not restricted to service_role: %',v_function;
    END IF;
    IF EXISTS (
      SELECT 1
      FROM pg_catalog.pg_proc p
      CROSS JOIN LATERAL pg_catalog.aclexplode(
        COALESCE(p.proacl,pg_catalog.acldefault('f',p.proowner))
      ) acl
      WHERE p.oid=v_function AND acl.grantee=0 AND acl.privilege_type='EXECUTE'
    ) THEN
      RAISE EXCEPTION 'PUBLIC can execute registry RPC %',v_function;
    END IF;
  END LOOP;

  IF pg_catalog.has_function_privilege('service_role','private.reject_history_mutation()','EXECUTE')
     OR pg_catalog.has_function_privilege('anon','private.reject_history_mutation()','EXECUTE')
     OR pg_catalog.has_function_privilege('authenticated','private.reject_history_mutation()','EXECUTE') THEN
    RAISE EXCEPTION 'private history trigger function must not be directly executable by API roles';
  END IF;

  IF EXISTS (
    SELECT 1
    FROM (VALUES
      ('source_collections','source_collections_no_row_mutation'),
      ('source_collections','source_collections_no_truncate'),
      ('source_observations','source_observations_no_row_mutation'),
      ('source_observations','source_observations_no_truncate'),
      ('canonical_entities','canonical_entities_no_row_mutation'),
      ('canonical_entities','canonical_entities_no_truncate'),
      ('identity_link_decisions','identity_link_decisions_no_row_mutation'),
      ('identity_link_decisions','identity_link_decisions_no_truncate'),
      ('source_lineages','source_lineages_no_row_mutation'),
      ('source_lineages','source_lineages_no_truncate'),
      ('resolution_decisions','resolution_decisions_no_row_mutation'),
      ('resolution_decisions','resolution_decisions_no_truncate'),
      ('resolution_decision_observations','resolution_decision_observations_no_row_mutation'),
      ('resolution_decision_observations','resolution_decision_observations_no_truncate'),
      ('registry_write_requests','registry_write_requests_no_row_mutation'),
      ('registry_write_requests','registry_write_requests_no_truncate'),
      ('registry_write_requests','registry_write_requests_identity_writer_only'),
      ('resolver_context_snapshots','resolver_context_snapshots_no_update')
    ) expected(table_name,trigger_name)
    WHERE NOT EXISTS (
      SELECT 1 FROM pg_catalog.pg_trigger t
      WHERE t.tgrelid=pg_catalog.to_regclass('private.'||expected.table_name)
        AND t.tgname=expected.trigger_name AND t.tgenabled<>'D'
    )
  ) THEN
    RAISE EXCEPTION 'one or more registry immutability triggers are missing or disabled';
  END IF;
END
$registry_acl$;

SET ROLE service_role;
DO $snapshot_contract$
DECLARE
  v_collection constant uuid := '70000000-0000-0000-0000-000000000001';
  v_created jsonb;
  v_snapshot uuid;
  v_expired uuid;
  v_failed boolean;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM private.source_collections WHERE collection_id=v_collection) THEN
    RAISE EXCEPTION 'snapshot contract fixture collection is missing';
  END IF;

  v_created := public.create_resolver_context_snapshot_v1(
    pg_catalog.jsonb_build_object('collection_id',v_collection,'ttl_seconds',1)
  );
  v_expired := (v_created->>'snapshot_id')::uuid;
  IF (v_created->>'total_observations')::integer <> 2 THEN
    RAISE EXCEPTION 'snapshot contract fixture should contain two observations';
  END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
      'snapshot_id',v_expired,'collection_id','70000000-0000-0000-0000-000000000099'
    ));
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'snapshot was readable with the wrong collection id'; END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
      'snapshot_id',v_expired,'collection_id',v_collection,'limit',501,'offset',0
    ));
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'snapshot accepted an oversized page limit'; END IF;

  v_failed := false;
  BEGIN
    PERFORM public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
      'snapshot_id',v_expired,'collection_id',v_collection,'limit',1,'offset',3
    ));
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'snapshot accepted an offset beyond its observation count'; END IF;

  v_failed := false;
  BEGIN
    PERFORM public.create_resolver_context_snapshot_v1(
      pg_catalog.jsonb_build_object('collection_id',v_collection,'ttl_seconds',901)
    );
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'snapshot accepted a TTL above 900 seconds'; END IF;

  PERFORM pg_catalog.pg_sleep(1.1);
  v_failed := false;
  BEGIN
    PERFORM public.read_resolver_context_snapshot_v1(pg_catalog.jsonb_build_object(
      'snapshot_id',v_expired,'collection_id',v_collection,'limit',1,'offset',0
    ));
  EXCEPTION WHEN OTHERS THEN v_failed := true;
  END;
  IF NOT v_failed THEN RAISE EXCEPTION 'expired snapshot remained readable'; END IF;

  v_created := public.create_resolver_context_snapshot_v1(
    pg_catalog.jsonb_build_object('collection_id',v_collection,'ttl_seconds',120)
  );
  v_snapshot := (v_created->>'snapshot_id')::uuid;
  IF EXISTS (SELECT 1 FROM private.resolver_context_snapshots WHERE snapshot_id=v_expired) THEN
    RAISE EXCEPTION 'new snapshot creation did not clean up expired snapshots';
  END IF;
  IF NOT EXISTS (SELECT 1 FROM private.resolver_context_snapshots WHERE snapshot_id=v_snapshot) THEN
    RAISE EXCEPTION 'new snapshot was not persisted';
  END IF;
END
$snapshot_contract$;
RESET ROLE;

DO $immutability$
DECLARE
  v_failed boolean;
  v_snapshot uuid;
BEGIN
  IF NOT EXISTS (SELECT 1 FROM private.source_collections WHERE collection_id='60000000-0000-0000-0000-000000000020')
     OR NOT EXISTS (SELECT 1 FROM private.source_observations WHERE observation_id='fixture-rpc-event-date')
     OR NOT EXISTS (SELECT 1 FROM private.canonical_entities WHERE id='60000000-0000-0000-0000-000000000010')
     OR NOT EXISTS (SELECT 1 FROM private.identity_link_decisions WHERE decision_id='60000000-0000-0000-0000-000000000011')
     OR NOT EXISTS (SELECT 1 FROM private.source_lineages WHERE lineage_decision_id='60000000-0000-0000-0000-000000000012')
     OR NOT EXISTS (SELECT 1 FROM private.resolution_decisions WHERE decision_id='60000000-0000-0000-0000-000000000030')
     OR NOT EXISTS (SELECT 1 FROM private.resolution_decision_observations
                    WHERE decision_id='60000000-0000-0000-0000-000000000030'
                      AND observation_id='fixture-rpc-event-date')
     OR NOT EXISTS (SELECT 1 FROM private.registry_write_requests
                    WHERE request_id='60000000-0000-0000-0000-000000000001') THEN
    RAISE EXCEPTION 'immutable-history fixtures from the real RPC contract cases are incomplete';
  END IF;
  SELECT snapshot_id INTO v_snapshot FROM private.resolver_context_snapshots
    WHERE collection_id='70000000-0000-0000-0000-000000000001'
    ORDER BY created_at DESC LIMIT 1;
  IF v_snapshot IS NULL THEN RAISE EXCEPTION 'snapshot immutability fixture is missing'; END IF;

  v_failed := false;
  BEGIN UPDATE private.source_collections SET status=status WHERE collection_id='60000000-0000-0000-0000-000000000020';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'source_collections row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.source_collections WHERE collection_id='60000000-0000-0000-0000-000000000020';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'source_collections row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.source_observations SET observed_at=observed_at WHERE observation_id='fixture-rpc-event-date';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'source_observations row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.source_observations WHERE observation_id='fixture-rpc-event-date';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'source_observations row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.canonical_entities SET entity_type=entity_type WHERE id='60000000-0000-0000-0000-000000000010';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'canonical_entities row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.canonical_entities WHERE id='60000000-0000-0000-0000-000000000010';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'canonical_entities row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.identity_link_decisions SET basis=basis WHERE decision_id='60000000-0000-0000-0000-000000000011';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'identity_link_decisions row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.identity_link_decisions WHERE decision_id='60000000-0000-0000-0000-000000000011';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'identity_link_decisions row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.source_lineages SET basis=basis WHERE lineage_decision_id='60000000-0000-0000-0000-000000000012';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'source_lineages row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.source_lineages WHERE lineage_decision_id='60000000-0000-0000-0000-000000000012';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'source_lineages row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.resolution_decisions SET rule_version=rule_version WHERE decision_id='60000000-0000-0000-0000-000000000030';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'resolution_decisions row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.resolution_decisions WHERE decision_id='60000000-0000-0000-0000-000000000030';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'resolution_decisions row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.resolution_decision_observations SET position=position
    WHERE decision_id='60000000-0000-0000-0000-000000000030'
      AND observation_id='fixture-rpc-event-date';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'resolution_decision_observations row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.resolution_decision_observations
    WHERE decision_id='60000000-0000-0000-0000-000000000030'
      AND observation_id='fixture-rpc-event-date';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'resolution_decision_observations row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.registry_write_requests SET result=result
    WHERE request_id='60000000-0000-0000-0000-000000000001';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'registry_write_requests row update was not blocked'; END IF;
  v_failed := false;
  BEGIN DELETE FROM private.registry_write_requests WHERE request_id='60000000-0000-0000-0000-000000000001';
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'registry_write_requests row delete was not blocked'; END IF;

  v_failed := false;
  BEGIN UPDATE private.resolver_context_snapshots SET expires_at=expires_at WHERE snapshot_id=v_snapshot;
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'resolver_context_snapshots row update was not blocked'; END IF;
  v_failed := false;
  BEGIN TRUNCATE TABLE private.resolver_context_snapshots;
  EXCEPTION WHEN OTHERS THEN v_failed := true; END;
  IF NOT v_failed THEN RAISE EXCEPTION 'resolver_context_snapshots truncate was not blocked'; END IF;
END
$immutability$;

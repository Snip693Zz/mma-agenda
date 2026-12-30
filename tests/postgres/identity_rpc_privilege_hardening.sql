-- Direct identity INSERTs must fail for service_role while the RPC path remains usable.
-- Run only against the disposable PostgreSQL 17 migration-replay database.
\set ON_ERROR_STOP on

DO $identity_writer_contract$
DECLARE
  v_role oid := pg_catalog.to_regrole('mma_agenda_identity_writer');
  v_function regprocedure := 'public.record_identity_batch_v1(jsonb)'::regprocedure;
  v_table text;
BEGIN
  IF v_role IS NULL THEN
    RAISE EXCEPTION 'dedicated identity writer role is missing';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_catalog.pg_roles
    WHERE oid = v_role
      AND (rolcanlogin OR rolsuper OR rolbypassrls OR rolinherit
           OR rolcreatedb OR rolcreaterole OR rolreplication)
  ) THEN
    RAISE EXCEPTION 'identity writer role has an unsafe role attribute';
  END IF;

  IF EXISTS (
    SELECT 1 FROM pg_catalog.pg_auth_members
    WHERE member = v_role
  ) OR EXISTS (
    SELECT 1
    FROM pg_catalog.pg_auth_members am
    JOIN pg_catalog.pg_roles member_role ON member_role.oid = am.member
    WHERE am.roleid = v_role
      AND (member_role.rolname <> 'postgres' OR am.set_option IS TRUE OR am.inherit_option IS TRUE)
  ) THEN
    RAISE EXCEPTION 'an application role can assume or inherit the dedicated identity writer role';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_auth_members am
    WHERE am.roleid = v_role
      AND am.member = pg_catalog.to_regrole('postgres')
      AND am.admin_option IS TRUE
      AND am.set_option IS FALSE
      AND am.inherit_option IS FALSE
  ) THEN
    RAISE EXCEPTION 'postgres must retain only its non-SET administrative membership';
  END IF;

  IF NOT pg_catalog.has_schema_privilege('mma_agenda_identity_writer','public','USAGE')
     OR pg_catalog.has_schema_privilege('mma_agenda_identity_writer','public','CREATE')
     OR NOT pg_catalog.has_schema_privilege('mma_agenda_identity_writer','private','USAGE')
     OR pg_catalog.has_schema_privilege('mma_agenda_identity_writer','private','CREATE') THEN
    RAISE EXCEPTION 'identity writer schema privileges are not minimal';
  END IF;

  IF (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid = v_function) IS NOT TRUE
     OR pg_catalog.pg_get_userbyid((SELECT proowner FROM pg_catalog.pg_proc WHERE oid = v_function))
        <> 'mma_agenda_identity_writer'
     OR NOT (
       SELECT proconfig @> ARRAY['search_path=""']
       FROM pg_catalog.pg_proc WHERE oid = v_function
     ) THEN
    RAISE EXCEPTION 'identity RPC must be SECURITY DEFINER, owned by the dedicated role, with empty search_path';
  END IF;

  IF NOT pg_catalog.has_function_privilege('service_role',v_function,'EXECUTE')
     OR pg_catalog.has_function_privilege('anon',v_function,'EXECUTE')
     OR pg_catalog.has_function_privilege('authenticated',v_function,'EXECUTE')
     OR EXISTS (
       SELECT 1 FROM pg_catalog.pg_proc p
       CROSS JOIN LATERAL pg_catalog.aclexplode(
         COALESCE(p.proacl,pg_catalog.acldefault('f',p.proowner))
       ) acl
       WHERE p.oid=v_function AND acl.grantee=0 AND acl.privilege_type='EXECUTE'
     ) THEN
    RAISE EXCEPTION 'identity RPC execute privilege is not restricted to service_role';
  END IF;

  IF pg_catalog.has_function_privilege('service_role','private.guard_identity_registry_request_insert()','EXECUTE')
     OR pg_catalog.has_function_privilege('anon','private.guard_identity_registry_request_insert()','EXECUTE')
     OR pg_catalog.has_function_privilege('authenticated','private.guard_identity_registry_request_insert()','EXECUTE') THEN
    RAISE EXCEPTION 'identity journal trigger function must not be directly executable by API roles';
  END IF;

  FOREACH v_table IN ARRAY ARRAY[
    'canonical_entities','identity_link_decisions','source_lineages'
  ] LOOP
    IF pg_catalog.has_table_privilege('service_role','private.'||v_table,'INSERT')
       OR NOT pg_catalog.has_table_privilege('service_role','private.'||v_table,'SELECT')
       OR NOT pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.'||v_table,'INSERT')
       OR NOT pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.'||v_table,'SELECT') THEN
      RAISE EXCEPTION 'unexpected direct or dedicated-role privileges on private.%',v_table;
    END IF;
  END LOOP;

  IF NOT pg_catalog.has_table_privilege('service_role','private.registry_write_requests','INSERT')
     OR NOT pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.registry_write_requests','INSERT') THEN
    RAISE EXCEPTION 'shared idempotency journal privileges were not preserved';
  END IF;

  IF NOT pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.source_collections','SELECT')
     OR NOT pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.source_observations','SELECT')
     OR NOT pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.current_identity_links','SELECT')
     OR pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.source_collections','INSERT')
     OR pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.source_observations','INSERT')
     OR pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.resolution_decisions','SELECT')
     OR pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.resolution_decisions','INSERT') THEN
    RAISE EXCEPTION 'identity writer role has privileges outside its required tables';
  END IF;

  IF (
    SELECT count(*) FROM pg_catalog.pg_policy p
    JOIN pg_catalog.pg_class c ON c.oid=p.polrelid
    JOIN pg_catalog.pg_namespace n ON n.oid=c.relnamespace
    WHERE n.nspname='private'
      AND c.relname IN ('canonical_entities','identity_link_decisions','source_lineages','registry_write_requests','source_collections','source_observations')
      AND v_role = ANY(p.polroles)
  ) <> 10 THEN
    RAISE EXCEPTION 'expected the ten scoped SELECT/INSERT RLS policies for the identity RPC';
  END IF;

  IF NOT EXISTS (
    SELECT 1
    FROM pg_catalog.pg_policy p
    WHERE p.polrelid = 'private.registry_write_requests'::regclass
      AND p.polname = 'mma_agenda_identity_writer_identity_receipt_insert'
      AND p.polcmd = 'a'
      AND pg_catalog.pg_get_expr(p.polwithcheck,p.polrelid) LIKE '%phase%identity%'
  ) THEN
    RAISE EXCEPTION 'identity writer journal policy must allow only identity-phase receipts';
  END IF;

  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_policy p
    WHERE p.polrelid = 'private.source_collections'::regclass
      AND p.polname = 'mma_agenda_identity_writer_source_collections_select'
      AND p.polcmd = 'r'
      AND pg_catalog.pg_get_expr(p.polqual,p.polrelid) LIKE '%ufcalendar_rest%'
  ) OR NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_policy p
    WHERE p.polrelid = 'private.source_observations'::regclass
      AND p.polname = 'mma_agenda_identity_writer_source_observations_select'
      AND p.polcmd = 'r'
      AND pg_catalog.pg_get_expr(p.polqual,p.polrelid) LIKE '%ufcalendar_rest%'
  ) THEN
    RAISE EXCEPTION 'identity writer source-read policies are not restricted to UFCalendar';
  END IF;
END
$identity_writer_contract$;

BEGIN;
-- Reproduce the Supabase CREATEROLE ownership-transfer pattern in this disposable DB.
-- A non-superuser creator receives a non-SET ADMIN membership automatically. A
-- second self-granted SET membership is used only for ALTER OWNER, then removed.
CREATE ROLE identity_role_creator NOLOGIN CREATEROLE;
GRANT USAGE, CREATE ON SCHEMA public TO identity_role_creator WITH GRANT OPTION;
GRANT identity_role_creator TO postgres;
SET ROLE identity_role_creator;
CREATE ROLE identity_role_transfer_test
  NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;
DO $creator_membership$
DECLARE
  v_role oid := pg_catalog.to_regrole('identity_role_transfer_test');
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM pg_catalog.pg_auth_members
    WHERE roleid=v_role
      AND member=pg_catalog.to_regrole('identity_role_creator')
      AND admin_option IS TRUE
      AND set_option IS FALSE
      AND inherit_option IS FALSE
  ) THEN
    RAISE EXCEPTION 'CREATEROLE creator did not receive the expected non-SET admin membership';
  END IF;
END
$creator_membership$;
CREATE FUNCTION public.identity_owner_transfer_fixture()
RETURNS integer LANGUAGE sql AS 'SELECT 1';
GRANT USAGE, CREATE ON SCHEMA public TO identity_role_transfer_test;
GRANT identity_role_transfer_test TO identity_role_creator
  WITH SET TRUE, INHERIT FALSE GRANTED BY identity_role_creator;
ALTER FUNCTION public.identity_owner_transfer_fixture()
  OWNER TO identity_role_transfer_test;
REVOKE CREATE ON SCHEMA public FROM identity_role_transfer_test;
REVOKE identity_role_transfer_test FROM identity_role_creator
  GRANTED BY identity_role_creator;
RESET ROLE;
-- The enclosing transaction rolls back the temporary roles, membership grants,
-- and function fixture after the direct-write assertions below.

SET ROLE service_role;
DO $direct_insert_denied$
DECLARE
  v_denied boolean;
BEGIN
  v_denied := false;
  BEGIN
    INSERT INTO private.canonical_entities(id,entity_type)
    VALUES ('71000000-0000-0000-0000-000000000001','event');
  EXCEPTION WHEN insufficient_privilege THEN
    v_denied := true;
  END;
  IF NOT v_denied THEN
    RAISE EXCEPTION 'service_role directly inserted a canonical entity';
  END IF;

  v_denied := false;
  BEGIN
    INSERT INTO private.identity_link_decisions DEFAULT VALUES;
  EXCEPTION WHEN insufficient_privilege THEN
    v_denied := true;
  END;
  IF NOT v_denied THEN
    RAISE EXCEPTION 'service_role directly inserted an identity decision';
  END IF;

  v_denied := false;
  BEGIN
    INSERT INTO private.source_lineages DEFAULT VALUES;
  EXCEPTION WHEN insufficient_privilege THEN
    v_denied := true;
  END;
  IF NOT v_denied THEN
    RAISE EXCEPTION 'service_role directly inserted a source lineage';
  END IF;

  -- The shared journal remains writable for the resolution RPC, but a direct
  -- identity-phase receipt must be rejected to prevent forged idempotent ACKs.
  v_denied := false;
  BEGIN
    INSERT INTO private.registry_write_requests(request_id,phase,payload_hash,result)
    VALUES (
      '71000000-0000-0000-0000-000000000004',
      'identity',
      pg_catalog.repeat('0',64),
      pg_catalog.jsonb_build_object('status','recorded','request_id','71000000-0000-0000-0000-000000000004')
    );
  EXCEPTION WHEN insufficient_privilege THEN
    v_denied := true;
  END;
  IF NOT v_denied THEN
    RAISE EXCEPTION 'service_role directly inserted an identity-phase request receipt';
  END IF;

  -- A resolution-phase journal entry is still allowed for the SECURITY INVOKER
  -- resolution RPC. The enclosing transaction rolls this fixture back.
  INSERT INTO private.registry_write_requests(request_id,phase,payload_hash,result)
  VALUES (
    '71000000-0000-0000-0000-000000000005',
    'resolution',
    pg_catalog.repeat('1',64),
    pg_catalog.jsonb_build_object('status','recorded','request_id','71000000-0000-0000-0000-000000000005')
  );
END
$direct_insert_denied$;
RESET ROLE;
ROLLBACK;

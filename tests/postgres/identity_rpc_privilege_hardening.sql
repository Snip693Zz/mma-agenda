-- Direct identity INSERTs must fail for service_role while the RPC path remains usable.
-- Run only against the disposable PostgreSQL 17 migration-replay database.
\set ON_ERROR_STOP on

-- Regression guard for the first production failure ("must be owner of function"):
-- the migration must configure the function (SECURITY DEFINER, EXECUTE grants) while
-- postgres still owns it, and transfer ownership afterwards. This file is read from the
-- repository root, as the replay script does. The effective PostgreSQL behavior is
-- exercised separately below with a non-superuser creator.
\set identity_migration `cat supabase/migrations/20261230180000_restrict_identity_writes_to_rpc.sql`
SELECT CASE
  WHEN pg_catalog.strpos(:'identity_migration', 'SECURITY DEFINER;') > 0
   AND pg_catalog.strpos(:'identity_migration', 'OWNER TO mma_agenda_identity_writer;') > 0
   AND pg_catalog.strpos(:'identity_migration', 'SECURITY DEFINER;')
       < pg_catalog.strpos(:'identity_migration', 'OWNER TO mma_agenda_identity_writer;')
  THEN 1
  ELSE 1 / 0
END AS migration_orders_function_changes_before_ownership_transfer;

DO $identity_writer_contract$
DECLARE
  v_role oid := pg_catalog.to_regrole('mma_agenda_identity_writer');
  v_function regprocedure := 'public.record_identity_batch_v1(jsonb)'::regprocedure;
  v_table text;
  v_app_role text;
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

  FOREACH v_app_role IN ARRAY ARRAY['service_role','anon','authenticated'] LOOP
    IF pg_catalog.pg_has_role(v_app_role,'mma_agenda_identity_writer','MEMBER')
       OR pg_catalog.pg_has_role(v_app_role,'mma_agenda_identity_writer','USAGE')
       OR pg_catalog.pg_has_role(v_app_role,'mma_agenda_identity_writer','SET') THEN
      RAISE EXCEPTION 'role % can assume the dedicated identity writer role',v_app_role;
    END IF;
  END LOOP;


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
    'canonical_entities','identity_link_decisions'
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

  IF pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.source_lineages','SELECT')
     OR pg_catalog.has_table_privilege('mma_agenda_identity_writer','private.source_lineages','INSERT') THEN
    RAISE EXCEPTION 'identity writer must not access source_lineages';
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
      AND c.relname IN ('canonical_entities','identity_link_decisions','registry_write_requests','source_collections','source_observations')
      AND v_role = ANY(p.polroles)
  ) <> 8 THEN
    RAISE EXCEPTION 'expected the eight scoped SELECT/INSERT RLS policies for the identity RPC';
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

-- Production regression: with a non-superuser creator that follows the same ownership
-- pattern, the old order (transfer, then SECURITY DEFINER and ACL changes) must fail with
-- "must be owner of function", and the corrected order (configure, then transfer) must
-- succeed and end with the intended owner, SECURITY DEFINER and ACL.
SET ROLE identity_role_creator;
CREATE ROLE identity_role_order_old
  NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;
CREATE ROLE identity_role_order_new
  NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;
CREATE FUNCTION public.identity_owner_order_old() RETURNS integer LANGUAGE sql AS 'SELECT 1';
CREATE FUNCTION public.identity_owner_order_new() RETURNS integer LANGUAGE sql AS 'SELECT 1';

-- Old order: transfer first.
GRANT USAGE, CREATE ON SCHEMA public TO identity_role_order_old;
GRANT identity_role_order_old TO identity_role_creator
  WITH SET TRUE, INHERIT FALSE GRANTED BY identity_role_creator;
ALTER FUNCTION public.identity_owner_order_old() OWNER TO identity_role_order_old;
REVOKE CREATE ON SCHEMA public FROM identity_role_order_old;
REVOKE identity_role_order_old FROM identity_role_creator GRANTED BY identity_role_creator;
DO $old_order_fails$
DECLARE
  v_message text;
BEGIN
  BEGIN
    ALTER FUNCTION public.identity_owner_order_old() SECURITY DEFINER;
    RAISE EXCEPTION 'a non-owner changed SECURITY DEFINER after the ownership transfer';
  EXCEPTION WHEN insufficient_privilege THEN
    GET STACKED DIAGNOSTICS v_message = MESSAGE_TEXT;
    IF v_message NOT LIKE 'must be owner of function%' THEN
      RAISE EXCEPTION 'unexpected error after the ownership transfer: %', v_message;
    END IF;
  END;
END
$old_order_fails$;

-- Corrected order: configure while the creator still owns the function, then transfer.
ALTER FUNCTION public.identity_owner_order_new() SECURITY DEFINER;
ALTER FUNCTION public.identity_owner_order_new() SET search_path = '';
REVOKE ALL ON FUNCTION public.identity_owner_order_new() FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.identity_owner_order_new() TO service_role;
GRANT USAGE, CREATE ON SCHEMA public TO identity_role_order_new;
GRANT identity_role_order_new TO identity_role_creator
  WITH SET TRUE, INHERIT FALSE GRANTED BY identity_role_creator;
ALTER FUNCTION public.identity_owner_order_new() OWNER TO identity_role_order_new;
REVOKE identity_role_order_new FROM identity_role_creator GRANTED BY identity_role_creator;
REVOKE CREATE ON SCHEMA public FROM identity_role_order_new;
RESET ROLE;

DO $new_order_state$
DECLARE
  v_function regprocedure := 'public.identity_owner_order_new()'::regprocedure;
  v_app_role text;
BEGIN
  IF (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid = v_function) IS NOT TRUE
     OR pg_catalog.pg_get_userbyid((SELECT proowner FROM pg_catalog.pg_proc WHERE oid = v_function))
        <> 'identity_role_order_new'
     OR NOT (SELECT proconfig @> ARRAY['search_path=""'] FROM pg_catalog.pg_proc WHERE oid = v_function) THEN
    RAISE EXCEPTION 'corrected order did not end SECURITY DEFINER, owned by the new role, with an empty search_path';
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
    RAISE EXCEPTION 'corrected order did not keep EXECUTE restricted to service_role';
  END IF;
  IF pg_catalog.has_schema_privilege('identity_role_order_new','public','CREATE') THEN
    RAISE EXCEPTION 'the temporary CREATE privilege on schema public was not revoked';
  END IF;
  FOREACH v_app_role IN ARRAY ARRAY['service_role','anon','authenticated','identity_role_creator'] LOOP
    IF pg_catalog.pg_has_role(v_app_role,'identity_role_order_new','USAGE')
       OR pg_catalog.pg_has_role(v_app_role,'identity_role_order_new','SET') THEN
      RAISE EXCEPTION 'role % can still assume the new function owner',v_app_role;
    END IF;
  END LOOP;
END
$new_order_state$;

-- Effective EXECUTE scope. The two helpers below mirror the final-state block of the
-- migration (explicit ACL entries, then effective EXECUTE through has_function_privilege)
-- so that their semantics are exercised against real roles and memberships. They are
-- run on the fixture function that went through the non-superuser ownership transfer
-- above, and on the real identity RPC.
CREATE FUNCTION pg_temp.unexpected_acl_entries(p_function regprocedure)
RETURNS text LANGUAGE sql AS $f$
  SELECT pg_catalog.string_agg(DISTINCT
           CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_catalog.pg_get_userbyid(acl.grantee) END, ', ')
    FROM pg_catalog.pg_proc p
    CROSS JOIN LATERAL pg_catalog.aclexplode(
      COALESCE(p.proacl, pg_catalog.acldefault('f', p.proowner))
    ) acl
   WHERE p.oid = p_function
     AND (acl.privilege_type <> 'EXECUTE'
          OR acl.grantee NOT IN (p.proowner, pg_catalog.to_regrole('service_role')::oid)
          OR (acl.grantee <> p.proowner AND acl.is_grantable))
$f$;

CREATE FUNCTION pg_temp.unexpected_executors(p_function regprocedure)
RETURNS text LANGUAGE sql AS $f$
  SELECT pg_catalog.string_agg(r.rolname, ', ' ORDER BY r.rolname)
    FROM pg_catalog.pg_roles r
   WHERE NOT r.rolsuper
     AND r.oid NOT IN (
       (SELECT proowner FROM pg_catalog.pg_proc WHERE oid = p_function),
       pg_catalog.to_regrole('service_role')::oid)
     AND pg_catalog.has_function_privilege(r.oid, p_function, 'EXECUTE')
     AND NOT pg_catalog.pg_has_role(r.oid, pg_catalog.to_regrole('service_role')::oid, 'USAGE')
$f$;

DO $execute_scope_baseline$
DECLARE
  v_fixture regprocedure := 'public.identity_owner_order_new()'::regprocedure;
  v_real regprocedure := 'public.record_identity_batch_v1(jsonb)'::regprocedure;
  v_fn regprocedure;
BEGIN
  FOREACH v_fn IN ARRAY ARRAY[v_fixture, v_real] LOOP
    IF pg_temp.unexpected_acl_entries(v_fn) IS NOT NULL THEN
      RAISE EXCEPTION 'unexpected explicit privileges on %: %', v_fn, pg_temp.unexpected_acl_entries(v_fn);
    END IF;
    IF pg_temp.unexpected_executors(v_fn) IS NOT NULL THEN
      RAISE EXCEPTION 'unexpected effective EXECUTE on %: %', v_fn, pg_temp.unexpected_executors(v_fn);
    END IF;
    -- The ACL must be exactly the new owner and service_role: no entry may survive for the
    -- creator that owned the function before the transfer.
    IF (
      SELECT pg_catalog.count(DISTINCT acl.grantee)
        FROM pg_catalog.pg_proc p
        CROSS JOIN LATERAL pg_catalog.aclexplode(
          COALESCE(p.proacl, pg_catalog.acldefault('f', p.proowner))
        ) acl
       WHERE p.oid = v_fn
    ) <> 2 THEN
      RAISE EXCEPTION 'the ACL of % must contain exactly its owner and service_role', v_fn;
    END IF;
  END LOOP;
END
$execute_scope_baseline$;

-- Probe roles: each represents one way a role could reach the function.
CREATE ROLE identity_probe_direct NOLOGIN;
CREATE ROLE identity_probe_inherits_service NOLOGIN;
CREATE ROLE identity_probe_set_service_only NOLOGIN;
CREATE ROLE identity_probe_inherits_owner NOLOGIN;
GRANT service_role TO identity_probe_inherits_service WITH INHERIT TRUE, SET FALSE;
GRANT service_role TO identity_probe_set_service_only WITH INHERIT FALSE, SET TRUE;
GRANT identity_role_order_new TO identity_probe_inherits_owner WITH INHERIT TRUE, SET FALSE;

DO $execute_scope_probes$
DECLARE
  v_fn regprocedure := 'public.identity_owner_order_new()'::regprocedure;
BEGIN
  -- Inheriting the owner's role gives the owner's implicit EXECUTE: refused. Inheriting
  -- service_role is the intended path and is allowed. A SET-only membership has no
  -- EXECUTE of its own: it is not reported, which is the documented limit of the check.
  IF pg_temp.unexpected_executors(v_fn) IS DISTINCT FROM 'identity_probe_inherits_owner' THEN
    RAISE EXCEPTION 'unexpected executors for inherited owner or service_role roles: %',
      COALESCE(pg_temp.unexpected_executors(v_fn), '<none>');
  END IF;
  IF NOT pg_catalog.pg_has_role('identity_probe_set_service_only', 'service_role', 'SET')
     OR pg_catalog.has_function_privilege('identity_probe_set_service_only', v_fn, 'EXECUTE') THEN
    RAISE EXCEPTION 'the SET-only membership probe does not behave as documented';
  END IF;

  -- An individual EXECUTE grant to any other role is refused by both checks.
  EXECUTE 'GRANT EXECUTE ON FUNCTION public.identity_owner_order_new() TO identity_probe_direct';
  IF pg_temp.unexpected_acl_entries(v_fn) IS DISTINCT FROM 'identity_probe_direct'
     OR pg_temp.unexpected_executors(v_fn)
        IS DISTINCT FROM 'identity_probe_direct, identity_probe_inherits_owner' THEN
    RAISE EXCEPTION 'an individual EXECUTE grant was not detected';
  END IF;
  EXECUTE 'REVOKE EXECUTE ON FUNCTION public.identity_owner_order_new() FROM identity_probe_direct';

  -- A grant option held by service_role is refused.
  EXECUTE 'GRANT EXECUTE ON FUNCTION public.identity_owner_order_new() TO service_role WITH GRANT OPTION';
  IF pg_temp.unexpected_acl_entries(v_fn) IS DISTINCT FROM 'service_role' THEN
    RAISE EXCEPTION 'a grant option held by service_role was not detected';
  END IF;
  EXECUTE 'REVOKE GRANT OPTION FOR EXECUTE ON FUNCTION public.identity_owner_order_new() FROM service_role';

  -- PUBLIC is refused.
  EXECUTE 'GRANT EXECUTE ON FUNCTION public.identity_owner_order_new() TO PUBLIC';
  IF pg_temp.unexpected_acl_entries(v_fn) IS DISTINCT FROM 'PUBLIC' THEN
    RAISE EXCEPTION 'a PUBLIC EXECUTE grant was not detected';
  END IF;
  EXECUTE 'REVOKE EXECUTE ON FUNCTION public.identity_owner_order_new() FROM PUBLIC';

  IF pg_temp.unexpected_acl_entries(v_fn) IS NOT NULL THEN
    RAISE EXCEPTION 'the fixture ACL was not restored after the probes';
  END IF;
END
$execute_scope_probes$;

-- Administration scope. A role that can administer service_role (a direct ADMIN OPTION, or
-- membership, direct or not, of a role holding it) can grant service_role to any role without
-- having EXECUTE, so the effective-EXECUTE check cannot see it. The helper below is a COPY of
-- the migration's query, with the executor as a parameter and an optional name filter. It only
-- demonstrates the selection and the exclusions (superusers, executor). What PostgreSQL really
-- allows is demonstrated further down with real GRANT and SET ROLE attempts.
CREATE FUNCTION pg_temp.unexpected_service_admins(p_executor name, p_like text DEFAULT '%')
RETURNS text LANGUAGE sql AS $f$
  SELECT pg_catalog.string_agg(r.rolname, ', ' ORDER BY r.rolname)
    FROM pg_catalog.pg_roles r
   WHERE NOT r.rolsuper
     AND r.rolname <> p_executor
     AND r.rolname LIKE p_like
     AND pg_catalog.pg_has_role(r.oid, pg_catalog.to_regrole('service_role')::oid, 'MEMBER WITH ADMIN OPTION')
$f$;

-- Executor assumption. A role that can SET ROLE to the executor, directly or through a
-- chain of memberships each granted with SET TRUE, can exercise the executor's ADMIN
-- OPTION. The helper mirrors the migration's check with the executor as a parameter.
CREATE FUNCTION pg_temp.unexpected_executor_assumers(p_executor name)
RETURNS text LANGUAGE sql AS $f$
  SELECT pg_catalog.string_agg(r.rolname, ', ' ORDER BY r.rolname)
    FROM pg_catalog.pg_roles r
   WHERE NOT r.rolsuper
     AND r.rolname <> p_executor
     AND pg_catalog.pg_has_role(r.oid, p_executor, 'SET')
$f$;

DO $service_admin_baseline$
BEGIN
  IF pg_temp.unexpected_service_admins(current_user) IS NOT NULL THEN
    RAISE EXCEPTION 'unexpected ADMIN OPTION on service_role before the probes: %',
      pg_temp.unexpected_service_admins(current_user);
  END IF;
  IF pg_temp.unexpected_executor_assumers(current_user) IS NOT NULL THEN
    RAISE EXCEPTION 'unexpected roles can SET ROLE to the executor before the probes: %',
      pg_temp.unexpected_executor_assumers(current_user);
  END IF;
END
$service_admin_baseline$;

CREATE ROLE identity_probe_admin NOLOGIN;
CREATE ROLE identity_probe_executor NOLOGIN;
CREATE ROLE identity_probe_super NOLOGIN SUPERUSER;
CREATE ROLE identity_probe_chain_member NOLOGIN;
GRANT service_role TO identity_probe_admin WITH ADMIN TRUE, INHERIT FALSE, SET FALSE;
GRANT service_role TO identity_probe_executor WITH ADMIN TRUE, INHERIT FALSE, SET FALSE;
GRANT service_role TO identity_probe_super WITH ADMIN TRUE, INHERIT FALSE, SET FALSE;
GRANT identity_probe_admin TO identity_probe_chain_member WITH ADMIN FALSE, INHERIT TRUE, SET TRUE;

-- Executor-assumption probes. Every membership below states its options explicitly.
CREATE ROLE identity_probe_assume_direct NOLOGIN;
CREATE ROLE identity_probe_assume_chain_mid NOLOGIN;
CREATE ROLE identity_probe_assume_chain_leaf NOLOGIN;
CREATE ROLE identity_probe_inherit_only_mid NOLOGIN;
CREATE ROLE identity_probe_inherit_only_leaf NOLOGIN;
GRANT identity_probe_executor TO identity_probe_assume_direct WITH ADMIN FALSE, INHERIT FALSE, SET TRUE;
GRANT identity_probe_executor TO identity_probe_assume_chain_mid WITH ADMIN FALSE, INHERIT FALSE, SET TRUE;
GRANT identity_probe_assume_chain_mid TO identity_probe_assume_chain_leaf WITH ADMIN FALSE, INHERIT FALSE, SET TRUE;
GRANT identity_probe_executor TO identity_probe_inherit_only_mid WITH ADMIN FALSE, INHERIT TRUE, SET FALSE;
GRANT identity_probe_inherit_only_mid TO identity_probe_inherit_only_leaf WITH ADMIN FALSE, INHERIT TRUE, SET TRUE;
GRANT identity_probe_executor TO identity_probe_super WITH ADMIN FALSE, INHERIT FALSE, SET TRUE;

-- Administration probes. Every membership states its options explicitly. All of these roles are
-- members of identity_probe_executor, which holds ADMIN OPTION on service_role.
CREATE ROLE identity_probe_heir_plain NOLOGIN NOCREATEROLE;
CREATE ROLE identity_probe_heir_createrole NOLOGIN CREATEROLE;
CREATE ROLE identity_probe_heir_chain_mid NOLOGIN NOCREATEROLE;
CREATE ROLE identity_probe_heir_chain_leaf NOLOGIN CREATEROLE;
CREATE ROLE identity_probe_bare_member NOLOGIN NOCREATEROLE;
CREATE ROLE identity_probe_grantee NOLOGIN;
GRANT identity_probe_executor TO identity_probe_heir_plain WITH ADMIN FALSE, INHERIT TRUE, SET FALSE;
GRANT identity_probe_executor TO identity_probe_heir_createrole WITH ADMIN FALSE, INHERIT TRUE, SET FALSE;
GRANT identity_probe_executor TO identity_probe_heir_chain_mid WITH ADMIN FALSE, INHERIT TRUE, SET FALSE;
GRANT identity_probe_heir_chain_mid TO identity_probe_heir_chain_leaf WITH ADMIN FALSE, INHERIT TRUE, SET FALSE;
GRANT identity_probe_executor TO identity_probe_bare_member WITH ADMIN FALSE, INHERIT FALSE, SET FALSE;

DO $service_admin_probes$
DECLARE
  v_fn regprocedure := 'public.identity_owner_order_new()'::regprocedure;
BEGIN
  -- Roles able to administer service_role, restricted to the probe roles. The executor is
  -- tolerated, the superuser probe is excluded, and members of the ADMIN holders are reported
  -- whatever their INHERIT and SET options (this is the conservative behaviour of is_admin_of_role).
  -- Roles limited to plain membership of service_role are not reported.
  IF pg_temp.unexpected_service_admins('identity_probe_executor', 'identity\_probe\_%') IS DISTINCT FROM
     'identity_probe_admin, identity_probe_assume_chain_leaf, identity_probe_assume_chain_mid, identity_probe_assume_direct, identity_probe_bare_member, identity_probe_chain_member, identity_probe_heir_chain_leaf, identity_probe_heir_chain_mid, identity_probe_heir_createrole, identity_probe_heir_plain, identity_probe_inherit_only_leaf, identity_probe_inherit_only_mid' THEN
    RAISE EXCEPTION 'unexpected administration holders with the probe executor tolerated: %',
      COALESCE(pg_temp.unexpected_service_admins('identity_probe_executor', 'identity\_probe\_%'), '<none>');
  END IF;
  IF pg_temp.unexpected_service_admins(current_user, 'identity\_probe\_%') IS DISTINCT FROM
     'identity_probe_admin, identity_probe_assume_chain_leaf, identity_probe_assume_chain_mid, identity_probe_assume_direct, identity_probe_bare_member, identity_probe_chain_member, identity_probe_executor, identity_probe_heir_chain_leaf, identity_probe_heir_chain_mid, identity_probe_heir_createrole, identity_probe_heir_plain, identity_probe_inherit_only_leaf, identity_probe_inherit_only_mid' THEN
    RAISE EXCEPTION 'unexpected administration holders when the executor is somebody else: %',
      COALESCE(pg_temp.unexpected_service_admins(current_user, 'identity\_probe\_%'), '<none>');
  END IF;
  IF pg_catalog.pg_has_role('identity_probe_set_service_only', 'service_role', 'MEMBER WITH ADMIN OPTION')
     OR pg_catalog.pg_has_role('identity_probe_inherits_service', 'service_role', 'MEMBER WITH ADMIN OPTION')
     OR pg_catalog.pg_has_role('identity_probe_direct', 'service_role', 'MEMBER WITH ADMIN OPTION')
     OR NOT pg_catalog.pg_has_role('identity_probe_bare_member', 'service_role', 'MEMBER WITH ADMIN OPTION')
     OR NOT pg_catalog.pg_has_role('identity_probe_heir_chain_leaf', 'service_role', 'MEMBER WITH ADMIN OPTION') THEN
    RAISE EXCEPTION 'MEMBER WITH ADMIN OPTION does not behave as documented on the probe roles';
  END IF;

  -- These ADMIN-only members have no EXECUTE of their own: the effective-EXECUTE check
  -- is unchanged by them, which is why the delegation check is needed in addition.
  IF pg_temp.unexpected_executors(v_fn) IS DISTINCT FROM 'identity_probe_inherits_owner'
     OR pg_temp.unexpected_acl_entries(v_fn) IS NOT NULL THEN
    RAISE EXCEPTION 'ADMIN-only probe roles changed the EXECUTE scope of the fixture function';
  END IF;
  IF pg_catalog.has_function_privilege('identity_probe_admin', v_fn, 'EXECUTE')
     OR pg_catalog.pg_has_role('identity_probe_admin', 'service_role', 'USAGE')
     OR pg_catalog.pg_has_role('identity_probe_admin', 'service_role', 'SET') THEN
    RAISE EXCEPTION 'the ADMIN-only probe role unexpectedly has EXECUTE, USAGE or SET on service_role';
  END IF;
END
$service_admin_probes$;

DO $executor_assumption_probes$
BEGIN
  -- With identity_probe_executor as the executor: a direct SET TRUE member and a two-step
  -- chain of SET TRUE memberships are detected. The superuser that also holds SET is
  -- excluded, and so is the executor itself. A role that can only SET ROLE to service_role
  -- (identity_probe_set_service_only) and the chain member of the ADMIN holder are not
  -- reported, because neither can assume this executor. A chain whose middle membership
  -- has SET FALSE (identity_probe_inherit_only_*) is not reported either: those roles only
  -- inherit the executor's privileges, which this check does not examine (documented limit).
  IF pg_temp.unexpected_executor_assumers('identity_probe_executor') IS DISTINCT FROM
     'identity_probe_assume_chain_leaf, identity_probe_assume_chain_mid, identity_probe_assume_direct' THEN
    RAISE EXCEPTION 'unexpected roles able to assume the probe executor: %',
      COALESCE(pg_temp.unexpected_executor_assumers('identity_probe_executor'), '<none>');
  END IF;
  IF NOT pg_catalog.pg_has_role('identity_probe_assume_chain_leaf', 'identity_probe_executor', 'SET')
     OR pg_catalog.pg_has_role('identity_probe_inherit_only_leaf', 'identity_probe_executor', 'SET')
     OR NOT pg_catalog.pg_has_role('identity_probe_inherit_only_leaf', 'identity_probe_executor', 'USAGE')
     OR pg_catalog.pg_has_role('identity_probe_set_service_only', 'identity_probe_executor', 'MEMBER') THEN
    RAISE EXCEPTION 'the executor-assumption probe memberships do not behave as documented';
  END IF;
  -- Same helper with the ADMIN holder as the assumed role: its chain member is detected,
  -- which is the indirect-delegation scenario that the direct ADMIN check cannot see.
  IF pg_temp.unexpected_executor_assumers('identity_probe_admin') IS DISTINCT FROM 'identity_probe_chain_member' THEN
    RAISE EXCEPTION 'unexpected roles able to assume the ADMIN probe role: %',
      COALESCE(pg_temp.unexpected_executor_assumers('identity_probe_admin'), '<none>');
  END IF;
  -- Roles that may only SET ROLE to service_role never appear when the executor is another role.
  IF pg_temp.unexpected_executor_assumers('identity_probe_executor') LIKE '%identity_probe_set_service_only%'
     OR pg_temp.unexpected_executor_assumers('identity_probe_executor') LIKE '%identity_probe_inherits_service%' THEN
    RAISE EXCEPTION 'a role limited to service_role was reported as able to assume the executor';
  END IF;
END
$executor_assumption_probes$;

-- Real PostgreSQL operations. The session user is switched with SET SESSION AUTHORIZATION so
-- that PostgreSQL itself decides, as it would for a login session of that role. Each probe calls
-- public.identity_probe_attempt, a SECURITY INVOKER function that attempts a real GRANT or SET ROLE
-- inside a sub-transaction that is always rolled back (success raises a private SQLSTATE ZZ001 to
-- undo it) and compares the outcome with the expectation. It does not reimplement any check: it
-- only reports whether PostgreSQL allowed the operation. The file still runs as the replay
-- container's superuser before and after these switches, and the migration itself is not run
-- under a non-superuser.
GRANT USAGE ON SCHEMA public TO PUBLIC;
CREATE FUNCTION public.identity_probe_attempt(p_action text, p_target text, p_expected boolean)
RETURNS void LANGUAGE plpgsql AS $f$
DECLARE
  v_ok boolean;
  v_state text := '';
BEGIN
  BEGIN
    IF p_action IN ('set_role', 'set_role_grant') THEN
      EXECUTE pg_catalog.format('SET ROLE %I', p_target);
    END IF;
    IF p_action IN ('grant', 'set_role_grant') THEN
      GRANT service_role TO identity_probe_grantee;
    END IF;
    RAISE EXCEPTION 'attempt succeeded' USING ERRCODE = 'ZZ001';
  EXCEPTION
    WHEN SQLSTATE 'ZZ001' THEN v_ok := true;
    WHEN OTHERS THEN v_ok := false; v_state := SQLSTATE;
  END;
  IF v_ok IS DISTINCT FROM p_expected THEN
    RAISE EXCEPTION '% by % (target %): expected %, got % (state %)',
      p_action, session_user, p_target, p_expected, v_ok, v_state;
  END IF;
  IF NOT v_ok AND v_state NOT IN ('42501', 'XX000') THEN
    RAISE EXCEPTION '% by % (target %): unexpected error state %', p_action, session_user, p_target, v_state;
  END IF;
END
$f$;
GRANT EXECUTE ON FUNCTION public.identity_probe_attempt(text, text, boolean) TO PUBLIC;

-- Direct ADMIN OPTION holder and the executor can grant, whatever INHERIT and SET say.
SET SESSION AUTHORIZATION identity_probe_admin;
SELECT public.identity_probe_attempt('grant', '', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_executor;
SELECT public.identity_probe_attempt('grant', '', True);
RESET SESSION AUTHORIZATION;

-- Members that inherit the executor can grant, without CREATEROLE, with CREATEROLE, and
-- through a chain of inheritable memberships. All of them are flagged by the migration.
SET SESSION AUTHORIZATION identity_probe_heir_plain;
SELECT public.identity_probe_attempt('grant', '', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_heir_createrole;
SELECT public.identity_probe_attempt('grant', '', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_heir_chain_leaf;
SELECT public.identity_probe_attempt('grant', '', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_inherit_only_leaf;
SELECT public.identity_probe_attempt('grant', '', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_chain_member;
SELECT public.identity_probe_attempt('grant', '', True);
RESET SESSION AUTHORIZATION;

-- Roles that reach the executor only by SET ROLE cannot grant directly through inheritance,
-- but can SET ROLE to it, directly or through a chain of SET TRUE memberships, and then grant.
SET SESSION AUTHORIZATION identity_probe_assume_direct;
SELECT public.identity_probe_attempt('set_role', 'identity_probe_executor', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_assume_chain_leaf;
SELECT public.identity_probe_attempt('set_role', 'identity_probe_executor', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_assume_direct;
SELECT public.identity_probe_attempt('set_role_grant', 'identity_probe_executor', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_assume_chain_leaf;
SELECT public.identity_probe_attempt('set_role_grant', 'identity_probe_executor', True);
RESET SESSION AUTHORIZATION;

-- A chain with a SET FALSE link cannot SET ROLE to the executor, and neither can a plain member.
SET SESSION AUTHORIZATION identity_probe_inherit_only_leaf;
SELECT public.identity_probe_attempt('set_role', 'identity_probe_executor', False);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_bare_member;
SELECT public.identity_probe_attempt('set_role', 'identity_probe_executor', False);
RESET SESSION AUTHORIZATION;

-- Documented false positive: a member without INHERIT and without SET is flagged by
-- MEMBER WITH ADMIN OPTION (asserted above) but cannot complete a GRANT.
SET SESSION AUTHORIZATION identity_probe_bare_member;
SELECT public.identity_probe_attempt('grant', '', False);
RESET SESSION AUTHORIZATION;

-- PostgREST-style access: SET ROLE service_role works, no GRANT is possible, and these
-- roles are not flagged (asserted above).
SET SESSION AUTHORIZATION identity_probe_set_service_only;
SELECT public.identity_probe_attempt('set_role', 'service_role', True);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_set_service_only;
SELECT public.identity_probe_attempt('grant', '', False);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_inherits_service;
SELECT public.identity_probe_attempt('grant', '', False);
RESET SESSION AUTHORIZATION;
SET SESSION AUTHORIZATION identity_probe_direct;
SELECT public.identity_probe_attempt('grant', '', False);
RESET SESSION AUTHORIZATION;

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

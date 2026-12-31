-- Restrict direct identity writes to the validated RPC.
-- The SECURITY DEFINER owner is a dedicated NOLOGIN role with RLS-scoped access,
-- not postgres and not service_role.

CREATE ROLE mma_agenda_identity_writer
  NOLOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE
  NOREPLICATION NOBYPASSRLS;

GRANT USAGE ON SCHEMA private TO mma_agenda_identity_writer;
GRANT SELECT, INSERT ON
  private.canonical_entities,
  private.identity_link_decisions,
  private.registry_write_requests
TO mma_agenda_identity_writer;
GRANT SELECT ON
  private.source_collections,
  private.source_observations,
  private.current_identity_links
TO mma_agenda_identity_writer;

-- The pilot RPC from PR #210 reads only UFCalendar secondary observations,
-- their collections, and current UFCalendar identity links when validating
-- candidate evidence and checking canonical claims.
CREATE POLICY mma_agenda_identity_writer_source_collections_select
  ON private.source_collections
  FOR SELECT TO mma_agenda_identity_writer
  USING (source_id = 'ufcalendar_rest' AND source_kind = 'secondary');
CREATE POLICY mma_agenda_identity_writer_source_observations_select
  ON private.source_observations
  FOR SELECT TO mma_agenda_identity_writer
  USING (source_id = 'ufcalendar_rest' AND source_kind = 'secondary'
         AND observation_kind = 'field_value'
         AND pg_catalog.lower(pg_catalog.btrim(organization_scope)) IN ('ufc','pfl'));

-- The identity writer is scoped to the UFCalendar UFC/PFL pilot.
CREATE POLICY mma_agenda_identity_writer_select
  ON private.canonical_entities
  FOR SELECT TO mma_agenda_identity_writer
  USING (entity_type IN ('organization','event','card','fight'));
CREATE POLICY mma_agenda_identity_writer_insert
  ON private.canonical_entities
  FOR INSERT TO mma_agenda_identity_writer
  WITH CHECK (entity_type IN ('organization','event','card','fight'));

CREATE POLICY mma_agenda_identity_writer_select
  ON private.identity_link_decisions
  FOR SELECT TO mma_agenda_identity_writer
  USING (source_id = 'ufcalendar_rest'
         AND pg_catalog.lower(pg_catalog.btrim(organization_scope)) IN ('ufc','pfl'));
CREATE POLICY mma_agenda_identity_writer_insert
  ON private.identity_link_decisions
  FOR INSERT TO mma_agenda_identity_writer
  WITH CHECK (source_id = 'ufcalendar_rest'
              AND entity_type IN ('organization','event','card','fight')
              AND pg_catalog.lower(pg_catalog.btrim(organization_scope)) IN ('ufc','pfl'));

CREATE POLICY mma_agenda_identity_writer_select
  ON private.registry_write_requests
  FOR SELECT TO mma_agenda_identity_writer USING (true);
CREATE POLICY mma_agenda_identity_writer_identity_receipt_insert
  ON private.registry_write_requests
  FOR INSERT TO mma_agenda_identity_writer WITH CHECK (phase = 'identity');

-- service_role keeps SELECT, but direct INSERT into identity history is removed.
-- registry_write_requests stays writable by service_role because the separate
-- SECURITY INVOKER resolution RPC also uses this shared idempotency journal.
REVOKE INSERT ON
  private.canonical_entities,
  private.identity_link_decisions,
  private.source_lineages
FROM service_role;

-- The journal is shared with the resolution RPC, so service_role keeps its
-- INSERT privilege there. Prevent it from forging an identity-phase receipt:
-- only the dedicated SECURITY DEFINER owner may append phase='identity'.
CREATE FUNCTION private.guard_identity_registry_request_insert()
RETURNS trigger
LANGUAGE plpgsql
SET search_path = ''
AS $identity_request_guard$
BEGIN
  IF NEW.phase = 'identity'
     AND current_user <> 'mma_agenda_identity_writer' THEN
    RAISE EXCEPTION 'identity registry requests must be recorded through the identity RPC'
      USING ERRCODE = '42501';
  END IF;
  RETURN NEW;
END;
$identity_request_guard$;

REVOKE ALL ON FUNCTION private.guard_identity_registry_request_insert()
  FROM PUBLIC, anon, authenticated, service_role;

CREATE TRIGGER registry_write_requests_identity_writer_only
  BEFORE INSERT ON private.registry_write_requests
  FOR EACH ROW EXECUTE FUNCTION private.guard_identity_registry_request_insert();

-- Configure the function while postgres still owns it. PostgreSQL restricts
-- ALTER FUNCTION (including SECURITY DEFINER) and GRANT/REVOKE on a function to
-- its owner, a member of the owning role, or a superuser. Supabase's postgres
-- role is none of these once ownership moves to the dedicated role, because the
-- temporary membership below is revoked right after the transfer. The first
-- production attempt failed with "must be owner of function" after the transfer,
-- when this SECURITY DEFINER change and the EXECUTE grants still followed it.
-- The empty search_path set by the pilot migration is kept.
ALTER FUNCTION public.record_identity_batch_v1(jsonb)
  SECURITY DEFINER;
REVOKE ALL ON FUNCTION public.record_identity_batch_v1(jsonb)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_identity_batch_v1(jsonb)
  TO service_role;

-- PostgreSQL requires the new function owner to be settable and to have CREATE
-- on the function's schema at ownership-transfer time. In Supabase, postgres is
-- CREATEROLE but not superuser. PostgreSQL automatically gives a CREATEROLE user
-- an ADMIN membership in a role it creates, with SET FALSE. Add a separate,
-- explicitly self-granted SET membership for the ownership transfer, then revoke
-- only the temporary SET-capable membership. The function remains owned by the
-- dedicated NOLOGIN role and no application role may assume it. This is the last
-- statement that needs ownership: no ALTER or ACL change may follow the transfer.
GRANT USAGE, CREATE ON SCHEMA public TO mma_agenda_identity_writer;
GRANT mma_agenda_identity_writer TO postgres
  WITH SET TRUE, INHERIT FALSE GRANTED BY postgres;
ALTER FUNCTION public.record_identity_batch_v1(jsonb)
  OWNER TO mma_agenda_identity_writer;
REVOKE mma_agenda_identity_writer FROM postgres GRANTED BY postgres;
REVOKE CREATE ON SCHEMA public FROM mma_agenda_identity_writer;

-- Fail the whole migration, and therefore roll it back, if the final state is
-- not exactly the intended one. This only reads catalogs and needs no ownership.
DO $identity_writer_final_state$
DECLARE
  v_function regprocedure := 'public.record_identity_batch_v1(jsonb)'::regprocedure;
  v_owner oid;
  v_service oid := pg_catalog.to_regrole('service_role')::oid;
  v_role text;
  v_unexpected text;
BEGIN
  SELECT proowner INTO v_owner FROM pg_catalog.pg_proc WHERE oid = v_function;
  IF (SELECT prosecdef FROM pg_catalog.pg_proc WHERE oid = v_function) IS NOT TRUE
     OR pg_catalog.pg_get_userbyid(v_owner) <> 'mma_agenda_identity_writer'
     OR NOT (SELECT proconfig @> ARRAY['search_path=""']
             FROM pg_catalog.pg_proc WHERE oid = v_function) THEN
    RAISE EXCEPTION 'identity RPC must end SECURITY DEFINER, owned by the dedicated role, with an empty search_path';
  END IF;
  IF NOT pg_catalog.has_function_privilege('service_role', v_function, 'EXECUTE')
     OR pg_catalog.has_function_privilege('anon', v_function, 'EXECUTE')
     OR pg_catalog.has_function_privilege('authenticated', v_function, 'EXECUTE') THEN
    RAISE EXCEPTION 'identity RPC execute privilege must be restricted to service_role';
  END IF;

  -- Explicit ACL: only the dedicated owner and service_role may appear. PUBLIC (grantee 0),
  -- any other role, and any grant option held by service_role are refused. A NULL ACL is
  -- expanded to the owner default, which includes PUBLIC and is refused as well.
  SELECT pg_catalog.string_agg(DISTINCT
           CASE WHEN acl.grantee = 0 THEN 'PUBLIC' ELSE pg_catalog.pg_get_userbyid(acl.grantee) END, ', ')
    INTO v_unexpected
    FROM pg_catalog.pg_proc p
    CROSS JOIN LATERAL pg_catalog.aclexplode(
      COALESCE(p.proacl, pg_catalog.acldefault('f', p.proowner))
    ) acl
   WHERE p.oid = v_function
     AND (acl.privilege_type <> 'EXECUTE'
          OR acl.grantee NOT IN (p.proowner, v_service)
          OR (acl.grantee <> p.proowner AND acl.is_grantable));
  IF v_unexpected IS NOT NULL THEN
    RAISE EXCEPTION 'unexpected explicit privileges on the identity RPC for: %', v_unexpected;
  END IF;

  -- Effective EXECUTE: has_function_privilege accounts for the ACL, PUBLIC, privileges
  -- inherited through role membership, and the implicit owner privilege. Allowed holders
  -- are the dedicated owner, service_role, roles that inherit service_role, and
  -- superusers, whose access PostgreSQL cannot restrict. Any other holder is refused.
  -- A role that may only SET ROLE to service_role (no INHERIT) has no EXECUTE of its own
  -- and is not listed; that is how PostgREST's authenticator reaches service_role.
  SELECT pg_catalog.string_agg(r.rolname, ', ' ORDER BY r.rolname)
    INTO v_unexpected
    FROM pg_catalog.pg_roles r
   WHERE NOT r.rolsuper
     AND r.oid NOT IN (v_owner, v_service)
     AND pg_catalog.has_function_privilege(r.oid, v_function, 'EXECUTE')
     AND NOT pg_catalog.pg_has_role(r.oid, v_service, 'USAGE');
  IF v_unexpected IS NOT NULL THEN
    RAISE EXCEPTION 'unexpected effective EXECUTE on the identity RPC for: %', v_unexpected;
  END IF;

  -- Administration of service_role. pg_has_role(..., 'MEMBER WITH ADMIN OPTION') tests the
  -- ADMIN privilege on service_role (all spellings of WITH ADMIN/GRANT OPTION test the same
  -- thing, per the PostgreSQL 17 documentation). PostgreSQL evaluates it with
  -- is_admin_of_role(), which follows every membership chain regardless of the INHERIT and
  -- SET options. It therefore covers a direct ADMIN OPTION and any role that is, directly or
  -- indirectly, a member of a role holding it, the migration executor included. Such a role
  -- can grant service_role to any role (and alter it, if it also has CREATEROLE), without
  -- having EXECUTE of its own, so the checks above cannot see it. Roles that only hold plain
  -- membership of service_role, such as PostgREST's authenticator, are not concerned.
  -- Superusers (whose access PostgreSQL cannot restrict) and the executor itself are excluded.
  -- This check is deliberately conservative: a role whose membership chain is not inheritable
  -- and has no SET (and so probably cannot complete a GRANT) is refused as well. Nothing is
  -- revoked here: the migration fails, naming the roles, and the operator decides.
  SELECT pg_catalog.string_agg(r.rolname, ', ' ORDER BY r.rolname)
    INTO v_unexpected
    FROM pg_catalog.pg_roles r
   WHERE NOT r.rolsuper
     AND r.rolname <> current_user
     AND pg_catalog.pg_has_role(r.oid, v_service, 'MEMBER WITH ADMIN OPTION');
  IF v_unexpected IS NOT NULL THEN
    RAISE EXCEPTION 'unexpected roles can administer service_role: %', v_unexpected;
  END IF;

  -- Distinct route, kept in addition: the executor's ADMIN OPTION can also be exercised by any
  -- role that can SET ROLE to the executor, directly or through a chain of memberships each
  -- granted with SET TRUE (the semantics of pg_has_role(..., 'SET'), documented for PostgreSQL
  -- 17). Such roles are refused unless they are superusers or the executor itself. This is
  -- about assuming the executor only: roles that can merely SET ROLE to service_role are not
  -- affected. It also covers an executor that holds no ADMIN OPTION itself, such as a superuser.
  SELECT pg_catalog.string_agg(r.rolname, ', ' ORDER BY r.rolname)
    INTO v_unexpected
    FROM pg_catalog.pg_roles r
   WHERE NOT r.rolsuper
     AND r.rolname <> current_user
     AND pg_catalog.pg_has_role(r.oid, current_user, 'SET');
  IF v_unexpected IS NOT NULL THEN
    RAISE EXCEPTION 'unexpected roles can SET ROLE to the migration executor %: %', current_user, v_unexpected;
  END IF;

  FOREACH v_role IN ARRAY ARRAY['service_role', 'anon', 'authenticated'] LOOP
    IF pg_catalog.pg_has_role(v_role, 'mma_agenda_identity_writer', 'MEMBER')
       OR pg_catalog.pg_has_role(v_role, 'mma_agenda_identity_writer', 'USAGE')
       OR pg_catalog.pg_has_role(v_role, 'mma_agenda_identity_writer', 'SET') THEN
      RAISE EXCEPTION 'role % can assume the dedicated identity writer role', v_role;
    END IF;
  END LOOP;
  IF EXISTS (
    SELECT 1
    FROM pg_catalog.pg_auth_members am
    JOIN pg_catalog.pg_roles member_role ON member_role.oid = am.member
    WHERE am.roleid = pg_catalog.to_regrole('mma_agenda_identity_writer')
      AND (member_role.rolname <> 'postgres' OR am.set_option)
  ) THEN
    RAISE EXCEPTION 'an unexpected or SET-capable membership remains on the dedicated identity writer role';
  END IF;
END
$identity_writer_final_state$;

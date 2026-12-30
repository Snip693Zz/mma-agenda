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
  private.source_lineages,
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

-- Temporary compatibility with main before PR #210: its older RPC still writes
-- lineage rows. After #210 is merged, remove source_lineages from the grant list
-- above and remove these two lineage policies; the pilot RPC rejects lineages.
CREATE POLICY mma_agenda_identity_writer_select
  ON private.source_lineages
  FOR SELECT TO mma_agenda_identity_writer USING (true);
CREATE POLICY mma_agenda_identity_writer_insert
  ON private.source_lineages
  FOR INSERT TO mma_agenda_identity_writer WITH CHECK (true);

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

-- PostgreSQL requires the new function owner to be settable and to have CREATE
-- on the function's schema at ownership-transfer time. In Supabase, postgres is
-- CREATEROLE but not superuser. PostgreSQL automatically gives a CREATEROLE user
-- an ADMIN membership in a role it creates, with SET FALSE. Add a separate,
-- explicitly self-granted SET membership for the ownership transfer, then revoke
-- only the temporary SET-capable membership. The function remains owned by the
-- dedicated NOLOGIN role and no application role may assume it.
GRANT USAGE, CREATE ON SCHEMA public TO mma_agenda_identity_writer;
GRANT mma_agenda_identity_writer TO postgres
  WITH SET TRUE, INHERIT FALSE GRANTED BY postgres;
ALTER FUNCTION public.record_identity_batch_v1(jsonb)
  OWNER TO mma_agenda_identity_writer;
REVOKE mma_agenda_identity_writer FROM postgres GRANTED BY postgres;
REVOKE CREATE ON SCHEMA public FROM mma_agenda_identity_writer;

-- The function runs with only the dedicated role's narrow table grants and
-- RLS policies. Its existing empty search_path and input validation are kept.
ALTER FUNCTION public.record_identity_batch_v1(jsonb) SECURITY DEFINER;
REVOKE ALL ON FUNCTION public.record_identity_batch_v1(jsonb)
  FROM PUBLIC, anon, authenticated;
GRANT EXECUTE ON FUNCTION public.record_identity_batch_v1(jsonb)
  TO service_role;

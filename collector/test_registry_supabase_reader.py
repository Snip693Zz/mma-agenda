"""Offline contract tests for the snapshot-backed Supabase registry reader."""
import unittest
from types import SimpleNamespace

from registry_supabase_reader import (
    DEFAULT_MAX_PAGES,
    MAX_PAGE_SIZE,
    SNAPSHOT_CREATE_RPC,
    SNAPSHOT_READ_RPC,
    RegistryReadError,
    SupabaseRegistryReader,
    reader_from_env,
)

COLLECTION_ID = "60000000-0000-0000-0000-000000000001"
SNAPSHOT_ID = "70000000-0000-0000-0000-000000000099"


def snapshot_meta(total=3):
    return {
        "snapshot_id": SNAPSHOT_ID,
        "collection_id": COLLECTION_ID,
        "created_at": "2026-12-28T10:00:00Z",
        "expires_at": "2026-12-28T10:15:00Z",
        "total_observations": total,
        "snapshot_version": 1,
    }


def row_page(offset, *, total=3, has_more=False, next_offset=None, observations=(),
             identity_links=(), source_lineages=(), resolution_decisions=(),
             resolution_decision_observations=(), context_included=None,
             snapshot_id=SNAPSHOT_ID):
    if context_included is None:
        context_included = offset == 0
    collection = {"collection_id": COLLECTION_ID, "source_id": "ufcalendar_rest", "status": "success"}
    return {
        "collection": collection,
        "observations": list(observations),
        "identity_links": list(identity_links),
        "source_lineages": list(source_lineages),
        "resolution_decisions": list(resolution_decisions),
        "resolution_decision_observations": list(resolution_decision_observations),
        "pagination": {
            "snapshot_id": snapshot_id, "limit": 2, "offset": offset,
            "total_observations": total, "next_offset": next_offset,
            "has_more": has_more, "context_included": context_included,
        },
    }


class FakeRpc:
    def __init__(self, client, name, params):
        self.client, self.name, self.params = client, name, params

    def execute(self):
        self.client.calls.append((self.name, self.params))
        item = self.client.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(data=item)


class FakeClient:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def rpc(self, name, params):
        return FakeRpc(self, name, params)


class RegistryReaderTests(unittest.TestCase):
    def test_reads_all_pages_from_one_snapshot(self):
        identity = {"source_id": "ufcalendar_rest", "entity_type": "event", "external_id": "3554", "organization_scope": "ufc", "decision_id": "id-1", "status": "verified"}
        client = FakeClient([
            snapshot_meta(3),
            row_page(0, total=3, has_more=True, next_offset=2,
                     observations=[{"observation_id": "obs-1"}, {"observation_id": "obs-2"}],
                     identity_links=[identity]),
            row_page(2, total=3, observations=[{"observation_id": "obs-3"}]),
        ])
        result = SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)
        self.assertEqual([x["observation_id"] for x in result["observations"]], ["obs-1", "obs-2", "obs-3"])
        self.assertEqual(result["identity_links"], [identity])
        self.assertEqual(result["pagination"]["pages_read"], 2)
        self.assertEqual(result["pagination"]["total_observations"], 3)
        self.assertEqual(result["pagination"]["snapshot_id"], SNAPSHOT_ID)
        self.assertEqual(client.calls, [
            (SNAPSHOT_CREATE_RPC, {"p_filter": {"collection_id": COLLECTION_ID}}),
            (SNAPSHOT_READ_RPC, {"p_filter": {"snapshot_id": SNAPSHOT_ID, "collection_id": COLLECTION_ID, "limit": 2, "offset": 0}}),
            (SNAPSHOT_READ_RPC, {"p_filter": {"snapshot_id": SNAPSHOT_ID, "collection_id": COLLECTION_ID, "limit": 2, "offset": 2}}),
        ])

    def test_rejects_conflicting_duplicate_rows_inside_snapshot(self):
        first = {"observation_id": "obs-1", "value": "a"}
        second = {"observation_id": "obs-1", "value": "b"}
        client = FakeClient([
            snapshot_meta(3),
            row_page(0, total=3, has_more=True, next_offset=2, observations=[first]),
            row_page(2, total=3, observations=[second, {"observation_id": "obs-3"}]),
        ])
        with self.assertRaisesRegex(RegistryReadError, "versions contradictoires"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_snapshot_id_change_between_pages(self):
        client = FakeClient([
            snapshot_meta(3),
            row_page(0, total=3, has_more=True, next_offset=2,
                     observations=[{"observation_id": "obs-1"}, {"observation_id": "obs-2"}]),
            row_page(2, total=3, snapshot_id="70000000-0000-0000-0000-000000000098",
                     observations=[{"observation_id": "obs-3"}]),
        ])
        with self.assertRaisesRegex(RegistryReadError, "changé de snapshot"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_context_on_nonfirst_page(self):
        client = FakeClient([
            snapshot_meta(3),
            row_page(0, total=3, has_more=True, next_offset=2,
                     observations=[{"observation_id": "obs-1"}, {"observation_id": "obs-2"}]),
            row_page(2, total=3, observations=[{"observation_id": "obs-3"}],
                     identity_links=[{"source_id": "unexpected", "entity_type": "event", "external_id": "1", "organization_scope": "ufc"}]),
        ])
        with self.assertRaisesRegex(RegistryReadError, "contexte complet"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_wrong_collection(self):
        page = row_page(0)
        page["collection"]["collection_id"] = "60000000-0000-0000-0000-000000000099"
        client = FakeClient([snapshot_meta(3), page])
        with self.assertRaisesRegex(RegistryReadError, "autre collecte"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_bad_pagination_metadata(self):
        page = row_page(0, has_more=True, next_offset=4)
        client = FakeClient([snapshot_meta(3), page])
        with self.assertRaisesRegex(RegistryReadError, "Curseur"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_incomplete_response(self):
        page = row_page(0)
        del page["source_lineages"]
        client = FakeClient([snapshot_meta(3), page])
        with self.assertRaisesRegex(RegistryReadError, "incomplète"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_page_limit_without_returning_partial_context(self):
        client = FakeClient([
            snapshot_meta(3),
            row_page(0, total=3, has_more=True, next_offset=2,
                     observations=[{"observation_id": "obs-1"}, {"observation_id": "obs-2"}]),
        ])
        with self.assertRaisesRegex(RegistryReadError, "maximal de pages"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2, max_pages=1)

    def test_rejects_total_count_mismatch(self):
        client = FakeClient([
            snapshot_meta(3),
            row_page(0, total=3, observations=[{"observation_id": "obs-1"}]),
        ])
        with self.assertRaisesRegex(RegistryReadError, "ne correspond pas"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_suppresses_transport_exception_details(self):
        secret = "sensitive-test-token"
        client = FakeClient([RuntimeError("request failed with " + secret)])
        with self.assertRaises(RegistryReadError) as caught:
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)
        self.assertNotIn(secret, str(caught.exception))

    def test_validates_uuid_and_page_bounds_before_rpc(self):
        client = FakeClient([])
        reader = SupabaseRegistryReader(client)
        for value in ("not-a-uuid", None):
            with self.assertRaises(ValueError):
                reader.read_resolver_context(value)
        for value in (0, MAX_PAGE_SIZE + 1, True):
            with self.assertRaises(ValueError):
                reader.read_resolver_context(COLLECTION_ID, page_size=value)
        for value in (0, DEFAULT_MAX_PAGES + 1, True):
            with self.assertRaises(ValueError):
                reader.read_resolver_context(COLLECTION_ID, max_pages=value)
        self.assertEqual(client.calls, [])

    def test_snapshot_creation_metadata_is_validated(self):
        client = FakeClient([dict(snapshot_meta(1), collection_id="not-a-uuid")])
        with self.assertRaisesRegex(RegistryReadError, "identifiant de snapshot"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID)

    def test_reader_from_env_requires_explicit_allowlist(self):
        calls = []
        factory = lambda url, key: calls.append((url, key)) or FakeClient([])
        local_url = "http://127.0.0.1:54321"
        base = {"SUPABASE_URL": local_url, "SUPABASE_SERVICE_ROLE_KEY": "secret"}
        with self.assertRaises(RegistryReadError):
            reader_from_env(base, client_factory=factory)
        with self.assertRaises(RegistryReadError):
            reader_from_env(dict(base, SUPABASE_ALLOWED_URLS="http://127.0.0.1:54322"), client_factory=factory)
        self.assertEqual(calls, [])
        reader = reader_from_env(dict(base, SUPABASE_ALLOWED_URLS=local_url), client_factory=factory)
        self.assertIsInstance(reader, SupabaseRegistryReader)
        self.assertEqual(calls, [(local_url, "secret")])

    def test_reader_from_env_sets_explicit_postgrest_bearer_token(self):
        calls = []
        client = FakeClient([])

        class FakePostgrest:
            def auth(self, token):
                calls.append(token)

        client.postgrest = FakePostgrest()
        local_url = "http://127.0.0.1:54321"
        env = {
            "SUPABASE_URL": local_url,
            "SUPABASE_ALLOWED_URLS": local_url,
            "SUPABASE_SERVICE_ROLE_KEY": "test-service-role-jwt",
        }

        reader = reader_from_env(env, client_factory=lambda url, key: client)
        self.assertIsInstance(reader, SupabaseRegistryReader)
        self.assertEqual(calls, ["test-service-role-jwt"])

    def test_reader_from_env_blocks_hosted_projects_without_second_opt_in(self):
        calls = []
        factory = lambda url, key: calls.append((url, key)) or FakeClient([])
        hosted = "https://disposable-project.supabase.co"
        env = {"SUPABASE_URL": hosted, "SUPABASE_ALLOWED_URLS": hosted, "SUPABASE_SERVICE_ROLE_KEY": "secret"}
        with self.assertRaisesRegex(RegistryReadError, "hébergé"):
            reader_from_env(env, client_factory=factory)
        self.assertEqual(calls, [])
        reader = reader_from_env(dict(env, SUPABASE_ALLOW_HOSTED_PROJECT="true"), client_factory=factory)
        self.assertIsInstance(reader, SupabaseRegistryReader)
        self.assertEqual(calls, [(hosted, "secret")])

    def test_reader_from_env_rejects_rest_url_on_another_origin(self):
        calls = []
        factory = lambda url, key: calls.append((url, key)) or FakeClient([])
        local_url = "http://127.0.0.1:54321"
        env = {
            "SUPABASE_URL": local_url,
            "SUPABASE_REST_URL": "http://127.0.0.2:54321",
            "SUPABASE_ALLOWED_URLS": local_url,
            "SUPABASE_SERVICE_ROLE_KEY": "secret",
        }
        with self.assertRaisesRegex(RegistryReadError, "hors de l'origine"):
            reader_from_env(env, client_factory=factory)
        self.assertEqual(calls, [])

    def test_reader_from_env_rejects_non_local_http(self):
        calls = []
        factory = lambda url, key: calls.append((url, key)) or FakeClient([])
        url = "http://example.test"
        with self.assertRaises(RegistryReadError):
            reader_from_env({"SUPABASE_URL": url, "SUPABASE_ALLOWED_URLS": url, "SUPABASE_SERVICE_ROLE_KEY": "secret"}, client_factory=factory)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()

"""Offline contract tests for the read-only Supabase registry client."""
import unittest
from types import SimpleNamespace

from registry_supabase_reader import (
    DEFAULT_MAX_PAGES,
    MAX_PAGE_SIZE,
    RegistryReadError,
    SupabaseRegistryReader,
    reader_from_env,
)

COLLECTION_ID = "60000000-0000-0000-0000-000000000001"


def row_page(offset, *, has_more=False, next_offset=None, observations=(), identity_links=()):
    collection = {"collection_id": COLLECTION_ID, "source_id": "ufcalendar_rest", "status": "success"}
    return {
        "collection": collection,
        "observations": list(observations),
        "identity_links": list(identity_links),
        "source_lineages": [],
        "resolution_decisions": [],
        "resolution_decision_observations": [],
        "pagination": {"limit": 2, "offset": offset, "next_offset": next_offset, "has_more": has_more},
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
    def test_reads_all_pages_and_deduplicates_context_rows(self):
        identity = {"source_id": "ufcalendar_rest", "entity_type": "event", "external_id": "3554", "organization_scope": "ufc", "decision_id": "id-1", "status": "verified"}
        client = FakeClient([
            row_page(0, has_more=True, next_offset=2,
                     observations=[{"observation_id": "obs-1"}, {"observation_id": "obs-2"}],
                     identity_links=[identity]),
            row_page(2, observations=[{"observation_id": "obs-3"}], identity_links=[identity]),
        ])
        result = SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)
        self.assertEqual([x["observation_id"] for x in result["observations"]], ["obs-1", "obs-2", "obs-3"])
        self.assertEqual(result["identity_links"], [identity])
        self.assertEqual(result["pagination"], {"page_size": 2, "pages_read": 2, "has_more": False})
        self.assertEqual(client.calls, [
            ("read_resolver_context_v1", {"p_filter": {"collection_id": COLLECTION_ID, "limit": 2, "offset": 0}}),
            ("read_resolver_context_v1", {"p_filter": {"collection_id": COLLECTION_ID, "limit": 2, "offset": 2}}),
        ])

    def test_rejects_conflicting_duplicate_rows(self):
        first = {"observation_id": "obs-1", "value": "a"}
        second = {"observation_id": "obs-1", "value": "b"}
        client = FakeClient([
            row_page(0, has_more=True, next_offset=2, observations=[first]),
            row_page(2, observations=[second]),
        ])
        with self.assertRaisesRegex(RegistryReadError, "versions contradictoires"):
            SupabaseRegistryReader(client).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_conflicting_current_identity_for_same_external_key(self):
        first = {"source_id": "ufcalendar_rest", "entity_type": "event", "external_id": "3554", "organization_scope": "ufc", "decision_id": "id-1", "status": "verified"}
        second = dict(first, decision_id="id-2", status="candidate")
        page1 = row_page(0, has_more=True, next_offset=2)
        page1["identity_links"] = [first]
        page2 = row_page(2)
        page2["identity_links"] = [second]
        with self.assertRaisesRegex(RegistryReadError, "versions contradictoires"):
            SupabaseRegistryReader(FakeClient([page1, page2])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_conflicting_current_lineage_for_same_logical_key(self):
        first = {"source_a_id": "official", "source_b_id": "ufcalendar_rest", "field_path": "event.date", "relationship": "independent"}
        second = dict(first, relationship="same_origin")
        page1 = row_page(0, has_more=True, next_offset=2)
        page1["source_lineages"] = [first]
        page2 = row_page(2)
        page2["source_lineages"] = [second]
        with self.assertRaisesRegex(RegistryReadError, "versions contradictoires"):
            SupabaseRegistryReader(FakeClient([page1, page2])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_conflicting_current_resolution_for_same_entity_field(self):
        first = {"canonical_entity_id": "entity-1", "field_path": "event.date", "decision_id": "decision-1", "value": "2026-12-01"}
        second = dict(first, decision_id="decision-2", value="2026-12-02")
        page1 = row_page(0, has_more=True, next_offset=2)
        page1["resolution_decisions"] = [first]
        page2 = row_page(2)
        page2["resolution_decisions"] = [second]
        with self.assertRaisesRegex(RegistryReadError, "versions contradictoires"):
            SupabaseRegistryReader(FakeClient([page1, page2])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_resolution_decision_observation_uses_sql_primary_key(self):
        first = {"decision_id": "decision-1", "observation_id": "obs-1", "relation": "selected", "position": 0}
        second = dict(first, relation="alternative", position=1)
        page1 = row_page(0, has_more=True, next_offset=2)
        page1["resolution_decision_observations"] = [first]
        page2 = row_page(2)
        page2["resolution_decision_observations"] = [second]
        with self.assertRaisesRegex(RegistryReadError, "versions contradictoires"):
            SupabaseRegistryReader(FakeClient([page1, page2])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_wrong_collection(self):
        page = row_page(0)
        page["collection"]["collection_id"] = "60000000-0000-0000-0000-000000000099"
        with self.assertRaisesRegex(RegistryReadError, "autre collecte"):
            SupabaseRegistryReader(FakeClient([page])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_collection_change_between_pages(self):
        first = row_page(0, has_more=True, next_offset=2)
        second = row_page(2)
        second["collection"]["status"] = "partial"
        with self.assertRaisesRegex(RegistryReadError, "changé pendant"):
            SupabaseRegistryReader(FakeClient([first, second])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_bad_pagination_metadata(self):
        page = row_page(0, has_more=True, next_offset=4)
        with self.assertRaisesRegex(RegistryReadError, "Curseur"):
            SupabaseRegistryReader(FakeClient([page])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_incomplete_response(self):
        page = row_page(0)
        del page["source_lineages"]
        with self.assertRaisesRegex(RegistryReadError, "incomplète"):
            SupabaseRegistryReader(FakeClient([page])).read_resolver_context(COLLECTION_ID, page_size=2)

    def test_rejects_page_limit_without_returning_partial_context(self):
        page = row_page(0, has_more=True, next_offset=2)
        with self.assertRaisesRegex(RegistryReadError, "maximal de pages"):
            SupabaseRegistryReader(FakeClient([page])).read_resolver_context(COLLECTION_ID, page_size=2, max_pages=1)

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

    def test_reader_from_env_rejects_non_local_http(self):
        calls = []
        factory = lambda url, key: calls.append((url, key)) or FakeClient([])
        url = "http://example.test"
        with self.assertRaises(RegistryReadError):
            reader_from_env({"SUPABASE_URL": url, "SUPABASE_ALLOWED_URLS": url, "SUPABASE_SERVICE_ROLE_KEY": "secret"}, client_factory=factory)
        self.assertEqual(calls, [])


if __name__ == "__main__":
    unittest.main()

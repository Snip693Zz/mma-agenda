"""Local PostgREST integration tests for the snapshot-backed registry reader.

These tests use only a disposable PostgreSQL database and a CI-only JWT.
They are skipped unless the dedicated integration flag is explicitly enabled.
"""
import base64
import hashlib
import hmac
import json
import os
import time
import unittest


from registry_supabase_reader import reader_from_env

COLLECTION_ID = "70000000-0000-0000-0000-000000000001"
JWT_SECRET = "mma-agenda-postgrest-ci-only-secret-2026"


def _b64url(value):
    return base64.urlsafe_b64encode(value).rstrip(b"=").decode("ascii")


def _jwt_for_role(role):
    now = int(time.time())
    header = _b64url(json.dumps({"alg": "HS256", "typ": "JWT"}, separators=(",", ":")).encode())
    payload = _b64url(json.dumps({
        "role": role,
        "iss": "supabase",
        "iat": now,
        "exp": now + 600,
    }, separators=(",", ":")).encode())
    signing_input = (header + "." + payload).encode("ascii")
    signature = hmac.new(JWT_SECRET.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return header + "." + payload + "." + _b64url(signature)


def _service_role_jwt():
    return _jwt_for_role("service_role")


def _anon_jwt():
    return _jwt_for_role("anon")


class RegistryPostgrestIntegrationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("MMA_AGENDA_POSTGREST_INTEGRATION") != "true":
            raise unittest.SkipTest("PostgREST integration is enabled only in its isolated CI step.")
        cls.url = os.environ.get("SUPABASE_URL", "").rstrip("/")
        if not cls.url:
            raise unittest.SkipTest("Local PostgREST URL is not configured.")
        cls.token = _service_role_jwt()
        cls.reader = reader_from_env({
            "SUPABASE_URL": cls.url,
            "SUPABASE_REST_URL": os.environ.get("SUPABASE_REST_URL", cls.url),
            "SUPABASE_ALLOWED_URLS": cls.url,
            "SUPABASE_SERVICE_ROLE_KEY": cls.token,
        })

    @classmethod
    def tearDownClass(cls):
        if getattr(cls, "reader", None) is not None:
            cls.reader.close()

    def test_service_role_jwt_can_execute_snapshot_rpc(self):
        import httpx

        response = httpx.post(
            self.url + "/rpc/create_resolver_context_snapshot_v1",
            headers={
                "Authorization": "Bearer " + self.token,
                "apikey": self.token,
            },
            json={"p_filter": {"collection_id": COLLECTION_ID}},
            timeout=10,
        )
        self.assertLess(
            response.status_code, 300,
            "Service-role JWT rejected by local PostgREST: HTTP %s %s"
            % (response.status_code, response.text[:500]),
        )

    def test_service_role_reads_a_consistent_snapshot_through_postgrest(self):
        context = self.reader.read_resolver_context(COLLECTION_ID, page_size=1)

        self.assertEqual(context["collection"]["collection_id"], COLLECTION_ID)
        self.assertEqual(context["collection"]["source_id"], "ufcalendar_rest")
        self.assertEqual(context["collection"]["source_kind"], "secondary")
        self.assertEqual(context["pagination"]["total_observations"], 2)
        self.assertEqual(context["pagination"]["pages_read"], 2)
        self.assertEqual(len(context["observations"]), 2)
        self.assertEqual(
            {row["observation_id"] for row in context["observations"]},
            {"snapshot-test-observation-1", "snapshot-test-observation-2"},
        )
        self.assertTrue(context["pagination"]["snapshot_id"])

    def test_anonymous_role_cannot_execute_snapshot_creation_rpc(self):
        import httpx

        anon_token = _anon_jwt()
        response = httpx.post(
            self.url + "/rpc/create_resolver_context_snapshot_v1",
            headers={
                "Authorization": "Bearer " + anon_token,
                "apikey": anon_token,
            },
            json={"p_filter": {"collection_id": COLLECTION_ID}},
            timeout=10,
        )
        self.assertIn(
            response.status_code, (401, 403, 404),
            "A real anon JWT must be rejected by the RPC ACL: HTTP %s %s"
            % (response.status_code, response.text[:500]),
        )


if __name__ == "__main__":
    unittest.main()

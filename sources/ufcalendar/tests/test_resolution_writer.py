"""Offline contract tests for the explicit resolution registry RPC writer."""
import unittest
from types import SimpleNamespace

from sources.ufcalendar.registry_writer import RegistryWriteError
from sources.ufcalendar.resolution_writer import (
    RESOLUTION_RPC_NAME,
    SupabaseResolutionRegistryWriter,
    build_resolution_rpc_batch,
)


REQUEST_ID = "40000000-0000-0000-0000-000000000051"
DECISION_ID = "40000000-0000-0000-0000-000000000052"
ENTITY_ID = "40000000-0000-0000-0000-000000000053"
OBSERVATION_ID = "fixture-observation-resolution-1"


def resolution_records():
    return {
        "decisions": [{
            "decision_id": DECISION_ID,
            "canonical_entity_id": ENTITY_ID,
            "field_path": "event.title",
            "status": "RESOLVED",
            "reliability": "NON_OFFICIAL_TO_CONFIRM",
            "resolved_value": "UFC Example",
            "reason_codes": ["SECONDARY_VALUE_SELECTED", "SOURCE_INDEPENDENCE_UNKNOWN"],
            "rule_version": "resolver-rules-0.1.0",
            "decided_at": "2027-01-02T00:00:00Z",
            "supersedes_decision_id": None,
        }],
        "decision_observations": [{
            "decision_id": DECISION_ID,
            "observation_id": OBSERVATION_ID,
            "relation": "selected",
            "position": 1,
        }],
        "skipped": [],
    }


def resolution_batch():
    return build_resolution_rpc_batch(resolution_records(), request_id=REQUEST_ID)


class FakeRpcCall:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error

    def execute(self):
        if self.error:
            raise self.error
        return SimpleNamespace(data=self.payload)


class FakeRpcClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload
        self.error = error
        self.calls = []

    def rpc(self, name, params):
        self.calls.append((name, params))
        return FakeRpcCall(self.payload, self.error)


class FakeSupabaseClient:
    def __init__(self, rpc_client):
        self.postgrest = rpc_client


class ResolutionRegistryWriterTests(unittest.TestCase):
    def test_batch_builder_wraps_only_rpc_fields(self):
        batch = build_resolution_rpc_batch(resolution_records(), request_id=REQUEST_ID)
        self.assertEqual(set(batch), {"request_id", "decisions", "decision_observations"})
        self.assertEqual(batch["request_id"], REQUEST_ID)
        self.assertNotIn("skipped", batch)

    def test_initialization_is_inert_and_explicit_call_uses_resolution_rpc(self):
        batch = resolution_batch()
        rpc = FakeRpcClient({
            "status": "recorded",
            "request_id": REQUEST_ID,
            "decisions": 1,
            "decision_observations": 1,
        })
        writer = SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc))
        self.assertEqual(rpc.calls, [])

        result = writer.record_resolution_batch(batch)

        self.assertEqual(result["status"], "recorded")
        self.assertEqual(rpc.calls, [(RESOLUTION_RPC_NAME, {"p_batch": batch})])

    def test_writer_accepts_idempotent_acknowledgement(self):
        batch = resolution_batch()
        rpc = FakeRpcClient({
            "status": "already_recorded",
            "request_id": REQUEST_ID,
            "decisions": 1,
            "decision_observations": 1,
        })
        result = SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(result["status"], "already_recorded")

    def test_builder_rejects_empty_decision_set(self):
        records = resolution_records()
        records["decisions"] = []
        with self.assertRaisesRegex(ValueError, "Aucune décision"):
            build_resolution_rpc_batch(records, request_id=REQUEST_ID)

    def test_writer_rejects_empty_decision_set_before_rpc(self):
        batch = resolution_batch()
        batch["decisions"] = []
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "au moins une décision"):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_writer_rejects_empty_reason_codes_before_rpc(self):
        batch = resolution_batch()
        batch["decisions"][0]["reason_codes"] = []
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "reason_codes"):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_writer_rejects_resolved_decision_without_selected_evidence(self):
        batch = resolution_batch()
        batch["decision_observations"] = []
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "observation selected"):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_writer_rejects_link_to_unknown_decision(self):
        batch = resolution_batch()
        batch["decision_observations"][0]["decision_id"] = "40000000-0000-0000-0000-000000000099"
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "décision absente"):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_writer_rejects_selected_link_for_non_resolved_decision(self):
        batch = resolution_batch()
        decision = batch["decisions"][0]
        decision["status"] = "CONFLICT"
        decision["reliability"] = None
        decision["resolved_value"] = None
        batch["decision_observations"][0]["relation"] = "selected"
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "non résolue"):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_writer_rejects_invalid_timestamp_before_rpc(self):
        batch = resolution_batch()
        batch["decisions"][0]["decided_at"] = "2027-01-02"
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "RFC 3339"):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_writer_rejects_inconsistent_acknowledgement(self):
        batch = resolution_batch()
        rpc = FakeRpcClient({
            "status": "recorded",
            "request_id": REQUEST_ID,
            "decisions": True,
            "decision_observations": 1,
        })
        with self.assertRaises(RegistryWriteError):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)

    def test_writer_sanitizes_sdk_errors(self):
        rpc = FakeRpcClient(error=RuntimeError("sensitive request header"))
        with self.assertRaisesRegex(RegistryWriteError, "Échec de l'écriture des décisions") as raised:
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(resolution_batch())
        self.assertNotIn("sensitive request header", str(raised.exception))


    def test_writer_rejects_unhashable_relation_before_rpc(self):
        batch = resolution_batch()
        batch["decision_observations"][0]["relation"] = ["selected"]
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "relation"):
            SupabaseResolutionRegistryWriter(FakeSupabaseClient(rpc)).record_resolution_batch(batch)
        self.assertEqual(rpc.calls, [])

if __name__ == "__main__":
    unittest.main()

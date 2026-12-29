"""Offline tests for the explicit UFCalendar registry RPC writer."""
import unittest
from types import SimpleNamespace

from sources.ufcalendar.registry_writer import (
    RPC_NAME,
    RegistryWriteError,
    SupabaseSourceRegistryWriter,
)

COLLECTION_ID = "40000000-0000-0000-0000-000000000031"


def source_batch():
    collection = {
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
    }
    observation = {
        "observation_id": "fixture-observation-1",
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
    }
    return {"collection": collection, "observations": [observation]}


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


class UFCalendarRegistryWriterTests(unittest.TestCase):
    def test_initialization_is_inert_and_explicit_call_uses_phase_one_rpc(self):
        batch = source_batch()
        rpc = FakeRpcClient({
            "status": "recorded",
            "collection_id": COLLECTION_ID,
            "observations": 1,
        })
        writer = SupabaseSourceRegistryWriter(FakeSupabaseClient(rpc))
        self.assertEqual(rpc.calls, [])

        result = writer.record_source_batch(batch)

        self.assertEqual(result["status"], "recorded")
        self.assertEqual(rpc.calls, [(RPC_NAME, {"p_batch": batch})])

    def test_idempotent_acknowledgement_is_accepted(self):
        rpc = FakeRpcClient({
            "status": "already_recorded",
            "collection_id": COLLECTION_ID,
            "observations": 1,
        })
        result = SupabaseSourceRegistryWriter(FakeSupabaseClient(rpc)).record_source_batch(source_batch())
        self.assertEqual(result["status"], "already_recorded")

    def test_invalid_batch_is_rejected_before_rpc(self):
        rpc = FakeRpcClient({
            "status": "recorded",
            "collection_id": COLLECTION_ID,
            "observations": 1,
        })
        batch = source_batch()
        batch["observations"][0]["collection_id"] = "another-collection"
        writer = SupabaseSourceRegistryWriter(FakeSupabaseClient(rpc))
        with self.assertRaises(ValueError):
            writer.record_source_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_inconsistent_acknowledgement_is_rejected(self):
        rpc = FakeRpcClient({
            "status": "recorded",
            "collection_id": COLLECTION_ID,
            "observations": 2,
        })
        writer = SupabaseSourceRegistryWriter(FakeSupabaseClient(rpc))
        with self.assertRaises(RegistryWriteError):
            writer.record_source_batch(source_batch())

    def test_sdk_errors_are_sanitized(self):
        rpc = FakeRpcClient(error=RuntimeError("sensitive request header"))
        writer = SupabaseSourceRegistryWriter(FakeSupabaseClient(rpc))
        with self.assertRaisesRegex(RegistryWriteError, "Échec de l'écriture") as raised:
            writer.record_source_batch(source_batch())
        self.assertNotIn("sensitive request header", str(raised.exception))


if __name__ == "__main__":
    unittest.main()

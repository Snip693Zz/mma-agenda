"""Offline tests for the explicit UFCalendar registry RPC writer."""
import unittest
from types import SimpleNamespace

from sources.ufcalendar.registry_writer import (
    RPC_NAME,
    RegistryWriteError,
    SupabaseSourceRegistryWriter,
    SupabaseIdentityRegistryWriter,
    IDENTITY_RPC_NAME,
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


def identity_batch():
    request_id = "40000000-0000-0000-0000-000000000041"
    canonical_id = "40000000-0000-0000-0000-000000000042"
    return {
        "request_id": request_id,
        "entities": [{"id": canonical_id, "entity_type": "event"}],
        "identity_links": [{
            "decision_id": "40000000-0000-0000-0000-000000000043",
            "source_id": "ufcalendar_rest",
            "entity_type": "event",
            "external_id": "3554",
            "organization_scope": "ufc",
            "canonical_entity_id": canonical_id,
            "status": "candidate",
            "basis": "provider_stable_identifier_candidate",
            "evidence": {
                "kind": "source_record_observation",
                "reference": "fixture:ufcalendar:event:3554",
                "references": ["fixture:ufcalendar:event:3554"],
                "observation_ids": ["fixture-observation-1"],
                "source_id": "ufcalendar_rest",
                "external_id": "3554",
                "organization_scope": "ufc",
            },
            "rule_version": "ufcalendar-source-identity-candidates-v1",
            "decided_at": "2026-12-30T10:00:00Z",
            "supersedes_decision_id": None,
        }],
        "source_lineages": [],
    }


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


    def test_identity_writer_initialization_is_inert_and_explicit_call_uses_phase_two_rpc(self):
        batch = identity_batch()
        rpc = FakeRpcClient({
            "status": "recorded",
            "request_id": batch["request_id"],
            "entities": 1,
            "identity_links": 1,
            "source_lineages": 0,
        })
        writer = SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc))
        self.assertEqual(rpc.calls, [])

        result = writer.record_identity_batch(batch)

        self.assertEqual(result["status"], "recorded")
        self.assertEqual(rpc.calls, [(IDENTITY_RPC_NAME, {"p_batch": batch})])

    def test_identity_writer_accepts_idempotent_acknowledgement(self):
        batch = identity_batch()
        rpc = FakeRpcClient({
            "status": "already_recorded",
            "request_id": batch["request_id"],
            "entities": 1,
            "identity_links": 1,
            "source_lineages": 0,
        })
        result = SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(batch)
        self.assertEqual(result["status"], "already_recorded")

    def test_identity_writer_rejects_malformed_payload_before_rpc(self):
        batch = identity_batch()
        batch["skipped"] = []
        rpc = FakeRpcClient({})
        writer = SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc))
        with self.assertRaisesRegex(ValueError, "exactement"):
            writer.record_identity_batch(batch)
        self.assertEqual(rpc.calls, [])



    def test_identity_writer_blocks_fighter_ids_until_provider_scope_is_confirmed(self):
        batch = identity_batch()
        batch["identity_links"][0]["entity_type"] = "fighter"
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "combattants restent bloquées"):
            SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_identity_writer_rejects_out_of_pilot_source_and_scope(self):
        for field, value in (("source_id", "another_source"), ("organization_scope", "bkfc")):
            with self.subTest(field=field):
                batch = identity_batch()
                batch["identity_links"][0][field] = value
                rpc = FakeRpcClient({})
                with self.assertRaises(ValueError):
                    SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(batch)
                self.assertEqual(rpc.calls, [])

    def test_identity_writer_never_accepts_verified_links(self):
        batch = identity_batch()
        batch["identity_links"][0]["status"] = "verified"
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "rester candidate"):
            SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_identity_writer_rejects_unhashable_enum_values_before_rpc(self):
        for field, value in (("entity_type", ["event"]), ("status", ["candidate"])):
            with self.subTest(field=field):
                batch = identity_batch()
                batch["identity_links"][0][field] = value
                rpc = FakeRpcClient({})
                with self.assertRaises(ValueError):
                    SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(batch)
                self.assertEqual(rpc.calls, [])

    def test_identity_writer_rejects_duplicate_entities_before_rpc(self):
        batch = identity_batch()
        batch["entities"].append(dict(batch["entities"][0]))
        rpc = FakeRpcClient({})
        with self.assertRaisesRegex(ValueError, "dupliqué"):
            SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(batch)
        self.assertEqual(rpc.calls, [])

    def test_identity_writer_rejects_inconsistent_acknowledgement(self):
        batch = identity_batch()
        rpc = FakeRpcClient({
            "status": "recorded",
            "request_id": batch["request_id"],
            "entities": 1,
            "identity_links": True,
            "source_lineages": 0,
        })
        with self.assertRaises(RegistryWriteError):
            SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(batch)

    def test_identity_writer_sanitizes_sdk_errors(self):
        rpc = FakeRpcClient(error=RuntimeError("sensitive request header"))
        with self.assertRaisesRegex(RegistryWriteError, "Échec de l'écriture des identités") as raised:
            SupabaseIdentityRegistryWriter(FakeSupabaseClient(rpc)).record_identity_batch(identity_batch())
        self.assertNotIn("sensitive request header", str(raised.exception))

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

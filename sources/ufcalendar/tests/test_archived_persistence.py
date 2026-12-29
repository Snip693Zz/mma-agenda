"""Offline tests for the archived UFCalendar persistence preparation."""
import copy
import unittest

from sources.ufcalendar.persist_archived_report import ArchivedReportError, build_batch_from_report
from collector.ufcalendar_archived_registry_persist import (
    EXPECTED_PROJECT_URL,
    persist_and_verify,
)
from sources.ufcalendar.registry_writer import RegistryWriteError
from types import SimpleNamespace

COLLECTION_ID = "d3587564-4bb5-4c00-a2b5-537c39b0d7dd"


def observation(observation_id, field_path, *, kind="field_value", entity="event", external_id="42", normalized="UFC event"):
    return {
        "observation_id": observation_id, "observation_kind": kind,
        "source_record_id": "event:" + external_id, "collection_id": COLLECTION_ID,
        "contract_version": "1.0-draft", "source_id": "ufcalendar_rest",
        "source_kind": "secondary", "entity_type": entity, "external_id": external_id,
        "local_entity_id": None, "parent_external_ids": {"event": external_id},
        "organization_scope": "UFC", "organization_code": "UFC",
        "field_path": field_path, "source_field_path": "data[]." + field_path,
        "value": {"raw": normalized, "normalized": normalized, "state": "value"},
        "observed_at": "2026-12-28T22:52:31.719840+00:00", "source_updated_at": None,
        "evidence": {"url": "https://api.ufcalendar.com/v1/events",
                     "reference": "ufcalendar_rest:event:" + external_id,
                     "locator": "data[]." + field_path},
    }


def fixture_report():
    title = observation("event-title-42", "event.title")
    sport = observation("event-sport-42", "event.sport", normalized="mma")
    relation = observation(
        "fighter-redirect-42", "fighter.identity_redirect",
        kind="entity_relation", entity="fighter", external_id="314521",
        normalized={"source_external_id": "314521", "target_external_id": "33100"},
    )
    relation["source_record_id"] = "2422"
    relation["parent_external_ids"] = {"event": "42", "fight": "95694"}
    relation["evidence"] = {
        "url": "https://api.ufcalendar.com/v1/changes",
        "reference": "ufcalendar_rest:change:2422",
        "locator": "data[].after.merged_from_id+merged_into_id",
    }
    collection = {
        "collection_id": COLLECTION_ID, "source_id": "ufcalendar_rest",
        "source_kind": "secondary", "contract_version": "1.0-draft",
        "connector_version": "ufcalendar-rest",
        "started_at": "2026-12-28T22:52:31.719840+00:00",
        "finished_at": "2026-12-28T22:52:31.719840+00:00",
        "status": "partial", "coverage": "partial",
        "scope": {"organizations": ["UFC"], "entity_types": ["event", "fighter"],
                  "fields_requested": ["event.title", "event.sport", "fighter.identity_redirect"]},
        "field_coverage": {
            "event": {
                "event.title": {"state": "returned", "basis": "response_payload", "evidence": {"reference": "event:42", "locator": "data[].title"}},
                "event.sport": {"state": "returned", "basis": "response_payload", "evidence": {"reference": "event:42", "locator": "data[].sport"}},
            },
            "fighter": {
                "fighter.identity_redirect": {"state": "returned", "basis": "response_payload", "evidence": {"reference": "change:2422", "locator": "data[].after"}},
            },
        },
        "coverage_note": "Pilote partiel.",
        "counters": {"received": 1, "parsed": 1, "retained": 1, "rejected": 0,
                     "field_observations": 2, "entity_relation_observations": 1, "observations": 3},
        "pagination": {"pages_read": {"events": 1}, "truncated": [], "not_fetched": 0},
        "errors": [], "warnings": [], "metadata": {},
    }
    return {
        "pilot": "ufcalendar_rest", "database_writes": False, "automatic_publication": False,
        "generated_at": "2026-12-28T22:52:31.719840+00:00", "as_of": "2026-12-28",
        "ufcalendar": {"relation_collection_id": COLLECTION_ID,
                       "field_collections": [collection], "field_observations": [title, sport],
                       "entity_relation_observations": [relation]},
    }


class ArchivedUFCalendarPersistenceTests(unittest.TestCase):
    def test_builds_canonical_batch_and_preserves_explicit_relation(self):
        batch, summary = build_batch_from_report(fixture_report())
        self.assertEqual(batch["collection"]["collection_id"], COLLECTION_ID)
        self.assertEqual(len(batch["observations"]), 2)
        self.assertEqual({row["observation_kind"] for row in batch["observations"]},
                         {"field_value", "entity_relation"})
        relation = next(row for row in batch["observations"] if row["observation_kind"] == "entity_relation")
        self.assertEqual(relation["field_path"], "fighter.identity_redirect")
        self.assertIsNone(relation["local_entity_id"])
        self.assertEqual(batch["collection"]["counters"]["observations"], 2)
        self.assertEqual(batch["collection"]["counters"]["field_observations"], 1)
        self.assertEqual(summary["side_effects"]["external_api_calls_during_this_run"], 0)

    def test_duplicate_observation_id_stops_before_batch_creation(self):
        report = fixture_report()
        report["ufcalendar"]["field_observations"][1]["observation_id"] = (
            report["ufcalendar"]["field_observations"][0]["observation_id"]
        )
        with self.assertRaises(ArchivedReportError):
            build_batch_from_report(report)

    def test_non_null_local_identity_stops_before_batch_creation(self):
        report = fixture_report()
        report["ufcalendar"]["entity_relation_observations"][0]["local_entity_id"] = "123"
        with self.assertRaises(ArchivedReportError):
            build_batch_from_report(report)

    def test_unexpected_unmapped_field_stops_instead_of_silently_dropping_it(self):
        report = fixture_report()
        extra = copy.deepcopy(report["ufcalendar"]["field_observations"][0])
        extra["observation_id"] = "event-place-42"
        extra["field_path"] = "event.place"
        report["ufcalendar"]["field_observations"].append(extra)
        counters = report["ufcalendar"]["field_collections"][0]["counters"]
        counters["field_observations"] += 1
        counters["observations"] += 1
        report["ufcalendar"]["field_collections"][0]["scope"]["fields_requested"].append("event.place")
        with self.assertRaises(ArchivedReportError):
            build_batch_from_report(report)


class FakeRpcCall:
    def __init__(self, data=None, error=None):
        self.data = data
        self.error = error

    def execute(self):
        if self.error:
            raise self.error
        return SimpleNamespace(data=self.data)


class FakePersistenceClient:
    def __init__(self, batch, *, read_data=None, write_error=None, read_error=None, receipt=None):
        self.batch = batch
        self.read_data = read_data if read_data is not None else {
            "collection": copy.deepcopy(batch["collection"]),
            "observations": copy.deepcopy(batch["observations"]),
            "identity_links": [],
            "source_lineages": [],
            "resolution_decisions": [],
            "resolution_decision_observations": [],
            "pagination": {"has_more": False},
        }
        self.write_error = write_error
        self.read_error = read_error
        self.receipt = receipt or {
            "status": "recorded",
            "collection_id": batch["collection"]["collection_id"],
            "observations": len(batch["observations"]),
        }
        self.calls = []

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == "record_source_batch_v1":
            return FakeRpcCall(self.receipt, self.write_error)
        if name == "read_resolver_context_v1":
            return FakeRpcCall(self.read_data, self.read_error)
        raise AssertionError("Unexpected RPC: " + name)


def minimal_batch():
    collection = {
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
        "connector_version": "ufcalendar-rest",
        "started_at": "2026-12-28T22:52:31.719840+00:00",
        "finished_at": "2026-12-28T22:52:31.719840+00:00",
        "status": "partial",
        "coverage": "partial",
    }
    row = {
        "observation_id": "event-title-42",
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
        "observed_at": "2026-12-28T22:52:31.719840+00:00",
        "source_updated_at": None,
        "field_path": "event.title",
        "observation_kind": "field_value",
        "local_entity_id": None,
    }
    return {"collection": collection, "observations": [row]}


class ArchivedUFCalendarWriterTests(unittest.TestCase):
    def setUp(self):
        self.batch = minimal_batch()
        self.env = {
            "SUPABASE_URL": EXPECTED_PROJECT_URL,
            "SUPABASE_SERVICE_ROLE_KEY": "test-only-placeholder",
        }

    def test_missing_or_unexpected_configuration_stops_before_client_creation(self):
        for env in (
            {},
            {"SUPABASE_URL": EXPECTED_PROJECT_URL},
            {"SUPABASE_URL": "https://wrong-project.supabase.co", "SUPABASE_SERVICE_ROLE_KEY": "x"},
        ):
            created = []
            with self.assertRaises(RuntimeError):
                persist_and_verify(
                    self.batch, env,
                    create_client=lambda *args: created.append(args),
                )
            self.assertEqual(created, [])

    def test_client_initialization_failure_is_reported_as_no_write(self):
        states = []
        with self.assertRaisesRegex(RuntimeError, "aucune écriture tentée"):
            persist_and_verify(
                self.batch, self.env,
                create_client=lambda *args: (_ for _ in ()).throw(RuntimeError("private detail")),
                on_progress=states.append,
            )
        self.assertEqual(states[-1]["status"], "client_initialization_failed")
        self.assertFalse(states[-1]["write_attempted"])

    def test_rpc_write_failure_is_marked_uncertain_and_never_retried(self):
        client = FakePersistenceClient(self.batch, write_error=RuntimeError("private detail"))
        states = []
        with self.assertRaisesRegex(RuntimeError, "résultat est incertain"):
            persist_and_verify(
                self.batch, self.env, create_client=lambda *args: client,
                on_progress=states.append,
            )
        self.assertEqual([call[0] for call in client.calls], ["record_source_batch_v1"])
        self.assertEqual(states[-1]["status"], "write_outcome_uncertain")
        self.assertTrue(states[-1]["manual_check_required"])

    def test_invalid_acknowledgement_is_marked_uncertain(self):
        client = FakePersistenceClient(
            self.batch, receipt={"status": "recorded", "collection_id": COLLECTION_ID, "observations": 99}
        )
        states = []
        with self.assertRaises(RuntimeError):
            persist_and_verify(
                self.batch, self.env, create_client=lambda *args: client,
                on_progress=states.append,
            )
        self.assertEqual(states[-1]["status"], "write_outcome_uncertain")
        self.assertEqual(len(client.calls), 1)

    def test_read_failure_after_acknowledgement_requires_manual_check(self):
        client = FakePersistenceClient(self.batch, read_error=RuntimeError("private detail"))
        states = []
        with self.assertRaisesRegex(RuntimeError, "écriture a été acceptée"):
            persist_and_verify(
                self.batch, self.env, create_client=lambda *args: client,
                on_progress=states.append,
            )
        self.assertEqual(states[-1]["status"], "verification_failed")
        self.assertTrue(states[-1]["manual_check_required"])
        self.assertEqual([call[0] for call in client.calls], [
            "record_source_batch_v1", "read_resolver_context_v1"
        ])

    def test_divergent_readback_fails_verification(self):
        read_data = {
            "collection": copy.deepcopy(self.batch["collection"]),
            "observations": copy.deepcopy(self.batch["observations"]),
            "identity_links": [], "source_lineages": [],
            "resolution_decisions": [], "resolution_decision_observations": [],
            "pagination": {"has_more": False},
        }
        read_data["observations"][0]["field_path"] = "event.date"
        client = FakePersistenceClient(self.batch, read_data=read_data)
        states = []
        with self.assertRaises(RuntimeError):
            persist_and_verify(
                self.batch, self.env, create_client=lambda *args: client,
                on_progress=states.append,
            )
        self.assertEqual(states[-1]["status"], "verification_failed")

    def test_interruption_after_write_attempt_is_marked_unknown_and_requires_manual_check(self):
        client = FakePersistenceClient(self.batch)
        states = []

        def interrupt_after_attempt(state):
            states.append(state)
            if state["status"] == "write_attempted":
                raise KeyboardInterrupt("simulated runner interruption")

        with self.assertRaises(KeyboardInterrupt):
            persist_and_verify(
                self.batch, self.env, create_client=lambda *args: client,
                on_progress=interrupt_after_attempt,
            )

        self.assertEqual(len(states), 1)
        self.assertEqual(states[0]["status"], "write_attempted")
        self.assertTrue(states[0]["write_attempted"])
        self.assertTrue(states[0]["manual_check_required"])
        self.assertEqual(client.calls, [])

    def test_exact_readback_and_receipt_are_accepted(self):
        client = FakePersistenceClient(self.batch)
        states = []
        result = persist_and_verify(
            self.batch, self.env, create_client=lambda *args: client,
            on_progress=states.append,
        )
        self.assertEqual(result["verification"]["status"], "verified")
        self.assertEqual(states[-1]["status"], "verified")
        self.assertEqual(len(client.calls), 2)



if __name__ == "__main__":
    unittest.main()

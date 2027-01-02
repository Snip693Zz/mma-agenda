"""Offline tests for the explicit UFCalendar registry-resolution coordinator."""
import unittest

from collector.ufcalendar_registry_resolution_coordinator import (
    RegistryPipelineError,
    UFCalendarRegistryResolutionCoordinator,
)


COLLECTION_ID = "40000000-0000-0000-0000-000000000001"
IDENTITY_REQUEST_ID = "40000000-0000-0000-0000-000000000002"
RESOLUTION_REQUEST_ID = "40000000-0000-0000-0000-000000000003"
OBSERVED_AT = "2027-01-02T00:00:00Z"


def context():
    collection = {
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
        "connector_version": "ufcalendar-rest",
        "started_at": OBSERVED_AT,
        "finished_at": OBSERVED_AT,
        "status": "partial",
        "coverage": "partial",
        "scope": {"organizations": ["UFC"]},
        "field_coverage": {},
        "coverage_note": None,
        "counters": {},
        "pagination": {},
        "errors": [],
        "warnings": [],
        "metadata": {},
    }
    observations = []
    for field_path, value in (("event.title", "UFC Example"), ("event.date", "2027-01-15")):
        observations.append({
            "observation_id": "obs-" + field_path,
            "collection_id": COLLECTION_ID,
            "observation_kind": "field_value",
            "source_record_id": "3554",
            "contract_version": "1.0-draft",
            "source_id": "ufcalendar_rest",
            "source_kind": "secondary",
            "entity_type": "event",
            "external_id": "3554",
            "organization_scope": "ufc",
            "parent_external_ids": {},
            "local_entity_id": None,
            "field_path": field_path,
            "source_field_path": field_path,
            "raw_value": value,
            "normalized_value": value,
            "value_state": "value",
            "observed_at": OBSERVED_AT,
            "source_updated_at": None,
            "evidence": {"reference": "https://ufcalendar.com/events/3554"},
            "extra": {},
        })
    return {
        "collection": collection,
        "observations": observations,
        "identity_links": [],
        "source_lineages": [],
        "resolution_decisions": [],
        "resolution_decision_observations": [],
    }


class FakeReader:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def read_resolver_context(self, collection_id):
        self.calls.append(collection_id)
        return self.payload


class FakeIdentityWriter:
    def __init__(self):
        self.batches = []

    def record_identity_batch(self, batch):
        self.batches.append(batch)
        return {"status": "recorded", "identity_links": len(batch["identity_links"])}


class FakeResolutionWriter:
    def __init__(self):
        self.batches = []

    def record_resolution_batch(self, batch):
        self.batches.append(batch)
        return {
            "status": "recorded",
            "request_id": batch["request_id"],
            "decisions": len(batch["decisions"]),
            "decision_observations": len(batch["decision_observations"]),
        }


def verified_context():
    payload = context()
    payload["identity_links"] = [{
        "source_id": "ufcalendar_rest",
        "entity_type": "event",
        "external_id": "3554",
        "organization_scope": "ufc",
        "canonical_entity_id": "50000000-0000-0000-0000-000000000001",
        "status": "verified",
        "basis": "stable_external_id_mapping",
        "evidence": {
            "kind": "provider_attribution",
            "reference": "https://ufcalendar.com/events/3554",
            "observed_at": OBSERVED_AT,
        },
    }]
    return payload


class CoordinatorTests(unittest.TestCase):
    def setUp(self):
        self.reader = FakeReader(context())
        self.writer = FakeIdentityWriter()
        self.coordinator = UFCalendarRegistryResolutionCoordinator(
            self.reader, identity_writer=self.writer
        )

    def prepare(self):
        return self.coordinator.prepare(
            COLLECTION_ID,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            decided_at=OBSERVED_AT,
        )

    def test_prepare_reads_once_and_never_writes(self):
        plan = self.prepare()
        self.assertEqual(self.reader.calls, [COLLECTION_ID])
        self.assertEqual(self.writer.batches, [])
        self.assertFalse(plan["write_performed"])
        self.assertFalse(plan["publication_performed"])
        self.assertEqual(len(plan["identity_batch"]["identity_links"]), 1)
        self.assertEqual(plan["identity_batch"]["identity_links"][0]["status"], "candidate")
        self.assertEqual(plan["resolution_records"]["decisions"], [])
        self.assertIsNone(plan["resolution_batch"])
        self.assertEqual(
            plan["resolution_records"]["skipped"],
            [
                {"field_path": "event.date", "reason": "CANONICAL_ID_NOT_VERIFIED"},
                {"field_path": "event.title", "reason": "CANONICAL_ID_NOT_VERIFIED"},
            ],
        )

    def test_identity_write_requires_explicit_method_call(self):
        plan = self.prepare()
        receipt = self.coordinator.persist_identity_candidates(plan)
        self.assertEqual(receipt["status"], "recorded")
        self.assertEqual(len(self.writer.batches), 1)
        self.assertTrue(plan["write_performed"])
        self.assertTrue(all(
            row["status"] == "candidate"
            for row in self.writer.batches[0]["identity_links"]
        ))
        with self.assertRaises(RegistryPipelineError):
            self.coordinator.persist_identity_candidates(plan)
        self.assertEqual(len(self.writer.batches), 1)

    def test_modified_identity_batch_is_rejected_before_writer_call(self):
        plan = self.prepare()
        plan["identity_batch"]["identity_links"][0]["external_id"] = "attacker-controlled"
        with self.assertRaisesRegex(RegistryPipelineError, "modifié depuis sa préparation"):
            self.coordinator.persist_identity_candidates(plan)
        self.assertEqual(self.writer.batches, [])

    def test_plan_from_another_instance_is_rejected(self):
        plan = self.prepare()
        other = UFCalendarRegistryResolutionCoordinator(
            self.reader, identity_writer=self.writer
        )
        with self.assertRaisesRegex(RegistryPipelineError, "pas été préparé par cette instance"):
            other.persist_identity_candidates(plan)
        self.assertEqual(self.writer.batches, [])

    def test_missing_writer_fails_closed(self):
        coordinator = UFCalendarRegistryResolutionCoordinator(self.reader)
        plan = coordinator.prepare(
            COLLECTION_ID,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            decided_at=OBSERVED_AT,
        )
        with self.assertRaises(RegistryPipelineError):
            coordinator.persist_identity_candidates(plan)

    def test_invalid_context_fails_closed(self):
        coordinator = UFCalendarRegistryResolutionCoordinator(FakeReader({"observations": []}))
        with self.assertRaises(RegistryPipelineError):
            coordinator.prepare(
                COLLECTION_ID,
                identity_request_id=IDENTITY_REQUEST_ID,
                resolution_request_id=RESOLUTION_REQUEST_ID,
                decided_at=OBSERVED_AT,
            )


    def test_verified_resolution_batch_is_prepared_but_not_written_automatically(self):
        reader = FakeReader(verified_context())
        writer = FakeResolutionWriter()
        coordinator = UFCalendarRegistryResolutionCoordinator(
            reader, resolution_writer=writer
        )
        plan = coordinator.prepare(
            COLLECTION_ID,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            decided_at=OBSERVED_AT,
        )

        self.assertEqual(len(plan["resolution_batch"]["decisions"]), 2)
        self.assertEqual(len(plan["resolution_batch"]["decision_observations"]), 2)
        self.assertEqual(writer.batches, [])
        self.assertFalse(plan["write_performed"])
        self.assertFalse(plan["resolution_write_performed"])

    def test_resolution_write_requires_explicit_method_and_is_single_use(self):
        reader = FakeReader(verified_context())
        writer = FakeResolutionWriter()
        coordinator = UFCalendarRegistryResolutionCoordinator(
            reader, resolution_writer=writer
        )
        plan = coordinator.prepare(
            COLLECTION_ID,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            decided_at=OBSERVED_AT,
        )

        receipt = coordinator.persist_resolution_decisions(plan)

        self.assertEqual(receipt["status"], "recorded")
        self.assertEqual(len(writer.batches), 1)
        self.assertTrue(plan["write_performed"])
        self.assertTrue(plan["resolution_write_performed"])
        with self.assertRaises(RegistryPipelineError):
            coordinator.persist_resolution_decisions(plan)
        self.assertEqual(len(writer.batches), 1)

    def test_modified_resolution_batch_is_rejected_before_writer_call(self):
        reader = FakeReader(verified_context())
        writer = FakeResolutionWriter()
        coordinator = UFCalendarRegistryResolutionCoordinator(
            reader, resolution_writer=writer
        )
        plan = coordinator.prepare(
            COLLECTION_ID,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            decided_at=OBSERVED_AT,
        )
        plan["resolution_batch"]["decisions"][0]["resolved_value"] = "tampered"

        with self.assertRaisesRegex(RegistryPipelineError, "modifié depuis sa préparation"):
            coordinator.persist_resolution_decisions(plan)
        self.assertEqual(writer.batches, [])

    def test_resolution_plan_from_another_instance_is_rejected(self):
        reader = FakeReader(verified_context())
        writer = FakeResolutionWriter()
        coordinator = UFCalendarRegistryResolutionCoordinator(
            reader, resolution_writer=writer
        )
        plan = coordinator.prepare(
            COLLECTION_ID,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            decided_at=OBSERVED_AT,
        )
        other = UFCalendarRegistryResolutionCoordinator(
            reader, resolution_writer=writer
        )

        with self.assertRaisesRegex(RegistryPipelineError, "pas été préparé par cette instance"):
            other.persist_resolution_decisions(plan)
        self.assertEqual(writer.batches, [])

    def test_resolution_write_without_injected_writer_fails_closed(self):
        reader = FakeReader(verified_context())
        coordinator = UFCalendarRegistryResolutionCoordinator(reader)
        plan = coordinator.prepare(
            COLLECTION_ID,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            decided_at=OBSERVED_AT,
        )
        with self.assertRaisesRegex(RegistryPipelineError, "Aucun writer de décisions"):
            coordinator.persist_resolution_decisions(plan)

if __name__ == "__main__":
    unittest.main()

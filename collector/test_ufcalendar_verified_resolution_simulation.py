"""Offline qualification tests for verified UFCalendar identity resolution.

All verified identities in this module are synthetic fixtures. They prove that
existing resolver and persistence adapters compose correctly; they do not
promote real UFCalendar identities or authorize production writes.
"""
import unittest

from collector.multisource_resolver import resolve_observations
from sources.ufcalendar.persistence import (
    build_resolution_records,
    resolver_inputs_from_registry,
)

COLLECTION_ID = "41000000-0000-0000-0000-000000000001"
CANONICAL_EVENT_ID = "41000000-0000-0000-0000-000000000002"
RESOLUTION_REQUEST_ID = "41000000-0000-0000-0000-000000000003"
OBSERVED_AT = "2027-01-02T10:00:00Z"


def collection():
    return {
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
        "connector_version": "ufcalendar-rest",
        "started_at": OBSERVED_AT,
        "finished_at": OBSERVED_AT,
        "status": "success",
        "coverage": "partial",
        "scope": {"organizations": ["UFC"], "entity_types": ["event"]},
        "field_coverage": {},
        "coverage_note": "synthetic offline fixture",
        "counters": {"observations": 1},
        "pagination": {},
        "errors": [],
        "warnings": [],
    }


def observation():
    return {
        "observation_id": "ufc-event-date-3554",
        "collection_id": COLLECTION_ID,
        "observation_kind": "field_value",
        "source_record_id": "3554",
        "contract_version": "1.0-draft",
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "entity_type": "event",
        "external_id": "3554",
        "organization_scope": "UFC",
        "parent_external_ids": {},
        "local_entity_id": None,
        "field_path": "event.date",
        "source_field_path": "starts_at",
        "raw_value": "2027-01-16T03:00:00Z",
        "normalized_value": "2027-01-15",
        "value_state": "value",
        "observed_at": OBSERVED_AT,
        "source_updated_at": None,
        "evidence": {
            "reference": "fixture:ufcalendar-event-3554",
            "locator": "event.starts_at",
        },
        "extra": {"organization_code": "UFC"},
    }


def identity(status="verified", *, external_id="3554", scope="ufc", evidence=None):
    return {
        "source_id": "ufcalendar_rest",
        "entity_type": "event",
        "external_id": external_id,
        "organization_scope": scope,
        "canonical_entity_id": CANONICAL_EVENT_ID,
        "status": status,
        "basis": "stable_external_id_mapping",
        "evidence": evidence or {
            "kind": "direct_source_comparison",
            "reference": "fixture:independent-identity-comparison",
        },
    }


def resolve(identity_rows):
    inputs = resolver_inputs_from_registry(
        [collection()], [observation()], identity_rows, []
    )
    report = resolve_observations(
        inputs["collections"],
        inputs["observations"],
        source_relationships=inputs["source_relationships"],
        identity_registry=inputs["identity_registry"],
        eligible_sources=inputs["eligible_sources"],
        source_registry=inputs["source_registry"],
    )
    return inputs, report


class VerifiedResolutionSimulationTests(unittest.TestCase):
    def test_exact_verified_identity_qualifies_and_builds_persistable_decision(self):
        inputs, report = resolve([identity()])

        self.assertEqual(report["input_issues"], [])
        self.assertEqual(len(report["fields"]), 1)
        field = report["fields"][0]
        self.assertEqual(field["status"], "RESOLVED")
        self.assertEqual(field["local_entity_id"], CANONICAL_EVENT_ID)
        self.assertEqual(field["field_path"], "event.date")
        self.assertEqual(field["value"], "2027-01-15")
        self.assertEqual(field["reliability"], "NON-OFFICIAL — TO CONFIRM")

        records = build_resolution_records(
            report,
            decided_at=OBSERVED_AT,
            request_id=RESOLUTION_REQUEST_ID,
        )
        self.assertEqual(records["skipped"], [])
        self.assertEqual(len(records["decisions"]), 1)
        decision = records["decisions"][0]
        self.assertEqual(decision["canonical_entity_id"], CANONICAL_EVENT_ID)
        self.assertEqual(decision["field_path"], "event.date")
        self.assertEqual(decision["status"], "RESOLVED")
        self.assertEqual(decision["reliability"], "NON_OFFICIAL_TO_CONFIRM")
        self.assertEqual(decision["resolved_value"], "2027-01-15")
        self.assertEqual(len(records["decision_observations"]), 1)
        self.assertEqual(
            records["decision_observations"][0]["observation_id"],
            "ufc-event-date-3554",
        )
        self.assertEqual(records["decision_observations"][0]["relation"], "selected")

    def test_candidate_identity_never_qualifies_for_persistence(self):
        inputs, report = resolve([identity(status="candidate")])

        self.assertEqual(inputs["identity_registry"], [])
        self.assertIsNone(report["fields"][0]["local_entity_id"])
        records = build_resolution_records(
            report, decided_at=OBSERVED_AT, request_id=RESOLUTION_REQUEST_ID
        )
        self.assertEqual(records["decisions"], [])
        self.assertEqual(
            records["skipped"],
            [{"field_path": "event.date", "reason": "CANONICAL_ID_NOT_VERIFIED"}],
        )

    def test_identity_for_different_external_id_does_not_match(self):
        inputs, report = resolve([identity(external_id="9999")])

        self.assertEqual(len(inputs["identity_registry"]), 1)
        self.assertIsNone(report["fields"][0]["local_entity_id"])
        self.assertEqual(report["identity_candidates"], [])

    def test_identity_for_different_organization_scope_does_not_match(self):
        inputs, report = resolve([identity(scope="pfl")])

        self.assertEqual(len(inputs["identity_registry"]), 1)
        self.assertIsNone(report["fields"][0]["local_entity_id"])

    def test_verified_identity_requires_documented_accepted_proof(self):
        invalid = identity(evidence={"kind": "review_note", "reference": "fixture:unqualified"})
        inputs, report = resolve([invalid])

        self.assertEqual(len(inputs["identity_registry"]), 1)
        self.assertIsNone(report["fields"][0]["local_entity_id"])

    def test_connector_local_entity_claim_is_never_used_as_identity_proof(self):
        row = observation()
        row["local_entity_id"] = CANONICAL_EVENT_ID
        inputs = resolver_inputs_from_registry([collection()], [row], [], [])
        report = resolve_observations(
            inputs["collections"],
            inputs["observations"],
            identity_registry=inputs["identity_registry"],
            eligible_sources=inputs["eligible_sources"],
            source_registry=inputs["source_registry"],
        )

        self.assertIsNone(report["fields"][0]["local_entity_id"])
        records = build_resolution_records(
            report, decided_at=OBSERVED_AT, request_id=RESOLUTION_REQUEST_ID
        )
        self.assertEqual(records["decisions"], [])
        self.assertEqual(records["skipped"][0]["reason"], "CANONICAL_ID_NOT_VERIFIED")


if __name__ == "__main__":
    unittest.main()

"""Offline tests for verified identity-registry wiring into event preview."""
import unittest

from secondary_event_identity import (
    build_secondary_event_preview_from_registry,
    historical_event_links_from_identity_registry,
)

CANONICAL = "8c2f2a2a-0f65-4b1f-8b5a-8d0d1e4d7a11"
OTHER_CANONICAL = "2e7f2c51-8b2f-4ef7-9e7b-8d2b88e1d211"
LEGACY_SOURCE = "mma_agenda_legacy_events"


def registry_entry(
    canonical=CANONICAL,
    legacy_id="legacy-event-1",
    *,
    status="verified",
    basis="stable_external_id_mapping",
    entity_type="event",
    source_id=LEGACY_SOURCE,
    evidence=None,
):
    return {
        "entity_type": entity_type,
        "local_entity_id": canonical,
        "status": status,
        "basis": basis,
        "evidence": evidence or {
            "kind": "direct_source_comparison",
            "reference": "audit:legacy-event-id-mapping",
            "observed_at": "2026-12-28T08:00:00Z",
        },
        "external_ids": [{"source_id": source_id, "external_id": legacy_id}],
    }


def resolved_field(path, value):
    return {
        "entity_key": "local:event:" + CANONICAL,
        "entity_type": "event",
        "local_entity_id": CANONICAL,
        "field_path": path,
        "status": "RESOLVED",
        "value": value,
        "reliability": "NON-OFFICIAL — TO CONFIRM",
        "selected_observations": [{
            "observation_id": "obs-" + path,
            "source_id": "secondary_alpha",
            "source_kind": "secondary",
            "observed_at": "2026-12-28T08:00:00Z",
            "evidence": {"url": "https://example.invalid/event", "locator": path},
        }],
        "reasons": [],
    }


def resolution_report(canonical=CANONICAL):
    fields = [resolved_field("event.title", "Secondary Night"),
              resolved_field("event.date", "2027-03-01")]
    for item in fields:
        item["local_entity_id"] = canonical
        item["entity_key"] = "local:event:" + canonical
    return {"fields": fields}


def reference_event(event_id="legacy-event-1"):
    return {"id": event_id, "org": "UFC", "fields": {}}


class SecondaryEventIdentityTests(unittest.TestCase):
    def test_verified_legacy_id_mapping_builds_ready_preview(self):
        registry = [registry_entry()]
        result = build_secondary_event_preview_from_registry(
            resolution_report(), registry, [reference_event()],
            legacy_source_id=LEGACY_SOURCE,
        )
        event = result["events"][0]
        self.assertEqual(event["historical_event_id"], "legacy-event-1")
        self.assertEqual(event["preview_status"], "READY_FOR_REVIEW")
        self.assertTrue(event["display_eligible"])
        self.assertFalse(event["safe_to_apply"])

    def test_only_exact_legacy_source_namespace_is_used(self):
        links = historical_event_links_from_identity_registry(
            [registry_entry(source_id="ufcalendar")],
            legacy_source_id=LEGACY_SOURCE,
        )
        self.assertEqual(links, [])

    def test_unverified_or_unsupported_registry_entries_are_ignored(self):
        registry = [
            registry_entry(status="candidate"),
            registry_entry(basis="name_match"),
        ]
        links = historical_event_links_from_identity_registry(
            registry, legacy_source_id=LEGACY_SOURCE,
        )
        self.assertEqual(links, [])

    def test_non_event_and_non_uuid_identities_are_ignored(self):
        registry = [
            registry_entry(entity_type="fighter"),
            registry_entry(canonical="not-a-uuid", legacy_id="legacy-event-2"),
        ]
        links = historical_event_links_from_identity_registry(
            registry, legacy_source_id=LEGACY_SOURCE,
        )
        self.assertEqual(links, [])

    def test_conflicting_legacy_ids_for_one_canonical_identity_are_blocked(self):
        registry = [
            registry_entry(legacy_id="legacy-a"),
            registry_entry(legacy_id="legacy-b"),
        ]
        result = build_secondary_event_preview_from_registry(
            resolution_report(), registry,
            [reference_event("legacy-a"), reference_event("legacy-b")],
            legacy_source_id=LEGACY_SOURCE,
        )
        event = result["events"][0]
        self.assertEqual(event["preview_status"], "IDENTITY_OR_REFERENCE_BLOCKED")
        self.assertIn("CANONICAL_EVENT_HAS_MULTIPLE_HISTORICAL_LINKS", event["issues"])
        self.assertFalse(event["safe_to_apply"])

    def test_one_legacy_id_linked_to_two_canonical_identities_is_blocked(self):
        registry = [
            registry_entry(canonical=CANONICAL),
            registry_entry(canonical=OTHER_CANONICAL),
        ]
        result = build_secondary_event_preview_from_registry(
            resolution_report(), registry, [reference_event()],
            legacy_source_id=LEGACY_SOURCE,
        )
        event = result["events"][0]
        self.assertEqual(event["preview_status"], "IDENTITY_OR_REFERENCE_BLOCKED")
        self.assertIn("HISTORICAL_EVENT_LINKED_TO_MULTIPLE_CANONICAL_ENTITIES", event["issues"])

    def test_synthetic_identity_proof_is_rejected_by_default(self):
        registry = [registry_entry(evidence={
            "kind": "synthetic_fixture", "reference": "fixture:identity",
        })]
        links = historical_event_links_from_identity_registry(
            registry, legacy_source_id=LEGACY_SOURCE,
        )
        self.assertEqual(links, [])

    def test_synthetic_identity_proof_requires_explicit_test_flag(self):
        registry = [registry_entry(evidence={
            "kind": "synthetic_fixture", "reference": "fixture:identity",
        })]
        links = historical_event_links_from_identity_registry(
            registry, legacy_source_id=LEGACY_SOURCE,
            allow_synthetic_evidence=True,
        )
        self.assertEqual(len(links), 1)

    def test_naive_or_invalid_proof_timestamp_is_rejected(self):
        for timestamp in ("2026-12-28T08:00:00", "not-a-date"):
            with self.subTest(timestamp=timestamp):
                registry = [registry_entry(evidence={
                    "kind": "direct_source_comparison",
                    "reference": "audit:legacy-event-id-mapping",
                    "observed_at": timestamp,
                })]
                links = historical_event_links_from_identity_registry(
                    registry, legacy_source_id=LEGACY_SOURCE,
                )
                self.assertEqual(links, [])

    def test_missing_legacy_mapping_keeps_identity_unresolved_or_unlinked(self):
        registry = []
        result = build_secondary_event_preview_from_registry(
            resolution_report(), registry, [reference_event()],
            legacy_source_id=LEGACY_SOURCE,
        )
        self.assertEqual(result["events"][0]["preview_status"], "NO_VERIFIED_HISTORICAL_LINK")
        self.assertFalse(result["events"][0]["safe_to_apply"])

    def test_non_string_registry_basis_values_are_ignored(self):
        for basis in (["stable_external_id_mapping"], {"basis": "stable_external_id_mapping"}):
            with self.subTest(basis=basis):
                links = historical_event_links_from_identity_registry(
                    [registry_entry(basis=basis)],
                    legacy_source_id=LEGACY_SOURCE,
                )
                self.assertEqual(links, [])

    def test_non_string_evidence_kind_values_are_ignored(self):
        for kind in (["direct_source_comparison"], {"kind": "direct_source_comparison"}):
            with self.subTest(kind=kind):
                registry = [registry_entry(evidence={
                    "kind": kind,
                    "reference": "audit:legacy-event-id-mapping",
                    "observed_at": "2026-12-28T08:00:00Z",
                })]
                links = historical_event_links_from_identity_registry(
                    registry, legacy_source_id=LEGACY_SOURCE,
                )
                self.assertEqual(links, [])

    def test_bad_arguments_are_rejected(self):
        with self.assertRaises(ValueError):
            historical_event_links_from_identity_registry(
                {}, legacy_source_id=LEGACY_SOURCE,
            )
        with self.assertRaises(ValueError):
            historical_event_links_from_identity_registry(
                [], legacy_source_id=" ",
            )


if __name__ == "__main__":
    unittest.main()

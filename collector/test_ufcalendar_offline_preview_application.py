"""Offline tests for the UFCalendar application preview caller."""
import unittest
from unittest.mock import patch

from collector.test_ufcalendar_identity_qualification_context import (
    CANONICAL_ID,
    CANDIDATE_ID,
    context as qualification_fixture,
)
from collector.test_ufcalendar_registry_resolution_coordinator import (
    context as resolver_fixture,
)
from collector.ufcalendar_registry_resolution_coordinator import (
    UFCalendarRegistryResolutionCoordinator,
)
from collector.ufcalendar_offline_preview_application import (
    run_ufcalendar_offline_preview,
)


IDENTITY_REQUEST_ID = "40000000-0000-0000-0000-000000000002"
RESOLUTION_REQUEST_ID = "40000000-0000-0000-0000-000000000003"
QUALIFICATION_REQUEST_ID = "40000000-0000-0000-0000-000000000004"
DECIDED_AT = "2027-01-02T00:02:00Z"


def fixtures():
    resolver = resolver_fixture()
    collection_id = resolver["collection"]["collection_id"]
    qualification = qualification_fixture()
    qualification["collection"]["collection_id"] = collection_id
    qualification["observations"][0]["collection_id"] = collection_id
    qualification["observations"][0]["observation_id"] = "obs-event.title"
    candidate = qualification["candidate_identity_links"][0]
    candidate["evidence"]["observation_ids"] = ["obs-event.title"]
    qualification["verified_official_links"][0]["source_id"] = "ufc_com"
    qualification["source_lineages"][0]["source_a_id"] = "ufc_com"
    return resolver, qualification


def corroboration():
    return {
        "candidate_decision_id": CANDIDATE_ID,
        "basis": "stable_external_id_mapping",
        "canonical_entity_id": CANONICAL_ID,
        "canonical_entity_type": "event",
        "matched_source_id": "ufc_com",
        "matched_external_id": "ufc-event-3554",
        "matched_organization_scope": "ufc",
        "candidate_external_id": "3554",
        "candidate_organization_scope": "ufc",
        "evidence": {
            "kind": "direct_source_comparison",
            "reference": "fixture:direct-comparison",
            "observed_at": "2027-01-02T00:01:00Z",
        },
    }


class UFCalendarOfflinePreviewApplicationTests(unittest.TestCase):
    def run_preview(self, resolver=None, qualification=None, proofs=None):
        resolver_fixture_data, qualification_fixture_data = fixtures()
        return run_ufcalendar_offline_preview(
            resolver_fixture_data if resolver is None else resolver,
            qualification_fixture_data if qualification is None else qualification,
            [corroboration()] if proofs is None else proofs,
            identity_request_id=IDENTITY_REQUEST_ID,
            resolution_request_id=RESOLUTION_REQUEST_ID,
            qualification_request_id=QUALIFICATION_REQUEST_ID,
            decided_at=DECIDED_AT,
        )

    def test_composes_qualification_and_resolution_without_side_effects(self):
        with (
            patch.object(
                UFCalendarRegistryResolutionCoordinator,
                "persist_identity_candidates",
                side_effect=AssertionError("identity writer must not be called"),
            ),
            patch.object(
                UFCalendarRegistryResolutionCoordinator,
                "persist_resolution_decisions",
                side_effect=AssertionError("resolution writer must not be called"),
            ),
        ):
            report = self.run_preview()

        self.assertEqual(report["status"], "preview_ready")
        self.assertEqual(report["mode"], "offline_only")
        self.assertEqual(report["counts"]["observations"], 2)
        self.assertEqual(report["counts"]["candidate_identity_links_in_context"], 1)
        self.assertEqual(report["counts"]["verified_identity_links_prepared"], 1)
        self.assertEqual(report["counts"]["verified_identity_links_applied_to_resolution"], 1)
        self.assertEqual(report["counts"]["resolution_decisions_prepared"], 2)
        self.assertEqual(report["counts"]["resolution_decisions_skipped"], 0)
        self.assertEqual(
            report["effects"],
            {
                "external_calls": 0,
                "supabase_rpc_calls": 0,
                "database_reads": 0,
                "database_writes": 0,
                "identity_writer_calls": 0,
                "resolution_writer_calls": 0,
                "provider_collection": False,
                "publication": False,
            },
        )

    def test_without_independent_corroboration_no_identity_is_verified(self):
        report = self.run_preview(proofs=[])
        self.assertEqual(report["counts"]["verified_identity_links_prepared"], 0)

    def test_contexts_for_different_collections_are_rejected(self):
        resolver, qualification = fixtures()
        qualification["collection"]["collection_id"] = (
            "40000000-0000-0000-0000-000000000099"
        )
        with self.assertRaisesRegex(ValueError, "même collecte"):
            self.run_preview(resolver, qualification)

    def test_non_ufcalendar_or_non_secondary_context_is_rejected(self):
        resolver, qualification = fixtures()
        resolver["collection"]["source_kind"] = "official"
        with self.assertRaisesRegex(ValueError, "collecte secondaire UFCalendar"):
            self.run_preview(resolver, qualification)

    def test_ufc_com_cannot_qualify_fight_identity(self):
        resolver, qualification = fixtures()
        qualification["candidate_identity_links"][0]["entity_type"] = "fight"
        with self.assertRaisesRegex(ValueError, "que l'identité d'un événement UFC"):
            self.run_preview(resolver, qualification)

    def test_existing_ufc_com_fight_identity_link_is_rejected(self):
        resolver, qualification = fixtures()
        resolver["identity_links"] = [{
            "source_id": "ufc_com",
            "entity_type": "fight",
            "external_id": "ufc-fight-1",
            "organization_scope": "ufc",
            "canonical_entity_id": "50000000-0000-0000-0000-000000000001",
            "status": "verified",
            "basis": "stable_external_id_mapping",
            "evidence": {
                "kind": "provider_attribution",
                "reference": "fixture:ufc:fight-1",
                "observed_at": DECIDED_AT,
            },
        }]
        with self.assertRaisesRegex(ValueError, "lien ufc_com hors du périmètre"):
            self.run_preview(resolver, qualification)

    def test_candidate_identity_key_must_match_referenced_observation(self):
        resolver, qualification = fixtures()
        qualification["candidate_identity_links"][0]["external_id"] = "another-event"
        with self.assertRaisesRegex(ValueError, "clé d'identité candidate"):
            self.run_preview(resolver, qualification)

    def test_conflicting_verified_identity_mapping_fails_closed(self):
        resolver, qualification = fixtures()
        resolver["identity_links"] = [{
            "source_id": "ufcalendar_rest",
            "entity_type": "event",
            "external_id": "3554",
            "organization_scope": "ufc",
            "canonical_entity_id": "50000000-0000-0000-0000-000000000099",
            "status": "verified",
            "basis": "stable_external_id_mapping",
            "evidence": {
                "kind": "provider_attribution",
                "reference": "fixture:existing-conflict",
                "observed_at": DECIDED_AT,
            },
        }]
        with self.assertRaisesRegex(ValueError, "pointe vers une autre entité canonique"):
            self.run_preview(resolver, qualification)

    def test_candidate_evidence_must_exist_in_resolver_context(self):
        resolver, qualification = fixtures()
        resolver["observations"][0]["observation_id"] = "obs-other"
        with self.assertRaisesRegex(ValueError, "ne correspond pas aux observations"):
            self.run_preview(resolver, qualification)

    def test_report_does_not_expose_raw_event_or_fighter_values(self):
        report = self.run_preview()
        serialized = repr(report)
        self.assertNotIn("UFC Example", serialized)
        self.assertNotIn("Fighter", serialized)
        self.assertNotIn("3554", serialized)


if __name__ == "__main__":
    unittest.main()

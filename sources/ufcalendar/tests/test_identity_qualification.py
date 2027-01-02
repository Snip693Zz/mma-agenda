"""Offline tests for strict UFCalendar verified-identity qualification."""
import unittest

from sources.ufcalendar.identity_qualification import qualify_identity_candidates

REQUEST_ID = "62000000-0000-0000-0000-000000000001"
CANDIDATE_ID = "62000000-0000-0000-0000-000000000002"
CANDIDATE_CANONICAL_ID = "62000000-0000-0000-0000-000000000003"
OFFICIAL_CANONICAL_ID = "62000000-0000-0000-0000-000000000004"
CANDIDATE_AT = "2027-01-02T10:00:00Z"
PROOF_AT = "2027-01-02T10:05:00Z"
DECIDED_AT = "2027-01-02T10:10:00Z"


def candidate(**changes):
    row = {
        "decision_id": CANDIDATE_ID,
        "source_id": "ufcalendar_rest",
        "entity_type": "event",
        "external_id": "3554",
        "organization_scope": "ufc",
        "canonical_entity_id": CANDIDATE_CANONICAL_ID,
        "status": "candidate",
        "basis": "provider_stable_identifier_candidate",
        "evidence": {
            "kind": "source_record_observation",
            "reference": "https://ufcalendar.example/events/3554",
            "observation_ids": ["obs-title-3554", "obs-date-3554"],
        },
        "rule_version": "candidate-v1",
        "decided_at": CANDIDATE_AT,
        "supersedes_decision_id": None,
    }
    row.update(changes)
    return row


def corroboration(**changes):
    row = {
        "candidate_decision_id": CANDIDATE_ID,
        "candidate_external_id": "3554",
        "candidate_organization_scope": "ufc",
        "canonical_entity_id": OFFICIAL_CANONICAL_ID,
        "canonical_entity_type": "event",
        "matched_source_id": "ufc_official",
        "matched_external_id": "event-2027-01-15",
        "matched_organization_scope": None,
        "basis": "stable_external_id_mapping",
        "evidence": {
            "kind": "direct_source_comparison",
            "reference": "https://www.ufc.com/events",
            "observed_at": PROOF_AT,
        },
    }
    row.update(changes)
    return row


def official_link(**changes):
    row = {
        "decision_id": "62000000-0000-0000-0000-000000000005",
        "source_id": "ufc_official",
        "entity_type": "event",
        "external_id": "event-2027-01-15",
        "organization_scope": None,
        "canonical_entity_id": OFFICIAL_CANONICAL_ID,
        "status": "verified",
        "basis": "stable_external_id_mapping",
        "evidence": {
            "kind": "direct_source_comparison",
            "reference": "https://www.ufc.com/events",
        },
    }
    row.update(changes)
    return row


def independent_lineage(**changes):
    row = {
        "source_a_id": "ufcalendar_rest",
        "source_b_id": "ufc_official",
        "relationship": "independent",
        "field_path": "event.identity",
        "basis": "direct_source_comparison",
        "evidence": {
            "kind": "direct_source_comparison",
            "reference": "fixture:independent-source-origin",
        },
    }
    row.update(changes)
    return row


def qualify(candidates=None, proofs=None, canonical_entities=None, verified_official_links=None, source_lineages=None, official_source_ids=None):
    return qualify_identity_candidates(
        [candidate()] if candidates is None else candidates,
        [corroboration()] if proofs is None else proofs,
        canonical_entities=[{"id": OFFICIAL_CANONICAL_ID, "entity_type": "event"}] if canonical_entities is None else canonical_entities,
        verified_official_links=[official_link()] if verified_official_links is None else verified_official_links,
        source_lineages=[independent_lineage()] if source_lineages is None else source_lineages,
        official_source_ids=["ufc_official"] if official_source_ids is None else official_source_ids,
        request_id=REQUEST_ID,
        decided_at=DECIDED_AT,
    )


class VerifiedIdentityQualificationTests(unittest.TestCase):
    def test_exact_independent_comparison_prepares_verified_supersession(self):
        result = qualify()
        self.assertEqual(result["skipped"], [])
        self.assertEqual(len(result["identity_links"]), 1)
        row = result["identity_links"][0]
        self.assertEqual(row["status"], "verified")
        self.assertEqual(row["basis"], "stable_external_id_mapping")
        self.assertEqual(row["canonical_entity_id"], OFFICIAL_CANONICAL_ID)
        self.assertEqual(row["supersedes_decision_id"], CANDIDATE_ID)
        self.assertEqual(row["source_id"], "ufcalendar_rest")
        self.assertEqual(row["external_id"], "3554")
        self.assertEqual(row["evidence"]["kind"], "direct_source_comparison")
        self.assertEqual(row["evidence"]["matched_source_id"], "ufc_official")
        self.assertEqual(row["evidence"]["matched_identity_decision_id"], official_link()["decision_id"])
        self.assertEqual(row["evidence"]["source_relationship_field_path"], "event.identity")
        self.assertEqual(row["evidence"]["candidate_observation_ids"], ["obs-date-3554", "obs-title-3554"])

    def test_candidate_without_corroboration_is_not_promoted(self):
        result = qualify(proofs=[])
        self.assertEqual(result["identity_links"], [])

    def test_candidate_only_source_observation_is_not_independent_proof(self):
        proof = corroboration(matched_source_id="ufcalendar_rest")
        result = qualify(proofs=[proof])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "CORROBORATING_SOURCE_MUST_BE_INDEPENDENT")

    def test_same_origin_or_unknown_source_relationship_is_not_accepted(self):
        for relationship in ("same_origin", "unknown", None):
            with self.subTest(relationship=relationship):
                result = qualify(source_lineages=[independent_lineage(relationship=relationship)])
                self.assertEqual(result["identity_links"], [])
                self.assertEqual(result["skipped"][0]["reason"], "SOURCE_INDEPENDENCE_NOT_ESTABLISHED")

    def test_independence_scoped_to_an_unrelated_field_does_not_verify_identity(self):
        for field_path in ("event.title", "event.date", "fight.identity"):
            with self.subTest(field_path=field_path):
                result = qualify(source_lineages=[independent_lineage(field_path=field_path)])
                self.assertEqual(result["identity_links"], [])
                self.assertEqual(result["skipped"][0]["reason"], "SOURCE_INDEPENDENCE_NOT_ESTABLISHED")

    def test_wrong_external_id_is_not_promoted(self):
        result = qualify(proofs=[corroboration(candidate_external_id="9999")])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "CANDIDATE_EXTERNAL_ID_MISMATCH")

    def test_wrong_organization_scope_is_not_promoted(self):
        result = qualify(proofs=[corroboration(candidate_organization_scope="pfl")])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "CANDIDATE_ORGANIZATION_SCOPE_MISMATCH")

    def test_canonical_entity_missing_from_registry_is_not_promoted(self):
        result = qualify_identity_candidates(
            [candidate()], [corroboration()], canonical_entities=[],
            request_id=REQUEST_ID, decided_at=DECIDED_AT,
        )
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "CANONICAL_ENTITY_NOT_FOUND_IN_REGISTRY")

    def test_secondary_source_cannot_be_used_as_official_corroboration(self):
        result = qualify(official_source_ids=[])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "CORROBORATING_SOURCE_MUST_BE_OFFICIAL")

    def test_unverified_or_missing_official_identity_link_is_not_accepted(self):
        result = qualify(verified_official_links=[])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "OFFICIAL_IDENTITY_NOT_VERIFIED_OR_AMBIGUOUS")

    def test_independent_source_lineage_must_be_present_and_current(self):
        for lineage in ([], [independent_lineage(relationship="same_origin")]):
            with self.subTest(lineage=lineage):
                result = qualify(source_lineages=lineage)
                self.assertEqual(result["identity_links"], [])
                self.assertEqual(result["skipped"][0]["reason"], "SOURCE_INDEPENDENCE_NOT_ESTABLISHED")

    def test_ambiguous_official_identity_key_is_not_accepted(self):
        conflicting = official_link(canonical_entity_id="62000000-0000-0000-0000-000000000006")
        result = qualify(verified_official_links=[official_link(), conflicting])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "OFFICIAL_IDENTITY_NOT_VERIFIED_OR_AMBIGUOUS")

    def test_source_candidate_uuid_cannot_be_reused_as_canonical_target(self):
        result = qualify(
            proofs=[corroboration(canonical_entity_id=CANDIDATE_CANONICAL_ID)],
            canonical_entities=[{"id": CANDIDATE_CANONICAL_ID, "entity_type": "event"}],
        )
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "TARGET_CANONICAL_ENTITY_NOT_DISTINCT_FROM_SOURCE_CANDIDATE")

    def test_wrong_canonical_entity_type_is_not_promoted(self):
        result = qualify(proofs=[corroboration(canonical_entity_type="fight")])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "CANONICAL_ENTITY_TYPE_MISMATCH")

    def test_fighter_identity_remains_outside_pilot(self):
        fighter = candidate(entity_type="fighter")
        result = qualify(candidates=[fighter])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "ENTITY_TYPE_NOT_ELIGIBLE")

    def test_missing_proof_reference_or_timestamp_is_not_accepted(self):
        for evidence in (
            {"kind": "direct_source_comparison", "observed_at": PROOF_AT},
            {"kind": "direct_source_comparison", "reference": "https://example.test"},
            {"kind": "provider_attribution", "reference": "https://example.test", "observed_at": PROOF_AT},
        ):
            with self.subTest(evidence=evidence):
                result = qualify(proofs=[corroboration(evidence=evidence)])
                self.assertEqual(result["identity_links"], [])

    def test_proof_cannot_postdate_the_decision(self):
        result = qualify(proofs=[corroboration(evidence={
            "kind": "direct_source_comparison",
            "reference": "https://www.ufc.com/events",
            "observed_at": "2027-01-02T10:11:00Z",
        })])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "PROOF_TIMESTAMP_AFTER_DECISION")

    def test_candidate_must_precede_verification(self):
        late_candidate = candidate(decided_at=DECIDED_AT)
        result = qualify(candidates=[late_candidate])
        self.assertEqual(result["identity_links"], [])
        self.assertIn("VERIFICATION_NOT_LATER_THAN_CANDIDATE", {item["reason"] for item in result["skipped"]})

    def test_multiple_proofs_for_one_candidate_are_not_arbitrarily_selected(self):
        result = qualify(proofs=[corroboration(), corroboration(matched_external_id="event-duplicate")])
        self.assertEqual(result["identity_links"], [])
        self.assertEqual(result["skipped"][0]["reason"], "MULTIPLE_CORROBORATIONS_FOR_CANDIDATE")

    def test_decision_id_is_deterministic_for_same_request(self):
        first = qualify()
        second = qualify()
        self.assertEqual(first, second)

    def test_malformed_inputs_fail_closed(self):
        with self.assertRaises(ValueError):
            qualify_identity_candidates({}, [], request_id=REQUEST_ID, decided_at=DECIDED_AT)
        with self.assertRaises(ValueError):
            qualify_identity_candidates([], [], canonical_entities={}, request_id=REQUEST_ID, decided_at=DECIDED_AT)
        with self.assertRaises(ValueError):
            qualify_identity_candidates([], [], request_id="not-a-uuid", decided_at=DECIDED_AT)
        with self.assertRaises(ValueError):
            qualify_identity_candidates([], [], request_id=REQUEST_ID, decided_at="2027-01-02T10:10:00")

if __name__ == "__main__":
    unittest.main()

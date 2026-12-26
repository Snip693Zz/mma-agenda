"""Offline contract checks for the synthetic source-observation fixtures.

These tests validate the examples and their stated invariants. They do not
implement a resolver and do not establish that the full v1 acceptance matrix
in ARCHITECTURE_COMMUNE.md section 17.12 is complete.
"""
import json
import unittest
from datetime import datetime
from pathlib import Path

FIXTURE_DIR = Path(__file__).parent / "fixtures" / "source_observation_contract"
FIXTURE_NAMES = (
    "01_multisource_field_priority.json",
    "02_source_independence.json",
    "03_stable_fight_identity.json",
    "04_entity_relations.json",
    "05_collection_coverage.json",
)
COVERAGE_STATES = {
    "returned", "not_provided", "unsupported",
    "not_requested", "unreadable", "unknown",
}
ENTITY_TYPES = {"organization", "event", "card", "fight", "fighter"}
SOURCE_KINDS = {"official", "secondary"}
COLLECTION_STATUSES = {"success", "partial", "failed"}
COLLECTION_COVERAGE = {"complete", "partial", "unknown"}
OBSERVATION_KINDS = {"field_value", "entity_relation"}
VALUE_STATES = {"value", "explicit_null", "unreadable"}


def load_fixtures():
    fixtures = {}
    for filename in FIXTURE_NAMES:
        path = FIXTURE_DIR / filename
        with path.open(encoding="utf-8") as handle:
            fixture = json.load(handle)
        fixtures[fixture["fixture_id"]] = fixture
    return fixtures


class SourceObservationContractFixtureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixtures = load_fixtures()

    def test_all_fixtures_are_synthetic_and_use_reserved_evidence_domain(self):
        self.assertEqual(len(self.fixtures), 5)
        for fixture in self.fixtures.values():
            self.assertIs(fixture["synthetic"], True)
            self.assertEqual(fixture["contract_version"], "1.0-draft")
            self.assertEqual(fixture["evidence_domain"], "example.invalid")
            for observation in fixture["observations"]:
                self.assertTrue(
                    observation["evidence"]["url"].startswith(
                        "https://example.invalid/"
                    )
                )

    def test_collection_and_observation_envelopes_are_well_formed(self):
        for fixture in self.fixtures.values():
            collections = {
                item["collection_id"]: item for item in fixture["collections"]
            }
            self.assertEqual(len(collections), len(fixture["collections"]))
            for collection in collections.values():
                for field in (
                    "source_id", "source_kind", "connector_version", "scope",
                    "field_coverage", "started_at", "finished_at", "status",
                    "coverage", "counters", "pagination", "errors", "warnings",
                ):
                    self.assertIn(field, collection)
                self.assertIn(collection["source_kind"], SOURCE_KINDS)
                self.assertIn(collection["status"], COLLECTION_STATUSES)
                self.assertIn(collection["coverage"], COLLECTION_COVERAGE)
                self.assertTrue(collection["scope"]["entity_types"])
                for entity_type, fields in collection["field_coverage"].items():
                    self.assertIn(entity_type, ENTITY_TYPES)
                    for state in fields.values():
                        self.assertIn(state, COVERAGE_STATES)
                for counter in ("received", "parsed", "retained", "rejected"):
                    self.assertIsInstance(collection["counters"][counter], int)
                    self.assertGreaterEqual(collection["counters"][counter], 0)
                for timestamp in ("started_at", "finished_at"):
                    parsed = datetime.fromisoformat(
                        collection[timestamp].replace("Z", "+00:00")
                    )
                    self.assertIsNotNone(parsed.tzinfo)

            observation_ids = set()
            for observation in fixture["observations"]:
                self.assertTrue(observation["observation_id"])
                self.assertNotIn(observation["observation_id"], observation_ids)
                observation_ids.add(observation["observation_id"])
                self.assertIn(observation["collection_id"], collections)
                collection = collections[observation["collection_id"]]
                self.assertEqual(observation["source_id"], collection["source_id"])
                # Observation-level qualification may be more precise than
                # the collection default; do not force equality here.
                self.assertIn(observation["source_kind"], SOURCE_KINDS)
                self.assertIn(observation["observation_kind"], OBSERVATION_KINDS)
                self.assertIn(observation["entity_type"], ENTITY_TYPES)
                self.assertIn("field_path", observation)
                self.assertIn("source_field_path", observation)
                self.assertIn("external_id", observation)
                self.assertIn("local_entity_id", observation)
                self.assertIn(observation["value"]["state"], VALUE_STATES)
                self.assertIn("raw", observation["value"])
                self.assertIn("normalized", observation["value"])
                self.assertTrue(
                    observation["evidence"]["url"].startswith(
                        "https://example.invalid/"
                    )
                )
                observed_at = datetime.fromisoformat(
                    observation["observed_at"].replace("Z", "+00:00")
                )
                self.assertIsNotNone(observed_at.tzinfo)

    def test_official_values_win_per_field_and_secondary_can_fill_an_unprovided_field(self):
        fixture = self.fixtures["01_multisource_field_priority"]
        official = {
            (item["field_path"], item["source_kind"]): item
            for item in fixture["observations"]
        }
        expected = fixture["expected_resolution"]
        for field in ("event.title", "event.date"):
            self.assertIn((field, "official"), official)
            self.assertEqual(
                expected[field]["selected_source_id"], "ufc_official"
            )
            self.assertEqual(expected[field]["reliability"], "OFFICIAL")
        self.assertTrue(
            expected["event.date"]["secondary_conflict_or_duplicate_does_not_override"]
        )
        self.assertEqual(
            expected["event.venue"]["selected_source_id"],
            "secondary_calendar",
        )
        self.assertEqual(
            expected["event.venue"]["reliability"],
            "NON-OFFICIAL — TO CONFIRM",
        )
        official_venue_coverage = fixture["collections"][0]["field_coverage"]
        self.assertEqual(
            official_venue_coverage["event"]["event.venue"], "not_provided"
        )
        self.assertTrue(expected["event_visible"])

    def test_source_lineage_not_just_domain_count_controls_confirmation(self):
        fixture = self.fixtures["02_source_independence"]
        relationships = {
            tuple(item["source_ids"]): item["relationship"]
            for item in fixture["source_relationships"]
        }
        self.assertEqual(
            relationships[("secondary_alpha", "secondary_beta")], "independent"
        )
        self.assertEqual(
            relationships[("secondary_gamma", "secondary_delta")], "same_origin"
        )
        observations = {
            (item["source_id"], item["field_path"]): item
            for item in fixture["observations"]
        }
        self.assertEqual(
            observations[("secondary_alpha", "fight.weight_class")]["value"]["normalized"],
            observations[("secondary_beta", "fight.weight_class")]["value"]["normalized"],
        )
        self.assertEqual(
            fixture["expected_resolution"]["fight.weight_class"][
                "independent_source_count"
            ],
            2,
        )
        self.assertEqual(
            fixture["expected_resolution"]["fight.weight_class"]["reliability"],
            "CONFIRMED",
        )
        self.assertEqual(
            fixture["expected_resolution"]["fight.status"][
                "independent_source_count"
            ],
            1,
        )
        self.assertEqual(
            fixture["expected_resolution"]["fight.status"]["reliability"],
            "NON-OFFICIAL — TO CONFIRM",
        )

    def test_fight_position_change_does_not_change_external_or_local_identity(self):
        fixture = self.fixtures["03_stable_fight_identity"]
        before, after = fixture["observations"]
        self.assertEqual(before["external_id"], after["external_id"])
        self.assertEqual(before["local_entity_id"], after["local_entity_id"])
        self.assertEqual(before["value"]["normalized"], 7)
        self.assertEqual(after["value"]["normalized"], 3)
        self.assertEqual(
            fixture["expected_resolution"]["entity_count"], 1
        )
        self.assertFalse(
            fixture["expected_resolution"]["new_fight_created"]
        )
        self.assertEqual(
            fixture["expected_resolution"]["external_identity"]["external_id"],
            before["external_id"],
        )

    def test_entity_relations_preserve_before_after_and_do_not_merge_local_identity(self):
        fixture = self.fixtures["04_entity_relations"]
        fight_relation, fighter_relation = fixture["observations"]
        self.assertEqual(fight_relation["observation_kind"], "entity_relation")
        self.assertEqual(fight_relation["source_record_id"], "change-opponent-77")
        self.assertEqual(
            fight_relation["value"]["normalized"]["before"],
            ["fighter-10", "fighter-20"],
        )
        self.assertEqual(
            fight_relation["value"]["normalized"]["after"],
            ["fighter-10", "fighter-30"],
        )
        self.assertEqual(fighter_relation["observation_kind"], "entity_relation")
        self.assertEqual(
            fighter_relation["source_record_id"], "change-fighter-merge-12"
        )
        expected = fixture["expected_resolution"]
        self.assertTrue(expected["fighter_identity"]["relation_recorded"])
        self.assertFalse(expected["fighter_identity"]["local_identity_merged"])
        self.assertFalse(
            expected["fighter_identity"]["automatic_local_mutation"]
        )
        self.assertFalse(expected["fight"]["new_fight_created"])

    def test_empty_complete_partial_and_failed_collections_remain_distinct(self):
        fixture = self.fixtures["05_collection_coverage"]
        collections = {
            item["collection_id"]: item for item in fixture["collections"]
        }
        empty = collections["collection-empty-complete"]
        partial = collections["collection-partial"]
        failed = collections["collection-failed"]
        self.assertEqual((empty["status"], empty["coverage"]), ("success", "complete"))
        self.assertEqual(empty["counters"]["received"], 0)
        self.assertFalse(empty["pagination"]["has_more"])
        self.assertEqual((partial["status"], partial["coverage"]), ("partial", "partial"))
        self.assertTrue(partial["pagination"]["has_more"])
        self.assertEqual((failed["status"], failed["coverage"]), ("failed", "unknown"))
        self.assertFalse(
            any(
                item["cancellation_or_deletion_inferred"]
                for item in fixture["expected_interpretation"].values()
            )
        )
        self.assertFalse(
            fixture["expected_interpretation"]["collection-partial"][
                "absence_of_events_may_be_reported"
            ]
        )
        self.assertFalse(
            fixture["expected_interpretation"]["collection-failed"][
                "absence_of_events_may_be_reported"
            ]
        )


if __name__ == "__main__":
    unittest.main()

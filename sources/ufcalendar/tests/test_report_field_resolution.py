"""Offline tests for real UFCalendar field observations in the pilot report."""
import copy
import json
import unittest
from unittest.mock import patch
from pathlib import Path

from sources.ufcalendar.report import build_report
from sources.ufcalendar import adapter
from sources.registry import get_source_registry
from sources.common.discipline import qualify_discipline

FIXTURE = Path(__file__).with_name("fixtures") / "ufcalendar_real_resolver_sample.json"


def report_from_real_projection(sample, collection_id="40000000-0000-0000-0000-000000000001"):
    metadata = sample["fixture_metadata"]
    rows = sample["fields"]
    event_values = {
        row["field_path"]: row for row in rows
        if row["entity_type"] == "event"
    }
    event = {
        "org": metadata["organization"],
        "title": metadata["event_title"],
        "provider_title": metadata["event_title"],
        "date": event_values["event.date"]["normalized"],
        "raw_date": event_values["event.date"]["raw"],
        "discipline": event_values["event.sport"]["normalized"],
        "provider_sport": event_values["event.sport"]["raw"],
        "source_url": metadata["event_source_url"],
        "source_kind": "secondary",
        "provider_event_id": metadata["event_provider_id"],
        "provider_status": "scheduled",
        "_source_field_paths": {
            path: row["locator"] for path, row in event_values.items()
        },
        "_field_evidence": {
            path: {
                "url": row["source_url"],
                "reference": row["evidence_reference"],
                "locator": row["locator"],
            }
            for path, row in event_values.items()
        },
    }
    bouts = []
    for fight_id in metadata["fight_provider_ids"]:
        fight_rows = {
            row["field_path"]: row for row in rows
            if row["entity_type"] == "fight" and row["external_id"] == fight_id
        }
        bouts.append({
            "provider_fight_id": fight_id,
            "provider_sport": fight_rows["fight.sport"]["raw"],
            "discipline": fight_rows["fight.sport"]["normalized"],
            "fighters": [
                {"id": None, "name": fight_rows["fight.fighter_a.name"]["normalized"]},
                {"id": None, "name": fight_rows["fight.fighter_b.name"]["normalized"]},
            ],
            "weight_class": fight_rows["fight.weight_class"]["normalized"],
            "scheduled_rounds": fight_rows["fight.scheduled_rounds"]["normalized"],
            "order": fight_rows["fight.order"]["normalized"],
            "section": fight_rows["fight.section"]["normalized"],
            "status": fight_rows.get("fight.status", {}).get("normalized"),
            "_source_field_paths": {
                path: row["locator"] for path, row in fight_rows.items()
            },
            "_field_evidence": {
                path: {
                    "url": row["source_url"],
                    "reference": row["evidence_reference"],
                    "locator": row["locator"],
                }
                for path, row in fight_rows.items()
            },
        })
    return build_report(
        observations=[event], rejected=[], orgs={"ufc": 1}, duplicates=0,
        changes={}, merges={}, skipped_changes={},
        entity_relation_observations=[], entity_relation_skipped={},
        relation_collection_id=collection_id, cards={
            metadata["event_provider_id"]: {
                "provider_event_id": metadata["event_provider_id"],
                "bouts": bouts,
                "unresolved": [],
                "discipline_unresolved": [],
            },
        },
        state={"pages": {"events": 1}, "errors": [], "truncated": [], "not_fetched": []},
        baseline=[], today=metadata["artifact_as_of"], since="2026-12-19",
        calls=[], call_cap=4, observed_at=metadata["observed_at"],
    )


class UFCalendarReportFieldResolutionTests(unittest.TestCase):
    def test_application_registry_contains_only_verified_connector_definitions(self):
        registry = get_source_registry()
        ufcalendar = registry.definition("ufcalendar_rest")

        self.assertIsNotNone(ufcalendar)
        self.assertEqual(ufcalendar.kind, "secondary")
        self.assertEqual(set(ufcalendar.organizations), {"ufc", "pfl"})
        self.assertIsNone(registry.definition("ufc_official"))
        self.assertIsNone(registry.definition("pfl_official"))

    def test_real_event_and_all_13_bouts_flow_through_report_resolver(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        report = report_from_real_projection(sample)
        resolution = report["ufcalendar"]["field_resolution"]

        self.assertEqual(len(report["ufcalendar"]["field_observations"]), 107)
        self.assertEqual(report["ufcalendar"]["field_collections_count"], 1)
        self.assertEqual(len(report["ufcalendar"]["field_collections"]), 1)
        collection = report["ufcalendar"]["field_collections"][0]
        self.assertEqual(collection["contract_version"], "1.0-draft")
        self.assertEqual(collection["source_id"], "ufcalendar_rest")
        self.assertEqual(collection["source_kind"], "secondary")
        self.assertEqual(collection["status"], "success")
        self.assertEqual(collection["coverage"], "partial")
        self.assertTrue(collection["started_at"])
        self.assertTrue(collection["finished_at"])
        self.assertEqual(collection["counters"]["received"], 14)
        self.assertEqual(collection["counters"]["parsed"], 14)
        self.assertEqual(collection["counters"]["retained"], 14)
        self.assertEqual(collection["counters"]["field_observations"], 107)
        self.assertEqual(collection["counters"]["rejected"], 0)
        self.assertNotIn("counts", collection)
        self.assertEqual(collection["collection_id"], report["ufcalendar"]["field_observations"][0]["collection_id"])
        self.assertEqual(len({item["collection_id"] for item in report["ufcalendar"]["field_observations"]}), 1)
        self.assertEqual(len({item["observation_id"] for item in report["ufcalendar"]["field_observations"]}), 107)
        self.assertTrue(all(
            "local_entity_id" in item and item["local_entity_id"] is None
            for item in report["ufcalendar"]["field_observations"]
        ))
        self.assertEqual(
            collection["field_coverage"]["event"]["event.title"]["limitation"],
            "Au moins une valeur a été observée dans la réponse ; la couverture de tous les enregistrements du périmètre n’est pas démontrée."
        )
        self.assertIn("fight.status", collection["scope"]["fields_requested"])
        self.assertEqual(resolution["mode"], "simulation_only")
        self.assertFalse(resolution["side_effects"])
        self.assertEqual(resolution["input_issues"], [])
        canonical_count = report["ufcalendar"]["canonicalization"]["observation_count"]
        self.assertEqual(resolution["summary"]["observation_count"], canonical_count)
        self.assertEqual(len(resolution["fields"]), canonical_count)
        self.assertTrue(all(item["status"] == "RESOLVED" for item in resolution["fields"]))
        self.assertTrue(all(
            item["reliability"] == "NON-OFFICIAL — TO CONFIRM"
            for item in resolution["fields"]
        ))
        self.assertTrue(all(item["local_entity_id"] is None for item in resolution["fields"]))
        self.assertEqual(len(report["events"]), 1)
        self.assertEqual(
            len(report["events"][0]["ufcalendar_field_resolution"]),
            canonical_count,
        )
        self.assertFalse(report["database_writes"])
        self.assertFalse(report["automatic_publication"])
        self.assertEqual(report["ufcalendar"]["canonicalization"]["status"], "prepared")
        batch = report["ufcalendar"]["source_batch_preview"]
        self.assertEqual(batch["collection"]["collection_id"], collection["collection_id"])
        self.assertEqual(len(batch["observations"]), report["ufcalendar"]["canonicalization"]["observation_count"])
        self.assertTrue(batch["observations"])
        self.assertTrue(all(item["source_kind"] == "secondary" for item in batch["observations"]))
        self.assertTrue(all(item["field_path"].count(".") == 1 for item in batch["observations"]))
        self.assertTrue(report["ufcalendar"]["canonicalization"]["unmapped"])


    def test_requested_field_without_observation_remains_unknown_not_absent(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        sample["fields"] = [
            row for row in sample["fields"]
            if row["field_path"] != "fight.status"
        ]

        report = report_from_real_projection(sample)
        collection = report["ufcalendar"]["field_collections"][0]
        coverage = collection["field_coverage"]["fight"]["fight.status"]

        self.assertIn("fight.status", collection["scope"]["fields_requested"])
        self.assertEqual(coverage["state"], "unknown")
        self.assertEqual(coverage["basis"], "unknown")
        self.assertIsNone(coverage["evidence"])
        self.assertTrue(coverage["limitation"])
        self.assertNotEqual(coverage["state"], "not_provided")
        self.assertFalse(any(
            item["field_path"] == "fight.status"
            for item in report["ufcalendar"]["field_observations"]
        ))

    def test_field_observation_ids_are_scoped_to_each_collection(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        first = report_from_real_projection(sample, collection_id="40000000-0000-0000-0000-000000000011")
        second = report_from_real_projection(sample, collection_id="40000000-0000-0000-0000-000000000012")
        first_ids = {
            item["observation_id"]
            for item in first["ufcalendar"]["field_observations"]
        }
        second_ids = {
            item["observation_id"]
            for item in second["ufcalendar"]["field_observations"]
        }

        self.assertEqual(len(first_ids), 107)
        self.assertEqual(len(second_ids), 107)
        self.assertTrue(first_ids.isdisjoint(second_ids))
        self.assertTrue(all(
            item["collection_id"] == "40000000-0000-0000-0000-000000000011"
            and "40000000-0000-0000-0000-000000000011" in item["observation_id"]
            for item in first["ufcalendar"]["field_observations"]
        ))


    def test_canonical_projection_passes_source_registry_without_changing_pilot_report(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        report = report_from_real_projection(sample)
        collection = report["ufcalendar"]["field_collections"][0]
        original_observations = report["ufcalendar"]["field_observations"]
        original_collection = json.dumps(collection, sort_keys=True)
        original_observations_json = json.dumps(original_observations, sort_keys=True)

        canonical = adapter.canonicalize_field_observations(
            collection, original_observations
        )
        registry = get_source_registry()
        fields = (
            "event.title", "event.date",
            "fight.discipline", "fight.opponents", "fight.weight_class",
            "fight.rounds", "fight.order", "fight.status",
        )

        validation = registry.validate_collection(
            canonical["collection"], canonical["observations"]
        )
        self.assertTrue(validation["valid"], validation["issues"])
        self.assertTrue(
            report["ufcalendar"]["canonicalization"]["registry_validation"]["valid"]
        )
        self.assertEqual(len(original_observations), 107)
        self.assertEqual(len(canonical["observations"]), 80)
        self.assertEqual(
            canonical["collection"]["counters"]["field_observations"], 80
        )
        self.assertEqual(
            set(canonical["collection"]["scope"]["fields_requested"]),
            set(fields),
        )
        self.assertEqual(
            set(canonical["collection"]["field_coverage"]["event"]),
            {"event.title", "event.date"},
        )
        self.assertEqual(
            set(canonical["collection"]["field_coverage"]["fight"]),
            {
                "fight.discipline", "fight.opponents", "fight.weight_class",
                "fight.rounds", "fight.order", "fight.status",
            },
        )

        pfl_collection = copy.deepcopy(canonical["collection"])
        pfl_collection["scope"]["organizations"] = ["PFL"]
        pfl_observations = copy.deepcopy(canonical["observations"])
        for observation in pfl_observations:
            observation["organization_scope"] = "pfl"
            observation["organization_code"] = "PFL"
        pfl_validation = registry.validate_collection(
            pfl_collection, pfl_observations
        )
        self.assertTrue(pfl_validation["valid"], pfl_validation["issues"])

        first_fight = next(
            item for item in canonical["observations"]
            if item["entity_type"] == "fight"
            and item["external_id"] == "93823"
            and item["field_path"] == "fight.opponents"
        )
        self.assertEqual(
            first_fight["value"]["normalized"],
            ["Yair Rodriguez", "Steve Garcia"],
        )
        fight_discipline = next(
            item for item in canonical["observations"]
            if item["entity_type"] == "fight"
            and item["external_id"] == "93823"
            and item["field_path"] == "fight.discipline"
        )
        self.assertEqual(
            fight_discipline["value"]["normalized"],
            {
                "discipline": "mma",
                "origin": "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED",
            },
        )
        qualification = qualify_discipline(
            fight_discipline["value"]["normalized"],
            entity_type="fight",
            source_kind="secondary",
            organization_code="UFC",
        )
        self.assertEqual(qualification["discipline"], "MMA")
        self.assertEqual(
            qualification["origin"], "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED"
        )
        self.assertEqual(
            qualification["reason"], "DISCIPLINE_ORIGIN_UNDETERMINED"
        )
        self.assertEqual(
            sum(
                item.get("reason") == "EVENT_SPORT_ORIGIN_UNVERIFIED"
                and item.get("field_path") == "event.sport"
                and item.get("observation_id") is not None
                for item in canonical["unmapped"]
            ),
            1,
        )
        self.assertIn("fighters[0].name", first_fight["source_field_path"])
        self.assertIn("fighters[1].name", first_fight["source_field_path"])
        self.assertNotIn(
            "fight.section",
            {item["field_path"] for item in canonical["observations"]},
        )
        self.assertEqual(
            sum(
                item.get("reason") == "NO_CANONICAL_FIELD_MAPPING"
                and item.get("field_path") == "fight.section"
                and item.get("observation_id") is not None
                for item in canonical["unmapped"]
            ),
            13,
        )
        self.assertEqual(
            len(canonical["collection"]["unmapped_field_coverage"]), 2
        )
        self.assertEqual(
            json.dumps(collection, sort_keys=True), original_collection
        )
        self.assertEqual(
            json.dumps(original_observations, sort_keys=True),
            original_observations_json,
        )
        # The existing report still uses its historical simulation paths.
        self.assertIn(
            "event.sport",
            {item["field_path"] for item in original_observations},
        )


    def test_empty_canonical_projection_still_validates_registry_scope(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        initial_report = report_from_real_projection(sample)
        collection = initial_report["ufcalendar"]["field_collections"][0]
        canonical = adapter.canonicalize_field_observations(
            collection, initial_report["ufcalendar"]["persistence_observations"]
        )
        canonical["collection"]["scope"]["organizations"] = []
        canonical["collection"]["counters"]["field_observations"] = 0
        canonical["observations"] = []

        with patch(
            "sources.ufcalendar.report.adapter.canonicalize_field_observations",
            return_value=canonical,
        ):
            report = report_from_real_projection(sample)

        validation = report["ufcalendar"]["canonicalization"]["registry_validation"]
        self.assertFalse(validation["valid"])
        self.assertIn(
            "COLLECTION_ORGANIZATION_SCOPE_INVALID",
            {issue["reason"] for issue in validation["issues"]},
        )
        self.assertEqual(
            report["ufcalendar"]["canonicalization"]["observation_count"], 0
        )
        self.assertFalse(report["database_writes"])
        self.assertFalse(report["automatic_publication"])

    def test_opponent_pair_rejects_mismatched_shared_metadata(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        report = report_from_real_projection(sample)
        collection = report["ufcalendar"]["field_collections"][0]
        original = report["ufcalendar"]["field_observations"]
        mismatch_cases = (
            ("contract_version", "9.9-draft"),
            ("source_kind", "official"),
            ("source_record_id", "fight:other"),
            ("organization_scope", "PFL"),
            ("organization_code", "PFL"),
            ("observed_at", "2026-12-29T00:00:00Z"),
            ("parent_external_ids", {"event": "different-event"}),
            ("local_entity_id", "unverified-local-id"),
        )

        for field, conflicting_value in mismatch_cases:
            with self.subTest(field=field):
                observations = copy.deepcopy(original)
                opponent_b = next(
                    item for item in observations
                    if item.get("external_id") == "93823"
                    and item.get("field_path") == "fight.fighter_b.name"
                )
                opponent_b[field] = conflicting_value

                result = adapter.canonicalize_field_observations(
                    collection, observations
                )
                self.assertFalse(any(
                    item.get("external_id") == "93823"
                    and item.get("field_path") == "fight.opponents"
                    for item in result["observations"]
                ))
                issue = next(
                    item for item in result["unmapped"]
                    if item.get("source_record_id") == "fight:93823"
                    and item.get("reason") == "OPPONENT_METADATA_MISMATCH"
                )
                self.assertIn(field, issue["mismatched_fields"])

    def test_opponent_pair_requires_both_ordered_display_names(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        report = report_from_real_projection(sample)
        collection = report["ufcalendar"]["field_collections"][0]
        original = report["ufcalendar"]["field_observations"]

        cases = (
            ("missing_a_observation", "remove", "fight.fighter_a.name",
             ["fight.fighter_a.name"]),
            ("missing_b_observation", "remove", "fight.fighter_b.name",
             ["fight.fighter_b.name"]),
            ("unknown_a_value", "unknown", "fight.fighter_a.name",
             ["fight.fighter_a.name"]),
            ("blank_b_name", "blank", "fight.fighter_b.name",
             ["fight.fighter_b.name"]),
            ("both_names_unknown", "both_unknown", None, [
                "fight.fighter_a.name", "fight.fighter_b.name",
            ]),
        )

        for label, operation, target_path, expected_unavailable in cases:
            with self.subTest(case=label):
                observations = copy.deepcopy(original)
                target = next(
                    item for item in observations
                    if item.get("external_id") == "93823"
                    and item.get("field_path") == (
                        target_path or "fight.fighter_a.name"
                    )
                )

                if operation == "remove":
                    observations.remove(target)
                elif operation == "unknown":
                    target["value"] = {
                        "raw": None, "normalized": None, "state": "unknown",
                    }
                elif operation == "blank":
                    target["value"]["normalized"] = "   "
                elif operation == "both_unknown":
                    other = next(
                        item for item in observations
                        if item.get("external_id") == "93823"
                        and item.get("field_path") == "fight.fighter_b.name"
                    )
                    for row in (target, other):
                        row["value"] = {
                            "raw": None, "normalized": None, "state": "unknown",
                        }

                result = adapter.canonicalize_field_observations(
                    collection, observations
                )
                self.assertFalse(any(
                    item.get("external_id") == "93823"
                    and item.get("field_path") == "fight.opponents"
                    for item in result["observations"]
                ))
                issue = next(
                    item for item in result["unmapped"]
                    if item.get("external_id") == "93823"
                    and item.get("reason")
                    == "OPPONENT_DISPLAY_NAMES_UNAVAILABLE"
                )
                self.assertEqual(
                    issue["source_record_id"], "fight:93823"
                )
                self.assertEqual(
                    issue["unavailable_fields"], expected_unavailable
                )

    def test_opponent_pair_duplicate_field_is_reported_without_crashing(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        report = report_from_real_projection(sample)
        collection = report["ufcalendar"]["field_collections"][0]
        observations = copy.deepcopy(
            report["ufcalendar"]["field_observations"]
        )
        opponent_a = next(
            item for item in observations
            if item.get("external_id") == "93823"
            and item.get("field_path") == "fight.fighter_a.name"
        )
        observations.append(copy.deepcopy(opponent_a))

        result = adapter.canonicalize_field_observations(
            collection, observations
        )
        self.assertFalse(any(
            item.get("external_id") == "93823"
            and item.get("field_path") == "fight.opponents"
            for item in result["observations"]
        ))
        self.assertTrue(any(
            item.get("source_record_id") == "fight:93823"
            and item.get("reason") == "DUPLICATE_OPPONENT_FIELD"
            for item in result["unmapped"]
        ))

    def test_opponent_pair_rejects_mismatched_evidence_kind(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        report = report_from_real_projection(sample)
        collection = report["ufcalendar"]["field_collections"][0]
        observations = copy.deepcopy(
            report["ufcalendar"]["field_observations"]
        )
        opponent_a = next(
            item for item in observations
            if item.get("external_id") == "93823"
            and item.get("field_path") == "fight.fighter_a.name"
        )
        opponent_b = next(
            item for item in observations
            if item.get("external_id") == "93823"
            and item.get("field_path") == "fight.fighter_b.name"
        )
        opponent_a["evidence"]["kind"] = "response_payload"
        opponent_b["evidence"]["kind"] = "provider_record"

        result = adapter.canonicalize_field_observations(
            collection, observations
        )
        self.assertFalse(any(
            item.get("external_id") == "93823"
            and item.get("field_path") == "fight.opponents"
            for item in result["observations"]
        ))
        self.assertTrue(any(
            item.get("source_record_id") == "fight:93823"
            and item.get("reason") == "OPPONENT_EVIDENCE_INVALID_OR_MISMATCHED"
            for item in result["unmapped"]
        ))


if __name__ == "__main__":
    unittest.main()

"""Run the production resolver against all 13 bouts in a real UFCalendar sample, offline."""
import json
import unittest
from collections import defaultdict
from pathlib import Path

from collector.multisource_resolver import NON_OFFICIAL, RESOLVED, resolve_observations

FIXTURE = Path(__file__).with_name("fixtures") / "ufcalendar_real_resolver_sample.json"
SOURCE_ID = "ufcalendar_rest"
FIGHT_FIELD_PATHS = {
    "fight.sport",
    "fight.fighter_a.name",
    "fight.fighter_b.name",
    "fight.weight_class",
    "fight.scheduled_rounds",
    "fight.order",
    "fight.section",
    "fight.status",
}


def build_inputs(sample):
    collections = []
    observations = []
    field_paths = sorted({item["field_path"] for item in sample["fields"]})

    for index, item in enumerate(sample["fields"], start=1):
        collection_id = f"ufcalendar-real-{index:03d}"
        reference = item["evidence_reference"]
        locator = item["locator"]
        collections.append({
            "collection_id": collection_id,
            "source_id": SOURCE_ID,
            "source_kind": "secondary",
            "connector_version": "ufcalendar-rest",
            "scope": {
                "organizations": ["UFC"],
                "entity_types": [item["entity_type"]],
                "fields_requested": [item["field_path"]],
            },
            "field_coverage": {
                item["entity_type"]: {
                    item["field_path"]: {
                        "state": "returned",
                        "basis": "response_payload",
                        "evidence": {
                            "kind": "response_payload",
                            "reference": reference,
                            "locator": locator,
                        },
                    }
                }
            },
            "status": "success",
            "coverage": "partial",
        })
        observations.append({
            "observation_id": (
                f"ufcalendar-{item['entity_type']}-{item['external_id']}-"
                f"{item['field_path']}"
            ),
            "source_record_id": item["source_record_id"],
            "observation_kind": "field_value",
            "collection_id": collection_id,
            "source_id": SOURCE_ID,
            "source_kind": "secondary",
            "entity_type": item["entity_type"],
            "external_id": item["external_id"],
            "organization_scope": "UFC",
            "organization_code": "UFC",
            "field_path": item["field_path"],
            "source_field_path": item["field_path"],
            "value": {
                "raw": item["raw"],
                "normalized": item["normalized"],
                "state": "value",
            },
            "observed_at": sample["fixture_metadata"]["observed_at"],
            "source_updated_at": None,
            "evidence": {
                "url": item["source_url"],
                "reference": reference,
                "locator": locator,
            },
        })

    source_registry = {
        SOURCE_ID: {
            "kind": "secondary",
            "organizations": ["UFC"],
            "fields": field_paths,
        }
    }
    eligible_sources = {
        field_path: {"ufc": [SOURCE_ID]} for field_path in field_paths
    }
    return collections, observations, eligible_sources, source_registry


class RealUFCalendarResolverFixtureTests(unittest.TestCase):
    def test_all_13_real_bouts_resolve_without_synthetic_shortcuts(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        metadata = sample["fixture_metadata"]
        collections, observations, eligible_sources, source_registry = build_inputs(sample)

        self.assertEqual(metadata["fight_count"], 13)
        self.assertEqual(len(metadata["fight_provider_ids"]), 13)
        self.assertEqual(len(set(metadata["fight_provider_ids"])), 13)
        self.assertEqual(len(sample["fields"]), 107)
        observation_ids = [item["observation_id"] for item in observations]
        self.assertEqual(len(observation_ids), len(set(observation_ids)))

        report = resolve_observations(
            collections,
            observations,
            eligible_sources=eligible_sources,
            source_registry=source_registry,
        )

        self.assertEqual(report["mode"], "simulation_only")
        self.assertFalse(report["side_effects"])
        self.assertEqual(report["summary"]["observation_count"], 107)
        self.assertEqual(report["input_issues"], [])
        self.assertEqual(len(report["fields"]), 107)
        self.assertTrue(all(item["status"] == RESOLVED for item in report["fields"]))
        self.assertTrue(all(item["reliability"] == NON_OFFICIAL for item in report["fields"]))
        self.assertTrue(all(item["selected_source_ids"] == [SOURCE_ID] for item in report["fields"]))

        fields = {}
        fights_by_id = defaultdict(dict)
        for result in report["fields"]:
            selected = result["selected_observations"]
            self.assertEqual(len(selected), 1)
            source_record_id = selected[0]["source_record_id"]
            fields[(result["entity_type"], source_record_id, result["field_path"])] = result
            if result["entity_type"] == "fight":
                fights_by_id[source_record_id.removeprefix("fight:")][result["field_path"]] = result

        self.assertEqual(
            fields[("event", "event:3554", "event.title")]["value"],
            "UFC Fight Night: Rodriguez vs Garcia",
        )
        self.assertEqual(fields[("event", "event:3554", "event.date")]["value"], "2027-01-16")
        self.assertEqual(
            fields[("event", "event:3554", "event.sport")]["discipline_qualification"]["discipline"],
            "MMA",
        )

        expected_ids = set(metadata["fight_provider_ids"])
        self.assertEqual(set(fights_by_id), expected_ids)
        self.assertEqual(len(fights_by_id), 13)
        for fight_id, fight_fields in fights_by_id.items():
            with self.subTest(fight_id=fight_id):
                self.assertEqual(set(fight_fields), FIGHT_FIELD_PATHS)
                self.assertTrue(all(item["status"] == RESOLVED for item in fight_fields.values()))
                self.assertTrue(all(
                    item["reliability"] == NON_OFFICIAL
                    for item in fight_fields.values()
                ))
                self.assertEqual(
                    fight_fields["fight.sport"]["discipline_qualification"]["discipline"],
                    "MMA",
                )
                self.assertIsNone(fight_fields["fight.sport"]["local_entity_id"])

        first = fights_by_id["93823"]
        self.assertEqual(first["fight.fighter_a.name"]["value"], "Yair Rodriguez")
        self.assertEqual(first["fight.fighter_b.name"]["value"], "Steve Garcia")
        self.assertEqual(first["fight.weight_class"]["value"], "Featherweight")
        self.assertEqual(first["fight.scheduled_rounds"]["value"], 5)
        self.assertEqual(first["fight.order"]["value"], 1)
        self.assertEqual(first["fight.section"]["value"], "main")
        self.assertEqual(first["fight.status"]["value"], "announced")

        visibility = report["event_visibility"]
        self.assertEqual(len(visibility), 1)
        self.assertTrue(visibility[0]["visible"])
        self.assertEqual(visibility[0]["reason"], "TITLE_AND_DATE_USABLE")
        self.assertTrue(all(item["local_entity_id"] is None for item in report["fields"]))
        self.assertEqual(report["identity_candidates"], [])
        self.assertEqual(report["summary"]["candidate_identity_count"], 0)


if __name__ == "__main__":
    unittest.main()

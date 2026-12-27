"""Run the production resolver against a reduced real UFCalendar sample, offline."""
import json
import unittest
from pathlib import Path

from collector.multisource_resolver import (
    NON_OFFICIAL,
    RESOLVED,
    resolve_observations,
)

FIXTURE = Path(__file__).with_name("fixtures") / "ufcalendar_real_resolver_sample.json"
SOURCE_ID = "ufcalendar_rest"


def build_inputs(sample):
    collections = []
    observations = []
    field_paths = sorted({item["field_path"] for item in sample["fields"]})

    for index, item in enumerate(sample["fields"], start=1):
        collection_id = f"ufcalendar-real-{index:02d}"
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
            "observation_id": f"ufcalendar-{item['entity_type']}-{item['field_path']}",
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
    def test_real_secondary_sample_resolves_without_synthetic_shortcuts(self):
        sample = json.loads(FIXTURE.read_text(encoding="utf-8"))
        collections, observations, eligible_sources, source_registry = build_inputs(sample)

        report = resolve_observations(
            collections,
            observations,
            eligible_sources=eligible_sources,
            source_registry=source_registry,
        )

        self.assertEqual(report["mode"], "simulation_only")
        self.assertFalse(report["side_effects"])
        self.assertEqual(report["summary"]["observation_count"], len(sample["fields"]))
        self.assertEqual(report["input_issues"], [])
        self.assertEqual(len(report["fields"]), len(sample["fields"]))
        self.assertTrue(all(item["status"] == RESOLVED for item in report["fields"]))
        self.assertTrue(all(item["reliability"] == NON_OFFICIAL for item in report["fields"]))
        self.assertTrue(all(item["selected_source_ids"] == [SOURCE_ID] for item in report["fields"]))

        fields = {(item["entity_type"], item["field_path"]): item for item in report["fields"]}
        self.assertEqual(fields[("event", "event.title")]["value"],
                         "UFC Fight Night: Rodriguez vs Garcia")
        self.assertEqual(fields[("event", "event.date")]["value"], "2027-01-16")
        self.assertEqual(fields[("event", "event.sport")]["discipline_qualification"]["discipline"], "MMA")
        self.assertEqual(fields[("fight", "fight.sport")]["discipline_qualification"]["discipline"], "MMA")
        self.assertEqual(fields[("fight", "fight.fighter_a.name")]["value"], "Yair Rodriguez")
        self.assertEqual(fields[("fight", "fight.fighter_b.name")]["value"], "Steve Garcia")
        self.assertEqual(fields[("fight", "fight.weight_class")]["value"], "Featherweight")
        self.assertEqual(fields[("fight", "fight.scheduled_rounds")]["value"], 5)

        visibility = report["event_visibility"]
        self.assertEqual(len(visibility), 1)
        self.assertTrue(visibility[0]["visible"])
        self.assertEqual(visibility[0]["reason"], "TITLE_AND_DATE_USABLE")
        self.assertIsNone(fields[("event", "event.title")]["local_entity_id"])
        self.assertEqual(report["identity_candidates"], [])
        self.assertEqual(report["summary"]["candidate_identity_count"], 0)


if __name__ == "__main__":
    unittest.main()

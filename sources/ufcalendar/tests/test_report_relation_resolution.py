"""Offline tests for UFCalendar report integration with the common relation resolver."""
import unittest

from sources.ufcalendar.report import build_report


def relation(observation_id, source_external_id, target_external_id, event_id="event-1"):
    return {
        "observation_id": observation_id,
        "observation_kind": "entity_relation",
        "source_record_id": observation_id,
        "collection_id": "40000000-0000-0000-0000-000000000021",
        "contract_version": "1.0-draft",
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "entity_type": "fighter",
        "external_id": source_external_id,
        "local_entity_id": None,
        "parent_external_ids": {"event": event_id},
        "organization_scope": "UFC",
        "organization_code": "UFC",
        "field_path": "fighter.identity_redirect",
        "value": {
            "raw": {},
            "normalized": {
                "source_external_id": source_external_id,
                "target_external_id": target_external_id,
            },
            "state": "value",
        },
        "observed_at": "2026-12-22T18:40:06.854Z",
        "evidence": {
            "url": "https://api.ufcalendar.com/v1/changes",
            "reference": "ufcalendar_rest:change:" + observation_id,
            "locator": "data[].after.merged_from_id+data[].after.merged_into_id",
        },
    }


def make_report(relations):
    return build_report(
        observations=[], rejected=[], orgs={}, duplicates=0,
        changes={}, merges={}, skipped_changes={},
        entity_relation_observations=relations, entity_relation_skipped={},
        relation_collection_id="40000000-0000-0000-0000-000000000021", cards={},
        state={"pages": {"events": 0}, "errors": [], "truncated": [], "not_fetched": []},
        baseline=[], today="2026-12-27", since="2026-12-20", calls=[], call_cap=4,
    )


class UFCalendarReportRelationResolutionTests(unittest.TestCase):
    def test_report_exposes_common_resolver_result_without_side_effects(self):
        raw = relation("change-1", "314521", "33100")
        report = make_report([raw])
        resolution = report["ufcalendar"]["entity_relation_resolution"]

        self.assertEqual(report["ufcalendar"]["entity_relation_observations"], [raw])
        self.assertEqual(report["ufcalendar"]["field_collections_count"], 1)
        collection = report["ufcalendar"]["field_collections"][0]
        self.assertEqual(collection["scope"]["entity_types"], ["event", "fight", "fighter"])
        self.assertEqual(collection["counters"]["entity_relation_observations"], 1)
        self.assertEqual(report["ufcalendar"]["persistence_observations"], [raw])
        batch = report["ufcalendar"]["source_batch_preview"]
        self.assertEqual(len(batch["observations"]), 1)
        self.assertEqual(batch["observations"][0]["field_path"], "fighter.identity_redirect")
        self.assertEqual(batch["observations"][0]["observation_kind"], "entity_relation")
        self.assertEqual(resolution["mode"], "simulation_only")
        self.assertFalse(resolution["side_effects"])
        self.assertEqual(resolution["input_issues"], [])
        self.assertEqual(len(resolution["relations"]), 1)
        result = resolution["relations"][0]
        self.assertEqual(result["identity_status"], "redirect_recorded")
        self.assertEqual(result["relation"]["source_external_id"], "314521")
        self.assertEqual(result["relation"]["target_external_id"], "33100")
        self.assertFalse(result["local_identity_merged"])
        self.assertFalse(result["automatic_local_mutation"])
        self.assertFalse(report["database_writes"])
        self.assertFalse(report["automatic_publication"])

    def test_report_surfaces_redirect_cycles_as_ambiguous(self):
        report = make_report([
            relation("change-a", "fighter-a", "fighter-b"),
            relation("change-b", "fighter-b", "fighter-a"),
        ])
        results = report["ufcalendar"]["entity_relation_resolution"]["relations"]
        self.assertEqual({item["identity_status"] for item in results}, {"ambiguous_cycle"})
        self.assertTrue(all(not item["local_identity_merged"] for item in results))

    def test_report_surfaces_conflicting_redirect_targets_as_ambiguous(self):
        report = make_report([
            relation("change-a", "fighter-a", "fighter-b"),
            relation("change-b", "fighter-a", "fighter-c"),
        ])
        results = report["ufcalendar"]["entity_relation_resolution"]["relations"]
        self.assertEqual({item["identity_status"] for item in results}, {"ambiguous_conflict"})
        self.assertTrue(all(not item["automatic_local_mutation"] for item in results))


if __name__ == "__main__":
    unittest.main()

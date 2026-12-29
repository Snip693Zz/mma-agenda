"""Offline regression for a real UFCalendar fighter merge report projection."""
import json
import unittest
from pathlib import Path

from collector.multisource_resolver import resolve_observations
from sources.ufcalendar import adapter as ufcalendar_adapter
from sources.ufcalendar.report import build_report

FIXTURE = Path(__file__).with_name("fixtures") / "ufcalendar_real_fighter_merge.json"


class RealUFCalendarFighterMergeTests(unittest.TestCase):
    def test_real_report_merge_is_parsed_and_resolved_without_local_mutation(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        change = fixture["adapter_input"]

        # Exercise the actual UFCalendar change parser with the compact report projection.
        events, merges, skipped = ufcalendar_adapter.summarize_changes([change])
        self.assertEqual(merges, {"314521": "33100"})
        self.assertEqual(skipped, {
            "malformed": 0,
            "no_event": 0,
            "org_not_admissible": 0,
            "merge_org_not_admissible": 0,
        })
        self.assertEqual(list(events), ["3541"])
        summary_entry = events["3541"]["entries"][0]
        self.assertEqual(summary_entry["change_id"], 2422)
        self.assertEqual(summary_entry["kind"], "fighter-merged")
        self.assertEqual(summary_entry["observed_at"], "2026-12-22T18:40:06.854Z")
        self.assertEqual(summary_entry["before"], {"fight_id": 95694})
        self.assertEqual(summary_entry["after"]["fight_id"], 95694)
        self.assertEqual(summary_entry["after"]["merged_from_id"], 314521)
        self.assertEqual(summary_entry["after"]["merged_into_id"], 33100)

        relations, skipped_relations = ufcalendar_adapter.build_relation_observations(
            [change], collection_id="40000000-0000-0000-0000-000000000041"
        )
        self.assertEqual(skipped_relations, {
            "malformed": 0,
            "no_event": 0,
            "org_not_admissible": 0,
            "invalid_change_id": 0,
            "invalid_redirect": 0,
            "invalid_observed_at": 0,
        })
        self.assertEqual(len(relations), 1)
        relation = relations[0]
        self.assertEqual(relation["observation_kind"], "entity_relation")
        self.assertEqual(relation["contract_version"], "1.0-draft")
        self.assertEqual(relation["source_id"], "ufcalendar_rest")
        self.assertEqual(relation["source_kind"], "secondary")
        self.assertEqual(relation["collection_id"], "40000000-0000-0000-0000-000000000041")
        self.assertEqual(relation["source_record_id"], "2422")
        self.assertEqual(relation["external_id"], "314521")
        self.assertEqual(relation["parent_external_ids"], {
            "event": "3541", "fight": "95694"
        })
        self.assertEqual(relation["value"]["normalized"], {
            "source_external_id": "314521",
            "target_external_id": "33100",
        })
        self.assertEqual(relation["observed_at"], "2026-12-22T18:40:06.854Z")
        self.assertEqual(relation["evidence"]["locator"], "data[].after.merged_from_id+data[].after.merged_into_id")
        self.assertEqual(relation["evidence"]["url"], "https://api.ufcalendar.com/v1/changes")
        self.assertEqual(relation["evidence"]["reference"], "ufcalendar_rest:change:2422")
        self.assertIsNone(relation["local_entity_id"])
        repeated_relations, _ = ufcalendar_adapter.build_relation_observations(
            [change], collection_id="40000000-0000-0000-0000-000000000042"
        )
        self.assertEqual(len(repeated_relations), 1)
        self.assertNotEqual(
            relation["observation_id"],
            repeated_relations[0]["observation_id"],
        )
        self.assertIn("40000000-0000-0000-0000-000000000041", relation["observation_id"])
        self.assertIn(
            "40000000-0000-0000-0000-000000000042",
            repeated_relations[0]["observation_id"],
        )
        self.assertIsNone(repeated_relations[0]["local_entity_id"])

        report = resolve_observations([], [relation])
        self.assertEqual(report["mode"], "simulation_only")
        self.assertFalse(report["side_effects"])
        self.assertEqual(report["input_issues"], [])
        self.assertEqual(len(report["relations"]), 1)
        resolved = report["relations"][0]
        self.assertEqual(resolved["identity_status"], "redirect_recorded")
        self.assertEqual(resolved["external_id"], "314521")
        self.assertEqual(resolved["relation"], {
            "source_external_id": "314521",
            "target_external_id": "33100",
        })
        self.assertFalse(resolved["local_identity_merged"])
        self.assertFalse(resolved["automatic_local_mutation"])

        # Le rapport du pilote exécute désormais lui-même le résolveur commun.
        pilot_report = build_report(
            observations=[], rejected=[], orgs={}, duplicates=0,
            changes={}, merges={}, skipped_changes={},
            entity_relation_observations=relations, entity_relation_skipped=skipped_relations,
            relation_collection_id='40000000-0000-0000-0000-000000000041', cards={},
            state={'pages': {'events': 0}, 'errors': [], 'truncated': [], 'not_fetched': []},
            baseline=[], today='2026-12-27', since='2026-12-20', calls=[], call_cap=4,
        )
        integrated = pilot_report['ufcalendar']['entity_relation_resolution']
        self.assertEqual(integrated['mode'], 'simulation_only')
        self.assertFalse(integrated['side_effects'])
        self.assertEqual(integrated['input_issues'], [])
        self.assertEqual(integrated['relations'][0]['identity_status'], 'redirect_recorded')
        self.assertEqual(integrated['relations'][0]['relation']['target_external_id'], '33100')
        self.assertFalse(integrated['relations'][0]['local_identity_merged'])
        self.assertFalse(integrated['relations'][0]['automatic_local_mutation'])
        self.assertEqual(pilot_report['database_writes'], False)
        self.assertEqual(pilot_report['automatic_publication'], False)


if __name__ == "__main__":
    unittest.main()

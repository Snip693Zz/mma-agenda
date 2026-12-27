"""Offline regression for a real UFCalendar fighter merge report projection."""
import json
import unittest
from pathlib import Path

from collector.multisource_resolver import resolve_observations
from sources.ufcalendar import adapter as ufcalendar_adapter

FIXTURE = Path(__file__).with_name("fixtures") / "ufcalendar_real_fighter_merge.json"
RUN_URL = "https://github.com/Snip693Zz/mma-agenda/actions/runs/51900263247"


def relation_from_report_entry(entry, *, event_id, organization, metadata):
    """Test-only bridge from the current adapter summary to the common relation contract.

    The production adapter currently returns a fighter_merges mapping; it does not
    yet emit entity_relation observations. This helper makes that missing boundary
    explicit without changing production code.
    """
    after = entry["after"]
    source_external_id = str(after["merged_from_id"])
    target_external_id = str(after["merged_into_id"])
    fight_id = after.get("fight_id")
    return {
        "observation_id": f"ufcalendar-change-{entry['change_id']}-fighter-identity-redirect",
        "observation_kind": "entity_relation",
        "source_record_id": str(entry["change_id"]),
        "collection_id": "ufcalendar-report-51900263247",
        "source_id": metadata["source_id"],
        "source_kind": metadata["source_kind"],
        "entity_type": "fighter",
        "external_id": source_external_id,
        "parent_external_ids": {
            "event": str(event_id),
            **({"fight": str(fight_id)} if fight_id is not None else {}),
        },
        "organization_scope": organization,
        "organization_code": organization,
        "field_path": "fighter.identity_redirect",
        "source_field_path": "changes.after.merged_from_id+merged_into_id",
        "value": {
            "raw": after,
            "normalized": {
                "source_external_id": source_external_id,
                "target_external_id": target_external_id,
            },
            "state": "value",
        },
        "observed_at": entry["observed_at"],
        "source_updated_at": None,
        "evidence": {
            "url": RUN_URL,
            "reference": "artifact:rapport-ufcalendar.json",
            "locator": metadata["report_locator"],
        },
    }


class RealUFCalendarFighterMergeTests(unittest.TestCase):
    def test_real_report_merge_is_parsed_and_resolved_without_local_mutation(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        metadata = fixture["fixture_metadata"]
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

        relation = relation_from_report_entry(
            summary_entry,
            event_id=events["3541"]["provider_event_id"],
            organization=metadata["organization"],
            metadata=metadata,
        )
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
        self.assertEqual(relation["evidence"]["locator"], metadata["report_locator"])
        self.assertEqual(relation["evidence"]["url"], RUN_URL)
        self.assertNotIn("local_entity_id", relation)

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


if __name__ == "__main__":
    unittest.main()

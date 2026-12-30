"""One-off execution audit against the real persisted UFCalendar registry rows.

The fixture was exported through public.read_resolver_context_v1 (read-only).
This test executes the exact PR resolver code in memory and performs no I/O.
"""
import json
import unittest
from collections import Counter
from pathlib import Path

from collector.multisource_resolver import resolve_observations
from sources.ufcalendar.persistence import resolver_inputs_from_registry


FIXTURE = (
    Path(__file__).parent
    / "fixtures"
    / "real-registry-observations-20261230.json"
)
EXPECTED_COMMIT = "3b50c614b621dddebaf1e006ee77a0024752ed57"
EXPECTED_RESOLVER_BLOB = "ae6a35bead07a0abd7e4488e6bb8fae2c0b7eaae"
EXPECTED_PERSISTENCE_BLOB = "54efa85905563bcc8de2f226c888d4202fd73b77"


class RealRegistryObservationResolverAudit(unittest.TestCase):
    def test_exact_persisted_observations_through_full_resolver(self):
        fixture = json.loads(FIXTURE.read_text(encoding="utf-8"))
        provenance = fixture["provenance"]
        self.assertEqual(provenance["repository_commit"], EXPECTED_COMMIT)
        self.assertEqual(provenance["resolver_blob_sha"], EXPECTED_RESOLVER_BLOB)
        self.assertEqual(provenance["persistence_blob_sha"], EXPECTED_PERSISTENCE_BLOB)
        self.assertEqual(
            provenance["retrieval"],
            "public.read_resolver_context_v1",
        )

        observation_rows = fixture["observation_rows"]
        self.assertEqual(len(fixture["collection_rows"]), 1)
        self.assertEqual(len(observation_rows), 99)
        self.assertEqual(
            len({row["observation_id"] for row in observation_rows}),
            99,
        )
        self.assertEqual(
            sum(row["observation_kind"] == "field_value" for row in observation_rows),
            98,
        )
        self.assertEqual(
            sum(row["observation_kind"] == "entity_relation" for row in observation_rows),
            1,
        )
        self.assertEqual(fixture["identity_link_rows"], [])
        self.assertEqual(fixture["source_lineage_rows"], [])

        inputs = resolver_inputs_from_registry(
            fixture["collection_rows"],
            observation_rows,
            fixture["identity_link_rows"],
            fixture["source_lineage_rows"],
        )
        result = resolve_observations(**inputs)

        status_counts = Counter(field["status"] for field in result["fields"])
        path_status_counts = {
            path: dict(Counter(
                field["status"]
                for field in result["fields"]
                if field["field_path"] == path
            ))
            for path in sorted({field["field_path"] for field in result["fields"]})
        }
        discipline = [
            field for field in result["fields"]
            if field["field_path"] == "fight.discipline"
        ]
        qualification_counts = Counter(
            (
                field["discipline_qualification"].get("discipline"),
                field["discipline_qualification"].get("origin"),
                field["discipline_qualification"].get("reason"),
            )
            for field in discipline
        )
        report = {
            "repository_commit": EXPECTED_COMMIT,
            "resolver_blob_sha": EXPECTED_RESOLVER_BLOB,
            "persistence_blob_sha": EXPECTED_PERSISTENCE_BLOB,
            "collection_id": provenance["collection_id"],
            "observation_count": len(observation_rows),
            "field_observation_count": 98,
            "relation_observation_count": 1,
            "resolver_summary": result["summary"],
            "status_counts": dict(sorted(status_counts.items())),
            "field_path_status_counts": path_status_counts,
            "event_visibility": result["event_visibility"],
            "identity_candidates": result["identity_candidates"],
            "relation_reports": result["relations"],
            "discipline_qualification_counts": [
                {"discipline": key[0], "origin": key[1], "reason": key[2], "count": count}
                for key, count in sorted(
                    qualification_counts.items(),
                    key=lambda item: tuple(str(part) for part in item[0]),
                )
            ],
            "side_effects": result["side_effects"],
        }
        print(
            "\nREAL_UFCALENDAR_REGISTRY_RESOLVER_AUDIT="
            + json.dumps(report, ensure_ascii=False, sort_keys=True)
        )

        self.assertEqual(result["summary"]["observation_count"], 99)
        self.assertEqual(result["summary"]["field_count"], 98)
        self.assertEqual(result["summary"]["input_issue_count"], 0)
        self.assertEqual(result["summary"]["identity_registry_entry_count"], 0)
        self.assertEqual(result["summary"]["source_relationship_count"], 0)
        self.assertEqual(result["identity_candidates"], [])
        self.assertFalse(result["side_effects"])
        self.assertTrue(all(field["local_entity_id"] is None for field in result["fields"]))
        self.assertEqual(status_counts, {"RESOLVED": 98})
        self.assertEqual(len(result["event_visibility"]), 10)
        self.assertTrue(all(item["visible"] for item in result["event_visibility"]))
        self.assertEqual(result["summary"]["event_visible_count"], 10)
        self.assertEqual(len(discipline), 13)
        self.assertTrue(all(
            field["discipline_qualification"].get("origin")
            == "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED"
            for field in discipline
        ))
        self.assertTrue(all(
            field["discipline_qualification"].get("reason")
            == "DISCIPLINE_ORIGIN_UNDETERMINED"
            for field in discipline
        ))


if __name__ == "__main__":
    unittest.main()

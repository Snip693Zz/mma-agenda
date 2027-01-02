"""Offline contract tests for dynamic UFCalendar report persistence."""
import unittest

from collector.ufcalendar_dynamic_registry_persist import (
    DynamicReportError,
    build_batch_from_report,
)

COLLECTION_ID = "40000000-0000-0000-0000-000000000091"


def report(status="partial", observations=None):
    rows = observations if observations is not None else [{
        "observation_id": "dynamic-observation-1",
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
        "observation_kind": "field_value",
        "organization_scope": "ufc",
        "local_entity_id": None,
    }]
    collection = {
        "collection_id": COLLECTION_ID,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
        "status": "partial" if status == "partial" else "success",
        "coverage": "partial",
    }
    return {
        "pilot": "ufcalendar_rest",
        "source_kind": "secondary",
        "database_writes": False,
        "automatic_publication": False,
        "ufcalendar": {
            "collection_status": status,
            "source_batch_preview": {
                "collection": collection,
                "observations": rows,
            },
        },
    }


class DynamicUFCalendarPersistenceTests(unittest.TestCase):
    def test_accepts_partial_live_collection_without_promoting_coverage(self):
        value = report("partial")
        batch = build_batch_from_report(value)
        self.assertEqual(batch["collection"]["status"], "partial")
        self.assertEqual(batch["collection"]["coverage"], "partial")
        self.assertEqual(len(batch["observations"]), 1)

    def test_accepts_successful_collection_but_keeps_partial_coverage(self):
        batch = build_batch_from_report(report("complete"))
        self.assertEqual(batch["collection"]["status"], "success")
        self.assertEqual(batch["collection"]["coverage"], "partial")

    def test_rejects_failed_or_unknown_collection(self):
        for status in ("failed", "unknown", None):
            with self.subTest(status=status):
                with self.assertRaises(DynamicReportError):
                    build_batch_from_report(report(status))

    def test_rejects_report_with_database_writes_or_publication_enabled(self):
        for key, value in (("database_writes", True), ("automatic_publication", True)):
            with self.subTest(key=key):
                item = report()
                item[key] = value
                with self.assertRaises(DynamicReportError):
                    build_batch_from_report(item)

    def test_rejects_wrong_pilot_or_source_kind(self):
        for key, value in (("pilot", "another_source"), ("source_kind", "official")):
            with self.subTest(key=key):
                item = report()
                item[key] = value
                with self.assertRaises(DynamicReportError):
                    build_batch_from_report(item)

    def test_rejects_empty_batch(self):
        with self.assertRaisesRegex(DynamicReportError, "vide"):
            build_batch_from_report(report(observations=[]))

    def test_rejects_duplicate_observation_ids(self):
        row = report()["ufcalendar"]["source_batch_preview"]["observations"][0]
        with self.assertRaises(DynamicReportError):
            build_batch_from_report(report(observations=[row, dict(row)]))

    def test_rejects_local_identity_and_out_of_scope_organization(self):
        for field, value in (("local_entity_id", COLLECTION_ID), ("organization_scope", "bkfc")):
            with self.subTest(field=field):
                row = dict(report()["ufcalendar"]["source_batch_preview"]["observations"][0])
                row[field] = value
                with self.assertRaises(DynamicReportError):
                    build_batch_from_report(report(observations=[row]))

    def test_rejects_collection_metadata_mismatch(self):
        item = report()
        item["ufcalendar"]["source_batch_preview"]["collection"]["status"] = "success"
        with self.assertRaises(DynamicReportError):
            build_batch_from_report(item)


if __name__ == "__main__":
    unittest.main()

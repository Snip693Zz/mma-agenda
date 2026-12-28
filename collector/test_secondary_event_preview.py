"""Synthetic offline tests for the secondary event preview."""
import copy
import unittest

from secondary_event_preview import build_secondary_event_preview

CANONICAL = "8c2f2a2a-0f65-4b1f-8b5a-8d0d1e4d7a11"
OTHER_CANONICAL = "2e7f2c51-8b2f-4ef7-9e7b-8d2b88e1d211"


def resolved_field(path, value, source_kind="secondary", reliability="NON-OFFICIAL — TO CONFIRM",
                   status="RESOLVED", canonical=CANONICAL, entity_key="local:event:" + CANONICAL,
                   observed_at="2026-12-28T10:00:00Z", source_updated_at=None, reasons=None):
    return {
        "entity_key": entity_key,
        "entity_type": "event",
        "local_entity_id": canonical,
        "field_path": path,
        "status": status,
        "value": value,
        "reliability": reliability if status == "RESOLVED" else None,
        "selected_observations": ([{
            "observation_id": "obs-" + path,
            "source_id": "secondary_alpha" if source_kind == "secondary" else "official_alpha",
            "source_kind": source_kind,
            "observed_at": observed_at,
            "source_updated_at": source_updated_at,
            "evidence": {"url": "https://example.invalid/source", "locator": path},
        }] if status == "RESOLVED" else []),
        "reasons": reasons or ([] if status == "RESOLVED" else ["SAME_LEVEL_CONFLICT"]),
        "official_coverage": "incomplete",
        "alternatives": [],
    }


def report(*fields):
    return {"fields": list(fields)}


def verified_link(canonical=CANONICAL, legacy="legacy-event-1"):
    return {
        "canonical_entity_id": canonical,
        "historical_event_id": legacy,
        "status": "verified",
        "basis": "explicit_historical_event_id_mapping",
        "evidence": {"kind": "synthetic_fixture", "reference": "fixture:verified-link"},
    }


def reference_event(fields=None, legacy="legacy-event-1"):
    return {"id": legacy, "org": "UFC", "fields": fields or {}}


class SecondaryEventPreviewTests(unittest.TestCase):
    def preview(self, fields, links=None, references=None):
        return build_secondary_event_preview(
            report(*fields), links if links is not None else [verified_link()],
            references if references is not None else [reference_event()],
            allow_synthetic_evidence=True,
        )["events"][0]

    def test_preserves_official_title_against_secondary_difference(self):
        baseline = reference_event({"event.title": {
            "value": "Official Night", "source_kind": "official", "reliability": "OFFICIAL"
        }})
        result = self.preview([
            resolved_field("event.title", "Secondary Night"),
            resolved_field("event.date", "2027-03-01"),
        ], references=[baseline])
        self.assertEqual(result["fields"]["event.title"]["value"], "Official Night")
        self.assertEqual(result["fields"]["event.title"]["action"], "KEEP_EXISTING")
        self.assertEqual(result["fields"]["event.date"]["action"], "ADD")
        self.assertTrue(result["display_eligible"])

    def test_secondary_date_fills_missing_date(self):
        baseline = reference_event({"event.title": {
            "value": "Known Night", "source_kind": "official", "reliability": "OFFICIAL"
        }})
        result = self.preview([
            resolved_field("event.title", "Known Night", "official", "OFFICIAL"),
            resolved_field("event.date", "2027-04-04", reasons=["SECONDARY_VALUE_SELECTED", "INCOMPLETE_OFFICIAL_COVERAGE"]),
        ], references=[baseline])
        self.assertEqual(result["fields"]["event.date"]["value"], "2027-04-04")
        self.assertEqual(result["fields"]["event.date"]["action"], "ADD")
        self.assertIn("INCOMPLETE_OFFICIAL_COVERAGE", result["fields"]["event.date"]["reasons"])

    def test_conflicting_unresolved_field_is_not_selected(self):
        result = self.preview([
            resolved_field("event.title", None, status="CONFLICT"),
            resolved_field("event.date", "2027-05-05"),
        ])
        self.assertEqual(result["fields"]["event.title"]["action"], "BLOCKED")
        self.assertFalse(result["display_eligible"])

    def test_unverified_identity_never_uses_local_id_claim(self):
        field = resolved_field("event.title", "A Night", canonical=None,
                               entity_key="external:event:unverified")
        result = self.preview([field, resolved_field("event.date", "2027-06-06", canonical=None,
                                                     entity_key="external:event:unverified")])
        self.assertEqual(result["preview_status"], "IDENTITY_UNRESOLVED")
        self.assertFalse(result["display_eligible"])
        self.assertIn("CANONICAL_EVENT_IDENTITY_NOT_VERIFIED", result["issues"])

    def test_unverified_historical_link_is_rejected(self):
        link = verified_link()
        link["status"] = "candidate"
        result = self.preview([
            resolved_field("event.title", "A Night"),
            resolved_field("event.date", "2027-07-07"),
        ], links=[link])
        self.assertIsNone(result["historical_event_id"])
        self.assertEqual(result["preview_status"], "IDENTITY_OR_REFERENCE_BLOCKED")
        self.assertFalse(result["display_eligible"])

    def test_matching_title_and_date_do_not_create_a_historical_identity_link(self):
        baseline = reference_event({
            "event.title": {"value": "Same Night", "source_kind": "official", "reliability": "OFFICIAL"},
            "event.date": {"value": "2027-08-08", "source_kind": "official", "reliability": "OFFICIAL"},
        })
        result = self.preview([
            resolved_field("event.title", "Same Night"),
            resolved_field("event.date", "2027-08-08"),
        ], links=[], references=[baseline])
        self.assertIsNone(result["historical_event_id"])
        self.assertEqual(result["preview_status"], "NO_VERIFIED_HISTORICAL_LINK")
        self.assertTrue(result["display_eligible"])
        self.assertFalse(result["safe_to_apply"])

    def test_duplicate_reference_event_ids_are_blocked(self):
        result = self.preview([
            resolved_field("event.title", "A Night"),
            resolved_field("event.date", "2027-08-09"),
        ], references=[reference_event(), reference_event()])
        self.assertIn("HISTORICAL_REFERENCE_EVENT_ID_DUPLICATED", result["issues"])
        self.assertFalse(result["safe_to_apply"])

    def test_multiple_historical_targets_for_one_canonical_are_blocked(self):
        result = self.preview([
            resolved_field("event.title", "A Night"),
            resolved_field("event.date", "2027-08-08"),
        ], links=[verified_link(legacy="legacy-a"), verified_link(legacy="legacy-b")], references=[
            reference_event(legacy="legacy-a"), reference_event(legacy="legacy-b")
        ])
        self.assertEqual(result["preview_status"], "IDENTITY_OR_REFERENCE_BLOCKED")
        self.assertIn("CANONICAL_EVENT_HAS_MULTIPLE_HISTORICAL_LINKS", result["issues"])

    def test_one_historical_event_cannot_map_to_two_canonical_entities(self):
        result = self.preview([
            resolved_field("event.title", "A Night"),
            resolved_field("event.date", "2027-09-09"),
        ], links=[verified_link(), verified_link(canonical=OTHER_CANONICAL)],
            references=[reference_event()])
        self.assertIn("HISTORICAL_EVENT_LINKED_TO_MULTIPLE_CANONICAL_ENTITIES", result["issues"])
        self.assertFalse(result["display_eligible"])

    def test_title_and_date_are_both_required_for_display_eligibility(self):
        result = self.preview([resolved_field("event.title", "A Night")])
        self.assertFalse(result["display_eligible"])
        self.assertEqual(result["preview_status"], "INCOMPLETE_TITLE_OR_DATE")

    def test_official_replaces_only_the_corresponding_secondary_field(self):
        baseline = reference_event({
            "event.title": {"value": "Old Secondary", "source_kind": "secondary", "reliability": "NON-OFFICIAL — TO CONFIRM"},
            "event.date": {"value": "2027-10-10", "source_kind": "official", "reliability": "OFFICIAL"},
        })
        result = self.preview([
            resolved_field("event.title", "Official Replacement", "official", "OFFICIAL"),
            resolved_field("event.date", "2027-10-11"),
        ], references=[baseline])
        self.assertEqual(result["fields"]["event.title"]["action"], "REPLACE")
        self.assertEqual(result["fields"]["event.title"]["value"], "Official Replacement")
        self.assertEqual(result["fields"]["event.date"]["action"], "KEEP_EXISTING")
        self.assertEqual(result["fields"]["event.date"]["value"], "2027-10-10")

    def test_invalid_date_is_never_accepted(self):
        result = self.preview([
            resolved_field("event.title", "A Night"),
            resolved_field("event.date", "SAT DEC 19"),
        ])
        self.assertFalse(result["display_eligible"])
        self.assertEqual(result["fields"]["event.date"]["action"], "BLOCKED")

    def test_official_source_upgrades_provenance_even_when_value_is_unchanged(self):
        baseline = reference_event({"event.title": {
            "value": "Same Night", "source_kind": "secondary",
            "reliability": "NON-OFFICIAL — TO CONFIRM",
        }})
        result = self.preview([
            resolved_field("event.title", "Same Night", "official", "OFFICIAL"),
            resolved_field("event.date", "2027-12-19"),
        ], references=[baseline])
        self.assertEqual(result["fields"]["event.title"]["action"], "UPGRADE_PROVENANCE")
        self.assertEqual(result["fields"]["event.title"]["source_kind"], "official")
        self.assertEqual(result["fields"]["event.title"]["reliability"], "OFFICIAL")

    def test_newer_secondary_value_replaces_only_when_source_update_is_proven(self):
        baseline = reference_event({"event.title": {
            "value": "Old Secondary", "source_kind": "secondary",
            "reliability": "NON-OFFICIAL — TO CONFIRM",
            "source_updated_at": "2026-12-01T10:00:00Z",
        }})
        result = self.preview([
            resolved_field("event.title", "New Secondary", source_updated_at="2026-12-20T10:00:00Z"),
            resolved_field("event.date", "2027-12-20"),
        ], references=[baseline])
        self.assertEqual(result["fields"]["event.title"]["action"], "REPLACE")
        self.assertEqual(result["fields"]["event.title"]["value"], "New Secondary")

    def test_explicit_non_mma_event_is_not_display_eligible(self):
        fields = [
            resolved_field("event.title", "A Night"),
            resolved_field("event.date", "2027-12-21"),
        ]
        resolver_report = report(*fields)
        resolver_report["event_visibility"] = [{
            "entity_key": "local:event:" + CANONICAL,
            "visible": False,
            "reason": "EXPLICIT_NON_MMA",
        }]
        result = build_secondary_event_preview(
            resolver_report, [verified_link()], [reference_event()],
            allow_synthetic_evidence=True,
        )["events"][0]
        self.assertFalse(result["display_eligible"])
        self.assertIn("EVENT_EXPLICITLY_NON_MMA", result["issues"])

    def test_unknown_existing_provenance_is_not_overwritten(self):
        baseline = reference_event({"event.title": {"value": "Legacy title"}})
        result = self.preview([
            resolved_field("event.title", "Different secondary title"),
            resolved_field("event.date", "2027-11-11"),
        ], references=[baseline])
        self.assertEqual(result["fields"]["event.title"]["action"], "BLOCKED")
        self.assertEqual(result["fields"]["event.title"]["value"], "Legacy title")

    def test_unknown_existing_provenance_is_not_overwritten_by_official(self):
        baseline = reference_event({"event.title": {"value": "Legacy title"}})
        result = self.preview([
            resolved_field("event.title", "Official replacement", "official", "OFFICIAL"),
            resolved_field("event.date", "2027-11-12", "official", "OFFICIAL"),
        ], references=[baseline])
        self.assertEqual(result["fields"]["event.title"]["action"], "BLOCKED")
        self.assertEqual(result["fields"]["event.title"]["value"], "Legacy title")
        self.assertIn("EXISTING_VALUE_PROVENANCE_UNKNOWN",
                      result["fields"]["event.title"]["reasons"])

    def test_inputs_are_not_mutated_and_output_is_deterministic(self):
        fields = [resolved_field("event.title", "A Night"), resolved_field("event.date", "2027-12-12")]
        links = [verified_link()]
        references = [reference_event()]
        original = copy.deepcopy((fields, links, references))
        first = build_secondary_event_preview(report(*fields), links, references, allow_synthetic_evidence=True)
        second = build_secondary_event_preview(report(*fields), links, references, allow_synthetic_evidence=True)
        self.assertEqual(first, second)
        self.assertEqual((fields, links, references), original)
        self.assertFalse(first["side_effects"])
        self.assertEqual(first["summary"]["safe_to_apply_count"], 0)


if __name__ == "__main__":
    unittest.main()

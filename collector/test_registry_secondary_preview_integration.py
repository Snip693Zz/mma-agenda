"""Offline integration tests for registry rows flowing into secondary event preview."""

import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

# The collector workflow runs pytest from the collector directory. Add the
# repository root explicitly so the UFCalendar adapter can be imported too.
REPOSITORY_ROOT = Path(__file__).resolve().parents[1]
if str(REPOSITORY_ROOT) not in sys.path:
    sys.path.insert(0, str(REPOSITORY_ROOT))

from multisource_resolver import resolve_observations
from registry_supabase_reader import SupabaseRegistryReader
from secondary_event_identity import build_secondary_event_preview_from_registry
from sources.ufcalendar.persistence import resolver_inputs_from_registry


COLLECTION_ID = "70000000-0000-4000-8000-000000000001"
SNAPSHOT_ID = "70000000-0000-4000-8000-000000000002"
CANONICAL_EVENT_ID = "8c2f2a2a-0f65-4b1f-8b5a-8d0d1e4d7a11"
UF_CALENDAR_EVENT_ID = "3554"
LEGACY_SOURCE_ID = "mma_agenda_legacy_events"
LEGACY_EVENT_ID = "legacy-event-3554"
SOURCE_ID = "ufcalendar_rest"
OBSERVED_AT = "2026-12-28T10:00:00Z"


class FakeRpc:
    def __init__(self, client, name, params):
        self.client = client
        self.name = name
        self.params = params

    def execute(self):
        self.client.calls.append((self.name, self.params))
        return SimpleNamespace(data=self.client.responses.pop(0))


class FakeSupabaseClient:
    """In-memory RPC stub: no network or Supabase project is contacted."""

    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def rpc(self, name, params):
        return FakeRpc(self, name, params)


def _collection_row():
    fields = ("event.title", "event.date")
    return {
        "collection_id": COLLECTION_ID,
        "source_id": SOURCE_ID,
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
        "connector_version": "ufcalendar-rest",
        "started_at": OBSERVED_AT,
        "finished_at": OBSERVED_AT,
        "status": "success",
        "coverage": "complete",
        "scope": {
            "organizations": ["UFC"],
            "entity_types": ["event"],
            "fields_requested": list(fields),
        },
        "field_coverage": {
            "event": {
                field: {
                    "state": "returned",
                    "basis": "synthetic_fixture",
                    "evidence": {
                        "kind": "synthetic_fixture",
                        "reference": "fixture:ufcalendar-collection",
                    },
                    "limitation": None,
                }
                for field in fields
            }
        },
        "counters": {},
        "pagination": {},
        "errors": [],
        "warnings": [],
        "metadata": {"fixture": True},
    }


def _observation_row(field_path, value):
    return {
        "observation_id": "observation-" + field_path.replace(".", "-"),
        "collection_id": COLLECTION_ID,
        "observation_kind": "field_value",
        "source_record_id": UF_CALENDAR_EVENT_ID,
        "contract_version": "1.0-draft",
        "source_id": SOURCE_ID,
        "source_kind": "secondary",
        "entity_type": "event",
        "external_id": UF_CALENDAR_EVENT_ID,
        "organization_scope": "UFC",
        "parent_external_ids": {},
        "local_entity_id": None,
        "field_path": field_path,
        "source_field_path": field_path,
        "raw_value": value,
        "normalized_value": value,
        "value_state": "value",
        "observed_at": OBSERVED_AT,
        "source_updated_at": None,
        "evidence": {
            "url": "https://example.invalid/ufcalendar/events/3554",
            "locator": field_path,
        },
        "extra": {},
    }


def _identity_link(source_id, external_id, *, status="verified", canonical_id=CANONICAL_EVENT_ID):
    return {
        "canonical_entity_id": canonical_id,
        "source_id": source_id,
        "entity_type": "event",
        "external_id": external_id,
        "organization_scope": "ufc",
        "status": status,
        "basis": "stable_external_id_mapping",
        "evidence": {
            "kind": "synthetic_fixture",
            "reference": "fixture:verified-event-identity",
            "observed_at": OBSERVED_AT,
        },
    }


def _reader_context(identity_links):
    collection = _collection_row()
    observations = [
        _observation_row("event.title", "UFCalendar Integration Test"),
        _observation_row("event.date", "2027-03-01"),
    ]
    total = len(observations)
    snapshot = {
        "snapshot_id": SNAPSHOT_ID,
        "collection_id": COLLECTION_ID,
        "created_at": OBSERVED_AT,
        "expires_at": "2026-12-28T10:15:00Z",
        "total_observations": total,
        "snapshot_version": 1,
    }
    page = {
        "collection": collection,
        "observations": observations,
        "identity_links": list(identity_links),
        "source_lineages": [],
        "resolution_decisions": [],
        "resolution_decision_observations": [],
        "pagination": {
            "snapshot_id": SNAPSHOT_ID,
            "limit": 10,
            "offset": 0,
            "total_observations": total,
            "next_offset": None,
            "has_more": False,
            "context_included": True,
        },
    }
    client = FakeSupabaseClient([snapshot, page])
    context = SupabaseRegistryReader(client).read_resolver_context(
        COLLECTION_ID, page_size=10
    )
    return context, client


def _resolve_from_context(context, *, allow_synthetic_evidence=True):
    inputs = resolver_inputs_from_registry(
        [context["collection"]],
        context["observations"],
        context["identity_links"],
        context["source_lineages"],
    )
    report = resolve_observations(
        inputs["collections"],
        inputs["observations"],
        source_relationships=inputs["source_relationships"],
        identity_registry=inputs["identity_registry"],
        eligible_sources=inputs["eligible_sources"],
        source_registry=inputs["source_registry"],
        allow_synthetic_evidence=allow_synthetic_evidence,
    )
    return inputs, report


def _preview(report, identity_registry, *, allow_synthetic_evidence=True):
    return build_secondary_event_preview_from_registry(
        report,
        identity_registry,
        [{"id": LEGACY_EVENT_ID, "org": "UFC", "fields": {}}],
        legacy_source_id=LEGACY_SOURCE_ID,
        allow_synthetic_evidence=allow_synthetic_evidence,
    )


class RegistryToSecondaryPreviewIntegrationTests(unittest.TestCase):
    def test_reader_converter_resolver_and_preview_form_one_offline_path(self):
        context, client = _reader_context([
            _identity_link(SOURCE_ID, UF_CALENDAR_EVENT_ID),
            _identity_link(LEGACY_SOURCE_ID, LEGACY_EVENT_ID),
        ])

        inputs, report = _resolve_from_context(context)
        preview = _preview(report, inputs["identity_registry"])
        event = preview["events"][0]

        self.assertEqual(len(client.calls), 2)
        self.assertEqual(event["canonical_entity_id"], CANONICAL_EVENT_ID)
        self.assertEqual(event["historical_event_id"], LEGACY_EVENT_ID)
        self.assertEqual(event["preview_status"], "READY_FOR_REVIEW")
        self.assertTrue(event["display_eligible"])
        self.assertEqual(
            event["fields"]["event.title"]["value"],
            "UFCalendar Integration Test",
        )
        self.assertEqual(event["fields"]["event.date"]["value"], "2027-03-01")
        self.assertFalse(event["safe_to_apply"])
        self.assertEqual(preview["summary"]["safe_to_apply_count"], 0)

    def test_ufcalendar_identity_does_not_replace_missing_legacy_link(self):
        context, _ = _reader_context([
            _identity_link(SOURCE_ID, UF_CALENDAR_EVENT_ID),
        ])

        inputs, report = _resolve_from_context(context)
        event = _preview(report, inputs["identity_registry"])["events"][0]

        self.assertEqual(event["canonical_entity_id"], CANONICAL_EVENT_ID)
        self.assertIsNone(event["historical_event_id"])
        self.assertEqual(event["preview_status"], "NO_VERIFIED_HISTORICAL_LINK")
        self.assertFalse(event["safe_to_apply"])

    def test_unverified_legacy_link_is_filtered_before_preview(self):
        context, _ = _reader_context([
            _identity_link(SOURCE_ID, UF_CALENDAR_EVENT_ID),
            _identity_link(LEGACY_SOURCE_ID, LEGACY_EVENT_ID, status="candidate"),
        ])

        inputs, report = _resolve_from_context(context)
        event = _preview(report, inputs["identity_registry"])["events"][0]

        self.assertEqual(event["canonical_entity_id"], CANONICAL_EVENT_ID)
        self.assertIsNone(event["historical_event_id"])
        self.assertEqual(event["preview_status"], "NO_VERIFIED_HISTORICAL_LINK")
        self.assertFalse(event["safe_to_apply"])

    def test_conflicting_verified_legacy_links_block_preview(self):
        context, _ = _reader_context([
            _identity_link(SOURCE_ID, UF_CALENDAR_EVENT_ID),
            _identity_link(LEGACY_SOURCE_ID, LEGACY_EVENT_ID),
            _identity_link(LEGACY_SOURCE_ID, "legacy-event-conflict"),
        ])

        inputs, report = _resolve_from_context(context)
        preview = _preview(report, inputs["identity_registry"])
        event = preview["events"][0]

        self.assertEqual(event["preview_status"], "IDENTITY_OR_REFERENCE_BLOCKED")
        self.assertIn("CANONICAL_EVENT_HAS_MULTIPLE_HISTORICAL_LINKS", event["issues"])
        self.assertFalse(event["safe_to_apply"])

    def test_synthetic_identity_evidence_is_not_trusted_by_default(self):
        context, _ = _reader_context([
            _identity_link(SOURCE_ID, UF_CALENDAR_EVENT_ID),
            _identity_link(LEGACY_SOURCE_ID, LEGACY_EVENT_ID),
        ])

        inputs, report = _resolve_from_context(
            context, allow_synthetic_evidence=False
        )
        preview = _preview(
            report,
            inputs["identity_registry"],
            allow_synthetic_evidence=False,
        )
        event = preview["events"][0]

        self.assertEqual(event["preview_status"], "IDENTITY_UNRESOLVED")
        self.assertFalse(event["display_eligible"])
        self.assertFalse(event["safe_to_apply"])


if __name__ == "__main__":
    unittest.main()

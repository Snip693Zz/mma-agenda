import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sources.registry import get_source_registry
from sources.ufcalendar.persistence import build_source_batch
from sources.ufcalendar.registry_writer import SupabaseSourceRegistryWriter
from sources.ufc.adapter import (
    CONNECTOR_VERSION,
    SOURCE_ID,
    SOURCE_KIND,
    build_preview,
    get_ufc_source_registry,
)

URL = "https://www.ufc.com/event/ufc-321-example"
OBSERVED_AT = "2027-01-02T08:00:00+01:00"
REPORT = {
    "schema_version": 1,
    "mode": "details_read_only",
    "database_writes": False,
    "automatic_publication": False,
    "source_url": URL,
    "source_sha256": "a" * 64,
    "status": "parsed",
    "event_patch": {
        "title": "UFC 321 — Example vs Sample",
        "date": "2027-03-14",
        "place": "Example Arena",
    },
    "cards": [
        {
            "name": "Carte principale",
            "source": URL,
            "level": "official",
            "fights": [["Fighter A", "Fighter B"]],
        }
    ],
    "issues": [],
}


class FakeRpcCall:
    def __init__(self, payload):
        self.payload = payload

    def execute(self):
        from types import SimpleNamespace
        return SimpleNamespace(data=self.payload)


class FakeRpcClient:
    def __init__(self, payload):
        self.payload = payload
        self.calls = []

    def rpc(self, name, params):
        self.calls.append((name, params))
        return FakeRpcCall(self.payload)


class FakeSupabaseClient:
    def __init__(self, rpc_client):
        self.postgrest = rpc_client


class UFCSourceAdapterTests(unittest.TestCase):
    def test_registry_declares_only_supported_official_event_fields(self):
        application_registry = get_source_registry()
        application_definition = application_registry.definition(SOURCE_ID)
        self.assertIsNotNone(application_definition)
        self.assertEqual(application_definition.kind, "official")
        self.assertEqual(application_definition.organizations, ("ufc",))
        self.assertEqual(
            set(application_definition.organization_fields["ufc"]),
            {"event.title", "event.date", "event.venue"},
        )
        self.assertEqual(
            application_registry.declaration(SOURCE_ID).connector_version,
            CONNECTOR_VERSION,
        )
        registry = get_ufc_source_registry()
        definition = registry.definition(SOURCE_ID)
        declaration = registry.declaration(SOURCE_ID)

        self.assertIsNotNone(definition)
        self.assertEqual(definition.kind, "official")
        self.assertEqual(definition.organizations, ("ufc",))
        self.assertEqual(
            set(definition.organization_fields["ufc"]),
            {"event.title", "event.date", "event.venue"},
        )
        self.assertEqual(declaration.connector_version, CONNECTOR_VERSION)


    def test_global_resolver_policy_keeps_ufc_official_grant_field_scoped(self):
        policy = get_source_registry().resolver_policy()

        self.assertEqual(policy["source_registry"][SOURCE_ID]["kind"], "official")
        self.assertEqual(
            set(policy["source_registry"][SOURCE_ID]["fields"]),
            {"event.title", "event.date", "event.venue"},
        )
        self.assertEqual(
            policy["eligible_sources"]["event.title"]["ufc"],
            ["ufc_com", "ufcalendar_rest"],
        )
        self.assertNotIn("ufc_com", policy["eligible_sources"].get("fight.opponents", {}).get("ufc", []))
        self.assertNotIn("ufc_com", policy["eligible_sources"].get("fighter.identity_redirect", {}).get("ufc", []))

    def test_ufc_preview_serializes_through_common_batch_and_inert_writer(self):
        preview = build_preview(REPORT, observed_at=OBSERVED_AT)
        batch = build_source_batch(preview["collection"], preview["observations"])

        self.assertEqual(batch["collection"]["source_id"], "ufc_com")
        self.assertEqual(batch["collection"]["source_kind"], "official")
        self.assertEqual(
            [row["field_path"] for row in batch["observations"]],
            ["event.title", "event.date", "event.venue"],
        )
        self.assertEqual({row["organization_scope"] for row in batch["observations"]}, {"ufc"})
        self.assertTrue(all(row["extra"]["organization_code"] == "UFC" for row in batch["observations"]))

        rpc = FakeRpcClient({
            "status": "recorded",
            "collection_id": batch["collection"]["collection_id"],
            "observations": len(batch["observations"]),
        })
        writer = SupabaseSourceRegistryWriter(FakeSupabaseClient(rpc))
        self.assertEqual(rpc.calls, [])
        result = writer.record_source_batch(batch)
        self.assertEqual(result["status"], "recorded")
        self.assertEqual(len(rpc.calls), 1)
        self.assertEqual(rpc.calls[0][0], "record_source_batch_v1")

    def test_common_serializer_rejects_unregistered_or_out_of_scope_ufc_fields(self):
        preview = build_preview(REPORT, observed_at=OBSERVED_AT)
        invalid_collection = dict(preview["collection"])
        invalid_collection["source_id"] = "ufc_untrusted"
        invalid_observations = [{**row, "source_id": "ufc_untrusted"} for row in preview["observations"]]
        with self.assertRaisesRegex(ValueError, "SOURCE_NOT_REGISTERED"):
            build_source_batch(invalid_collection, invalid_observations)

        invalid_observations = [{**row, "field_path": "event.status"} for row in preview["observations"]]
        with self.assertRaisesRegex(ValueError, "SOURCE_FIELD_NOT_ELIGIBLE"):
            build_source_batch(preview["collection"], invalid_observations)

    def test_parsed_report_builds_valid_offline_preview(self):
        result = build_preview(REPORT, observed_at=OBSERVED_AT)

        self.assertEqual(result["mode"], "offline_preview")
        self.assertFalse(result["database_writes"])
        self.assertFalse(result["automatic_publication"])
        self.assertEqual(result["source_id"], "ufc_com")
        self.assertEqual(result["source_kind"], "official")
        self.assertTrue(result["registry_validation"]["valid"])
        self.assertEqual(
            [item["field_path"] for item in result["observations"]],
            ["event.title", "event.date", "event.venue"],
        )
        self.assertEqual(
            {item["source_kind"] for item in result["observations"]},
            {"official"},
        )
        self.assertEqual(
            {item["external_id"] for item in result["observations"]},
            {"ufc-321-example"},
        )
        self.assertEqual(result["summary"]["fight_observations"], 0)
        self.assertEqual(result["summary"]["identity_candidates"], 0)
        self.assertEqual(
            result["observations"][0]["observed_at"],
            "2027-01-02T07:00:00Z",
        )

    def test_observation_ids_are_unique_across_collections(self):
        first = build_preview(REPORT, observed_at=OBSERVED_AT)
        second = build_preview(REPORT, observed_at="2027-01-03T08:00:00+01:00")

        self.assertNotEqual(
            first["collection"]["collection_id"],
            second["collection"]["collection_id"],
        )
        self.assertTrue(
            {
                item["observation_id"] for item in first["observations"]
            }.isdisjoint(
                {item["observation_id"] for item in second["observations"]}
            )
        )

    def test_missing_venue_is_not_invented_or_required(self):
        report = {**REPORT, "event_patch": {**REPORT["event_patch"], "place": None}}
        result = build_preview(report, observed_at=OBSERVED_AT)

        self.assertTrue(result["registry_validation"]["valid"])
        self.assertEqual(
            [item["field_path"] for item in result["observations"]],
            ["event.title", "event.date"],
        )

    def test_rejects_wrong_report_contract(self):
        report = {**REPORT, "mode": "live_collection"}
        with self.assertRaisesRegex(ValueError, "Contrat du rapport"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_missing_validated_cards(self):
        report = {**REPORT, "cards": []}
        with self.assertRaisesRegex(ValueError, "Aucune carte officielle"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_card_from_another_event(self):
        report = {
            **REPORT,
            "cards": [{**REPORT["cards"][0], "source": "https://www.ufc.com/event/other"}],
        }
        with self.assertRaisesRegex(ValueError, "autre fiche"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_non_parsed_report(self):
        report = {**REPORT, "status": "needs_review"}
        with self.assertRaisesRegex(ValueError, "statut parsed"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_report_with_issues(self):
        report = {**REPORT, "issues": ["ambiguous title"]}
        with self.assertRaisesRegex(ValueError, "anomalies"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_non_ufc_url(self):
        report = {**REPORT, "source_url": "https://example.com/event/ufc-321"}
        with self.assertRaisesRegex(ValueError, "URL officielle UFC"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_query_or_fragment_on_source_url(self):
        report = {**REPORT, "source_url": URL + "?source=external"}
        with self.assertRaisesRegex(ValueError, "URL officielle UFC"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_missing_or_invalid_date(self):
        for value in (None, "", "2027-02-30", "2027-3-14", "14/03/2027"):
            with self.subTest(value=value):
                report = {**REPORT, "event_patch": {**REPORT["event_patch"], "date": value}}
                with self.assertRaisesRegex(ValueError, "Date UFC"):
                    build_preview(report, observed_at=OBSERVED_AT)

    def test_rejects_missing_timestamp_timezone(self):
        with self.assertRaisesRegex(ValueError, "sans fuseau"):
            build_preview(REPORT, observed_at="2027-01-02T08:00:00")

    def test_rejects_missing_source_hash(self):
        report = {**REPORT, "source_sha256": "not-a-sha"}
        with self.assertRaisesRegex(ValueError, "SHA-256"):
            build_preview(report, observed_at=OBSERVED_AT)

    def test_fight_rows_are_not_promoted_to_identity_or_fight_observations(self):
        result = build_preview(REPORT, observed_at=OBSERVED_AT)

        self.assertTrue(all(item["entity_type"] == "event" for item in result["observations"]))
        self.assertFalse(any(item["field_path"].startswith("fight.") for item in result["observations"]))
        self.assertEqual(result["summary"]["identity_candidates"], 0)

    def test_source_kind_cannot_be_overridden_by_report_metadata(self):
        report = {**REPORT, "source_kind": "secondary", "source_id": "ufcalendar_rest"}
        result = build_preview(report, observed_at=OBSERVED_AT)

        self.assertEqual(result["source_id"], SOURCE_ID)
        self.assertEqual(result["source_kind"], SOURCE_KIND)
        self.assertTrue(result["registry_validation"]["valid"])


if __name__ == "__main__":
    unittest.main()

"""Synthetic multi-source contract tests; no provider or database access."""
import unittest

from sources.common.registry import (
    SourceDeclaration,
    SourceDefinition,
    SourceRegistry,
    validate_source_relationships,
)


class MultiSourceContractTests(unittest.TestCase):
    def setUp(self):
        definitions = [
            SourceDefinition("ufc_official", "official", {
                "UFC": ("event.title", "event.date"),
            }),
            SourceDefinition("secondary_alpha", "secondary", {
                "UFC": ("event.venue", "fight.weight_class"),
            }),
            SourceDefinition("secondary_beta", "secondary", {
                "UFC": ("fight.weight_class",),
            }),
            SourceDefinition("secondary_republisher", "secondary", {
                "UFC": ("fight.weight_class",),
            }),
        ]
        declarations = [
            SourceDeclaration(
                source_id, display, version, "rest_api",
                "https://example.invalid/" + source_id,
            )
            for source_id, display, version in (
                ("ufc_official", "Official UFC", "official-v1"),
                ("secondary_alpha", "Secondary Alpha", "alpha-v1"),
                ("secondary_beta", "Secondary Beta", "beta-v1"),
                ("secondary_republisher", "Secondary Republishing Site", "repost-v1"),
            )
        ]
        self.registry = SourceRegistry(definitions, declarations=declarations)

    def collection(self, source_id, source_kind, connector_version):
        return {
            "collection_id": "fixture-" + source_id,
            "source_id": source_id,
            "source_kind": source_kind,
            "contract_version": "1.0-draft",
            "connector_version": connector_version,
            "scope": {"organizations": ["UFC"]},
        }

    def observation(self, source_id, source_kind, field_path, entity_type):
        return {
            "observation_id": source_id + "-" + field_path,
            "source_record_id": "record-1",
            "collection_id": "fixture-" + source_id,
            "contract_version": "1.0-draft",
            "source_id": source_id,
            "source_kind": source_kind,
            "entity_type": entity_type,
            "external_id": "external-1",
            "organization_scope": "UFC",
            "organization_code": "UFC",
            "field_path": field_path,
            "source_field_path": "fixture.payload." + field_path,
            "value": {
                "raw": "Featherweight",
                "normalized": "Featherweight",
                "state": "value",
            },
            "observed_at": "2026-12-28T12:00:00Z",
            "source_updated_at": None,
            "evidence": {
                "url": "https://example.invalid/" + source_id,
                "reference": "fixture:" + source_id,
                "locator": "payload." + field_path,
            },
        }

    def test_official_and_secondary_sources_are_scoped_per_field(self):
        cases = (
            ("ufc_official", "official", "official-v1", "event.title", "event"),
            ("secondary_alpha", "secondary", "alpha-v1", "event.venue", "event"),
            ("secondary_beta", "secondary", "beta-v1", "fight.weight_class", "fight"),
        )
        for source_id, kind, version, field_path, entity_type in cases:
            with self.subTest(source_id=source_id, field_path=field_path):
                result = self.registry.validate_collection(
                    self.collection(source_id, kind, version),
                    [self.observation(source_id, kind, field_path, entity_type)],
                )
                self.assertTrue(result["valid"], result["issues"])

    def test_connector_declaration_does_not_grant_an_unapproved_field(self):
        result = self.registry.validate_collection(
            self.collection("secondary_alpha", "secondary", "alpha-v1"),
            [self.observation(
                "secondary_alpha", "secondary", "event.date", "event"
            )],
        )
        self.assertFalse(result["valid"])
        self.assertIn(
            "SOURCE_FIELD_NOT_ELIGIBLE",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_lineage_distinguishes_independent_republication_and_unknown(self):
        relationships = [
            {
                "source_ids": ["secondary_alpha", "secondary_beta"],
                "relationship": "independent",
                "field_path": "fight.weight_class",
                "basis": "Synthetic example of independently maintained data.",
                "evidence": {
                    "kind": "synthetic_fixture",
                    "reference": "fixture:multi-source",
                },
            },
            {
                "source_ids": ["secondary_alpha", "secondary_republisher"],
                "relationship": "same_origin",
                "field_path": "fight.weight_class",
                "upstream_source_id": "secondary_alpha",
                "basis": "Synthetic example of a copied publication.",
                "evidence": {
                    "kind": "synthetic_fixture",
                    "reference": "fixture:multi-source",
                },
            },
            {
                "source_ids": ["secondary_beta", "secondary_republisher"],
                "relationship": "unknown",
                "basis": "No lineage evidence is available in this fixture.",
                "evidence": None,
            },
        ]
        result = validate_source_relationships(
            relationships, registry=self.registry, allow_synthetic=True
        )
        self.assertTrue(result["valid"], result["issues"])
        by_pair = {
            tuple(item["source_ids"]): item["relationship"]
            for item in result["relationships"]
        }
        self.assertEqual(
            by_pair[("secondary_alpha", "secondary_beta")], "independent"
        )
        self.assertEqual(
            by_pair[("secondary_alpha", "secondary_republisher")], "same_origin"
        )
        self.assertEqual(
            by_pair[("secondary_beta", "secondary_republisher")], "unknown"
        )


if __name__ == "__main__":
    unittest.main()

import unittest

from sources.common.registry import (
    SourceDeclaration,
    SourceDefinition,
    SourceRegistry,
    validate_source_relationships,
)


class SourceRegistryTests(unittest.TestCase):
    def setUp(self):
        self.registry = SourceRegistry([
            SourceDefinition("provider_alpha", "secondary", {
                "UFC": ("event.title", "event.date", "fight.discipline"),
                "PFL": ("event.title",),
            }),
            SourceDefinition("provider_beta", "secondary", {
                "UFC": ("event.date",),
            }),
            SourceDefinition("ufc_official", "official", {
                "UFC": ("event.title", "event.date", "fight.discipline"),
            }),
        ])

    def collection(self, source_id="provider_alpha", source_kind="secondary"):
        return {
            "collection_id": "collection-1",
            "source_id": source_id,
            "source_kind": source_kind,
            "contract_version": "1.0-draft",
            "connector_version": "provider-alpha-v1",
            "scope": {"organizations": ["UFC"]},
        }

    def observation(self, **overrides):
        item = {
            "observation_id": "observation-1",
            "source_id": "provider_alpha",
            "source_kind": "secondary",
            "contract_version": "1.0-draft",
            "entity_type": "event",
            "organization_scope": "ufc",
            "field_path": "event.date",
            "value": {"normalized": "2027-01-15", "state": "value"},
        }
        item.update(overrides)
        return item

    def test_policy_is_scoped_by_source_organization_and_field(self):
        policy = self.registry.resolver_policy()
        self.assertEqual(policy["source_registry"]["provider_alpha"]["kind"], "secondary")
        self.assertEqual(
            policy["eligible_sources"]["event.date"]["ufc"],
            ["provider_alpha", "provider_beta", "ufc_official"],
        )
        self.assertEqual(
            policy["eligible_sources"]["event.title"]["pfl"],
            ["provider_alpha"],
        )
        self.assertNotIn("pfl", policy["eligible_sources"]["fight.discipline"])

    def test_accepts_observation_from_each_independent_provider_definition(self):
        for source_id, kind in (
            ("provider_alpha", "secondary"),
            ("provider_beta", "secondary"),
            ("ufc_official", "official"),
        ):
            collection = self.collection(source_id, kind)
            observation = self.observation(source_id=source_id, source_kind=kind)
            self.assertTrue(
                self.registry.validate_collection(collection, [observation])["valid"]
            )

    def test_rejects_unregistered_source_even_if_observation_claims_official(self):
        result = self.registry.validate_collection(
            self.collection("invented_provider", "official"),
            [self.observation(
                source_id="invented_provider", source_kind="official"
            )],
        )
        self.assertFalse(result["valid"])
        self.assertIn(
            "SOURCE_NOT_REGISTERED",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_rejects_observation_kind_mismatch(self):
        result = self.registry.validate_collection(
            self.collection(), [self.observation(source_kind="official")]
        )
        self.assertIn(
            "OBSERVATION_SOURCE_KIND_MISMATCH",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_rejects_field_not_granted_for_organization(self):
        result = self.registry.validate_collection(
            self.collection(),
            [self.observation(
                field_path="fight.discipline",
                entity_type="fight",
                organization_scope="PFL",
            )],
        )
        self.assertIn(
            "SOURCE_FIELD_NOT_ELIGIBLE",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_rejects_entity_type_field_prefix_mismatch(self):
        result = self.registry.validate_collection(
            self.collection(), [self.observation(field_path="fight.discipline")]
        )
        self.assertIn(
            "FIELD_ENTITY_TYPE_MISMATCH",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_rejects_observation_outside_collection_scope(self):
        result = self.registry.validate_collection(
            self.collection(),
            [self.observation(
                organization_scope="PFL", field_path="event.title"
            )],
        )
        self.assertIn(
            "OBSERVATION_OUTSIDE_COLLECTION_SCOPE",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_field_policy_preserves_field_level_authority(self):
        mixed = SourceRegistry([
            SourceDefinition(
                "mixed_provider",
                "secondary",
                {"UFC": ("event.date", "fight.discipline")},
                field_kinds={"UFC": {"event.date": "official"}},
            )
        ])
        collection = self.collection("mixed_provider", "secondary")
        official_date = self.observation(
            source_id="mixed_provider", source_kind="official"
        )
        secondary_fight = self.observation(
            source_id="mixed_provider", source_kind="secondary",
            entity_type="fight", field_path="fight.discipline",
        )
        self.assertTrue(
            mixed.validate_collection(collection, [official_date, secondary_fight])["valid"]
        )
        wrong_kind = self.observation(
            source_id="mixed_provider", source_kind="secondary"
        )
        self.assertIn(
            "OBSERVATION_SOURCE_KIND_MISMATCH",
            {issue["reason"] for issue in mixed.validate_collection(collection, [wrong_kind])["issues"]},
        )
        self.assertEqual(
            mixed.field_policy()["source_registry"]["mixed_provider"]["organization_fields"]["ufc"]["event.date"],
            "official",
        )
        with self.assertRaisesRegex(ValueError, "nature de source par champ"):
            mixed.resolver_policy()

    def test_rejects_duplicate_source_ids(self):
        with self.assertRaisesRegex(ValueError, "source_id dupliqué"):
            SourceRegistry([
                SourceDefinition("same", "secondary", {"UFC": ("event.date",)}),
                SourceDefinition("same", "official", {"UFC": ("event.date",)}),
            ])

    def test_rejects_unrecognized_canonical_field_typos(self):
        with self.assertRaises(ValueError):
            SourceDefinition("typo", "secondary", {"UFC": ("event.dtae",)})

    def test_malformed_collection_values_fail_closed_without_type_errors(self):
        result = self.registry.validate_collection(
            {**self.collection(), "source_kind": []},
            [self.observation(observation_kind=[])],
        )
        self.assertFalse(result["valid"])
        reasons = {issue["reason"] for issue in result["issues"]}
        self.assertIn("COLLECTION_SOURCE_KIND_INVALID", reasons)
        self.assertIn("OBSERVATION_KIND_INVALID", reasons)

    def test_malformed_collection_scope_is_not_silently_filtered(self):
        result = self.registry.validate_collection(
            {**self.collection(), "scope": {"organizations": ["UFC", []]}},
            [self.observation()],
        )
        self.assertFalse(result["valid"])
        self.assertIn(
            "COLLECTION_ORGANIZATION_SCOPE_INVALID",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_rejects_wildcards_and_invalid_field_paths(self):
        with self.assertRaises(ValueError):
            SourceDefinition("wildcard", "secondary", {"*": ("event.date",)})
        with self.assertRaises(ValueError):
            SourceDefinition("badfield", "secondary", {"UFC": ("unknown.date",)})
        with self.assertRaises(ValueError):
            SourceDefinition("badpath", "secondary", {"UFC": ("*",)})


class SourceRelationshipTests(unittest.TestCase):
    def setUp(self):
        self.registry = SourceRegistry([
            SourceDefinition("provider_a", "secondary", {"UFC": ("event.date",)}),
            SourceDefinition("provider_b", "secondary", {"UFC": ("event.date",)}),
        ])

    def test_independence_requires_field_scope_and_evidence(self):
        result = validate_source_relationships([{
            "source_ids": ["provider_a", "provider_b"],
            "relationship": "independent",
            "basis": "separate editorial research",
            "evidence": {
                "kind": "direct_source_comparison",
                "reference": "audit:42",
            },
        }], registry=self.registry)
        self.assertFalse(result["valid"])
        self.assertEqual(
            result["issues"][0]["reason"],
            "INDEPENDENCE_REQUIRES_FIELD_SCOPE",
        )

    def test_synthetic_evidence_is_rejected_by_default(self):
        item = {
            "source_ids": ["provider_a", "provider_b"],
            "relationship": "independent",
            "field_path": "event.date",
            "basis": "fixture only",
            "evidence": {
                "kind": "synthetic_fixture",
                "reference": "fixture:lineage",
            },
        }
        self.assertFalse(validate_source_relationships([item], registry=self.registry)["valid"])
        self.assertTrue(
            validate_source_relationships([item], registry=self.registry, allow_synthetic=True)["valid"]
        )

    def test_same_origin_requires_upstream_in_pair(self):
        result = validate_source_relationships([{
            "source_ids": ["provider_a", "provider_b"],
            "relationship": "same_origin",
            "upstream_source_id": "provider_c",
            "basis": "shared publication",
            "evidence": {
                "kind": "shared_origin_documentation",
                "reference": "docs:source",
            },
        }], registry=self.registry)
        self.assertEqual(
            result["issues"][0]["reason"],
            "SAME_ORIGIN_UPSTREAM_INVALID",
        )

    def test_relationship_requires_a_basis(self):
        result = validate_source_relationships([{
            "source_ids": ["provider_a", "provider_b"],
            "relationship": "unknown",
            "evidence": None,
        }], registry=self.registry)
        self.assertIn(
            "RELATIONSHIP_BASIS_REQUIRED",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_unknown_without_evidence_is_not_independence(self):
        result = validate_source_relationships([{
            "source_ids": ["provider_a", "provider_b"],
            "relationship": "unknown",
            "basis": "not assessed",
            "evidence": None,
        }], registry=self.registry)
        self.assertTrue(result["valid"])
        self.assertEqual(result["relationships"][0]["relationship"], "unknown")

    def test_conflicting_same_origin_upstream_declarations_fail_closed(self):
        common = {
            "source_ids": ["provider_a", "provider_b"],
            "relationship": "same_origin",
            "basis": "shared origin",
            "evidence": {
                "kind": "shared_origin_documentation",
                "reference": "docs:source",
            },
            "field_path": "event.date",
        }
        result = validate_source_relationships([
            {**common, "upstream_source_id": "provider_a"},
            {**common, "upstream_source_id": "provider_b"},
        ], registry=self.registry)
        self.assertIn(
            "CONFLICTING_SOURCE_RELATIONSHIP",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_independence_rejects_shared_origin_evidence(self):
        result = validate_source_relationships([{
            "source_ids": ["provider_a", "provider_b"],
            "relationship": "independent",
            "field_path": "event.date",
            "basis": "shared publication",
            "evidence": {
                "kind": "shared_origin_documentation",
                "reference": "docs:shared-origin",
            },
        }], registry=self.registry)
        self.assertIn(
            "INDEPENDENCE_CONTRADICTED_BY_SHARED_ORIGIN_EVIDENCE",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_relationship_rejects_unregistered_source_ids(self):
        result = validate_source_relationships([{
            "source_ids": ["provider_a", "unknown_provider"],
            "relationship": "unknown",
            "basis": "not assessed",
            "evidence": None,
        }], registry=self.registry)
        self.assertIn(
            "SOURCE_NOT_REGISTERED",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_relationship_rejects_malformed_values_without_type_errors(self):
        malformed = [
            {"source_ids": ["provider_a", "provider_b"], "relationship": [], "basis": "x"},
            {
                "source_ids": ["provider_a", "provider_b"],
                "relationship": "independent",
                "field_paths": ["event.date", []],
                "basis": "x",
                "evidence": {"kind": "direct_source_comparison", "reference": "audit:1"},
            },
            {
                "source_ids": ["provider_a", "provider_b"],
                "relationship": "independent",
                "field_path": "event.dtae",
                "basis": "x",
                "evidence": {"kind": "direct_source_comparison", "reference": "audit:1"},
            },
            {
                "source_ids": ["provider_a", "provider_b"],
                "relationship": "independent",
                "field_path": "event.date",
                "basis": "x",
                "evidence": {"kind": [], "reference": "audit:1"},
            },
        ]
        for item in malformed:
            result = validate_source_relationships([item], registry=self.registry)
            self.assertFalse(result["valid"])

    def test_conflicting_lineage_declarations_fail_closed(self):
        common = {
            "source_ids": ["provider_a", "provider_b"],
            "basis": "documented",
            "evidence": {
                "kind": "direct_source_comparison",
                "reference": "audit:42",
            },
        }
        result = validate_source_relationships([
            {
                **common,
                "relationship": "independent",
                "field_path": "event.date",
            },
            {
                **common,
                "relationship": "same_origin",
                "upstream_source_id": "provider_a",
                "field_path": "event.date",
            },
        ], registry=self.registry)
        self.assertIn(
            "CONFLICTING_SOURCE_RELATIONSHIP",
            {issue["reason"] for issue in result["issues"]},
        )


class SourceDeclarationTests(unittest.TestCase):
    def setUp(self):
        self.definition = SourceDefinition(
            "provider_alpha", "secondary", {"UFC": ("event.date",)}
        )

    def collection(self, connector_version="provider-alpha-v1"):
        return {
            "collection_id": "collection-1",
            "source_id": "provider_alpha",
            "source_kind": "secondary",
            "contract_version": "1.0-draft",
            "connector_version": connector_version,
            "scope": {"organizations": ["UFC"]},
        }

    def observation(self, field_path="event.date"):
        return {
            "observation_id": "observation-1",
            "source_id": "provider_alpha",
            "source_kind": "secondary",
            "contract_version": "1.0-draft",
            "entity_type": "event",
            "organization_scope": "UFC",
            "field_path": field_path,
            "value": {"normalized": "2027-01-15", "state": "value"},
        }

    def test_connector_declaration_is_separate_from_field_trust(self):
        registry = SourceRegistry(
            [self.definition],
            declarations=[SourceDeclaration(
                "provider_alpha", "Provider Alpha", "provider-alpha-v1",
                "rest_api", "https://provider.example/api", "Attribution text",
            )],
        )
        accepted = registry.validate_collection(
            self.collection(), [self.observation()]
        )
        self.assertTrue(accepted["valid"], accepted["issues"])

        ungranted = registry.validate_collection(
            self.collection(), [self.observation("event.title")]
        )
        self.assertIn(
            "SOURCE_FIELD_NOT_ELIGIBLE",
            {issue["reason"] for issue in ungranted["issues"]},
        )

    def test_connector_declaration_requires_matching_collection_version(self):
        registry = SourceRegistry(
            [self.definition],
            declarations=[SourceDeclaration(
                "provider_alpha", "Provider Alpha", "provider-alpha-v1", "rest_api"
            )],
        )
        missing = registry.validate_collection(
            self.collection(None), [self.observation()]
        )
        self.assertIn(
            "COLLECTION_CONNECTOR_VERSION_MISSING",
            {issue["reason"] for issue in missing["issues"]},
        )
        mismatch = registry.validate_collection(
            self.collection("provider-alpha-v2"), [self.observation()]
        )
        self.assertIn(
            "COLLECTION_CONNECTOR_VERSION_MISMATCH",
            {issue["reason"] for issue in mismatch["issues"]},
        )

    def test_partial_connector_declarations_do_not_block_trusted_sources(self):
        registry = SourceRegistry(
            [
                self.definition,
                SourceDefinition(
                    "provider_beta", "secondary", {"UFC": ("event.date",)}
                ),
            ],
            declarations=[SourceDeclaration(
                "provider_alpha", "Provider Alpha", "provider-alpha-v1",
                "rest_api",
            )],
        )
        collection = self.collection()
        collection["source_id"] = "provider_beta"
        collection.pop("connector_version")
        observation = self.observation()
        observation["source_id"] = "provider_beta"

        result = registry.validate_collection(collection, [observation])
        self.assertTrue(result["valid"], result["issues"])
        self.assertNotIn(
            "SOURCE_DECLARATION_MISSING",
            {issue["reason"] for issue in result["issues"]},
        )

    def test_declaration_must_reference_a_registered_trust_definition(self):
        with self.assertRaisesRegex(ValueError, "sans SourceDefinition"):
            SourceRegistry(
                [self.definition],
                declarations=[SourceDeclaration(
                    "unregistered", "Unregistered", "v1", "rest_api"
                )],
            )

    def test_declaration_rejects_urls_that_could_contain_credentials_or_tokens(self):
        for url in (
            "ftp://provider.example/api",
            "https://user:password@provider.example/api",
            "https://provider.example/api?token=secret",
            "https://provider.example/api#fragment",
            "https:// bad-host.example/api",
            "https://provider.example:invalid/api",
            "https://provider.example:70000/api",
            "https://[::1/api",
            "https://provider.example:/api",
        ):
            with self.subTest(url=url):
                with self.assertRaises(ValueError):
                    SourceDeclaration("provider", "Provider", "v1", "rest_api", url)




if __name__ == "__main__":
    unittest.main()

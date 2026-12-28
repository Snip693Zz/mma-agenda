import unittest

from sources.common.discipline import qualify_discipline


class DisciplineQualificationTests(unittest.TestCase):
    def test_missing_official_historical_event_discipline_uses_explicit_exception(self):
        result = qualify_discipline(
            None, entity_type="event", source_kind="official",
            organization_code="UFC",
        )
        self.assertEqual(result["discipline"], "MMA")
        self.assertEqual(result["origin"], "OFFICIAL_ORGANIZATION_RULE")

    def test_missing_official_historical_fight_discipline_uses_explicit_exception(self):
        result = qualify_discipline(
            None, entity_type="fight", source_kind="official",
            organization_code="ARES",
        )
        self.assertEqual(result["discipline"], "MMA")

    def test_secondary_source_never_inherits_historical_organization_mma_classification(self):
        result = qualify_discipline(
            None, entity_type="fight", source_kind="secondary",
            organization_code="UFC",
        )
        self.assertEqual(result["discipline"], "UNKNOWN")

    def test_organization_record_does_not_use_event_fight_exception(self):
        result = qualify_discipline(
            None, entity_type="organization", source_kind="official",
            organization_code="UFC",
        )
        self.assertEqual(result["discipline"], "UNKNOWN")

    def test_known_non_mma_values_are_not_reclassified_as_mma(self):
        result = qualify_discipline(
            "Kickboxing", entity_type="fight", source_kind="secondary",
            organization_code="UFC",
        )
        self.assertEqual(result["discipline"], "NON_MMA")

    def test_unknown_labels_remain_unknown(self):
        result = qualify_discipline(
            "combat sport", entity_type="fight", source_kind="secondary"
        )
        self.assertEqual(result["discipline"], "UNKNOWN")

    def test_malformed_entity_source_and_origin_values_fail_closed(self):
        invalid_entity = qualify_discipline(
            "MMA", entity_type=[], source_kind="secondary",
        )
        invalid_source = qualify_discipline(
            "MMA", entity_type="fight", source_kind=[],
        )
        invalid_origin = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary", origin=[],
        )
        self.assertEqual(invalid_entity["reason"], "ENTITY_TYPE_NOT_QUALIFIABLE")
        self.assertEqual(invalid_source["reason"], "SOURCE_KIND_INVALID")
        self.assertEqual(invalid_origin["reason"], "DISCIPLINE_ORIGIN_INVALID")

    def test_secondary_mma_without_origin_is_not_qualified(self):
        missing = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary",
        )
        none = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary", origin="NONE",
        )
        self.assertEqual(missing["discipline"], "UNKNOWN")
        self.assertEqual(missing["reason"], "SECONDARY_MMA_ORIGIN_REQUIRED")
        self.assertEqual(none["discipline"], "UNKNOWN")

    def test_provider_effective_value_preserves_origin_uncertainty(self):
        result = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary",
            origin="PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED",
        )
        self.assertEqual(result["discipline"], "MMA")
        self.assertEqual(result["reason"], "DISCIPLINE_ORIGIN_UNDETERMINED")

    def test_inheritance_requires_documentary_evidence(self):
        rejected = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary",
            origin="INHERITED_ORGANIZATION_SPORT",
        )
        accepted = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary",
            origin="INHERITED_ORGANIZATION_SPORT",
            organization_code="UFC",
            inheritance_evidence={
                "kind": "organization_scope_sport",
                "reference": "https://provider.example/docs/sport-inheritance",
                "organization_code": "ufc",
            },
        )
        self.assertEqual(rejected["discipline"], "UNKNOWN")
        self.assertEqual(accepted["discipline"], "MMA")

    def test_inheritance_rejects_evidence_for_a_different_organization(self):
        result = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary",
            organization_code="UFC",
            origin="INHERITED_ORGANIZATION_SPORT",
            inheritance_evidence={
                "kind": "organization_scope_sport",
                "reference": "https://provider.example/docs/sport-inheritance",
                "organization_code": "PFL",
            },
        )
        self.assertEqual(result["discipline"], "UNKNOWN")
        self.assertEqual(result["reason"], "INHERITANCE_NOT_DOCUMENTED")

    def test_origin_must_match_entity_type(self):
        result = qualify_discipline(
            "MMA", entity_type="event", source_kind="secondary",
            origin="EXPLICIT_FIGHT_SPORT",
        )
        self.assertEqual(result["discipline"], "UNKNOWN")

    def test_fight_cannot_be_qualified_as_mixed_discipline(self):
        result = qualify_discipline(
            "MIXED", entity_type="fight", source_kind="secondary"
        )
        self.assertEqual(result["discipline"], "UNKNOWN")

    def test_event_and_fight_have_distinct_explicit_origins(self):
        event = qualify_discipline(
            "MMA", entity_type="event", source_kind="secondary",
            origin="EXPLICIT_EVENT_SPORT",
        )
        fight = qualify_discipline(
            "MMA", entity_type="fight", source_kind="secondary",
            origin="EXPLICIT_FIGHT_SPORT",
        )
        self.assertEqual(event["origin"], "EXPLICIT_EVENT_SPORT")
        self.assertEqual(fight["origin"], "EXPLICIT_FIGHT_SPORT")


if __name__ == "__main__":
    unittest.main()

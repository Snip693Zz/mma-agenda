"""Offline tests for the isolated multi-source resolver (synthetic data only)."""
import copy
import json
import unittest
from pathlib import Path

from multisource_resolver import (
    AMBIGUOUS, CONFLICT, CONFIRMED, NON_OFFICIAL, OFFICIAL, RESOLVED,
    NOT_ELIGIBLE, qualify_discipline, resolve_observations as _resolve_observations,
)

def resolve_observations(*args, **kwargs):
    """Test harness supplies explicit synthetic source and field configuration."""
    collections = list(args[0] if args else kwargs.get("collections", []))
    observations = [
        ({**item, "organization_scope": item.get("organization_scope") or "UFC"}
         if isinstance(item, dict) else item)
        for item in (args[1] if len(args) > 1 else kwargs.get("observations", []))
    ]
    if "source_registry" not in kwargs:
        registry = {}
        for item in collections:
            if not isinstance(item, dict):
                continue
            source_id = item.get("source_id")
            kind = item.get("source_kind")
            scope = item.get("scope") if isinstance(item.get("scope"), dict) else {}
            organizations = scope.get("organizations") or ["UFC"]
            fields = scope.get("fields_requested") or list(
                (item.get("field_coverage") or {}).get(
                    next(iter(scope.get("entity_types") or ["event"])), {}
                )
            )
            if source_id and kind:
                registry.setdefault(source_id, {
                    "kind": kind, "organizations": set(), "fields": set()
                })
                registry[source_id]["organizations"].update(organizations)
                registry[source_id]["fields"].update(fields)
        for item in observations:
            if not isinstance(item, dict):
                continue
            source_id = item.get("source_id")
            kind = item.get("source_kind")
            organization = item.get("organization_scope") or item.get("organization_code") or "UFC"
            field = item.get("field_path")
            if source_id and kind:
                registry.setdefault(source_id, {
                    "kind": kind, "organizations": set(), "fields": set()
                })
                entry = registry[source_id]
                if entry["kind"] != kind:
                    entry["kind"] = "conflict"
                entry["organizations"].add(organization)
                if field:
                    entry["fields"].add(field)
        kwargs["source_registry"] = {
            source_id: {
                "kind": item["kind"],
                "organizations": sorted(item["organizations"]),
                "fields": sorted(item["fields"]),
            }
            for source_id, item in registry.items()
        }
    if "eligible_sources" not in kwargs:
        allowed = {}
        for item in collections:
            if not isinstance(item, dict) or not item.get("source_id"):
                continue
            scope = item.get("scope") if isinstance(item.get("scope"), dict) else {}
            organizations = scope.get("organizations") or ["UFC"]
            fields = scope.get("fields_requested") or list(
                (item.get("field_coverage") or {}).get(
                    next(iter(scope.get("entity_types") or ["event"])), {}
                )
            )
            for organization in organizations:
                if not isinstance(organization, str):
                    continue
                for field in fields:
                    if isinstance(field, str):
                        allowed.setdefault(field, {}).setdefault(
                            organization.casefold(), set()
                        ).add(item["source_id"])
        for item in observations:
            if not isinstance(item, dict):
                continue
            organization = item.get("organization_scope") or item.get("organization_code") or "UFC"
            if item.get("field_path") and item.get("source_id"):
                allowed.setdefault(item["field_path"], {}).setdefault(
                    organization.casefold(), set()
                ).add(item["source_id"])
        kwargs["eligible_sources"] = allowed
    kwargs["allow_synthetic_evidence"] = True
    if len(args) > 1:
        args = (args[0], observations, *args[2:])
    else:
        kwargs["observations"] = observations
    return _resolve_observations(*args, **kwargs)

FIXTURES = Path(__file__).parent.parent / "tests" / "fixtures" / "source_observation_contract"


def make_collection(source, kind="secondary", state="returned",
                   status="success", coverage="complete",
                   entity_type="event", field="event.title"):
    return {
        "collection_id": "c-" + source + "-" + field.replace(".", "-"),
        "source_id": source,
        "source_kind": kind,
        "connector_version": "test",
        "scope": {
            "organizations": ["UFC"],
            "entity_types": [entity_type],
            "fields_requested": [field],
        },
        "field_coverage": {entity_type: {field: {
            "state": state, "basis": "synthetic_fixture",
            "evidence": None, "limitation": "Synthetic test only",
        }}},
        "status": status,
        "coverage": coverage,
    }


def make_observation(source, kind="secondary", entity_type="event",
                     external_id="event-1", local_id="local-1",
                     field="event.title", value="Synthetic event",
                     observed_at="2026-12-27T10:00:00Z",
                     source_updated_at=None, resolution="resolved",
                     observation_id=None, value_state="value",
                     organization_scope="UFC", source_record_id=None):
    return {
        "observation_id": observation_id or "o-" + source + "-" + field,
        "source_record_id": source_record_id,
        "observation_kind": "field_value",
        "collection_id": "c-" + source + "-" + field.replace(".", "-"),
        "source_id": source,
        "source_kind": kind,
        "entity_type": entity_type,
        "external_id": external_id,
        "local_entity_id": local_id,
        "local_entity_resolution": resolution,
        "organization_scope": organization_scope,
        "field_path": field,
        "source_field_path": field,
        "value": {
            "raw": value,
            "normalized": value,
            "state": value_state,
        },
        "observed_at": observed_at,
        "source_updated_at": source_updated_at,
        "evidence": {"url": "https://example.invalid/" + source, "locator": field},
    }


def verified_registry(local_id, pairs, entity_type="event"):
    return [{
        "entity_type": entity_type,
        "local_entity_id": local_id,
        "status": "verified",
        "basis": "stable_external_id_mapping",
        "evidence": {"kind": "synthetic_fixture", "reference": "fixture:test",
                     "observed_at": "2026-12-27T00:00:00Z"},
        "external_ids": [
            {
                "source_id": pair[0],
                "external_id": pair[1],
                "organization_scope": pair[2] if len(pair) > 2 else "UFC",
            }
            for pair in pairs
        ],
    }]


def get_field(report, field):
    return next(item for item in report["fields"] if item["field_path"] == field)


class MultiSourceResolverTests(unittest.TestCase):
    def test_official_wins_and_secondary_fills_a_different_missing_field(self):
        collections = [
            make_collection("official", "official", field="event.title"),
            make_collection("official", "official", field="event.date"),
            make_collection("official", "official", state="not_provided", field="event.venue"),
            make_collection("secondary", field="event.title"),
            make_collection("secondary", field="event.date"),
            make_collection("secondary", field="event.venue"),
        ]
        observations = [
            make_observation("official", "official", field="event.title", value="Official Night"),
            make_observation("official", "official", field="event.date", value="2027-03-01"),
            make_observation("secondary", field="event.title", value="Secondary Night"),
            make_observation("secondary", field="event.date", value="2027-03-02"),
            make_observation("secondary", field="event.venue", value="Example Arena"),
        ]
        registry = verified_registry("local-1", [
            ("official", "event-1"), ("secondary", "event-1")
        ])
        report = resolve_observations(collections, observations, identity_registry=registry)
        self.assertEqual(get_field(report, "event.title")["value"], "Official Night")
        self.assertEqual(get_field(report, "event.title")["reliability"], OFFICIAL)
        self.assertIn("OFFICIAL_VALUE_SELECTED", get_field(report, "event.title")["reasons"])
        self.assertEqual(get_field(report, "event.title")["official_coverage"], "covered")
        self.assertEqual(get_field(report, "event.date")["value"], "2027-03-01")
        venue = get_field(report, "event.venue")
        self.assertEqual(venue["value"], "Example Arena")
        self.assertEqual(venue["reliability"], NON_OFFICIAL)
        self.assertEqual(venue["official_coverage"], "verified_absence")
        self.assertTrue(report["event_visibility"][0]["visible"])

    def test_secondary_fills_when_official_collection_is_partial(self):
        collections = [
            make_collection("official", "official", status="partial",
                            coverage="partial", state="unknown", field="event.date"),
            make_collection("secondary", field="event.date"),
        ]
        observations = [
            make_observation("secondary", field="event.date", value="2027-04-04")
        ]
        report = resolve_observations(collections, observations)
        result = get_field(report, "event.date")
        self.assertEqual(result["status"], RESOLVED)
        self.assertEqual(result["value"], "2027-04-04")
        self.assertEqual(result["reliability"], NON_OFFICIAL)
        self.assertEqual(result["official_coverage"], "incomplete")
        self.assertIn("INCOMPLETE_OFFICIAL_COVERAGE", result["reasons"])
        self.assertIn("SECONDARY_VALUE_SELECTED", result["reasons"])

    def test_secondary_fills_when_official_collection_failed(self):
        collections = [
            make_collection("official", "official", status="failed",
                            coverage="unknown", state="unreadable"),
            make_collection("secondary", field="event.title"),
        ]
        observations = [
            make_observation("secondary", field="event.title", value="Fallback")
        ]
        result = get_field(resolve_observations(collections, observations), "event.title")
        self.assertEqual(result["value"], "Fallback")
        self.assertEqual(result["official_coverage"], "incomplete")
        self.assertIn("OFFICIAL_COLLECTION_FAILED", result["reasons"])
        self.assertIn("COLLECTION_ERROR", result["reasons"])

    def test_only_complete_successful_not_provided_proves_official_absence(self):
        collections = [
            make_collection("official", "official", state="not_provided", field="event.venue"),
            make_collection("secondary", field="event.venue"),
        ]
        observations = [make_observation("secondary", field="event.venue", value="Arena")]
        result = get_field(resolve_observations(collections, observations), "event.venue")
        self.assertEqual(result["official_coverage"], "verified_absence")
        self.assertIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_real_official_absence_requires_response_payload_reference(self):
        official = make_collection(
            "official", "official", state="not_provided", field="event.venue")
        field = official["field_coverage"]["event"]["event.venue"]
        field["basis"] = "response_payload"
        field["evidence"] = {
            "kind": "response_payload",
            "reference": "response:event-1",
            "locator": "$.event",
        }
        field["limitation"] = None
        report = resolve_observations(
            [official, make_collection("secondary", field="event.venue")],
            [make_observation("secondary", field="event.venue", value="Arena")],
        )
        result = get_field(report, "event.venue")
        self.assertEqual(result["official_coverage"], "verified_absence")
        self.assertIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_official_not_provided_without_locatable_proof_is_not_verified_absence(self):
        official = make_collection(
            "official", "official", state="not_provided", field="event.venue")
        official["field_coverage"]["event"]["event.venue"]["basis"] = "unknown"
        report = resolve_observations(
            [official, make_collection("secondary", field="event.venue")],
            [make_observation("secondary", field="event.venue", value="Arena")],
        )
        result = get_field(report, "event.venue")
        self.assertEqual(result["official_coverage"], "incomplete")
        self.assertIn("OFFICIAL_ABSENCE_UNPROVEN", result["reasons"])
        self.assertNotIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_no_official_collection_is_not_proof_of_absence(self):
        report = resolve_observations(
            [make_collection("secondary")],
            [make_observation("secondary")],
        )
        self.assertEqual(get_field(report, "event.title")["official_coverage"], "incomplete")

    def test_confirmed_requires_proven_independence_and_same_verified_entity(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             value="Lightweight", field="fight.weight_class"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             value="Lightweight", field="fight.weight_class"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1")
        ], entity_type="fight")
        collections = [
            make_collection("alpha", entity_type="fight", field="fight.weight_class"),
            make_collection("beta", entity_type="fight", field="fight.weight_class"),
        ]
        unknown = [{"source_ids": ["alpha", "beta"], "relationship": "unknown",
                    "basis": "No proof", "evidence": None}]
        report = resolve_observations(collections, observations,
                                      source_relationships=unknown,
                                      identity_registry=registry)
        self.assertEqual(get_field(report, "fight.weight_class")["reliability"], NON_OFFICIAL)
        independent = [{"source_ids": ["alpha", "beta"], "relationship": "independent",
                        "field_path": "fight.weight_class",
                        "basis": "Direct comparison", "evidence": {
                            "kind": "synthetic_fixture", "reference": "fixture",
                            "observed_at": "2026-12-27T00:00:00Z"}}]
        report = resolve_observations(collections, observations,
                                      source_relationships=independent,
                                      identity_registry=registry)
        result = get_field(report, "fight.weight_class")
        self.assertEqual(result["reliability"], CONFIRMED)
        self.assertEqual(result["selected_source_ids"], ["alpha", "beta"])

    def test_unscoped_independence_is_not_reused_across_multiple_fields(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.weight_class", value="Lightweight"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.weight_class", value="Lightweight"),
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled",
                             observation_id="alpha-status"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled",
                             observation_id="beta-status"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1")
        ], entity_type="fight")
        relationship = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "basis": "Unscoped evidence", "evidence": {
                "kind": "synthetic_fixture", "reference": "fixture",
                "observed_at": "2026-12-27T00:00:00Z"},
        }]
        report = resolve_observations(
            [], observations, source_relationships=relationship,
            identity_registry=registry)
        self.assertEqual(get_field(report, "fight.weight_class")["reliability"], NON_OFFICIAL)
        self.assertEqual(get_field(report, "fight.status")["reliability"], NON_OFFICIAL)

    def test_confirmation_report_names_only_the_proven_independent_pair(self):
        observations = [
            make_observation(source, entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled")
            for source in ("alpha", "beta", "gamma")
        ]
        registry = verified_registry("fight-local", [
            (source, "fight-1") for source in ("alpha", "beta", "gamma")
        ], entity_type="fight")
        relationships = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "field_path": "fight.status",
            "basis": "Direct comparison",
            "evidence": {"kind": "synthetic_fixture", "reference": "fixture",
                         "observed_at": "2026-12-27T00:00:00Z"},
        }]
        result = get_field(resolve_observations(
            [], observations, source_relationships=relationships,
            identity_registry=registry), "fight.status")
        self.assertEqual(result["reliability"], CONFIRMED)
        self.assertEqual(result["selected_source_ids"], ["alpha", "beta", "gamma"])
        self.assertEqual(result["confirmation_source_ids"], ["alpha", "beta"])

    def test_confirmed_pair_does_not_hide_a_contradictory_secondary_source(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.weight_class", value="Lightweight",
                             source_updated_at="2026-12-27T09:00:00Z"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.weight_class", value="Lightweight",
                             source_updated_at="2026-12-27T09:00:00Z"),
            make_observation("gamma", entity_type="fight", external_id="fight-1",
                             field="fight.weight_class", value="Welterweight",
                             source_updated_at="2026-12-27T10:00:00Z"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1"), ("gamma", "fight-1")
        ], entity_type="fight")
        relationships = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "field_path": "fight.weight_class",
            "basis": "Direct comparison",
            "evidence": {"kind": "synthetic_fixture", "reference": "fixture",
                         "observed_at": "2026-12-27T00:00:00Z"},
        }]
        result = get_field(resolve_observations(
            [], observations, source_relationships=relationships,
            identity_registry=registry), "fight.weight_class")
        self.assertEqual(result["status"], CONFLICT)
        self.assertIsNone(result["reliability"])

    def test_synthetic_independence_requires_explicit_opt_in(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1")
        ], entity_type="fight")
        # Keep identity proof independent of the synthetic lineage proof under test.
        registry[0]["evidence"]["kind"] = "direct_source_comparison"
        relationships = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "field_path": "fight.status",
            "basis": "Synthetic test assertion",
            "evidence": {"kind": "synthetic_fixture", "reference": "fixture",
                         "observed_at": "2026-12-27T00:00:00Z"},
        }]
        config = {
            "identity_registry": registry,
            "source_relationships": relationships,
            "source_registry": {
                "alpha": {"kind": "secondary", "organizations": ["UFC"],
                          "fields": ["fight.status"]},
                "beta": {"kind": "secondary", "organizations": ["UFC"],
                         "fields": ["fight.status"]},
            },
            "eligible_sources": {"fight.status": {"ufc": {"alpha", "beta"}}},
        }
        default_report = _resolve_observations([], observations, **config)
        self.assertEqual(get_field(default_report, "fight.status")["reliability"],
                         NON_OFFICIAL)
        test_report = _resolve_observations(
            [], observations, allow_synthetic_evidence=True, **config
        )
        self.assertEqual(get_field(test_report, "fight.status")["reliability"],
                         CONFIRMED)

    def test_unscoped_same_origin_or_unknown_invalidates_scoped_independence(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1")
        ], entity_type="fight")
        scoped_independence = {
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "field_path": "fight.status",
            "basis": "Scoped independence",
            "evidence": {"kind": "synthetic_fixture", "reference": "fixture",
                         "observed_at": "2026-12-27T00:00:00Z"},
        }
        for contradiction in (
            {"relationship": "same_origin", "upstream_source_id": "alpha",
             "basis": "Unscoped shared lineage",
             "evidence": {"kind": "synthetic_fixture", "reference": "fixture",
                          "observed_at": "2026-12-27T00:00:00Z"}},
            {"relationship": "unknown", "basis": "Unscoped unknown lineage",
             "evidence": None},
        ):
            with self.subTest(relationship=contradiction["relationship"]):
                report = resolve_observations(
                    [], observations,
                    source_relationships=[
                        scoped_independence,
                        {"source_ids": ["alpha", "beta"], **contradiction},
                    ],
                    identity_registry=registry,
                )
                self.assertEqual(
                    get_field(report, "fight.status")["reliability"], NON_OFFICIAL
                )

    def test_independence_claim_without_complete_proof_is_not_accepted(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.weight_class", value="Lightweight"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.weight_class", value="Lightweight"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1")
        ], entity_type="fight")
        relationship = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "basis": "Claim without full evidence", "evidence": {"reference": "fixture"},
        }]
        result = get_field(resolve_observations(
            [], observations, source_relationships=relationship,
            identity_registry=registry), "fight.weight_class")
        self.assertEqual(result["reliability"], NON_OFFICIAL)

    def test_unrecognized_evidence_kind_cannot_prove_independence(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1")
        ], entity_type="fight")
        relationship = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "basis": "Unrecognized proof type",
            "evidence": {"kind": "invented_kind", "reference": "fixture",
                         "observed_at": "2026-12-27T00:00:00Z"},
        }]
        result = get_field(resolve_observations(
            [], observations, source_relationships=relationship,
            identity_registry=registry), "fight.status")
        self.assertEqual(result["reliability"], NON_OFFICIAL)

    def test_shared_origin_documentation_cannot_prove_independence(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
            make_observation("beta", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
        ]
        registry = verified_registry("fight-local", [
            ("alpha", "fight-1"), ("beta", "fight-1")
        ], entity_type="fight")
        relationship = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "basis": "Documentation of shared upstream source",
            "evidence": {"kind": "shared_origin_documentation",
                         "reference": "fixture",
                         "observed_at": "2026-12-27T00:00:00Z"},
        }]
        result = get_field(resolve_observations(
            [], observations, source_relationships=relationship,
            identity_registry=registry), "fight.status")
        self.assertEqual(result["reliability"], NON_OFFICIAL)

    def test_same_origin_sources_do_not_confirm_each_other(self):
        observations = [
            make_observation("gamma", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
            make_observation("delta", entity_type="fight", external_id="fight-1",
                             field="fight.status", value="scheduled"),
        ]
        collections = [
            make_collection("gamma", entity_type="fight", field="fight.status"),
            make_collection("delta", entity_type="fight", field="fight.status"),
        ]
        registry = verified_registry("fight-local", [
            ("gamma", "fight-1"), ("delta", "fight-1")
        ], entity_type="fight")
        relationship = [{
            "source_ids": ["gamma", "delta"], "relationship": "same_origin",
            "upstream_source_id": "gamma", "basis": "Republished",
            "evidence": {"kind": "synthetic_fixture", "reference": "fixture",
                         "observed_at": "2026-12-27T00:00:00Z"},
        }]
        result = get_field(resolve_observations(
            collections, observations, source_relationships=relationship,
            identity_registry=registry), "fight.status")
        self.assertEqual(result["reliability"], NON_OFFICIAL)
        self.assertIn("SOURCE_LINEAGE_SHARED", result["reasons"])

    def test_same_level_conflict_is_not_broken_by_observation_time(self):
        observations = [
            make_observation("alpha", value="A", observed_at="2026-12-27T12:00:00Z"),
            make_observation("beta", value="B", observed_at="2026-12-27T13:00:00Z"),
        ]
        registry = verified_registry("local-1", [
            ("alpha", "event-1"), ("beta", "event-1")
        ])
        result = get_field(resolve_observations([], observations,
                                               identity_registry=registry), "event.title")
        self.assertEqual(result["status"], CONFLICT)
        self.assertIn("SAME_LEVEL_CONFLICT", result["reasons"])
        self.assertIn("FRESHNESS_NOT_VERIFIED", result["reasons"])

    def test_verified_source_updated_at_can_break_a_same_tier_conflict(self):
        observations = [
            make_observation("alpha", value="Old", source_updated_at="2026-12-26T10:00:00Z"),
            make_observation("beta", value="New", source_updated_at="2026-12-27T10:00:00Z"),
        ]
        registry = verified_registry("local-1", [
            ("alpha", "event-1"), ("beta", "event-1")
        ])
        result = get_field(resolve_observations([], observations,
                                               identity_registry=registry), "event.title")
        self.assertEqual(result["status"], RESOLVED)
        self.assertEqual(result["value"], "New")
        self.assertIn("VERIFIED_SOURCE_FRESHNESS", result["reasons"])

    def test_missing_source_updated_at_prevents_freshness_comparison(self):
        observations = [
            make_observation("alpha", value="Dated", source_updated_at="2026-12-27T10:00:00Z"),
            make_observation("beta", value="Undated", source_updated_at=None),
        ]
        registry = verified_registry("local-1", [
            ("alpha", "event-1"), ("beta", "event-1")
        ])
        result = get_field(resolve_observations([], observations,
                                               identity_registry=registry), "event.title")
        self.assertEqual(result["status"], CONFLICT)

    def test_fuzzy_identity_basis_never_authorizes_cross_source_matching(self):
        observations = [
            make_observation("alpha", value="A"),
            make_observation("beta", value="A"),
        ]
        registry = verified_registry("local-1", [
            ("alpha", "event-1"), ("beta", "event-1")
        ])
        registry[0]["basis"] = "fuzzy_name_match"
        report = resolve_observations([], observations, identity_registry=registry)
        self.assertEqual(len(report["fields"]), 2)
        self.assertTrue(all(item["local_entity_id"] is None for item in report["fields"]))
        self.assertTrue(all(item["status"] == "CANDIDATE"
                            for item in report["identity_candidates"]))

    def test_identity_registry_without_complete_proof_is_not_trusted(self):
        observations = [
            make_observation("alpha", value="A"),
            make_observation("beta", value="A"),
        ]
        registry = [{
            "entity_type": "event", "local_entity_id": "local-1",
            "status": "verified", "basis": "unsupported assertion",
            "evidence": {"kind": "synthetic_fixture", "reference": "missing timestamp"},
            "external_ids": [
                {"source_id": "alpha", "external_id": "event-1"},
                {"source_id": "beta", "external_id": "event-1"},
            ],
        }]
        report = resolve_observations([], observations, identity_registry=registry)
        self.assertEqual(len(report["fields"]), 2)
        self.assertTrue(all(item["local_entity_id"] is None for item in report["fields"]))

    def test_known_official_value_survives_a_failed_official_collection(self):
        collections = [
            make_collection("official", "official", status="failed",
                            coverage="unknown", state="unreadable"),
            make_collection("secondary", field="event.title"),
        ]
        observations = [
            make_observation("official", "official", value="Known official value"),
            make_observation("secondary", value="Secondary alternative"),
        ]
        registry = verified_registry("local-1", [
            ("official", "event-1"), ("secondary", "event-1")
        ])
        result = get_field(resolve_observations(
            collections, observations, identity_registry=registry), "event.title")
        self.assertEqual(result["value"], "Known official value")
        self.assertEqual(result["reliability"], OFFICIAL)
        self.assertEqual(result["official_coverage"], "incomplete")
        self.assertIn("OFFICIAL_COLLECTION_FAILED", result["reasons"])

    def test_stable_fight_external_id_keeps_reordered_observations_on_one_entity(self):
        fixture = json.loads((FIXTURES / "03_stable_fight_identity.json").read_text())
        report = resolve_observations(fixture["collections"], fixture["observations"])
        self.assertEqual(len(report["fields"]), 1)
        self.assertEqual(report["fields"][0]["entity_type"], "fight")
        # No identity is created from the changed card position; without a
        # verified source update timestamp the two values remain a conflict.
        self.assertEqual(report["fields"][0]["status"], CONFLICT)
        self.assertEqual(len(report["identity_candidates"]), 2)
        self.assertTrue(all(
            item["status"] == "CANDIDATE"
            for item in report["identity_candidates"]
        ))

    def test_unidentified_fight_opponent_replacement_remains_a_candidate(self):
        relation = make_observation(
            "secondary", entity_type="fight", external_id=None, local_id=None,
            field="fight.participants",
            value={"before": ["fighter-A", "fighter-B"],
                   "after": ["fighter-A", "fighter-C"]},
            resolution="ambiguous",
        )
        relation["observation_kind"] = "entity_relation"
        report = resolve_observations([], [relation])
        self.assertEqual(report["relations"][0]["reason"],
                         "FIGHT_OPPONENT_REPLACEMENT_UNPROVEN")
        self.assertFalse(report["relations"][0]["local_identity_merged"])

    def test_provider_external_ids_can_be_scoped_by_organization(self):
        observations = [
            make_observation("ufcalendar", external_id="event-77",
                             organization_scope="UFC", value="UFC event"),
            make_observation("ufcalendar", external_id="event-77",
                             organization_scope="PFL", value="PFL event"),
        ]
        report = resolve_observations([], observations)
        self.assertEqual(len(report["fields"]), 2)
        self.assertNotEqual(report["fields"][0]["entity_key"], report["fields"][1]["entity_key"])

    def test_identity_registry_mapping_is_organization_scoped(self):
        observation = make_observation(
            "ufcalendar", external_id="event-77", organization_scope="PFL"
        )
        registry = verified_registry("local-ufc", [
            ("ufcalendar", "event-77", "UFC")
        ])
        report = resolve_observations([], [observation], identity_registry=registry)
        self.assertIsNone(report["fields"][0]["local_entity_id"])
        self.assertTrue(report["fields"][0]["entity_key"].startswith("external:"))

    def test_external_ids_are_source_scoped_without_verified_cross_source_mapping(self):
        observations = [
            make_observation("alpha", value="A"),
            make_observation("beta", value="B"),
        ]
        report = resolve_observations([], observations)
        self.assertEqual(len(report["fields"]), 2)
        self.assertNotEqual(report["fields"][0]["entity_key"], report["fields"][1]["entity_key"])

    def test_missing_external_id_remains_a_candidate_even_with_local_name_match(self):
        observation = make_observation("secondary", external_id=None, local_id="maybe-same",
                                       resolution="ambiguous")
        report = resolve_observations([], [observation])
        self.assertEqual(len(report["fields"]), 1)
        self.assertTrue(report["fields"][0]["entity_key"].startswith("source-local:"))
        self.assertEqual(report["fields"][0]["local_entity_id"], None)
        self.assertEqual(report["identity_candidates"][0]["status"], "AMBIGUOUS")
        self.assertEqual(report["summary"]["candidate_identity_count"], 0)
        self.assertEqual(report["summary"]["ambiguous_identity_count"], 1)

    def test_conflicting_verified_identity_registry_entries_become_ambiguous(self):
        observation = make_observation("secondary")
        registry = verified_registry("local-A", [("secondary", "event-1")]) + verified_registry(
            "local-B", [("secondary", "event-1")]
        )
        report = resolve_observations([], [observation], identity_registry=registry)
        self.assertEqual(len(report["fields"]), 1)
        self.assertIsNone(report["fields"][0]["local_entity_id"])
        self.assertEqual(report["identity_candidates"][0]["status"], AMBIGUOUS)

    def test_stable_external_id_remains_resolvable_when_local_match_is_ambiguous(self):
        observation = make_observation(
            "secondary", external_id="event-1", local_id="maybe-same",
            resolution="ambiguous", value="Source-scoped event")
        report = resolve_observations([], [observation])
        self.assertEqual(len(report["fields"]), 1)
        self.assertEqual(report["fields"][0]["value"], "Source-scoped event")
        self.assertIsNone(report["fields"][0]["local_entity_id"])
        self.assertEqual(report["identity_candidates"][0]["status"], AMBIGUOUS)

    def test_entity_relation_is_reported_without_local_identity_merge(self):
        relation = make_observation("secondary", entity_type="fighter",
                                    external_id="fighter-old", local_id="fighter-local",
                                    field="fighter.identity_redirect", value={
                                        "source_external_id": "fighter-old",
                                        "target_external_id": "fighter-new",
                                    })
        relation["observation_kind"] = "entity_relation"
        report = resolve_observations([], [relation])
        self.assertEqual(len(report["relations"]), 1)
        self.assertFalse(report["relations"][0]["local_identity_merged"])
        self.assertFalse(report["relations"][0]["automatic_local_mutation"])

    def test_external_id_redirect_cycle_is_reported_without_mutation(self):
        observations = []
        for source_external, target_external in (
            ("fighter-A", "fighter-B"), ("fighter-B", "fighter-A")
        ):
            item = make_observation(
                "secondary", entity_type="fighter", external_id=source_external,
                local_id=None, field="fighter.identity_redirect",
                value={"source_external_id": source_external,
                       "target_external_id": target_external},
            )
            item["observation_kind"] = "entity_relation"
            item["observation_id"] = "redirect-" + source_external
            observations.append(item)
        report = resolve_observations([], observations)
        self.assertEqual(len(report["relations"]), 2)
        self.assertTrue(all(
            item["reason"] == "EXTERNAL_ID_REDIRECT_CYCLE"
            for item in report["relations"]
        ))
        self.assertTrue(all(
            item["local_identity_merged"] is False
            for item in report["relations"]
        ))

    def test_conflicting_redirect_targets_are_ambiguous_not_last_write_wins(self):
        observations = []
        for target in ("fighter-B", "fighter-C"):
            item = make_observation(
                "secondary", entity_type="fighter", external_id="fighter-A",
                local_id=None, field="fighter.identity_redirect",
                value={"source_external_id": "fighter-A",
                       "target_external_id": target},
            )
            item["observation_kind"] = "entity_relation"
            item["observation_id"] = "redirect-to-" + target
            observations.append(item)
        report = resolve_observations([], observations)
        self.assertTrue(all(
            item["identity_status"] == "ambiguous_conflict"
            and item["reason"] == "EXTERNAL_ID_REDIRECT_CONFLICT"
            and item["local_identity_merged"] is False
            for item in report["relations"]
        ))

    def test_event_display_requires_only_usable_title_and_date(self):
        observations = [
            make_observation("secondary", field="event.title", value="Night 1"),
            make_observation("secondary", field="event.date", value="2027-05-01"),
        ]
        report = resolve_observations([], observations)
        self.assertTrue(report["event_visibility"][0]["visible"])

    def test_utc_event_datetime_is_preserved_when_local_timezone_is_unknown(self):
        observations = [
            make_observation("secondary", field="event.title", value="Night 1"),
            make_observation("secondary", field="event.date",
                             value="2027-05-01T22:00:00Z"),
        ]
        report = resolve_observations([], observations)
        self.assertTrue(report["event_visibility"][0]["visible"])
        self.assertEqual(report["event_visibility"][0]["date_timezone_status"],
                         "LOCAL_DATE_UNKNOWN")
        self.assertEqual(get_field(report, "event.date")["value"],
                         "2027-05-01T22:00:00Z")

    def test_known_event_timezone_is_reported_without_rewriting_the_timestamp(self):
        observations = [
            make_observation("secondary", field="event.title", value="Night 1"),
            make_observation("secondary", field="event.date",
                             value="2027-05-01T22:00:00Z"),
            make_observation("secondary", field="event.timezone",
                             value="Europe/Paris"),
        ]
        report = resolve_observations([], observations)
        self.assertEqual(report["event_visibility"][0]["date_timezone_status"], "KNOWN")
        self.assertEqual(get_field(report, "event.date")["value"],
                         "2027-05-01T22:00:00Z")

    def test_event_date_must_be_a_usable_iso_date_or_datetime(self):
        observations = [
            make_observation("secondary", field="event.title", value="Night 1"),
            make_observation("secondary", field="event.date", value="next Saturday"),
        ]
        report = resolve_observations([], observations)
        self.assertFalse(report["event_visibility"][0]["visible"])

    def test_event_without_date_is_not_displayable(self):
        report = resolve_observations(
            [], [make_observation("secondary", field="event.title", value="Night 1")]
        )
        self.assertFalse(report["event_visibility"][0]["visible"])

    def test_observation_is_not_trusted_without_source_registry_and_field_policy(self):
        observation = make_observation("secondary")
        report = _resolve_observations([], [observation])
        result = get_field(report, "event.title")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertIn("SOURCE_NOT_ELIGIBLE", result["reasons"])

    def test_observation_source_kind_must_match_trusted_registry(self):
        observation = make_observation("secondary", kind="secondary")
        report = _resolve_observations(
            [], [observation],
            source_registry={"secondary": {
                "kind": "official", "organizations": ["UFC"],
                "fields": ["event.title"],
            }},
            eligible_sources={"event.title": {"ufc": {"secondary"}}},
        )
        result = get_field(report, "event.title")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertIn("SOURCE_NOT_ELIGIBLE", result["reasons"])

    def test_field_source_eligibility_is_applied(self):
        observations = [make_observation("blocked", value="Do not use")]
        result = get_field(resolve_observations(
            [], observations, eligible_sources={"event.title": {"ufc": {"allowed"}}}
        ), "event.title")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertIn("SOURCE_NOT_ELIGIBLE", result["reasons"])

    def test_explicit_null_remains_distinct_from_missing_or_unreadable(self):
        observation = make_observation(
            "official", "official", value=None, value_state="explicit_null")
        report = resolve_observations(
            [make_collection("official", "official", state="not_provided")],
            [observation])
        result = get_field(report, "event.title")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertIsNone(result["value"])
        self.assertIsNone(result["selected_value_state"])
        self.assertEqual(result["official_coverage"], "mixed")
        self.assertIn("EXPLICIT_NULL", result["reasons"])
        self.assertIn("COLLECTION_COVERAGE_INCONSISTENT", result["reasons"])
        self.assertEqual(len(result["alternatives"]), 1)

    def test_official_coverage_from_another_organization_is_not_applied(self):
        collection = make_collection(
            "official", "official", state="not_provided", field="event.venue")
        collection["scope"]["organizations"] = ["UFC"]
        observation = make_observation(
            "secondary", field="event.venue", value="Venue B",
            organization_scope="PFL")
        report = resolve_observations([collection], [observation])
        result = get_field(report, "event.venue")
        self.assertEqual(result["official_coverage"], "incomplete")
        self.assertIn("INCOMPLETE_OFFICIAL_COVERAGE", result["reasons"])
        self.assertNotIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_secondary_value_can_fill_an_official_explicit_null(self):
        official = make_observation(
            "official", "official", value=None, value_state="explicit_null")
        secondary = make_observation("secondary", value="Known venue")
        report = resolve_observations(
            [make_collection("official", "official", state="returned")],
            [official, secondary],
            identity_registry=verified_registry(
                "local-event", [("official", "event-1"), ("secondary", "event-1")]
            ),
        )
        result = get_field(report, "event.title")
        self.assertEqual(result["status"], RESOLVED)
        self.assertEqual(result["value"], "Known venue")
        self.assertEqual(result["reliability"], NON_OFFICIAL)
        self.assertIn("EXPLICIT_NULL", result["reasons"])

    def test_unreadable_official_observation_blocks_verified_absence(self):
        observation = make_observation(
            "official", "official", value=None, value_state="unreadable")
        report = resolve_observations(
            [make_collection("official", "official", state="not_provided")],
            [observation])
        result = get_field(report, "event.title")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertEqual(result["official_coverage"], "mixed")
        self.assertIn("COLLECTION_COVERAGE_INCONSISTENT", result["reasons"])
        self.assertNotIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_unreadable_values_are_not_selected(self):
        observation = make_observation("secondary", value=None, value_state="unreadable")
        result = get_field(resolve_observations([], [observation]), "event.title")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertIsNone(result["value"])

    def test_observation_without_evidence_is_not_selected(self):
        observation = make_observation("secondary", value="Unsupported claim")
        observation["evidence"] = None
        result = get_field(resolve_observations([], [observation]), "event.title")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertIsNone(result["value"])
        self.assertIn("EVIDENCE_MISSING", result["reasons"])
        self.assertNotIn("FIELD_NOT_PROVIDED", result["reasons"])

    def test_discipline_is_never_inferred_from_secondary_organization(self):
        self.assertEqual(qualify_discipline(
            None, entity_type="fight", source_kind="secondary",
            organization_code="UFC")["discipline"], "UNKNOWN")
        self.assertEqual(qualify_discipline(
            None, entity_type="fight", source_kind="official",
            organization_code="UFC")["discipline"], "MMA")
        self.assertEqual(qualify_discipline(
            "KICKBOXING", entity_type="fight", source_kind="official",
            organization_code="UFC")["discipline"], "NON_MMA")

    def test_unknown_official_discipline_uses_known_mma_organization_rule(self):
        string_value = qualify_discipline(
            "UNKNOWN", entity_type="fight", source_kind="official",
            organization_code="UFC")
        object_value = qualify_discipline(
            {"discipline": None}, entity_type="fight", source_kind="official",
            organization_code="PFL")
        secondary_value = qualify_discipline(
            "UNKNOWN", entity_type="fight", source_kind="secondary",
            organization_code="UFC")
        self.assertEqual(string_value["discipline"], "MMA")
        self.assertEqual(object_value["discipline"], "MMA")
        self.assertEqual(secondary_value["discipline"], "UNKNOWN")

    def test_official_non_mma_contradiction_is_scoped_to_the_four_known_organizations(self):
        contradiction = qualify_discipline(
            "KICKBOXING", entity_type="fight", source_kind="official",
            organization_code="UFC")
        self.assertEqual(contradiction["discipline"], "NON_MMA")
        self.assertEqual(contradiction["reason"], "OFFICIAL_NON_MMA_CONTRADICTION")
        other_org = qualify_discipline(
            "KICKBOXING", entity_type="fight", source_kind="official",
            organization_code="OTHER")
        self.assertIsNone(other_org["reason"])

    def test_ufcalendar_effective_sport_origin_uncertainty_is_preserved(self):
        result = qualify_discipline({
            "discipline": "MMA",
            "origin": "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED",
        }, entity_type="fight", source_kind="secondary")
        self.assertEqual(result["discipline"], "MMA")
        self.assertEqual(result["origin"], "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED")
        self.assertEqual(result["reason"], "DISCIPLINE_ORIGIN_UNDETERMINED")

    def test_selected_provenance_preserves_source_record_and_evidence(self):
        observation = make_observation(
            "secondary", source_record_id="provider-record-42",
            value="Traceable value")
        result = get_field(resolve_observations([], [observation]), "event.title")
        selected = result["selected_observations"][0]
        self.assertEqual(selected["source_record_id"], "provider-record-42")
        self.assertEqual(selected["source_id"], "secondary")
        self.assertEqual(selected["raw_value"], "Traceable value")
        self.assertEqual(selected["evidence"]["url"],
                         "https://example.invalid/secondary")

    def test_synthetic_identity_proof_is_rejected_outside_explicit_test_mode(self):
        registry = verified_registry("local-event", [("alpha", "event-1")])
        observation = make_observation("alpha", local_id="local-event")
        report = _resolve_observations([], [observation], identity_registry=registry)
        self.assertIsNone(report["fields"][0]["local_entity_id"])
        self.assertTrue(report["fields"][0]["entity_key"].startswith("external:"))

    def test_event_discipline_is_applied_and_explicit_non_mma_is_not_visible(self):
        observations = [
            make_observation("secondary", field="event.title", value="Kickboxing Night"),
            make_observation("secondary", field="event.date", value="2027-05-01"),
            make_observation("secondary", field="event.sport", value="KICKBOXING"),
        ]
        report = resolve_observations([], observations)
        self.assertEqual(get_field(report, "event.sport")["discipline_qualification"]["discipline"],
                         "NON_MMA")
        self.assertFalse(report["event_visibility"][0]["visible"])
        self.assertEqual(report["event_visibility"][0]["reason"], "EXPLICIT_NON_MMA")

    def test_mixed_event_remains_visible_while_each_fight_is_qualified(self):
        observations = [
            make_observation("secondary", entity_type="event", external_id="event-1",
                             field="event.title", value="Mixed Rules Night"),
            make_observation("secondary", entity_type="event", external_id="event-1",
                             field="event.date", value="2027-05-01"),
            make_observation("secondary", entity_type="event", external_id="event-1",
                             field="event.sport", value="MIXED"),
            make_observation("secondary", entity_type="fight", external_id="fight-1",
                             field="fight.discipline", value="KICKBOXING"),
        ]
        report = resolve_observations([], observations)
        self.assertTrue(report["event_visibility"][0]["visible"])
        self.assertEqual(report["event_visibility"][0]["discipline"], "MIXED")
        self.assertEqual(
            get_field(report, "fight.discipline")["discipline_qualification"]["discipline"],
            "NON_MMA",
        )

    def test_source_local_observations_without_external_ids_are_retained_separately(self):
        observations = [
            make_observation("secondary", external_id=None, local_id="local-a",
                             field="event.title", value="Local record A"),
            make_observation("secondary", external_id=None, local_id="local-a",
                             field="event.date", value="2027-05-01"),
            make_observation("other", external_id=None, local_id="local-a",
                             field="event.title", value="Other source record"),
        ]
        report = resolve_observations([], observations)
        self.assertEqual(len(report["fields"]), 3)
        source_keys = {item["entity_key"] for item in report["fields"]}
        self.assertEqual(len(source_keys), 2)
        self.assertTrue(all(item["entity_key"].startswith("source-local:") for item in report["fields"]))

    def test_output_is_deterministic_and_input_is_not_mutated(self):
        observations = [make_observation("secondary")]
        original = copy.deepcopy(observations)
        first = resolve_observations([], observations)
        second = resolve_observations([], observations)
        self.assertEqual(first, second)
        self.assertEqual(observations, original)
        self.assertFalse(first["side_effects"])
        self.assertEqual(first["mode"], "simulation_only")

    def test_official_coverage_requires_explicit_organization_and_requested_field(self):
        for missing_scope_field in ("organizations", "fields_requested"):
            collection = make_collection(
                "official", "official", state="not_provided", field="event.venue")
            collection["scope"].pop(missing_scope_field)
            result = get_field(resolve_observations(
                [collection, make_collection("secondary", field="event.venue")],
                [make_observation("secondary", field="event.venue", value="Arena")],
            ), "event.venue")
            self.assertEqual(result["official_coverage"], "incomplete")
            self.assertNotIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_official_collection_kind_must_match_trusted_source_registry(self):
        collection = make_collection(
            "official", "official", state="not_provided", field="event.venue")
        report = _resolve_observations(
            [collection], [make_observation("secondary", field="event.venue")],
            source_registry={
                "official": {"kind": "secondary", "organizations": ["UFC"],
                             "fields": ["event.venue"]},
                "secondary": {"kind": "secondary", "organizations": ["UFC"],
                              "fields": ["event.venue"]},
            },
            eligible_sources={"event.venue": {"ufc": {"secondary"}}},
            allow_synthetic_evidence=True,
        )
        result = get_field(report, "event.venue")
        self.assertEqual(result["official_coverage"], "incomplete")
        self.assertNotIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_official_coverage_cannot_use_registry_union_as_an_org_field_pair(self):
        collection = make_collection(
            "official", "official", state="not_provided", field="event.date")
        collection["scope"]["organizations"] = ["UFC", "PFL"]
        report = _resolve_observations(
            [collection], [make_observation(
                "secondary", field="event.date", organization_scope="UFC",
                value="2027-05-01",
            )],
            source_registry={
                "official": {
                    "kind": "official", "organizations": ["UFC", "PFL"],
                    "fields": ["event.date"],
                },
                "secondary": {
                    "kind": "secondary", "organizations": ["UFC"],
                    "fields": ["event.date"],
                },
            },
            eligible_sources={
                "event.date": {"ufc": {"secondary"}, "pfl": {"official"}},
            },
            allow_synthetic_evidence=True,
        )
        result = get_field(report, "event.date")
        self.assertEqual(result["value"], "2027-05-01")
        self.assertEqual(result["official_coverage"], "incomplete")
        self.assertNotIn("OFFICIAL_ABSENCE_VERIFIED", result["reasons"])

    def test_source_eligibility_is_scoped_to_organization_and_field(self):
        observation = make_observation("source-a", kind="official", field="event.date")
        report = _resolve_observations(
            [], [observation],
            source_registry={
                "source-a": {"kind": "official", "organizations": ["UFC"],
                             "fields": ["event.title"]},
            },
            eligible_sources={
                "event.date": {"pfl": {"source-a"}},
            },
        )
        result = get_field(report, "event.date")
        self.assertEqual(result["status"], NOT_ELIGIBLE)
        self.assertIn("SOURCE_NOT_ELIGIBLE", result["reasons"])

    def test_conflicting_official_discipline_is_not_inferred_as_mma(self):
        observations = [
            make_observation(
                "official", "official", field="fight.discipline", entity_type="fight",
                external_id="fight-77", value="MMA"),
            make_observation(
                "official", "official", field="fight.discipline", entity_type="fight",
                external_id="fight-77", value="KICKBOXING",
                observation_id="official-conflicting-discipline"),
        ]
        report = resolve_observations(
            [make_collection("official", "official", entity_type="fight",
                             field="fight.discipline")],
            observations,
        )
        result = get_field(report, "fight.discipline")
        self.assertEqual(result["status"], CONFLICT)
        self.assertEqual(result["selected_observation_ids"], [])
        self.assertEqual(result["selected_observations"], [])
        self.assertEqual(result["discipline_qualification"]["discipline"], "UNKNOWN")
        self.assertEqual(
            result["discipline_qualification"]["reason"], "DISCIPLINE_UNKNOWN"
        )

    def test_redirect_cycle_blocks_resolution_of_affected_external_identity(self):
        field_observation = make_observation(
            "secondary", entity_type="fighter", external_id="fighter-A",
            local_id=None, field="fighter.name", value="Fighter A")
        redirects = []
        for source_external, target_external in (
            ("fighter-A", "fighter-B"), ("fighter-B", "fighter-A")
        ):
            item = make_observation(
                "secondary", entity_type="fighter", external_id=source_external,
                local_id=None, field="fighter.identity_redirect",
                value={"source_external_id": source_external,
                       "target_external_id": target_external},
            )
            item["observation_kind"] = "entity_relation"
            item["observation_id"] = "redirect-" + source_external
            redirects.append(item)
        report = resolve_observations([], [field_observation, *redirects])
        result = get_field(report, "fighter.name")
        self.assertEqual(result["status"], AMBIGUOUS)
        self.assertIn("EXTERNAL_ID_REDIRECT_CYCLE", result["reasons"])
        self.assertIsNone(result["value"])

    def test_redirect_chain_into_cycle_blocks_its_ancestor_identity(self):
        field_observation = make_observation(
            "secondary", entity_type="fighter", external_id="fighter-A",
            local_id=None, field="fighter.name", value="Fighter A")
        redirects = []
        for source_external, target_external in (
            ("fighter-A", "fighter-B"),
            ("fighter-B", "fighter-C"),
            ("fighter-C", "fighter-B"),
        ):
            item = make_observation(
                "secondary", entity_type="fighter", external_id=source_external,
                local_id=None, field="fighter.identity_redirect",
                value={"source_external_id": source_external,
                       "target_external_id": target_external},
            )
            item["observation_kind"] = "entity_relation"
            item["observation_id"] = "redirect-" + source_external
            redirects.append(item)
        report = resolve_observations([], [field_observation, *redirects])
        result = get_field(report, "fighter.name")
        self.assertEqual(result["status"], AMBIGUOUS)
        self.assertIn("EXTERNAL_ID_REDIRECT_CYCLE", result["reasons"])
        ancestor_relation = next(
            item for item in report["relations"]
            if item["observation_id"] == "redirect-fighter-A"
        )
        self.assertEqual(ancestor_relation["reason"], "EXTERNAL_ID_REDIRECT_CYCLE")

    def test_same_observation_id_without_other_identity_is_source_scoped(self):
        observations = [
            make_observation(
                source, external_id=None, local_id=None, source_record_id=None,
                observation_id="duplicate-observation-id",
                field="event.title", value="Same title",
            )
            for source in ("source-a", "source-b")
        ]
        report = resolve_observations([], observations)
        self.assertEqual(len(report["fields"]), 2)
        self.assertEqual(len({item["entity_key"] for item in report["fields"]}), 2)
        self.assertIn(
            "DUPLICATE_OBSERVATION_ID",
            {item["reason"] for item in report["input_issues"]},
        )

    def test_malformed_nested_inputs_are_reported_and_do_not_abort_resolution(self):
        observation = make_observation("secondary")
        observation["value"] = "not-an-object"
        malformed_collection = make_collection("official", "official")
        malformed_collection["scope"] = "not-an-object"
        malformed_collection["field_coverage"] = "not-an-object"
        malformed_identity = {
            "entity_type": "event", "local_entity_id": "local",
            "status": "verified", "basis": "stable_external_id_mapping",
            "evidence": "not-an-object", "external_ids": ["not-an-object"],
        }
        report = _resolve_observations(
            [malformed_collection, None],
            [observation, "not-an-observation"],
            source_relationships=[{"source_ids": "not-a-list"}],
            identity_registry=[malformed_identity],
        )
        self.assertGreaterEqual(len(report["input_issues"]), 5)
        self.assertEqual(report["summary"]["input_issue_count"], len(report["input_issues"]))
        self.assertEqual(report["summary"]["observation_count"], 1)

    def test_determinism_is_preserved_when_observation_order_is_permuted(self):
        observations = [
            make_observation("source-b", value="Shared value"),
            make_observation("source-a", value="Shared value"),
        ]
        first = resolve_observations([], observations)
        second = resolve_observations([], list(reversed(observations)))
        self.assertEqual(first, second)

    def test_independence_proof_does_not_require_unknown_observed_at(self):
        observations = [
            make_observation("alpha", entity_type="fight", external_id="fight-88",
                             field="fight.status", value="scheduled"),
            make_observation("beta", entity_type="fight", external_id="fight-88",
                             field="fight.status", value="scheduled"),
        ]
        relationship = [{
            "source_ids": ["alpha", "beta"], "relationship": "independent",
            "field_path": "fight.status", "basis": "Documented independent feeds",
            "evidence": {"kind": "synthetic_fixture", "reference": "fixture:independent"},
        }]
        report = resolve_observations(
            [], observations, source_relationships=relationship,
            identity_registry=verified_registry(
                "fight-88-local", [("alpha", "fight-88"), ("beta", "fight-88")],
                entity_type="fight",
            ),
        )
        self.assertEqual(get_field(report, "fight.status")["reliability"], CONFIRMED)

    def test_existing_contract_fixture_01_matches_field_priority_expectation(self):
        fixture = json.loads((FIXTURES / "01_multisource_field_priority.json").read_text())
        registry = verified_registry("local-event-100", [
            ("ufc_official", "event-100"), ("secondary_calendar", "event-100")
        ])
        report = resolve_observations(
            fixture["collections"], fixture["observations"],
            identity_registry=registry,
        )
        expected = fixture["expected_resolution"]
        self.assertEqual(get_field(report, "event.title")["value"],
                         expected["event.title"]["value"])
        self.assertEqual(get_field(report, "event.date")["value"],
                         expected["event.date"]["value"])
        self.assertEqual(get_field(report, "event.venue")["value"],
                         expected["event.venue"]["value"])
        self.assertTrue(report["event_visibility"][0]["visible"])

    def test_existing_contract_fixture_02_only_proves_the_alpha_beta_pair(self):
        fixture = json.loads((FIXTURES / "02_source_independence.json").read_text())
        registry = verified_registry("local-fight-200", [
            ("secondary_alpha", "fight-200"), ("secondary_beta", "fight-200"),
            ("secondary_gamma", "fight-200"), ("secondary_delta", "fight-200"),
        ], entity_type="fight")
        report = resolve_observations(
            fixture["collections"], fixture["observations"],
            source_relationships=fixture["source_relationships"],
            identity_registry=registry,
        )
        weight = get_field(report, "fight.weight_class")
        status = get_field(report, "fight.status")
        self.assertEqual(weight["reliability"], CONFIRMED)
        self.assertEqual(status["reliability"], NON_OFFICIAL)

    def test_existing_contract_fixture_11_keeps_ambiguous_records_out_of_resolution(self):
        fixture = json.loads((FIXTURES / "11_missing_external_id_ambiguous_local_match.json").read_text())
        report = resolve_observations(fixture["collections"], fixture["observations"])
        self.assertEqual(len(report["fields"]), 2)
        self.assertNotEqual(report["fields"][0]["entity_key"], report["fields"][1]["entity_key"])
        self.assertEqual(len(report["event_visibility"]), 2)
        self.assertTrue(all(not item["visible"] for item in report["event_visibility"]))
        self.assertEqual(len(report["identity_candidates"]), 2)
        self.assertTrue(all(item["status"] == "AMBIGUOUS" for item in report["identity_candidates"]))


if __name__ == "__main__":
    unittest.main()

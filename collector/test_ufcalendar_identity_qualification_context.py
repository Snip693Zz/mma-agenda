"""Offline contract tests for the UFCalendar identity-qualification context reader."""
import unittest
from types import SimpleNamespace

from collector.registry_supabase_reader import RegistryReadError
from sources.common.registry import SourceDefinition, SourceRegistry
from sources.ufcalendar.identity_qualification import qualify_identity_candidates
from collector.ufcalendar_identity_qualification_context import (
    QUALIFICATION_CONTEXT_RPC,
    UFCalendarIdentityQualificationContextReader,
)

COLLECTION_ID = "71000000-0000-0000-0000-000000000001"
CANONICAL_ID = "71000000-0000-0000-0000-000000000010"
CANDIDATE_CANONICAL_ID = "71000000-0000-0000-0000-000000000011"
CANDIDATE_ID = "71000000-0000-0000-0000-000000000020"

SOURCE_REGISTRY = SourceRegistry([
    SourceDefinition("ufcalendar_rest", "secondary", {
        "UFC": ("event.title", "event.date", "fight.opponents"),
        "PFL": ("event.title", "event.date", "fight.opponents"),
    }),
    SourceDefinition("ufc_official", "official", {
        "UFC": ("event.title", "event.date", "fight.opponents"),
    }),
    SourceDefinition("pfl_official", "official", {
        "PFL": ("event.title", "event.date", "fight.opponents"),
    }),
    SourceDefinition("ares_official", "official", {
        "ARES": ("event.title", "event.date"),
    }),
])


def candidate(**overrides):
    row = {
        "decision_id": CANDIDATE_ID,
        "source_id": "ufcalendar_rest",
        "entity_type": "event",
        "external_id": "3554",
        "organization_scope": "ufc",
        "canonical_entity_id": CANDIDATE_CANONICAL_ID,
        "status": "candidate",
        "basis": "provider_stable_identifier_candidate",
        "evidence": {"kind": "source_record_observation", "reference": "fixture:ufcalendar:3554", "observation_ids": ["obs-event-title"]},
        "decided_at": "2027-01-02T00:00:00Z",
    }
    row.update(overrides)
    return row


def official_link(**overrides):
    row = {
        "decision_id": "71000000-0000-0000-0000-000000000030",
        "source_id": "ufc_official",
        "entity_type": "event",
        "external_id": "ufc-event-3554",
        "organization_scope": "ufc",
        "canonical_entity_id": CANONICAL_ID,
        "status": "verified",
        "basis": "stable_external_id_mapping",
        "evidence": {"kind": "provider_attribution", "reference": "fixture:ufc:3554"},
    }
    row.update(overrides)
    return row


def context(**overrides):
    payload = {
        "context_version": 1,
        "context_complete": True,
        "truncated": False,
        "collection": {
            "collection_id": COLLECTION_ID,
            "source_id": "ufcalendar_rest",
            "source_kind": "secondary",
            "scope": {"organizations": ["UFC"]},
        },
        "observations": [{
            "observation_id": "obs-event-title",
            "collection_id": COLLECTION_ID,
            "source_id": "ufcalendar_rest",
            "entity_type": "event",
            "field_path": "event.title",
        }],
        "candidate_identity_links": [candidate()],
        "verified_official_links": [official_link()],
        "canonical_entities": [{"id": CANONICAL_ID, "entity_type": "event"}],
        "source_lineages": [{
            "lineage_decision_id": "71000000-0000-0000-0000-000000000040",
            "source_a_id": "ufc_official",
            "source_b_id": "ufcalendar_rest",
            "relationship": "independent",
            "field_path": "event.identity",
            "basis": "direct comparison",
            "evidence": {"kind": "direct_source_comparison", "reference": "fixture:identity"},
        }],
    }
    payload.update(overrides)
    return payload


class FakeRpcCall:
    def __init__(self, payload, error=None):
        self.payload = payload
        self.error = error

    def execute(self):
        if self.error:
            raise self.error
        return SimpleNamespace(data=self.payload)


class FakeRpcClient:
    def __init__(self, payload=None, error=None):
        self.payload = payload if payload is not None else context()
        self.error = error
        self.calls = []

    def rpc(self, name, params):
        self.calls.append((name, params))
        return FakeRpcCall(self.payload, self.error)


class QualificationContextReaderTests(unittest.TestCase):
    def make_reader(self, payload=None, error=None, registry=None):
        client = FakeRpcClient(payload, error)
        reader = UFCalendarIdentityQualificationContextReader(
            client, source_registry=SOURCE_REGISTRY if registry is None else registry
        )
        return reader, client

    def test_reads_one_complete_context_and_uses_trusted_official_allowlist(self):
        reader, client = self.make_reader()
        result = reader.read_qualification_context(COLLECTION_ID)

        self.assertEqual(len(client.calls), 1)
        name, params = client.calls[0]
        self.assertEqual(name, QUALIFICATION_CONTEXT_RPC)
        self.assertEqual(params["p_filter"]["collection_id"], COLLECTION_ID)
        self.assertEqual(params["p_filter"]["official_source_ids"], ["pfl_official", "ufc_official"])
        self.assertEqual(result["official_source_ids"], ["ufc_official"])
        self.assertEqual(result["candidates"], [candidate()])
        self.assertEqual(result["verified_official_links"], [official_link()])
        self.assertEqual(result["canonical_entities"], [{"id": CANONICAL_ID, "entity_type": "event"}])
        self.assertEqual(result["source_lineages"][0]["field_path"], "event.identity")
        self.assertEqual(result["context_metadata"]["observation_count"], 1)

    def test_empty_candidate_list_is_a_valid_complete_context(self):
        reader, _ = self.make_reader(context(candidate_identity_links=[]))
        result = reader.read_qualification_context(COLLECTION_ID)
        self.assertEqual(result["candidates"], [])

    def test_reader_output_can_be_passed_directly_to_identity_qualifier(self):
        reader, _ = self.make_reader()
        inputs = reader.read_qualification_context(COLLECTION_ID)
        proof = {
            "candidate_decision_id": CANDIDATE_ID,
            "basis": "stable_external_id_mapping",
            "canonical_entity_id": CANONICAL_ID,
            "canonical_entity_type": "event",
            "matched_source_id": "ufc_official",
            "matched_external_id": "ufc-event-3554",
            "matched_organization_scope": "ufc",
            "candidate_external_id": "3554",
            "candidate_organization_scope": "ufc",
            "evidence": {
                "kind": "direct_source_comparison",
                "reference": "fixture:direct-comparison",
                "observed_at": "2027-01-02T00:01:00Z",
            },
        }
        result = qualify_identity_candidates(
            inputs["candidates"],
            [proof],
            canonical_entities=inputs["canonical_entities"],
            verified_official_links=inputs["verified_official_links"],
            source_lineages=inputs["source_lineages"],
            official_source_ids=inputs["official_source_ids"],
            request_id="71000000-0000-0000-0000-000000000099",
            decided_at="2027-01-02T00:02:00Z",
        )
        self.assertEqual(len(result["identity_links"]), 1)
        self.assertEqual(result["identity_links"][0]["status"], "verified")
        self.assertEqual(result["identity_links"][0]["supersedes_decision_id"], CANDIDATE_ID)

    def test_rejects_missing_or_incomplete_context_contract(self):
        cases = [
            {},
            context(context_version=2),
            context(context_complete=False),
            context(truncated=True),
            context(source_lineages=None),
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                reader, _ = self.make_reader(payload)
                with self.assertRaises(RegistryReadError):
                    reader.read_qualification_context(COLLECTION_ID)

    def test_rejects_wrong_collection_or_non_ufcalendar_collection(self):
        cases = [
            context(collection={**context()["collection"], "collection_id": "71000000-0000-0000-0000-000000000099"}),
            context(collection={**context()["collection"], "source_id": "ufc_official"}),
            context(collection={**context()["collection"], "source_kind": "official"}),
            context(collection={**context()["collection"], "scope": {"organizations": ["ARES"]}}),
        ]
        for payload in cases:
            with self.subTest(payload=payload):
                reader, _ = self.make_reader(payload)
                with self.assertRaises(RegistryReadError):
                    reader.read_qualification_context(COLLECTION_ID)

    def test_rejects_observations_from_another_collection_or_duplicate_ids(self):
        for observations in (
            [{"observation_id": "obs-event-title", "collection_id": "other", "source_id": "ufcalendar_rest"}],
            [context()["observations"][0], context()["observations"][0]],
        ):
            reader, _ = self.make_reader(context(observations=observations))
            with self.assertRaises(RegistryReadError):
                reader.read_qualification_context(COLLECTION_ID)

    def test_rejects_candidate_without_collection_evidence_or_wrong_source(self):
        cases = [
            candidate(source_id="ufc_official"),
            candidate(status="verified"),
            candidate(organization_scope="pfl"),
            candidate(evidence={"kind": "source_record_observation", "observation_ids": ["not-in-this-collection"]}),
            candidate(evidence={"kind": "source_record_observation", "observation_ids": []}),
            candidate(decision_id="not-a-uuid"),
        ]
        for item in cases:
            reader, _ = self.make_reader(context(candidate_identity_links=[item]))
            with self.assertRaises(RegistryReadError):
                reader.read_qualification_context(COLLECTION_ID)

    def test_rejects_non_verified_or_non_official_links(self):
        cases = [
            official_link(status="candidate"),
            official_link(source_id="ufcalendar_rest"),
            official_link(source_id="ares_official"),
            official_link(canonical_entity_id="not-a-uuid"),
        ]
        for item in cases:
            reader, _ = self.make_reader(context(verified_official_links=[item]))
            with self.assertRaises(RegistryReadError):
                reader.read_qualification_context(COLLECTION_ID)

    def test_rejects_missing_or_mismatched_canonical_entity(self):
        cases = [
            [],
            [{"id": CANONICAL_ID, "entity_type": "fight"}],
            [{"id": "not-a-uuid", "entity_type": "event"}],
        ]
        for entities in cases:
            reader, _ = self.make_reader(context(canonical_entities=entities))
            with self.assertRaises(RegistryReadError):
                reader.read_qualification_context(COLLECTION_ID)

    def test_rejects_lineage_for_wrong_source_pair_or_duplicate_scope(self):
        base = context()["source_lineages"][0]
        cases = [
            {**base, "source_a_id": "ares_official", "source_b_id": "ufc_official"},
            {**base, "source_a_id": "ufcalendar_rest", "source_b_id": "ufc_official"},
            {**base, "field_path": None},
        ]
        for lineage in cases:
            reader, _ = self.make_reader(context(source_lineages=[lineage]))
            with self.assertRaises(RegistryReadError):
                reader.read_qualification_context(COLLECTION_ID)
        reader, _ = self.make_reader(context(source_lineages=[base, dict(base)]))
        with self.assertRaises(RegistryReadError):
            reader.read_qualification_context(COLLECTION_ID)

    def test_rejects_untrusted_or_missing_source_registry(self):
        registries = [
            None,
            {},
            SourceRegistry([
                SourceDefinition("ufc_official", "official", {
                    "UFC": ("event.title", "event.date"),
                }),
            ]),
            SourceRegistry([
                SourceDefinition("ufcalendar_rest", "official", {
                    "UFC": ("event.title", "event.date"),
                }),
            ]),
            SourceRegistry([
                SourceDefinition(
                    "ufcalendar_rest",
                    "secondary",
                    {"UFC": ("event.title", "event.date")},
                    field_kinds={"UFC": {"event.title": "official"}},
                ),
                SourceDefinition("ufc_official", "official", {
                    "UFC": ("event.title", "event.date"),
                }),
            ]),
            SourceRegistry([
                SourceDefinition("ufcalendar_rest", "secondary", {
                    "ARES": ("event.title", "event.date"),
                }),
                SourceDefinition("ares_official", "official", {
                    "ARES": ("event.title", "event.date"),
                }),
            ]),
            SourceRegistry([
                SourceDefinition("ufcalendar_rest", "secondary", {
                    "UFC": ("event.title", "event.date"),
                }),
            ]),
        ]
        for registry in registries:
            with self.subTest(registry=registry):
                client = FakeRpcClient()
                with self.assertRaises(ValueError):
                    UFCalendarIdentityQualificationContextReader(client, source_registry=registry)

    def test_mixed_field_authority_is_not_promoted_to_official_source(self):
        registry = SourceRegistry([
            SourceDefinition("ufcalendar_rest", "secondary", {
                "UFC": ("event.title", "event.date"),
                "PFL": ("event.title", "event.date"),
            }),
            SourceDefinition("ufc_official", "official", {
                "UFC": ("event.title", "event.date"),
            }),
            SourceDefinition(
                "mixed_provider",
                "secondary",
                {"UFC": ("event.title", "event.date")},
                field_kinds={"UFC": {"event.title": "official"}},
            ),
            SourceDefinition("pfl_official", "official", {
                "PFL": ("event.title", "event.date"),
            }),
        ])
        reader, client = self.make_reader(registry=registry)
        reader.read_qualification_context(COLLECTION_ID)
        self.assertEqual(
            client.calls[0][1]["p_filter"]["official_source_ids"],
            ["pfl_official", "ufc_official"],
        )

    def test_rejects_collection_scope_not_declared_for_ufcalendar(self):
        registry = SourceRegistry([
            SourceDefinition("ufcalendar_rest", "secondary", {
                "UFC": ("event.title", "event.date"),
            }),
            SourceDefinition("ufc_official", "official", {
                "UFC": ("event.title", "event.date"),
            }),
        ])
        reader, _ = self.make_reader(
            context(collection={**context()["collection"], "scope": {"organizations": ["UFC", "PFL"]}}),
            registry=registry,
        )
        with self.assertRaises(RegistryReadError):
            reader.read_qualification_context(COLLECTION_ID)

    def test_masks_rpc_exception_details(self):
        reader, _ = self.make_reader(error=RuntimeError("sensitive request header"))
        with self.assertRaisesRegex(RegistryReadError, "Échec de lecture") as raised:
            reader.read_qualification_context(COLLECTION_ID)
        self.assertNotIn("sensitive", str(raised.exception))

    def test_invalid_collection_id_fails_before_rpc(self):
        reader, client = self.make_reader()
        with self.assertRaises(RegistryReadError):
            reader.read_qualification_context("invalid")
        self.assertEqual(client.calls, [])


if __name__ == "__main__":
    unittest.main()

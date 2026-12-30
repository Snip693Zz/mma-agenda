"""Offline tests for the UFCalendar persistence/resolver boundary."""
import unittest
import uuid
from collector.multisource_resolver import resolve_observations
from sources.ufcalendar.persistence import build_identity_records,build_identity_rpc_batch,build_resolution_records,build_source_batch,normalize_resolver_observations,resolver_context_from_registry,resolver_inputs_from_registry,resolver_policy
COLLECTION_ID="40000000-0000-0000-0000-000000000001"
CANONICAL_ID="40000000-0000-0000-0000-000000000002"
def collection():
    return {"collection_id":COLLECTION_ID,"source_id":"ufcalendar_rest","source_kind":"secondary","contract_version":"1.0-draft","connector_version":"ufcalendar-rest","started_at":"2026-12-28T10:00:00Z","finished_at":"2026-12-28T10:00:01Z","status":"success","coverage":"partial","scope":{"organizations":["UFC"],"entity_types":["event","fighter"]},"field_coverage":{"event":{"event.date":{"state":"returned"}}},"coverage_note":"fixture","counters":{"observations":2},"pagination":{"pages_read":{"events":1}},"errors":[],"warnings":[]}
def observation(observation_id="obs-event-date",kind="field_value"):
    relation=kind=="entity_relation"
    return {"observation_id":observation_id,"observation_kind":kind,"source_record_id":"change:2422" if relation else "event:3554","collection_id":COLLECTION_ID,"contract_version":"1.0-draft","source_id":"ufcalendar_rest","source_kind":"secondary","entity_type":"fighter" if relation else "event","external_id":"314521" if relation else "3554","local_entity_id":None,"organization_scope":"UFC","organization_code":"UFC","parent_external_ids":{"event":"3554"} if relation else {},"field_path":"fighter.identity_redirect" if relation else "event.date","source_field_path":"changes.after.merged_from_id" if relation else "data[].starts_at","value":{"raw":{"merged_from_id":"314521"} if relation else "2027-01-16T03:00:00Z","normalized":{"source_external_id":"314521","target_external_id":"33100"} if relation else "2027-01-15","state":"value"},"observed_at":"2026-12-28T10:00:01Z","source_updated_at":None,"evidence":{"reference":"fixture:obs","locator":"data[].starts_at"}}
class UFCalendarPersistenceContractTests(unittest.TestCase):
    def test_batch_maps_nested_value_and_keeps_relation_observations(self):
        field,relation=observation(),observation("obs-fighter-redirect","entity_relation")
        batch=build_source_batch(collection(),[field,relation]); self.assertEqual(len(batch["observations"]),2)
        field_row,relation_row=batch["observations"]
        self.assertEqual(field_row["raw_value"],field["value"]["raw"]); self.assertEqual(field_row["normalized_value"],field["value"]["normalized"])
        self.assertEqual(field_row["source_id"],"ufcalendar_rest")
        self.assertEqual(field_row["organization_scope"],"ufc")
        self.assertEqual(field_row["value_state"],"value"); self.assertEqual(field_row["extra"]["organization_code"],"UFC")
        self.assertEqual(relation_row["observation_kind"],"entity_relation"); self.assertEqual(relation_row["normalized_value"]["target_external_id"],"33100")
        self.assertNotIn("value",field_row)
    def test_batch_rejects_non_uuid_collection_id(self):
        invalid=collection(); invalid["collection_id"]="ufcalendar-rest-not-a-uuid"
        with self.assertRaisesRegex(ValueError,"UUID"): build_source_batch(invalid,[])
    def test_batch_rejects_duplicate_observation_ids(self):
        with self.assertRaisesRegex(ValueError,"dupliqué"): build_source_batch(collection(),[observation(),observation()])
    def test_batch_rejects_observation_source_metadata_mismatch(self):
        invalid=observation(); invalid["source_kind"]="official"
        with self.assertRaisesRegex(ValueError,"métadonnées source"): build_source_batch(collection(),[invalid])
    def test_resolver_context_uses_verified_identity_and_keeps_global_lineage(self):
        context=resolver_context_from_registry([
            {"source_id":"ufcalendar_rest","entity_type":"fighter","external_id":"33100","organization_scope":"UFC","canonical_entity_id":CANONICAL_ID,"status":"verified","basis":"stable_external_id_mapping","evidence":{"kind":"direct_source_comparison","reference":"fixture:id"}},
            {"source_id":"ufcalendar_rest","entity_type":"fighter","external_id":"314521","organization_scope":"UFC","canonical_entity_id":CANONICAL_ID,"status":"redirected","basis":"provider_redirect","evidence":{"kind":"provider_attribution","reference":"fixture:redirect"}},
        ],[
            {"source_a_id":"secondary_a","source_b_id":"secondary_b","relationship":"independent","field_path":"event.date","basis":"direct_source_comparison","evidence":{"kind":"direct_source_comparison","reference":"fixture:independent"}},
            {"source_a_id":"secondary_a","source_b_id":"secondary_b","relationship":"unknown","field_path":None,"basis":"not_assessed","evidence":{"kind":"review_note","reference":"fixture:unknown"}},
        ])
        self.assertEqual(len(context["identity_registry"]),1); self.assertEqual(context["identity_registry"][0]["local_entity_id"],CANONICAL_ID)
        self.assertEqual(context["identity_registry"][0]["external_ids"][0]["external_id"],"33100"); self.assertEqual(len(context["source_relationships"]),2)
        self.assertIsNone(context["source_relationships"][1].get("field_path"))
    def test_resolver_matches_verified_identity_across_organization_scope_case(self):
        identity_rows=[{"source_id":"ufcalendar_rest","entity_type":"event","external_id":"3554","organization_scope":"ufc","canonical_entity_id":CANONICAL_ID,"status":"verified","basis":"stable_external_id_mapping","evidence":{"kind":"direct_source_comparison","reference":"fixture:identity"}}]
        context=resolver_context_from_registry(identity_rows,[])
        result=resolve_observations([collection()],normalize_resolver_observations([observation()]),identity_registry=context["identity_registry"],eligible_sources=resolver_policy()["eligible_sources"],source_registry=resolver_policy()["source_registry"])
        self.assertEqual(len(result["fields"]),1)
        self.assertEqual(result["fields"][0]["local_entity_id"],CANONICAL_ID)

    def test_sql_rows_are_rehydrated_to_resolver_value_shape(self):
        result=resolver_inputs_from_registry([collection()],[{**observation(),"raw_value":"2027-01-16T03:00:00Z","normalized_value":"2027-01-15","value_state":"value","extra":{"organization_code":"UFC"}}])
        self.assertEqual(result["observations"][0]["value"],{"raw":"2027-01-16T03:00:00Z","normalized":"2027-01-15","state":"value"})
        self.assertEqual(result["observations"][0]["organization_code"],"UFC"); self.assertEqual(result["eligible_sources"]["event.date"]["ufc"],["ufcalendar_rest"])
        self.assertEqual(result["source_registry"]["ufcalendar_rest"]["kind"],"secondary")
    def test_canonical_registry_rows_flow_through_full_resolver_without_identity_inference(self):
        collection_row = collection()
        collection_row["scope"] = {"organizations": ["UFC"], "entity_types": ["event", "fight"]}
        values = [
            ("event", "3554", "event:3554", "event.title", "UFC Fight Night", "UFC Fight Night"),
            ("event", "3554", "event:3554", "event.date", "2027-01-15", "2027-01-15"),
            ("fight", "93823", "fight:93823", "fight.discipline",
             {"discipline": "mma", "origin": "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED"},
             {"discipline": "mma", "origin": "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED"}),
            ("fight", "93823", "fight:93823", "fight.opponents",
             ["Yair Rodriguez", "Steve Garcia"], ["Yair Rodriguez", "Steve Garcia"]),
            ("fight", "93823", "fight:93823", "fight.weight_class", "Featherweight", "Featherweight"),
            ("fight", "93823", "fight:93823", "fight.rounds", 3, 3),
            ("fight", "93823", "fight:93823", "fight.order", 1, 1),
            ("fight", "93823", "fight:93823", "fight.status", "scheduled", "scheduled"),
        ]
        sql_rows = []
        for index, (entity_type, external_id, record_id, field_path, raw, normalized) in enumerate(values):
            sql_rows.append({
                "observation_id": "canonical-observation-%02d" % index,
                "collection_id": COLLECTION_ID,
                "observation_kind": "field_value",
                "source_record_id": record_id,
                "contract_version": "1.0-draft",
                "source_id": "ufcalendar_rest",
                "source_kind": "secondary",
                "entity_type": entity_type,
                "external_id": external_id,
                "organization_scope": "UFC",
                "parent_external_ids": {},
                "local_entity_id": None,
                "field_path": field_path,
                "source_field_path": "fixture:" + field_path,
                "raw_value": raw,
                "normalized_value": normalized,
                "value_state": "value",
                "observed_at": "2026-12-29T23:19:50Z",
                "source_updated_at": None,
                "evidence": {"reference": "fixture:" + field_path, "locator": field_path},
                "extra": {"organization_code": "UFC"},
            })

        inputs = resolver_inputs_from_registry([collection_row], sql_rows)
        result = resolve_observations(
            inputs["collections"],
            inputs["observations"],
            source_relationships=inputs["source_relationships"],
            identity_registry=inputs["identity_registry"],
            eligible_sources=inputs["eligible_sources"],
            source_registry=inputs["source_registry"],
        )

        self.assertEqual(result["input_issues"], [])
        self.assertEqual(result["summary"]["observation_count"], 8)
        self.assertEqual(result["summary"]["field_count"], 8)
        self.assertEqual(result["summary"]["resolved_count"], 8)
        self.assertEqual(result["identity_candidates"], [])
        self.assertEqual(inputs["identity_registry"], [])
        self.assertFalse(result["side_effects"])
        self.assertEqual(
            set(inputs["source_registry"]["ufcalendar_rest"]["fields"]),
            {
                "event.title", "event.date", "event.sport",
                "fight.sport", "fight.fighter_a.name", "fight.fighter_b.name",
                "fight.discipline", "fight.opponents", "fight.weight_class",
                "fight.scheduled_rounds", "fight.rounds", "fight.order",
                "fight.section", "fight.status",
            },
        )

        by_path = {field["field_path"]: field for field in result["fields"]}
        self.assertEqual(set(by_path), {item[3] for item in values})
        self.assertTrue(all(field["status"] == "RESOLVED" for field in by_path.values()))
        self.assertTrue(all(field["local_entity_id"] is None for field in by_path.values()))
        self.assertEqual(
            by_path["fight.opponents"]["value"],
            ["Yair Rodriguez", "Steve Garcia"],
        )
        self.assertEqual(by_path["fight.rounds"]["value"], 3)
        qualification = by_path["fight.discipline"]["discipline_qualification"]
        self.assertEqual(qualification["discipline"], "MMA")
        self.assertEqual(
            qualification["origin"],
            "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED",
        )
        self.assertEqual(
            qualification["reason"],
            "DISCIPLINE_ORIGIN_UNDETERMINED",
        )

    def test_resolution_records_map_reliability_and_keep_provenance(self):
        ids=iter(["40000000-0000-0000-0000-000000000010","40000000-0000-0000-0000-000000000011"])
        result=build_resolution_records({"rule_version":"resolver-rules-test","fields":[
            {"local_entity_id":CANONICAL_ID,"field_path":"event.date","status":"RESOLVED","reliability":"NON-OFFICIAL — TO CONFIRM","value":"2027-01-15","reasons":["SECONDARY_FALLBACK"],"selected_observations":[{"observation_id":"obs-a"}],"alternatives":[{"observation_id":"obs-b"}]},
            {"local_entity_id":None,"field_path":"event.title","status":"RESOLVED","reliability":"OFFICIAL","value":"Example","selected_observations":[{"observation_id":"obs-c"}]},
        ]},decided_at="2026-12-28T10:01:00Z",decision_id_factory=lambda:next(ids))
        self.assertEqual(len(result["decisions"]),1); self.assertEqual(result["decisions"][0]["reliability"],"NON_OFFICIAL_TO_CONFIRM")
        self.assertEqual(result["decisions"][0]["canonical_entity_id"],CANONICAL_ID); self.assertEqual(result["decisions"][0]["rule_version"],"resolver-rules-test")
        self.assertEqual([x["relation"] for x in result["decision_observations"]],["selected","alternative"])
        self.assertEqual(result["skipped"][0]["reason"],"CANONICAL_ID_NOT_VERIFIED")
    def test_request_id_produces_stable_decision_ids_across_retries(self):
        report={"fields":[
            {"local_entity_id":CANONICAL_ID,"field_path":"event.date","status":"UNKNOWN","reasons":["NO_VALUE"]},
            {"local_entity_id":CANONICAL_ID,"field_path":"event.title","status":"UNKNOWN","reasons":["NO_VALUE"]},
        ]}
        first=build_resolution_records(report,decided_at="2026-12-28T10:01:00Z",request_id="50000000-0000-0000-0000-000000000001")
        retry=build_resolution_records(report,decided_at="2026-12-28T10:01:00Z",request_id="50000000-0000-0000-0000-000000000001")
        other=build_resolution_records(report,decided_at="2026-12-28T10:01:00Z",request_id="50000000-0000-0000-0000-000000000002")
        self.assertEqual([x["decision_id"] for x in first["decisions"]],[x["decision_id"] for x in retry["decisions"]])
        self.assertNotEqual([x["decision_id"] for x in first["decisions"]],[x["decision_id"] for x in other["decisions"]])
    def test_request_id_must_be_uuid_and_cannot_mix_with_factory(self):
        report={"fields":[]}
        with self.assertRaisesRegex(ValueError,"UUID"):
            build_resolution_records(report,decided_at="2026-12-28T10:01:00Z",request_id="invalid")
        with self.assertRaisesRegex(ValueError,"ne peuvent pas être combinés"):
            build_resolution_records(report,decided_at="2026-12-28T10:01:00Z",request_id="50000000-0000-0000-0000-000000000001",decision_id_factory=lambda:uuid.uuid4())
    def test_non_resolved_decision_cannot_select_observations(self):
        with self.assertRaisesRegex(ValueError,"non résolue"):
            build_resolution_records({"fields":[{"local_entity_id":CANONICAL_ID,"field_path":"event.date","status":"AMBIGUOUS","selected_observations":[{"observation_id":"obs-a"}]}]},decided_at="2026-12-28T10:01:00Z")

    def test_identity_batch_creates_source_scoped_candidates_without_verifying_local_identity(self):
        observations = [
            {**observation("identity-event-title"), "entity_type": "event",
             "external_id": "3554", "field_path": "event.title",
             "local_entity_id": "unverified-local-claim",
             "evidence": {"reference": "https://api.ufcalendar.com/v1/events/3554"}},
            {**observation("identity-event-date"), "entity_type": "event",
             "external_id": "3554", "field_path": "event.date",
             "evidence": {"reference": "https://api.ufcalendar.com/v1/events/3554"}},
            {**observation("identity-fight"), "entity_type": "fight",
             "external_id": "93823", "field_path": "fight.status",
             "evidence": {"reference": "https://api.ufcalendar.com/v1/fights/93823"}},
        ]
        batch = build_identity_records(
            observations, decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000101",
        )
        self.assertEqual(len(batch["entities"]), 2)
        self.assertEqual(len(batch["identity_links"]), 2)
        self.assertEqual(batch["source_lineages"], [])
        self.assertEqual({row["status"] for row in batch["identity_links"]}, {"candidate"})
        self.assertEqual(
            {row["basis"] for row in batch["identity_links"]},
            {"provider_stable_identifier_candidate"},
        )
        event_link = next(row for row in batch["identity_links"] if row["entity_type"] == "event")
        self.assertEqual(event_link["evidence"]["observation_ids"],
                         ["identity-event-date", "identity-event-title"])
        self.assertEqual(event_link["evidence"]["kind"], "source_record_observation")
        resolver_context = resolver_context_from_registry([event_link], [])
        self.assertEqual(resolver_context["identity_registry"], [])
        self.assertNotIn("local_entity_id", event_link)
        self.assertNotIn("local_entity_id", event_link["evidence"])
        self.assertTrue(all(row["canonical_entity_id"] for row in batch["identity_links"]))

    def test_identity_batch_ids_are_deterministic_and_request_scoped(self):
        item = observation("identity-stable")
        first = build_identity_records(
            [item], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000102",
        )
        retry = build_identity_records(
            [item], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000102",
        )
        other_request = build_identity_records(
            [item], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000103",
        )
        self.assertEqual(first["entities"], retry["entities"])
        self.assertEqual(first["identity_links"], retry["identity_links"])
        self.assertEqual(first["entities"], other_request["entities"])
        self.assertNotEqual(first["identity_links"][0]["decision_id"],
                            other_request["identity_links"][0]["decision_id"])

    def test_identity_batch_keeps_organization_scope_in_the_identity_key(self):
        first = observation("identity-ufc")
        second = {**observation("identity-pfl"), "organization_scope": "PFL"}
        batch = build_identity_records(
            [first, second], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000104",
        )
        self.assertEqual(len(batch["entities"]), 2)
        self.assertEqual({row["organization_scope"] for row in batch["identity_links"]},
                         {"ufc", "pfl"})
        self.assertEqual(len({row["canonical_entity_id"] for row in batch["identity_links"]}), 2)

    def test_identity_batch_does_not_convert_provider_redirects_into_identity_merges(self):
        relation = observation("identity-redirect", "entity_relation")
        batch = build_identity_records(
            [relation], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000105",
        )
        self.assertEqual(batch["entities"], [])
        self.assertEqual(batch["identity_links"], [])
        self.assertEqual(batch["skipped"][0]["reason"],
                         "RELATION_REMAINS_SEPARATE_FROM_IDENTITY")

    def test_identity_batch_skips_missing_ids_and_missing_source_evidence(self):
        no_id = {**observation("identity-no-id"), "external_id": None}
        no_evidence = {**observation("identity-no-evidence"),
                       "evidence": {"locator": "event.id"}}
        batch = build_identity_records(
            [no_id, no_evidence], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000106",
        )
        self.assertEqual(batch["entities"], [])
        self.assertEqual(batch["identity_links"], [])
        self.assertEqual(
            {item["reason"] for item in batch["skipped"]},
            {"STABLE_EXTERNAL_ID_MISSING", "SOURCE_EVIDENCE_REFERENCE_MISSING"},
        )

    def test_identity_batch_does_not_create_a_second_root_for_existing_identity(self):
        item = observation("identity-existing")
        existing = [{
            "source_id": "ufcalendar_rest", "entity_type": "event",
            "external_id": "3554", "organization_scope": "ufc",
            "canonical_entity_id": CANONICAL_ID, "status": "candidate",
        }]
        batch = build_identity_records(
            [item], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000107",
            existing_identity_rows=existing,
        )
        self.assertEqual(batch["entities"], [])
        self.assertEqual(batch["identity_links"], [])
        self.assertEqual(batch["skipped"][0]["reason"], "IDENTITY_KEY_ALREADY_RECORDED")

    def test_identity_batch_rejects_invalid_request_id_and_timestamp(self):
        with self.assertRaisesRegex(ValueError, "UUID"):
            build_identity_records(
                [observation()], decided_at="2026-12-30T10:00:00Z",
                request_id="not-a-uuid",
            )
        with self.assertRaisesRegex(ValueError, "decided_at"):
            build_identity_records(
                [observation()], decided_at="",
                request_id="50000000-0000-0000-0000-000000000108",
            )


    def test_identity_batch_requires_rfc3339_timestamp_with_timezone(self):
        invalid_values = (
            "not-a-date",
            "2026-12-30T10:00:00",
            "2026-02-30T10:00:00Z",
            "2026-12-30 10:00:00Z",
            "2026-12-30T10:00:00+25:00",
            " 2026-12-30T10:00:00Z",
            "2026-12-30T10:00:00Z ",
        )
        for value in invalid_values:
            with self.subTest(decided_at=value):
                with self.assertRaisesRegex(ValueError, "decided_at"):
                    build_identity_records(
                        [observation()], decided_at=value,
                        request_id="50000000-0000-0000-0000-000000000109",
                    )

    def test_identity_batch_accepts_rfc3339_utc_and_offset_timestamps(self):
        for value in ("2026-12-30T10:00:00Z", "2026-12-30T11:00:00.123456+01:00"):
            with self.subTest(decided_at=value):
                batch = build_identity_records(
                    [observation()], decided_at=value,
                    request_id="50000000-0000-0000-0000-000000000110",
                )
                self.assertEqual(batch["identity_links"][0]["decided_at"], value)

    def test_identity_batch_rejects_boolean_external_ids_but_accepts_integer_ids(self):
        observations = [
            {**observation("identity-bool-true"), "external_id": True},
            {**observation("identity-bool-false"), "external_id": False},
            {**observation("identity-int-id"), "external_id": 3554},
        ]
        batch = build_identity_records(
            observations, decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000111",
        )
        self.assertEqual(len(batch["entities"]), 1)
        self.assertEqual(len(batch["identity_links"]), 1)
        self.assertEqual(batch["identity_links"][0]["external_id"], "3554")
        self.assertEqual(
            {item["observation_id"] for item in batch["skipped"]},
            {"identity-bool-true", "identity-bool-false"},
        )
        self.assertEqual(
            {item["reason"] for item in batch["skipped"]},
            {"STABLE_EXTERNAL_ID_MISSING"},
        )

    def _identity_scope_batch(self, observations, number):
        return build_identity_records(
            observations, decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-%012d" % number,
        )

    def test_identity_batch_accepts_ufc_and_pfl_uppercase(self):
        batch = self._identity_scope_batch([
            {**observation("scope-ufc-upper"), "external_id": "3554", "organization_scope": "UFC"},
            {**observation("scope-pfl-upper"), "external_id": "4001", "organization_scope": "PFL"},
        ], 201)
        self.assertEqual(batch["skipped"], [])
        self.assertEqual({row["organization_scope"] for row in batch["identity_links"]}, {"ufc", "pfl"})
        self.assertEqual(len(batch["entities"]), 2)

    def test_identity_batch_accepts_ufc_and_pfl_lowercase_after_normalization(self):
        upper = self._identity_scope_batch([
            {**observation("scope-a"), "external_id": "3554", "organization_scope": "UFC"},
            {**observation("scope-b"), "external_id": "4001", "organization_scope": "PFL"},
        ], 202)
        lower = self._identity_scope_batch([
            {**observation("scope-a"), "external_id": "3554", "organization_scope": "ufc"},
            {**observation("scope-b"), "external_id": "4001", "organization_scope": " pfl "},
        ], 202)
        self.assertEqual(lower["skipped"], [])
        self.assertEqual(lower["entities"], upper["entities"])
        self.assertEqual(lower["identity_links"], upper["identity_links"])

    def test_identity_batch_refuses_bkfc_and_rizin_with_explicit_reason(self):
        batch = self._identity_scope_batch([
            {**observation("scope-bkfc"), "organization_scope": "BKFC"},
            {**observation("scope-rizin"), "organization_scope": "rizin"},
        ], 203)
        self.assertEqual(batch["entities"], [])
        self.assertEqual(batch["identity_links"], [])
        self.assertEqual(
            sorted((item["observation_id"], item["organization_scope"], item["reason"]) for item in batch["skipped"]),
            [("scope-bkfc", "bkfc", "ORGANIZATION_SCOPE_OUT_OF_PILOT"),
             ("scope-rizin", "rizin", "ORGANIZATION_SCOPE_OUT_OF_PILOT")],
        )

    def test_identity_batch_refuses_unknown_organizations(self):
        batch = self._identity_scope_batch([
            {**observation("scope-oktagon"), "organization_scope": "OKTAGON"},
            {**observation("scope-ksw"), "organization_scope": "ksw"},
            {**observation("scope-other"), "organization_scope": "not-an-organization"},
        ], 204)
        self.assertEqual(batch["entities"], [])
        self.assertEqual(batch["identity_links"], [])
        self.assertEqual({item["reason"] for item in batch["skipped"]}, {"ORGANIZATION_SCOPE_UNKNOWN"})
        self.assertEqual(len(batch["skipped"]), 3)

    def test_identity_batch_refuses_missing_scope_for_every_entity_type(self):
        for entity_type in ("organization", "event", "card", "fight", "fighter"):
            for missing in (None, "", "   "):
                with self.subTest(entity_type=entity_type, scope=missing):
                    batch = self._identity_scope_batch([
                        {**observation("scope-missing"), "entity_type": entity_type,
                         "external_id": "9001", "organization_scope": missing},
                    ], 205)
                    self.assertEqual(batch["entities"], [])
                    self.assertEqual(batch["identity_links"], [])
                    self.assertEqual(batch["skipped"], [{
                        "observation_id": "scope-missing",
                        "entity_type": entity_type,
                        "organization_scope": None,
                        "reason": "ORGANIZATION_SCOPE_MISSING",
                    }])
        absent = observation("scope-absent")
        del absent["organization_scope"]
        batch = self._identity_scope_batch([absent], 206)
        self.assertEqual(batch["identity_links"], [])
        self.assertEqual(batch["skipped"][0]["reason"], "ORGANIZATION_SCOPE_MISSING")

    def test_identity_batch_scope_refusal_is_isolated_to_the_refused_observation(self):
        batch = self._identity_scope_batch([
            {**observation("scope-valid"), "external_id": "3554", "organization_scope": "UFC"},
            {**observation("scope-refused"), "external_id": "5001", "organization_scope": "BKFC"},
            {**observation("scope-missing"), "external_id": "5002", "organization_scope": None},
        ], 207)
        self.assertEqual(len(batch["identity_links"]), 1)
        self.assertEqual(batch["identity_links"][0]["external_id"], "3554")
        self.assertEqual(
            sorted(item["reason"] for item in batch["skipped"]),
            ["ORGANIZATION_SCOPE_MISSING", "ORGANIZATION_SCOPE_OUT_OF_PILOT"],
        )

    def test_identity_batch_scope_validation_keeps_candidates_unverified(self):
        batch = self._identity_scope_batch([
            {**observation("scope-ufc"), "external_id": "3554", "organization_scope": "UFC",
             "local_entity_id": CANONICAL_ID},
            {**observation("scope-pfl"), "external_id": "4001", "organization_scope": "pfl"},
        ], 208)
        self.assertEqual(len(batch["identity_links"]), 2)
        self.assertEqual({row["status"] for row in batch["identity_links"]}, {"candidate"})
        self.assertNotIn("verified", {row["status"] for row in batch["identity_links"]})
        self.assertEqual({row["evidence"]["kind"] for row in batch["identity_links"]}, {"source_record_observation"})
        self.assertNotIn(CANONICAL_ID, {row["canonical_entity_id"] for row in batch["identity_links"]})
        context = resolver_context_from_registry(batch["identity_links"], [])
        self.assertEqual(context["identity_registry"], [])


    def test_identity_rpc_batch_maps_candidates_to_exact_sql_envelope(self):
        request_id = "50000000-0000-0000-0000-000000000121"
        candidates = build_identity_records(
            [observation(), observation("obs-fighter-redirect", "entity_relation")],
            decided_at="2026-12-30T10:00:00Z",
            request_id=request_id,
        )
        self.assertEqual(len(candidates["skipped"]), 1)
        batch = build_identity_rpc_batch(candidates, request_id=request_id)
        self.assertEqual(
            set(batch),
            {"request_id", "entities", "identity_links", "source_lineages"},
        )
        self.assertEqual(batch["request_id"], request_id)
        self.assertEqual(len(batch["entities"]), 1)
        self.assertEqual(len(batch["identity_links"]), 1)
        self.assertEqual(batch["identity_links"][0]["status"], "candidate")
        self.assertEqual(batch["source_lineages"], [])
        self.assertNotIn("skipped", batch)

    def test_identity_rpc_batch_rejects_bad_request_and_candidate_shape(self):
        candidates = build_identity_records(
            [observation()], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000122",
        )
        with self.assertRaisesRegex(ValueError, "UUID"):
            build_identity_rpc_batch(candidates, request_id="not-a-uuid")
        with self.assertRaisesRegex(ValueError, "request_id ne correspond"):
            build_identity_rpc_batch(
                candidates, request_id="50000000-0000-0000-0000-000000000124"
            )
        invalid = dict(candidates)
        invalid["unexpected"] = []
        with self.assertRaisesRegex(ValueError, "exactement"):
            build_identity_rpc_batch(invalid, request_id="50000000-0000-0000-0000-000000000122")
        invalid = dict(candidates)
        invalid["skipped"] = None
        with self.assertRaisesRegex(ValueError, "skipped"):
            build_identity_rpc_batch(invalid, request_id="50000000-0000-0000-0000-000000000122")

    def test_identity_rpc_batch_blocks_fighter_ids_until_provider_scope_is_confirmed(self):
        request_id = "50000000-0000-0000-0000-000000000126"
        fighter_observation = {**observation(), "entity_type": "fighter", "external_id": "314521"}
        candidates = build_identity_records(
            [fighter_observation], decided_at="2026-12-30T10:00:00Z",
            request_id=request_id,
        )
        with self.assertRaisesRegex(ValueError, "combattants restent bloquées"):
            build_identity_rpc_batch(candidates, request_id=request_id)

    def test_identity_rpc_batch_rejects_out_of_pilot_source_and_scope(self):
        request_id = "50000000-0000-0000-0000-000000000125"
        candidates = build_identity_records(
            [observation()], decided_at="2026-12-30T10:00:00Z",
            request_id=request_id,
        )
        invalid = {**candidates, "identity_links": [dict(candidates["identity_links"][0])]}
        invalid["identity_links"][0]["organization_scope"] = "bkfc"
        with self.assertRaisesRegex(ValueError, "hors du pilote"):
            build_identity_rpc_batch(invalid, request_id=request_id)
        invalid = {**candidates, "identity_links": [dict(candidates["identity_links"][0])]}
        invalid["identity_links"][0]["source_id"] = "another_source"
        with self.assertRaisesRegex(ValueError, "contrat UFCalendar"):
            build_identity_rpc_batch(invalid, request_id=request_id)

    def test_identity_rpc_batch_rejects_non_candidate_links(self):
        candidates = build_identity_records(
            [observation()], decided_at="2026-12-30T10:00:00Z",
            request_id="50000000-0000-0000-0000-000000000123",
        )
        candidates["identity_links"][0]["status"] = "verified"
        with self.assertRaisesRegex(ValueError, "candidate"):
            build_identity_rpc_batch(candidates, request_id="50000000-0000-0000-0000-000000000123")

if __name__=="__main__": unittest.main()

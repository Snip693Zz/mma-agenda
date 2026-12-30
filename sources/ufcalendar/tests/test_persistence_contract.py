"""Offline tests for the UFCalendar persistence/resolver boundary."""
import unittest
import uuid
from collector.multisource_resolver import resolve_observations
from sources.ufcalendar.persistence import build_resolution_records,build_source_batch,normalize_resolver_observations,resolver_context_from_registry,resolver_inputs_from_registry,resolver_policy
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
if __name__=="__main__": unittest.main()

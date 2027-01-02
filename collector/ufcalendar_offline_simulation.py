"""Read-only offline simulation of the archived UFCalendar registry batch.

The synthetic official/secondary identity pair uses the resolver exact scope key.

No network, database client, RPC, workflow dispatch, or publication is used.
"""
import argparse
import json
from collections import Counter
from pathlib import Path

from sources.ufcalendar.persist_archived_report import (
    _load_pinned_report,
    build_batch_from_report,
)
from sources.ufcalendar.persistence import (
    build_identity_records,
    build_identity_rpc_batch,
    resolver_inputs_from_registry,
    build_resolution_records,
)
from collector.multisource_resolver import resolve_observations


REQUEST_ID = "70000000-0000-0000-0000-000000000001"
OFFICIAL_ENTITY_ID = "70000000-0000-0000-0000-000000000002"


def check_official_precedence():
    """Prove field-level official priority with a controlled synthetic pair."""
    collections = [{
        "collection_id": "70000000-0000-0000-0000-000000000003",
        "source_id": "ufc_official",
        "source_kind": "official",
        "status": "success",
        "coverage": "complete",
        "scope": {
            "organizations": ["UFC"],
            "entity_types": ["event"],
            "fields_requested": ["event.title"],
        },
        "field_coverage": {},
    }, {
        "collection_id": "70000000-0000-0000-0000-000000000004",
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "status": "partial",
        "coverage": "partial",
        "scope": {"organizations": ["UFC"]},
    }]
    observations = [{
        "observation_id": "synthetic-official-title",
        "collection_id": collections[0]["collection_id"],
        "source_id": "ufc_official",
        "source_kind": "official",
        "entity_type": "event",
        "external_id": "official-325",
        "organization_scope": "UFC",
        "field_path": "event.title",
        "value": {"raw": "UFC official title", "normalized": "UFC official title", "state": "value"},
        "evidence": {"url": "https://example.invalid/official", "reference": "synthetic:official:title"},
    }, {
        "observation_id": "synthetic-secondary-title",
        "collection_id": collections[1]["collection_id"],
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "entity_type": "event",
        "external_id": "3554",
        "organization_scope": "UFC",
        "field_path": "event.title",
        "value": {"raw": "Secondary title", "normalized": "Secondary title", "state": "value"},
        "evidence": {"url": "https://example.invalid/secondary", "reference": "synthetic:secondary:title"},
    }]
    identity_registry = [{
        "entity_type": "event",
        "local_entity_id": OFFICIAL_ENTITY_ID,
        "status": "verified",
        "basis": "stable_external_id_mapping",
        "evidence": {"kind": "direct_source_comparison", "reference": "synthetic:identity-proof"},
        "external_ids": [
            {"source_id": "ufc_official", "external_id": "official-325", "organization_scope": "UFC"},
            {"source_id": "ufcalendar_rest", "external_id": "3554", "organization_scope": "UFC"},
        ],
    }]
    source_registry = {
        "ufc_official": {"kind": "official", "organizations": ["UFC"], "fields": ["event.title"]},
        "ufcalendar_rest": {"kind": "secondary", "organizations": ["UFC"], "fields": ["event.title"]},
    }
    eligible_sources = {
        "event.title": {"ufc": ["ufc_official", "ufcalendar_rest"]}
    }
    result = resolve_observations(
        collections,
        observations,
        identity_registry=identity_registry,
        eligible_sources=eligible_sources,
        source_registry=source_registry,
    )
    fields = result["fields"]
    if len(fields) != 1:
        raise AssertionError("Le contrôle synthétique doit produire un seul champ.")
    field = fields[0]
    if (
        field["status"] != "RESOLVED"
        or field["value"] != "UFC official title"
        or field["reliability"] != "OFFICIAL"
        or field["selected_source_ids"] != ["ufc_official"]
    ):
        raise AssertionError("La priorité officielle champ par champ n'est pas respectée.")
    return {
        "status": "passed",
        "official_value_selected": True,
        "secondary_conflicting_value_retained_as_alternative": (
            len(field["alternatives"]) == 1
            and field["alternatives"][0]["source_id"] == "ufcalendar_rest"
        ),
    }


def simulate(report_path):
    report = _load_pinned_report(report_path)
    batch, batch_summary = build_batch_from_report(report)

    identity_candidates = build_identity_records(
        batch["observations"],
        decided_at=report["generated_at"],
        request_id=REQUEST_ID,
    )
    identity_rpc_payload = build_identity_rpc_batch(
        identity_candidates, request_id=REQUEST_ID
    )
    if any(row.get("status") != "candidate" for row in identity_rpc_payload["identity_links"]):
        raise AssertionError("Une identité candidate a été élevée à un statut non candidat.")

    resolver_inputs = resolver_inputs_from_registry(
        [batch["collection"]],
        batch["observations"],
        identity_link_rows=[],
        source_lineage_rows=[],
    )
    resolution = resolve_observations(**resolver_inputs)
    resolution_records = build_resolution_records(
        resolution,
        decided_at=report["generated_at"],
        request_id=REQUEST_ID,
    )

    candidate_types = Counter(row["entity_type"] for row in identity_candidates["entities"])
    field_paths = Counter(row["field_path"] for row in batch["observations"])
    statuses = Counter(row["status"] for row in resolution["fields"])
    field_statuses = {}
    for row in resolution["fields"]:
        field_statuses.setdefault(row["field_path"], Counter())[row["status"]] += 1

    relation_skips = [
        row for row in identity_candidates["skipped"]
        if row.get("reason") == "RELATION_REMAINS_SEPARATE_FROM_IDENTITY"
    ]
    if (
        len(batch["observations"]) != 99
        or len(identity_candidates["entities"]) != 23
        or candidate_types != Counter({"event": 10, "fight": 13})
        or len(relation_skips) != 1
        or resolution["summary"]["input_issue_count"] != 0
        or resolution["summary"]["event_visible_count"] != 10
        or resolution_records["decisions"]
        or len(resolution_records["skipped"]) != len(resolution["fields"])
    ):
        raise AssertionError("Un invariant de la simulation UFCalendar n'est pas respecté.")

    return {
        "simulation": "offline_only",
        "archive": batch_summary["archive"],
        "collection": batch_summary["collection"],
        "input": {
            "canonical_observations": len(batch["observations"]),
            "field_values": sum(row["observation_kind"] == "field_value" for row in batch["observations"]),
            "entity_relations": sum(row["observation_kind"] == "entity_relation" for row in batch["observations"]),
            "field_paths": dict(sorted(field_paths.items())),
        },
        "identity_candidates": {
            "total": len(identity_candidates["entities"]),
            "by_entity_type": dict(sorted(candidate_types.items())),
            "all_links_candidate_only": all(row["status"] == "candidate" for row in identity_rpc_payload["identity_links"]),
            "fighter_candidates": candidate_types.get("fighter", 0),
            "relation_skipped_separately": len(relation_skips),
            "relation_skip_reason": relation_skips[0]["reason"] if relation_skips else None,
            "rpc_payload_prepared_but_not_called": True,
        },
        "field_resolution": {
            "field_count": len(resolution["fields"]),
            "statuses": dict(sorted(statuses.items())),
            "by_field_path": {
                path: dict(sorted(counts.items()))
                for path, counts in sorted(field_statuses.items())
            },
            "resolved_reliability_counts": dict(sorted(Counter(
                row["reliability"] for row in resolution["fields"]
                if row["status"] == "RESOLVED"
            ).items())),
            "input_issues": resolution["input_issues"],
            "event_visibility": {
                "visible": resolution["summary"]["event_visible_count"],
                "total": len(resolution["event_visibility"]),
            },
        },
        "decision_preparation": {
            "decision_rows": len(resolution_records["decisions"]),
            "decision_observation_rows": len(resolution_records["decision_observations"]),
            "skipped": len(resolution_records["skipped"]),
            "skip_reasons": dict(sorted(Counter(
                row["reason"] for row in resolution_records["skipped"]
            ).items())),
            "reason": "Aucun local_entity_id vérifié n'est présent ; aucune décision persistable ne doit être fabriquée.",
        },
        "official_precedence_control": check_official_precedence(),
        "side_effects": {
            "external_api_calls": 0,
            "supabase_reads": 0,
            "supabase_writes": 0,
            "identity_rpc_calls": 0,
            "resolution_rpc_calls": 0,
            "snapshots_created": 0,
            "public_data_changed": False,
            "publication": False,
        },
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description="Simulation UFCalendar hors ligne, sans effet de bord.")
    parser.add_argument("--report", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args(argv)
    result = simulate(args.report)
    destination = Path(args.output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": "simulation_passed",
        "observations": result["input"]["canonical_observations"],
        "identity_candidates": result["identity_candidates"]["total"],
        "resolved_fields": result["field_resolution"]["statuses"].get("RESOLVED", 0),
        "visible_events": result["field_resolution"]["event_visibility"]["visible"],
        "decision_rows": result["decision_preparation"]["decision_rows"],
        "output": str(destination),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

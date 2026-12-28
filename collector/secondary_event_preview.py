"""Offline preview of secondary event title/date enrichment.

This module deliberately does not read from or write to Supabase, call a source,
match entities by descriptive fields, or publish events. It consumes an already
resolved report and explicit, verified links to legacy event IDs.
"""
from __future__ import annotations

from datetime import date, datetime
from typing import Any, Iterable
from uuid import UUID

SCHEMA_VERSION = "1.0"
PREVIEW_FIELDS = ("event.title", "event.date")
RESOLVED = "RESOLVED"
_ALLOWED_LINK_BASIS = {"explicit_historical_event_id_mapping"}
_ALLOWED_PROOF_KINDS = {
    "stable_local_event_id_mapping", "verified_external_relation",
    "provider_attribution", "direct_source_comparison",
}


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _aware_datetime(value: Any) -> datetime | None:
    if not _text(value):
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _canonical_uuid(value: Any) -> str | None:
    if not _text(value):
        return None
    try:
        return str(UUID(value.strip()))
    except (ValueError, AttributeError, TypeError):
        return None


def _usable_date(value: Any) -> bool:
    if not _text(value):
        return False
    candidate = value.strip()
    try:
        if len(candidate) == 10:
            date.fromisoformat(candidate)
        else:
            # Accept a fully specified ISO datetime without inventing a timezone.
            datetime.fromisoformat(candidate.replace("Z", "+00:00"))
        return True
    except ValueError:
        return False


def _usable_field_value(field_path: str, value: Any) -> bool:
    if field_path == "event.title":
        return _text(value)
    if field_path == "event.date":
        return _usable_date(value)
    return False


def _field_record(field: dict[str, Any] | None) -> dict[str, Any]:
    if not isinstance(field, dict):
        return {"status": "UNKNOWN", "value": None, "reliability": None,
                "selected_observations": [], "reasons": ["FIELD_NOT_IN_RESOLVER_REPORT"]}
    return field


def _selected_provenance(field: dict[str, Any]) -> dict[str, Any]:
    selected = field.get("selected_observations")
    if not isinstance(selected, list):
        selected = []
    return {
        "source_ids": sorted({
            item.get("source_id") for item in selected
            if isinstance(item, dict) and _text(item.get("source_id"))
        }),
        "observation_ids": sorted({
            item.get("observation_id") for item in selected
            if isinstance(item, dict) and _text(item.get("observation_id"))
        }),
        "observations": [dict(item) for item in selected if isinstance(item, dict)],
    }


def _verified_link_index(
    links: Iterable[dict[str, Any]], *, allow_synthetic_evidence: bool,
) -> tuple[dict[str, set[str]], dict[str, set[str]], dict[str, list[str]]]:
    canonical_to_legacy: dict[str, set[str]] = {}
    legacy_to_canonical: dict[str, set[str]] = {}
    rejected: dict[str, list[str]] = {}
    for index, link in enumerate(links):
        if not isinstance(link, dict):
            rejected.setdefault(f"link-index:{index}", []).append("LINK_NOT_OBJECT")
            continue
        canonical = _canonical_uuid(link.get("canonical_entity_id"))
        legacy = link.get("historical_event_id")
        if canonical is None or not _text(legacy):
            rejected.setdefault(str(canonical or f"link-index:{index}"), []).append(
                "LINK_IDENTIFIERS_INVALID"
            )
            continue
        evidence = link.get("evidence")
        proof_ok = (
            isinstance(evidence, dict)
            and _text(evidence.get("reference"))
            and (
                evidence.get("kind") in _ALLOWED_PROOF_KINDS
                or (allow_synthetic_evidence and evidence.get("kind") == "synthetic_fixture")
            )
            and (
                evidence.get("observed_at") in (None, "")
                or _aware_datetime(evidence.get("observed_at")) is not None
            )
        )
        if (
            link.get("status") != "verified"
            or link.get("basis") not in _ALLOWED_LINK_BASIS
            or not proof_ok
        ):
            rejected.setdefault(canonical, []).append("HISTORICAL_LINK_NOT_VERIFIED")
            continue
        legacy_id = legacy.strip()
        canonical_to_legacy.setdefault(canonical, set()).add(legacy_id)
        legacy_to_canonical.setdefault(legacy_id, set()).add(canonical)
    return canonical_to_legacy, legacy_to_canonical, rejected


def _reference_index(reference_events: Iterable[dict[str, Any]]) -> tuple[dict[str, dict[str, Any]], set[str]]:
    index: dict[str, dict[str, Any]] = {}
    duplicates: set[str] = set()
    for event in reference_events:
        if not isinstance(event, dict) or not _text(event.get("id")):
            continue
        event_id = event["id"].strip()
        if event_id in index:
            duplicates.add(event_id)
        else:
            index[event_id] = event
    return index, duplicates


def _reference_field(event: dict[str, Any], field_path: str) -> dict[str, Any]:
    fields = event.get("fields")
    if not isinstance(fields, dict):
        return {"value": None, "source_kind": "unknown", "reliability": None}
    item = fields.get(field_path)
    if not isinstance(item, dict):
        return {"value": None, "source_kind": "unknown", "reliability": None}
    source_kind = item.get("source_kind")
    if source_kind not in {"official", "secondary", "unknown"}:
        source_kind = "unknown"
    return {
        "value": item.get("value"),
        "source_kind": source_kind,
        "reliability": item.get("reliability"),
        "source_updated_at": item.get("source_updated_at"),
        "observation_ids": sorted(item.get("observation_ids", []))
        if isinstance(item.get("observation_ids"), list) else [],
    }


def _newer_timestamp(candidates: list[dict[str, Any]], current: dict[str, Any]) -> bool:
    current_at = current.get("source_updated_at")
    if not _text(current_at):
        return False
    try:
        current_dt = datetime.fromisoformat(current_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    if current_dt.tzinfo is None:
        return False
    candidate_dates = []
    for candidate in candidates:
        candidate_at = candidate.get("source_updated_at")
        if not _text(candidate_at):
            continue
        try:
            candidate_dt = datetime.fromisoformat(candidate_at.replace("Z", "+00:00"))
        except ValueError:
            continue
        if candidate_dt.tzinfo is not None:
            candidate_dates.append(candidate_dt)
    return bool(candidate_dates and max(candidate_dates) > current_dt)


def _preview_field(
    field_path: str, resolved: dict[str, Any], reference_event: dict[str, Any] | None,
) -> dict[str, Any]:
    candidate_status = resolved.get("status")
    candidate_value = resolved.get("value")
    candidate_reliability = resolved.get("reliability")
    candidate_provenance = _selected_provenance(resolved)
    reasons = list(resolved.get("reasons") or [])
    if not isinstance(reasons, list):
        reasons = ["RESOLVER_REASONS_INVALID"]

    current = (
        _reference_field(reference_event, field_path)
        if reference_event is not None else
        {"value": None, "source_kind": "unknown", "reliability": None}
    )
    current_value = current.get("value")
    current_usable = _usable_field_value(field_path, current_value)
    candidate_usable = (
        candidate_status == RESOLVED
        and _usable_field_value(field_path, candidate_value)
    )

    result = {
        "field_path": field_path,
        "value": current_value if current_usable else None,
        "source_kind": current.get("source_kind") if current_usable else None,
        "reliability": current.get("reliability") if current_usable else None,
        "action": "BLOCKED",
        "candidate_value": candidate_value if candidate_usable else None,
        "candidate_source_kind": None,
        "candidate_reliability": candidate_reliability if candidate_usable else None,
        "current_provenance": current,
        "candidate_provenance": candidate_provenance,
        "reasons": sorted(set(str(reason) for reason in reasons)),
    }

    if not candidate_usable:
        result["reasons"] = sorted(set(result["reasons"] + [
            "CANDIDATE_VALUE_UNRESOLVED_OR_INVALID"
        ]))
        if current_usable:
            result.update(value=current_value, source_kind=current["source_kind"],
                          reliability=current.get("reliability"), action="KEEP_EXISTING")
        return result

    candidate_kinds = {
        item.get("source_kind") for item in candidate_provenance["observations"]
        if _text(item.get("source_kind"))
    }
    if len(candidate_kinds) != 1:
        result["reasons"] = sorted(set(result["reasons"] + [
            "CANDIDATE_SOURCE_KIND_NOT_UNIFORM"
        ]))
        if current_usable:
            result.update(value=current_value, source_kind=current["source_kind"],
                          reliability=current.get("reliability"), action="KEEP_EXISTING")
        return result
    candidate_kind = next(iter(candidate_kinds))
    if candidate_kind not in {"official", "secondary"}:
        result["reasons"] = sorted(set(result["reasons"] + ["CANDIDATE_SOURCE_KIND_INVALID"]))
        return result
    result["candidate_source_kind"] = candidate_kind

    if not current_usable:
        result.update(value=candidate_value, source_kind=candidate_kind,
                      reliability=candidate_reliability, action="ADD")
        return result

    current_kind = current.get("source_kind")
    same_value = current_value == candidate_value

    if current_kind == "official":
        if candidate_kind == "secondary":
            result.update(value=current_value, source_kind="official",
                          reliability=current.get("reliability"),
                          action="UNCHANGED" if same_value else "KEEP_EXISTING")
            if not same_value:
                result["reasons"] = sorted(set(result["reasons"] + ["OFFICIAL_VALUE_PRESERVED"]))
        elif same_value:
            result.update(value=current_value, source_kind="official",
                          reliability=current.get("reliability"), action="UNCHANGED")
        else:
            result["reasons"] = sorted(set(result["reasons"] + [
                "OFFICIAL_VALUE_CONTRADICTION_REQUIRES_RESOLUTION"
            ]))
        return result

    if current_kind not in {"official", "secondary"}:
        result["reasons"] = sorted(set(result["reasons"] + [
            "EXISTING_VALUE_PROVENANCE_UNKNOWN"
        ]))
        return result

    if candidate_kind == "official":
        result.update(value=candidate_value, source_kind="official",
                      reliability=candidate_reliability,
                      action="UPGRADE_PROVENANCE" if same_value else "REPLACE")
        result["reasons"] = sorted(set(result["reasons"] + [
            "OFFICIAL_VALUE_CONFIRMS_EXISTING_VALUE" if same_value
            else "OFFICIAL_REPLACES_SECONDARY"
        ]))
        return result

    if same_value:
        result.update(value=current_value, source_kind=current_kind,
                      reliability=current.get("reliability"), action="UNCHANGED")
        return result

    if current_kind == "secondary" and candidate_kind == "secondary":
        if _newer_timestamp(candidate_provenance["observations"], current):
            result.update(value=candidate_value, source_kind="secondary",
                          reliability=candidate_reliability, action="REPLACE")
            result["reasons"] = sorted(set(result["reasons"] + ["NEWER_SECONDARY_SOURCE_VALUE"]))
        else:
            result["reasons"] = sorted(set(result["reasons"] + [
                "SECONDARY_VALUE_CONTRADICTION_NOT_ORDERED"
            ]))
        return result

    result["reasons"] = sorted(set(result["reasons"] + [
        "EXISTING_VALUE_PROVENANCE_UNKNOWN"
    ]))
    return result


def build_secondary_event_preview(
    resolution_report: dict[str, Any],
    historical_event_links: Iterable[dict[str, Any]],
    reference_events: Iterable[dict[str, Any]],
    *,
    allow_synthetic_evidence: bool = False,
) -> dict[str, Any]:
    """Build a deterministic, side-effect-free preview for event title/date only.

    `local_entity_id` in resolver fields is interpreted as the canonical UUID.
    A separate verified mapping is required before comparing with a legacy event
    row. Titles, dates, places, slugs and names are never used as identity keys.

    A historical link must contain `canonical_entity_id`,
    `historical_event_id`, `status='verified'`,
    `basis='explicit_historical_event_id_mapping'` and structured evidence.
    A reference event contains its exact legacy `id` and a `fields` mapping;
    each title/date field carries `value` and `source_kind` (official,
    secondary or unknown), with optional reliability and source update time.
    Synthetic proof is rejected unless the explicit test-only flag is enabled.
    """
    if not isinstance(resolution_report, dict) or not isinstance(resolution_report.get("fields"), list):
        raise ValueError("resolution_report.fields doit être une liste")
    if isinstance(historical_event_links, dict) or not isinstance(historical_event_links, (list, tuple)):
        raise ValueError("historical_event_links doit être une liste")
    if isinstance(reference_events, dict) or not isinstance(reference_events, (list, tuple)):
        raise ValueError("reference_events doit être une liste")

    canonical_to_legacy, legacy_to_canonical, rejected_links = _verified_link_index(
        historical_event_links, allow_synthetic_evidence=allow_synthetic_evidence
    )
    reference_index, duplicate_reference_ids = _reference_index(reference_events)
    explicit_non_mma_keys = {
        item.get("entity_key")
        for item in resolution_report.get("event_visibility", [])
        if isinstance(item, dict) and item.get("reason") == "EXPLICIT_NON_MMA"
        and _text(item.get("entity_key"))
    }

    groups: dict[str, dict[str, Any]] = {}
    for item in resolution_report["fields"]:
        if not isinstance(item, dict) or item.get("entity_type") != "event":
            continue
        field_path = item.get("field_path")
        if field_path not in PREVIEW_FIELDS:
            continue
        canonical = _canonical_uuid(item.get("local_entity_id"))
        entity_key = item.get("entity_key")
        group_key = canonical or ("unresolved:" + str(entity_key or "unknown"))
        group = groups.setdefault(group_key, {
            "canonical_entity_id": canonical,
            "entity_keys": set(),
            "fields": {},
            "identity_issues": [],
        })
        if _text(entity_key):
            group["entity_keys"].add(entity_key)
        if canonical is None:
            group["identity_issues"].append("CANONICAL_EVENT_IDENTITY_NOT_VERIFIED")
        if field_path in group["fields"]:
            group["identity_issues"].append("DUPLICATE_RESOLVED_FIELD")
        else:
            group["fields"][field_path] = item

    previews = []
    for group_key in sorted(groups):
        group = groups[group_key]
        canonical = group["canonical_entity_id"]
        issues = sorted(set(group["identity_issues"]))
        entity_keys = sorted(group["entity_keys"])
        if len(entity_keys) > 1:
            issues.append("CANONICAL_ENTITY_HAS_MULTIPLE_RESOLVER_KEYS")
        if explicit_non_mma_keys.intersection(entity_keys):
            issues.append("EVENT_EXPLICITLY_NON_MMA")
        legacy_ids = canonical_to_legacy.get(canonical, set()) if canonical else set()
        if canonical and rejected_links.get(canonical):
            issues.extend(rejected_links[canonical])
        if len(legacy_ids) > 1:
            issues.append("CANONICAL_EVENT_HAS_MULTIPLE_HISTORICAL_LINKS")
        historical_id = next(iter(legacy_ids)) if len(legacy_ids) == 1 else None
        if historical_id and len(legacy_to_canonical.get(historical_id, set())) > 1:
            issues.append("HISTORICAL_EVENT_LINKED_TO_MULTIPLE_CANONICAL_ENTITIES")
        if historical_id in duplicate_reference_ids:
            issues.append("HISTORICAL_REFERENCE_EVENT_ID_DUPLICATED")
        reference_event = reference_index.get(historical_id) if historical_id else None
        if historical_id and reference_event is None:
            issues.append("HISTORICAL_REFERENCE_EVENT_NOT_FOUND")

        title = _preview_field("event.title", _field_record(group["fields"].get("event.title")), reference_event)
        event_date = _preview_field("event.date", _field_record(group["fields"].get("event.date")), reference_event)
        if issues:
            for field in (title, event_date):
                field["reasons"] = sorted(set(field["reasons"] + issues))
                if field["action"] in {"ADD", "REPLACE"}:
                    field["action"] = "BLOCKED"
                    field["value"] = field["current_provenance"].get("value")
                    field["source_kind"] = field["current_provenance"].get("source_kind")
                    field["reliability"] = field["current_provenance"].get("reliability")

        title_ok = _usable_field_value("event.title", title.get("value")) and title["action"] != "BLOCKED"
        date_ok = _usable_field_value("event.date", event_date.get("value")) and event_date["action"] != "BLOCKED"
        display_eligible = bool(
            title_ok and date_ok and "EVENT_EXPLICITLY_NON_MMA" not in issues
        )
        if not canonical:
            preview_status = "IDENTITY_UNRESOLVED"
        elif issues:
            preview_status = "IDENTITY_OR_REFERENCE_BLOCKED"
        elif historical_id is None:
            preview_status = "NO_VERIFIED_HISTORICAL_LINK"
        elif display_eligible:
            preview_status = "READY_FOR_REVIEW"
        else:
            preview_status = "INCOMPLETE_TITLE_OR_DATE"

        previews.append({
            "entity_key": entity_keys[0] if len(entity_keys) == 1 else None,
            "canonical_entity_id": canonical,
            "historical_event_id": historical_id,
            "preview_status": preview_status,
            "display_eligible": display_eligible,
            "safe_to_apply": False,
            "fields": {"event.title": title, "event.date": event_date},
            "issues": sorted(set(issues)),
        })

    return {
        "schema_version": SCHEMA_VERSION,
        "engine": "mma-agenda-secondary-event-preview",
        "mode": "offline_preview_only",
        "side_effects": False,
        "scope": list(PREVIEW_FIELDS),
        "events": previews,
        "summary": {
            "event_count": len(previews),
            "display_eligible_count": sum(item["display_eligible"] for item in previews),
            "ready_for_review_count": sum(item["preview_status"] == "READY_FOR_REVIEW" for item in previews),
            "blocked_count": sum(item["preview_status"] in {
                "IDENTITY_UNRESOLVED", "IDENTITY_OR_REFERENCE_BLOCKED"
            } for item in previews),
            "safe_to_apply_count": 0,
        },
    }

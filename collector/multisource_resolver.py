"""Pure, offline multi-source resolver for MMA Agenda Phase A.

This module consumes normalized source-observation contract dictionaries.
It performs no I/O, network access, database access, publication, or mutation.
Identity is deliberately conservative: cross-source grouping requires an
explicit verified identity-registry entry; names and positions are never keys.
"""
from __future__ import annotations

import json
from datetime import date, datetime
from itertools import combinations
from typing import Any, Iterable

OFFICIAL = "OFFICIAL"
CONFIRMED = "CONFIRMED"
NON_OFFICIAL = "NON-OFFICIAL — TO CONFIRM"
RESOLVED = "RESOLVED"
CONFLICT = "CONFLICT"
AMBIGUOUS = "AMBIGUOUS"
UNKNOWN = "UNKNOWN"
NOT_ELIGIBLE = "NOT_ELIGIBLE"

_VALID_VALUE_STATES = {"value", "explicit_null"}
_ALLOWED_IDENTITY_BASES = {
    "stable_external_id_mapping", "verified_provider_relation"
}
_ALLOWED_PROOF_KINDS = {
    "provider_attribution", "shared_origin_documentation",
    "direct_source_comparison", "synthetic_fixture"
}
_ALLOWED_IDENTITY_PROOF_KINDS = {
    "provider_attribution", "direct_source_comparison", "synthetic_fixture"
}
_ALLOWED_INDEPENDENCE_PROOF_KINDS = {
    "provider_attribution", "direct_source_comparison", "synthetic_fixture"
}
_ALLOWED_LINEAGE_PROOF_KINDS = {
    "provider_attribution", "shared_origin_documentation",
    "direct_source_comparison", "synthetic_fixture"
}


def _aware_datetime(value: Any) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo is not None else None


def _json_key(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, default=str)


def _has_evidence(observation: dict[str, Any]) -> bool:
    evidence = observation.get("evidence")
    return isinstance(evidence, dict) and any(
        isinstance(evidence.get(key), str) and evidence[key].strip()
        for key in ("url", "reference")
    )


def _proof_is_documented(evidence: Any, *, allow_synthetic: bool = False) -> bool:
    return (
        isinstance(evidence, dict)
        and evidence.get("kind") in _ALLOWED_PROOF_KINDS
        and (allow_synthetic or evidence.get("kind") != "synthetic_fixture")
        and isinstance(evidence.get("reference"), str) and bool(evidence["reference"].strip())
        and _aware_datetime(evidence.get("observed_at")) is not None
    )


def _usable(observation: dict[str, Any]) -> bool:
    if not _has_evidence(observation):
        return False
    value = observation.get("value") or {}
    if value.get("state") not in _VALID_VALUE_STATES:
        return False
    # An explicit null is preserved as an observation, but is not a
    # usable value for generic field resolution. A field-specific rule may
    # promote it in a later, separately tested contract version.
    if value.get("state") == "explicit_null":
        return False
    normalized = value.get("normalized")
    return normalized is not None and not (
        isinstance(normalized, str) and not normalized.strip()
    )


def _external_key(
    source_id: str, entity_type: str, external_id: str,
    organization_scope: str | None = None,
) -> str:
    # Organization scope is optional: some providers issue globally unique IDs,
    # while others require a promotion namespace to avoid cross-org collisions.
    return "external:" + _json_key([
        entity_type, source_id, organization_scope, external_id
    ])


def _verified_identity_index(
    identity_registry: Iterable[dict[str, Any]], *, allow_synthetic: bool = False,
) -> tuple[dict[tuple[str, str, str | None, str], str], set[tuple[str, str, str | None, str]]]:
    index: dict[tuple[str, str, str | None, str], str] = {}
    ambiguous: set[tuple[str, str, str | None, str]] = set()
    for entry in identity_registry or ():
        if entry.get("status") != "verified":
            continue
        if (
            not _proof_is_documented(entry.get("evidence"), allow_synthetic=allow_synthetic)
            or entry.get("evidence", {}).get("kind") not in _ALLOWED_IDENTITY_PROOF_KINDS
            or entry.get("basis") not in _ALLOWED_IDENTITY_BASES
        ):
            continue
        entity_type = entry.get("entity_type")
        local_id = entry.get("local_entity_id")
        if not entity_type or not local_id:
            continue
        for external in entry.get("external_ids", []):
            source_id = external.get("source_id")
            external_id = external.get("external_id")
            if not source_id or not external_id:
                continue
            key = (
                entity_type, source_id, external.get("organization_scope"),
                str(external_id),
            )
            previous = index.get(key)
            if previous is not None and previous != local_id:
                ambiguous.add(key)
                index.pop(key, None)
            elif key not in ambiguous:
                index[key] = str(local_id)
    return index, ambiguous


def _entity_identity(
    observation: dict[str, Any],
    identity_index: dict[tuple[str, str, str | None, str], str],
    ambiguous_keys: set[tuple[str, str, str | None, str]],
) -> tuple[str | None, str | None, str | None]:
    entity_type = observation.get("entity_type")
    source_id = observation.get("source_id")
    external_id = observation.get("external_id")
    if not entity_type or not source_id:
        return None, None, "ENTITY_MATCH_CANDIDATE"
    if not isinstance(external_id, str) or not external_id.strip():
        return None, None, (
            "ENTITY_IDENTITY_AMBIGUOUS"
            if observation.get("local_entity_resolution") == "ambiguous"
            else "ENTITY_MATCH_CANDIDATE"
        )
    organization_scope = observation.get("organization_scope")
    key = (entity_type, source_id, organization_scope, external_id)
    if key in ambiguous_keys or observation.get("local_entity_resolution") == "ambiguous":
        # The provider entity remains identifiable by its stable external ID;
        # only its correspondence to a local entity is ambiguous.
        return _external_key(
            source_id, entity_type, external_id, organization_scope
        ), None, "ENTITY_IDENTITY_AMBIGUOUS"
    local_id = identity_index.get(key)
    if local_id:
        return "local:" + entity_type + ":" + local_id, local_id, None
    # Never trust a connector's local ID without the resolver's verified registry.
    local_match_claimed = bool(observation.get("local_entity_id")) or (
        observation.get("local_entity_resolution") == "candidate"
    )
    # A provider ID is stable only inside its source, type and optional org scope.
    return _external_key(
        source_id, entity_type, external_id, organization_scope
    ), None, "ENTITY_MATCH_CANDIDATE" if local_match_claimed else None


def _coverage_state_has_proof(field: dict[str, Any], *, allow_synthetic: bool = False) -> bool:
    evidence = field.get("evidence")
    if (
        field.get("basis") == "response_payload"
        and isinstance(evidence, dict)
        and isinstance(evidence.get("kind"), str) and evidence["kind"].strip()
        and isinstance(evidence.get("reference"), str) and evidence["reference"].strip()
    ):
        return True
    # Synthetic fixtures may model coverage using an explicit limitation, but
    # this exception cannot establish absence from a real provider response.
    return (
        allow_synthetic
        and field.get("basis") == "synthetic_fixture"
        and isinstance(field.get("limitation"), str)
        and bool(field["limitation"].strip())
    )


def _official_coverage_state(
    collections: Iterable[dict[str, Any]], entity_type: str, field_path: str,
    *, organization_scope: str | None = None,
    allow_synthetic: bool = False,
) -> tuple[str, list[str]]:
    def scope_matches(collection: dict[str, Any]) -> bool:
        scope = collection.get("scope") or {}
        organizations = scope.get("organizations")
        if not organizations:
            return True
        if not organization_scope:
            return False
        return str(organization_scope).strip().casefold() in {
            str(value).strip().casefold() for value in organizations
        }

    official = [
        item for item in collections
        if item.get("source_kind") == "official"
        and entity_type in (item.get("scope") or {}).get("entity_types", [])
        and scope_matches(item)
        and (
            field_path in (
                (item.get("field_coverage") or {}).get(entity_type, {})
            )
            or field_path in (item.get("scope") or {}).get("fields_requested", [])
        )
    ]
    if not official:
        return "incomplete", ["INCOMPLETE_OFFICIAL_COVERAGE"]
    complete_absence = False
    complete_returned = False
    incomplete = False
    reasons = []
    for collection in official:
        field = (
            (collection.get("field_coverage") or {})
            .get(entity_type, {})
            .get(field_path)
        )
        if collection.get("status") == "failed":
            reasons.extend(["OFFICIAL_COLLECTION_FAILED", "COLLECTION_ERROR"])
        elif collection.get("status") == "partial" or collection.get("coverage") == "partial":
            reasons.append("COLLECTION_PARTIAL")
        if (
            collection.get("status") == "success"
            and collection.get("coverage") == "complete"
            and field
            and field.get("state") == "not_provided"
            and _coverage_state_has_proof(field, allow_synthetic=allow_synthetic)
        ):
            complete_absence = True
        elif (
            collection.get("status") == "success"
            and collection.get("coverage") == "complete"
            and field
            and field.get("state") == "returned"
            and _coverage_state_has_proof(field, allow_synthetic=allow_synthetic)
        ):
            complete_returned = True
        else:
            incomplete = True
            if field and field.get("state") == "unreadable":
                reasons.append("COLLECTION_ERROR")
            if field and field.get("state") == "not_provided":
                reasons.append("OFFICIAL_ABSENCE_UNPROVEN")
    if complete_returned and not incomplete:
        return "covered", sorted(set(reasons))
    if complete_absence and not incomplete and not complete_returned:
        return "verified_absence", sorted(set(reasons + ["OFFICIAL_ABSENCE_VERIFIED"]))
    if complete_returned or complete_absence:
        return "mixed", sorted(set(reasons + ["INCOMPLETE_OFFICIAL_COVERAGE"]))
    return "incomplete", sorted(set(reasons + ["INCOMPLETE_OFFICIAL_COVERAGE"]))


def _scope_independence_relationships(
    relationships: Iterable[dict[str, Any]],
    observations: Iterable[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Keep only explicitly field-scoped independence claims."""
    del observations  # Batch contents must never determine the scope of proof.
    scoped = []
    for relationship in relationships or ():
        if relationship.get("field_path"):
            scoped.append(relationship)
        elif relationship.get("field_paths"):
            scoped.extend(
                {**relationship, "field_path": field}
                for field in relationship["field_paths"]
                if isinstance(field, str) and field
            )
        elif relationship.get("relationship") != "independent":
            # Unscoped same_origin/unknown claims apply conservatively to all
            # fields for this source pair and can invalidate a scoped claim.
            scoped.append(relationship)
        # Unscoped independence is ignored rather than inferred from the batch.
    return scoped


def _independent_pair(
    source_a: str,
    source_b: str,
    relationships: Iterable[dict[str, Any]],
    field_path: str,
    *, allow_synthetic: bool = False,
) -> bool:
    pair_relations = [
        item for item in relationships or ()
        if len(item.get("source_ids") or []) == 2
        and set(item.get("source_ids") or []) == {source_a, source_b}
        and (
            item.get("field_path") == field_path
            or (
                item.get("relationship") in {"same_origin", "unknown"}
                and not item.get("field_path")
            )
        )
    ]
    # A contradictory same_origin/unknown claim invalidates independence.
    if {item.get("relationship") for item in pair_relations} != {"independent"}:
        return False
    return any(
        item.get("basis")
        and _proof_is_documented(item.get("evidence"), allow_synthetic=allow_synthetic)
        and item.get("evidence", {}).get("kind") in _ALLOWED_INDEPENDENCE_PROOF_KINDS
        for item in pair_relations
    )


def _has_shared_lineage(
    observations: list[dict[str, Any]],
    relationships: Iterable[dict[str, Any]],
    field_path: str,
    *, allow_synthetic: bool = False,
) -> bool:
    source_ids = sorted({
        item.get("source_id") for item in observations if item.get("source_id")
    })
    for source_a, source_b in combinations(source_ids, 2):
        for relationship in relationships or ():
            ids = relationship.get("source_ids") or []
            scoped_field = relationship.get("field_path")
            if (
                len(ids) == 2 and set(ids) == {source_a, source_b}
                and relationship.get("relationship") == "same_origin"
                and (not scoped_field or scoped_field == field_path)
                and relationship.get("upstream_source_id") in ids
                and relationship.get("basis")
                and _proof_is_documented(relationship.get("evidence"), allow_synthetic=allow_synthetic)
                and relationship.get("evidence", {}).get("kind")
                in _ALLOWED_LINEAGE_PROOF_KINDS
            ):
                return True
    return False


def _independent_source_group(
    observations: list[dict[str, Any]],
    relationships: Iterable[dict[str, Any]],
    field_path: str,
    *, allow_synthetic: bool = False,
) -> list[str]:
    source_ids = sorted({
        item.get("source_id") for item in observations
        if item.get("source_id") and _has_evidence(item)
    })
    # Find the largest pairwise-proven independent group (a clique).
    for size in range(len(source_ids), 1, -1):
        for group in combinations(source_ids, size):
            if all(
                _independent_pair(a, b, relationships, field_path, allow_synthetic=allow_synthetic)
                for a, b in combinations(group, 2)
            ):
                return list(group)
    return []


def _independent_source_count(
    observations: list[dict[str, Any]],
    relationships: Iterable[dict[str, Any]],
    field_path: str,
    *, allow_synthetic: bool = False,
) -> int:
    group = _independent_source_group(
        observations, relationships, field_path, allow_synthetic=allow_synthetic
    )
    source_ids = {
        item.get("source_id") for item in observations
        if item.get("source_id") and _has_evidence(item)
    }
    return len(group) if group else (1 if source_ids else 0)


def _freshness_winner(
    observations: list[dict[str, Any]],
) -> dict[str, Any] | None:
    dated = [
        (parsed, item)
        for item in observations
        if (parsed := _aware_datetime(item.get("source_updated_at"))) is not None
    ]
    # A timestamp on only one candidate cannot prove that it is newer than
    # candidates whose source update time is unknown.
    if len(dated) != len(observations) or not dated:
        return None
    newest = max(item[0] for item in dated)
    winners = [item for stamp, item in dated if stamp == newest]
    return winners[0] if len(winners) == 1 else None


def _resolve_same_tier(
    observations: list[dict[str, Any]],
    relationships: Iterable[dict[str, Any]],
    field_path: str,
    tier: str,
    *, allow_synthetic: bool = False,
) -> tuple[str, dict[str, Any] | None, list[dict[str, Any]], list[str]]:
    by_value: dict[str, list[dict[str, Any]]] = {}
    for item in observations:
        key = _json_key((item.get("value") or {}).get("normalized"))
        by_value.setdefault(key, []).append(item)

    groups = list(by_value.values())
    if len(groups) == 1:
        group = groups[0]
        independent_count = (
            _independent_source_count(group, relationships, field_path, allow_synthetic=allow_synthetic)
            if tier == "secondary" else 0
        )
        return RESOLVED, group[0], group, (
            ["INDEPENDENCE_PROVEN"] if independent_count >= 2 else []
        )

    if tier == "secondary":
        confirmed = [
            group for group in groups
            if _independent_source_count(
                group, relationships, field_path,
                allow_synthetic=allow_synthetic,
            ) >= 2
        ]
        # A proven pair cannot erase a contradictory observation from another
        # secondary lineage: CONFIRMED requires no unresolved contradiction.
        if confirmed:
            return CONFLICT, None, observations, ["SAME_LEVEL_CONFLICT"]

    winner = _freshness_winner(observations)
    if winner is not None:
        return RESOLVED, winner, [winner], ["VERIFIED_SOURCE_FRESHNESS"]
    return CONFLICT, None, observations, ["SAME_LEVEL_CONFLICT"]


def _source_eligibility(
    observation: dict[str, Any],
    field_path: str,
    eligible_sources: dict[str, list[str] | set[str]] | None,
    source_registry: dict[str, str] | None,
) -> bool:
    # No implicit trust: both source classification and field eligibility
    # must be supplied by the caller's trusted configuration.
    if not eligible_sources or field_path not in eligible_sources:
        return False
    source_id = observation.get("source_id")
    registered_kind = (source_registry or {}).get(source_id)
    return (
        source_id in set(eligible_sources[field_path])
        and registered_kind in {"official", "secondary"}
        and observation.get("source_kind") == registered_kind
    )


def _field_report(
    entity_key: str,
    entity_type: str,
    local_entity_id: str | None,
    field_path: str,
    observations: list[dict[str, Any]],
    collections: list[dict[str, Any]],
    relationships: list[dict[str, Any]],
    eligible_sources: dict[str, list[str] | set[str]] | None,
    source_registry: dict[str, str] | None,
    *, allow_synthetic: bool = False,
) -> dict[str, Any]:
    eligible = [
        item for item in observations
        if _source_eligibility(item, field_path, eligible_sources, source_registry)
    ]
    reasons: list[str] = []
    if len(eligible) != len(observations):
        reasons.append("SOURCE_NOT_ELIGIBLE")
    usable = [item for item in eligible if _usable(item)]
    if any(not _has_evidence(item) for item in eligible):
        reasons.append("EVIDENCE_MISSING")
    explicit_nulls = [
        item for item in eligible
        if (item.get("value") or {}).get("state") == "explicit_null"
    ]
    if explicit_nulls:
        reasons.append("EXPLICIT_NULL")
    if any((item.get("value") or {}).get("state") == "unreadable" for item in eligible):
        reasons.append("FIELD_UNREADABLE")
    official_observations = [
        item for item in eligible if item.get("source_kind") == "official"
    ]
    official = [item for item in usable if item.get("source_kind") == "official"]
    secondary = [item for item in usable if item.get("source_kind") == "secondary"]
    organization_values = {
        str(item.get("organization_scope") or item.get("organization_code")).strip()
        for item in observations
        if item.get("organization_scope") or item.get("organization_code")
    }
    organization_scope = next(iter(organization_values)) if len(organization_values) == 1 else None
    coverage_state, coverage_reasons = _official_coverage_state(
        collections, entity_type, field_path,
        organization_scope=organization_scope,
        allow_synthetic=allow_synthetic,
    )
    if official_observations and coverage_state == "verified_absence":
        coverage_state = "mixed"
        coverage_reasons = [
            "COLLECTION_COVERAGE_INCONSISTENT",
            "INCOMPLETE_OFFICIAL_COVERAGE",
        ]
    reasons.extend(coverage_reasons)

    chosen = None
    selected_group: list[dict[str, Any]] = []
    status = UNKNOWN
    reliability = None
    confirmation_source_ids: list[str] = []

    if official:
        status, chosen, selected_group, tier_reasons = _resolve_same_tier(
            official, relationships, field_path, "official",
            allow_synthetic=allow_synthetic,
        )
        reasons.extend(tier_reasons)
        if status == RESOLVED:
            reliability = OFFICIAL
            reasons.append("OFFICIAL_VALUE_SELECTED")
    elif secondary:
        status, chosen, selected_group, tier_reasons = _resolve_same_tier(
            secondary, relationships, field_path, "secondary",
            allow_synthetic=allow_synthetic,
        )
        reasons.extend(tier_reasons)
        if status == RESOLVED:
            reasons.append("SECONDARY_VALUE_SELECTED")
            independent_count = _independent_source_count(
                selected_group, relationships, field_path, allow_synthetic=allow_synthetic
            )
            reliability = CONFIRMED if independent_count >= 2 else NON_OFFICIAL
            if reliability == CONFIRMED:
                confirmation_source_ids = _independent_source_group(
                    selected_group, relationships, field_path, allow_synthetic=allow_synthetic
                )
            if reliability == NON_OFFICIAL:
                if _has_shared_lineage(
                    selected_group, relationships, field_path, allow_synthetic=allow_synthetic
                ):
                    reasons.append("SOURCE_LINEAGE_SHARED")
                else:
                    reasons.append("SOURCE_INDEPENDENCE_UNKNOWN")
    elif observations and not usable:
        status = NOT_ELIGIBLE
    elif not observations:
        status = UNKNOWN

    if status == CONFLICT:
        reliability = None
        if _freshness_winner(official or secondary) is None:
            reasons.append("FRESHNESS_NOT_VERIFIED")
    if eligible and not usable:
        states = [(item.get("value") or {}).get("state") for item in eligible]
        if not any(state == "unreadable" for state in states):
            if any(state in _VALID_VALUE_STATES for state in states):
                reasons.append("VALUE_UNUSABLE")
            else:
                reasons.append("FIELD_NOT_PROVIDED")
    selected_sources = sorted({
        item.get("source_id") for item in selected_group if item.get("source_id")
    })
    selected_ids = sorted({
        item.get("observation_id") for item in selected_group
        if item.get("observation_id")
    })
    selected_observations = [
        {
            "observation_id": item.get("observation_id"),
            "source_record_id": item.get("source_record_id"),
            "collection_id": item.get("collection_id"),
            "source_id": item.get("source_id"),
            "source_kind": item.get("source_kind"),
            "raw_value": (item.get("value") or {}).get("raw"),
            "normalized_value": (item.get("value") or {}).get("normalized"),
            "value_state": (item.get("value") or {}).get("state"),
            "observed_at": item.get("observed_at"),
            "source_updated_at": item.get("source_updated_at"),
            "evidence": item.get("evidence"),
        }
        for item in selected_group
    ]
    alternatives = [
        {
            "observation_id": item.get("observation_id"),
            "source_record_id": item.get("source_record_id"),
            "collection_id": item.get("collection_id"),
            "source_id": item.get("source_id"),
            "source_kind": item.get("source_kind"),
            "raw_value": (item.get("value") or {}).get("raw"),
            "normalized_value": (item.get("value") or {}).get("normalized"),
            "observed_at": item.get("observed_at"),
            "source_updated_at": item.get("source_updated_at"),
            "evidence": item.get("evidence"),
        }
        for item in observations
        if chosen is None or item not in selected_group
    ]
    return {
        "entity_key": entity_key,
        "entity_type": entity_type,
        "local_entity_id": local_entity_id,
        "field_path": field_path,
        "status": status,
        "value": (
            (chosen.get("value") or {}).get("normalized")
            if chosen is not None else None
        ),
        "selected_value_state": (
            (chosen.get("value") or {}).get("state")
            if chosen is not None else None
        ),
        "reliability": reliability,
        "selected_source_ids": selected_sources,
        "confirmation_source_ids": confirmation_source_ids,
        "selected_observation_ids": selected_ids,
        "selected_observations": selected_observations,
        "reasons": sorted(set(reasons)),
        "official_coverage": coverage_state,
        "alternatives": alternatives,
    }


def _relation_reports(observations: Iterable[dict[str, Any]]) -> list[dict[str, Any]]:
    relation_items = [
        item for item in observations
        if item.get("observation_kind") == "entity_relation"
    ]
    redirect_targets: dict[tuple[str, str, str], set[str]] = {}
    for item in relation_items:
        normalized_value = (item.get("value") or {}).get("normalized")
        normalized = normalized_value if isinstance(normalized_value, dict) else {}
        source_external = normalized.get("source_external_id")
        target_external = normalized.get("target_external_id")
        if source_external and target_external and item.get("source_id"):
            key = (item.get("source_id"), item.get("entity_type"), str(source_external))
            redirect_targets.setdefault(key, set()).add(str(target_external))
    redirect_conflicts = {
        key for key, targets in redirect_targets.items() if len(targets) > 1
    }
    redirects = {
        key: next(iter(targets))
        for key, targets in redirect_targets.items()
        if len(targets) == 1
    }

    cycle_nodes = set()
    for start in redirects:
        path = []
        current = start
        while current in redirects:
            if current in path:
                cycle_nodes.update(path[path.index(current):])
                break
            path.append(current)
            current = (current[0], current[1], redirects[current])

    reports = []
    for item in relation_items:
        external_id = item.get("external_id")
        normalized_value = (item.get("value") or {}).get("normalized")
        normalized = normalized_value if isinstance(normalized_value, dict) else {}
        source_external = normalized.get("source_external_id")
        cycle_key = (
            item.get("source_id"), item.get("entity_type"), str(source_external)
        )
        is_cycle = cycle_key in cycle_nodes
        is_conflict = cycle_key in redirect_conflicts
        is_redirect = bool(
            normalized.get("source_external_id") and normalized.get("target_external_id")
        )
        reports.append({
            "observation_id": item.get("observation_id"),
            "source_id": item.get("source_id"),
            "entity_type": item.get("entity_type"),
            "external_id": external_id,
            "field_path": item.get("field_path"),
            "relation": normalized or normalized_value,
            "identity_status": (
                "ambiguous_cycle" if is_cycle
                else "ambiguous_conflict" if is_conflict
                else "redirect_recorded" if is_redirect
                else "stable_source_entity" if external_id
                else "candidate"
            ),
            "local_identity_merged": False,
            "automatic_local_mutation": False,
            "reason": (
                "EXTERNAL_ID_REDIRECT_CYCLE" if is_cycle
                else "EXTERNAL_ID_REDIRECT_CONFLICT" if is_conflict
                else "EXTERNAL_ID_REDIRECT" if is_redirect
                else "FIGHT_OPPONENT_REPLACEMENT_UNPROVEN"
                if item.get("entity_type") == "fight"
                and item.get("field_path") == "fight.participants"
                and not external_id
                else None if external_id else "ENTITY_MATCH_CANDIDATE"
            ),
        })
    return reports


def _usable_event_date(value: Any) -> bool:
    if not isinstance(value, str) or not value.strip():
        return False
    try:
        date.fromisoformat(value)
        return True
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def _event_date_timezone_status(
    date_value: Any, timezone_field: dict[str, Any] | None
) -> str:
    if not isinstance(date_value, str):
        return "UNKNOWN"
    try:
        date.fromisoformat(date_value)
        return "DATE_ONLY"
    except ValueError:
        pass
    try:
        parsed = datetime.fromisoformat(date_value.replace("Z", "+00:00"))
    except ValueError:
        return "UNKNOWN"
    if parsed.tzinfo is None:
        return "UNKNOWN"
    if (
        timezone_field
        and timezone_field.get("status") == RESOLVED
        and isinstance(timezone_field.get("value"), str)
        and timezone_field["value"].strip()
    ):
        return "KNOWN"
    return "LOCAL_DATE_UNKNOWN"


def _event_visibility(fields: list[dict[str, Any]]) -> list[dict[str, Any]]:
    by_entity: dict[str, dict[str, dict[str, Any]]] = {}
    for item in fields:
        if item["entity_type"] == "event":
            by_entity.setdefault(item["entity_key"], {})[item["field_path"]] = item
    result = []
    for entity_key, values in by_entity.items():
        title = values.get("event.title")
        date = values.get("event.date")
        title_ok = bool(
            title and title["status"] == RESOLVED
            and isinstance(title["value"], str) and title["value"].strip()
        )
        date_value = date.get("value") if date else None
        date_ok = bool(
            date and date["status"] == RESOLVED
            and _usable_event_date(date_value)
        )
        timezone_status = _event_date_timezone_status(
            date_value, values.get("event.timezone")
        )
        discipline = values.get("event.sport") or values.get("event.discipline")
        discipline_result = (discipline or {}).get("discipline_qualification") or {}
        # A mixed event remains visible; individual fights are qualified
        # independently through their own fight.sport / fight.discipline fields.
        explicit_non_mma = discipline_result.get("discipline") == "NON_MMA"
        visible = title_ok and date_ok and not explicit_non_mma
        result.append({
            "entity_key": entity_key,
            "local_entity_id": (title or date or {}).get("local_entity_id"),
            "visible": visible,
            "date_timezone_status": timezone_status,
            "discipline": discipline_result.get("discipline", "UNKNOWN"),
            "reason": (
                "EXPLICIT_NON_MMA" if explicit_non_mma
                else "TITLE_AND_DATE_USABLE" if title_ok and date_ok
                else "TITLE_OR_DATE_MISSING_OR_UNRESOLVED"
            ),
        })
    return result


def qualify_discipline(
    normalized_value: Any,
    *,
    entity_type: str,
    source_kind: str,
    organization_code: str | None = None,
    official_mma_organizations: Iterable[str] = (
        "UFC", "PFL", "ARES", "HEXAGONE", "HEXAGONE MMA", "HEXAGONE_MMA"
    ),
) -> dict[str, Any]:
    """Qualify discipline without assuming unknown or secondary data is MMA."""
    if normalized_value is None:
        if (
            source_kind == "official"
            and organization_code
            and organization_code.strip().upper() in {
                str(item).strip().upper() for item in official_mma_organizations
            }
        ):
            return {"discipline": "MMA", "origin": "OFFICIAL_ORGANIZATION_RULE",
                    "reason": None}
        return {"discipline": "UNKNOWN", "origin": None,
                "reason": "DISCIPLINE_UNKNOWN"}
    known_mma_official = (
        source_kind == "official"
        and organization_code
        and organization_code.strip().upper() in {
            str(item).strip().upper() for item in official_mma_organizations
        }
    )
    if isinstance(normalized_value, dict):
        discipline = normalized_value.get("discipline")
        origin = normalized_value.get("origin")
        if discipline is None or str(discipline).strip().upper() == "UNKNOWN":
            if known_mma_official:
                return {"discipline": "MMA", "origin": "OFFICIAL_ORGANIZATION_RULE",
                        "reason": None}
            return {"discipline": "UNKNOWN", "origin": origin,
                    "reason": "DISCIPLINE_UNKNOWN"}
        value = str(discipline).upper()
        reason = (
            "DISCIPLINE_ORIGIN_UNDETERMINED"
            if origin == "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED"
            else "OFFICIAL_NON_MMA_CONTRADICTION"
            if known_mma_official and value == "NON_MMA"
            else None
        )
        return {"discipline": value, "origin": origin, "reason": reason}
    value = str(normalized_value).strip().upper()
    if value in {"MMA", "MIXED", "NON_MMA", "UNKNOWN"}:
        if value == "UNKNOWN" and known_mma_official:
            return {"discipline": "MMA", "origin": "OFFICIAL_ORGANIZATION_RULE",
                    "reason": None}
        reason = (
            "DISCIPLINE_UNKNOWN" if value == "UNKNOWN"
            else "OFFICIAL_NON_MMA_CONTRADICTION"
            if known_mma_official and value == "NON_MMA"
            else None
        )
        return {"discipline": value, "origin": None, "reason": reason}
    if value in {
        "KICKBOXING", "BOXING", "MUAY THAI", "WRESTLING",
        "BARE KNUCKLE", "BARE-KNUCKLE", "BARE KNUCKLE BOXING",
        "BARE-KNUCKLE-BOXING", "BARE_KNUCKLE_BOXING",
    }:
        return {"discipline": "NON_MMA", "origin": None,
                "reason": "OFFICIAL_NON_MMA_CONTRADICTION"
                if known_mma_official else None}
    return {"discipline": "UNKNOWN", "origin": None,
            "reason": "DISCIPLINE_UNKNOWN"}


def resolve_observations(
    collections: Iterable[dict[str, Any]],
    observations: Iterable[dict[str, Any]],
    *,
    source_relationships: Iterable[dict[str, Any]] = (),
    identity_registry: Iterable[dict[str, Any]] = (),
    eligible_sources: dict[str, list[str] | set[str]] | None = None,
    source_registry: dict[str, str] | None = None,
    allow_synthetic_evidence: bool = False,
) -> dict[str, Any]:
    """Return a deterministic, explainable resolution report without side effects.

    Identity registry entries use:
      entity_type, local_entity_id, status="verified",
      basis in {stable_external_id_mapping, verified_provider_relation},
      evidence={kind, reference, observed_at},
      external_ids=[{source_id, external_id, organization_scope?}].

    Source relationships use source_ids, relationship, basis and evidence.
    An independence relation must include field_path or field_paths; unscoped
    claims are ignored. Same-origin relations also require an upstream source
    ID before being described as a known shared lineage.

    eligible_sources maps each canonical field path to its admissible source
    IDs. source_registry maps each source ID to its trusted kind ("official"
    or "secondary"). Without both configurations, observations are ineligible.
    No local identity is trusted from an observation alone: a verified
    identity-registry entry is required.
    """
    collection_list = list(collections or ())
    observation_list = list(observations or ())
    relationship_list = _scope_independence_relationships(
        list(source_relationships or ()), observation_list
    )
    identity_registry_list = list(identity_registry or ())
    identity_index, ambiguous_keys = _verified_identity_index(
        identity_registry_list, allow_synthetic=allow_synthetic_evidence
    )

    grouped: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    entity_meta: dict[str, tuple[str, str | None]] = {}
    identity_candidates = []

    for item in observation_list:
        if item.get("observation_kind", "field_value") != "field_value":
            continue
        entity_key, local_id, identity_reason = _entity_identity(
            item, identity_index, ambiguous_keys
        )
        if identity_reason:
            identity_candidates.append({
                "observation_id": item.get("observation_id"),
                "entity_type": item.get("entity_type"),
                "source_id": item.get("source_id"),
                "external_id": item.get("external_id"),
                "local_entity_id": item.get("local_entity_id"),
                "candidate_local_entity_ids": item.get("candidate_local_entity_ids", []),
                "status": AMBIGUOUS if identity_reason == "ENTITY_IDENTITY_AMBIGUOUS" else "CANDIDATE",
                "reason": identity_reason,
            })
        if entity_key is None:
            # Resolve source-local records without treating local labels as
            # cross-source identity proof. These keys can never merge sources.
            entity_type = item.get("entity_type")
            source_id = item.get("source_id")
            candidate_local_id = item.get("local_entity_id")
            record_id = item.get("source_record_id")
            if not entity_type or not source_id:
                continue
            if candidate_local_id:
                entity_key = "source-local:" + _json_key(
                    [entity_type, source_id, str(candidate_local_id)]
                )
            elif record_id:
                entity_key = "source-record:" + _json_key(
                    [entity_type, source_id, str(record_id)]
                )
            else:
                entity_key = "observation:" + str(
                    item.get("observation_id") or _json_key(item)
                )
            identity_reason = identity_reason or "SOURCE_LOCAL_IDENTITY_ONLY"
        field_path = item.get("field_path")
        entity_type = item.get("entity_type")
        if not field_path or not entity_type:
            continue
        key = (entity_key, entity_type, field_path)
        grouped.setdefault(key, []).append(item)
        entity_meta[entity_key] = (entity_type, local_id)

    fields = []
    for (entity_key, entity_type, field_path), items in sorted(grouped.items()):
        local_id = entity_meta[entity_key][1]
        field_result = _field_report(
            entity_key, entity_type, local_id, field_path, items,
            collection_list, relationship_list, eligible_sources, source_registry,
            allow_synthetic=allow_synthetic_evidence,
        )
        if field_path.endswith(".sport") or field_path.endswith(".discipline"):
            chosen_observation = next(
                (obs for obs in items
                 if obs.get("observation_id") in field_result["selected_observation_ids"]),
                items[0] if items else {},
            )
            field_result["discipline_qualification"] = qualify_discipline(
                field_result["value"],
                entity_type=entity_type,
                source_kind=chosen_observation.get("source_kind", "unknown"),
                organization_code=chosen_observation.get("organization_code")
                or chosen_observation.get("organization_scope"),
            )
        fields.append(field_result)

    return {
        "engine": "mma-agenda-offline-resolver",
        "engine_version": "0.1.0",
        "rule_version": "resolver-rules-0.1.0",
        "mode": "simulation_only",
        "side_effects": False,
        "fields": fields,
        "identity_candidates": sorted(
            identity_candidates,
            key=lambda item: (
                str(item.get("entity_type")), str(item.get("source_id")),
                str(item.get("observation_id")),
            ),
        ),
        "relations": _relation_reports(observation_list),
        "event_visibility": _event_visibility(fields),
        "summary": {
            "collection_count": len(collection_list),
            "observation_count": len(observation_list),
            "source_relationship_count": len(relationship_list),
            "identity_registry_entry_count": len(identity_registry_list),
            "field_count": len(fields),
            "resolved_count": sum(item["status"] == RESOLVED for item in fields),
            "conflict_count": sum(item["status"] == CONFLICT for item in fields),
            "ambiguous_identity_count": sum(
                item["status"] == AMBIGUOUS for item in identity_candidates
            ),
            "candidate_identity_count": sum(
                item["status"] == "CANDIDATE" for item in identity_candidates
            ),
            "event_visible_count": sum(
                item["visible"] for item in _event_visibility(fields)
            ),
        },
    }

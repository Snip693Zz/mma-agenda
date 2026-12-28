"""Conservative, provider-neutral qualification of organization/event/fight sport."""
from __future__ import annotations

from typing import Any, Iterable

_OFFICIAL_MMA_ORGANIZATIONS = frozenset({
    "ufc", "pfl", "ares", "hexagone", "hexagone mma", "hexagone_mma"
})
_NON_MMA_LABELS = frozenset({
    "boxing", "kickboxing", "muay thai", "wrestling", "bare knuckle",
    "bare-knuckle", "bare knuckle boxing", "bare-knuckle boxing",
    "bare_knuckle_boxing",
})


def qualify_discipline(
    value: Any,
    *,
    entity_type: str,
    source_kind: str,
    organization_code: str | None = None,
    origin: str | None = None,
    inheritance_evidence: dict[str, Any] | None = None,
    official_mma_organizations: Iterable[str] = _OFFICIAL_MMA_ORGANIZATIONS,
) -> dict[str, Any]:
    """Qualify discipline without assuming unknown or secondary data is MMA.

    The historical MMA-organization shortcut applies only to official event
    and fight observations. It never applies to an organization record.
    Inheritance is accepted only with explicit documentary evidence.
    """
    if not isinstance(entity_type, str) or entity_type not in {"organization", "event", "fight"}:
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "ENTITY_TYPE_NOT_QUALIFIABLE",
        }
    if not isinstance(source_kind, str) or source_kind not in {"official", "secondary"}:
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "SOURCE_KIND_INVALID",
        }

    org = organization_code.strip().casefold() if isinstance(organization_code, str) else ""
    official_mma = (
        source_kind == "official"
        and entity_type in {"event", "fight"}
        and org in {str(item).strip().casefold() for item in official_mma_organizations}
    )

    if value is None or (isinstance(value, str) and not value.strip()):
        if official_mma:
            return {
                "discipline": "MMA",
                "origin": "OFFICIAL_ORGANIZATION_RULE",
                "reason": None,
            }
        return {"discipline": "UNKNOWN", "origin": "NONE", "reason": "DISCIPLINE_UNKNOWN"}

    supplied_origin = origin
    if isinstance(value, dict):
        supplied_origin = value.get("origin", supplied_origin)
        value = value.get("discipline")
    if not isinstance(value, str) or not value.strip():
        if official_mma:
            return {
                "discipline": "MMA",
                "origin": "OFFICIAL_ORGANIZATION_RULE",
                "reason": None,
            }
        return {"discipline": "UNKNOWN", "origin": "NONE", "reason": "DISCIPLINE_UNKNOWN"}

    label = " ".join(
        value.strip().casefold().replace("_", " ").replace("-", " ").split()
    )
    if label in {"mma", "mixed martial arts", "mixed martial art"}:
        discipline = "MMA"
    elif label in _NON_MMA_LABELS:
        discipline = "NON_MMA"
    elif label in {"mixed", "multi discipline", "multidisciplinary"}:
        discipline = "MIXED"
    elif label == "unknown":
        discipline = "UNKNOWN"
    else:
        discipline = "UNKNOWN"

    if supplied_origin is not None and not isinstance(supplied_origin, str):
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "DISCIPLINE_ORIGIN_INVALID",
        }

    explicit_origins = {
        "organization": "EXPLICIT_ORGANIZATION_SPORT",
        "event": "EXPLICIT_EVENT_SPORT",
        "fight": "EXPLICIT_FIGHT_SPORT",
    }
    if (
        supplied_origin in {
            "EXPLICIT_ORGANIZATION_SPORT",
            "EXPLICIT_EVENT_SPORT",
            "EXPLICIT_FIGHT_SPORT",
        }
        and supplied_origin != explicit_origins[entity_type]
    ):
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "DISCIPLINE_ORIGIN_ENTITY_MISMATCH",
        }
    if supplied_origin == "INHERITED_ORGANIZATION_SPORT":
        if entity_type != "fight":
            return {
                "discipline": "UNKNOWN",
                "origin": "NONE",
                "reason": "INHERITANCE_ENTITY_NOT_SUPPORTED",
            }
        proof = inheritance_evidence
        proof_organization = proof.get("organization_code") if isinstance(proof, dict) else None
        if (
            source_kind != "secondary"
            or not isinstance(proof, dict)
            or proof.get("kind") != "organization_scope_sport"
            or not isinstance(proof.get("reference"), str)
            or not proof["reference"].strip()
            or not org
            or not isinstance(proof_organization, str)
            or proof_organization.strip().casefold() != org
        ):
            return {
                "discipline": "UNKNOWN",
                "origin": "NONE",
                "reason": "INHERITANCE_NOT_DOCUMENTED",
            }
    elif (
        supplied_origin == "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED"
        and (entity_type != "fight" or source_kind != "secondary")
    ):
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "EFFECTIVE_ORIGIN_ENTITY_NOT_SUPPORTED",
        }
    elif supplied_origin not in {
        None,
        "NONE",
        "EXPLICIT_ORGANIZATION_SPORT",
        "EXPLICIT_EVENT_SPORT",
        "EXPLICIT_FIGHT_SPORT",
        "INHERITED_ORGANIZATION_SPORT",
        "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED",
        "OFFICIAL_ORGANIZATION_RULE",
    }:
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "DISCIPLINE_ORIGIN_INVALID",
        }

    if (
        source_kind == "secondary"
        and discipline == "MMA"
        and supplied_origin in {None, "NONE"}
    ):
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "SECONDARY_MMA_ORIGIN_REQUIRED",
        }

    if (
        supplied_origin == "OFFICIAL_ORGANIZATION_RULE"
        and not official_mma
    ):
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "OFFICIAL_ORGANIZATION_RULE_NOT_APPLICABLE",
        }
    if discipline == "MIXED" and entity_type == "fight":
        return {
            "discipline": "UNKNOWN",
            "origin": "NONE",
            "reason": "FIGHT_CANNOT_BE_MIXED_DISCIPLINE",
        }

    result_origin = supplied_origin or "NONE"
    reason = "DISCIPLINE_UNKNOWN" if discipline == "UNKNOWN" else None
    if supplied_origin == "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED":
        reason = "DISCIPLINE_ORIGIN_UNDETERMINED"
    if official_mma and discipline == "NON_MMA":
        reason = "OFFICIAL_NON_MMA_CONTRADICTION"
    return {"discipline": discipline, "origin": result_origin, "reason": reason}

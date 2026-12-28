"""Offline adapter from the verified resolver identity registry to event preview links.

The adapter only projects an already verified legacy event identifier into the
previewer's historical-link contract. It does not infer identity or perform I/O.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Iterable
from uuid import UUID

from secondary_event_preview import build_secondary_event_preview

_ALLOWED_BASES = {"stable_external_id_mapping", "verified_provider_relation"}
_ALLOWED_PROOF_KINDS = {
    "provider_attribution", "direct_source_comparison", "synthetic_fixture",
}


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _canonical_uuid(value: Any) -> str | None:
    if not _text(value):
        return None
    try:
        return str(UUID(value.strip()))
    except (ValueError, AttributeError, TypeError):
        return None


def _valid_evidence(evidence: Any, *, allow_synthetic_evidence: bool) -> bool:
    if not isinstance(evidence, dict):
        return False
    if not _text(evidence.get("reference")):
        return False
    kind = evidence.get("kind")
    if not isinstance(kind, str) or kind not in _ALLOWED_PROOF_KINDS:
        return False
    if kind == "synthetic_fixture" and not allow_synthetic_evidence:
        return False
    observed_at = evidence.get("observed_at")
    if observed_at in (None, ""):
        return True
    if not _text(observed_at):
        return False
    try:
        parsed = datetime.fromisoformat(observed_at.replace("Z", "+00:00"))
    except ValueError:
        return False
    return parsed.tzinfo is not None


def historical_event_links_from_identity_registry(
    identity_registry: Iterable[dict[str, Any]],
    *,
    legacy_source_id: str,
    allow_synthetic_evidence: bool = False,
) -> list[dict[str, Any]]:
    """Project verified legacy-event IDs into the preview link contract.

    A registry entry must be an event identity with a canonical UUID, verified
    status, an accepted resolver basis and documented proof. Only the exact
    `legacy_source_id` namespace is considered. No title/date/name matching
    or source lookup is performed. Conflicting links are retained so the
    previewer can block them rather than silently choose one.
    """
    if not _text(legacy_source_id):
        raise ValueError("legacy_source_id doit être une chaîne non vide")
    if isinstance(identity_registry, dict) or not isinstance(identity_registry, (list, tuple)):
        raise ValueError("identity_registry doit être une liste")

    links = []
    for entry in identity_registry:
        if not isinstance(entry, dict):
            continue
        if (
            entry.get("entity_type") != "event"
            or entry.get("status") != "verified"
            or not isinstance(entry.get("basis"), str)
            or entry.get("basis") not in _ALLOWED_BASES
        ):
            continue
        canonical = _canonical_uuid(entry.get("local_entity_id"))
        evidence = entry.get("evidence")
        if canonical is None or not _valid_evidence(
            evidence, allow_synthetic_evidence=allow_synthetic_evidence
        ):
            continue
        external_ids = entry.get("external_ids")
        if not isinstance(external_ids, list):
            continue
        for external in external_ids:
            if not isinstance(external, dict) or external.get("source_id") != legacy_source_id:
                continue
            external_id = external.get("external_id")
            if isinstance(external_id, bool) or not isinstance(external_id, (str, int)):
                continue
            legacy_id = str(external_id).strip()
            if not legacy_id:
                continue
            links.append({
                "canonical_entity_id": canonical,
                "historical_event_id": legacy_id,
                "status": "verified",
                "basis": "explicit_historical_event_id_mapping",
                "evidence": dict(evidence),
            })

    unique = {
        (
            item["canonical_entity_id"],
            item["historical_event_id"],
            item["basis"],
            repr(sorted(item["evidence"].items())),
        ): item
        for item in links
    }
    return [unique[key] for key in sorted(unique)]


def build_secondary_event_preview_from_registry(
    resolution_report: dict[str, Any],
    identity_registry: Iterable[dict[str, Any]],
    reference_events: Iterable[dict[str, Any]],
    *,
    legacy_source_id: str,
    allow_synthetic_evidence: bool = False,
) -> dict[str, Any]:
    """Build the offline preview using only verified registry identity links."""
    links = historical_event_links_from_identity_registry(
        identity_registry,
        legacy_source_id=legacy_source_id,
        allow_synthetic_evidence=allow_synthetic_evidence,
    )
    return build_secondary_event_preview(
        resolution_report,
        links,
        reference_events,
        allow_synthetic_evidence=allow_synthetic_evidence,
    )

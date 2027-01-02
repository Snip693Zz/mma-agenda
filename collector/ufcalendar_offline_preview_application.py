"""Strictly offline application caller for the UFCalendar preview pipeline.

The caller accepts already-materialized context dictionaries. It creates only
in-memory adapters, reuses the existing qualification reader and resolution
coordinator, and returns an aggregate report. It never creates a Supabase
client, reads environment variables, performs network I/O, invokes a writer,
collects provider data, or publishes an agenda.
"""
from copy import deepcopy
import uuid
from types import SimpleNamespace

from collector.ufcalendar_identity_qualification_context import (
    QUALIFICATION_CONTEXT_RPC,
    UFCalendarIdentityQualificationContextReader,
)
from collector.ufcalendar_registry_resolution_coordinator import (
    UFCalendarRegistryResolutionCoordinator,
)
from sources.registry import get_source_registry
from sources.ufcalendar.identity_qualification import qualify_identity_candidates


class _OfflineResolverContextReader:
    """Return one caller-supplied resolver context without external I/O."""

    def __init__(self, context):
        self._context = deepcopy(context)

    def read_resolver_context(self, collection_id):
        actual_id = str(uuid.UUID(str(self._context["collection"]["collection_id"])))
        if actual_id != collection_id:
            raise ValueError("Le contexte de résolution ne correspond pas à la collecte.")
        return deepcopy(self._context)


class _OfflineRpcCall:
    def __init__(self, payload):
        self._payload = deepcopy(payload)

    def execute(self):
        return SimpleNamespace(data=deepcopy(self._payload))


class _OfflineQualificationRpcClient:
    """Minimal in-memory RPC shape used only by the existing contract reader."""

    def __init__(self, payload, collection_id):
        self._payload = deepcopy(payload)
        self._collection_id = collection_id

    def rpc(self, function_name, params):
        if function_name != QUALIFICATION_CONTEXT_RPC:
            raise ValueError("RPC inattendue dans la prévisualisation hors ligne.")
        request_filter = params.get("p_filter") if isinstance(params, dict) else None
        if not isinstance(request_filter, dict):
            raise ValueError("Filtre de qualification absent.")
        if request_filter.get("collection_id") != self._collection_id:
            raise ValueError("La qualification vise une autre collecte.")
        return _OfflineRpcCall(self._payload)


def _reason_counts(rows):
    counts = {}
    for row in rows:
        reason = row.get("reason") if isinstance(row, dict) else None
        if isinstance(reason, str) and reason:
            counts[reason] = counts.get(reason, 0) + 1
    return dict(sorted(counts.items()))


def run_ufcalendar_offline_preview(
    resolver_context,
    qualification_context,
    corroborations,
    *,
    identity_request_id,
    resolution_request_id,
    qualification_request_id,
    decided_at,
):
    """Compose the UFCalendar qualification and resolution path from fixtures.

    Both contexts must be supplied by the caller as in-memory dictionaries.
    Corroborations are explicit evidence inputs; no identity is promoted merely
    because it appears in a UFCalendar observation. The returned report contains
    aggregate counts and reason codes, not fighter names or raw field values.
    """
    if not isinstance(resolver_context, dict) or not isinstance(qualification_context, dict):
        raise ValueError("Les deux contextes hors ligne doivent être des objets.")
    if not isinstance(corroborations, (list, tuple)) or any(
        not isinstance(row, dict) for row in corroborations
    ):
        raise ValueError("corroborations doit être une liste d'objets.")

    resolver_collection = resolver_context.get("collection")
    qualification_collection = qualification_context.get("collection")
    if not isinstance(resolver_collection, dict) or not isinstance(qualification_collection, dict):
        raise ValueError("Les deux contextes doivent contenir une collecte.")
    try:
        collection_id = str(uuid.UUID(str(resolver_collection.get("collection_id"))))
        qualification_collection_id = str(
            uuid.UUID(str(qualification_collection.get("collection_id")))
        )
    except (TypeError, ValueError, AttributeError):
        raise ValueError("Identifiant de collecte invalide.") from None
    if collection_id != qualification_collection_id:
        raise ValueError("Les contextes de résolution et de qualification ne ciblent pas la même collecte.")
    if (
        resolver_collection.get("source_id") != "ufcalendar_rest"
        or resolver_collection.get("source_kind") != "secondary"
        or qualification_collection.get("source_id") != "ufcalendar_rest"
        or qualification_collection.get("source_kind") != "secondary"
    ):
        raise ValueError("La prévisualisation exige une collecte secondaire UFCalendar.")
    observations = resolver_context.get("observations")
    if not isinstance(observations, list):
        raise ValueError("Les observations de résolution doivent être une liste.")

    # The qualification reader is exercised with a local RPC-shaped adapter.
    # No Supabase client, HTTP transport, credentials, or environment is used.
    qualification_rpc = _OfflineQualificationRpcClient(
        qualification_context, collection_id
    )
    qualification_reader = UFCalendarIdentityQualificationContextReader(
        qualification_rpc, source_registry=get_source_registry()
    )
    qualification = qualification_reader.read_qualification_context(collection_id)

    # The current trusted registry exposes ufc_com only for UFC event fields.
    # Fail closed if a supplied identity proof attempts to use it for another
    # entity type or organization; the source is not trusted for fight/fighter
    # identity qualification by this application caller.
    candidates_by_id = {
        candidate["decision_id"]: candidate
        for candidate in qualification["candidates"]
    }
    for proof in corroborations:
        matched_source_id = proof.get("matched_source_id")
        if not isinstance(matched_source_id, str) or matched_source_id.casefold() != "ufc_com":
            raise ValueError("Source de corroboration d'identité non autorisée pour ce pilote.")
        candidate = candidates_by_id.get(proof.get("candidate_decision_id"))
        if (
            candidate is None
            or candidate.get("entity_type") != "event"
            or str(candidate.get("organization_scope", "")).casefold() != "ufc"
            or str(proof.get("matched_organization_scope", "")).casefold() != "ufc"
        ):
            raise ValueError(
                "ufc_com ne peut corroborer que l'identité d'un événement UFC dans ce pilote."
            )

    # Candidate evidence must refer to observations in the exact resolver
    # context being previewed, not merely to another payload for the same UUID.
    resolver_observations_by_id = {
        row.get("observation_id"): row
        for row in observations
        if isinstance(row, dict) and isinstance(row.get("observation_id"), str)
    }
    for candidate in qualification["candidates"]:
        evidence = candidate.get("evidence")
        evidence_ids = evidence.get("observation_ids") if isinstance(evidence, dict) else None
        if not isinstance(evidence_ids, list) or not evidence_ids:
            raise ValueError(
                "Une preuve d'identité ne correspond pas aux observations du contexte de résolution."
            )
        for observation_id in evidence_ids:
            observation = resolver_observations_by_id.get(observation_id)
            if observation is None:
                raise ValueError(
                    "Une preuve d'identité ne correspond pas aux observations du contexte de résolution."
                )
            candidate_scope = str(candidate.get("organization_scope") or "").strip().casefold()
            observation_scope = str(observation.get("organization_scope") or "").strip().casefold()
            if (
                candidate.get("source_id") != observation.get("source_id")
                or candidate.get("entity_type") != observation.get("entity_type")
                or str(candidate.get("external_id")) != str(observation.get("external_id"))
                or candidate_scope != observation_scope
            ):
                raise ValueError(
                    "La clé d'identité candidate ne correspond pas aux observations du contexte de résolution."
                )

    # Existing verified links returned by either context must obey the same
    # narrow UFC.com trust grant as newly supplied corroborations.
    for link in resolver_context.get("identity_links", []):
        if (
            isinstance(link, dict)
            and str(link.get("source_id", "")).casefold() == "ufc_com"
            and (
                link.get("entity_type") != "event"
                or str(link.get("organization_scope", "")).casefold() != "ufc"
            )
        ):
            raise ValueError(
                "Le contexte contient un lien ufc_com hors du périmètre identité événement UFC."
            )
    for link in qualification["verified_official_links"]:
        if (
            str(link.get("source_id", "")).casefold() == "ufc_com"
            and (
                link.get("entity_type") != "event"
                or str(link.get("organization_scope", "")).casefold() != "ufc"
            )
        ):
            raise ValueError(
                "Le contexte officiel contient un lien ufc_com hors du périmètre identité événement UFC."
            )

    # First prepare the source-scoped candidate identities. This remains an
    # in-memory plan; no persistence method is called.
    candidate_coordinator = UFCalendarRegistryResolutionCoordinator(
        _OfflineResolverContextReader(resolver_context)
    )
    candidate_plan = candidate_coordinator.prepare(
        collection_id,
        identity_request_id=identity_request_id,
        resolution_request_id=resolution_request_id,
        decided_at=decided_at,
    )

    qualified = qualify_identity_candidates(
        qualification["candidates"],
        list(corroborations),
        canonical_entities=qualification["canonical_entities"],
        verified_official_links=qualification["verified_official_links"],
        source_lineages=qualification["source_lineages"],
        official_source_ids=qualification["official_source_ids"],
        request_id=qualification_request_id,
        decided_at=decided_at,
    )

    # Feed only independently qualified, verified UFCalendar identity links
    # into a second in-memory resolution pass. Existing conflicting verified
    # mappings fail closed; an identical mapping is not duplicated.
    resolution_context = deepcopy(resolver_context)
    resolution_identity_links = resolution_context.setdefault("identity_links", [])
    if not isinstance(resolution_identity_links, list):
        raise ValueError("Les liens d'identité du contexte de résolution sont invalides.")
    for verified_link in qualified.get("identity_links", []):
        if not isinstance(verified_link, dict) or verified_link.get("status") != "verified":
            raise ValueError("La qualification a produit un lien d'identité invalide.")
        identity_key = (
            verified_link.get("source_id"),
            verified_link.get("entity_type"),
            str(verified_link.get("organization_scope") or "").strip().casefold(),
            str(verified_link.get("external_id")),
        )
        matching_links = [
            row for row in resolution_identity_links
            if isinstance(row, dict)
            and (
                row.get("source_id"),
                row.get("entity_type"),
                str(row.get("organization_scope") or "").strip().casefold(),
                str(row.get("external_id")),
            ) == identity_key
            and row.get("status") == "verified"
        ]
        if any(
            row.get("canonical_entity_id") != verified_link.get("canonical_entity_id")
            for row in matching_links
        ):
            raise ValueError(
                "Une identité UFCalendar déjà vérifiée pointe vers une autre entité canonique."
            )
        if not matching_links:
            resolution_identity_links.append(deepcopy(verified_link))

    # The second prepare pass now resolves observations using the verified
    # identity links produced above. Its candidate diagnostics are not used as
    # a substitute for the first candidate pass.
    resolution_coordinator = UFCalendarRegistryResolutionCoordinator(
        _OfflineResolverContextReader(resolution_context)
    )
    resolution_plan = resolution_coordinator.prepare(
        collection_id,
        identity_request_id=identity_request_id,
        resolution_request_id=resolution_request_id,
        decided_at=decided_at,
    )

    candidate_identity_batch = candidate_plan.get("identity_batch")
    identity_links = (
        candidate_identity_batch.get("identity_links", [])
        if isinstance(candidate_identity_batch, dict) else []
    )
    resolution_records = resolution_plan["resolution_records"]
    resolution_decisions = resolution_records.get("decisions", [])
    resolution_skipped = resolution_records.get("skipped", [])
    qualification_skipped = qualified.get("skipped", [])

    return {
        "status": "preview_ready",
        "mode": "offline_only",
        "collection": {
            "collection_id": collection_id,
            "source_id": "ufcalendar_rest",
            "source_kind": "secondary",
            "organizations": list(
                (resolver_collection.get("scope") or {}).get("organizations", [])
            ),
        },
        "counts": {
            "observations": len(observations),
            "candidate_identity_links_in_context": len(qualification["candidates"]),
            "candidate_identity_links_prepared": len(identity_links),
            "resolution_decisions_prepared": len(resolution_decisions),
            "resolution_decisions_skipped": len(resolution_skipped),
            "verified_identity_links_prepared": len(qualified.get("identity_links", [])),
            "verified_identity_links_applied_to_resolution": len(qualified.get("identity_links", [])),
            "identity_qualification_skipped": len(qualification_skipped),
        },
        "diagnostics": {
            "resolution_skip_reasons": _reason_counts(resolution_skipped),
            "identity_qualification_skip_reasons": _reason_counts(qualification_skipped),
        },
        "effects": {
            "external_calls": 0,
            "supabase_rpc_calls": 0,
            "database_reads": 0,
            "database_writes": 0,
            "identity_writer_calls": 0,
            "resolution_writer_calls": 0,
            "provider_collection": False,
            "publication": False,
        },
    }


__all__ = ["run_ufcalendar_offline_preview"]

"""Explicit RPC writer for immutable field-level resolution decisions.

The caller injects an already configured Supabase/PostgREST client and must
explicitly call record_resolution_batch(). Import and initialization perform
no environment lookup, client construction, network request, or write.
"""
from datetime import datetime
import json
import re
import uuid

from .registry_writer import RegistryWriteError


RESOLUTION_RPC_NAME = "record_resolution_batch_v1"
_DECISION_KEYS = frozenset({
    "decision_id", "canonical_entity_id", "field_path", "status",
    "reliability", "resolved_value", "reason_codes", "rule_version",
    "decided_at", "supersedes_decision_id",
})
_LINK_KEYS = frozenset({
    "decision_id", "observation_id", "relation", "position",
})
_DECISION_STATUSES = frozenset({
    "RESOLVED", "CONFLICT", "AMBIGUOUS", "UNKNOWN", "NOT_ELIGIBLE",
})
_RELIABILITIES = frozenset({
    "OFFICIAL", "CONFIRMED", "NON_OFFICIAL_TO_CONFIRM",
})
_RFC3339 = re.compile(
    r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}"
    r"(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})$"
)


def _uuid(value, label):
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("%s doit être un UUID valide." % label) from None


def _text(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError("%s doit être une chaîne non vide." % label)
    return value.strip()


def _timestamp(value, label):
    if not isinstance(value, str) or not _RFC3339.fullmatch(value):
        raise ValueError("%s doit être un horodatage RFC 3339 avec fuseau." % label)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("%s doit être un horodatage valide." % label) from None
    if parsed.utcoffset() is None:
        raise ValueError("%s doit inclure un fuseau horaire." % label)
    return value


def build_resolution_rpc_batch(records, *, request_id):
    """Wrap prepared Phase 3 records in the exact resolution RPC envelope."""
    if not isinstance(records, dict) or set(records) != {
        "decisions", "decision_observations", "skipped"
    }:
        raise ValueError(
            "Les enregistrements doivent contenir uniquement decisions, "
            "decision_observations et skipped."
        )
    decisions = records.get("decisions")
    links = records.get("decision_observations")
    skipped = records.get("skipped")
    if not isinstance(decisions, list) or not isinstance(links, list) or not isinstance(skipped, list):
        raise ValueError("Les décisions, liens et éléments ignorés doivent être des listes.")
    if not decisions:
        raise ValueError("Aucune décision de résolution persistable dans le lot.")
    return {
        "request_id": _uuid(request_id, "request_id"),
        "decisions": [dict(row) if isinstance(row, dict) else row for row in decisions],
        "decision_observations": [
            dict(row) if isinstance(row, dict) else row for row in links
        ],
    }


class SupabaseResolutionRegistryWriter:
    """Explicit, validated adapter for record_resolution_batch_v1."""

    def __init__(self, client, *, rpc_client=None):
        if client is None:
            raise ValueError("Un client Supabase compatible est obligatoire.")
        candidate = rpc_client if rpc_client is not None else getattr(client, "postgrest", None)
        if candidate is None or not callable(getattr(candidate, "rpc", None)):
            candidate = client
        if not callable(getattr(candidate, "rpc", None)):
            raise ValueError("Un client Supabase compatible est obligatoire.")
        self._rpc_client = candidate

    @staticmethod
    def _validate_batch(batch):
        if not isinstance(batch, dict) or set(batch) != {
            "request_id", "decisions", "decision_observations"
        }:
            raise ValueError(
                "Le lot doit contenir exactement request_id, decisions et decision_observations."
            )
        request_id = _uuid(batch.get("request_id"), "request_id")
        decisions = batch.get("decisions")
        links = batch.get("decision_observations")
        if not isinstance(decisions, list) or not isinstance(links, list):
            raise ValueError("decisions et decision_observations doivent être des listes.")
        if not decisions:
            raise ValueError("Le lot de résolution doit contenir au moins une décision.")
        if any(not isinstance(row, dict) for row in decisions):
            raise ValueError("decisions doit contenir uniquement des objets.")
        if any(not isinstance(row, dict) for row in links):
            raise ValueError("decision_observations doit contenir uniquement des objets.")

        decision_ids = set()
        entity_fields = set()
        for index, row in enumerate(decisions):
            label = "decisions[%d]" % index
            if set(row) != _DECISION_KEYS:
                raise ValueError("%s contient des clés manquantes ou inattendues." % label)
            decision_id = _uuid(row.get("decision_id"), label + ".decision_id")
            canonical_id = _uuid(row.get("canonical_entity_id"), label + ".canonical_entity_id")
            if decision_id in decision_ids:
                raise ValueError("decision_id dupliqué dans le lot.")
            decision_ids.add(decision_id)
            field_path = _text(row.get("field_path"), label + ".field_path")
            entity_field = (canonical_id, field_path)
            if entity_field in entity_fields:
                raise ValueError("Plusieurs décisions du lot ciblent la même entité et le même champ.")
            entity_fields.add(entity_field)

            status = row.get("status")
            if not isinstance(status, str) or status not in _DECISION_STATUSES:
                raise ValueError("%s.status invalide." % label)
            reliability = row.get("reliability")
            resolved_value = row.get("resolved_value")
            if status == "RESOLVED":
                if not isinstance(reliability, str) or reliability not in _RELIABILITIES:
                    raise ValueError("%s.reliability invalide pour une décision résolue." % label)
                if resolved_value is None:
                    raise ValueError("%s.resolved_value est obligatoire pour RESOLVED." % label)
            elif reliability is not None or resolved_value is not None:
                raise ValueError(
                    "%s ne peut porter ni fiabilité ni valeur résolue si son statut n'est pas RESOLVED."
                    % label
                )

            reasons = row.get("reason_codes")
            if (
                not isinstance(reasons, list) or not reasons
                or any(not isinstance(value, str) or not value.strip() for value in reasons)
            ):
                raise ValueError("%s.reason_codes doit contenir au moins un code non vide." % label)
            _text(row.get("rule_version"), label + ".rule_version")
            _timestamp(row.get("decided_at"), label + ".decided_at")
            supersedes = row.get("supersedes_decision_id")
            if supersedes is not None:
                supersedes_id = _uuid(supersedes, label + ".supersedes_decision_id")
                if supersedes_id == decision_id:
                    raise ValueError("%s ne peut pas se remplacer elle-même." % label)

        link_keys = set()
        link_positions = set()
        selected_by_decision = {decision_id: 0 for decision_id in decision_ids}
        status_by_decision = {
            _uuid(row["decision_id"], "decision_id"): row["status"] for row in decisions
        }
        for index, row in enumerate(links):
            label = "decision_observations[%d]" % index
            if set(row) != _LINK_KEYS:
                raise ValueError("%s contient des clés manquantes ou inattendues." % label)
            decision_id = _uuid(row.get("decision_id"), label + ".decision_id")
            if decision_id not in decision_ids:
                raise ValueError("%s référence une décision absente du lot." % label)
            observation_id = _text(row.get("observation_id"), label + ".observation_id")
            relation = row.get("relation")
            if not isinstance(relation, str) or relation not in {"selected", "alternative"}:
                raise ValueError("%s.relation doit être selected ou alternative." % label)
            position = row.get("position")
            if type(position) is not int or position < 1:
                raise ValueError("%s.position doit être un entier positif." % label)
            key = (decision_id, observation_id)
            position_key = (decision_id, relation, position)
            if key in link_keys:
                raise ValueError("Une observation ne peut être liée deux fois à la même décision.")
            if position_key in link_positions:
                raise ValueError("Une position de preuve est dupliquée pour une décision.")
            link_keys.add(key)
            link_positions.add(position_key)
            if relation == "selected":
                if status_by_decision[decision_id] != "RESOLVED":
                    raise ValueError("Une décision non résolue ne peut avoir de preuve selected.")
                selected_by_decision[decision_id] += 1

        for decision_id, count in selected_by_decision.items():
            if status_by_decision[decision_id] == "RESOLVED" and count == 0:
                raise ValueError("Toute décision RESOLVED doit avoir au moins une observation selected.")

        try:
            json.dumps(batch, ensure_ascii=False, allow_nan=False)
        except (TypeError, ValueError):
            raise ValueError("Le lot de résolution doit être sérialisable en JSON strict.") from None
        return request_id, len(decisions), len(links)

    def record_resolution_batch(self, batch):
        """Call record_resolution_batch_v1 once; callers own the explicit write decision."""
        request_id, decision_count, link_count = self._validate_batch(batch)
        try:
            response = self._rpc_client.rpc(
                RESOLUTION_RPC_NAME, {"p_batch": batch}
            ).execute()
        except Exception:
            # Never expose SDK errors that may contain request metadata or credentials.
            raise RegistryWriteError(
                "Échec de l'écriture des décisions de résolution dans le registre Supabase."
            ) from None
        payload = getattr(response, "data", None)
        if not isinstance(payload, dict):
            raise RegistryWriteError("Accusé de réception des décisions de résolution invalide.")
        try:
            returned_request_id = _uuid(payload.get("request_id"), "request_id")
        except ValueError:
            raise RegistryWriteError(
                "Accusé de réception des décisions de résolution invalide."
            ) from None
        if (
            not isinstance(payload.get("status"), str)
            or payload.get("status") not in {"recorded", "already_recorded"}
            or returned_request_id != request_id
            or type(payload.get("decisions")) is not int
            or payload["decisions"] != decision_count
            or type(payload.get("decision_observations")) is not int
            or payload["decision_observations"] != link_count
        ):
            raise RegistryWriteError(
                "Accusé de réception des décisions de résolution incohérent."
            )
        return dict(payload)

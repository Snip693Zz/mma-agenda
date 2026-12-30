"""Explicit RPC writer for the private common source-observation registry.

The caller must inject an already configured Supabase/PostgREST client and
explicitly call record_source_batch(). This module performs no environment
lookup, client construction, network request, or write during import/init.
"""
import json
import uuid

from .persistence import _UFCALENDAR_IDENTITY_NAMESPACE


RPC_NAME = "record_source_batch_v1"


class RegistryWriteError(RuntimeError):
    """The registry write failed or returned an invalid acknowledgement."""


class SupabaseSourceRegistryWriter:
    """Small explicit adapter for the append-only Phase 1 registry RPC."""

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
        if not isinstance(batch, dict) or set(batch) != {"collection", "observations"}:
            raise ValueError("Le lot doit contenir uniquement collection et observations.")
        collection = batch.get("collection")
        observations = batch.get("observations")
        if not isinstance(collection, dict) or not isinstance(observations, list):
            raise ValueError("Le lot doit contenir une collecte et une liste d'observations.")
        try:
            collection_id = str(uuid.UUID(str(collection.get("collection_id"))))
        except (TypeError, ValueError, AttributeError):
            raise ValueError("collection_id doit être un UUID valide.") from None
        seen = set()
        for index, row in enumerate(observations):
            if not isinstance(row, dict):
                raise ValueError("observations[%d] doit être un objet." % index)
            if row.get("collection_id") != collection_id:
                raise ValueError("Une observation ne correspond pas à la collecte.")
            observation_id = row.get("observation_id")
            if not isinstance(observation_id, str) or not observation_id.strip():
                raise ValueError("Une observation ne possède pas d'identifiant.")
            if observation_id in seen:
                raise ValueError("Identifiant d'observation dupliqué.")
            seen.add(observation_id)
            for key in ("source_id", "source_kind", "contract_version"):
                if row.get(key) != collection.get(key):
                    raise ValueError("Métadonnées source incohérentes dans le lot.")
        return collection_id, len(observations)

    def record_source_batch(self, batch):
        """Call record_source_batch_v1 once; callers own the explicit write decision."""
        collection_id, observation_count = self._validate_batch(batch)
        try:
            response = self._rpc_client.rpc(
                RPC_NAME, {"p_batch": batch}
            ).execute()
        except Exception:
            # Do not leak request headers, URLs, or credentials from SDK errors.
            raise RegistryWriteError("Échec de l'écriture du lot dans le registre Supabase.") from None
        payload = getattr(response, "data", None)
        if not isinstance(payload, dict):
            raise RegistryWriteError("Accusé de réception du registre invalide.")
        try:
            returned_collection_id = str(uuid.UUID(str(payload.get("collection_id"))))
        except (TypeError, ValueError, AttributeError):
            raise RegistryWriteError("Accusé de réception du registre invalide.") from None
        if (
            payload.get("status") not in {"recorded", "already_recorded"}
            or returned_collection_id != collection_id
            or type(payload.get("observations")) is not int
            or payload["observations"] != observation_count
        ):
            raise RegistryWriteError("Accusé de réception du registre incohérent.")
        return dict(payload)


IDENTITY_RPC_NAME = "record_identity_batch_v1"
_IDENTITY_ENTITY_TYPES = frozenset({"organization", "event", "card", "fight"})
_UFCALENDAR_IDENTITY_SCOPES = frozenset({"ufc", "pfl"})
_IDENTITY_LINK_KEYS = frozenset({
    "decision_id", "source_id", "entity_type", "external_id", "organization_scope",
    "canonical_entity_id", "status", "basis", "evidence", "rule_version",
    "redirect_target_source_id", "redirect_target_external_id",
    "redirect_target_organization_scope", "decided_at", "supersedes_decision_id",
})


class SupabaseIdentityRegistryWriter:
    """Explicit, candidate-only adapter for record_identity_batch_v1."""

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
        expected = {"request_id", "entities", "identity_links", "source_lineages"}
        if not isinstance(batch, dict) or set(batch) != expected:
            raise ValueError("Le lot d'identités doit contenir exactement request_id, entities, identity_links et source_lineages.")
        try:
            request_id = str(uuid.UUID(str(batch.get("request_id"))))
        except (TypeError, ValueError, AttributeError):
            raise ValueError("request_id doit être un UUID valide.") from None

        for key in ("entities", "identity_links", "source_lineages"):
            if not isinstance(batch.get(key), list):
                raise ValueError("%s doit être une liste." % key)
            if any(not isinstance(row, dict) for row in batch[key]):
                raise ValueError("%s doit contenir uniquement des objets." % key)
        if batch["source_lineages"]:
            raise ValueError("Le writer candidat UFCalendar ne crée aucune lignée de source.")
        if not batch["entities"] or not batch["identity_links"]:
            raise ValueError("Le lot d'identités doit contenir au moins une entité et un lien d'identité.")

        entity_types_by_id = {}
        for index, row in enumerate(batch["entities"]):
            if set(row) != {"id", "entity_type"}:
                raise ValueError("entities[%d] contient des clés inattendues." % index)
            try:
                entity_id = str(uuid.UUID(str(row.get("id"))))
            except (TypeError, ValueError, AttributeError):
                raise ValueError("entities[%d].id doit être un UUID valide." % index) from None
            entity_type = row.get("entity_type")
            if not isinstance(entity_type, str) or entity_type not in _IDENTITY_ENTITY_TYPES:
                raise ValueError("entities[%d].entity_type invalide ou hors du périmètre pilote." % index)
            if entity_id in entity_types_by_id:
                raise ValueError("Identifiant canonique dupliqué dans entities.")
            entity_types_by_id[entity_id] = entity_type

        decision_ids = set()
        identity_keys = set()
        linked_entity_ids = set()
        request_namespace = uuid.UUID(request_id)
        for index, row in enumerate(batch["identity_links"]):
            if set(row) - _IDENTITY_LINK_KEYS:
                raise ValueError("identity_links[%d] contient des clés inattendues." % index)
            required = {
                "decision_id", "source_id", "entity_type", "external_id",
                "canonical_entity_id", "status", "basis", "evidence",
                "rule_version", "decided_at",
            }
            if not required.issubset(row):
                raise ValueError("identity_links[%d] est incomplet." % index)

            parsed_ids = {}
            for key in ("decision_id", "canonical_entity_id"):
                try:
                    parsed_ids[key] = str(uuid.UUID(str(row.get(key))))
                except (TypeError, ValueError, AttributeError):
                    raise ValueError("identity_links[%d].%s doit être un UUID valide." % (index, key)) from None
            if parsed_ids["decision_id"] in decision_ids:
                raise ValueError("Identifiant de décision dupliqué.")
            decision_ids.add(parsed_ids["decision_id"])

            for key in ("source_id", "external_id", "basis", "rule_version", "decided_at"):
                if not isinstance(row.get(key), str) or not row[key].strip():
                    raise ValueError("identity_links[%d].%s doit être une chaîne non vide." % (index, key))
            if row["source_id"] != "ufcalendar_rest":
                raise ValueError("identity_links[%d].source_id est hors du pilote UFCalendar." % index)
            if row["basis"] != "provider_stable_identifier_candidate":
                raise ValueError("identity_links[%d].basis doit rester une candidature d'identifiant fournisseur." % index)

            entity_type = row.get("entity_type")
            if entity_type == "fighter":
                raise ValueError("Les identités de combattants restent bloquées tant que la portée des IDs UFCalendar n'est pas confirmée.")
            if not isinstance(entity_type, str) or entity_type not in _IDENTITY_ENTITY_TYPES:
                raise ValueError("identity_links[%d].entity_type invalide ou hors du périmètre pilote." % index)
            if row.get("status") != "candidate":
                raise ValueError("identity_links[%d].status doit rester candidate dans le pilote UFCalendar." % index)
            scope = row.get("organization_scope")
            if not isinstance(scope, str) or scope.strip().casefold() not in _UFCALENDAR_IDENTITY_SCOPES:
                raise ValueError("identity_links[%d].organization_scope est hors du pilote UFC/PFL." % index)
            if parsed_ids["canonical_entity_id"] not in entity_types_by_id or entity_types_by_id[parsed_ids["canonical_entity_id"]] != entity_type:
                raise ValueError("identity_links[%d] ne référence pas une entité candidate du même type dans le lot." % index)
            linked_entity_ids.add(parsed_ids["canonical_entity_id"])

            if any(row.get(key) is not None for key in (
                "supersedes_decision_id", "redirect_target_source_id",
                "redirect_target_external_id", "redirect_target_organization_scope",
            )):
                raise ValueError("Un candidat UFCalendar ne peut ni rediriger ni remplacer une décision antérieure.")

            evidence = row.get("evidence")
            if not isinstance(evidence, dict):
                raise ValueError("identity_links[%d].evidence doit être un objet." % index)
            if (
                evidence.get("kind") != "source_record_observation"
                or not isinstance(evidence.get("reference"), str)
                or not evidence["reference"].strip()
                or evidence.get("source_id") != row["source_id"]
                or evidence.get("external_id") != row["external_id"]
                or evidence.get("organization_scope") != scope.strip().casefold()
                or not isinstance(evidence.get("observation_ids"), list)
                or not evidence["observation_ids"]
                or any(not isinstance(value, str) or not value.strip() for value in evidence["observation_ids"])
                or not isinstance(evidence.get("references"), list)
                or not evidence["references"]
                or evidence["reference"] not in evidence["references"]
                or any(not isinstance(value, str) or not value.strip() for value in evidence["references"])
            ):
                raise ValueError("identity_links[%d].evidence doit rester une observation source cohérente et non vérifiante." % index)

            key = (entity_type, row["source_id"], scope.strip().casefold(), row["external_id"])
            if key in identity_keys:
                raise ValueError("Clé d'identité source dupliquée dans le lot.")
            identity_keys.add(key)
            key_text = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
            expected_entity_id = str(uuid.uuid5(_UFCALENDAR_IDENTITY_NAMESPACE, key_text))
            expected_decision_id = str(uuid.uuid5(request_namespace, "candidate|" + key_text))
            if parsed_ids["canonical_entity_id"] != expected_entity_id:
                raise ValueError("canonical_entity_id ne correspond pas à la clé source déterministe.")
            if parsed_ids["decision_id"] != expected_decision_id:
                raise ValueError("decision_id ne correspond pas au request_id et à la clé source.")

        if set(entity_types_by_id) != linked_entity_ids:
            raise ValueError("Chaque entité candidate doit être reliée à un unique candidat du lot.")

        return request_id, {
            "entities": len(batch["entities"]),
            "identity_links": len(batch["identity_links"]),
            "source_lineages": 0,
        }

    def record_identity_batch(self, batch):
        """Call record_identity_batch_v1 once; callers own the explicit write decision."""
        request_id, counts = self._validate_batch(batch)
        try:
            response = self._rpc_client.rpc(
                IDENTITY_RPC_NAME, {"p_batch": batch}
            ).execute()
        except Exception:
            # Do not leak request headers, URLs, or credentials from SDK errors.
            raise RegistryWriteError("Échec de l'écriture des identités dans le registre Supabase.") from None
        payload = getattr(response, "data", None)
        if not isinstance(payload, dict):
            raise RegistryWriteError("Accusé de réception des identités invalide.")
        try:
            returned_request_id = str(uuid.UUID(str(payload.get("request_id"))))
        except (TypeError, ValueError, AttributeError):
            raise RegistryWriteError("Accusé de réception des identités invalide.") from None
        if (
            payload.get("status") not in {"recorded", "already_recorded"}
            or returned_request_id != request_id
            or any(type(payload.get(key)) is not int or payload[key] != value for key, value in counts.items())
        ):
            raise RegistryWriteError("Accusé de réception des identités incohérent.")
        return dict(payload)

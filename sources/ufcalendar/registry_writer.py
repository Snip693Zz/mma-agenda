"""Explicit RPC writer for the private common source-observation registry.

The caller must inject an already configured Supabase/PostgREST client and
explicitly call record_source_batch(). This module performs no environment
lookup, client construction, network request, or write during import/init.
"""
import uuid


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

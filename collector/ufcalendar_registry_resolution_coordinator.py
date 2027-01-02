"""Explicit coordinator for UFCalendar registry reads and offline resolution.

This module never creates a Supabase client or reads environment variables.
Preparing a plan is read-only from the coordinator's perspective (the injected
reader may create its documented temporary immutable snapshot). Candidate
identity writes require a separate explicit method call and an injected writer.
Resolution decision writes require a separate explicit method call and an injected writer.
"""
from datetime import datetime, timezone
import hashlib
import json

from collector.multisource_resolver import resolve_observations
from sources.ufcalendar.persistence import (
    build_identity_records,
    build_identity_rpc_batch,
    build_resolution_records,
    resolver_inputs_from_registry,
)
from sources.ufcalendar.resolution_writer import build_resolution_rpc_batch



class RegistryPipelineError(RuntimeError):
    """The registry context could not be converted into a safe resolution plan."""


class UFCalendarRegistryResolutionCoordinator:
    """Compose existing registry adapters without implicit network or write actions."""

    def __init__(self, reader, *, identity_writer=None, resolution_writer=None):
        if reader is None or not callable(getattr(reader, "read_resolver_context", None)):
            raise ValueError("Un lecteur de registre compatible est obligatoire.")
        if identity_writer is not None and not callable(
            getattr(identity_writer, "record_identity_batch", None)
        ):
            raise ValueError("Le writer d'identités est invalide.")
        if resolution_writer is not None and not callable(
            getattr(resolution_writer, "record_resolution_batch", None)
        ):
            raise ValueError("Le writer de décisions de résolution est invalide.")
        self._reader = reader
        self._identity_writer = identity_writer
        self._resolution_writer = resolution_writer
        # Bind each prepared plan object to the exact batches it produced.
        self._prepared_identity_batch_digests = {}
        self._prepared_resolution_batch_digests = {}

    def prepare(
        self,
        collection_id,
        *,
        identity_request_id,
        resolution_request_id,
        decided_at=None,
    ):
        """Read one immutable context and prepare identity/resolution batches only."""
        timestamp = decided_at or datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")
        context = self._reader.read_resolver_context(collection_id)
        if not isinstance(context, dict):
            raise RegistryPipelineError("Le lecteur n'a pas retourné un contexte objet.")
        collection = context.get("collection")
        observations = context.get("observations")
        if not isinstance(collection, dict) or not isinstance(observations, list):
            raise RegistryPipelineError("Le contexte ne contient pas la collecte et ses observations.")
        try:
            resolver_inputs = resolver_inputs_from_registry(
                [collection],
                observations,
                context.get("identity_links", []),
                context.get("source_lineages", []),
            )
            resolution = resolve_observations(**resolver_inputs)
            identity_candidates = build_identity_records(
                resolver_inputs["observations"],
                decided_at=timestamp,
                request_id=identity_request_id,
                existing_identity_rows=context.get("identity_links", []),
            )
            identity_batch = None
            if identity_candidates["entities"]:
                identity_batch = build_identity_rpc_batch(
                    identity_candidates, request_id=identity_request_id
                )
            resolution_records = build_resolution_records(
                resolution,
                decided_at=timestamp,
                request_id=resolution_request_id,
            )
            resolution_batch = (
                build_resolution_rpc_batch(
                    resolution_records, request_id=resolution_request_id
                )
                if resolution_records["decisions"] else None
            )
        except (TypeError, ValueError, KeyError) as error:
            raise RegistryPipelineError(
                "Le contexte du registre ne respecte pas le contrat de résolution."
            ) from error

        plan = {
            "collection_id": collection.get("collection_id"),
            "resolution": resolution,
            "identity_candidates": identity_candidates,
            "identity_batch": identity_batch,
            "resolution_records": resolution_records,
            "resolution_batch": resolution_batch,
            "write_performed": False,
            "identity_write_performed": False,
            "resolution_write_performed": False,
            "publication_performed": False,
            "limitations": [
                "Les liens d'identité préparés restent candidate et ne constituent jamais une preuve verified.",
                "Les identités de combattants restent exclues du pilote.",
                "Les décisions de résolution sans local_entity_id vérifié sont écartées.",
                "Aucune décision de résolution n'est persistée pendant prepare(); une méthode explicite et un writer injecté sont requis.",
                "Le lecteur Supabase peut créer un snapshot privé temporaire.",
            ],
        }
        if identity_batch is not None:
            self._prepared_identity_batch_digests[id(plan)] = self._identity_batch_digest(
                identity_batch
            )
        if resolution_batch is not None:
            self._prepared_resolution_batch_digests[id(plan)] = self._identity_batch_digest(
                resolution_batch
            )
        return plan

    @staticmethod
    def _identity_batch_digest(batch):
        """Return a stable digest for the exact prepared RPC payload."""
        try:
            serialized = json.dumps(
                batch,
                sort_keys=True,
                separators=(",", ":"),
                ensure_ascii=False,
                allow_nan=False,
            )
        except (TypeError, ValueError) as error:
            raise RegistryPipelineError(
                "Le lot d'identités ne peut pas être vérifié de manière déterministe."
            ) from error
        return hashlib.sha256(serialized.encode("utf-8")).hexdigest()

    def persist_identity_candidates(self, plan):
        """Persist only the unchanged candidate batch produced by this instance."""
        if self._identity_writer is None:
            raise RegistryPipelineError("Aucun writer d'identités n'a été injecté.")
        if not isinstance(plan, dict) or not isinstance(plan.get("identity_batch"), dict):
            raise RegistryPipelineError("Le plan ne contient aucun lot d'identités admissible.")

        expected_digest = self._prepared_identity_batch_digests.get(id(plan))
        if expected_digest is None:
            raise RegistryPipelineError(
                "Le plan n'a pas été préparé par cette instance du coordinateur."
            )

        batch = plan["identity_batch"]
        if self._identity_batch_digest(batch) != expected_digest:
            raise RegistryPipelineError(
                "Le lot d'identités a été modifié depuis sa préparation ; écriture refusée."
            )
        links = batch.get("identity_links")
        if not isinstance(links, list) or not links or any(
            not isinstance(row, dict) or row.get("status") != "candidate"
            for row in links
        ):
            raise RegistryPipelineError("Seuls des liens d'identité candidate valides sont autorisés.")

        receipt = self._identity_writer.record_identity_batch(batch)
        self._prepared_identity_batch_digests.pop(id(plan), None)
        plan["identity_write_performed"] = True
        plan["write_performed"] = True
        return receipt

    def persist_resolution_decisions(self, plan):
        """Persist only the unchanged resolution batch produced by this instance."""
        if self._resolution_writer is None:
            raise RegistryPipelineError("Aucun writer de décisions de résolution n'a été injecté.")
        if not isinstance(plan, dict) or not isinstance(plan.get("resolution_batch"), dict):
            raise RegistryPipelineError("Le plan ne contient aucun lot de décisions admissible.")

        expected_digest = self._prepared_resolution_batch_digests.get(id(plan))
        if expected_digest is None:
            raise RegistryPipelineError(
                "Le plan n'a pas été préparé par cette instance du coordinateur."
            )

        batch = plan["resolution_batch"]
        if self._identity_batch_digest(batch) != expected_digest:
            raise RegistryPipelineError(
                "Le lot de décisions a été modifié depuis sa préparation ; écriture refusée."
            )
        decisions = batch.get("decisions")
        if not isinstance(decisions, list) or not decisions:
            raise RegistryPipelineError("Aucune décision persistable dans le lot préparé.")

        receipt = self._resolution_writer.record_resolution_batch(batch)
        self._prepared_resolution_batch_digests.pop(id(plan), None)
        plan["resolution_write_performed"] = True
        plan["write_performed"] = True
        return receipt

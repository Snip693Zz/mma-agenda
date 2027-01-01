"""Explicit persistence of a freshly collected UFCalendar report.

The provider collector remains database-free. This adapter accepts only the
canonical source batch embedded in a fresh report and persists it only when
the manually dispatched workflow explicitly requests it.
"""
import argparse
import hashlib
import json
import os
from pathlib import Path

from sources.ufcalendar.registry_writer import SupabaseSourceRegistryWriter
from collector.ufcalendar_archived_registry_persist import persist_and_verify

MAX_REPORT_BYTES = 2_000_000
MAX_BATCH_OBSERVATIONS = 500
ALLOWED_COLLECTION_STATUSES = {"complete", "partial", "empty"}


class DynamicReportError(ValueError):
    """The live collection report cannot safely be persisted."""


def build_batch_from_report(report):
    """Validate and extract the canonical batch from a fresh report."""
    if not isinstance(report, dict):
        raise DynamicReportError("Le rapport doit être un objet JSON.")
    if (
        report.get("pilot") != "ufcalendar_rest"
        or report.get("source_kind") != "secondary"
        or report.get("database_writes") is not False
        or report.get("automatic_publication") is not False
    ):
        raise DynamicReportError("Le rapport ne respecte pas le contrat du pilote UFCalendar sans effet métier.")

    ufcalendar = report.get("ufcalendar")
    if not isinstance(ufcalendar, dict):
        raise DynamicReportError("La section UFCalendar est absente.")
    collection_status = ufcalendar.get("collection_status")
    if collection_status not in ALLOWED_COLLECTION_STATUSES:
        raise DynamicReportError("Une collecte en échec ou de statut inconnu ne peut pas être persistée.")

    batch = ufcalendar.get("source_batch_preview")
    if not isinstance(batch, dict) or set(batch) != {"collection", "observations"}:
        raise DynamicReportError("Le lot canonique de la collecte est absent ou invalide.")

    collection = batch.get("collection")
    observations = batch.get("observations")
    if not isinstance(collection, dict) or not isinstance(observations, list):
        raise DynamicReportError("Le lot canonique doit contenir une collecte et une liste d'observations.")
    if not 1 <= len(observations) <= MAX_BATCH_OBSERVATIONS:
        raise DynamicReportError("Le nombre d'observations est vide ou dépasse la limite autorisée.")

    expected_status = "partial" if collection_status == "partial" else "success"
    if (
        collection.get("source_id") != "ufcalendar_rest"
        or collection.get("source_kind") != "secondary"
        or collection.get("contract_version") != "1.0-draft"
        or collection.get("status") != expected_status
        or collection.get("coverage") != "partial"
    ):
        raise DynamicReportError("Les métadonnées ou la couverture de la collecte sont incohérentes.")

    try:
        SupabaseSourceRegistryWriter._validate_batch(batch)
    except (TypeError, ValueError) as error:
        raise DynamicReportError("Le lot canonique ne respecte pas le contrat du registre.") from None

    for index, row in enumerate(observations):
        if row.get("local_entity_id") is not None:
            raise DynamicReportError("Une observation contient un rattachement local non vérifié.")
        if row.get("organization_scope") not in {"ufc", "pfl", None}:
            raise DynamicReportError("Une observation contient une organisation hors périmètre pilote.")
        if row.get("observation_kind") not in {"field_value", "entity_relation"}:
            raise DynamicReportError("Type d'observation non pris en charge.")

    return batch


def load_report(path):
    raw = Path(path).read_bytes()
    if len(raw) > MAX_REPORT_BYTES:
        raise DynamicReportError("Le rapport dépasse la taille maximale autorisée.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise DynamicReportError("Le rapport n'est pas un JSON UTF-8 valide.") from None


def main(argv=None, env=None, out=print):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description="Persistance explicite d'une collecte UFCalendar dynamique.")
    parser.add_argument("--report", default="reports/ufcalendar-report.json")
    parser.add_argument("--output", default="reports/ufcalendar-registry-result.json")
    parser.add_argument("--persist", action="store_true", required=True)
    args = parser.parse_args(argv)
    destination = Path(args.output)

    def save(summary):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\\n", encoding="utf-8")

    try:
        report = load_report(args.report)
        batch = build_batch_from_report(report)
        encoded = json.dumps(batch, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
        summary = {
            "collection_id": batch["collection"]["collection_id"],
            "collection_status": report["ufcalendar"]["collection_status"],
            "coverage": batch["collection"]["coverage"],
            "observations": len(batch["observations"]),
            "batch_sha256": hashlib.sha256(encoded).hexdigest(),
            "side_effects": {
                "external_api_calls_during_persistence": 0,
                "registry_batch_written": False,
                "identity_links_written": False,
                "resolution_decisions_written": False,
                "public_tables_changed": False,
                "publication_performed": False,
            },
            "persistence": {"status": "not_started", "write_attempted": False, "manual_check_required": False},
        }
        save(summary)

        def record_progress(state):
            summary["persistence"] = state
            if state.get("status") in {"write_acknowledged", "verification_failed", "verified"}:
                summary["side_effects"]["registry_batch_written"] = True
            elif state.get("status") in {"write_attempted", "write_outcome_uncertain"}:
                summary["side_effects"]["registry_batch_written"] = None
            save(summary)

        result = persist_and_verify(batch, env, on_progress=record_progress)
        summary["persistence"] = result
        summary["side_effects"]["registry_batch_written"] = True
        save(summary)
        out(json.dumps({
            "status": "verified",
            "collection_id": summary["collection_id"],
            "observations": summary["observations"],
            "batch_sha256": summary["batch_sha256"],
            "persisted": True,
            "output": str(destination),
        }, ensure_ascii=False))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, (DynamicReportError, RuntimeError)) else "Erreur interne contrôlée."
        out("::error::" + message.replace("\\n", " "))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

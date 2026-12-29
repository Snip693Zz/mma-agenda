"""Explicit one-shot writer for the archived UFCalendar registry batch.

This module is deliberately outside sources.ufcalendar: the provider package stays
database-free. It is invoked only by a manually dispatched workflow on main.
"""
import argparse
import datetime as dt
import json
import os
from pathlib import Path

from sources.ufcalendar.persist_archived_report import (
    _load_pinned_report,
    build_batch_from_report,
)
from sources.ufcalendar.registry_writer import SupabaseSourceRegistryWriter

EXPECTED_PROJECT_URL = "https://wxrxjwfktdviiasixupk.supabase.co"


def _timestamp_equal(left, right):
    if left is None or right is None:
        return left is right
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    try:
        return dt.datetime.fromisoformat(left.replace("Z", "+00:00")) == dt.datetime.fromisoformat(
            right.replace("Z", "+00:00")
        )
    except ValueError:
        return False


def persist_and_verify(batch, env, *, create_client=None, on_progress=None):
    """Persist once and verify the exact stored batch; report each irreversible stage."""
    def progress(status, **details):
        if on_progress is not None:
            on_progress({
                "status": status,
                "write_attempted": status in {
                    "write_attempted", "write_outcome_uncertain",
                    "write_acknowledged", "verification_failed", "verified",
                },
                "manual_check_required": status in {
                    "write_attempted", "write_outcome_uncertain", "verification_failed",
                },
                **details,
            })

    url = (env.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = env.get("SUPABASE_SERVICE_ROLE_KEY")
    if url != EXPECTED_PROJECT_URL or not key:
        progress("configuration_rejected", write_attempted=False)
        raise RuntimeError("Configuration du projet de production absente ou inattendue.")

    if create_client is None:
        try:
            from supabase import create_client as imported_create_client
            create_client = imported_create_client
        except Exception:
            progress("client_initialization_failed", write_attempted=False)
            raise RuntimeError("Client Supabase indisponible ; aucune écriture tentée.") from None
    try:
        client = create_client(url, key)
    except Exception:
        progress("client_initialization_failed", write_attempted=False)
        raise RuntimeError("Impossible d'initialiser le client de persistance ; aucune écriture tentée.") from None

    collection_id = batch["collection"]["collection_id"]
    progress("write_attempted", collection_id=collection_id)
    try:
        receipt = SupabaseSourceRegistryWriter(client).record_source_batch(batch)
    except Exception:
        progress("write_outcome_uncertain", collection_id=collection_id)
        raise RuntimeError(
            "L'appel d'écriture a été tenté mais son résultat est incertain ; ne pas relancer avant contrôle."
        ) from None

    progress(
        "write_acknowledged", collection_id=collection_id,
        receipt_status=receipt.get("status"),
        observations=receipt.get("observations"),
    )
    try:
        response = client.rpc(
            "read_resolver_context_v1",
            {"p_filter": {"collection_id": collection_id, "limit": 500, "offset": 0}},
        ).execute()
        payload = getattr(response, "data", None)
        if not isinstance(payload, dict):
            raise ValueError("Réponse de vérification invalide.")

        stored_collection = payload.get("collection")
        stored_rows = payload.get("observations")
        if not isinstance(stored_collection, dict) or not isinstance(stored_rows, list):
            raise ValueError("Collecte ou observations introuvables.")
        for key_name, expected in batch["collection"].items():
            actual = stored_collection.get(key_name)
            matches = (
                _timestamp_equal(expected, actual)
                if key_name in {"started_at", "finished_at"} else actual == expected
            )
            if not matches:
                raise ValueError("Métadonnée de collecte divergente.")

        expected_by_id = {row["observation_id"]: row for row in batch["observations"]}
        stored_by_id = {
            row.get("observation_id"): row for row in stored_rows if isinstance(row, dict)
        }
        if len(stored_rows) != len(expected_by_id) or len(stored_by_id) != len(stored_rows):
            raise ValueError("Nombre d'observations relues différent.")
        if set(stored_by_id) != set(expected_by_id):
            raise ValueError("Identifiants d'observation relus différents.")

        timestamp_fields = {"observed_at", "source_updated_at"}
        for observation_id, expected in expected_by_id.items():
            actual = stored_by_id[observation_id]
            for key_name, expected_value in expected.items():
                actual_value = actual.get(key_name)
                matches = (
                    _timestamp_equal(expected_value, actual_value)
                    if key_name in timestamp_fields else actual_value == expected_value
                )
                if not matches:
                    raise ValueError("Observation divergente à la relecture.")

        for key_name in (
            "identity_links", "source_lineages", "resolution_decisions",
            "resolution_decision_observations",
        ):
            if payload.get(key_name) != []:
                raise ValueError("Contexte d'identité/résolution inattendu.")
        pagination = payload.get("pagination")
        if not isinstance(pagination, dict) or pagination.get("has_more") is not False:
            raise ValueError("Pagination de vérification incomplète.")
        if (
            receipt.get("collection_id") != collection_id
            or receipt.get("observations") != len(expected_by_id)
            or receipt.get("status") not in {"recorded", "already_recorded"}
        ):
            raise ValueError("Accusé de réception incohérent.")
    except Exception:
        progress("verification_failed", collection_id=collection_id)
        raise RuntimeError(
            "L'écriture a été acceptée ; la relecture a échoué ou diverge. "
            "Ne pas relancer avant contrôle."
        ) from None

    progress(
        "verified", collection_id=collection_id,
        observations_read=len(stored_rows),
    )
    return {
        "write_receipt": {
            "status": receipt["status"], "collection_id": collection_id,
            "observations": receipt["observations"],
        },
        "verification": {
            "status": "verified", "collection_id": collection_id,
            "observations_read": len(stored_rows), "identity_links": 0,
            "source_lineages": 0, "resolution_decisions": 0,
            "resolution_decision_observations": 0,
        },
    }


def main(argv=None, env=None, out=print):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description="Écriture unique du lot UFCalendar archivé.")
    parser.add_argument("--report", default="reports/archived/ufcalendar-report.json")
    parser.add_argument("--output", default="reports/ufcalendar-registry-result.json")
    parser.add_argument("--persist", action="store_true", required=True)
    args = parser.parse_args(argv)
    destination = Path(args.output)

    def save_report(summary):
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(
            json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    try:
        batch, summary = build_batch_from_report(_load_pinned_report(args.report))
        summary["persistence"] = {
            "status": "not_started", "write_attempted": False,
            "manual_check_required": False,
        }
        save_report(summary)

        def record_progress(state):
            summary["persistence"] = state
            if state.get("status") in {"write_acknowledged", "verification_failed", "verified"}:
                summary["side_effects"]["registry_batch_written"] = True
            elif state.get("status") in {"write_attempted", "write_outcome_uncertain"}:
                summary["side_effects"]["registry_batch_written"] = None
            save_report(summary)

        summary["persistence"] = persist_and_verify(
            batch, env, on_progress=record_progress
        )
        summary["side_effects"]["registry_batch_written"] = True
        save_report(summary)
        out(json.dumps({
            "status": "verified", "collection_id": batch["collection"]["collection_id"],
            "observations": len(batch["observations"]), "persisted": True,
            "output": str(destination),
        }, ensure_ascii=False))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, RuntimeError) else "Erreur interne contrôlée."
        out("::error::" + message.replace("\n", " "))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

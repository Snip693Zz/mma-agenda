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


def persist_and_verify(batch, env):
    url = (env.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = env.get("SUPABASE_SERVICE_ROLE_KEY")
    if url != EXPECTED_PROJECT_URL or not key:
        raise RuntimeError("Configuration du projet de production absente ou inattendue.")
    try:
        from supabase import create_client
        client = create_client(url, key)
    except Exception:
        raise RuntimeError("Impossible d'initialiser le client de persistance.") from None

    try:
        receipt = SupabaseSourceRegistryWriter(client).record_source_batch(batch)
    except Exception:
        raise RuntimeError(
            "L'appel d'écriture a échoué ou son résultat est incertain ; ne pas relancer avant contrôle."
        ) from None

    collection_id = batch["collection"]["collection_id"]
    try:
        response = client.rpc(
            "read_resolver_context_v1",
            {"p_filter": {"collection_id": collection_id, "limit": 500, "offset": 0}},
        ).execute()
    except Exception:
        raise RuntimeError(
            "Le lot a été envoyé ; la vérification en lecture a échoué. Ne pas relancer avant contrôle."
        ) from None
    payload = getattr(response, "data", None)
    if not isinstance(payload, dict):
        raise RuntimeError("Le lot a été envoyé ; la réponse de vérification est invalide.")

    stored_collection = payload.get("collection")
    stored_rows = payload.get("observations")
    if not isinstance(stored_collection, dict) or not isinstance(stored_rows, list):
        raise RuntimeError("Le lot a été envoyé ; collecte ou observations introuvables.")
    for key_name, expected in batch["collection"].items():
        actual = stored_collection.get(key_name)
        matches = (
            _timestamp_equal(expected, actual)
            if key_name in {"started_at", "finished_at"} else actual == expected
        )
        if not matches:
            raise RuntimeError("Le lot a été envoyé ; une métadonnée de collecte diffère à la relecture.")

    expected_by_id = {row["observation_id"]: row for row in batch["observations"]}
    stored_by_id = {
        row.get("observation_id"): row for row in stored_rows if isinstance(row, dict)
    }
    if len(stored_rows) != len(expected_by_id) or len(stored_by_id) != len(stored_rows):
        raise RuntimeError("Le lot a été envoyé ; le nombre d'observations relues diffère.")
    if set(stored_by_id) != set(expected_by_id):
        raise RuntimeError("Le lot a été envoyé ; les identifiants d'observation relus diffèrent.")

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
                raise RuntimeError("Le lot a été envoyé ; une observation diffère à la relecture.")

    for key_name in (
        "identity_links", "source_lineages", "resolution_decisions",
        "resolution_decision_observations",
    ):
        if payload.get(key_name) != []:
            raise RuntimeError("Le lot a été envoyé ; un contexte d'identité/résolution inattendu est présent.")
    pagination = payload.get("pagination")
    if not isinstance(pagination, dict) or pagination.get("has_more") is not False:
        raise RuntimeError("Le lot a été envoyé ; la pagination de vérification est incomplète.")
    if (
        receipt.get("collection_id") != collection_id
        or receipt.get("observations") != len(expected_by_id)
        or receipt.get("status") not in {"recorded", "already_recorded"}
    ):
        raise RuntimeError("Le lot a été envoyé ; l'accusé de réception est incohérent.")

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
    try:
        batch, summary = build_batch_from_report(_load_pinned_report(args.report))
        summary["persistence"] = persist_and_verify(batch, env)
        summary["side_effects"]["registry_batch_written"] = True
        destination = Path(args.output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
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

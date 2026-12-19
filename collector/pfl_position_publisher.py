"""Publieur transactionnel de la répartition complète des cartes PFL.

Le rapport doit avoir été enregistré par record_pfl_reconciliation_v2.
La fonction SQL revalide la provenance, l'état courant et le plan avant toute écriture.
Sans --publish, le mode reste une prévisualisation.

Résultat et code de sortie (``outcome`` / ``exit_code``) :
- 0 : prévisualisation, publication réussie ou absence légitime de changement ;
- 1 : erreur technique (exception, fichier illisible) ou résultat partiel ;
- 2 : publication demandée mais bloquée (preuves non vérifiées, rapport non enregistré,
  plan invalide, politique désactivée, revue requise). Le workflow doit alors échouer.
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path


OUTCOME_EXIT_CODES = {
    "preview": 0,
    "published": 0,
    "no_change": 0,
    "publication_blocked": 2,
    "partial": 1,
    "error": 1,
    "stopped": 1,
}


def exit_code_for(outcome: str) -> int:
    """Code de sortie d'un résultat ; tout résultat inconnu est traité comme une erreur technique."""
    return OUTCOME_EXIT_CODES.get(outcome, 1)


class RpcContractError(ValueError):
    """Réponse RPC absente ou incompatible avec le contrat SQL du publisher."""


def _validated_rpc_row(data, *, expected_event_id: str, expected_run_id: str) -> dict:
    """Valide intégralement l'enveloppe JSON renvoyée par la fonction SQL."""
    if isinstance(data, list):
        if len(data) != 1:
            raise RpcContractError("la réponse doit contenir exactement une ligne")
        row = data[0]
    elif isinstance(data, dict):
        row = data
    else:
        raise RpcContractError("la réponse n'est ni un objet ni une ligne unique")

    if not isinstance(row, dict):
        raise RpcContractError("la ligne RPC n'est pas un objet")
    status = row.get("status")
    if not isinstance(status, str) or status not in {
        "published", "preview", "already_present", "already_published",
        "review_required", "disabled",
    }:
        raise RpcContractError("statut SQL absent ou inconnu")

    returned_event_id = row.get("event_id")
    if returned_event_id is not None and returned_event_id != expected_event_id:
        raise RpcContractError("identifiant d'événement incohérent")

    def require_bool(name: str, expected: bool) -> None:
        if type(row.get(name)) is not bool or row[name] is not expected:
            raise RpcContractError(f"indicateur {name} absent ou incohérent")

    def require_count(name: str) -> None:
        value = row.get(name)
        if type(value) is not int or value < 0:
            raise RpcContractError(f"compteur {name} absent ou invalide")

    if status == "published":
        if returned_event_id != expected_event_id or row.get("run_id") != expected_run_id:
            raise RpcContractError("identifiants de publication absents ou incohérents")
        for field in ("new_fights", "repositioned_fights"):
            require_count(field)
        require_bool("final_positions_unique", True)
        require_bool("agenda_writes", True)
        require_bool("journal_writes", True)
    elif status == "preview":
        if returned_event_id != expected_event_id or row.get("run_id") != expected_run_id:
            raise RpcContractError("identifiants de prévisualisation absents ou incohérents")
        for field in ("existing_fights", "new_fights", "repositioned_fights"):
            require_count(field)
        require_bool("final_positions_unique", True)
        if type(row.get("policy_enabled")) is not bool:
            raise RpcContractError("indicateur policy_enabled absent ou invalide")
        require_bool("agenda_writes", False)
    elif status in {"already_present", "already_published"}:
        if returned_event_id != expected_event_id:
            raise RpcContractError("identifiant d'événement absent")
        require_bool("agenda_writes", False)
        require_bool("journal_writes", False)
    else:
        # Les refus SQL précoces peuvent ne pas encore connaître l'événement ;
        # s'ils le renvoient, son identifiant doit néanmoins être exact.
        reason = row.get("reason")
        if not isinstance(reason, str) or not reason.strip():
            raise RpcContractError("motif du refus SQL absent")
        require_bool("agenda_writes", False)
        if "journal_writes" in row:
            require_bool("journal_writes", False)

    if "run_id" in row and row["run_id"] != expected_run_id:
        raise RpcContractError("identifiant de collecte incohérent")
    return row


def _evidence_summary(entry: dict) -> tuple[str, str]:
    """Statut et motif des preuves de collecte d'un événement, sans jamais les corriger."""
    evidence = entry.get("source_evidence")
    if not isinstance(evidence, dict):
        return "missing", ""
    status = evidence.get("status")
    reason = evidence.get("reason")
    return (status if isinstance(status, str) else "malformed",
            reason if isinstance(reason, str) else "")


def run(client, report: dict, *, publish: bool) -> dict:
    if report.get("mode") != "pfl_reconciliation_report":
        raise ValueError("Rapport de rapprochement PFL absent ou invalide")

    saved = report.get("saved") or {}
    run_id = saved.get("ingest_run_id")
    results = []
    if not run_id and publish:
        return {
            "mode": "pfl_position_publication",
            "status": "blocked",
            "reason": "reconciliation_report_not_saved",
            "outcome": "publication_blocked",
            "exit_code": exit_code_for("publication_blocked"),
            "publish_requested": True,
            "database_writes": False,
            "automatic_publication": False,
            "events": [],
        }

    for entry in report.get("reports") or []:
        plan = entry.get("position_reconciliation") or {}
        event_id = entry.get("event_id")
        if not event_id or not plan.get("write_plan_valid"):
            results.append({
                "event_id": event_id,
                "status": "blocked",
                "reason": plan.get("reason") or "position_plan_not_valid",
                "agenda_writes": False,
            })
            continue
        if plan.get("status") == "no_changes":
            results.append({
                "event_id": event_id,
                "status": "already_present",
                "reason": "no_position_or_fight_changes",
                "agenda_writes": False,
            })
            continue
        evidence_status, evidence_reason = _evidence_summary(entry)
        if not publish:
            results.append({
                "event_id": event_id,
                "status": "preview",
                "planned_new_fights": len(plan.get("new_fights") or []),
                "planned_repositioned_fights": len(plan.get("position_updates") or []),
                "source_evidence_status": evidence_status,
                "agenda_writes": False,
            })
            continue
        if evidence_status != "verified":
            results.append({
                "event_id": event_id,
                "status": "blocked",
                "reason": "source_evidence_not_verified",
                "source_evidence_status": evidence_status,
                "source_evidence_reason": evidence_reason,
                "agenda_writes": False,
            })
            continue
        try:
            raw = client.rpc(
                "publish_pfl_position_reconciliation_v1",
                {
                    "p_run_id": run_id,
                    "p_event_id": event_id,
                    "p_apply": bool(publish),
                },
            ).execute().data
            outcome = _validated_rpc_row(
                raw, expected_event_id=event_id, expected_run_id=run_id
            )
            # L'identifiant issu du rapport reste l'autorité locale : la réponse RPC
            # ne peut jamais le remplacer.
            results.append({**outcome, "event_id": event_id})
        except Exception as error:
            results.append({
                "event_id": event_id,
                "status": "error",
                "reason": str(error)[:300],
                "agenda_writes": False,
                "journal_writes": False,
            })

    published = sum(1 for item in results if item.get("status") == "published")
    errors = sum(1 for item in results if item.get("status") == "error")
    blocked = sum(1 for item in results if item.get("status") in ("blocked", "review_required", "disabled"))
    already_done = sum(1 for item in results if item.get("status") in ("already_present", "already_published"))
    status = "published" if published and not errors and not blocked else (
        "partial" if published or errors else
        "preview" if not publish else
        "already_present" if already_done == len(results) and results else
        "blocked"
    )
    if not publish:
        outcome = "preview"
    elif errors and not published:
        outcome = "error"
    elif published and (errors or blocked):
        outcome = "partial"
    elif blocked:
        outcome = "publication_blocked"
    elif published:
        outcome = "published"
    else:
        outcome = "no_change"
    return {
        "mode": "pfl_position_publication",
        "status": status,
        "outcome": outcome,
        "exit_code": exit_code_for(outcome),
        "run_id": run_id,
        "publish_requested": bool(publish),
        "database_writes": published > 0,
        "automatic_publication": published > 0,
        "published_events": published,
        "errors": errors,
        "blocked": blocked,
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "events": results,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Publication transactionnelle des cartes PFL")
    parser.add_argument("--report", default="reports/pfl-reconciliation.json")
    parser.add_argument("--output", default="reports/pfl-position-publication-result.json")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()

    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = json.loads(Path(args.report).read_text(encoding="utf-8"))
        saved = report.get("saved") or {}
        if saved.get("ingest_run_id") and args.publish:
            from pfl_update_event_run import supabase_client
            client = supabase_client()
        else:
            client = None
        result = run(client, report, publish=args.publish)
    except (OSError, ValueError, RuntimeError) as error:
        result = {
            "mode": "pfl_position_publication",
            "status": "stopped",
            "outcome": "stopped",
            "exit_code": exit_code_for("stopped"),
            "reason": str(error),
            "publish_requested": bool(args.publish),
            "database_writes": False,
            "automatic_publication": False,
            "events": [],
        }
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({
        "status": result.get("status"),
        "outcome": result.get("outcome"),
        "exit_code": result.get("exit_code"),
        "publish_requested": result.get("publish_requested"),
        "published_events": result.get("published_events", 0),
        "errors": result.get("errors", 0),
        "blocked": result.get("blocked", 0),
        "database_writes": result.get("database_writes", False),
    }, ensure_ascii=False))
    return int(result.get("exit_code", 1))


if __name__ == "__main__":
    raise SystemExit(main())

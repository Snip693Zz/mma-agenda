"""Publieur transactionnel de la répartition complète des cartes PFL.

Le rapport doit avoir été enregistré par record_pfl_reconciliation_v2.
La fonction SQL revalide la provenance, l'état courant et le plan avant toute écriture.
Sans --publish, le mode reste une prévisualisation locale du plan : il ne consulte pas le snapshot courant en base et n'appelle pas la RPC SQL.

Résultat et code de sortie (outcome / exit_code) :
- 0 : prévisualisation, publication réussie ou absence légitime de changement ;
- 1 : erreur technique, résultat incertain ou résultat partiel ;
- 2 : publication demandée mais bloquée avant écriture (preuves non vérifiées,
  rapport non enregistré, plan invalide, politique désactivée, revue requise).
"""
from __future__ import annotations

import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

try:
    from . import pfl_rpc_contract as contract
except ImportError:
    import pfl_rpc_contract as contract


OUTCOME_EXIT_CODES = {
    "preview": 0,
    "published": 0,
    "no_change": 0,
    "publication_blocked": 2,
    "partial": 1,
    "error": 1,
    "publication_state_unknown": 1,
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


def _summary(events: list[dict]) -> dict:
    summary = {"examined": len(events), "published": 0, "already_done": 0, "review_required": 0,
               "disabled": 0, "failed": 0, "indeterminate": 0, "not_attempted": 0}
    for event in events:
        if not isinstance(event, dict):
            continue
        classification = event.get("classification")
        if classification in summary and classification != "examined":
            summary[classification] += 1
    return summary


def _event_result(event_id, status, *, reason=None, classification=None, phase=None,
                  agenda_writes=None, journal_writes=None, result=None, failure_kind=None):
    item = {"event_id": event_id, "status": status}
    if reason:
        item["reason"] = contract.scrub(reason, 300)
    if classification:
        item["classification"] = classification
    if phase:
        item["phase"] = phase
    if agenda_writes is not None:
        item["agenda_writes"] = agenda_writes
    if journal_writes is not None:
        item["journal_writes"] = journal_writes
    if result is not None:
        item["result"] = result
    if failure_kind:
        item["failure_kind"] = failure_kind
    return item


def run(client, report: dict, *, publish: bool, trace: dict | None = None, checkpoint=None) -> dict:
    """Prépare les événements, puis publie séquentiellement avec checkpoints et arrêt en cas d'incertitude."""
    if not isinstance(report, dict) or report.get("mode") != "pfl_reconciliation_report":
        raise ValueError("Rapport de rapprochement PFL absent ou invalide")

    trace = trace if trace is not None else contract.new_trace()
    saved = report.get("saved") or {}
    run_id = saved.get("ingest_run_id") if isinstance(saved, dict) else None
    if not run_id and publish:
        result = {
            "mode": "pfl_position_publication", "status": "blocked",
            "reason": "reconciliation_report_not_saved", "outcome": "publication_blocked",
            "exit_code": 2, "publish_requested": True, "database_writes": False,
            "automatic_publication": False, "events": [], "published": [],
        }
        trace["partial_result"] = result
        result.update(contract.trace_view(trace))
        return result

    events = []
    prepared = []
    for entry in report.get("reports") or []:
        if not isinstance(entry, dict):
            events.append(_event_result(None, "blocked", reason="report_entry_invalid",
                                        classification="review_required" if publish else None,
                                        phase="not_launched" if publish else None,
                                        agenda_writes=False))
            continue
        plan = entry.get("position_reconciliation") or {}
        event_id = entry.get("event_id")
        if not event_id or not isinstance(plan, dict) or not plan.get("write_plan_valid"):
            events.append(_event_result(event_id, "blocked",
                                        reason=(plan.get("reason") if isinstance(plan, dict) else None)
                                        or "position_plan_not_valid",
                                        classification="review_required" if publish else None,
                                        phase="not_launched" if publish else None,
                                        agenda_writes=False))
            continue
        if plan.get("status") == "no_changes":
            events.append(_event_result(event_id, "already_present",
                                        reason="no_position_or_fight_changes",
                                        classification="already_done", phase="not_launched",
                                        agenda_writes=False, journal_writes=False))
            continue
        evidence_status, evidence_reason = _evidence_summary(entry)
        if not publish:
            preview = _event_result(event_id, "preview", agenda_writes=False)
            preview.update({
                "planned_new_fights": len(plan.get("new_fights") or []),
                "planned_repositioned_fights": len(plan.get("position_updates") or []),
                "source_evidence_status": evidence_status,
            })
            events.append(preview)
            continue
        if evidence_status != "verified":
            blocked_event = _event_result(event_id, "blocked",
                                          reason="source_evidence_not_verified",
                                          classification="review_required", phase="not_launched",
                                          agenda_writes=False)
            blocked_event.update({"source_evidence_status": evidence_status,
                                  "source_evidence_reason": evidence_reason})
            events.append(blocked_event)
            continue
        if plan.get("stable_fight_identity_verified") is not True:
            blocked_event = _event_result(event_id, "blocked",
                                          reason="stable_fight_identity_unavailable",
                                          classification="review_required", phase="not_launched",
                                          agenda_writes=False, journal_writes=False)
            blocked_event.update({"source_evidence_status": evidence_status,
                                  "stable_fight_identity_verified": False})
            events.append(blocked_event)
            continue
        event_index = len(events)
        events.append(None)
        prepared.append((entry, event_id, event_index))

    result = {
        "mode": "pfl_position_publication", "run_id": run_id,
        "publish_requested": bool(publish), "preview_scope": None if publish else "local_plan_only", "events": events, "published": [],
    }
    trace["publication_prepared"] = len(prepared)
    trace["partial_result"] = result

    for index, (entry, event_id, event_index) in enumerate(prepared):
        try:
            query = client.rpc(
                "publish_pfl_position_reconciliation_v1",
                {"p_run_id": run_id, "p_event_id": event_id, "p_apply": True},
            )
        except Exception as error:
            failed = _event_result(event_id, "error", reason=error,
                                   classification="failed", phase="not_launched",
                                   agenda_writes=False, journal_writes=False,
                                   failure_kind="rpc_not_built")
            result["published"].append(failed)
            result["events"][event_index] = failed
            continue

        try:
            contract.arm_launch(trace, checkpoint, "publish", event_id)
        except contract.CheckpointError:
            failed = _event_result(event_id, "error", reason="checkpoint_not_saved",
                                   classification="failed", phase="not_launched",
                                   agenda_writes=False, journal_writes=False,
                                   failure_kind="checkpoint_not_saved")
            result["published"].append(failed)
            result["events"][event_index] = failed
            for _later_entry, later_id, later_index in prepared[index + 1:]:
                not_attempted = _event_result(later_id, "not_attempted",
                                              reason="halted_after_checkpoint_failure",
                                              classification="not_attempted", phase="not_attempted",
                                              failure_kind="halted_after_checkpoint_failure")
                result["published"].append(not_attempted)
                result["events"][later_index] = not_attempted
            raise

        trace["publication_rpc_executions_started"] += 1
        try:
            try:
                raw = query.execute().data
            finally:
                trace["launch_intent"] = None
        except Exception as error:
            unknown = _event_result(event_id, "publication_state_unknown", reason=error,
                                    classification="indeterminate", phase="indeterminate",
                                    failure_kind="exception_after_launch")
            result["published"].append(unknown)
            result["events"][event_index] = unknown
            for _later_entry, later_id, later_index in prepared[index + 1:]:
                not_attempted = _event_result(later_id, "not_attempted",
                                              reason="halted_after_indeterminate_result",
                                              classification="not_attempted", phase="not_attempted",
                                              failure_kind="halted_after_indeterminate_result")
                result["published"].append(not_attempted)
                result["events"][later_index] = not_attempted
            break

        try:
            outcome = _validated_rpc_row(raw, expected_event_id=event_id, expected_run_id=run_id)
            if outcome.get("status") == "preview":
                raise RpcContractError("SQL a renvoyé preview alors qu'une publication était demandée")
        except Exception as error:
            unknown = _event_result(event_id, "publication_state_unknown", reason=error,
                                    classification="indeterminate", phase="indeterminate",
                                    failure_kind="rpc_response_invalid",
                                    result={"response": contract.bounded(raw, 500)})
            result["published"].append(unknown)
            result["events"][event_index] = unknown
            for _later_entry, later_id, later_index in prepared[index + 1:]:
                not_attempted = _event_result(later_id, "not_attempted",
                                              reason="halted_after_indeterminate_result",
                                              classification="not_attempted", phase="not_attempted",
                                              failure_kind="halted_after_indeterminate_result")
                result["published"].append(not_attempted)
                result["events"][later_index] = not_attempted
            break

        status = outcome["status"]
        if status == "published":
            classification, phase = "published", "confirmed"
        elif status in ("already_present", "already_published"):
            classification, phase = "already_done", "answered"
        elif status == "review_required":
            classification, phase = "review_required", "answered"
        else:
            classification, phase = "disabled", "answered"
        confirmed = {**outcome, "event_id": event_id,
                     "classification": classification, "phase": phase}
        result["published"].append(confirmed)
        result["events"][event_index] = confirmed

    summary = _summary(result["events"])
    state_view = contract.trace_view(trace)
    state = state_view["state"]
    published = summary["published"]
    errors = summary["failed"] + summary["indeterminate"]
    blocked = summary["review_required"] + summary["disabled"]

    if state == "publication_state_unknown":
        outcome, status = "publication_state_unknown", "publication_state_unknown"
    elif errors or summary["not_attempted"]:
        outcome, status = ("partial", "partial") if published else ("error", "error")
    elif published and blocked:
        outcome, status = "partial", "partial"
    elif blocked:
        outcome, status = "publication_blocked", "blocked"
    elif published:
        outcome, status = "published", "published"
    elif publish:
        outcome, status = "no_change", "already_present"
    else:
        outcome, status = "preview", "preview"

    database_writes = True if published else (None if state == "publication_state_unknown" else False)
    result.update({
        "status": status, "outcome": outcome, "exit_code": exit_code_for(outcome),
        "database_writes": database_writes, "automatic_publication": database_writes,
        "published_events": published, "errors": errors, "blocked": blocked,
        "publication_summary": summary,
        "generated_at": datetime.now(timezone.utc).isoformat(),
    })
    result.update(state_view)
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description="Publication transactionnelle des cartes PFL")
    parser.add_argument("--report", default="reports/pfl-reconciliation.json")
    parser.add_argument("--output", default="reports/pfl-position-publication-result.json")
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()

    target = Path(args.output)
    trace = contract.new_trace()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except Exception as error:
        print(json.dumps({"status": "error", "outcome": "stopped", "exit_code": 1,
                          "state": "no_write_possible", "writes_possible": False,
                          "reason": contract.scrub(error, 300)}, ensure_ascii=False))
        return 1

    problem = contract.write_report(target, {
        "mode": "pfl_position_publication", "status": "started",
        "state": "no_write_possible", "writes_possible": False,
    })
    if problem:
        print(json.dumps({"status": "error", "outcome": "stopped", "exit_code": 1,
                          "state": "no_write_possible", "writes_possible": False,
                          "report_written": False, "report_error_type": problem}, ensure_ascii=False))
        return 1

    def checkpoint(step, event_id):
        partial = trace.get("partial_result") or {}
        return contract.write_report(target, {
            "mode": "pfl_position_publication", "status": "in_progress",
            "step": step, "event_id": event_id, **contract.trace_view(trace),
            "events": partial.get("events", []),
        })

    try:
        report_data = json.loads(Path(args.report).read_text(encoding="utf-8"))
        saved = report_data.get("saved") or {} if isinstance(report_data, dict) else {}
        if args.publish and isinstance(saved, dict) and saved.get("ingest_run_id"):
            from pfl_update_event_run import supabase_client
            client = supabase_client()
        else:
            client = None
        result = run(client, report_data, publish=args.publish, trace=trace, checkpoint=checkpoint)
    except contract.CheckpointError as error:
        result = trace.get("partial_result") or {"mode": "pfl_position_publication", "events": [], "published": []}
        state_view = contract.trace_view(trace)
        summary = _summary(result.get("events", []))
        writes = True if summary["published"] else (
            None if state_view["state"] == "publication_state_unknown" else False
        )
        result.update({
            "status": "error", "outcome": "error", "exit_code": 1,
            "error_kind": "checkpoint_not_saved", "reason": contract.scrub(error, 300),
            "rpc_launched": False, "publish_requested": bool(args.publish),
            "database_writes": writes, "automatic_publication": writes,
            "published_events": summary["published"],
            "errors": summary["failed"] + summary["indeterminate"],
            "blocked": summary["review_required"] + summary["disabled"],
            "publication_summary": summary,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        })
        result.update(state_view)
    except BaseException as error:
        result = trace.get("partial_result") or {"mode": "pfl_position_publication", "events": [], "published": []}
        state_view = contract.trace_view(trace)
        outcome = "publication_state_unknown" if state_view["state"] == "publication_state_unknown" else "stopped"
        summary = _summary(result.get("events", []))
        writes = True if summary["published"] else (
            None if state_view["state"] == "publication_state_unknown" else False
        )
        result.update({
            "status": outcome, "outcome": outcome, "exit_code": 1,
            "error_kind": type(error).__name__, "reason": contract.scrub(error, 300),
            "publish_requested": bool(args.publish),
            "database_writes": writes, "automatic_publication": writes,
            "published_events": summary["published"],
            "errors": summary["failed"] + summary["indeterminate"],
            "blocked": summary["review_required"] + summary["disabled"],
            "publication_summary": summary,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        })
        result.update(state_view)
        contract.write_report(target, result)
        if isinstance(error, (KeyboardInterrupt, SystemExit)):
            raise
        print(json.dumps({"status": result["status"], "outcome": result["outcome"],
                          "exit_code": 1, "state": result.get("state"),
                          "writes_possible": result.get("writes_possible")}, ensure_ascii=False))
        return 1

    problem = contract.write_report(target, result)
    if problem:
        print("::error::Rapport final non écrit (%s) ; état=%s" % (problem, result.get("state")))
        print(json.dumps({"status": "report_not_written", "outcome": result.get("outcome"),
                          "exit_code": 1, "state": result.get("state"),
                          "publication_summary": result.get("publication_summary")}, ensure_ascii=False))
        return 1

    print(json.dumps({
        "status": result.get("status"), "outcome": result.get("outcome"),
        "exit_code": result.get("exit_code"), "state": result.get("state"),
        "publish_requested": result.get("publish_requested"),
        "published_events": result.get("published_events", 0),
        "errors": result.get("errors", 0), "blocked": result.get("blocked", 0),
        "database_writes": result.get("database_writes", False),
    }, ensure_ascii=False))
    if result.get("state") == "publication_state_unknown":
        print("::error::Résultat de publication indéterminé : ne pas relancer à l'aveugle ; vérifier Supabase avant toute relance.")
    elif result.get("publication_summary", {}).get("failed") or result.get("publication_summary", {}).get("not_attempted"):
        print("::error::Publication incomplète : vérifier le rapport avant toute relance.")
    elif result.get("blocked"):
        print("::warning::Publication bloquée par des refus explicites ou des preuves insuffisantes.")
    return int(result.get("exit_code", 1))


if __name__ == "__main__":
    raise SystemExit(main())

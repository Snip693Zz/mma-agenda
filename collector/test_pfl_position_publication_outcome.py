"""Résultat, code de sortie et échec du workflow lorsqu'une publication demandée est bloquée.

Ce fichier n'utilise que la bibliothèque standard : il est exécuté par ``python -m unittest discover``
(environnement sans pytest) comme par pytest.
"""
from __future__ import annotations

import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import pfl_position_publisher as publisher
from pfl_position_publisher import exit_code_for, run

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "daily-refresh.yml"


class FakeRpc:
    def __init__(self, response=None, error=None, *, responses=None, errors=None, rpc_error=None):
        default = [{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
                    "new_fights": 1, "repositioned_fights": 2,
                    "final_positions_unique": True, "agenda_writes": True,
                    "journal_writes": True}]
        self.responses = responses if responses is not None else [response if response is not None else default]
        self.errors = errors if errors is not None else [error]
        self.rpc_error = rpc_error
        self.calls = []
        self.execute_calls = 0
        self.current_response = None
        self.current_error = None

    def rpc(self, name, args):
        index = len(self.calls)
        self.calls.append((name, args))
        if self.rpc_error:
            raise self.rpc_error
        self.current_response = self.responses[min(index, len(self.responses) - 1)]
        self.current_error = self.errors[min(index, len(self.errors) - 1)] if self.errors else None
        return self

    def execute(self):
        self.execute_calls += 1
        if self.current_error:
            raise self.current_error
        return type("Response", (), {"data": self.current_response})()


def evidence(status="verified"):
    return {"status": status, "reason": "" if status == "verified" else status}


def entry(event_id="pfl-event-1", plan_status="ready", valid=True, evidence_status="verified"):
    value = {
        "event_id": event_id,
        "position_reconciliation": {"write_plan_valid": valid, "stable_fight_identity_verified": True,
                                    "status": plan_status},
    }
    if evidence_status is not None:
        value["source_evidence"] = evidence(evidence_status)
    return value


def report(*entries, saved=True):
    return {
        "mode": "pfl_reconciliation_report",
        "saved": {"ingest_run_id": "run-123"} if saved else {},
        "reports": list(entries),
    }


class PublicationOutcomeTests(unittest.TestCase):
    def assert_outcome(self, result, outcome, exit_code):
        self.assertEqual((result["outcome"], result["exit_code"]), (outcome, exit_code))

    def test_exit_codes_distinguish_success_blocked_and_technical_failure(self):
        self.assertEqual([exit_code_for(name) for name in ("preview", "published", "no_change")], [0, 0, 0])
        self.assertEqual(exit_code_for("publication_blocked"), 2)
        self.assertEqual([exit_code_for(name) for name in ("partial", "error", "publication_state_unknown", "stopped", "inconnu")], [1, 1, 1, 1, 1])

    def test_successful_publication_is_reported_as_published_with_exit_zero(self):
        self.assert_outcome(run(FakeRpc(), report(entry()), publish=True), "published", 0)

    def test_no_change_is_a_normal_outcome_without_database_call(self):
        client = FakeRpc()
        result = run(client, report(entry(plan_status="no_changes")), publish=True)
        self.assert_outcome(result, "no_change", 0)
        self.assertEqual(client.calls, [])

    def test_idempotent_replay_is_a_normal_outcome(self):
        client = FakeRpc([{"status": "already_published", "event_id": "pfl-event-1", "agenda_writes": False, "journal_writes": False}])
        self.assert_outcome(run(client, report(entry()), publish=True), "no_change", 0)

    def test_preview_never_fails_even_when_events_are_blocked(self):
        client = FakeRpc()
        result = run(client, report(entry(evidence_status="absent"), entry("pfl-event-2", valid=False)), publish=False)
        self.assert_outcome(result, "preview", 0)
        self.assertEqual(client.calls, [])

    def test_requested_publication_that_is_blocked_fails(self):
        cases = {
            "evidence_absent": entry(evidence_status="absent"),
            "evidence_key_missing": entry(evidence_status=None),
            "plan_invalid": entry(valid=False),
        }
        for name, blocked_entry in cases.items():
            with self.subTest(name):
                client = FakeRpc()
                result = run(client, report(blocked_entry), publish=True)
                self.assertEqual(result["status"], "blocked")
                self.assert_outcome(result, "publication_blocked", 2)
                self.assertIs(result["database_writes"], False)
                self.assertEqual(client.calls, [])

    def test_refusal_returned_by_the_database_fails(self):
        for sql_status in ("review_required", "disabled"):
            with self.subTest(sql_status):
                client = FakeRpc([{"status": sql_status, "reason": "x", "agenda_writes": False}])
                result = run(client, report(entry()), publish=True)
                self.assert_outcome(result, "publication_blocked", 2)
                self.assertIs(result["database_writes"], False)

    def test_unsaved_report_with_publication_requested_fails(self):
        client = FakeRpc()
        result = run(client, report(entry(), saved=False), publish=True)
        self.assert_outcome(result, "publication_blocked", 2)
        self.assertEqual(client.calls, [])

    def test_blocked_event_next_to_a_legitimate_no_change_still_fails(self):
        result = run(FakeRpc(), report(entry(plan_status="no_changes"), entry("pfl-event-2", evidence_status="invalid")),
                     publish=True)
        self.assert_outcome(result, "publication_blocked", 2)

    def test_partial_and_technical_errors_use_exit_code_one(self):
        partial = run(FakeRpc(), report(entry(), entry("pfl-event-2", evidence_status="absent")), publish=True)
        self.assert_outcome(partial, "partial", 1)
        failing = run(FakeRpc(error=RuntimeError("réseau")), report(entry()), publish=True)
        self.assert_outcome(failing, "publication_state_unknown", 1)
        self.assertEqual(failing["state"], "publication_state_unknown")
        self.assertIsNone(failing["database_writes"])
        self.assertNotIn("agenda_writes", failing["events"][0])
        self.assertNotIn("journal_writes", failing["events"][0])


class TempDirTestCase(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.tmp = Path(directory.name)


class CommandLineTests(TempDirTestCase):
    def run_cli(self, report_data, *flags, client=None):
        report_path = self.tmp / "report.json"
        output_path = self.tmp / "result.json"
        if isinstance(report_data, str):
            report_path.write_text(report_data, encoding="utf-8")
        else:
            report_path.write_text(json.dumps(report_data), encoding="utf-8")
        module = types.ModuleType("pfl_update_event_run")
        module.supabase_client = lambda: client
        argv = ["pfl_position_publisher.py", "--report", str(report_path), "--output", str(output_path), *flags]
        with mock.patch.dict(sys.modules, {"pfl_update_event_run": module}), mock.patch.object(sys, "argv", argv), \
                contextlib.redirect_stdout(io.StringIO()):
            code = publisher.main()
        return code, json.loads(output_path.read_text(encoding="utf-8"))

    def test_cli_returns_two_and_writes_the_result_when_publication_is_blocked(self):
        client = FakeRpc()
        code, result = self.run_cli(report(entry(evidence_status="absent")), "--publish", client=client)
        self.assertEqual(code, 2)
        self.assertEqual(result["outcome"], "publication_blocked")
        self.assertEqual(client.calls, [])

    def test_cli_returns_zero_for_preview_publication_and_no_change(self):
        code, result = self.run_cli(report(entry(evidence_status="absent")), client=None)
        self.assertEqual((code, result["outcome"]), (0, "preview"))
        code, result = self.run_cli(report(entry()), "--publish", client=FakeRpc())
        self.assertEqual((code, result["outcome"]), (0, "published"))
        code, result = self.run_cli(report(entry(plan_status="no_changes")), "--publish", client=FakeRpc())
        self.assertEqual((code, result["outcome"]), (0, "no_change"))

    def test_cli_records_uncertain_state_after_rpc_exception(self):
        code, result = self.run_cli(report(entry()), "--publish",
                                    client=FakeRpc(error=RuntimeError("réseau")))
        self.assertEqual(code, 1)
        self.assertEqual(result["outcome"], "publication_state_unknown")
        self.assertEqual(result["state"], "publication_state_unknown")
        self.assertIsNone(result["database_writes"])
        self.assertNotIn("agenda_writes", result["events"][0])

    def test_cli_returns_one_for_unreadable_or_invalid_reports(self):
        code, result = self.run_cli("{pas du json", "--publish")
        self.assertEqual((code, result["outcome"], result["database_writes"]), (1, "stopped", False))
        code, result = self.run_cli({"mode": "autre"}, "--publish")
        self.assertEqual((code, result["outcome"]), (1, "stopped"))


def control_script():
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    start = next(index for index, line in enumerate(lines) if "name: Contrôler les étapes PFL" in line)
    run_index = next(index for index in range(start, len(lines)) if re.match(r"^\s+run: \|\s*$", lines[index]))
    indent = len(lines[run_index]) - len(lines[run_index].lstrip()) + 2
    body = []
    for line in lines[run_index + 1:]:
        if line.strip() and len(line) - len(line.lstrip()) < indent:
            break
        body.append(line[indent:] if line.strip() else "")
    return "\n".join(body)


def workflow_step(name):
    text = WORKFLOW.read_text(encoding="utf-8")
    start = text.index(f"- name: {name}")
    end = text.find("\n      - ", start + 1)
    return text[start:end if end != -1 else len(text)]


class WorkflowControlTests(TempDirTestCase):
    def run_control(self, position_outcome):
        items = ["pfl_discovery=success", "pfl_guardrails=success", "pfl_reconciliation=success",
                 f"pfl_position_publish={position_outcome}", "pfl_publisher=success"]
        summary = self.tmp / "summary.md"
        completed = subprocess.run(["bash", "-c", control_script()], capture_output=True, text=True,
                                   env={"PATH": "/usr/bin:/bin", "PFL_STEPS": " ".join(items),
                                        "GITHUB_STEP_SUMMARY": str(summary)})
        return completed.returncode

    def test_workflow_publication_step_is_wired_to_the_failure_control(self):
        step = workflow_step("Prévisualiser ou publier la répartition complète des cartes PFL")
        self.assertIn("id: pfl_position_publish", step)
        self.assertIn("continue-on-error: true", step)
        self.assertIn("collector/pfl_position_publisher.py", step)
        text = WORKFLOW.read_text(encoding="utf-8")
        self.assertIn("pfl_position_publish=${{ steps.pfl_position_publish.outcome }}", text)

    def test_workflow_fails_when_the_publication_step_exits_with_an_error(self):
        self.assertEqual(self.run_control("failure"), 1)

    def test_workflow_stays_green_when_the_publication_step_succeeds_or_is_skipped(self):
        self.assertEqual(self.run_control("success"), 0)
        self.assertEqual(self.run_control("skipped"), 0)

    def test_pfl_failure_is_reported_but_does_not_fail_the_daily_workflow(self):
        step = workflow_step("Contrôler les étapes PFL")
        self.assertIn("continue-on-error: true", step)
        self.assertIn('echo "::error::Étape PFL en échec : $name"', step)
        self.assertEqual(self.run_control("failure"), 1)

    def test_ufc_collection_failure_remains_blocking(self):
        step = workflow_step("Conserver le statut d’échec de la collecte")
        self.assertIn("steps.collect.outcome == 'failure'", step)
        self.assertIn("run: exit 1", step)
        self.assertNotIn("continue-on-error: true", step)

    def test_fallback_workflow_still_requires_successful_daily_refresh(self):
        fallback = (ROOT / ".github" / "workflows" / "fallback-refresh.yml").read_text(encoding="utf-8")
        self.assertIn("types: [completed]", fallback)
        self.assertIn("github.event.workflow_run.conclusion == 'success'", fallback)


if __name__ == "__main__":
    unittest.main()


class RpcContractTests(unittest.TestCase):
    def assert_outcome(self, result, outcome, exit_code):
        self.assertEqual((result["outcome"], result["exit_code"]), (outcome, exit_code))

    def test_malformed_rpc_responses_are_technical_errors(self):
        invalid_responses = (
            False,
            [],
            [{"status": "published"}, {"status": "published"}],
            ["published"],
            [{}],
            [{"status": "unknown", "agenda_writes": True}],
            [{"status": "published", "event_id": "another-event", "run_id": "run-123",
              "new_fights": 1, "repositioned_fights": 0, "final_positions_unique": True,
              "agenda_writes": True, "journal_writes": True}],
            [{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
              "new_fights": 1, "repositioned_fights": 0, "final_positions_unique": True,
              "agenda_writes": True}],
            [{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
              "new_fights": 1, "repositioned_fights": 0, "final_positions_unique": False,
              "agenda_writes": True, "journal_writes": True}],
            [{"status": "published", "event_id": "pfl-event-1", "run_id": "other-run",
              "new_fights": 1, "repositioned_fights": 0, "final_positions_unique": True,
              "agenda_writes": True, "journal_writes": True}],
        )
        for response in invalid_responses:
            with self.subTest(response=response):
                result = run(FakeRpc(response=response), report(entry()), publish=True)
                self.assert_outcome(result, "publication_state_unknown", 1)
                self.assertEqual(result["published_events"], 0)
                self.assertIsNone(result["database_writes"])
                self.assertEqual(result["events"][0]["event_id"], "pfl-event-1")
                self.assertEqual(result["events"][0]["status"], "publication_state_unknown")
                self.assertNotIn("agenda_writes", result["events"][0])

    def test_valid_sql_refusals_remain_business_blocks(self):
        for status in ("review_required", "disabled"):
            with self.subTest(status=status):
                client = FakeRpc([{"status": status, "reason": "policy_or_review",
                                   "agenda_writes": False, "journal_writes": False}])
                result = run(client, report(entry()), publish=True)
                self.assert_outcome(result, "publication_blocked", 2)
                self.assertEqual(result["events"][0]["event_id"], "pfl-event-1")
                self.assertIs(result["database_writes"], False)

    def test_uncertain_rpc_exception_stops_later_events_without_false_write_flags(self):
        client = FakeRpc(responses=[
            [{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
              "new_fights": 1, "repositioned_fights": 0, "final_positions_unique": True,
              "agenda_writes": True, "journal_writes": True}],
            [{"status": "published", "event_id": "pfl-event-2", "run_id": "run-123",
              "new_fights": 1, "repositioned_fights": 0, "final_positions_unique": True,
              "agenda_writes": True, "journal_writes": True}],
        ], errors=[RuntimeError("réponse réseau perdue"), None])
        result = run(client, report(entry(), entry("pfl-event-2")), publish=True)
        self.assert_outcome(result, "publication_state_unknown", 1)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(client.execute_calls, 1)
        self.assertEqual(result["events"][0]["status"], "publication_state_unknown")
        self.assertEqual(result["events"][1]["status"], "not_attempted")
        self.assertNotIn("agenda_writes", result["events"][0])
        self.assertNotIn("journal_writes", result["events"][0])
        self.assertIsNone(result["database_writes"])

    def test_malformed_first_response_stops_the_remaining_batch(self):
        client = FakeRpc(responses=[[], [{"status": "published"}]])
        result = run(client, report(entry(), entry("pfl-event-2")), publish=True)
        self.assert_outcome(result, "publication_state_unknown", 1)
        self.assertEqual(len(client.calls), 1)
        self.assertEqual(result["events"][1]["status"], "not_attempted")
        self.assertEqual(result["events"][0]["failure_kind"], "rpc_response_invalid")

    def test_explicit_sql_refusal_does_not_stop_later_event_publication(self):
        client = FakeRpc(responses=[
            [{"status": "review_required", "reason": "snapshot_changed",
              "agenda_writes": False, "journal_writes": False}],
            [{"status": "published", "event_id": "pfl-event-2", "run_id": "run-123",
              "new_fights": 1, "repositioned_fights": 0, "final_positions_unique": True,
              "agenda_writes": True, "journal_writes": True}],
        ])
        result = run(client, report(entry(), entry("pfl-event-2")), publish=True)
        self.assert_outcome(result, "partial", 1)
        self.assertEqual(len(client.calls), 2)
        self.assertEqual(result["events"][0]["status"], "review_required")
        self.assertEqual(result["events"][1]["status"], "published")

    def test_checkpoint_failure_prevents_execute_and_marks_remaining_events_not_attempted(self):
        trace = publisher.contract.new_trace()
        client = FakeRpc()
        with self.assertRaises(publisher.contract.CheckpointError):
            run(client, report(entry(), entry("pfl-event-2")), publish=True, trace=trace,
                checkpoint=lambda _step, _event_id: "OSError")
        self.assertEqual(len(client.calls), 1)  # RPC query construit, mais aucun execute()
        self.assertEqual(client.execute_calls, 0)
        self.assertEqual(trace["partial_result"]["published"][0]["failure_kind"], "checkpoint_not_saved")
        self.assertEqual(trace["partial_result"]["published"][1]["classification"], "not_attempted")
        self.assertEqual(publisher.contract.trace_view(trace)["state"], "no_write_possible")

    def test_valid_publication_keeps_the_requested_event_id(self):
        client = FakeRpc([{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
                           "new_fights": 1, "repositioned_fights": 2,
                           "final_positions_unique": True, "agenda_writes": True,
                           "journal_writes": True}])
        result = run(client, report(entry()), publish=True)
        self.assert_outcome(result, "published", 0)
        self.assertEqual(result["events"][0]["event_id"], "pfl-event-1")

"""Résultat, code de sortie et échec du workflow lorsqu'une publication demandée est bloquée."""
from __future__ import annotations

import json
import re
import subprocess
import sys
import types
from pathlib import Path

import pytest

import pfl_position_publisher as publisher
from pfl_position_publisher import exit_code_for, run

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "daily-refresh.yml"


class FakeRpc:
    def __init__(self, response=None, error=None):
        self.response = response if response is not None else [{"status": "published", "agenda_writes": True}]
        self.error = error
        self.calls = []

    def rpc(self, name, args):
        self.calls.append((name, args))
        return self

    def execute(self):
        if self.error:
            raise self.error
        return type("Response", (), {"data": self.response})()


def evidence(status="verified"):
    return {"status": status, "reason": "" if status == "verified" else status}


def entry(event_id="pfl-event-1", plan_status="ready", valid=True, evidence_status="verified"):
    value = {
        "event_id": event_id,
        "position_reconciliation": {"write_plan_valid": valid, "status": plan_status},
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


def test_exit_codes_distinguish_success_blocked_and_technical_failure():
    assert [exit_code_for(name) for name in ("preview", "published", "no_change")] == [0, 0, 0]
    assert exit_code_for("publication_blocked") == 2
    assert [exit_code_for(name) for name in ("partial", "error", "stopped", "inconnu")] == [1, 1, 1, 1]


def test_successful_publication_is_reported_as_published_with_exit_zero():
    result = run(FakeRpc(), report(entry()), publish=True)
    assert (result["outcome"], result["exit_code"]) == ("published", 0)


def test_no_change_is_a_normal_outcome_without_database_call():
    client = FakeRpc()
    result = run(client, report(entry(plan_status="no_changes")), publish=True)
    assert (result["outcome"], result["exit_code"]) == ("no_change", 0)
    assert client.calls == []


def test_idempotent_replay_is_a_normal_outcome():
    client = FakeRpc([{"status": "already_published", "agenda_writes": False}])
    result = run(client, report(entry()), publish=True)
    assert (result["outcome"], result["exit_code"]) == ("no_change", 0)


def test_preview_never_fails_even_when_events_are_blocked():
    client = FakeRpc()
    result = run(client, report(entry(evidence_status="absent"), entry("pfl-event-2", valid=False)), publish=False)
    assert (result["outcome"], result["exit_code"]) == ("preview", 0)
    assert client.calls == []


@pytest.mark.parametrize("blocked_entry", [
    entry(evidence_status="absent"),
    entry(evidence_status=None),
    entry(valid=False),
])
def test_requested_publication_that_is_blocked_fails(blocked_entry):
    client = FakeRpc()
    result = run(client, report(blocked_entry), publish=True)
    assert result["status"] == "blocked"
    assert (result["outcome"], result["exit_code"]) == ("publication_blocked", 2)
    assert result["database_writes"] is False
    assert client.calls == []


@pytest.mark.parametrize("sql_status", ["review_required", "disabled"])
def test_refusal_returned_by_the_database_fails(sql_status):
    client = FakeRpc([{"status": sql_status, "reason": "x", "agenda_writes": False}])
    result = run(client, report(entry()), publish=True)
    assert (result["outcome"], result["exit_code"]) == ("publication_blocked", 2)
    assert result["database_writes"] is False


def test_unsaved_report_with_publication_requested_fails():
    client = FakeRpc()
    result = run(client, report(entry(), saved=False), publish=True)
    assert (result["outcome"], result["exit_code"]) == ("publication_blocked", 2)
    assert client.calls == []


def test_blocked_event_next_to_a_legitimate_no_change_still_fails():
    result = run(FakeRpc(), report(entry(plan_status="no_changes"), entry("pfl-event-2", evidence_status="invalid")),
                 publish=True)
    assert (result["outcome"], result["exit_code"]) == ("publication_blocked", 2)


def test_partial_and_technical_errors_use_exit_code_one():
    partial = run(FakeRpc(), report(entry(), entry("pfl-event-2", evidence_status="absent")), publish=True)
    assert (partial["outcome"], partial["exit_code"]) == ("partial", 1)
    failing = run(FakeRpc(error=RuntimeError("réseau")), report(entry()), publish=True)
    assert (failing["outcome"], failing["exit_code"]) == ("error", 1)
    assert failing["events"][0]["agenda_writes"] is False


def run_cli(monkeypatch, tmp_path, report_data, *flags, client=None):
    report_path = tmp_path / "report.json"
    output_path = tmp_path / "result.json"
    if isinstance(report_data, str):
        report_path.write_text(report_data, encoding="utf-8")
    else:
        report_path.write_text(json.dumps(report_data), encoding="utf-8")
    module = types.ModuleType("pfl_update_event_run")
    module.supabase_client = lambda: client
    monkeypatch.setitem(sys.modules, "pfl_update_event_run", module)
    monkeypatch.setattr(sys, "argv", ["pfl_position_publisher.py", "--report", str(report_path),
                                      "--output", str(output_path), *flags])
    code = publisher.main()
    return code, json.loads(output_path.read_text(encoding="utf-8"))


def test_cli_returns_two_and_writes_the_result_when_publication_is_blocked(monkeypatch, tmp_path):
    client = FakeRpc()
    code, result = run_cli(monkeypatch, tmp_path, report(entry(evidence_status="absent")), "--publish", client=client)
    assert code == 2
    assert result["outcome"] == "publication_blocked"
    assert client.calls == []


def test_cli_returns_zero_for_preview_publication_and_no_change(monkeypatch, tmp_path):
    code, result = run_cli(monkeypatch, tmp_path, report(entry(evidence_status="absent")), client=None)
    assert (code, result["outcome"]) == (0, "preview")
    code, result = run_cli(monkeypatch, tmp_path, report(entry()), "--publish", client=FakeRpc())
    assert (code, result["outcome"]) == (0, "published")
    code, result = run_cli(monkeypatch, tmp_path, report(entry(plan_status="no_changes")), "--publish", client=FakeRpc())
    assert (code, result["outcome"]) == (0, "no_change")


def test_cli_returns_one_for_unreadable_or_invalid_reports(monkeypatch, tmp_path):
    code, result = run_cli(monkeypatch, tmp_path, "{pas du json", "--publish")
    assert (code, result["outcome"], result["database_writes"]) == (1, "stopped", False)
    code, result = run_cli(monkeypatch, tmp_path, {"mode": "autre"}, "--publish")
    assert (code, result["outcome"]) == (1, "stopped")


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


def run_control(tmp_path, position_outcome):
    items = ["pfl_discovery=success", "pfl_guardrails=success", "pfl_reconciliation=success",
             f"pfl_position_publish={position_outcome}", "pfl_publisher=success"]
    summary = tmp_path / "summary.md"
    completed = subprocess.run(["bash", "-c", control_script()], capture_output=True, text=True,
                               env={"PATH": "/usr/bin:/bin", "PFL_STEPS": " ".join(items),
                                    "GITHUB_STEP_SUMMARY": str(summary)})
    return completed.returncode


def test_workflow_publication_step_is_wired_to_the_failure_control():
    step = workflow_step("Prévisualiser ou publier la répartition complète des cartes PFL")
    assert "id: pfl_position_publish" in step
    assert "continue-on-error: true" in step
    assert "collector/pfl_position_publisher.py" in step
    text = WORKFLOW.read_text(encoding="utf-8")
    assert "pfl_position_publish=${{ steps.pfl_position_publish.outcome }}" in text


def test_workflow_fails_when_the_publication_step_exits_with_an_error(tmp_path):
    assert run_control(tmp_path, "failure") == 1


def test_workflow_stays_green_when_the_publication_step_succeeds_or_is_skipped(tmp_path):
    assert run_control(tmp_path, "success") == 0
    assert run_control(tmp_path, "skipped") == 0

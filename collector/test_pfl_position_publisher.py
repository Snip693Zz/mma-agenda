from __future__ import annotations

from pfl_position_publisher import run


class FakeRpc:
    def __init__(self, response):
        self.response = response
        self.calls = []

    def rpc(self, name, args):
        self.calls.append((name, args))
        return self

    def execute(self):
        return type("Response", (), {"data": self.response})()


def sample_report():
    return {
        "mode": "pfl_reconciliation_report",
        "saved": {"ingest_run_id": "run-123"},
        "reports": [
            {
                "event_id": "pfl-event-1",
                "position_reconciliation": {
                    "write_plan_valid": True,
                    "status": "ready",
                },
            }
        ],
    }


def test_preview_is_local_and_does_not_call_database():
    client = FakeRpc([{"status": "preview", "agenda_writes": False}])
    result = run(client, sample_report(), publish=False)

    assert result["status"] == "preview"
    assert result["database_writes"] is False
    assert result["events"][0]["planned_new_fights"] == 0
    assert client.calls == []


def test_publish_calls_transaction_function_with_apply():
    client = FakeRpc([{"status": "published", "agenda_writes": True}])
    result = run(client, sample_report(), publish=True)

    assert result["status"] == "published"
    assert result["database_writes"] is True
    assert client.calls[0][1]["p_apply"] is True


def test_invalid_plan_is_not_sent_to_database():
    client = FakeRpc([])
    report = sample_report()
    report["reports"][0]["position_reconciliation"]["write_plan_valid"] = False
    result = run(client, report, publish=True)

    assert result["status"] == "blocked"
    assert result["events"][0]["status"] == "blocked"
    assert client.calls == []


def test_no_changes_plan_does_not_call_database():
    client = FakeRpc([])
    report = sample_report()
    report["reports"][0]["position_reconciliation"]["status"] = "no_changes"
    result = run(client, report, publish=True)

    assert result["events"][0]["status"] == "already_present"
    assert result["status"] == "already_present"
    assert client.calls == []


def test_unsaved_report_is_blocked_without_database_call():
    client = FakeRpc([])
    report = sample_report()
    report["saved"] = {}
    result = run(client, report, publish=True)

    assert result["status"] == "blocked"
    assert result["reason"] == "reconciliation_report_not_saved"
    assert client.calls == []


def test_unsaved_report_can_still_be_previewed_locally():
    report = sample_report()
    report["saved"] = {}
    result = run(None, report, publish=False)

    assert result["status"] == "preview"
    assert result["database_writes"] is False
    assert result["events"][0]["status"] == "preview"

def test_repeated_publication_is_reported_as_idempotent_success():
    client = FakeRpc([{"status": "already_published", "agenda_writes": False}])
    result = run(client, sample_report(), publish=True)

    assert result["status"] == "already_present"
    assert result["database_writes"] is False
    assert client.calls[0][1]["p_apply"] is True

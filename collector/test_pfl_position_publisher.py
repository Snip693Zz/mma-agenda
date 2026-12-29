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


def verified_evidence():
    return {
        "status": "verified",
        "reason": "",
        "algorithm": "sha256_utf8_after_redact",
        "received": {
            "card_html_sha256": "a" * 64,
            "page_html_sha256": "b" * 64,
            "http_status": 200,
            "fetched_at": "2026-12-12T03:59:58.123Z",
        },
        "computed": {"card_html_sha256": "a" * 64, "page_html_sha256": "b" * 64},
    }


def sample_report():
    return {
        "mode": "pfl_reconciliation_report",
        "saved": {"ingest_run_id": "run-123"},
        "reports": [
            {
                "event_id": "pfl-event-1",
                "source_evidence": verified_evidence(),
                "position_reconciliation": {
                    "write_plan_valid": True,
                    "stable_fight_identity_verified": True,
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
    assert result["events"][0]["source_evidence_status"] == "verified"
    assert client.calls == []


def test_publish_calls_transaction_function_with_apply():
    client = FakeRpc([{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
                              "new_fights": 1, "repositioned_fights": 2,
                              "final_positions_unique": True, "agenda_writes": True,
                              "journal_writes": True}])
    result = run(client, sample_report(), publish=True)

    assert result["status"] == "published"
    assert result["database_writes"] is True
    assert client.calls[0][1]["p_apply"] is True


def test_publish_refuses_when_stable_fight_identity_is_not_verified():
    client = FakeRpc([])
    report = sample_report()
    del report["reports"][0]["position_reconciliation"]["stable_fight_identity_verified"]
    result = run(client, report, publish=True)

    assert result["status"] == "blocked"
    assert result["events"][0]["reason"] == "stable_fight_identity_unavailable"
    assert result["events"][0]["agenda_writes"] is False
    assert client.calls == []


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
    client = FakeRpc([{"status": "already_published", "event_id": "pfl-event-1", "agenda_writes": False, "journal_writes": False}])
    result = run(client, sample_report(), publish=True)

    assert result["status"] == "already_present"
    assert result["database_writes"] is False
    assert client.calls[0][1]["p_apply"] is True


def test_publish_refuses_event_without_verified_evidence_and_never_calls_database():
    cases = {
        "absent": {"status": "absent", "reason": "evidence_absent"},
        "invalid": {"status": "invalid", "reason": "card_fingerprint_mismatch"},
        "unknown": {"status": "pending", "reason": ""},
        "no_status": {"reason": "x"},
        "bad_status_type": {"status": 1, "reason": "x"},
        "not_an_object": "verified",
    }
    for name, evidence in cases.items():
        client = FakeRpc([{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
                              "new_fights": 1, "repositioned_fights": 2,
                              "final_positions_unique": True, "agenda_writes": True,
                              "journal_writes": True}])
        report = sample_report()
        report["reports"][0]["source_evidence"] = evidence
        result = run(client, report, publish=True)
        event = result["events"][0]
        assert event["status"] == "blocked", name
        assert event["reason"] == "source_evidence_not_verified", name
        assert event["agenda_writes"] is False, name
        assert result["status"] == "blocked", name
        assert result["database_writes"] is False, name
        assert client.calls == [], name


def test_publish_refuses_event_when_evidence_key_is_missing():
    client = FakeRpc([{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
                              "new_fights": 1, "repositioned_fights": 2,
                              "final_positions_unique": True, "agenda_writes": True,
                              "journal_writes": True}])
    report = sample_report()
    del report["reports"][0]["source_evidence"]
    result = run(client, report, publish=True)

    assert result["events"][0]["reason"] == "source_evidence_not_verified"
    assert result["events"][0]["source_evidence_status"] == "missing"
    assert client.calls == []


def test_refusal_reports_the_evidence_status_and_reason_without_changing_them():
    client = FakeRpc([])
    report = sample_report()
    report["reports"][0]["source_evidence"] = {"status": "invalid", "reason": "page_fingerprint_mismatch"}
    result = run(client, report, publish=True)

    event = result["events"][0]
    assert event["source_evidence_status"] == "invalid"
    assert event["source_evidence_reason"] == "page_fingerprint_mismatch"
    assert report["reports"][0]["source_evidence"] == {"status": "invalid", "reason": "page_fingerprint_mismatch"}


def test_preview_reports_evidence_status_without_blocking():
    for evidence, expected in (
        ({"status": "absent", "reason": "evidence_absent"}, "absent"),
        ({"status": "invalid", "reason": "x"}, "invalid"),
        (None, "missing"),
    ):
        client = FakeRpc([])
        report = sample_report()
        if evidence is None:
            del report["reports"][0]["source_evidence"]
        else:
            report["reports"][0]["source_evidence"] = evidence
        result = run(client, report, publish=False)
        assert result["status"] == "preview"
        assert result["events"][0]["status"] == "preview"
        assert result["events"][0]["source_evidence_status"] == expected
        assert client.calls == []


def test_only_events_with_verified_evidence_reach_the_database():
    client = FakeRpc([{"status": "published", "event_id": "pfl-event-1", "run_id": "run-123",
                              "new_fights": 1, "repositioned_fights": 2,
                              "final_positions_unique": True, "agenda_writes": True,
                              "journal_writes": True}])
    report = sample_report()
    second = {
        "event_id": "pfl-event-2",
        "source_evidence": {"status": "absent", "reason": "evidence_absent"},
        "position_reconciliation": {"write_plan_valid": True, "status": "ready"},
    }
    report["reports"].append(second)
    result = run(client, report, publish=True)

    assert [call[1]["p_event_id"] for call in client.calls] == ["pfl-event-1"]
    assert result["status"] == "partial"
    assert result["published_events"] == 1
    assert result["events"][1]["reason"] == "source_evidence_not_verified"


def test_no_changes_plan_does_not_require_evidence():
    client = FakeRpc([])
    report = sample_report()
    report["reports"][0]["position_reconciliation"]["status"] = "no_changes"
    del report["reports"][0]["source_evidence"]
    result = run(client, report, publish=True)

    assert result["events"][0]["status"] == "already_present"
    assert client.calls == []

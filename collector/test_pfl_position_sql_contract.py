from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "supabase/migrations/20261219235512_pfl_position_reconciliation_v1.sql"


def test_publisher_contract_targets_the_versioned_production_migration():
    sql = MIGRATION.read_text(encoding="utf-8")
    assert "CREATE OR REPLACE FUNCTION public.publish_pfl_position_reconciliation_v1" in sql
    assert "SECURITY DEFINER" in sql
    assert "SET search_path = ''" in sql
    assert "VALUES ('position_reconciliation_v1', false)" in sql
    assert "GRANT EXECUTE ON FUNCTION public.publish_pfl_position_reconciliation_v1" in sql
    assert "TO service_role" in sql


def test_publisher_migration_enforces_verified_collection_evidence():
    sql = MIGRATION.read_text(encoding="utf-8")
    for needle in (
        "source_evidence_not_verified",
        "sha256_utf8_after_redact",
        "source_evidence_http_status_invalid",
        "source_evidence_fetched_at_invalid",
        "source_evidence_fetched_after_report",
        "source_evidence_stale",
    ):
        assert needle in sql, needle


def test_publisher_migration_keeps_preview_read_only_and_apply_locked():
    sql = MIGRATION.read_text(encoding="utf-8")
    apply_guard = sql.index("IF p_apply THEN")
    first_lock = sql.index("LOCK TABLE public.ingest_runs IN SHARE MODE;")
    assert apply_guard < first_lock
    assert "LOCK TABLE public.events, public.event_cards, public.fights IN SHARE ROW EXCLUSIVE MODE;" in sql
    assert "Une prévisualisation est strictement en lecture seule" in sql


def test_publisher_preview_is_explicitly_local_only():
    publisher = (ROOT / "collector/pfl_position_publisher.py").read_text(encoding="utf-8")
    assert "prévisualisation locale du plan" in publisher
    assert '"preview_scope": None if publish else "local_plan_only"' in publisher


def test_postgres_publisher_fixture_executes_the_versioned_migration():
    fixture = (ROOT / "tests/postgres/pfl_position_publisher.sql").read_text(encoding="utf-8")
    assert r"\ir ../../supabase/migrations/20261219235512_pfl_position_reconciliation_v1.sql" in fixture


def test_workflow_stops_later_pfl_publications_after_position_publisher_failure():
    workflow = (ROOT / ".github/workflows/daily-refresh.yml").read_text(encoding="utf-8")
    assert "id: pfl_position_publish" in workflow
    assert "steps.pfl_position_publish.outcome == 'success'" in workflow
    assert "steps.pfl_position_publish.outcome == 'success' && steps.pfl_publisher.outcome == 'success'" in workflow

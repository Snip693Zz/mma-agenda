from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MIGRATION = ROOT / "supabase/migrations/20261219235512_pfl_position_reconciliation_v1.sql"
IDENTITY_GUARD_MIGRATION = ROOT / "supabase/migrations/20261229120000_preserve_fight_identity_in_publishers.sql"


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

def test_write_capable_refresh_is_not_triggered_by_ordinary_pushes():
    workflow = (ROOT / ".github/workflows/daily-refresh.yml").read_text(encoding="utf-8")
    assert "github.event_name != 'push' || contains(github.event.head_commit.message, '[run-daily-refresh]')" in workflow


def test_fight_identity_guard_migration_patches_all_destructive_official_publishers():
    sql = IDENTITY_GUARD_MIGRATION.read_text(encoding="utf-8")
    assert "publish_ufc_card_update_v1(uuid)" in sql
    assert "publish_pfl_position_reconciliation_v1(uuid,text,boolean)" in sql
    assert "publish_pfl_card_refresh_v1(uuid)" in sql
    assert sql.count("stable_fight_identity_unavailable") >= 3


def test_pfl_publisher_requires_an_explicit_stable_identity_proof_before_rpc():
    publisher = (ROOT / "collector/pfl_position_publisher.py").read_text(encoding="utf-8")
    assert 'plan.get("stable_fight_identity_verified") is not True' in publisher
    assert '"stable_fight_identity_unavailable"' in publisher


def test_full_migration_replay_count_includes_the_identity_writer_privilege_migration():
    replay = (ROOT / "tests/postgres/test_registry_migration_replay.sh").read_text(encoding="utf-8")
    assert 'if [ "$count" -ne 45 ]; then' in replay
    assert "attendu : 45" in replay

def test_identity_guard_migration_fails_if_a_required_publisher_is_missing():
    sql = IDENTITY_GUARD_MIGRATION.read_text(encoding="utf-8")
    assert sql.count("IF v_oid IS NULL THEN") == 3
    assert sql.count("Required publisher function missing:") == 3

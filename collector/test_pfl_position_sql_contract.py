from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_pfl_position_sql_proposal_keeps_publication_disabled_by_default():
    sql = (ROOT / "docs/proposals/pfl_position_reconciliation_v1.sql").read_text(encoding="utf-8")
    assert "VALUES ('position_reconciliation_v1', false)" in sql
    assert "SET search_path = ''" in sql
    assert "CREATE EXTENSION IF NOT EXISTS unaccent WITH SCHEMA extensions" in sql
    assert "normalize(btrim(p->>'fighter_a'), NFKD)" in sql
    assert "public.pfl_position_pair_v1" in sql
    assert "encode(sha256(convert_to('pfl-position-v1:' || p_event_id || ':' || p_run_id::text, 'UTF8')), 'hex')" in sql
    assert "REVOKE ALL ON FUNCTION public.publish_pfl_position_reconciliation_v1" in sql
    assert "GRANT EXECUTE ON FUNCTION public.publish_pfl_position_reconciliation_v1" in sql
    assert "TO service_role" in sql


def test_pfl_position_sql_proposal_uses_atomic_repositioning_and_snapshot_checks():
    sql = (ROOT / "docs/proposals/pfl_position_reconciliation_v1.sql").read_text(encoding="utf-8")
    assert "LOCK TABLE public.events, public.event_cards, public.fights IN SHARE ROW EXCLUSIVE MODE" in sql
    assert "active_fight_snapshot_changed" in sql
    assert "active_card_snapshot_changed" in sql
    assert "newer_reconciliation_report_exists" in sql
    assert "proposal.ingest_run_id = p_run_id" not in sql
    assert "public.publication_url_v1(proposal.source_url, false)" in sql
    assert "Temporary position offset would overflow integer" in sql
    assert "UPDATE public.fights f" in sql
    assert "final_positions_unique" in sql


def test_pfl_position_postgres_fixture_mirrors_production_proposal_constraints():
    fixture = (ROOT / "tests/postgres/pfl_position_publisher.sql").read_text(encoding="utf-8")
    assert "ingest_run_id uuid NOT NULL" in fixture
    assert "source_url text NOT NULL" in fixture
    assert "journal_key ~ '^[0-9a-f]{64}$'" in fixture
    assert "CONSTRAINT proposals_journal_key_guard CHECK" in fixture
    assert "Publication journal key does not match the production 64-hex contract" in fixture

from pathlib import Path


MIGRATION = (
    Path(__file__).resolve().parents[1]
    / "supabase"
    / "migrations"
    / "20261219235512_pfl_position_reconciliation_v1.sql"
)


def test_position_json_validator_rejects_non_integer_and_out_of_range_values():
    sql = MIGRATION.read_text(encoding="utf-8")
    start = sql.index("CREATE OR REPLACE FUNCTION public.pfl_position_is_int32_v1")
    end = sql.index("$function$;", start)
    validator = sql[start:end]

    assert "CASE" in validator
    assert "jsonb_typeof(p) = 'number'" in validator
    assert "(p::text)::numeric = trunc((p::text)::numeric)" in validator
    assert "(p::text)::numeric BETWEEN 0 AND 2147483647" in validator


def test_all_position_snapshots_use_the_strict_json_integer_validator():
    sql = MIGRATION.read_text(encoding="utf-8")

    required_checks = (
        "pfl_position_is_int32_v1(v_desired->'position')",
        "pfl_position_is_int32_v1(v_desired->'card_position')",
        "pfl_position_is_int32_v1(v_desired#>'{current,card_position}')",
        "pfl_position_is_int32_v1(v_desired#>'{current,position}')",
    )
    for check in required_checks:
        assert check in sql, f"Missing strict integer validation: {check}"


def test_global_table_locks_are_only_taken_for_apply_mode():
    sql = MIGRATION.read_text(encoding="utf-8")
    apply_guard = sql.index("IF p_apply THEN")
    first_lock = sql.index("LOCK TABLE public.events")
    second_lock = sql.index("LOCK TABLE public.proposals")

    assert apply_guard < first_lock < second_lock
    assert "Une prévisualisation est strictement en lecture seule" in sql


def test_preview_does_not_take_event_or_fight_row_locks_and_apply_guards_new_runs():
    sql = MIGRATION.read_text(encoding="utf-8")
    preview_event = sql.index("SELECT * INTO v_event FROM public.events WHERE id = p_event_id;")
    preview_run = sql.index("SELECT * INTO v_run FROM public.ingest_runs WHERE id = p_run_id;", preview_event)
    apply_ingest_lock = sql.index("LOCK TABLE public.ingest_runs IN SHARE MODE;")
    assert apply_ingest_lock < preview_event
    assert "IF p_apply THEN" in sql[apply_ingest_lock - 400:apply_ingest_lock]
    fight_lock = sql.index("PERFORM 1\n    FROM public.fights f")
    fight_loop = sql.index("FOR v_current IN", fight_lock)
    assert "IF p_apply THEN" in sql[fight_lock - 100:fight_lock]
    assert "FOR UPDATE OF f" not in sql[fight_loop:fight_loop + 300]
    assert preview_run > preview_event



def test_preview_does_not_lock_publication_policy_row():
    sql = MIGRATION.read_text(encoding="utf-8")
    policy_branch = sql[sql.index("IF p_apply THEN"):sql.index("IF NOT FOUND THEN")]
    assert "FOR SHARE;" in policy_branch
    assert "WHERE policy_key = 'position_reconciliation_v1';" in policy_branch
    assert "WHERE policy_key = 'position_reconciliation_v1'\n    FOR SHARE;" in policy_branch

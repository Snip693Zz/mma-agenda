import unittest

from scripts.supabase_migration_history import (
    classify_history,
    parse_migration_table,
    validate_database_url,
)


def table(local: str, remote: str) -> str:
    remote_versions = remote.splitlines() if remote else [""]
    rows = "\n".join(f"│ {local} │ {version} │" for version in remote_versions)
    return f"┌──────────────────────────────────────┐\n│ Local          │ Remote         │\n├──────────────────────────────────────┤\n{rows}\n└──────────────────────────────────────┘"


def cli_v3_remote_table(local: str, remote: str) -> str:
    remote_versions = remote.splitlines() if remote else [""]
    rows = "\n".join(
        f"│ {local} │ {version} │ 2026-12-20 02:07:26 │"
        for version in remote_versions
    )
    return (
        "Target: custom Postgres (aws-0-eu-central-1.pooler.supabase.com:5432)\n"
        "┌──────────────────┬──────────────────┬──────────────────────┐\n"
        "│     LOCAL DB     │      REMOTE      │      TIME (UTC)      │\n"
        "├──────────────────┼──────────────────┼──────────────────────┤\n"
        f"{rows}\n"
        "└──────────────────┴──────────────────┴──────────────────────┘\n"
    )


class MigrationHistoryTests(unittest.TestCase):
    def test_old_version_only(self):
        self.assertEqual(classify_history(table("20261219235512", "20261220020726")), "old_only")

    def test_correct_version_only(self):
        self.assertEqual(classify_history(table("20261219235512", "20261219235512")), "correct_only")

    def test_interrupted_repair_state(self):
        self.assertEqual(classify_history(table("20261219235512", "")), "neither")

    def test_conflicting_versions_fail_closed(self):
        self.assertEqual(
            classify_history(table("20261219235512", "20261220020726\n20261219235512")),
            "conflict",
        )

    def test_cli_v3_local_db_header_and_time_column(self):
        self.assertEqual(
            classify_history(cli_v3_remote_table("20261219235512", "20261220020726")),
            "old_only",
        )

    def test_cli_v3_empty_remote_cell(self):
        self.assertEqual(
            classify_history(cli_v3_remote_table("20261219235512", "")),
            "neither",
        )

    def test_missing_local_file_fails(self):
        with self.assertRaisesRegex(ValueError, "Local migration"):
            classify_history(table("", "20261220020726"))

    def test_unrecognized_cli_output_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "recognizable LOCAL/REMOTE header"):
            parse_migration_table("Supabase CLI changed its output format")

    def test_malformed_migration_row_fails_closed(self):
        malformed = "┌────┐\n│ LOCAL │ REMOTE │\n├────┤\n│ 20261219235512 │ unexpected │\n└────┘"
        with self.assertRaisesRegex(ValueError, "Unrecognized row"):
            parse_migration_table(malformed)

    def test_direct_project_uri(self):
        self.assertEqual(
            validate_database_url(
                "postgresql://postgres:secret@db.wxrxjwfktdviiasixupk.supabase.co:5432/postgres"
            ),
            "direct",
        )

    def test_pooler_project_uri(self):
        self.assertEqual(
            validate_database_url(
                "postgres://postgres.wxrxjwfktdviiasixupk:secret@aws-0-eu-west-1.pooler.supabase.com:6543/postgres"
            ),
            "pooler",
        )

    def test_wrong_project_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_database_url("postgres://postgres:secret@db.other.supabase.co:5432/postgres")

    def test_wrong_database_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "postgres database"):
            validate_database_url(
                "postgres://postgres:secret@db.wxrxjwfktdviiasixupk.supabase.co:5432/other"
            )

    def test_missing_secret_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            validate_database_url("")


if __name__ == "__main__":
    unittest.main()

import unittest

from scripts.supabase_migration_history import (
    classify_history,
    validate_database_url,
)


def table(local: str, remote: str) -> str:
    return f"""\u250c\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2510
\u2502 Local          \u2502 Remote         \u2502
\u251c\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2524
\u2502 {local} \u2502 {remote} \u2502
\u2514\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2500\u2518"""


class MigrationHistoryTests(unittest.TestCase):
    def test_old_version_only(self):
        self.assertEqual(classify_history(table("20261219235512", "20261220020726")), "old_only")

    def test_correct_version_only(self):
        self.assertEqual(classify_history(table("20261219235512", "20261219235512")), "correct_only")

    def test_interrupted_repair_state(self):
        self.assertEqual(classify_history(table("20261219235512", "")), "neither")

    def test_conflicting_versions_fail_closed(self):
        self.assertEqual(classify_history(table("20261219235512", "20261220020726\n20261219235512")), "conflict")

    def test_missing_local_file_fails(self):
        with self.assertRaisesRegex(ValueError, "Local migration"):
            classify_history(table("", "20261220020726"))

    def test_direct_project_uri(self):
        self.assertEqual(validate_database_url("postgresql://postgres:secret@db.wxrxjwfktdviiasixupk.supabase.co:5432/postgres"), "direct")

    def test_pooler_project_uri(self):
        self.assertEqual(validate_database_url("postgres://postgres.wxrxjwfktdviiasixupk:secret@aws-0-eu-west-1.pooler.supabase.com:6543/postgres"), "pooler")

    def test_wrong_project_is_rejected(self):
        with self.assertRaises(ValueError):
            validate_database_url("postgres://postgres:secret@db.other.supabase.co:5432/postgres")

    def test_secret_is_not_required_in_error(self):
        with self.assertRaises(ValueError):
            validate_database_url("")


if __name__ == "__main__":
    unittest.main()

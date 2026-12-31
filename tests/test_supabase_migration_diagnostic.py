import unittest

from scripts.supabase_migration_diagnostic import redact, summarize_stdout


class SupabaseMigrationDiagnosticTests(unittest.TestCase):
    def test_redacts_exact_database_password(self):
        self.assertNotIn("secret-value", redact("failed secret-value", "secret-value"))

    def test_redacts_postgres_url_password(self):
        value = "postgresql://postgres:topsecret@db.example.com:5432/postgres"
        cleaned = redact(value, "")
        self.assertNotIn("topsecret", cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_redacts_bearer_token(self):
        cleaned = redact("Authorization: Bearer abc.def.ghi", "")
        self.assertNotIn("abc.def.ghi", cleaned)
        self.assertIn("[REDACTED]", cleaned)

    def test_redacts_password_assignment(self):
        cleaned = redact("password=topsecret", "")
        self.assertNotIn("topsecret", cleaned)

    def test_summarizes_migration_json_without_listing_rows(self):
        value = '{"message":"Migrations listed","migrations":[{"local":"1","remote":"1","time":""}]}'
        summary = summarize_stdout(value, "")
        self.assertIn("nombre de lignes de migrations=1", summary)
        self.assertNotIn('"local"', summary)


if __name__ == "__main__":
    unittest.main()

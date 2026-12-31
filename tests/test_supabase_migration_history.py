import json
import unittest

from scripts.supabase_migration_diagnostic import (\n    redact,\n    summarize_stdout,\n    summarize_target_versions,\n)
from scripts.supabase_migration_history import (
    EXPECTED,
    INCORRECT,
    MUST_REMAIN_UNAPPLIED,
    classify_history,
    validate_database_url,
)


def payload(remote_versions=()):
    migrations = [
        {"local": EXPECTED, "remote": "", "time": ""},
        {"local": MUST_REMAIN_UNAPPLIED, "remote": "", "time": ""},
    ]
    for version in remote_versions:
        migrations.append({"local": "", "remote": version, "time": "2026-12-31"})
    return json.dumps({"message": "Migrations listed", "migrations": migrations})


class MigrationHistoryTests(unittest.TestCase):
    def test_incorrect_version_only(self):
        self.assertEqual(classify_history(payload([INCORRECT])), "incorrect_only")

    def test_correct_version_only(self):
        self.assertEqual(classify_history(payload([EXPECTED])), "correct_only")

    def test_interrupted_repair_state(self):
        self.assertEqual(classify_history(payload()), "neither")

    def test_both_versions_fail_closed(self):
        with self.assertRaisesRegex(ValueError, "Both historical versions"):
            classify_history(payload([EXPECTED, INCORRECT]))

    def test_1800_must_remain_unapplied(self):
        with self.assertRaisesRegex(ValueError, "already recorded remotely"):
            classify_history(payload([INCORRECT, MUST_REMAIN_UNAPPLIED]))

    def test_missing_expected_local_file_fails(self):
        value = json.loads(payload([INCORRECT]))
        value["migrations"] = [
            row for row in value["migrations"] if row["local"] != EXPECTED
        ]
        with self.assertRaisesRegex(ValueError, "Required local migration"):
            classify_history(json.dumps(value))

    def test_incorrect_version_must_not_exist_locally(self):
        value = json.loads(payload([INCORRECT]))
        value["migrations"].append(
            {"local": INCORRECT, "remote": "", "time": ""}
        )
        with self.assertRaisesRegex(ValueError, "unexpectedly exists locally"):
            classify_history(json.dumps(value))

    def test_invalid_json_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "not valid JSON"):
            classify_history("not-json")

    def test_wrong_envelope_fails_closed(self):
        value = json.loads(payload())
        value["message"] = "unexpected"
        with self.assertRaisesRegex(ValueError, "envelope"):
            classify_history(json.dumps(value))

    def test_malformed_row_fails_closed(self):
        value = json.loads(payload())
        value["migrations"][0]["remote"] = None
        with self.assertRaisesRegex(ValueError, "malformed row"):
            classify_history(json.dumps(value))

    def test_invalid_version_fails_closed(self):
        value = json.loads(payload())
        value["migrations"].append(
            {"local": "", "remote": "not-a-version", "time": ""}
        )
        with self.assertRaisesRegex(ValueError, "invalid version"):
            classify_history(json.dumps(value))

    def test_duplicate_remote_version_fails_closed(self):
        value = payload([INCORRECT, INCORRECT])
        with self.assertRaisesRegex(ValueError, "duplicate remote"):
            classify_history(value)

    def test_empty_migrations_fails_closed(self):
        value = json.dumps({"message": "Migrations listed", "migrations": []})
        with self.assertRaisesRegex(ValueError, "no migration rows"):
            classify_history(value)


class SupabaseMigrationDiagnosticTests(unittest.TestCase):
    def test_reports_incorrect_version_and_required_unapplied_version(self):
        summary, consistent = summarize_target_versions(payload([INCORRECT]))
        self.assertTrue(consistent)
        self.assertIn(f"{EXPECTED}", summary)
        self.assertIn("historique Supabase=absente", summary.splitlines()[0])
        self.assertIn(f"{INCORRECT}", summary)
        self.assertIn("historique Supabase=enregistrée", summary.splitlines()[1])
        self.assertIn(f"{MUST_REMAIN_UNAPPLIED}", summary)
        self.assertIn("historique Supabase=absente", summary.splitlines()[2])
        self.assertIn("ancienne version incorrecte seule enregistrée", summary)

    def test_reports_canonical_version_only(self):
        summary, consistent = summarize_target_versions(payload([EXPECTED]))
        self.assertTrue(consistent)
        self.assertIn("version canonique seule enregistrée", summary)

    def test_reports_interrupted_state_without_writing(self):
        summary, consistent = summarize_target_versions(payload())
        self.assertTrue(consistent)
        self.assertIn("aucune des deux versions historiques enregistrée", summary)

    def test_reports_and_rejects_both_historical_versions(self):
        summary, consistent = summarize_target_versions(payload([EXPECTED, INCORRECT]))
        self.assertFalse(consistent)
        self.assertIn("INCOHÉRENT", summary)
        self.assertIn("historique Supabase=enregistrée", summary.splitlines()[0])
        self.assertIn("historique Supabase=enregistrée", summary.splitlines()[1])

    def test_reports_and_rejects_1800_recorded_remotely(self):
        summary, consistent = summarize_target_versions(payload([MUST_REMAIN_UNAPPLIED]))
        self.assertFalse(consistent)
        self.assertIn("1800", summary)
        self.assertIn("historique Supabase=enregistrée", summary.splitlines()[2])
        self.assertIn("INCOHÉRENT", summary)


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



class SupabaseMigrationDiagnosticJsonErrorTests(unittest.TestCase):
    def test_extracts_allowlisted_error_fields_from_json(self):
        value = json.dumps({
            "error": "Authentication failed",
            "code": "AUTH_ERROR",
            "message": "Database login rejected",
            "metadata": {"access_token": "must-not-appear"},
        })
        summary = summarize_stdout(value, "")
        self.assertIn("error='Authentication failed'", summary)
        self.assertIn("code='AUTH_ERROR'", summary)
        self.assertIn("message='Database login rejected'", summary)
        self.assertNotIn("must-not-appear", summary)
        self.assertNotIn("metadata", summary)

    def test_extracts_nested_error_message_and_hint(self):
        value = json.dumps({
            "error": {
                "message": "Connection refused",
                "hint": "Check network access",
            }
        })
        summary = summarize_stdout(value, "")
        self.assertIn("error.message='Connection refused'", summary)
        self.assertIn("error.hint='Check network access'", summary)

    def test_redacts_secret_inside_json_error_fields(self):
        value = json.dumps({"message": "Login failed for secret-value"})
        summary = summarize_stdout(value, "secret-value")
        self.assertNotIn("secret-value", summary)
        self.assertIn("[REDACTED]", summary)

    def test_redacts_api_key_assignments_and_supabase_key_formats(self):
        value = "access_token=topsecret sb_secret_abcdefghijklmnopqrstuvwxyz"
        cleaned = redact(value, "")
        self.assertNotIn("topsecret", cleaned)
        self.assertNotIn("sb_secret_abcdefghijklmnopqrstuvwxyz", cleaned)
        self.assertEqual(cleaned.count("[REDACTED]"), 2)

    def test_reports_unknown_json_keys_without_values(self):
        value = json.dumps({
            "unexpected": {"private_value": "do-not-print"},
            "request_id": "request-123",
        })
        summary = summarize_stdout(value, "")
        self.assertIn("clés de premier niveau", summary)
        self.assertIn("request_id", summary)
        self.assertNotIn("do-not-print", summary)
        self.assertNotIn("request-123", summary)


class SupabaseDatabaseUrlValidationTests(unittest.TestCase):
    VALID_URL = (
        "postgresql://postgres.wxrxjwfktdviiasixupk:encoded-password"
        "@aws-0-eu-west-1.pooler.supabase.com:5432/postgres?sslmode=require"
    )

    def test_accepts_expected_project_session_pooler_url(self):
        self.assertEqual(validate_database_url(self.VALID_URL), self.VALID_URL)

    def test_rejects_direct_database_host(self):
        value = self.VALID_URL.replace(
            "aws-0-eu-west-1.pooler.supabase.com",
            "db.wxrxjwfktdviiasixupk.supabase.co",
        )
        with self.assertRaisesRegex(ValueError, "shared pooler"):
            validate_database_url(value)

    def test_rejects_transaction_pooler_port(self):
        value = self.VALID_URL.replace(":5432/", ":6543/")
        with self.assertRaisesRegex(ValueError, "port 5432"):
            validate_database_url(value)

    def test_rejects_other_project_username(self):
        value = self.VALID_URL.replace(
            "postgres.wxrxjwfktdviiasixupk",
            "postgres.otherprojectref000000",
        )
        with self.assertRaisesRegex(ValueError, "expected Supabase project"):
            validate_database_url(value)

    def test_rejects_non_postgres_database(self):
        value = self.VALID_URL.replace("/postgres?", "/otherdb?")
        with self.assertRaisesRegex(ValueError, "postgres database"):
            validate_database_url(value)

    def test_rejects_missing_ssl_mode(self):
        value = self.VALID_URL.replace("?sslmode=require", "")
        with self.assertRaisesRegex(ValueError, "sslmode=require"):
            validate_database_url(value)

    def test_rejects_unsupported_ssl_mode(self):
        value = self.VALID_URL.replace("sslmode=require", "sslmode=disable")
        with self.assertRaisesRegex(ValueError, "query option"):
            validate_database_url(value)

    def test_rejects_missing_password(self):
        value = self.VALID_URL.replace(":encoded-password@", "@")
        with self.assertRaisesRegex(ValueError, "include the database password"):
            validate_database_url(value)

    def test_rejects_empty_url(self):
        with self.assertRaisesRegex(ValueError, "missing or empty"):
            validate_database_url("")

    def test_redacts_full_connection_url(self):
        from scripts.supabase_migration_diagnostic import redact

        cleaned = redact(f"connection={self.VALID_URL}", self.VALID_URL)
        self.assertNotIn("encoded-password", cleaned)
        self.assertNotIn(self.VALID_URL, cleaned)
        self.assertIn("[REDACTED]", cleaned)


if __name__ == "__main__":
    unittest.main()

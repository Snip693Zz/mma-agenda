import json
import unittest

from scripts.supabase_migration_history import (
    classify_history,
    parse_migration_json,
    parse_database_url,
)

HOST = "aws-0-eu-central-1.pooler.supabase.com"
PORT = 5432


def payload(remote_version: str = "20261220020726", **overrides) -> str:
    migrations = []
    if remote_version == "20261219235512":
        migrations.append(
            {
                "local": "20261219235512",
                "remote": "20261219235512",
                "time": "2026-12-19 23:55:12",
            }
        )
    elif remote_version:
        migrations.append(
            {"local": "", "remote": remote_version, "time": "2026-12-20 02:07:26"}
        )
        migrations.append(
            {"local": "20261219235512", "remote": "", "time": "2026-12-19 23:55:12"}
        )
    else:
        migrations.append(
            {"local": "20261219235512", "remote": "", "time": "2026-12-19 23:55:12"}
        )

    value = {
        "message": "Migrations listed",
        "target": {"kind": "db-url", "host": HOST, "port": PORT},
        "migrations": migrations,
    }
    value.update(overrides)
    return json.dumps(value)

def classify(value: str) -> str:
    return classify_history(value, HOST, PORT)


class MigrationHistoryTests(unittest.TestCase):
    def test_old_version_only(self):
        self.assertEqual(classify(payload()), "old_only")

    def test_correct_version_only(self):
        self.assertEqual(classify(payload("20261219235512")), "correct_only")

    def test_interrupted_repair_state(self):
        self.assertEqual(classify(payload("")), "neither")

    def test_conflicting_versions_fail_closed(self):
        value = json.loads(payload("20261219235512"))
        value["migrations"].append(
            {"local": "", "remote": "20261220020726", "time": "2026-12-20"}
        )
        self.assertEqual(classify(json.dumps(value)), "conflict")

    def test_cli_json_rows_with_local_only_and_remote_only(self):
        value = {
            "message": "Migrations listed",
            "target": {"kind": "db-url", "host": HOST, "port": PORT},
            "migrations": [
                {"local": "20261219235512", "remote": "", "time": ""},
                {"local": "", "remote": "20261220020726", "time": "2026-12-20"},
            ],
        }
        self.assertEqual(classify(json.dumps(value)), "old_only")

    def test_missing_local_migration_fails(self):
        value = json.loads(payload())
        value["migrations"][1]["local"] = "20261201000000"
        with self.assertRaisesRegex(ValueError, "Local migration"):
            classify(json.dumps(value))

    def test_incorrect_version_in_local_fails(self):
        value = json.loads(payload())
        value["migrations"].append(
            {"local": "20261220020726", "remote": "", "time": "2026-12-20"}
        )
        with self.assertRaisesRegex(ValueError, "Unexpected local migration"):
            classify(json.dumps(value))

    def test_invalid_json_fails_closed(self):
        with self.assertRaisesRegex(ValueError, "not valid JSON"):
            classify("Local | Remote")

    def test_wrong_envelope_fails_closed(self):
        value = json.loads(payload())
        value["message"] = "Unexpected"
        with self.assertRaisesRegex(ValueError, "envelope"):
            classify(json.dumps(value))

    def test_missing_target_fails_closed(self):
        value = json.loads(payload())
        del value["target"]
        with self.assertRaisesRegex(ValueError, "custom database URL"):
            classify(json.dumps(value))

    def test_wrong_target_kind_fails_closed(self):
        value = json.loads(payload())
        value["target"]["kind"] = "linked"
        with self.assertRaisesRegex(ValueError, "custom database URL"):
            classify(json.dumps(value))

    def test_missing_target_host_fails_closed(self):
        value = json.loads(payload())
        del value["target"]["host"]
        with self.assertRaisesRegex(ValueError, "target host"):
            classify(json.dumps(value))

    def test_wrong_target_host_fails_closed(self):
        value = json.loads(payload())
        value["target"]["host"] = "db.other.supabase.co"
        with self.assertRaisesRegex(ValueError, "does not match"):
            classify(json.dumps(value))

    def test_wrong_target_port_fails_closed(self):
        value = json.loads(payload())
        value["target"]["port"] = 6543
        with self.assertRaisesRegex(ValueError, "does not match"):
            classify(json.dumps(value))

    def test_malformed_row_fails_closed(self):
        value = json.loads(payload())
        value["migrations"][0]["remote"] = None
        with self.assertRaisesRegex(ValueError, "malformed row"):
            classify(json.dumps(value))

    def test_invalid_version_fails_closed(self):
        value = json.loads(payload())
        value["migrations"][0]["remote"] = "not-a-version"
        with self.assertRaisesRegex(ValueError, "invalid version"):
            classify(json.dumps(value))

    def test_duplicate_local_version_fails_closed(self):
        value = json.loads(payload())
        value["migrations"].append(
            {"local": "20261219235512", "remote": "", "time": "2026-12-19"}
        )
        with self.assertRaisesRegex(ValueError, "duplicate"):
            classify(json.dumps(value))

    def test_different_versions_in_same_row_fail_closed(self):
        value = json.loads(payload())
        value["migrations"][0]["local"] = "20261219235512"
        value["migrations"][0]["remote"] = "20261201000000"
        with self.assertRaisesRegex(ValueError, "different local and remote"):
            classify(json.dumps(value))

    def test_empty_row_fails_closed(self):
        value = json.loads(payload())
        value["migrations"][0] = {"local": "", "remote": "", "time": ""}
        with self.assertRaisesRegex(ValueError, "empty row"):
            classify(json.dumps(value))

    def test_empty_migrations_fails_closed(self):
        value = json.loads(payload())
        value["migrations"] = []
        with self.assertRaisesRegex(ValueError, "no migration rows"):
            classify(json.dumps(value))

    def test_direct_project_uri(self):
        self.assertEqual(
            parse_database_url(
                "postgresql://postgres:secret@db.wxrxjwfktdviiasixupk.supabase.co:5432/postgres"
            ),
            ("direct", "db.wxrxjwfktdviiasixupk.supabase.co", 5432),
        )

    def test_pooler_project_uri(self):
        self.assertEqual(
            parse_database_url(
                "postgres://postgres.wxrxjwfktdviiasixupk:secret@aws-0-eu-west-1.pooler.supabase.com:5432/postgres"
            ),
            ("pooler", "aws-0-eu-west-1.pooler.supabase.com", 5432),
        )

    def test_pooler_transaction_port_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "validated port 5432"):
            parse_database_url(
                "postgres://postgres.wxrxjwfktdviiasixupk:secret@aws-0-eu-west-1.pooler.supabase.com:6543/postgres"
            )

    def test_uri_query_parameters_are_rejected(self):
        with self.assertRaisesRegex(ValueError, "query parameters or a fragment"):
            parse_database_url(
                "postgres://postgres.wxrxjwfktdviiasixupk:secret@aws-0-eu-west-1.pooler.supabase.com:5432/postgres?host=other.example.com"
            )

    def test_uri_fragment_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "query parameters or a fragment"):
            parse_database_url(
                "postgres://postgres.wxrxjwfktdviiasixupk:secret@aws-0-eu-west-1.pooler.supabase.com:5432/postgres#other"
            )

    def test_version_with_surrounding_spaces_is_rejected(self):
        value = json.loads(payload())
        value["migrations"][0]["remote"] = " 20261220020726 "
        with self.assertRaisesRegex(ValueError, "invalid version"):
            classify(json.dumps(value))

    def test_wrong_project_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_database_url(
                "postgres://postgres:secret@db.other.supabase.co:5432/postgres"
            )

    def test_wrong_database_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "postgres database"):
            parse_database_url(
                "postgres://postgres:secret@db.wxrxjwfktdviiasixupk.supabase.co:5432/other"
            )

    def test_missing_port_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "validated port 5432"):
            parse_database_url(
                "postgres://postgres:secret@db.wxrxjwfktdviiasixupk.supabase.co/postgres"
            )

    def test_missing_secret_is_rejected(self):
        with self.assertRaisesRegex(ValueError, "missing"):
            parse_database_url("")


if __name__ == "__main__":
    unittest.main()

#!/usr/bin/env python3
"""Fail-closed checks for the one-time Supabase migration-history repair."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

EXPECTED = "20261230160000"
INCORRECT = "20261231025543"
MUST_REMAIN_UNAPPLIED = "20261230180000"
PROJECT_REF = "wxrxjwfktdviiasixupk"
VERSION_RE = re.compile(r"^[0-9]{1,20}$")


def validate_password() -> None:
    if not os.environ.get("SUPABASE_DB_PASSWORD"):
        raise ValueError("GitHub secret SUPABASE_DB_PASSWORD is missing or empty.")
    print(f"Verified database-password secret for project {PROJECT_REF}.")


def parse_migration_json(text: str) -> tuple[set[str], set[str]]:
    """Parse the CLI JSON output and reject malformed or duplicate migration rows."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Supabase migration-list output is not valid JSON.") from exc

    if not isinstance(payload, dict) or payload.get("message") != "Migrations listed":
        raise ValueError("Unexpected Supabase migration-list JSON envelope.")

    migrations = payload.get("migrations")
    if not isinstance(migrations, list):
        raise ValueError("Migration-list JSON is missing its migrations array.")

    local: set[str] = set()
    remote: set[str] = set()
    if not migrations:
        raise ValueError("Migration list contains no migration rows.")

    for item in migrations:
        if not isinstance(item, dict):
            raise ValueError("Migration list contains a malformed row.")
        values = []
        for key in ("local", "remote", "time"):
            value = item.get(key)
            if not isinstance(value, str):
                raise ValueError("Migration list contains a malformed row.")
            values.append(value)
        local_version, remote_version, _time = values
        if not local_version and not remote_version:
            raise ValueError("Migration list contains an empty row.")
        for version in (local_version, remote_version):
            if version and not VERSION_RE.fullmatch(version):
                raise ValueError("Migration list contains an invalid version.")
        if local_version and remote_version and local_version != remote_version:
            raise ValueError("A migration row contains different local and remote versions.")
        if local_version:
            if local_version in local:
                raise ValueError("Migration list contains a duplicate local version.")
            local.add(local_version)
        if remote_version:
            if remote_version in remote:
                raise ValueError("Migration list contains a duplicate remote version.")
            remote.add(remote_version)

    return local, remote


def classify_history(text: str) -> str:
    local, remote = parse_migration_json(text)

    for required in (EXPECTED, MUST_REMAIN_UNAPPLIED):
        if required not in local:
            raise ValueError(f"Required local migration {required} is missing.")
    if INCORRECT in local:
        raise ValueError(f"Incorrect version {INCORRECT} unexpectedly exists locally.")
    if MUST_REMAIN_UNAPPLIED in remote:
        raise ValueError(
            f"Migration {MUST_REMAIN_UNAPPLIED} is already recorded remotely; stop for review."
        )

    has_incorrect = INCORRECT in remote
    has_expected = EXPECTED in remote
    if has_incorrect and not has_expected:
        return "incorrect_only"
    if has_expected and not has_incorrect:
        return "correct_only"
    if not has_incorrect and not has_expected:
        return "neither"
    raise ValueError("Both historical versions are recorded remotely; stop for manual review.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("validate-password", "classify"))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    try:
        if args.command == "validate-password":
            validate_password()
            return 0
        if not args.value:
            raise ValueError("Migration-list JSON file path is required.")
        state = classify_history(Path(args.value).read_text(encoding="utf-8"))
        print(state)
        output = os.environ.get("GITHUB_OUTPUT")
        if output:
            with open(output, "a", encoding="utf-8") as handle:
                handle.write(f"history_state={state}\\n")
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

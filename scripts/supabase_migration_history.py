#!/usr/bin/env python3
"""Strict helpers for the one-time Supabase migration-history repair workflow."""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

EXPECTED = "20261219235512"
INCORRECT = "20261220020726"
PROJECT_REF = "wxrxjwfktdviiasixupk"
VERSION_RE = re.compile(r"^[0-9]{1,20}$")


def parse_database_url(raw_url: str) -> tuple[str, str, int]:
    """Validate the exact project target and return its safe label, host and port."""
    if not raw_url:
        raise ValueError("Secret SUPABASE_DB_URL is missing.")
    try:
        parsed = urlsplit(raw_url)
        hostname = (parsed.hostname or "").lower()
        username = unquote(parsed.username or "")
        port = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid PostgreSQL connection URI.") from exc

    if parsed.scheme not in ("postgres", "postgresql") or not hostname:
        raise ValueError("URI must be a valid PostgreSQL connection URI.")
    if parsed.query or parsed.fragment:
        raise ValueError("PostgreSQL URI must not contain query parameters or a fragment.")
    if parsed.path != "/postgres":
        raise ValueError("PostgreSQL URI must target the postgres database.")
    if port != 5432:
        raise ValueError("PostgreSQL URI must use the validated port 5432.")

    if hostname == f"db.{PROJECT_REF}.supabase.co" and username == "postgres":
        return "direct", hostname, port
    if hostname.endswith(".pooler.supabase.com") and username == f"postgres.{PROJECT_REF}":
        return "pooler", hostname, port
    raise ValueError("PostgreSQL host or username does not exactly match the MMA Agenda project.")


def _collect(rows: list[dict[str, str]]) -> tuple[set[str], set[str]]:
    local: set[str] = set()
    remote: set[str] = set()

    for row in rows:
        values = (row["local"], row["remote"])
        if not any(values):
            raise ValueError("Migration list contains an empty row.")
        for version in values:
            if version and not VERSION_RE.fullmatch(version):
                raise ValueError("Migration list contains an invalid version.")
        local_version, remote_version = values
        if local_version and remote_version and local_version != remote_version:
            raise ValueError("A migration row contains different local and remote versions.")
        if local_version in local or remote_version in remote:
            raise ValueError("Migration list contains a duplicate version.")
        if local_version:
            local.add(local_version)
        if remote_version:
            remote.add(remote_version)

    if not rows:
        raise ValueError("Migration list contains no migration rows.")
    return local, remote


def parse_migration_json(
    text: str, expected_host: str, expected_port: int
) -> tuple[set[str], set[str]]:
    """Parse the CLI JSON envelope and verify that it describes the intended DB URL."""
    try:
        payload = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ValueError("Supabase migration-list output is not valid JSON.") from exc

    if not isinstance(payload, dict) or payload.get("message") != "Migrations listed":
        raise ValueError("Unexpected Supabase migration-list JSON envelope.")

    target = payload.get("target")
    if not isinstance(target, dict) or target.get("kind") != "db-url":
        raise ValueError("Migration-list JSON does not identify a custom database URL target.")
    host = target.get("host")
    port = target.get("port")
    if not isinstance(host, str) or not host.strip():
        raise ValueError("Migration-list JSON is missing its target host.")
    if isinstance(port, bool) or not isinstance(port, int) or not 1 <= port <= 65535:
        raise ValueError("Migration-list JSON is missing a valid target port.")
    if host.lower() != expected_host.lower() or port != expected_port:
        raise ValueError("Migration-list target does not match SUPABASE_DB_URL.")

    migrations = payload.get("migrations")
    if not isinstance(migrations, list):
        raise ValueError("Migration-list JSON is missing its migrations array.")

    rows: list[dict[str, str]] = []
    for item in migrations:
        if not isinstance(item, dict):
            raise ValueError("Migration list contains a malformed row.")
        row = {}
        for key in ("local", "remote", "time"):
            value = item.get(key)
            if not isinstance(value, str):
                raise ValueError("Migration list contains a malformed row.")
            row[key] = value
        rows.append(row)

    return _collect(rows)


def classify_history(text: str, expected_host: str, expected_port: int) -> str:
    local, remote = parse_migration_json(text, expected_host, expected_port)
    if EXPECTED not in local:
        raise ValueError(f"Local migration {EXPECTED} is missing.")
    if INCORRECT in local:
        raise ValueError(f"Unexpected local migration version {INCORRECT} is present.")

    has_old = INCORRECT in remote
    has_expected = EXPECTED in remote
    if has_old and not has_expected:
        return "old_only"
    if has_expected and not has_old:
        return "correct_only"
    if not has_old and not has_expected:
        return "neither"
    return "conflict"


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("validate-url", "classify"))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    try:
        raw_url = os.environ.get("SUPABASE_DB_URL", "")
        if args.command == "validate-url":
            target, _host, _port = parse_database_url(raw_url)
            print(f"Verified target: {target}.")
        else:
            if not args.value:
                raise ValueError("Migration-list JSON file path is required.")
            _target, host, port = parse_database_url(raw_url)
            state = classify_history(
                Path(args.value).read_text(encoding="utf-8"), host, port
            )
            print(state)
            output = os.environ.get("GITHUB_OUTPUT")
            if output:
                with open(output, "a", encoding="utf-8") as handle:
                    handle.write(f"history_state={state}\n")
    except (OSError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

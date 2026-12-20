#!/usr/bin/env python3
"""Strict helpers for the one-time Supabase migration-history repair workflow."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path
from urllib.parse import unquote, urlsplit

EXPECTED = "20261219235512"
INCORRECT = "20261220020726"
PROJECT_REF = "wxrxjwfktdviiasixupk"


def parse_migration_table(text: str) -> tuple[set[str], set[str]]:
    """Extract local and remote versions from Supabase CLI's Unicode table."""
    rows: list[tuple[str, str]] = []
    for line in text.splitlines():
        if "│" not in line:
            continue
        columns = [part.strip() for part in line.split("│")]
        if len(columns) >= 3:
            rows.append((columns[1], columns[2]))
    local = {left for left, _ in rows if left.isdigit()}
    remote = {right for _, right in rows if right.isdigit()}
    return local, remote


def classify_history(text: str) -> str:
    local, remote = parse_migration_table(text)
    if EXPECTED not in local:
        raise ValueError(f"Local migration {EXPECTED} is missing.")
    has_old = INCORRECT in remote
    has_expected = EXPECTED in remote
    if has_old and not has_expected:
        return "old_only"
    if has_expected and not has_old:
        return "correct_only"
    if not has_old and not has_expected:
        return "neither"
    return "conflict"


def validate_database_url(raw_url: str) -> str:
    """Return a safe target label; never include credentials in errors."""
    if not raw_url:
        raise ValueError("Secret SUPABASE_DB_URL is missing.")
    try:
        parsed = urlsplit(raw_url)
        hostname = (parsed.hostname or "").lower()
        username = unquote(parsed.username or "")
        _ = parsed.port
    except ValueError as exc:
        raise ValueError("Invalid PostgreSQL connection URI.") from exc

    if parsed.scheme not in ("postgres", "postgresql") or not hostname:
        raise ValueError("URI must be a valid PostgreSQL connection URI.")
    if hostname == f"db.{PROJECT_REF}.supabase.co" and username == "postgres":
        return "direct"
    if hostname.endswith(".pooler.supabase.com") and username == f"postgres.{PROJECT_REF}":
        return "pooler"
    raise ValueError("PostgreSQL host or username does not exactly match the MMA Agenda project.")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("command", choices=("validate-url", "classify"))
    parser.add_argument("value", nargs="?")
    args = parser.parse_args()
    try:
        if args.command == "validate-url":
            target = validate_database_url(os.environ.get("SUPABASE_DB_URL", ""))
            print(f"Verified target: {target}.")
        else:
            if not args.value:
                raise ValueError("Migration-list file path is required.")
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

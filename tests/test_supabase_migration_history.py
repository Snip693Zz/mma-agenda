import unittest

from scripts.supabase_migration_history import (
    classify_history,
    validate_database_url,
)


def table(local: str, remote: str) -> str:
    remote_versions = remote.splitlines() if remote else [""]
    rows = "\\n".join(f"│ {local} │ {version} │" for version in remote_versions)
    return f"┌──────────────────────────────────────┐\\n│ Local          │ Remote         │\\n├──────────────────────────────────────┤\\n{rows}\\n└──────────────────────────────────────┘"

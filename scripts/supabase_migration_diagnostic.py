#!/usr/bin/env python3
"""Read-only Supabase CLI diagnostic with defensive secret redaction."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any

try:
    from .supabase_migration_history import (
        EXPECTED,
        INCORRECT,
        MUST_REMAIN_UNAPPLIED,
        classify_history,
        parse_migration_json,
        validate_database_url,
    )
except ImportError:  # Running this file directly from the scripts directory.
    from supabase_migration_history import (
        EXPECTED,
        INCORRECT,
        MUST_REMAIN_UNAPPLIED,
        classify_history,
        parse_migration_json,
        validate_database_url,
    )

PROJECT_REF = "wxrxjwfktdviiasixupk"
TIMEOUT_SECONDS = 120
SAFE_ERROR_FIELDS = {
    "code",
    "details",
    "error",
    "hint",
    "message",
    "name",
    "reason",
    "status",
    "statuscode",
}


def redact(text: str, secret: str) -> str:
    """Mask the full connection URL and common credential-bearing strings."""
    if secret:
        text = text.replace(secret, "[REDACTED]")
    text = re.sub(
        r"(?i)(postgres(?:ql)?://[^:/\s@]+:)[^@\s]+(@)",
        r"\1[REDACTED]\2",
        text,
    )
    text = re.sub(
        r"(?i)(authorization\s*:\s*bearer\s+)[A-Za-z0-9._~+/-]+=*",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)(password\s*[=:]\s*)[^\s,;]+",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)((?:api[_-]?key|access[_-]?token|refresh[_-]?token|service[_-]?role|anon[_-]?key)\s*[=:]\s*)[^\s,;]+",
        r"\1[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)\bsb_(?:secret|publishable)_[A-Za-z0-9_-]+",
        "[REDACTED]",
        text,
    )
    text = re.sub(
        r"(?i)([?&](?:apikey|api_key|access_token)=)[^&\s]+",
        r"\1[REDACTED]",
        text,
    )
    return text


def _safe_error_fields(payload: Any, secret: str) -> list[str]:
    """Extract only allow-listed diagnostic fields; never print arbitrary JSON."""
    found: list[str] = []

    def visit(value: Any, prefix: str = "", depth: int = 0) -> None:
        if depth > 3 or len(found) >= 12:
            return
        if isinstance(value, dict):
            for key, child in value.items():
                normalized = str(key).casefold().replace("_", "")
                path = f"{prefix}.{key}" if prefix else str(key)
                if normalized in SAFE_ERROR_FIELDS:
                    if isinstance(child, (str, int, float, bool)):
                        rendered = redact(str(child), secret).strip()
                        if rendered:
                            found.append(f"{path}={rendered[:1000]!r}")
                    elif isinstance(child, (dict, list)):
                        visit(child, path, depth + 1)
                elif isinstance(child, dict) and str(key).casefold() in {
                    "error",
                    "cause",
                    "details",
                }:
                    visit(child, path, depth + 1)
        elif isinstance(value, list):
            for index, child in enumerate(value[:5]):
                visit(child, f"{prefix}[{index}]", depth + 1)

    visit(payload)
    return found


def summarize_stdout(stdout: str, secret: str) -> str:
    """Summarize migration JSON or expose only safe error fields."""
    try:
        payload: Any = json.loads(stdout)
    except json.JSONDecodeError:
        cleaned = redact(stdout, secret).strip()
        return cleaned[:4000] if cleaned else "(sortie standard vide)"

    if isinstance(payload, dict):
        migrations = payload.get("migrations")
        if isinstance(migrations, list):
            return (
                f"JSON valide ; message={redact(str(payload.get('message', '(absent)')), secret)!r} ; "
                f"nombre de lignes de migrations={len(migrations)}."
            )

        fields = _safe_error_fields(payload, secret)
        if fields:
            return "JSON d'erreur reconnu ; " + " ; ".join(fields)

        keys = ", ".join(sorted(str(key)[:80] for key in payload.keys())[:20])
        return f"JSON reçu, mais tableau migrations absent ; clés de premier niveau : {keys or '(aucune)'}."

    if isinstance(payload, list):
        return f"JSON reçu sous forme de liste inattendue (éléments={len(payload)})."
    return f"JSON reçu sous une forme inattendue ({type(payload).__name__})."


def summarize_target_versions(stdout: str) -> tuple[str, bool]:
    """Report only the three migration versions relevant to the guarded repair."""
    local, remote = parse_migration_json(stdout)
    targets = (
        ("Version canonique déjà appliquée", EXPECTED),
        ("Ancienne version incorrecte", INCORRECT),
        ("Migration qui doit rester non appliquée", MUST_REMAIN_UNAPPLIED),
    )
    lines = []
    for label, version in targets:
        local_state = "présente" if version in local else "absente"
        remote_state = "enregistrée" if version in remote else "absente"
        lines.append(
            f"{label} ({version}) : dépôt local={local_state} ; "
            f"historique Supabase={remote_state}."
        )

    try:
        state = classify_history(stdout)
    except ValueError as exc:
        lines.append(f"État global : INCOHÉRENT — {exc}")
        return "\\n".join(lines), False

    labels = {
        "incorrect_only": "ancienne version incorrecte seule enregistrée",
        "correct_only": "version canonique seule enregistrée",
        "neither": "aucune des deux versions historiques enregistrée",
    }
    lines.append(f"État global : {labels[state]}.")
    return "\\n".join(lines), True


def main() -> int:
    secret = os.environ.get("SUPABASE_DB_URL", "")
    try:
        database_url = validate_database_url(secret)
    except ValueError as exc:
        print(f"ERREUR : {exc}", file=sys.stderr)
        return 2

    command = [
        "supabase",
        "migration",
        "list",
        f"--remote={database_url}",
        "--output-format",
        "json",
    ]

    print(f"Diagnostic en lecture seule pour le projet {PROJECT_REF}.")
    print("Connexion : pooler partagé Supabase, mode session IPv4 (URL masquée).")
    print(f"Timeout maximal : {TIMEOUT_SECONDS} secondes.")

    try:
        result = subprocess.run(
            command,
            capture_output=True,
            text=True,
            check=False,
            timeout=TIMEOUT_SECONDS,
        )
    except subprocess.TimeoutExpired as exc:
        stdout = exc.stdout.decode(errors="replace") if isinstance(exc.stdout, bytes) else (exc.stdout or "")
        stderr = exc.stderr.decode(errors="replace") if isinstance(exc.stderr, bytes) else (exc.stderr or "")
        print("Code de sortie : TIMEOUT")
        print("Sortie standard :")
        print(redact(stdout, secret)[:4000] or "(vide)")
        print("Erreur standard :")
        print(redact(stderr, secret)[:8000] or "(vide)")
        return 124
    except OSError as exc:
        print(f"Impossible de lancer Supabase CLI : {redact(str(exc), secret)}", file=sys.stderr)
        return 3

    print(f"Code de sortie Supabase CLI : {result.returncode}")
    print("Résumé de la sortie standard :")
    print(summarize_stdout(result.stdout or "", secret))
    if result.returncode == 0:
        try:
            target_summary, history_is_consistent = summarize_target_versions(
                result.stdout or ""
            )
        except ValueError as exc:
            print(
                f"Contrôle des versions ciblées impossible : {exc}",
                file=sys.stderr,
            )
            return 4
        print("Contrôle ciblé de l’historique :")
        print(target_summary)
        if not history_is_consistent:
            return 4
    print("Erreur standard Supabase CLI :")
    stderr = redact(result.stderr or "", secret).strip()
    print(stderr[:8000] if stderr else "(aucune erreur standard)")

    if result.returncode != 0:
        return result.returncode if 0 < result.returncode < 126 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

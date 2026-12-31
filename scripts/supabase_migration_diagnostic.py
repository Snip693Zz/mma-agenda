#!/usr/bin/env python3
"""Read-only Supabase CLI diagnostic with defensive secret redaction."""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from typing import Any

PROJECT_REF = "wxrxjwfktdviiasixupk"
TIMEOUT_SECONDS = 120


def redact(text: str, secret: str) -> str:
    """Mask the configured password and common credential-bearing strings."""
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
        r"(?i)([?&](?:apikey|api_key|access_token)=)[^&\s]+",
        r"\1[REDACTED]",
        text,
    )
    return text


def summarize_stdout(stdout: str, secret: str) -> str:
    """Summarize valid migration JSON without dumping the migration inventory."""
    try:
        payload: Any = json.loads(stdout)
    except json.JSONDecodeError:
        cleaned = redact(stdout, secret).strip()
        return cleaned[:4000] if cleaned else "(sortie standard vide)"

    if not isinstance(payload, dict):
        return "JSON reçu, mais enveloppe inattendue."

    migrations = payload.get("migrations")
    if isinstance(migrations, list):
        return (
            f"JSON valide ; message={payload.get('message', '(absent)')!r} ; "
            f"nombre de lignes de migrations={len(migrations)}."
        )
    return "JSON reçu, mais tableau migrations absent ou invalide."


def main() -> int:
    secret = os.environ.get("SUPABASE_DB_PASSWORD", "")
    project_ref = os.environ.get("PROJECT_REF", PROJECT_REF)

    if not secret:
        print("ERREUR : le secret SUPABASE_DB_PASSWORD est absent ou vide.", file=sys.stderr)
        return 2
    if project_ref != PROJECT_REF:
        print("ERREUR : la référence de projet ne correspond pas au projet attendu.", file=sys.stderr)
        return 2

    command = [
        "supabase",
        "migration",
        "list",
        f"--remote={project_ref}",
        f"--password={secret}",
        "--output-format",
        "json",
    ]

    print(f"Diagnostic en lecture seule pour le projet {project_ref}.")
    print("Commande : supabase migration list (mot de passe masqué).")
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
    print("Erreur standard Supabase CLI :")
    stderr = redact(result.stderr or "", secret).strip()
    print(stderr[:8000] if stderr else "(aucune erreur standard)")

    if result.returncode != 0:
        return result.returncode if 0 < result.returncode < 126 else 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

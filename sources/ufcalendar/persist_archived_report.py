"""Prepare and, only on explicit request, persist the archived UFCalendar batch."""
import argparse
import datetime as dt
import hashlib
import json
import os
import uuid
from collections import Counter
from pathlib import Path

from . import adapter
from .persistence import build_source_batch
from .registry_writer import SupabaseSourceRegistryWriter

ARCHIVE_RUN_ID = 52402906746
ARCHIVE_ARTIFACT_ID = 18094117725
EXPECTED_REPORT_SHA256 = "4dcd1320ebe167d9bbf5635823dd3c683483084c6cbcdf2515e9b860a58ce4b7"
EXPECTED_SUPABASE_URL = "https://wxrxjwfktdviiasixupk.supabase.co"
MAX_REPORT_BYTES = 2_000_000
MAX_BATCH_OBSERVATIONS = 500
ALLOWED_UNMAPPED_OBSERVATIONS = {
    ("event.sport", "EVENT_SPORT_ORIGIN_UNVERIFIED"),
    ("fight.section", "NO_CANONICAL_FIELD_MAPPING"),
}


class ArchivedReportError(ValueError):
    """The archived report cannot safely be converted to the current contract."""


def _dict(value, label):
    if not isinstance(value, dict):
        raise ArchivedReportError("%s doit être un objet JSON." % label)
    return value


def _validate_observation(row, kind, collection_id, label):
    _dict(row, label)
    expected = {
        "observation_kind": kind,
        "collection_id": collection_id,
        "source_id": "ufcalendar_rest",
        "source_kind": "secondary",
        "contract_version": "1.0-draft",
    }
    if any(row.get(key) != value for key, value in expected.items()):
        raise ArchivedReportError("%s : métadonnées source incohérentes." % label)
    if row.get("local_entity_id") is not None:
        raise ArchivedReportError("%s : identifiant local non vérifié." % label)
    if row.get("organization_scope") not in {"UFC", "PFL"}:
        raise ArchivedReportError("%s : organisation hors périmètre." % label)
    if not isinstance(row.get("field_path"), str) or not row["field_path"].strip():
        raise ArchivedReportError("%s : field_path absent." % label)
    if not isinstance(row.get("observation_id"), str) or not row["observation_id"].strip():
        raise ArchivedReportError("%s : observation_id absent." % label)
    value = _dict(row.get("value"), label + ".value")
    if value.get("state") not in {"value", "explicit_null", "unreadable"}:
        raise ArchivedReportError("%s : état de valeur invalide." % label)
    if not isinstance(row.get("observed_at"), str) or not row["observed_at"].strip():
        raise ArchivedReportError("%s : observed_at absent." % label)


def build_batch_from_report(report):
    """Validate the archived envelope and build the current canonical RPC batch."""
    _dict(report, "rapport")
    if report.get("pilot") != "ufcalendar_rest":
        raise ArchivedReportError("Le rapport ne provient pas du pilote UFCalendar attendu.")
    if report.get("database_writes") is not False or report.get("automatic_publication") is not False:
        raise ArchivedReportError("Le rapport source ne garantit pas l'absence d'effet métier.")

    uf = _dict(report.get("ufcalendar"), "ufcalendar")
    collections, fields, relations = (
        uf.get("field_collections"), uf.get("field_observations"),
        uf.get("entity_relation_observations"),
    )
    if not isinstance(collections, list) or len(collections) != 1:
        raise ArchivedReportError("Une seule collecte UFCalendar est attendue.")
    if not isinstance(fields, list) or not fields:
        raise ArchivedReportError("Les observations de champs sont absentes.")
    if not isinstance(relations, list) or len(relations) != 1:
        raise ArchivedReportError("Une seule relation explicite de combattant est attendue.")

    collection = _dict(collections[0], "field_collections[0]")
    try:
        collection_id = str(uuid.UUID(str(collection.get("collection_id"))))
    except (TypeError, ValueError, AttributeError):
        raise ArchivedReportError("collection_id invalide.") from None
    if collection_id != uf.get("relation_collection_id"):
        raise ArchivedReportError("Les identifiants de collecte du rapport divergent.")
    expected_collection = {
        "source_id": "ufcalendar_rest", "source_kind": "secondary",
        "contract_version": "1.0-draft", "connector_version": "ufcalendar-rest",
        "status": "partial", "coverage": "partial",
    }
    if any(collection.get(key) != value for key, value in expected_collection.items()):
        raise ArchivedReportError("Métadonnées ou statut de collecte inattendus.")
    scope = _dict(collection.get("scope"), "collection.scope")
    orgs = scope.get("organizations")
    if not isinstance(orgs, list) or not orgs or any(x not in {"UFC", "PFL"} for x in orgs):
        raise ArchivedReportError("Le périmètre organisationnel est invalide.")
    counters = _dict(collection.get("counters"), "collection.counters")
    for key, count in {
        "field_observations": len(fields),
        "entity_relation_observations": len(relations),
        "observations": len(fields) + len(relations),
    }.items():
        if counters.get(key) != count:
            raise ArchivedReportError("Compteur source incohérent : %s." % key)

    seen = set()
    for i, row in enumerate(fields):
        _validate_observation(row, "field_value", collection_id, "field_observations[%d]" % i)
        if row.get("entity_type") not in {"event", "fight"}:
            raise ArchivedReportError("Type d'entité de champ hors périmètre.")
        if row["observation_id"] in seen:
            raise ArchivedReportError("Identifiant d'observation dupliqué.")
        seen.add(row["observation_id"])

    for i, row in enumerate(relations):
        _validate_observation(row, "entity_relation", collection_id, "entity_relation_observations[%d]" % i)
        normalized = _dict(row["value"].get("normalized"), "relation.normalized")
        if (
            row.get("entity_type") != "fighter"
            or row.get("field_path") != "fighter.identity_redirect"
            or not normalized.get("source_external_id")
            or not normalized.get("target_external_id")
            or str(normalized["source_external_id"]) == str(normalized["target_external_id"])
            or str(normalized["source_external_id"]) != str(row.get("external_id"))
        ):
            raise ArchivedReportError("La relation de fusion UFCalendar est incohérente.")
        if row["observation_id"] in seen:
            raise ArchivedReportError("Identifiant d'observation dupliqué.")
        seen.add(row["observation_id"])

    canonical = adapter.canonicalize_field_observations(collection, list(fields) + list(relations))
    if not isinstance(canonical, dict) or not isinstance(canonical.get("observations"), list):
        raise ArchivedReportError("La canonicalisation n'a pas produit de liste exploitable.")
    unmapped = canonical.get("unmapped")
    if not isinstance(unmapped, list):
        raise ArchivedReportError("Les diagnostics de canonicalisation sont invalides.")

    relation_ids = {row["observation_id"] for row in relations}
    relation_diagnostics = [
        item for item in unmapped
        if isinstance(item, dict) and item.get("observation_id") in relation_ids
    ]
    if len(relation_diagnostics) != len(relations):
        raise ArchivedReportError("La relation source n'a pas été identifiée dans les diagnostics.")

    for item in unmapped:
        if not isinstance(item, dict):
            raise ArchivedReportError("Diagnostic de canonicalisation invalide.")
        if item.get("observation_id") in relation_ids:
            continue
        if item.get("observation_id") is not None:
            if (item.get("field_path"), item.get("reason")) not in ALLOWED_UNMAPPED_OBSERVATIONS:
                raise ArchivedReportError("Champ non mappé inattendu : %s (%s)." % (
                    item.get("field_path"), item.get("reason")
                ))
        elif (
            item.get("field_path") not in {"event.sport", "fight.section", "fighter.identity_redirect"}
            or item.get("reason") not in {
                "NO_CANONICAL_FIELD_MAPPING", "EVENT_SPORT_ORIGIN_UNVERIFIED"
            }
        ):
            raise ArchivedReportError("Couverture non mappée inattendue.")

    # Keep the explicit source relation as entity_relation data. It is not an
    # identity link, merge decision, or local fighter mapping.
    canonical_observations = list(canonical["observations"]) + list(relations)
    canonical_collection = _dict(canonical.get("collection"), "canonical.collection")
    canonical_counters = _dict(canonical_collection.get("counters"), "canonical.collection.counters")
    canonical_counters["field_observations"] = sum(
        row.get("observation_kind", "field_value") == "field_value"
        for row in canonical_observations
    )
    canonical_counters["entity_relation_observations"] = len(relations)
    canonical_counters["observations"] = len(canonical_observations)

    batch = build_source_batch(canonical_collection, canonical_observations)
    batch_collection_id, count = SupabaseSourceRegistryWriter._validate_batch(batch)
    if batch_collection_id != collection_id or not 1 <= count <= MAX_BATCH_OBSERVATIONS:
        raise ArchivedReportError("Identité ou volume du lot canonique invalide.")
    if any(row.get("local_entity_id") is not None for row in batch["observations"]):
        raise ArchivedReportError("Le lot contient un rattachement local non vérifié.")
    if any(
        row.get("source_id") != "ufcalendar_rest" or row.get("source_kind") != "secondary"
        for row in batch["observations"]
    ):
        raise ArchivedReportError("Le lot contient une provenance source incohérente.")

    encoded = json.dumps(batch, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    reason_counts = Counter(item.get("reason", "unknown") for item in unmapped)
    path_counts = Counter(item.get("field_path", "unknown") for item in unmapped)
    entity_counts = Counter(row["entity_type"] for row in batch["observations"])
    field_counts = Counter(row["field_path"] for row in batch["observations"])
    summary = {
        "archive": {
            "workflow_run_id": ARCHIVE_RUN_ID, "artifact_id": ARCHIVE_ARTIFACT_ID,
            "report_sha256": EXPECTED_REPORT_SHA256,
            "generated_at": report.get("generated_at"), "as_of": report.get("as_of"),
        },
        "collection": {
            "collection_id": collection_id, "source_id": "ufcalendar_rest",
            "source_kind": "secondary", "status": canonical_collection.get("status"),
            "coverage": canonical_collection.get("coverage"),
        },
        "raw_observations": {
            "field_values": len(fields), "entity_relations": len(relations),
            "total": len(fields) + len(relations),
        },
        "canonical_batch": {
            "field_values": canonical_counters["field_observations"],
            "entity_relations": canonical_counters["entity_relation_observations"],
            "total": count, "by_entity_type": dict(sorted(entity_counts.items())),
            "by_field_path": dict(sorted(field_counts.items())),
            "sha256": hashlib.sha256(encoded).hexdigest(),
        },
        "unmapped_diagnostics": {
            "total": len(unmapped), "by_reason": dict(sorted(reason_counts.items())),
            "by_field_path": dict(sorted(path_counts.items())),
        },
        "side_effects": {
            "ufcalendar_api_calls_during_this_run": 0, "identity_links_written": False,
            "resolution_decisions_written": False, "public_tables_changed": False,
            "publication_performed": False,
        },
        "persistence": {"status": "not_requested"},
    }
    return batch, summary


def _timestamp_equal(left, right):
    if left is None or right is None:
        return left is right
    if not isinstance(left, str) or not isinstance(right, str):
        return False
    try:
        return dt.datetime.fromisoformat(left.replace("Z", "+00:00")) == dt.datetime.fromisoformat(
            right.replace("Z", "+00:00")
        )
    except ValueError:
        return False


def _persist_and_verify(batch, env):
    url = (env.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = env.get("SUPABASE_SERVICE_ROLE_KEY")
    if url != EXPECTED_SUPABASE_URL or not key:
        raise RuntimeError("Configuration Supabase absente ou projet inattendu.")
    try:
        from supabase import create_client
        client = create_client(url, key)
    except Exception:
        raise RuntimeError("Impossible d'initialiser le client Supabase.") from None

    try:
        receipt = SupabaseSourceRegistryWriter(client).record_source_batch(batch)
    except Exception:
        raise RuntimeError(
            "L'appel de persistance a échoué ou son résultat est incertain ; ne pas relancer avant contrôle."
        ) from None

    collection_id = batch["collection"]["collection_id"]
    try:
        response = client.rpc(
            "read_resolver_context_v1",
            {"p_filter": {"collection_id": collection_id, "limit": 500, "offset": 0}},
        ).execute()
    except Exception:
        raise RuntimeError(
            "Le lot a été envoyé ; la vérification en lecture a échoué. Ne pas relancer avant contrôle."
        ) from None
    payload = getattr(response, "data", None)
    if not isinstance(payload, dict):
        raise RuntimeError("Le lot a été envoyé ; la réponse de vérification est invalide.")

    stored_collection = payload.get("collection")
    stored_rows = payload.get("observations")
    if not isinstance(stored_collection, dict) or not isinstance(stored_rows, list):
        raise RuntimeError("Le lot a été envoyé ; collecte ou observations introuvables.")
    for key_name, expected in batch["collection"].items():
        actual = stored_collection.get(key_name)
        if key_name in {"started_at", "finished_at"}:
            matches = _timestamp_equal(expected, actual)
        else:
            matches = actual == expected
        if not matches:
            raise RuntimeError("Le lot a été envoyé ; une métadonnée de collecte diffère à la relecture.")

    expected_by_id = {row["observation_id"]: row for row in batch["observations"]}
    stored_by_id = {
        row.get("observation_id"): row for row in stored_rows if isinstance(row, dict)
    }
    if len(stored_rows) != len(expected_by_id) or len(stored_by_id) != len(stored_rows):
        raise RuntimeError("Le lot a été envoyé ; le nombre d'observations relues diffère.")
    if set(stored_by_id) != set(expected_by_id):
        raise RuntimeError("Le lot a été envoyé ; les identifiants d'observation relus diffèrent.")

    timestamp_fields = {"observed_at", "source_updated_at"}
    for observation_id, expected in expected_by_id.items():
        actual = stored_by_id[observation_id]
        for key_name, expected_value in expected.items():
            actual_value = actual.get(key_name)
            matches = (
                _timestamp_equal(expected_value, actual_value)
                if key_name in timestamp_fields else actual_value == expected_value
            )
            if not matches:
                raise RuntimeError("Le lot a été envoyé ; une observation diffère à la relecture.")

    for key_name in (
        "identity_links", "source_lineages", "resolution_decisions",
        "resolution_decision_observations",
    ):
        if payload.get(key_name) != []:
            raise RuntimeError("Le lot a été envoyé ; un contexte d'identité/résolution inattendu est présent.")
    pagination = payload.get("pagination")
    if not isinstance(pagination, dict) or pagination.get("has_more") is not False:
        raise RuntimeError("Le lot a été envoyé ; la pagination de vérification est incomplète.")
    if (
        receipt.get("collection_id") != collection_id
        or receipt.get("observations") != len(expected_by_id)
        or receipt.get("status") not in {"recorded", "already_recorded"}
    ):
        raise RuntimeError("Le lot a été envoyé ; l'accusé de réception est incohérent.")

    return {
        "write_receipt": {
            "status": receipt["status"], "collection_id": collection_id,
            "observations": receipt["observations"],
        },
        "verification": {
            "status": "verified", "collection_id": collection_id,
            "observations_read": len(stored_rows), "identity_links": 0,
            "source_lineages": 0, "resolution_decisions": 0,
            "resolution_decision_observations": 0,
        },
    }


def _load_pinned_report(path):
    raw = Path(path).read_bytes()
    if len(raw) > MAX_REPORT_BYTES:
        raise ArchivedReportError("Le rapport archivé dépasse la taille maximale.")
    if hashlib.sha256(raw).hexdigest() != EXPECTED_REPORT_SHA256:
        raise ArchivedReportError("Le SHA-256 du rapport archivé ne correspond pas à l'archive attendue.")
    try:
        return json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        raise ArchivedReportError("Le rapport archivé n'est pas un JSON UTF-8 valide.") from None


def main(argv=None, env=None, out=print):
    env = os.environ if env is None else env
    parser = argparse.ArgumentParser(description="Persistance contrôlée du rapport UFCalendar archivé.")
    parser.add_argument("--report", default="reports/archived/ufcalendar-report.json")
    parser.add_argument("--output", default="reports/ufcalendar-registry-result.json")
    parser.add_argument("--persist", action="store_true")
    args = parser.parse_args(argv)
    try:
        report = _load_pinned_report(args.report)
        batch, summary = build_batch_from_report(report)
        if args.persist:
            summary["persistence"] = _persist_and_verify(batch, env)
            summary["side_effects"]["registry_batch_written"] = True
        else:
            summary["side_effects"]["registry_batch_written"] = False
        destination = Path(args.output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        out(json.dumps({
            "status": "verified" if args.persist else "preview_ready",
            "collection_id": batch["collection"]["collection_id"],
            "observations": len(batch["observations"]),
            "persisted": bool(args.persist), "output": str(destination),
        }, ensure_ascii=False))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, (ArchivedReportError, RuntimeError)) else "Erreur interne contrôlée."
        out("::error::" + message.replace("\n", " "))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

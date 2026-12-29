"""Offline preparation of the archived UFCalendar observation batch."""
import argparse
import hashlib
import json
import uuid
from collections import Counter
from pathlib import Path

from . import adapter
from .persistence import build_source_batch

ARCHIVE_RUN_ID = 52402906746
ARCHIVE_ARTIFACT_ID = 18094117725
EXPECTED_REPORT_SHA256 = "4dcd1320ebe167d9bbf5635823dd3c683483084c6cbcdf2515e9b860a58ce4b7"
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
        "observation_kind": kind, "collection_id": collection_id,
        "source_id": "ufcalendar_rest", "source_kind": "secondary",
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


def _validate_batch(batch):
    _dict(batch, "source_batch")
    if set(batch) != {"collection", "observations"}:
        raise ArchivedReportError("Le lot contient des clés de premier niveau inattendues.")
    collection = _dict(batch["collection"], "source_batch.collection")
    try:
        collection_id = str(uuid.UUID(str(collection.get("collection_id"))))
    except (TypeError, ValueError, AttributeError):
        raise ArchivedReportError("collection_id canonique invalide.") from None
    observations = batch["observations"]
    if not isinstance(observations, list) or not 1 <= len(observations) <= MAX_BATCH_OBSERVATIONS:
        raise ArchivedReportError("Nombre d'observations hors des limites autorisées.")
    seen = set()
    for row in observations:
        _dict(row, "source_batch.observation")
        observation_id = row.get("observation_id")
        if not isinstance(observation_id, str) or not observation_id.strip() or observation_id in seen:
            raise ArchivedReportError("Identifiant d'observation absent ou dupliqué.")
        seen.add(observation_id)
        if (
            row.get("collection_id") != collection_id
            or row.get("source_id") != collection.get("source_id")
            or row.get("source_kind") != collection.get("source_kind")
            or row.get("contract_version") != collection.get("contract_version")
            or row.get("local_entity_id") is not None
            or row.get("observation_kind") not in {"field_value", "entity_relation"}
            or not isinstance(row.get("field_path"), str)
            or not row["field_path"].strip()
        ):
            raise ArchivedReportError("Métadonnées ou rattachement d'observation incohérents.")
    return collection_id, len(observations)


def build_batch_from_report(report):
    """Validate the archived envelope and build the current canonical batch."""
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

    # fighter.identity_redirect est déjà un type relationnel du contrat commun.
    # Il doit rester une observation entity_relation, jamais un lien d'identité local.
    canonical_relations = [
        row for row in canonical["observations"]
        if isinstance(row, dict) and row.get("observation_kind") == "entity_relation"
    ]
    if (
        len(canonical_relations) != len(relations)
        or {row.get("observation_id") for row in canonical_relations}
        != {row["observation_id"] for row in relations}
    ):
        raise ArchivedReportError("La relation source n'a pas été conservée comme observation relationnelle.")

    for item in unmapped:
        if not isinstance(item, dict):
            raise ArchivedReportError("Diagnostic de canonicalisation invalide.")
        if item.get("observation_id") is not None:
            if (item.get("field_path"), item.get("reason")) not in ALLOWED_UNMAPPED_OBSERVATIONS:
                raise ArchivedReportError("Champ non mappé inattendu : %s (%s)." % (
                    item.get("field_path"), item.get("reason")
                ))
        elif (
            item.get("field_path") not in {"event.sport", "fight.section"}
            or item.get("reason") not in {
                "NO_CANONICAL_FIELD_MAPPING", "EVENT_SPORT_ORIGIN_UNVERIFIED"
            }
        ):
            raise ArchivedReportError("Couverture non mappée inattendue.")

    canonical_collection = _dict(canonical.get("collection"), "canonical.collection")
    canonical_counters = _dict(canonical_collection.get("counters"), "canonical.collection.counters")
    canonical_counters["field_observations"] = sum(
        row.get("observation_kind", "field_value") == "field_value"
        for row in canonical["observations"]
    )
    canonical_counters["entity_relation_observations"] = len(canonical_relations)
    canonical_counters["observations"] = len(canonical["observations"])

    batch = build_source_batch(canonical_collection, canonical["observations"])
    batch_collection_id, count = _validate_batch(batch)
    if batch_collection_id != collection_id:
        raise ArchivedReportError("Le lot canonique a changé de collection.")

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
            "external_api_calls_during_this_run": 0, "identity_links_written": False,
            "resolution_decisions_written": False, "public_tables_changed": False,
            "publication_performed": False, "registry_batch_written": False,
        },
        "persistence": {"status": "not_requested"},
    }
    return batch, summary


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


def main(argv=None, out=print):
    parser = argparse.ArgumentParser(description="Préparation hors ligne du lot UFCalendar archivé.")
    parser.add_argument("--report", default="reports/archived/ufcalendar-report.json")
    parser.add_argument("--output", default="reports/ufcalendar-registry-result.json")
    args = parser.parse_args(argv)
    try:
        report = _load_pinned_report(args.report)
        batch, summary = build_batch_from_report(report)
        destination = Path(args.output)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        out(json.dumps({
            "status": "preview_ready", "collection_id": batch["collection"]["collection_id"],
            "observations": len(batch["observations"]), "persisted": False,
            "output": str(destination),
        }, ensure_ascii=False))
        return 0
    except Exception as error:
        message = str(error) if isinstance(error, ArchivedReportError) else "Erreur interne contrôlée."
        out("::error::" + message.replace("\n", " "))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

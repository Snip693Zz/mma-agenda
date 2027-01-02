"""Adaptateur hors ligne des rapports UFC vers le contrat canonique commun.

L'adaptateur ne collecte rien lui-même : il transforme exclusivement les rapports
produits par collector/ufc_event_details.py. Il ne crée aucune identité de combat,
n'appelle aucune base et ne déclenche aucune publication.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import re
import uuid
from functools import lru_cache
from urllib.parse import urlsplit, urlunsplit

from sources.common.registry import SourceDeclaration, SourceDefinition, SourceRegistry

SOURCE_ID = "ufc_com"
SOURCE_KIND = "official"
CONNECTOR_VERSION = "ufc-html-event-details-v1"
CONTRACT_VERSION = "1.0-draft"
REFERENCE_URL = "https://www.ufc.com/events"
ORGANIZATION = "UFC"
CANONICAL_FIELDS = ("event.title", "event.date", "event.venue")
_NAMESPACE = uuid.UUID("88b9168e-c1ec-4d38-bf9e-40ec68d44a6d")


def _canonical_event_url(value: object) -> str:
    if not isinstance(value, str):
        raise ValueError("URL officielle UFC absente")
    try:
        parsed = urlsplit(value.strip())
        port = parsed.port
    except ValueError as error:
        raise ValueError("URL officielle UFC invalide") from error
    if (
        parsed.scheme != "https"
        or parsed.hostname not in {"ufc.com", "www.ufc.com"}
        or parsed.username is not None
        or parsed.password is not None
        or port not in (None, 443)
        or parsed.query
        or parsed.fragment
        or not re.fullmatch(r"/event/[A-Za-z0-9-]+/?", parsed.path)
    ):
        raise ValueError("URL officielle UFC requise")
    return urlunsplit(("https", "www.ufc.com", parsed.path.rstrip("/"), "", ""))


def _timestamp(value: object) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("Horodatage d'observation requis")
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("Horodatage d'observation invalide") from error
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        raise ValueError("Horodatage d'observation sans fuseau")
    return parsed.astimezone(dt.timezone.utc).isoformat().replace("+00:00", "Z")


def _text(value: object, label: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise ValueError("%s absent ou inexploitable" % label)
    return value.strip()


def _observation_id(collection_id: str, event_url: str, field_path: str, value: str) -> str:
    payload = json.dumps(
        [SOURCE_ID, collection_id, event_url, field_path, value],
        ensure_ascii=False,
        separators=(",", ":"),
    )
    return SOURCE_ID + ":" + hashlib.sha256(payload.encode("utf-8")).hexdigest()


@lru_cache(maxsize=1)
def get_ufc_source_registry() -> SourceRegistry:
    """Return the narrow adapter registry, not the global identity trust registry."""
    return SourceRegistry(
        [SourceDefinition(SOURCE_ID, SOURCE_KIND, {ORGANIZATION: CANONICAL_FIELDS})],
        declarations=[
            SourceDeclaration(
                SOURCE_ID, "UFC.com", CONNECTOR_VERSION, "html_parse", REFERENCE_URL
            )
        ],
    )


def build_preview(details_report: dict, *, observed_at: str) -> dict:
    """Convert one parsed official UFC event-details report to common records."""
    if not isinstance(details_report, dict):
        raise ValueError("Rapport UFC attendu")
    if details_report.get("schema_version") != 1 or details_report.get("mode") != "details_read_only":
        raise ValueError("Contrat du rapport de détails UFC inattendu")
    if details_report.get("status") != "parsed":
        raise ValueError("Le rapport UFC doit avoir le statut parsed")
    if details_report.get("issues") != []:
        raise ValueError("Le rapport UFC contient des anomalies")
    if details_report.get("database_writes") is not False:
        raise ValueError("Le rapport doit confirmer l'absence d'écriture base")
    if details_report.get("automatic_publication") is not False:
        raise ValueError("Le rapport doit confirmer l'absence de publication automatique")

    event_url = _canonical_event_url(details_report.get("source_url"))
    cards = details_report.get("cards")
    if not isinstance(cards, list) or not cards:
        raise ValueError("Aucune carte officielle validée dans le rapport UFC")
    for card in cards:
        if (
            not isinstance(card, dict)
            or card.get("level") != "official"
            or _canonical_event_url(card.get("source")) != event_url
            or not isinstance(card.get("fights"), list)
        ):
            raise ValueError("Carte UFC non officielle ou rattachée à une autre fiche")
    source_sha256 = details_report.get("source_sha256")
    if not isinstance(source_sha256, str) or not re.fullmatch(r"[0-9a-f]{64}", source_sha256):
        raise ValueError("Empreinte SHA-256 de la source absente ou invalide")

    patch = details_report.get("event_patch")
    if not isinstance(patch, dict):
        raise ValueError("Projection événement UFC absente")
    title = _text(patch.get("title"), "Titre UFC")
    raw_date = patch.get("date")
    if not isinstance(raw_date, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw_date):
        raise ValueError("Date UFC au format AAAA-MM-JJ requise")
    try:
        event_date = dt.date.fromisoformat(raw_date)
    except ValueError as error:
        raise ValueError("Date UFC invalide") from error
    if event_date.isoformat() != raw_date:
        raise ValueError("Date UFC non canonique")

    venue = patch.get("place")
    if venue is not None:
        venue = _text(venue, "Lieu UFC")

    observed = _timestamp(observed_at)
    event_external_id = event_url.rsplit("/", 1)[-1]
    collection_seed = json.dumps(
        [SOURCE_ID, event_url, source_sha256, observed],
        separators=(",", ":"),
    )
    collection_id = str(uuid.uuid5(_NAMESPACE, collection_seed))

    fields = [
        ("event.title", "event_patch.title", title),
        ("event.date", "event_patch.date", event_date.isoformat()),
    ]
    if venue is not None:
        fields.append(("event.venue", "event_patch.place", venue))

    observations = []
    field_coverage = {"event": {}}
    for field_path, locator, value in fields:
        observations.append({
            "observation_id": _observation_id(collection_id, event_url, field_path, value),
            "observation_kind": "field_value",
            "source_record_id": event_url,
            "collection_id": collection_id,
            "contract_version": CONTRACT_VERSION,
            "source_id": SOURCE_ID,
            "source_kind": SOURCE_KIND,
            "entity_type": "event",
            "external_id": event_external_id,
            "local_entity_id": None,
            "organization_scope": ORGANIZATION,
            "organization_code": ORGANIZATION,
            "parent_external_ids": {},
            "field_path": field_path,
            "source_field_path": locator,
            "value": {"raw": value, "normalized": value, "state": "value"},
            "observed_at": observed,
            "source_updated_at": None,
            "evidence": {
                "reference": event_url,
                "locator": locator,
                "source_sha256": source_sha256,
            },
        })
        field_coverage["event"][field_path] = {"state": "returned"}

    collection = {
        "collection_id": collection_id,
        "source_id": SOURCE_ID,
        "source_kind": SOURCE_KIND,
        "contract_version": CONTRACT_VERSION,
        "connector_version": CONNECTOR_VERSION,
        "started_at": observed,
        "finished_at": observed,
        "status": "success",
        "coverage": "partial",
        "scope": {
            "organizations": [ORGANIZATION],
            "entity_types": ["event"],
            "event_urls": [event_url],
        },
        "field_coverage": field_coverage,
        "counters": {"observations": len(observations), "event_records": 1},
        "pagination": {"mode": "offline_report_input"},
        "errors": [],
        "warnings": ["Les combats et identités de combattants ne sont pas projetés par cet adaptateur."],
    }

    validation = get_ufc_source_registry().validate_collection(collection, observations)
    if not validation["valid"]:
        raise ValueError("Projection UFC refusée par le registre : %s" % validation["issues"])

    return {
        "mode": "offline_preview",
        "database_writes": False,
        "automatic_publication": False,
        "source_id": SOURCE_ID,
        "source_kind": SOURCE_KIND,
        "collection": collection,
        "observations": observations,
        "registry_validation": validation,
        "summary": {
            "event_url": event_url,
            "observation_count": len(observations),
            "field_paths": [item[0] for item in fields],
            "fight_observations": 0,
            "identity_candidates": 0,
        },
    }

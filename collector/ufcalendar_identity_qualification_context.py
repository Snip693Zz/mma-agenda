"""Read and validate the complete registry context required for UFCalendar identity qualification.

The reader calls a dedicated read-only RPC through an injected client. It does
not create a client, read environment variables, create snapshots, or write data.
The RPC is defined by a versioned migration; this reader neither applies it nor
assumes that it is installed on hosted Supabase.
"""
import uuid

from collector.registry_supabase_reader import RegistryReadError
from sources.common.registry import SourceRegistry


QUALIFICATION_CONTEXT_RPC = "read_identity_qualification_context_v1"
QUALIFICATION_CONTEXT_VERSION = 1
UFCALENDAR_SOURCE_ID = "ufcalendar_rest"
ALLOWED_ORGANIZATIONS = frozenset({"ufc", "pfl"})
ALLOWED_ENTITY_TYPES = frozenset({"organization", "event", "card", "fight"})
_REQUIRED_PAYLOAD_KEYS = frozenset({
    "context_version",
    "context_complete",
    "truncated",
    "collection",
    "observations",
    "candidate_identity_links",
    "verified_official_links",
    "canonical_entities",
    "source_lineages",
})


def _uuid(value, label):
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        raise RegistryReadError("Contexte de qualification invalide : UUID %s." % label) from None


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise RegistryReadError("Contexte de qualification invalide : texte %s." % label)
    return value


def _rows(payload, key):
    value = payload.get(key)
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise RegistryReadError("Contexte de qualification invalide : liste %s." % key)
    return value


def _official_sources_from_registry(source_registry):
    if not isinstance(source_registry, SourceRegistry):
        raise ValueError("source_registry doit être une instance de SourceRegistry de confiance")
    definitions = source_registry.field_policy().get("source_registry")
    if not isinstance(definitions, dict) or not definitions:
        raise ValueError("SourceRegistry ne fournit aucune définition de source")

    ufcalendar = definitions.get(UFCALENDAR_SOURCE_ID)
    ufcalendar_fields = ufcalendar.get("organization_fields") if isinstance(ufcalendar, dict) else None
    if not isinstance(ufcalendar_fields, dict):
        raise ValueError("UFCalendar doit être déclaré dans le SourceRegistry")
    ufcalendar_organizations = set()
    for organization, fields in ufcalendar_fields.items():
        normalized = _text(organization, "UFCalendar.organization").casefold()
        if normalized not in ALLOWED_ORGANIZATIONS:
            continue
        if not isinstance(fields, dict) or not fields or set(fields.values()) != {"secondary"}:
            raise ValueError("UFCalendar doit être secondaire pour chaque champ du périmètre pilote")
        ufcalendar_organizations.add(normalized)
    if not ufcalendar_organizations:
        raise ValueError("UFCalendar doit être déclaré pour UFC et/ou PFL dans le SourceRegistry")

    official = {}
    for source_id, definition in definitions.items():
        if source_id == UFCALENDAR_SOURCE_ID:
            continue
        organization_fields = definition.get("organization_fields") if isinstance(definition, dict) else None
        if not isinstance(organization_fields, dict):
            raise ValueError("Définition SourceRegistry invalide")
        supported = set()
        for organization, fields in organization_fields.items():
            normalized = _text(organization, "source.organization").casefold()
            if normalized not in ALLOWED_ORGANIZATIONS:
                continue
            if not isinstance(fields, dict) or not fields:
                raise ValueError("Définition de champs SourceRegistry invalide")
            kinds = set(fields.values())
            if not kinds.issubset({"official", "secondary"}):
                raise ValueError("Nature de champ SourceRegistry invalide")
            # A source is globally authoritative for an organization only when
            # every field it declares there is official. Mixed grants fail closed.
            if kinds == {"official"}:
                supported.add(normalized)
        if supported:
            official[source_id] = frozenset(supported)

    if not official:
        raise ValueError("aucune source uniformément officielle dans le périmètre UFC/PFL")
    return official, frozenset(ufcalendar_organizations)

class UFCalendarIdentityQualificationContextReader:
    """Fetch one complete qualification context using an injected RPC client.

    source_registry must be the trusted application SourceRegistry instance;
    source authority is never inferred from rows returned by Supabase.
    """

    def __init__(self, rpc_client, *, source_registry):
        if rpc_client is None or not callable(getattr(rpc_client, "rpc", None)):
            raise ValueError("Un client RPC injecté est obligatoire.")
        self._rpc_client = rpc_client
        self._official_sources, self._ufcalendar_organizations = _official_sources_from_registry(source_registry)

    def read_qualification_context(self, collection_id):
        collection_id = _uuid(collection_id, "collection_id")
        requested_official_ids = sorted(self._official_sources)
        try:
            response = self._rpc_client.rpc(
                QUALIFICATION_CONTEXT_RPC,
                {"p_filter": {
                    "collection_id": collection_id,
                    "official_source_ids": requested_official_ids,
                }},
            ).execute()
        except Exception:
            # RPC/client errors may contain request metadata; never expose it.
            raise RegistryReadError("Échec de lecture du contexte de qualification.") from None

        payload = getattr(response, "data", None)
        if not isinstance(payload, dict) or not _REQUIRED_PAYLOAD_KEYS.issubset(payload):
            raise RegistryReadError("Réponse RPC de qualification incomplète.")
        if payload.get("context_version") != QUALIFICATION_CONTEXT_VERSION:
            raise RegistryReadError("Version du contrat de qualification non prise en charge.")
        if payload.get("context_complete") is not True or payload.get("truncated") is not False:
            raise RegistryReadError("Contexte de qualification incomplet ou tronqué ; lecture refusée.")

        collection = payload.get("collection")
        if not isinstance(collection, dict):
            raise RegistryReadError("La collecte du contexte de qualification est invalide.")
        returned_collection_id = _uuid(collection.get("collection_id"), "collection.collection_id")
        if returned_collection_id != collection_id:
            raise RegistryReadError("La RPC a retourné une autre collecte.")
        if collection.get("source_id") != UFCALENDAR_SOURCE_ID or collection.get("source_kind") != "secondary":
            raise RegistryReadError("La collecte ne correspond pas à la source secondaire UFCalendar.")
        scope = collection.get("scope")
        organizations = scope.get("organizations") if isinstance(scope, dict) else None
        if not isinstance(organizations, list) or not organizations:
            raise RegistryReadError("Portée organisationnelle de la collecte absente.")
        normalized_organizations = set()
        for organization in organizations:
            normalized = _text(organization, "collection.scope.organizations").casefold()
            if normalized not in ALLOWED_ORGANIZATIONS:
                raise RegistryReadError("Portée organisationnelle hors pilote UFCalendar.")
            normalized_organizations.add(normalized)
        if not normalized_organizations.issubset(self._ufcalendar_organizations):
            raise RegistryReadError("Le SourceRegistry ne déclare pas UFCalendar pour toute la portée demandée.")
        official_source_ids = sorted(
            source_id for source_id, supported in self._official_sources.items()
            if supported.intersection(normalized_organizations)
        )
        if not official_source_ids:
            raise RegistryReadError("Aucune source officielle configurée pour la portée de la collecte.")

        observations = _rows(payload, "observations")
        observation_ids = set()
        for index, row in enumerate(observations):
            observation_id = _text(row.get("observation_id"), "observations[%d].observation_id" % index)
            if observation_id in observation_ids:
                raise RegistryReadError("Identifiant d'observation dupliqué dans le contexte.")
            if row.get("collection_id") != collection_id or row.get("source_id") != UFCALENDAR_SOURCE_ID:
                raise RegistryReadError("Observation étrangère à la collecte UFCalendar demandée.")
            observation_ids.add(observation_id)

        candidates = _rows(payload, "candidate_identity_links")
        candidate_ids = set()
        for index, row in enumerate(candidates):
            label = "candidate_identity_links[%d]" % index
            decision_id = _uuid(row.get("decision_id"), label + ".decision_id")
            if decision_id in candidate_ids:
                raise RegistryReadError("Décision candidate dupliquée dans le contexte.")
            candidate_ids.add(decision_id)
            if row.get("source_id") != UFCALENDAR_SOURCE_ID or row.get("status") != "candidate":
                raise RegistryReadError("Le contexte contient une identité candidate non UFCalendar.")
            if row.get("entity_type") not in ALLOWED_ENTITY_TYPES:
                raise RegistryReadError("Type d'entité candidate hors périmètre.")
            candidate_scope = row.get("organization_scope")
            if not isinstance(candidate_scope, str) or candidate_scope.strip().casefold() not in normalized_organizations:
                raise RegistryReadError("Identité candidate hors de la portée de la collecte.")
            _text(row.get("external_id"), label + ".external_id")
            _uuid(row.get("canonical_entity_id"), label + ".canonical_entity_id")
            evidence = row.get("evidence")
            evidence_ids = evidence.get("observation_ids") if isinstance(evidence, dict) else None
            if not isinstance(evidence_ids, list) or not evidence_ids:
                raise RegistryReadError("Preuve d'observation absente pour une identité candidate.")
            if any(not isinstance(item, str) or item not in observation_ids for item in evidence_ids):
                raise RegistryReadError("Identité candidate liée à une observation hors de la collecte.")

        official_links = _rows(payload, "verified_official_links")
        for index, row in enumerate(official_links):
            label = "verified_official_links[%d]" % index
            if row.get("status") != "verified":
                raise RegistryReadError("Le contexte officiel contient un lien non vérifié.")
            if row.get("source_id") not in official_source_ids:
                raise RegistryReadError("Le contexte contient une source non officielle ou hors portée.")
            if row.get("entity_type") not in ALLOWED_ENTITY_TYPES:
                raise RegistryReadError("Type d'identité officielle hors périmètre.")
            link_scope = row.get("organization_scope")
            if link_scope is not None and (
                not isinstance(link_scope, str)
                or link_scope.strip().casefold() not in normalized_organizations
            ):
                raise RegistryReadError("Identité officielle hors de la portée de la collecte.")
            _text(row.get("external_id"), label + ".external_id")
            _uuid(row.get("canonical_entity_id"), label + ".canonical_entity_id")

        canonical_entities = _rows(payload, "canonical_entities")
        canonical_by_id = {}
        for index, row in enumerate(canonical_entities):
            label = "canonical_entities[%d]" % index
            canonical_id = _uuid(row.get("id"), label + ".id")
            entity_type = row.get("entity_type")
            if entity_type not in ALLOWED_ENTITY_TYPES:
                raise RegistryReadError("Type d'entité canonique hors périmètre.")
            if canonical_id in canonical_by_id:
                raise RegistryReadError("Identifiant canonique dupliqué dans le contexte.")
            canonical_by_id[canonical_id] = entity_type
        for row in official_links:
            canonical_id = _uuid(row.get("canonical_entity_id"), "verified_official_link.canonical_entity_id")
            if canonical_by_id.get(canonical_id) != row.get("entity_type"):
                raise RegistryReadError("Lien officiel sans entité canonique présente ou de type cohérent.")

        lineages = _rows(payload, "source_lineages")
        lineage_keys = set()
        for index, row in enumerate(lineages):
            label = "source_lineages[%d]" % index
            source_a = _text(row.get("source_a_id"), label + ".source_a_id")
            source_b = _text(row.get("source_b_id"), label + ".source_b_id")
            if source_a >= source_b:
                raise RegistryReadError("Paire de sources non canonique dans une lignée.")
            pair = {source_a, source_b}
            if UFCALENDAR_SOURCE_ID not in pair or not (pair - {UFCALENDAR_SOURCE_ID}).issubset(set(official_source_ids)):
                raise RegistryReadError("Lignée hors paire UFCalendar/source officielle admissible.")
            field_path = row.get("field_path")
            if not isinstance(field_path, str) or not field_path.strip():
                raise RegistryReadError("Portée de champ absente dans une lignée.")
            key = (source_a, source_b, field_path)
            if key in lineage_keys:
                raise RegistryReadError("Lignée courante dupliquée dans le contexte.")
            lineage_keys.add(key)

        return {
            "collection": collection,
            "observations": observations,
            "candidates": candidates,
            "canonical_entities": canonical_entities,
            "verified_official_links": official_links,
            "source_lineages": lineages,
            "official_source_ids": official_source_ids,
            "context_metadata": {
                "context_version": QUALIFICATION_CONTEXT_VERSION,
                "context_complete": True,
                "truncated": False,
                "collection_id": collection_id,
                "observation_count": len(observations),
                "candidate_identity_count": len(candidates),
                "verified_official_link_count": len(official_links),
                "canonical_entity_count": len(canonical_entities),
                "source_lineage_count": len(lineages),
            },
        }

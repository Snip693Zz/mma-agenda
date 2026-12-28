"""Provider-neutral source trust registry and observation-boundary checks.

This module is configuration-driven: it contains no provider allow-list,
network client, database access, or publication behavior. A source is trusted
only when an explicit SourceDefinition grants the organization and canonical
fields concerned. Observation metadata can never grant itself trust.
"""
from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Iterable, Mapping
from urllib.parse import urlsplit

_SOURCE_KINDS = frozenset({"official", "secondary"})
_ENTITY_FIELD_NAMES = {
    "organization": frozenset({"name", "aliases", "discipline", "reference_url"}),
    "event": frozenset({"title", "date", "timezone", "location", "venue", "status", "discipline"}),
    "card": frozenset({"external_id", "event_id", "section", "order"}),
    "fight": frozenset({
        "external_id", "event_id", "card_id", "opponents", "order", "status",
        "weight_class", "rules", "rounds", "discipline", "result",
    }),
    "fighter": frozenset({"external_id", "display_name", "aliases", "identity_redirect"}),
}
_ENTITY_TYPES = frozenset(_ENTITY_FIELD_NAMES)
CANONICAL_FIELD_CATALOG_VERSION = "1.0-draft"
_CANONICAL_FIELD_PATHS = frozenset(
    f"{entity_type}.{field_name}"
    for entity_type, field_names in _ENTITY_FIELD_NAMES.items()
    for field_name in field_names
)
CANONICAL_FIELD_PATHS = _CANONICAL_FIELD_PATHS
_RELATIONSHIPS = frozenset({"independent", "same_origin", "unknown"})
_PROOF_KINDS = frozenset({
    "provider_attribution",
    "shared_origin_documentation",
    "direct_source_comparison",
    "synthetic_fixture",
})
_RELATIONSHIP_PROOF_KINDS = {
    "independent": frozenset({"direct_source_comparison", "synthetic_fixture"}),
    "same_origin": frozenset({
        "provider_attribution", "shared_origin_documentation",
        "direct_source_comparison", "synthetic_fixture",
    }),
    "unknown": _PROOF_KINDS,
}


def _text(value: Any) -> str | None:
    return value.strip() if isinstance(value, str) and value.strip() else None


@dataclass(frozen=True)
class SourceDeclaration:
    """Technical connector metadata; it never grants source authority."""

    source_id: str
    display_name: str
    connector_version: str
    method: str
    reference_url: str | None = None
    attribution: str | None = None

    def __post_init__(self) -> None:
        source_id = _text(self.source_id)
        display_name = _text(self.display_name)
        connector_version = _text(self.connector_version)
        method = _text(self.method)
        if source_id is None or source_id != source_id.casefold():
            raise ValueError("source_id doit être stable, non vide et en minuscules")
        if display_name is None:
            raise ValueError("display_name doit être renseigné")
        if connector_version is None:
            raise ValueError("connector_version doit être renseigné")
        if method is None:
            raise ValueError("method doit être renseigné")

        reference_url = self.reference_url
        if reference_url is not None:
            if not isinstance(reference_url, str) or not reference_url.strip():
                raise ValueError("reference_url doit être une URL HTTP(S) absolue ou NULL")
            try:
                parsed = urlsplit(reference_url.strip())
                hostname = parsed.hostname
                port = parsed.port
            except ValueError as error:
                raise ValueError(
                    "reference_url doit être une URL HTTP(S) correctement formée"
                ) from error
            if (
                parsed.scheme not in {"http", "https"}
                or not parsed.netloc
                or hostname is None
                or any(character.isspace() for character in parsed.netloc)
                or "\\" in parsed.netloc
                or parsed.netloc.endswith(":")
                or (port is not None and port == 0)
                or parsed.username is not None
                or parsed.password is not None
                or parsed.query
                or parsed.fragment
            ):
                raise ValueError(
                    "reference_url doit être une URL HTTP(S) valide, "
                    "sans identifiant, requête ni fragment"
                )
            reference_url = reference_url.strip()

        attribution = self.attribution
        if attribution is not None:
            attribution = _text(attribution)
            if attribution is None:
                raise ValueError("attribution doit être non vide ou NULL")

        object.__setattr__(self, "source_id", source_id)
        object.__setattr__(self, "display_name", display_name)
        object.__setattr__(self, "connector_version", connector_version)
        object.__setattr__(self, "method", method)
        object.__setattr__(self, "reference_url", reference_url)
        object.__setattr__(self, "attribution", attribution)


def _field_entity_type(field_path: str) -> str | None:
    if field_path not in _CANONICAL_FIELD_PATHS:
        return None
    prefix, separator, remainder = field_path.partition(".")
    return prefix if separator and remainder else None


@dataclass(frozen=True)
class SourceDefinition:
    """Explicit trust grants for one source, by organization and field."""

    source_id: str
    kind: str
    organization_fields: Mapping[str, Iterable[str]]
    field_kinds: Mapping[str, Mapping[str, str]] | None = None

    def __post_init__(self) -> None:
        source_id = _text(self.source_id)
        if source_id is None or source_id != source_id.casefold():
            raise ValueError("source_id doit être stable, non vide et en minuscules")
        if not isinstance(self.kind, str) or self.kind not in _SOURCE_KINDS:
            raise ValueError("source kind doit être official ou secondary")
        if not isinstance(self.organization_fields, Mapping) or not self.organization_fields:
            raise ValueError("organization_fields doit définir au moins une organisation")

        normalized: dict[str, tuple[str, ...]] = {}
        for raw_org, raw_fields in self.organization_fields.items():
            org = _text(raw_org)
            if org is None:
                raise ValueError("code organisation vide")
            key = org.casefold()
            if key in {"*", "all"}:
                raise ValueError("les organisations génériques ou jokers sont interdites")
            if key in normalized:
                raise ValueError("code organisation dupliqué après normalisation")
            if isinstance(raw_fields, (str, bytes)):
                raise ValueError("les champs d'une organisation doivent être une liste")
            try:
                fields = tuple(sorted({_text(item) for item in raw_fields}))
            except TypeError as error:
                raise ValueError("liste de champs invalide") from error
            if not fields or None in fields:
                raise ValueError("chaque organisation doit avoir des champs explicites")
            for field_path in fields:
                if _field_entity_type(field_path) is None:
                    raise ValueError("chemin canonique invalide: %s" % field_path)
            normalized[key] = fields

        overrides: dict[str, Mapping[str, str]] = {}
        if self.field_kinds is not None:
            if not isinstance(self.field_kinds, Mapping):
                raise ValueError("field_kinds doit être un objet organisation/champ")
            for raw_org, raw_grants in self.field_kinds.items():
                org = _text(raw_org)
                key = org.casefold() if org else None
                if key not in normalized or not isinstance(raw_grants, Mapping):
                    raise ValueError("field_kinds référence une organisation inconnue")
                grants: dict[str, str] = {}
                for raw_field, kind in raw_grants.items():
                    field_path = _text(raw_field)
                    if field_path not in normalized[key] or not isinstance(kind, str) or kind not in _SOURCE_KINDS:
                        raise ValueError("dérogation de nature/champ invalide")
                    grants[field_path] = kind
                overrides[key] = MappingProxyType(dict(sorted(grants.items())))

        object.__setattr__(self, "source_id", source_id)
        object.__setattr__(
            self,
            "organization_fields",
            MappingProxyType({key: normalized[key] for key in sorted(normalized)}),
        )
        object.__setattr__(
            self,
            "field_kinds",
            MappingProxyType({key: overrides[key] for key in sorted(overrides)}),
        )

    @property
    def organizations(self) -> tuple[str, ...]:
        return tuple(self.organization_fields)

    @property
    def fields(self) -> tuple[str, ...]:
        return tuple(sorted({
            field for fields in self.organization_fields.values() for field in fields
        }))

    def kind_for(self, organization: str, field_path: str) -> str | None:
        fields = self.organization_fields.get(organization.casefold())
        if fields is None or field_path not in fields:
            return None
        return self.field_kinds.get(organization.casefold(), {}).get(field_path, self.kind)

    @property
    def kinds(self) -> frozenset[str]:
        return frozenset(
            self.kind_for(org, field)
            for org, fields in self.organization_fields.items()
            for field in fields
        )


class SourceRegistry:
    """Registry that emits the existing multi-source resolver policy shape."""

    def __init__(
        self,
        definitions: Iterable[SourceDefinition],
        declarations: Iterable[SourceDeclaration] | None = None,
    ):
        if isinstance(definitions, (str, bytes, Mapping)):
            raise ValueError("definitions doit être une liste de SourceDefinition")
        try:
            items = tuple(definitions)
        except TypeError as error:
            raise ValueError("definitions doit être une liste de SourceDefinition") from error
        if not items or any(not isinstance(item, SourceDefinition) for item in items):
            raise ValueError("au moins une SourceDefinition valide est requise")
        by_id: dict[str, SourceDefinition] = {}
        for item in items:
            if item.source_id in by_id:
                raise ValueError("source_id dupliqué: %s" % item.source_id)
            by_id[item.source_id] = item
        self._definitions = dict(sorted(by_id.items()))

        if declarations is None:
            declaration_items: tuple[SourceDeclaration, ...] = ()
        else:
            if isinstance(declarations, (str, bytes, Mapping)):
                raise ValueError("declarations doit être une liste de SourceDeclaration")
            try:
                declaration_items = tuple(declarations)
            except TypeError as error:
                raise ValueError("declarations doit être une liste de SourceDeclaration") from error
            if any(not isinstance(item, SourceDeclaration) for item in declaration_items):
                raise ValueError("declarations contient un élément invalide")

        declared: dict[str, SourceDeclaration] = {}
        for item in declaration_items:
            if item.source_id in declared:
                raise ValueError("source_id de déclaration dupliqué: %s" % item.source_id)
            if item.source_id not in self._definitions:
                raise ValueError("déclaration sans SourceDefinition de confiance: %s" % item.source_id)
            declared[item.source_id] = item
        self._declarations = dict(sorted(declared.items()))

    def definition(self, source_id: str) -> SourceDefinition | None:
        if not isinstance(source_id, str):
            return None
        return self._definitions.get(source_id)

    def declaration(self, source_id: str) -> SourceDeclaration | None:
        if not isinstance(source_id, str):
            return None
        return self._declarations.get(source_id)

    def field_policy(self) -> dict[str, Any]:
        """Return a provider-neutral policy retaining field-level source kind."""
        source_registry: dict[str, Any] = {}
        eligible_sources: dict[str, dict[str, list[str]]] = {}
        for source_id, definition in self._definitions.items():
            source_registry[source_id] = {
                "organization_fields": {
                    organization: {
                        field: definition.kind_for(organization, field)
                        for field in fields
                    }
                    for organization, fields in definition.organization_fields.items()
                }
            }
            for organization, fields in definition.organization_fields.items():
                for field_path in fields:
                    eligible_sources.setdefault(field_path, {}).setdefault(
                        organization, []
                    ).append(source_id)
        for field_policy in eligible_sources.values():
            for source_ids in field_policy.values():
                source_ids.sort()
        return {"source_registry": source_registry, "eligible_sources": eligible_sources}

    def resolver_policy(self) -> dict[str, dict[str, Any]]:
        """Adapt to the current resolver only when each source has one kind."""
        mixed = [
            source_id for source_id, definition in self._definitions.items()
            if len(definition.kinds) != 1
        ]
        if mixed:
            raise ValueError(
                "le résolveur actuel ne représente pas la nature de source par champ: "
                + ", ".join(mixed)
            )
        field_policy = self.field_policy()
        source_registry = {}
        for source_id, definition in self._definitions.items():
            source_registry[source_id] = {
                "kind": next(iter(definition.kinds)),
                "organizations": list(definition.organizations),
                "fields": list(definition.fields),
            }
        return {
            "source_registry": source_registry,
            "eligible_sources": field_policy["eligible_sources"],
        }

    def validate_collection(self, collection: Any, observations: Any) -> dict[str, Any]:
        """Validate trust and scope before observations reach the resolver."""
        issues: list[dict[str, Any]] = []
        if not isinstance(collection, dict):
            return {"valid": False, "issues": [{"reason": "COLLECTION_NOT_OBJECT"}]}
        source_id = _text(collection.get("source_id"))
        definition = self.definition(source_id) if source_id else None
        if definition is None:
            issues.append({"reason": "SOURCE_NOT_REGISTERED", "source_id": source_id})
        declaration = self.declaration(source_id) if source_id else None
        if declaration is not None:
            connector_version = _text(collection.get("connector_version"))
            if connector_version is None:
                issues.append({"reason": "COLLECTION_CONNECTOR_VERSION_MISSING"})
            elif connector_version != declaration.connector_version:
                issues.append({
                    "reason": "COLLECTION_CONNECTOR_VERSION_MISMATCH",
                    "expected": declaration.connector_version,
                    "received": connector_version,
                })
        collection_kind = collection.get("source_kind")
        if not isinstance(collection_kind, str) or collection_kind not in _SOURCE_KINDS:
            issues.append({"reason": "COLLECTION_SOURCE_KIND_INVALID"})
        elif definition and collection_kind not in definition.kinds:
            issues.append({"reason": "COLLECTION_SOURCE_KIND_MISMATCH"})
        if not _text(collection.get("contract_version")):
            issues.append({"reason": "COLLECTION_CONTRACT_VERSION_MISSING"})
        if not isinstance(observations, (list, tuple)):
            issues.append({"reason": "OBSERVATIONS_NOT_LIST"})
            observations = ()

        scope = collection.get("scope")
        scoped_orgs: set[str] | None = None
        if not isinstance(scope, dict):
            issues.append({"reason": "COLLECTION_SCOPE_INVALID"})
        elif "organizations" not in scope:
            issues.append({"reason": "COLLECTION_ORGANIZATIONS_MISSING"})
        if isinstance(scope, dict) and "organizations" in scope:
            raw_orgs = scope.get("organizations")
            if not isinstance(raw_orgs, (list, tuple, set)):
                issues.append({"reason": "COLLECTION_ORGANIZATION_SCOPE_INVALID"})
                scoped_orgs = set()
            else:
                normalized_orgs = [
                    value.strip().casefold()
                    if isinstance(value, str) and value.strip() else None
                    for value in raw_orgs
                ]
                if not normalized_orgs or any(value is None for value in normalized_orgs):
                    issues.append({"reason": "COLLECTION_ORGANIZATION_SCOPE_INVALID"})
                    scoped_orgs = set()
                else:
                    scoped_orgs = set(normalized_orgs)
                if definition is not None:
                    for org in scoped_orgs:
                        if org not in definition.organization_fields:
                            issues.append({
                                "reason": "COLLECTION_ORGANIZATION_NOT_ELIGIBLE",
                                "organization": org,
                            })

        for index, observation in enumerate(observations):
            label = {
                "index": index,
                "observation_id": (
                    observation.get("observation_id")
                    if isinstance(observation, dict) else None
                ),
            }
            if not isinstance(observation, dict):
                issues.append({**label, "reason": "OBSERVATION_NOT_OBJECT"})
                continue
            if definition is None:
                issues.append({**label, "reason": "OBSERVATION_SOURCE_NOT_REGISTERED"})
                continue
            if observation.get("source_id") != definition.source_id:
                issues.append({**label, "reason": "OBSERVATION_SOURCE_ID_MISMATCH"})
            if observation.get("contract_version") != collection.get("contract_version"):
                issues.append({**label, "reason": "OBSERVATION_CONTRACT_VERSION_MISMATCH"})

            entity_type = _text(observation.get("entity_type"))
            field_path = _text(observation.get("field_path"))
            if entity_type not in _ENTITY_TYPES:
                issues.append({**label, "reason": "OBSERVATION_ENTITY_TYPE_INVALID"})
            if field_path is None or _field_entity_type(field_path) != entity_type:
                issues.append({**label, "reason": "FIELD_ENTITY_TYPE_MISMATCH"})

            raw_scope = _text(observation.get("organization_scope"))
            raw_code = _text(observation.get("organization_code"))
            if raw_scope and raw_code and raw_scope.casefold() != raw_code.casefold():
                issues.append({**label, "reason": "ORGANIZATION_SCOPE_CONFLICT"})
                continue
            organization = (raw_scope or raw_code or "").casefold()
            if not organization:
                issues.append({**label, "reason": "ORGANIZATION_SCOPE_MISSING"})
                continue
            if scoped_orgs is not None and organization not in scoped_orgs:
                issues.append({**label, "reason": "OBSERVATION_OUTSIDE_COLLECTION_SCOPE"})
            allowed_fields = definition.organization_fields.get(organization)
            if allowed_fields is None:
                issues.append({**label, "reason": "SOURCE_ORGANIZATION_NOT_ELIGIBLE"})
            elif field_path not in allowed_fields:
                issues.append({**label, "reason": "SOURCE_FIELD_NOT_ELIGIBLE"})
            elif observation.get("source_kind") != definition.kind_for(organization, field_path):
                issues.append({**label, "reason": "OBSERVATION_SOURCE_KIND_MISMATCH"})

            observation_kind = observation.get("observation_kind", "field_value")
            if (
                not isinstance(observation_kind, str)
                or observation_kind not in {"field_value", "entity_relation"}
            ):
                issues.append({**label, "reason": "OBSERVATION_KIND_INVALID"})

        return {"valid": not issues, "issues": issues}


def validate_source_relationships(
    relationships: Any,
    *,
    registry: SourceRegistry,
    allow_synthetic: bool = False,
) -> dict[str, Any]:
    """Validate lineage evidence against registered sources.

    Evidence kinds are relationship-specific: shared-origin documentation can
    never establish independence. Unknown lineage remains non-independent.
    """
    if not isinstance(registry, SourceRegistry):
        return {
            "valid": False,
            "relationships": [],
            "issues": [{"reason": "SOURCE_REGISTRY_REQUIRED"}],
        }
    if not isinstance(relationships, (list, tuple)):
        return {
            "valid": False,
            "relationships": [],
            "issues": [{"reason": "RELATIONSHIPS_NOT_LIST"}],
        }
    normalized: list[dict[str, Any]] = []
    issues: list[dict[str, Any]] = []
    seen: dict[tuple[tuple[str, str], str], tuple[str, str | None]] = {}

    for index, item in enumerate(relationships):
        label = {"index": index}
        if not isinstance(item, dict):
            issues.append({**label, "reason": "RELATIONSHIP_NOT_OBJECT"})
            continue
        source_ids = item.get("source_ids")
        if not isinstance(source_ids, (list, tuple)) or len(source_ids) != 2:
            issues.append({**label, "reason": "SOURCE_PAIR_INVALID"})
            continue
        raw_pair = [_text(value) for value in source_ids]
        if any(value is None or value != value.casefold() for value in raw_pair):
            issues.append({**label, "reason": "SOURCE_PAIR_INVALID"})
            continue
        pair = tuple(sorted(set(raw_pair)))
        if len(pair) != 2:
            issues.append({**label, "reason": "SOURCE_PAIR_INVALID"})
            continue
        missing_sources = [
            source_id for source_id in pair if registry.definition(source_id) is None
        ]
        if missing_sources:
            issues.append({
                **label,
                "reason": "SOURCE_NOT_REGISTERED",
                "source_ids": missing_sources,
            })
            continue
        relationship = item.get("relationship")
        if not isinstance(relationship, str) or relationship not in _RELATIONSHIPS:
            issues.append({**label, "reason": "RELATIONSHIP_KIND_INVALID"})
            continue
        field_paths = item.get("field_paths")
        field_path = item.get("field_path")
        if field_paths is not None and field_path is not None:
            issues.append({**label, "reason": "RELATIONSHIP_FIELD_SCOPE_DUPLICATED"})
            continue
        if field_paths is not None:
            if not isinstance(field_paths, (list, tuple)) or not field_paths:
                issues.append({**label, "reason": "RELATIONSHIP_FIELD_SCOPE_INVALID"})
                continue
            normalized_fields = [_text(value) for value in field_paths]
            if any(value is None for value in normalized_fields):
                issues.append({**label, "reason": "RELATIONSHIP_FIELD_SCOPE_INVALID"})
                continue
            fields = sorted(set(normalized_fields))
        elif field_path is not None:
            normalized_field = _text(field_path)
            if normalized_field is None:
                issues.append({**label, "reason": "RELATIONSHIP_FIELD_SCOPE_INVALID"})
                continue
            fields = [normalized_field]
        else:
            fields = []
        if any(_field_entity_type(value) is None for value in fields):
            issues.append({**label, "reason": "RELATIONSHIP_FIELD_PATH_INVALID"})
            continue
        if relationship == "independent" and not fields:
            issues.append({**label, "reason": "INDEPENDENCE_REQUIRES_FIELD_SCOPE"})
            continue

        evidence = item.get("evidence")
        if relationship == "unknown" and evidence is None:
            evidence_value = None
        else:
            if not isinstance(evidence, dict):
                issues.append({**label, "reason": "RELATIONSHIP_EVIDENCE_REQUIRED"})
                continue
            kind = evidence.get("kind")
            reference = _text(evidence.get("reference"))
            if not isinstance(kind, str) or kind not in _PROOF_KINDS or not reference:
                issues.append({**label, "reason": "RELATIONSHIP_EVIDENCE_INVALID"})
                continue
            if kind not in _RELATIONSHIP_PROOF_KINDS[relationship]:
                issues.append({
                    **label,
                    "reason": (
                        "INDEPENDENCE_CONTRADICTED_BY_SHARED_ORIGIN_EVIDENCE"
                        if relationship == "independent"
                        and kind == "shared_origin_documentation"
                        else "RELATIONSHIP_EVIDENCE_MISMATCH"
                    ),
                })
                continue
            if kind == "synthetic_fixture" and not allow_synthetic:
                issues.append({**label, "reason": "SYNTHETIC_EVIDENCE_NOT_ALLOWED"})
                continue
            evidence_value = dict(evidence)

        upstream = item.get("upstream_source_id")
        if relationship == "same_origin" and upstream not in pair:
            issues.append({**label, "reason": "SAME_ORIGIN_UPSTREAM_INVALID"})
            continue
        if relationship != "same_origin" and upstream is not None:
            issues.append({**label, "reason": "UNEXPECTED_UPSTREAM_SOURCE"})
            continue

        basis = _text(item.get("basis"))
        if basis is None:
            issues.append({**label, "reason": "RELATIONSHIP_BASIS_REQUIRED"})
            continue
        entry = {
            "source_ids": list(pair),
            "relationship": relationship,
            "basis": basis,
            "evidence": evidence_value,
        }
        if fields:
            entry["field_paths"] = fields
        if relationship == "same_origin":
            entry["upstream_source_id"] = upstream

        affected_fields = fields or ["*"]
        conflict = any(
            known_pair == pair
            and (known_field == "*" or field == "*" or known_field == field)
            and (
                known_value[0] != relationship
                or (relationship == "same_origin" and known_value[1] != upstream)
            )
            for field in affected_fields
            for (known_pair, known_field), known_value in seen.items()
        )
        if conflict:
            issues.append({**label, "reason": "CONFLICTING_SOURCE_RELATIONSHIP"})
            continue
        for field in affected_fields:
            seen[(pair, field)] = (
                relationship, upstream if relationship == "same_origin" else None
            )
        normalized.append(entry)

    return {"valid": not issues, "relationships": normalized, "issues": issues}

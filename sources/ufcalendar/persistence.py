"""Pure adapters for the UFCalendar persistence/resolver boundary."""
import json
import re
import uuid
from datetime import datetime
SOURCE_ID="ufcalendar_rest"; SOURCE_KIND="secondary"; CONTRACT_VERSION="1.0-draft"
CONNECTOR_VERSION="ufcalendar-rest"; ORGANIZATIONS=("UFC","PFL")
FIELD_PATHS=("event.title","event.date","event.sport","fight.sport","fight.fighter_a.name","fight.fighter_b.name","fight.discipline","fight.opponents","fight.weight_class","fight.scheduled_rounds","fight.rounds","fight.order","fight.section","fight.status")
VALUE_STATES={"value","explicit_null","unreadable"}
RESOLUTION_STATUSES={"RESOLVED","CONFLICT","AMBIGUOUS","UNKNOWN","NOT_ELIGIBLE"}
RELIABILITY_TO_SQL={"OFFICIAL":"OFFICIAL","CONFIRMED":"CONFIRMED","NON-OFFICIAL — TO CONFIRM":"NON_OFFICIAL_TO_CONFIRM"}
COLLECTION_COLUMNS=("collection_id","source_id","source_kind","contract_version","connector_version","started_at","finished_at","status","coverage","scope","field_coverage","coverage_note","counters","pagination","errors","warnings","metadata")
OBSERVATION_COLUMNS=("observation_id","collection_id","observation_kind","source_record_id","contract_version","source_id","source_kind","entity_type","external_id","organization_scope","parent_external_ids","local_entity_id","field_path","source_field_path","raw_value","normalized_value","value_state","observed_at","source_updated_at","evidence","extra")

def _uuid_text(value,label):
    try: return str(uuid.UUID(str(value)))
    except (TypeError,ValueError,AttributeError) as error: raise ValueError("%s doit être un UUID valide"%label) from error

def _required_text(value,label):
    if not isinstance(value,str) or not value.strip(): raise ValueError("%s doit être une chaîne non vide"%label)
    return value.strip()

_RFC3339_TIMESTAMP_PATTERN = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})"
)


def _required_rfc3339_timestamp(value, label):
    """Require an ISO-8601/RFC-3339 timestamp with an explicit UTC offset."""
    if not isinstance(value, str) or not value.strip():
        raise ValueError("%s doit être une chaîne non vide" % label)
    if value != value.strip():
        raise ValueError("%s ne doit pas contenir d’espaces superflus" % label)
    value = _required_text(value, label)
    if not _RFC3339_TIMESTAMP_PATTERN.fullmatch(value):
        raise ValueError("%s doit être un horodatage RFC 3339 avec fuseau horaire" % label)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as error:
        raise ValueError("%s doit être un horodatage RFC 3339 valide" % label) from error
    if parsed.utcoffset() is None:
        raise ValueError("%s doit inclure un fuseau horaire" % label)
    return value

def normalize_resolver_observations(observations):
    """Normalise la casse de la portée organisationnelle pour les clés d'identité."""
    normalized=[]
    for index,item in enumerate(observations or ()):
        if not isinstance(item,dict): raise ValueError("observations[%d] doit être un objet"%index)
        record=dict(item)
        scope=record.get("organization_scope")
        if isinstance(scope,str) and scope.strip(): record["organization_scope"]=scope.strip().casefold()
        normalized.append(record)
    return normalized

def resolver_policy():
    """Return the resolver policy from the trusted application SourceRegistry."""
    from sources.registry import get_source_registry

    return get_source_registry().resolver_policy()

def build_source_batch(collection, observations):
    """Convertit une collecte enregistrée au format RPC commun Phase 1.

    L'autorité de la source, son organisation et ses champs sont vérifiés par
    le registre applicatif. Les contraintes spécifiques UFCalendar restent
    dans ses adaptateurs d'identité ; cette frontière de persistance est neutre.
    """
    if not isinstance(collection, dict) or not isinstance(observations, (list, tuple)):
        raise ValueError("collection et observations doivent être un objet et une liste")
    collection_id = _uuid_text(collection.get("collection_id"), "collection_id")
    source_id = _required_text(collection.get("source_id"), "collection.source_id")
    source_kind = _required_text(collection.get("source_kind"), "collection.source_kind")
    contract = _required_text(collection.get("contract_version"), "collection.contract_version")
    for index, item in enumerate(observations):
        label = "observations[%d]" % index
        if not isinstance(item, dict):
            raise ValueError("%s doit être un objet" % label)
        if any(item.get(key) != expected for key, expected in (
            ("source_id", source_id), ("source_kind", source_kind),
            ("contract_version", contract),
        )):
            raise ValueError("%s métadonnées source différentes de la collecte" % label)

    # Import local : sources.registry importe les constantes UFCalendar de ce
    # module. Le registre reste l'unique autorité de confiance multi-source.
    from sources.registry import get_source_registry

    validation = get_source_registry().validate_collection(collection, observations)
    issues = validation["issues"]
    scope = collection.get("scope")
    # Les collectes vides sont conservées comme traces de collecte, même si
    # aucun organisme n'a été retourné. Sans observation, aucun champ n'obtient
    # de confiance ; toute autre anomalie du registre reste bloquante.
    if (
        not observations
        and isinstance(scope, dict)
        and scope.get("organizations") == []
    ):
        issues = [
            issue for issue in issues
            if issue.get("reason") != "COLLECTION_ORGANIZATION_SCOPE_INVALID"
        ]
    if issues:
        raise ValueError("Collecte refusée par le registre applicatif : %s" % issues)

    collection_row = {key: collection.get(key) for key in COLLECTION_COLUMNS}
    collection_row["collection_id"] = collection_id
    collection_row["source_id"] = source_id
    metadata = collection.get("metadata") or {}
    if not isinstance(metadata, dict):
        raise ValueError("collection.metadata doit être un objet")
    collection_row["metadata"] = dict(metadata)
    for key in ("scope", "field_coverage", "counters", "pagination"):
        if not isinstance(collection_row.get(key), dict):
            raise ValueError("collection.%s doit être un objet" % key)
    for key in ("errors", "warnings"):
        if not isinstance(collection_row.get(key), list):
            raise ValueError("collection.%s doit être une liste" % key)
    for key in ("started_at", "status", "coverage", "connector_version"):
        if collection_row.get(key) is None:
            raise ValueError("collection.%s est obligatoire" % key)

    rows = []
    seen = set()
    for index, item in enumerate(observations):
        label = "observations[%d]" % index
        if not isinstance(item, dict):
            raise ValueError("%s doit être un objet" % label)
        observation_id = _required_text(item.get("observation_id"), label + ".observation_id")
        if observation_id in seen:
            raise ValueError("observation_id dupliqué dans le lot")
        seen.add(observation_id)
        if _uuid_text(item.get("collection_id"), label + ".collection_id") != collection_id:
            raise ValueError("%s.collection_id ne correspond pas à la collecte" % label)
        if any(item.get(key) != expected for key, expected in (
            ("source_id", source_id), ("source_kind", source_kind),
            ("contract_version", contract),
        )):
            raise ValueError("%s métadonnées source différentes de la collecte" % label)
        value = item.get("value")
        if not isinstance(value, dict) or set(value) - {"raw", "normalized", "state"}:
            raise ValueError("%s.value invalide" % label)
        if value.get("state") not in VALUE_STATES:
            raise ValueError("%s.value.state invalide" % label)
        entity_type = _required_text(item.get("entity_type"), label + ".entity_type")
        if entity_type not in {"organization", "event", "card", "fight", "fighter"}:
            raise ValueError("%s.entity_type invalide" % label)
        parent_ids = item.get("parent_external_ids") or {}
        evidence = item.get("evidence") or {}
        extra = item.get("extra") or {}
        if not all(isinstance(value, dict) for value in (parent_ids, evidence, extra)):
            raise ValueError("%s contient un objet JSON invalide" % label)
        extra = dict(extra)
        if item.get("organization_code") is not None:
            extra.setdefault("organization_code", item["organization_code"])
        organization = item.get("organization_scope")
        if organization is not None:
            if not isinstance(organization, str) or not organization.strip():
                raise ValueError("%s.organization_scope doit être une chaîne non vide ou NULL" % label)
            organization = organization.strip().casefold()

        row = {
            "observation_id": observation_id,
            "collection_id": collection_id,
            "observation_kind": item.get("observation_kind") or "field_value",
            "source_record_id": item.get("source_record_id"),
            "contract_version": contract,
            "source_id": source_id,
            "source_kind": source_kind,
            "entity_type": entity_type,
            "external_id": None if item.get("external_id") is None else str(item["external_id"]),
            "organization_scope": organization,
            "parent_external_ids": dict(parent_ids),
            "local_entity_id": None if item.get("local_entity_id") is None else str(item["local_entity_id"]),
            "field_path": _required_text(item.get("field_path"), label + ".field_path"),
            "source_field_path": item.get("source_field_path"),
            "raw_value": value.get("raw"),
            "normalized_value": value.get("normalized"),
            "value_state": value["state"],
            "observed_at": _required_text(item.get("observed_at"), label + ".observed_at"),
            "source_updated_at": item.get("source_updated_at"),
            "evidence": dict(evidence),
            "extra": extra,
        }
        if row["observation_kind"] not in {"field_value", "entity_relation"}:
            raise ValueError("%s.observation_kind invalide" % label)
        rows.append({key: row.get(key) for key in OBSERVATION_COLUMNS})
    return {"collection": collection_row, "observations": rows}

def resolver_context_from_registry(identity_link_rows=(),source_lineage_rows=()):
    """Traduit les vues courantes SQL vers les entrées de confiance du résolveur."""
    identities=[]; relationships=[]
    for index,row in enumerate(identity_link_rows or ()):
        if not isinstance(row,dict): raise ValueError("identity_link_rows[%d] doit être un objet"%index)
        if row.get("status")!="verified": continue
        canonical=_uuid_text(row.get("canonical_entity_id"),"canonical_entity_id")
        source=_required_text(row.get("source_id"),"identity.source_id"); entity=_required_text(row.get("entity_type"),"identity.entity_type")
        external_id=_required_text(str(row.get("external_id") or ""),"identity.external_id"); basis=_required_text(row.get("basis"),"identity.basis")
        evidence=row.get("evidence")
        if not isinstance(evidence,dict): raise ValueError("une identité vérifiée doit conserver sa preuve structurée")
        external={"source_id":source,"external_id":external_id}
        if row.get("organization_scope") is not None:
            scope=row["organization_scope"]
            if not isinstance(scope,str) or not scope.strip(): raise ValueError("identity.organization_scope doit être une chaîne non vide ou NULL")
            external["organization_scope"]=scope.strip().casefold()
        identities.append({"entity_type":entity,"local_entity_id":canonical,"status":"verified","basis":basis,"evidence":dict(evidence),"external_ids":[external]})
    for index,row in enumerate(source_lineage_rows or ()):
        if not isinstance(row,dict): raise ValueError("source_lineage_rows[%d] doit être un objet"%index)
        source_a=_required_text(row.get("source_a_id"),"lineage.source_a_id"); source_b=_required_text(row.get("source_b_id"),"lineage.source_b_id")
        if source_a==source_b: raise ValueError("une lignée ne peut relier une source à elle-même")
        relationship=row.get("relationship")
        if relationship not in {"independent","same_origin","unknown"}: raise ValueError("relationship de lignée invalide")
        evidence=row.get("evidence")
        if not isinstance(evidence,dict): raise ValueError("une lignée doit conserver sa preuve structurée")
        item={"source_ids":sorted([source_a,source_b]),"relationship":relationship,"basis":row.get("basis"),"evidence":dict(evidence)}
        if row.get("field_path") is not None: item["field_path"]=row["field_path"]
        if row.get("upstream_source_id") is not None: item["upstream_source_id"]=row["upstream_source_id"]
        relationships.append(item)
    return {"identity_registry":identities,"source_relationships":relationships}

def resolver_inputs_from_registry(collection_rows,observation_rows,identity_link_rows=(),source_lineage_rows=()):
    """Reconstruit les entrées du résolveur à partir des lignes SQL lues."""
    collections=[]
    for row in collection_rows or ():
        if not isinstance(row,dict): raise ValueError("collection SQL invalide")
        collections.append({key:row.get(key) for key in COLLECTION_COLUMNS})
    observations=[]
    for row in observation_rows or ():
        if not isinstance(row,dict): raise ValueError("observation SQL invalide")
        extra=row.get("extra") or {}
        if not isinstance(extra,dict): raise ValueError("observation.extra SQL doit être un objet")
        item={key:row.get(key) for key in ("observation_id","collection_id","observation_kind","source_record_id","contract_version","source_id","source_kind","entity_type","external_id","organization_scope","parent_external_ids","local_entity_id","field_path","source_field_path","observed_at","source_updated_at","evidence")}
        item["value"]={"raw":row.get("raw_value"),"normalized":row.get("normalized_value"),"state":row.get("value_state")}
        if extra.get("organization_code") is not None: item["organization_code"]=extra["organization_code"]
        observations.append(item)
    return {"collections":collections,"observations":normalize_resolver_observations(observations),**resolver_context_from_registry(identity_link_rows,source_lineage_rows),**resolver_policy()}

def build_resolution_records(resolution,*,decided_at,request_id=None,decision_id_factory=None,supersedes_by_key=None):
    """Prépare les lignes candidates Phase 3 sans les envoyer à Supabase."""
    if not isinstance(resolution,dict) or not isinstance(resolution.get("fields"),list): raise ValueError("rapport de résolution invalide")
    decided_at=_required_text(decided_at,"decided_at")
    if request_id is not None and decision_id_factory is not None:
        raise ValueError("request_id et decision_id_factory ne peuvent pas être combinés")
    namespace=uuid.UUID(_uuid_text(request_id,"request_id")) if request_id is not None else None
    factory=decision_id_factory or uuid.uuid4
    supersedes_by_key=supersedes_by_key or {}
    decisions=[]; links=[]; skipped=[]; seen_decisions=set(); rule_version=resolution.get("rule_version") or "resolver-rules-0.1.0"
    for index,field in enumerate(resolution["fields"]):
        if not isinstance(field,dict): raise ValueError("fields[%d] doit être un objet"%index)
        try: canonical=_uuid_text(field.get("local_entity_id"),"local_entity_id")
        except ValueError: skipped.append({"field_path":field.get("field_path"),"reason":"CANONICAL_ID_NOT_VERIFIED"}); continue
        status=field.get("status")
        if status not in RESOLUTION_STATUSES: raise ValueError("statut de résolution SQL non reconnu")
        selected=field.get("selected_observations") or []; reliability=resolved_value=None
        if status=="RESOLVED":
            reliability=RELIABILITY_TO_SQL.get(field.get("reliability"))
            if reliability is None: raise ValueError("fiabilité du résolveur non reconnue")
            resolved_value=field.get("value")
            if not selected: raise ValueError("une décision résolue doit référencer une observation sélectionnée")
        elif selected: raise ValueError("une décision non résolue ne peut sélectionner d'observation")
        field_path=_required_text(field.get("field_path"),"field_path")
        decision_value=uuid.uuid5(namespace,canonical+"|"+field_path) if namespace is not None else factory()
        decision_id=_uuid_text(decision_value,"decision_id")
        if decision_id in seen_decisions: raise ValueError("decision_id dupliqué")
        seen_decisions.add(decision_id)
        supersedes=supersedes_by_key.get(canonical+"|"+field_path)
        if supersedes is not None: supersedes=_uuid_text(supersedes,"supersedes_decision_id")
        reasons=field.get("reasons") or []
        if not isinstance(reasons,list) or not all(isinstance(x,str) for x in reasons): raise ValueError("reason_codes doit être une liste de chaînes")
        decisions.append({"decision_id":decision_id,"canonical_entity_id":canonical,"field_path":field_path,"status":status,"reliability":reliability,"resolved_value":resolved_value,"reason_codes":sorted(set(reasons)),"rule_version":rule_version,"decided_at":decided_at,"supersedes_decision_id":supersedes})
        seen_observations=set()
        for relation,records in (("selected",selected),("alternative",field.get("alternatives") or [])):
            for position,observation in enumerate(records,start=1):
                if not isinstance(observation,dict): raise ValueError("observation de décision invalide")
                observation_id=_required_text(observation.get("observation_id"),"decision observation_id")
                if observation_id in seen_observations: raise ValueError("observation liée plusieurs fois à la même décision")
                seen_observations.add(observation_id); links.append({"decision_id":decision_id,"observation_id":observation_id,"relation":relation,"position":position})
    return {"decisions":decisions,"decision_observations":links,"skipped":skipped}


_UFCALENDAR_IDENTITY_NAMESPACE = uuid.UUID("5d4b8c2e-6b67-5b3e-9f2d-3e6e2dcb2f41")
_IDENTITY_ENTITY_TYPES = {"organization", "event", "card", "fight", "fighter"}
# Pilot perimeter, enforced here and not only by the upstream adapter filter.
_IDENTITY_ALLOWED_SCOPES = frozenset(org.casefold() for org in ORGANIZATIONS)
_IDENTITY_OUT_OF_PILOT_SCOPES = frozenset({"bkfc", "rizin"})


def _identity_scope_rejection(scope):
    """Return the skip reason for a normalized organization scope, or None."""
    if scope is None:
        return "ORGANIZATION_SCOPE_MISSING"
    if scope in _IDENTITY_ALLOWED_SCOPES:
        return None
    if scope in _IDENTITY_OUT_OF_PILOT_SCOPES:
        return "ORGANIZATION_SCOPE_OUT_OF_PILOT"
    return "ORGANIZATION_SCOPE_UNKNOWN"


def build_identity_records(
    observations,
    *,
    decided_at,
    request_id,
    existing_identity_rows=(),
    rule_version="ufcalendar-source-identity-candidates-v1",
):
    """Prepare source-scoped identity candidates; never verify local matches.

    A canonical UUID represents one UFCalendar entity key only:
    (source_id, entity_type, organization_scope, external_id). Candidate
    links deliberately use a non-verifying evidence kind and status, so the
    resolver cannot treat them as cross-source or local identity proof.

    Only the pilot organizations (UFC, PFL; case-insensitive) are accepted.
    A missing, out-of-pilot (BKFC, RIZIN) or unknown organization scope skips
    that observation with an explicit reason; other observations are unaffected.
    """
    decided_at = _required_rfc3339_timestamp(decided_at, "decided_at")
    namespace = uuid.UUID(_uuid_text(request_id, "request_id"))
    if not isinstance(observations, (list, tuple)):
        raise ValueError("observations doit être une liste")
    if not isinstance(rule_version, str) or not rule_version.strip():
        raise ValueError("rule_version doit être une chaîne non vide")

    existing_keys = set()
    for index, row in enumerate(existing_identity_rows or ()):
        if not isinstance(row, dict):
            raise ValueError("existing_identity_rows[%d] doit être un objet" % index)
        source = row.get("source_id")
        entity_type = row.get("entity_type")
        external_id = row.get("external_id")
        scope = row.get("organization_scope")
        if not all(isinstance(value, str) and value.strip()
                   for value in (source, entity_type, external_id)):
            continue
        if scope is not None and not isinstance(scope, str):
            raise ValueError("existing_identity_rows[%d].organization_scope invalide" % index)
        existing_keys.add((
            entity_type.strip(), source.strip().casefold(),
            scope.strip().casefold() if scope and scope.strip() else None,
            external_id.strip(),
        ))

    grouped = {}
    skipped = []
    for index, item in enumerate(observations):
        label = "observations[%d]" % index
        if not isinstance(item, dict):
            raise ValueError("%s doit être un objet" % label)
        if item.get("observation_kind", "field_value") != "field_value":
            skipped.append({
                "observation_id": item.get("observation_id"),
                "reason": "RELATION_REMAINS_SEPARATE_FROM_IDENTITY",
            })
            continue
        source_id = item.get("source_id")
        source_kind = item.get("source_kind")
        if source_id != SOURCE_ID or source_kind != SOURCE_KIND:
            skipped.append({
                "observation_id": item.get("observation_id"),
                "reason": "SOURCE_NOT_UFCALENDAR_SECONDARY",
            })
            continue
        entity_type = item.get("entity_type")
        if entity_type not in _IDENTITY_ENTITY_TYPES:
            skipped.append({
                "observation_id": item.get("observation_id"),
                "reason": "ENTITY_TYPE_UNSUPPORTED",
            })
            continue
        scope_value = item.get("organization_scope")
        if scope_value is not None and not isinstance(scope_value, str):
            raise ValueError("%s.organization_scope invalide" % label)
        scope = scope_value.strip().casefold() if scope_value and scope_value.strip() else None
        scope_reason = _identity_scope_rejection(scope)
        if scope_reason:
            skipped.append({
                "observation_id": item.get("observation_id"),
                "entity_type": entity_type,
                "organization_scope": scope,
                "reason": scope_reason,
            })
            continue
        external_value = item.get("external_id")
        if (
            isinstance(external_value, bool)
            or not isinstance(external_value, (str, int))
            or not str(external_value).strip()
        ):
            skipped.append({
                "observation_id": item.get("observation_id"),
                "reason": "STABLE_EXTERNAL_ID_MISSING",
            })
            continue
        external_id = str(external_value).strip()
        evidence = item.get("evidence")
        reference = evidence.get("reference") if isinstance(evidence, dict) else None
        if not isinstance(reference, str) or not reference.strip():
            skipped.append({
                "observation_id": item.get("observation_id"),
                "reason": "SOURCE_EVIDENCE_REFERENCE_MISSING",
            })
            continue
        observation_id = _required_text(item.get("observation_id"), label + ".observation_id")
        key = (entity_type, SOURCE_ID, scope, external_id)
        grouped.setdefault(key, []).append({
            "observation_id": observation_id,
            "reference": reference.strip(),
        })

    entities = []
    identity_links = []
    for key in sorted(grouped, key=lambda value: json.dumps(value, ensure_ascii=False)):
        entity_type, source_id, scope, external_id = key
        if key in existing_keys:
            skipped.append({
                "source_id": source_id,
                "entity_type": entity_type,
                "external_id": external_id,
                "organization_scope": scope,
                "reason": "IDENTITY_KEY_ALREADY_RECORDED",
            })
            continue
        records = sorted(grouped[key], key=lambda value: value["observation_id"])
        key_text = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
        canonical_id = str(uuid.uuid5(_UFCALENDAR_IDENTITY_NAMESPACE, key_text))
        decision_id = str(uuid.uuid5(namespace, "candidate|" + key_text))
        references = sorted({item["reference"] for item in records})
        evidence = {
            "kind": "source_record_observation",
            "reference": references[0],
            "references": references,
            "observation_ids": sorted({item["observation_id"] for item in records}),
            "source_id": source_id,
            "external_id": external_id,
            "organization_scope": scope,
        }
        entities.append({"id": canonical_id, "entity_type": entity_type})
        identity_links.append({
            "decision_id": decision_id,
            "source_id": source_id,
            "entity_type": entity_type,
            "external_id": external_id,
            "organization_scope": scope,
            "canonical_entity_id": canonical_id,
            "status": "candidate",
            "basis": "provider_stable_identifier_candidate",
            "evidence": evidence,
            "rule_version": rule_version.strip(),
            "decided_at": decided_at,
            "supersedes_decision_id": None,
        })

    return {
        "entities": entities,
        "identity_links": identity_links,
        "source_lineages": [],
        "skipped": sorted(skipped, key=lambda item: json.dumps(item, sort_keys=True, ensure_ascii=False)),
    }

def build_identity_rpc_batch(candidate_records, *, request_id):
    """Map candidate diagnostics to the exact record_identity_batch_v1 payload.

    The skipped rows are diagnostics only and must never be sent to the RPC.
    The caller must retain this exact payload and request_id for safe retries.
    """
    request_id = _uuid_text(request_id, "request_id")
    expected = {"entities", "identity_links", "source_lineages", "skipped"}
    if not isinstance(candidate_records, dict) or set(candidate_records) != expected:
        raise ValueError("candidate_records doit contenir exactement entities, identity_links, source_lineages et skipped")
    for key in ("entities", "identity_links", "source_lineages", "skipped"):
        if not isinstance(candidate_records.get(key), list):
            raise ValueError("%s doit être une liste" % key)
        if any(not isinstance(row, dict) for row in candidate_records[key]):
            raise ValueError("%s doit contenir uniquement des objets" % key)
    namespace = uuid.UUID(request_id)
    for index, row in enumerate(candidate_records["identity_links"]):
        if row.get("status") != "candidate":
            raise ValueError("Seuls les liens d'identité candidate peuvent être préparés par cet adaptateur")
        key = (
            row.get("entity_type"), row.get("source_id"),
            row.get("organization_scope"), row.get("external_id"),
        )
        if any(not isinstance(value, str) or not value.strip() for value in key):
            raise ValueError("identity_links[%d] ne contient pas une clé source valide" % index)
        if key[0] not in _IDENTITY_ENTITY_TYPES or key[1] != SOURCE_ID:
            raise ValueError("identity_links[%d] est hors du contrat UFCalendar" % index)
        if key[0] == "fighter":
            raise ValueError("Les identités de combattants restent bloquées tant que la portée des IDs UFCalendar n'est pas confirmée")
        if key[2] not in _IDENTITY_ALLOWED_SCOPES:
            raise ValueError("identity_links[%d].organization_scope est hors du pilote" % index)
        if row.get("basis") != "provider_stable_identifier_candidate":
            raise ValueError("identity_links[%d].basis inattendu" % index)
        evidence = row.get("evidence")
        if (
            not isinstance(evidence, dict)
            or evidence.get("kind") != "source_record_observation"
            or not isinstance(evidence.get("reference"), str)
            or not evidence["reference"].strip()
            or evidence.get("source_id") != key[1]
            or evidence.get("external_id") != key[3]
            or evidence.get("organization_scope") != key[2]
            or not isinstance(evidence.get("observation_ids"), list)
            or not evidence["observation_ids"]
            or any(not isinstance(value, str) or not value.strip() for value in evidence["observation_ids"])
            or not isinstance(evidence.get("references"), list)
            or not evidence["references"]
            or evidence["reference"] not in evidence["references"]
            or any(not isinstance(value, str) or not value.strip() for value in evidence["references"])
        ):
            raise ValueError("identity_links[%d].evidence invalide" % index)
        key_text = json.dumps(key, ensure_ascii=False, separators=(",", ":"))
        expected_decision_id = str(uuid.uuid5(namespace, "candidate|" + key_text))
        try:
            actual_decision_id = str(uuid.UUID(str(row.get("decision_id"))))
        except (TypeError, ValueError, AttributeError):
            raise ValueError("identity_links[%d].decision_id doit être un UUID valide" % index) from None
        if actual_decision_id != expected_decision_id:
            raise ValueError("request_id ne correspond pas aux identifiants de décision des candidats")
    return {
        "request_id": request_id,
        "entities": [dict(row) for row in candidate_records["entities"]],
        "identity_links": [dict(row) for row in candidate_records["identity_links"]],
        "source_lineages": [dict(row) for row in candidate_records["source_lineages"]],
    }

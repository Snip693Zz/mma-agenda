"""Strict, offline qualification of UFCalendar identity candidates.

Qualification requires an explicit, independently sourced comparison attestation.
This module does not read a database, create canonical entities, call an RPC, or
persist decisions. It only prepares immutable verified decision rows.
"""
import json
import re
import uuid
from datetime import datetime

SOURCE_ID = "ufcalendar_rest"
ALLOWED_SCOPES = frozenset({"ufc", "pfl"})
ALLOWED_ENTITY_TYPES = frozenset({"organization", "event", "card", "fight"})
ALLOWED_BASIS = frozenset({"stable_external_id_mapping"})
ALLOWED_PROOF_KIND = "direct_source_comparison"
NAMESPACE = uuid.UUID("c6e4a4b9-7d7a-5e1b-a2f4-4c8d31f7a901")
_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:\.\d{1,6})?(?:Z|[+-]\d{2}:\d{2})"
)


def _text(value, label):
    if not isinstance(value, str) or not value.strip() or value != value.strip():
        raise ValueError("%s doit être une chaîne non vide sans espaces superflus" % label)
    return value


def _uuid(value, label):
    try:
        return str(uuid.UUID(str(value)))
    except (TypeError, ValueError, AttributeError):
        raise ValueError("%s doit être un UUID valide" % label) from None


def _timestamp(value, label):
    value = _text(value, label)
    if not _TIMESTAMP.fullmatch(value):
        raise ValueError("%s doit être un horodatage RFC 3339 avec fuseau" % label)
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise ValueError("%s doit être un horodatage RFC 3339 valide" % label) from None
    if parsed.utcoffset() is None:
        raise ValueError("%s doit inclure un fuseau horaire" % label)
    return value, parsed


def qualify_identity_candidates(
    candidates,
    corroborations,
    *,
    canonical_entities=(),
    verified_official_links=(),
    source_lineages=(),
    official_source_ids=(),
    request_id,
    decided_at,
    rule_version="ufcalendar-verified-identity-qualification-v1",
):
    """Prepare verified supersession rows only for explicitly corroborated candidates.

    A corroboration must document an independent source comparison, the external
    identifier on that source, the already-existing canonical UUID and the
    candidate decision being superseded. No name, bout order, event title, or
    provider-local UUID is accepted as identity proof.

    The canonical entity must already exist in the canonical registry. This
    function deliberately emits no canonical_entities rows and performs no I/O.
    """
    if not isinstance(candidates, (list, tuple)):
        raise ValueError("candidates doit être une liste")
    if not isinstance(corroborations, (list, tuple)):
        raise ValueError("corroborations doit être une liste")
    if not isinstance(canonical_entities, (list, tuple)):
        raise ValueError("canonical_entities doit être une liste")
    if not isinstance(verified_official_links, (list, tuple)):
        raise ValueError("verified_official_links doit être une liste")
    if not isinstance(source_lineages, (list, tuple)):
        raise ValueError("source_lineages doit être une liste")
    if not isinstance(official_source_ids, (list, tuple, set, frozenset)):
        raise ValueError("official_source_ids doit être une liste ou un ensemble")
    official_ids = {_text(value, "official_source_id").casefold() for value in official_source_ids}
    canonical_by_id = {}
    for index, row in enumerate(canonical_entities):
        if not isinstance(row, dict):
            raise ValueError("canonical_entities[%d] doit être un objet" % index)
        canonical_id = _uuid(row.get("id"), "canonical_entities[%d].id" % index)
        entity_type = _text(row.get("entity_type"), "canonical_entities[%d].entity_type" % index)
        if canonical_id in canonical_by_id and canonical_by_id[canonical_id] != entity_type:
            raise ValueError("canonical entity UUID associé à plusieurs types")
        canonical_by_id[canonical_id] = entity_type

    official_identity_index = {}
    ambiguous_official_keys = set()
    for index, row in enumerate(verified_official_links):
        if not isinstance(row, dict):
            raise ValueError("verified_official_links[%d] doit être un objet" % index)
        if row.get("status") != "verified":
            continue
        source_id = row.get("source_id")
        if not isinstance(source_id, str) or source_id.strip().casefold() not in official_ids:
            continue
        entity_type = row.get("entity_type")
        external_id = row.get("external_id")
        scope = row.get("organization_scope")
        evidence = row.get("evidence")
        if entity_type not in ALLOWED_ENTITY_TYPES or not isinstance(external_id, (str, int)) or isinstance(external_id, bool) or not str(external_id).strip():
            continue
        if scope is not None and not isinstance(scope, str):
            continue
        if row.get("basis") not in {"stable_external_id_mapping", "verified_provider_relation"}:
            continue
        if not isinstance(evidence, dict) or evidence.get("kind") not in {"provider_attribution", "direct_source_comparison"}:
            continue
        if not isinstance(evidence.get("reference"), str) or not evidence["reference"].strip():
            continue
        canonical_id = _uuid(row.get("canonical_entity_id"), "verified_official_links[%d].canonical_entity_id" % index)
        official_key = (
            source_id.strip().casefold(), entity_type,
            scope.strip().casefold() if isinstance(scope, str) and scope.strip() else None,
            str(external_id).strip(),
        )
        previous = official_identity_index.get(official_key)
        if previous is not None and previous != canonical_id:
            ambiguous_official_keys.add(official_key)
            official_identity_index.pop(official_key, None)
        elif official_key not in ambiguous_official_keys:
            official_identity_index[official_key] = {
                "canonical_entity_id": canonical_id,
                "decision_id": row.get("decision_id"),
            }

    independent_lineages = set()
    for index, row in enumerate(source_lineages):
        if not isinstance(row, dict):
            raise ValueError("source_lineages[%d] doit être un objet" % index)
        if row.get("relationship") != "independent":
            continue
        source_a = row.get("source_a_id")
        source_b = row.get("source_b_id")
        evidence = row.get("evidence")
        if not all(isinstance(value, str) and value.strip() for value in (source_a, source_b)):
            continue
        if source_a.strip().casefold() == source_b.strip().casefold():
            continue
        if not isinstance(row.get("field_path"), str) or not row["field_path"].strip():
            continue
        if not isinstance(row.get("basis"), str) or not row["basis"].strip():
            continue
        if not isinstance(evidence, dict) or evidence.get("kind") not in {"provider_attribution", "direct_source_comparison"}:
            continue
        if not isinstance(evidence.get("reference"), str) or not evidence["reference"].strip():
            continue
        independent_lineages.add((
            tuple(sorted((source_a.strip().casefold(), source_b.strip().casefold()))),
            row["field_path"].strip().casefold(),
        ))
    request_id = _uuid(request_id, "request_id")
    decided_at, decided_dt = _timestamp(decided_at, "decided_at")
    rule_version = _text(rule_version, "rule_version")
    namespace = uuid.UUID(request_id)

    candidate_by_id = {}
    candidate_keys = {}
    rejected_candidates = {}
    skipped = []
    for index, row in enumerate(candidates):
        label = "candidates[%d]" % index
        if not isinstance(row, dict):
            raise ValueError("%s doit être un objet" % label)
        decision_id = _uuid(row.get("decision_id"), label + ".decision_id")
        if decision_id in candidate_by_id:
            raise ValueError("decision_id candidat dupliqué")
        source_id = row.get("source_id")
        entity_type = row.get("entity_type")
        external_id = row.get("external_id")
        scope = row.get("organization_scope")
        canonical_candidate = _uuid(row.get("canonical_entity_id"), label + ".canonical_entity_id")
        evidence = row.get("evidence")
        try:
            if source_id != SOURCE_ID:
                raise ValueError("SOURCE_NOT_UFCALENDAR")
            if row.get("status") != "candidate":
                raise ValueError("IDENTITY_NOT_CANDIDATE")
            if entity_type not in ALLOWED_ENTITY_TYPES:
                raise ValueError("ENTITY_TYPE_NOT_ELIGIBLE")
            if not isinstance(scope, str) or scope.strip().casefold() not in ALLOWED_SCOPES:
                raise ValueError("ORGANIZATION_SCOPE_NOT_ELIGIBLE")
            external_id = _text(str(external_id) if isinstance(external_id, int) and not isinstance(external_id, bool) else external_id, "external_id")
            if row.get("basis") != "provider_stable_identifier_candidate":
                raise ValueError("CANDIDATE_BASIS_INVALID")
            if not isinstance(evidence, dict) or evidence.get("kind") != "source_record_observation":
                raise ValueError("CANDIDATE_EVIDENCE_INVALID")
            candidate_reference = _text(evidence.get("reference"), "candidate.evidence.reference")
            observation_ids = evidence.get("observation_ids")
            if not isinstance(observation_ids, list) or not observation_ids or any(
                not isinstance(item, str) or not item.strip() for item in observation_ids
            ):
                raise ValueError("CANDIDATE_OBSERVATION_EVIDENCE_MISSING")
            candidate_decided_at, candidate_dt = _timestamp(row.get("decided_at"), label + ".decided_at")
            if candidate_dt >= decided_dt:
                raise ValueError("VERIFICATION_NOT_LATER_THAN_CANDIDATE")
            key = (entity_type, source_id, scope.strip().casefold(), external_id)
            candidate_by_id[decision_id] = {
                "decision_id": decision_id,
                "source_id": source_id,
                "entity_type": entity_type,
                "external_id": external_id,
                "organization_scope": scope.strip().casefold(),
                "canonical_entity_id": canonical_candidate,
                "candidate_reference": candidate_reference,
                "candidate_observation_ids": sorted(set(observation_ids)),
                "candidate_decided_at": candidate_decided_at,
            }
            candidate_keys[decision_id] = key
        except ValueError as error:
            rejected_candidates[decision_id] = str(error)
            skipped.append({"candidate_decision_id": decision_id, "reason": str(error)})

    proof_counts = {}
    for proof in corroborations:
        if isinstance(proof, dict):
            try:
                proof_id = _uuid(proof.get("candidate_decision_id"), "candidate_decision_id")
            except ValueError:
                continue
            proof_counts[proof_id] = proof_counts.get(proof_id, 0) + 1

    verified = []
    seen_keys = {}
    for index, proof in enumerate(corroborations):
        label = "corroborations[%d]" % index
        if not isinstance(proof, dict):
            raise ValueError("%s doit être un objet" % label)
        candidate_id = _uuid(proof.get("candidate_decision_id"), label + ".candidate_decision_id")
        candidate = candidate_by_id.get(candidate_id)
        if candidate is None:
            skipped.append({"candidate_decision_id": candidate_id, "reason": rejected_candidates.get(candidate_id, "CANDIDATE_NOT_ELIGIBLE_OR_UNKNOWN")})
            continue
        if proof_counts.get(candidate_id, 0) != 1:
            skipped.append({"candidate_decision_id": candidate_id, "reason": "MULTIPLE_CORROBORATIONS_FOR_CANDIDATE"})
            continue
        try:
            basis = proof.get("basis")
            if basis not in ALLOWED_BASIS:
                raise ValueError("VERIFICATION_BASIS_NOT_ALLOWED")
            canonical_entity_id = _uuid(proof.get("canonical_entity_id"), label + ".canonical_entity_id")
            canonical_entity_type = proof.get("canonical_entity_type")
            registered_type = canonical_by_id.get(canonical_entity_id)
            if registered_type is None:
                raise ValueError("CANONICAL_ENTITY_NOT_FOUND_IN_REGISTRY")
            if canonical_entity_id == candidate["canonical_entity_id"]:
                raise ValueError("TARGET_CANONICAL_ENTITY_NOT_DISTINCT_FROM_SOURCE_CANDIDATE")
            if canonical_entity_type != candidate["entity_type"] or registered_type != candidate["entity_type"]:
                raise ValueError("CANONICAL_ENTITY_TYPE_MISMATCH")
            matched_source_id = _text(proof.get("matched_source_id"), label + ".matched_source_id").casefold()
            if matched_source_id == SOURCE_ID:
                raise ValueError("CORROBORATING_SOURCE_MUST_BE_INDEPENDENT")
            if matched_source_id not in official_ids:
                raise ValueError("CORROBORATING_SOURCE_MUST_BE_OFFICIAL")
            matched_external_id = _text(str(proof.get("matched_external_id")) if isinstance(proof.get("matched_external_id"), int) and not isinstance(proof.get("matched_external_id"), bool) else proof.get("matched_external_id"), label + ".matched_external_id")
            matched_scope = proof.get("matched_organization_scope")
            if matched_scope is not None and not isinstance(matched_scope, str):
                raise ValueError("MATCHED_ORGANIZATION_SCOPE_INVALID")
            matched_scope = matched_scope.strip().casefold() if isinstance(matched_scope, str) and matched_scope.strip() else None
            official_key = (matched_source_id, candidate["entity_type"], matched_scope, matched_external_id)
            official_identity = official_identity_index.get(official_key)
            if official_identity is None or official_key in ambiguous_official_keys:
                raise ValueError("OFFICIAL_IDENTITY_NOT_VERIFIED_OR_AMBIGUOUS")
            if official_identity["canonical_entity_id"] != canonical_entity_id:
                raise ValueError("OFFICIAL_IDENTITY_CANONICAL_TARGET_MISMATCH")
            identity_field_path = "%s.identity" % candidate["entity_type"]
            lineage_key = (
                tuple(sorted((SOURCE_ID, matched_source_id))),
                identity_field_path,
            )
            if lineage_key not in independent_lineages:
                raise ValueError("SOURCE_INDEPENDENCE_NOT_ESTABLISHED")
            evidence = proof.get("evidence")
            if not isinstance(evidence, dict) or evidence.get("kind") != ALLOWED_PROOF_KIND:
                raise ValueError("INDEPENDENT_COMPARISON_PROOF_REQUIRED")
            reference = _text(evidence.get("reference"), label + ".evidence.reference")
            observed_at, observed_dt = _timestamp(evidence.get("observed_at"), label + ".evidence.observed_at")
            if observed_dt > decided_dt:
                raise ValueError("PROOF_TIMESTAMP_AFTER_DECISION")
            if proof.get("candidate_external_id") != candidate["external_id"]:
                raise ValueError("CANDIDATE_EXTERNAL_ID_MISMATCH")
            if proof.get("candidate_organization_scope") != candidate["organization_scope"]:
                raise ValueError("CANDIDATE_ORGANIZATION_SCOPE_MISMATCH")
            key = candidate_keys[candidate_id]
            previous = seen_keys.get(key)
            if previous is not None and previous != canonical_entity_id:
                raise ValueError("CONFLICTING_CANONICAL_TARGETS")
            seen_keys[key] = canonical_entity_id
            verified_evidence = {
                "kind": ALLOWED_PROOF_KIND,
                "reference": reference,
                "observed_at": observed_at,
                "matched_source_id": matched_source_id,
                "matched_external_id": matched_external_id,
                "matched_organization_scope": matched_scope,
                "matched_identity_decision_id": official_identity.get("decision_id"),
                "source_relationship": "independent",
                "source_relationship_field_path": identity_field_path,
                "candidate_decision_id": candidate_id,
                "candidate_reference": candidate["candidate_reference"],
                "candidate_observation_ids": candidate["candidate_observation_ids"],
            }
            decision_id = str(uuid.uuid5(
                namespace,
                "verified|%s|%s" % (candidate_id, canonical_entity_id),
            ))
            verified.append({
                "decision_id": decision_id,
                "source_id": candidate["source_id"],
                "entity_type": candidate["entity_type"],
                "external_id": candidate["external_id"],
                "organization_scope": candidate["organization_scope"],
                "canonical_entity_id": canonical_entity_id,
                "status": "verified",
                "basis": basis,
                "evidence": verified_evidence,
                "rule_version": rule_version,
                "redirect_target_source_id": None,
                "redirect_target_external_id": None,
                "redirect_target_organization_scope": None,
                "decided_at": decided_at,
                "supersedes_decision_id": candidate_id,
            })
        except ValueError as error:
            skipped.append({"candidate_decision_id": candidate_id, "reason": str(error)})

    return {
        "identity_links": sorted(verified, key=lambda row: (
            row["source_id"], row["entity_type"], row["organization_scope"],
            row["external_id"], row["decision_id"],
        )),
        "skipped": sorted(skipped, key=lambda row: json.dumps(row, sort_keys=True, ensure_ascii=False)),
    }

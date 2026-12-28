"""Read-only client for the candidate source-registry RPC.

This module deliberately exposes no generic RPC or write method. It does not
connect to Supabase at import time and never logs credentials or server errors.
"""
import json
import os
import uuid
from urllib.parse import urlsplit

RPC_NAME = "read_resolver_context_v1"
MAX_PAGE_SIZE = 500
DEFAULT_PAGE_SIZE = 100
DEFAULT_MAX_PAGES = 100


class RegistryReadError(RuntimeError):
    """The registry context could not be read or failed its contract checks."""


def _canonical_json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _required_rows(payload, key):
    rows = payload.get(key)
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise RegistryReadError("Réponse RPC invalide : liste %s attendue." % key)
    return rows


def _deduplicate_rows(target, rows, key_fields, label, *, nullable_fields=()):
    indexed = target["_indexes"].setdefault(label, {})
    for row in rows:
        try:
            key = tuple(row[field] for field in key_fields)
        except KeyError:
            raise RegistryReadError("Réponse RPC invalide : identifiant %s absent." % label) from None
        if any(value == "" or (value is None and field not in nullable_fields)
               for field, value in zip(key_fields, key)):
            raise RegistryReadError("Réponse RPC invalide : identifiant %s vide." % label)
        fingerprint = _canonical_json(row)
        previous = indexed.get(key)
        if previous is not None and previous != fingerprint:
            raise RegistryReadError("Contexte incohérent : versions contradictoires pour %s." % label)
        if previous is None:
            indexed[key] = fingerprint
            target[label].append(row)


class SupabaseRegistryReader:
    """Read the registry context for one collection, following every page."""

    def __init__(self, client):
        if client is None or not callable(getattr(client, "rpc", None)):
            raise ValueError("Un client Supabase compatible est obligatoire.")
        self._client = client

    def _read_page(self, collection_id, page_size, offset):
        try:
            response = self._client.rpc(
                RPC_NAME,
                {"p_filter": {"collection_id": collection_id, "limit": page_size, "offset": offset}},
            ).execute()
        except Exception:
            # Supabase/client exceptions can contain request metadata. Do not
            # propagate them because they may include sensitive information.
            raise RegistryReadError("Échec de lecture du registre Supabase.") from None
        payload = getattr(response, "data", None)
        if not isinstance(payload, dict):
            raise RegistryReadError("Réponse RPC invalide : objet JSON attendu.")
        required = {
            "collection", "observations", "identity_links", "source_lineages",
            "resolution_decisions", "resolution_decision_observations", "pagination",
        }
        if not required.issubset(payload):
            raise RegistryReadError("Réponse RPC incomplète.")
        if not isinstance(payload["collection"], dict) or not isinstance(payload["pagination"], dict):
            raise RegistryReadError("Réponse RPC invalide : collecte ou pagination.")
        for key in required - {"collection", "pagination"}:
            _required_rows(payload, key)
        return payload

    def read_resolver_context(self, collection_id, *, page_size=DEFAULT_PAGE_SIZE, max_pages=DEFAULT_MAX_PAGES):
        try:
            collection_id = str(uuid.UUID(str(collection_id)))
        except (TypeError, ValueError, AttributeError):
            raise ValueError("collection_id doit être un UUID valide.") from None
        if type(page_size) is not int or not 1 <= page_size <= MAX_PAGE_SIZE:
            raise ValueError("page_size doit être compris entre 1 et %d." % MAX_PAGE_SIZE)
        if type(max_pages) is not int or not 1 <= max_pages <= DEFAULT_MAX_PAGES:
            raise ValueError("max_pages doit être compris entre 1 et %d." % DEFAULT_MAX_PAGES)

        result = {
            "collection": None,
            "observations": [],
            "identity_links": [],
            "source_lineages": [],
            "resolution_decisions": [],
            "resolution_decision_observations": [],
            "pagination": {"page_size": page_size, "pages_read": 0, "has_more": False},
            "_indexes": {},
        }
        offset = 0
        for _ in range(max_pages):
            payload = self._read_page(collection_id, page_size, offset)
            collection = payload["collection"]
            try:
                returned_id = str(uuid.UUID(str(collection.get("collection_id"))))
            except (TypeError, ValueError, AttributeError):
                raise RegistryReadError("La RPC a retourné une collecte sans UUID valide.") from None
            if returned_id != collection_id:
                raise RegistryReadError("La RPC a retourné une autre collecte.")
            if result["collection"] is None:
                result["collection"] = collection
            elif _canonical_json(result["collection"]) != _canonical_json(collection):
                raise RegistryReadError("La collecte a changé pendant la pagination.")

            page = payload["pagination"]
            if page.get("limit") != page_size or page.get("offset") != offset or type(page.get("has_more")) is not bool:
                raise RegistryReadError("Métadonnées de pagination incohérentes.")
            has_more = page["has_more"]
            next_offset = page.get("next_offset")
            if has_more:
                if type(next_offset) is not int or next_offset != offset + page_size:
                    raise RegistryReadError("Curseur de pagination invalide.")
            elif next_offset is not None:
                raise RegistryReadError("La dernière page ne doit pas annoncer de page suivante.")

            # Current views are read independently on each RPC page. Reject
            # conflicting versions for the same logical key rather than
            # returning an aggregate that silently mixes current states.
            _deduplicate_rows(result, payload["observations"], ("observation_id",), "observations")
            _deduplicate_rows(
                result, payload["identity_links"],
                ("source_id", "entity_type", "external_id", "organization_scope"),
                "identity_links", nullable_fields=("organization_scope",),
            )
            _deduplicate_rows(
                result, payload["source_lineages"],
                ("source_a_id", "source_b_id", "field_path"),
                "source_lineages", nullable_fields=("field_path",),
            )
            _deduplicate_rows(
                result, payload["resolution_decisions"],
                ("canonical_entity_id", "field_path"), "resolution_decisions",
            )
            # This is the SQL primary key. relation and position are payload,
            # so differing values for the same pair must be treated as conflict.
            _deduplicate_rows(
                result, payload["resolution_decision_observations"],
                ("decision_id", "observation_id"), "resolution_decision_observations",
            )

            result["pagination"]["pages_read"] += 1
            if not has_more:
                del result["_indexes"]
                return result
            offset = next_offset

        raise RegistryReadError("Nombre maximal de pages atteint ; contexte incomplet refusé.")


def reader_from_env(env=None, *, client_factory=None):
    """Create the reader only for an explicitly allowlisted project.

    Hosted Supabase URLs require a second explicit opt-in. This makes local or
    disposable projects the default and prevents accidental production calls
    from a generic SUPABASE_URL setting alone.
    """
    env = os.environ if env is None else env
    url = (env.get("SUPABASE_URL") or "").strip().rstrip("/")
    key = env.get("SUPABASE_SERVICE_ROLE_KEY")
    allowed_urls = {
        item.strip().rstrip("/")
        for item in (env.get("SUPABASE_ALLOWED_URLS") or "").split(",")
        if item.strip()
    }
    if not url or not key or not allowed_urls or url not in allowed_urls:
        raise RegistryReadError("Configuration Supabase absente ou URL non autorisée.")
    try:
        parsed = urlsplit(url)
        if (parsed.scheme not in {"https", "http"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.path not in {"", "/"}
                or parsed.query or parsed.fragment):
            raise ValueError
    except ValueError:
        raise RegistryReadError("URL Supabase invalide.") from None
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise RegistryReadError("HTTP est réservé aux hôtes locaux.")
    if parsed.hostname.endswith(".supabase.co") and env.get("SUPABASE_ALLOW_HOSTED_PROJECT") != "true":
        raise RegistryReadError("Connexion à un projet Supabase hébergé explicitement désactivée.")
    if client_factory is None:
        try:
            from supabase import create_client
        except ImportError:
            raise RegistryReadError("Le paquet Python supabase est requis pour cette connexion.") from None
        client_factory = create_client
    try:
        client = client_factory(url, key)
    except Exception:
        raise RegistryReadError("Impossible d'initialiser le client Supabase.") from None
    return SupabaseRegistryReader(client)

"""Supabase registry reader backed by a server-materialized immutable snapshot.

The client creates one short-lived snapshot, then reads every page from that
snapshot. Snapshot creation writes only temporary private snapshot storage; it
never writes observations, identities, lineages, decisions, or publication data.
"""
import json
import os
import re
import uuid
from types import SimpleNamespace
from urllib.parse import urlsplit


SNAPSHOT_CREATE_RPC = "create_resolver_context_snapshot_v1"
SNAPSHOT_READ_RPC = "read_resolver_context_snapshot_v1"
MAX_PAGE_SIZE = 500
DEFAULT_PAGE_SIZE = 100
DEFAULT_MAX_PAGES = 100


class RegistryReadError(RuntimeError):
    """The registry context could not be read or failed its contract checks."""


class _HttpxRpcCall:
    def __init__(self, client, function_name, params):
        self._client = client
        self._function_name = function_name
        self._params = params

    def execute(self):
        response = self._client.post("rpc/" + self._function_name, json=self._params)
        response.raise_for_status()
        return SimpleNamespace(data=response.json())


class _HttpxPostgrestRpcClient:
    """Small explicit PostgREST RPC client with fixed API-key and bearer headers."""

    def __init__(self, rest_url, service_role_key):
        try:
            import httpx
        except ImportError:
            raise RegistryReadError("Le paquet Python httpx est requis pour le lecteur REST.") from None
        self._client = httpx.Client(
            base_url=rest_url.rstrip("/") + "/",
            headers={
                "apikey": service_role_key,
                "Authorization": "Bearer " + service_role_key,
                "Content-Type": "application/json",
            },
            timeout=30.0,
            follow_redirects=False,
        )

    def rpc(self, function_name, params):
        if not isinstance(function_name, str) or not re.fullmatch(r"[a-z][a-z0-9_]*", function_name):
            raise ValueError("Nom de RPC invalide.")
        return _HttpxRpcCall(self._client, function_name, params)

    def close(self):
        self._client.close()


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
    """Read all pages from one server-side immutable registry snapshot."""

    def __init__(self, client, *, rpc_client=None):
        if client is None:
            raise ValueError("Un client Supabase compatible est obligatoire.")
        candidate = rpc_client if rpc_client is not None else getattr(client, "postgrest", None)
        if candidate is None or not callable(getattr(candidate, "rpc", None)):
            candidate = client
        if not callable(getattr(candidate, "rpc", None)):
            raise ValueError("Un client Supabase compatible est obligatoire.")
        self._client = client
        self._rpc_client = candidate

    def close(self):
        """Close the underlying HTTP transport when the reader owns one."""
        close = getattr(self._rpc_client, "close", None)
        if callable(close):
            close()

    def _execute_rpc(self, name, params):
        try:
            response = self._rpc_client.rpc(name, params).execute()
        except Exception:
            # Client exceptions can contain request metadata. Never propagate
            # them because they may include sensitive information.
            raise RegistryReadError("Échec de lecture du registre Supabase.") from None
        payload = getattr(response, "data", None)
        if not isinstance(payload, dict):
            raise RegistryReadError("Réponse RPC invalide : objet JSON attendu.")
        return payload

    def _create_snapshot(self, collection_id):
        payload = self._execute_rpc(
            SNAPSHOT_CREATE_RPC,
            {"p_filter": {"collection_id": collection_id}},
        )
        try:
            snapshot_id = str(uuid.UUID(str(payload.get("snapshot_id"))))
            returned_collection_id = str(uuid.UUID(str(payload.get("collection_id"))))
        except (TypeError, ValueError, AttributeError):
            raise RegistryReadError("La RPC a retourné un identifiant de snapshot invalide.") from None
        total = payload.get("total_observations")
        if (returned_collection_id != collection_id or type(total) is not int
                or total < 0 or payload.get("snapshot_version") != 1):
            raise RegistryReadError("Métadonnées de création du snapshot incohérentes.")
        if not isinstance(payload.get("created_at"), str) or not isinstance(payload.get("expires_at"), str):
            raise RegistryReadError("Dates du snapshot absentes ou invalides.")
        return {
            "snapshot_id": snapshot_id,
            "created_at": payload["created_at"],
            "expires_at": payload["expires_at"],
            "total_observations": total,
        }

    def _read_page(self, snapshot_id, collection_id, page_size, offset):
        payload = self._execute_rpc(
            SNAPSHOT_READ_RPC,
            {"p_filter": {
                "snapshot_id": snapshot_id,
                "collection_id": collection_id,
                "limit": page_size,
                "offset": offset,
            }},
        )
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

        snapshot = self._create_snapshot(collection_id)
        snapshot_id = snapshot["snapshot_id"]
        total_observations = snapshot["total_observations"]
        result = {
            "collection": None,
            "observations": [],
            "identity_links": [],
            "source_lineages": [],
            "resolution_decisions": [],
            "resolution_decision_observations": [],
            "pagination": {
                "snapshot_id": snapshot_id,
                "created_at": snapshot["created_at"],
                "expires_at": snapshot["expires_at"],
                "page_size": page_size,
                "pages_read": 0,
                "total_observations": total_observations,
                "has_more": False,
            },
            "_indexes": {},
        }
        offset = 0
        for page_number in range(max_pages):
            payload = self._read_page(snapshot_id, collection_id, page_size, offset)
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
            if page.get("snapshot_id") != snapshot_id:
                raise RegistryReadError("La RPC a changé de snapshot pendant la pagination.")
            if (page.get("limit") != page_size or page.get("offset") != offset
                    or page.get("total_observations") != total_observations
                    or type(page.get("has_more")) is not bool):
                raise RegistryReadError("Métadonnées de pagination incohérentes.")
            expected_context_flag = offset == 0
            if page.get("context_included") is not expected_context_flag:
                raise RegistryReadError("Le contexte complet doit être fourni uniquement sur la première page.")
            context_keys = (
                "identity_links", "source_lineages", "resolution_decisions",
                "resolution_decision_observations",
            )
            if not expected_context_flag and any(payload[key] for key in context_keys):
                raise RegistryReadError("Le contexte complet doit être fourni uniquement sur la première page.")
            has_more = page["has_more"]
            next_offset = page.get("next_offset")
            if has_more:
                if type(next_offset) is not int or next_offset != offset + page_size:
                    raise RegistryReadError("Curseur de pagination invalide.")
            elif next_offset is not None:
                raise RegistryReadError("La dernière page ne doit pas annoncer de page suivante.")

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
            _deduplicate_rows(
                result, payload["resolution_decision_observations"],
                ("decision_id", "observation_id"), "resolution_decision_observations",
            )

            result["pagination"]["pages_read"] += 1
            if not has_more:
                if len(result["observations"]) != total_observations:
                    raise RegistryReadError("Le nombre d'observations reçues ne correspond pas au snapshot.")
                del result["_indexes"]
                return result
            offset = next_offset

        raise RegistryReadError("Nombre maximal de pages atteint ; contexte incomplet refusé.")


def reader_from_env(env=None, *, client_factory=None):
    """Create the reader only for an explicitly allowlisted project.

    Hosted Supabase URLs require a second explicit opt-in. The reader creates
    temporary snapshots, so this client performs bounded private snapshot
    writes as well as reads; it never writes business registry records.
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
    rest_url = (env.get("SUPABASE_REST_URL") or "").strip().rstrip("/")
    if not rest_url:
        rest_url = url + "/rest/v1"
    try:
        rest = urlsplit(rest_url)
        if (rest.scheme != parsed.scheme or rest.hostname != parsed.hostname
                or rest.port != parsed.port or rest.username or rest.password
                or rest.query or rest.fragment or rest.path not in {"", "/", "/rest/v1"}):
            raise ValueError
        if parsed.hostname.endswith(".supabase.co") and rest.path.rstrip("/") != "/rest/v1":
            raise ValueError
    except ValueError:
        raise RegistryReadError("URL REST Supabase invalide ou hors de l'origine autorisée.") from None

    if client_factory is None:
        try:
            client = _HttpxPostgrestRpcClient(rest_url, key)
        except Exception:
            raise RegistryReadError("Impossible d'initialiser le client REST Supabase.") from None
        return SupabaseRegistryReader(client)

    try:
        client = client_factory(url, key)
        postgrest = getattr(client, "postgrest", None)
        if postgrest is not None:
            set_auth = getattr(postgrest, "set_auth", None)
            if not callable(set_auth):
                set_auth = getattr(postgrest, "auth", None)
            if callable(set_auth):
                set_auth(key)
    except Exception:
        raise RegistryReadError("Impossible d'initialiser le client Supabase.") from None
    return SupabaseRegistryReader(client, rpc_client=postgrest)

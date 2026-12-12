"""Contrat d'identité des noms de combattants PFL (identité conservatrice et clés de détection).

Ce module ne publie rien et n'accède à aucune base. Il définit trois niveaux distincts :

- ``conservative_name`` / ``conservative_pair`` : seule identité autorisée à établir
  qu'un combat observé est un combat déjà enregistré ;
- ``ascii_key`` : clé historique (``update_reconciliation.normalize_name``), réservée à la détection ;
- ``recall_keys_v1`` : famille déterministe de clés de détection élargie. Une égalité de
  clés signale seulement une ressemblance possible. Elle ne prouve jamais une identité et
  ne doit jamais autoriser un déplacement, une mise à jour ou une insertion.

Le même contrat est reproduit en SQL ; le corpus ``tests/fixtures/pfl_identity_vectors.json``
est la référence commune. Aucune comparaison locale ni distance d'édition n'est utilisée :
les tris sont effectués octet par octet (ASCII).
"""
from __future__ import annotations

import re
import unicodedata

RECALL_KEYS_VERSION = 'recall_keys_v1'

_COMMON_MAP = {
    'ß': 'ss', 'ẞ': 'ss',
    'ø': 'o', 'Ø': 'o',
    'ł': 'l', 'Ł': 'l',
    'æ': 'ae', 'Æ': 'ae',
    'œ': 'oe', 'Œ': 'oe',
    'đ': 'd', 'Đ': 'd', 'ð': 'd', 'Ð': 'd',
    'þ': 'th', 'Þ': 'th',
    'ı': 'i',
}
_APOSTROPHES = "'\u2019\u2018\u02bc\u201a\u201b"
_SEPARATORS = '\u201c\u201d\u201e\u00ab\u00bb\u2039\u203a\u2010\u2011\u2012\u2013\u2014\u2015\u2026\u00b7\u2022'
for _char in _APOSTROPHES:
    _COMMON_MAP[_char] = ''
for _char in _SEPARATORS:
    _COMMON_MAP[_char] = ' '
_GERMAN_MAP = {'ä': 'ae', 'Ä': 'ae', 'ö': 'oe', 'Ö': 'oe', 'ü': 'ue', 'Ü': 'ue'}
_COMBINING_FIRST, _COMBINING_LAST = 0x0300, 0x036F
_WHITESPACE_RE = re.compile(r'[ \t\n\r]+')
_NON_ALNUM_RE = re.compile(r'[^a-z0-9]+')


def _ascii_lower(text: str) -> str:
    return ''.join(char.lower() if 'A' <= char <= 'Z' else char for char in text)


def conservative_name(value: object) -> str:
    """Identité conservatrice : NFC, apostrophes et tirets typographiques unifiés, minuscules ASCII seulement.

    Les accents, la ponctuation, les lettres non ASCII et les espaces Unicode autres que
    espace, tabulation, LF et CR sont conservés.
    """
    if not isinstance(value, str):
        return ''
    text = unicodedata.normalize('NFC', value)
    for char in '\u2019\u2018\u02bc':
        text = text.replace(char, "'")
    for char in '\u2010\u2011\u2012\u2013\u2014':
        text = text.replace(char, '-')
    text = _ascii_lower(text)
    return _WHITESPACE_RE.sub(' ', text).strip(' ')


def conservative_pair(fighter_a: object, fighter_b: object) -> tuple[str, str]:
    first, second = conservative_name(fighter_a), conservative_name(fighter_b)
    if not first or not second:
        raise ValueError('Combat incomplet : deux noms sont requis')
    return tuple(sorted((first, second)))  # type: ignore[return-value]


def ascii_key(value: object) -> str:
    """Clé historique identique à ``update_reconciliation.normalize_name`` (détection uniquement)."""
    text = unicodedata.normalize('NFKD', str(value or '')).encode('ascii', 'ignore').decode()
    return re.sub(r'[^a-z0-9]+', ' ', text.casefold()).strip()


def _recall_tokens(name: str, german: bool) -> list[str] | None:
    text = unicodedata.normalize('NFC', name)
    mapping = dict(_COMMON_MAP)
    if german:
        mapping.update(_GERMAN_MAP)
    text = ''.join(mapping.get(char, char) for char in text)
    text = unicodedata.normalize('NFKD', text)
    text = ''.join(char for char in text if not _COMBINING_FIRST <= ord(char) <= _COMBINING_LAST)
    if any(ord(char) > 0x7F for char in text):
        return None
    text = _NON_ALNUM_RE.sub(' ', _ascii_lower(text))
    tokens = [token for token in text.split(' ') if token]
    return tokens or None


def recall_keys_v1(value: object) -> tuple[str, ...]:
    """Clés de détection d'un nom : tuple trié, vide si le nom est inutilisable.

    Pour chaque variante (de base, puis allemande ``ä ö ü`` -> ``ae oe ue``) on produit la forme
    ordonnée (jetons concaténés) et la forme triée (jetons triés octet par octet puis concaténés).
    Un caractère non ASCII subsistant après NFKD et suppression de U+0300 à U+036F rend le nom inutilisable.
    """
    if not isinstance(value, str):
        return ()
    keys: set[str] = set()
    for german in (False, True):
        tokens = _recall_tokens(value, german)
        if not tokens:
            return ()
        keys.add(''.join(tokens))
        keys.add(''.join(sorted(tokens)))
    return tuple(sorted(keys))


def names_linked(first: object, second: object) -> bool:
    """Vrai si deux noms ont au moins une clé de détection commune (jamais une preuve d'identité)."""
    return bool(set(recall_keys_v1(first)) & set(recall_keys_v1(second)))

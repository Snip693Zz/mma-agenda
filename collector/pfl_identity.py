"""Contrat d'identité des noms de combattants PFL (identité conservatrice et clés de détection).

Ce module ne publie rien et n'accède à aucune base. Il définit trois niveaux distincts :

- ``conservative_name`` / ``conservative_pair`` : seule identité autorisée à établir
  qu'un combat observé est un combat déjà enregistré ;
- ``ascii_key`` : clé historique (``update_reconciliation.normalize_name``), réservée à la détection ;
- ``recall_keys_v1`` : famille déterministe de clés de détection élargie. Une égalité de
  clés signale seulement une ressemblance possible. Elle ne prouve jamais une identité et
  ne doit jamais autoriser un déplacement, une mise à jour ou une insertion.
- ``n1_key`` / ``n2_key`` / ``classify_name_pair`` : niveaux de ressemblance (typographique N1,
  diacritiques N2 avec table limitée à ł ø đ ß æ œ). Ils classent une ressemblance ; ils ne prouvent
  jamais une identité. Un N2 sensible (marques vietnamiennes, i turcs, lettres islandaises, écritures
  mixtes, accents divergents des deux côtés) exige en plus une preuve officielle d'URL, qui relève
  de l'étape 2 : tant qu'elle n'est pas comparée, toute ressemblance reste une revue.

Le corpus ``tests/fixtures/pfl_identity_vectors.json`` est la référence commune.
La proposition SQL de publication des positions utilise encore la clé ASCII historique.
Aucune comparaison locale ni distance d'édition n'est utilisée.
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


N2_VERSION = 'n2_v1'
RESEMBLANCE_LEVELS = ('identical', 'n1', 'n2', 'n2_sensitive', 'detection', 'distinct')

# N2 : table limitée à six lettres (ł ø đ ß æ œ) ; ẞ est ramené à ß par la mise en minuscules.
_N2_SINGLE_LETTERS = str.maketrans({'\u0142': 'l', '\u00f8': 'o', '\u0111': 'd'})
_N2_EXPANSIONS = (('\u00df', 'ss'), ('\u1e9e', 'ss'), ('\u00e6', 'ae'), ('\u0153', 'oe'))
_TYPOGRAPHIC_APOSTROPHES = "\u2019\u2018\u02bc\u201b\u00b4`"
_TYPOGRAPHIC_DASHES = '\u2010\u2011\u2012\u2013\u2014\u2015\u2212'
_SPACES_RE = re.compile(r'\s+')
# Cyrillique : seul l'accent de stress U+0301 est neutralisé ; й, ё, ї (U+0306, U+0308) restent distincts.
_CYRILLIC_STRESS_RE = re.compile('([\u0400-\u052f])\u0301')
_MARKS_AFTER_NON_CYRILLIC_RE = re.compile('([^\u0400-\u052f\u0300-\u036f])[\u0300-\u036f]+')
_VIETNAMESE_MARKS = ('\u0309', '\u0323', '\u031b')  # crochet, point sous la lettre, cornet
_ICELANDIC_LETTERS = '\u00fe\u00f0\u00de\u00d0'  # þ ð Þ Ð
_N2_TABLE_LETTERS = '\u0142\u00f8\u0111\u00df\u00e6\u0153\u1e9e'  # ł ø đ ß æ œ ẞ
_TURKISH_LETTERS = '\u0131\u0130'  # ı İ
_LETTER_CATEGORIES = ('Lu', 'Ll', 'Lt', 'Lo')


def _typographic(text: str) -> str:
    for char in _TYPOGRAPHIC_APOSTROPHES:
        text = text.replace(char, "'")
    for char in _TYPOGRAPHIC_DASHES:
        text = text.replace(char, '-')
    return _SPACES_RE.sub(' ', text).strip(' ')


def n1_key(value: object) -> str:
    """Niveau N1 : différences typographiques seulement (NFC, casse, espaces, apostrophes, tirets, sigma final)."""
    if not isinstance(value, str):
        return ''
    text = _typographic(unicodedata.normalize('NFC', value))
    return text.lower().replace('\u03c2', '\u03c3')


def n2_key(value: object) -> str:
    """Niveau N2 : NFKD, signes diacritiques retirés, table limitée à ł ø đ ß æ œ, puis N1.

    Les marques combinantes sont retirées sauf après une lettre cyrillique, où seul U+0301 (stress)
    est neutralisé. Une clé N2 égale signale une ressemblance ; elle ne prouve jamais une identité.
    """
    if not isinstance(value, str):
        return ''
    text = unicodedata.normalize('NFKD', value)
    text = _CYRILLIC_STRESS_RE.sub(r'\1', text)
    text = _MARKS_AFTER_NON_CYRILLIC_RE.sub(r'\1', text)
    text = unicodedata.normalize('NFC', text).lower()
    for source, target in _N2_EXPANSIONS:
        text = text.replace(source, target)
    text = text.translate(_N2_SINGLE_LETTERS).replace('\u03c2', '\u03c3')
    return _typographic(text)


def name_has_usable_key(value: object) -> bool:
    """Faux pour un nom absent ou dont la clé N2 ne contient aucune lettre ni chiffre (clé vide refusée)."""
    return any(char.isalnum() for char in n2_key(value))


def _letter_scripts(value: str) -> set[str]:
    scripts = set()
    for char in unicodedata.normalize('NFKD', value):
        if unicodedata.category(char) in _LETTER_CATEGORIES:
            scripts.add(unicodedata.name(char, 'UNKNOWN').split(' ', 1)[0])
    return scripts


def has_non_latin_letters(value: object) -> bool:
    """Vrai si le nom contient une lettre d'une écriture autre que latine (grec, cyrillique, arabe, CJK, etc.)."""
    return isinstance(value, str) and bool(_letter_scripts(value) - {'LATIN'})


def n2_sensitive_reasons(value: object) -> tuple[str, ...]:
    """Motifs pour lesquels un nom perdrait une distinction linguistique importante au niveau N2."""
    if not isinstance(value, str):
        return ()
    composed = unicodedata.normalize('NFC', value)
    decomposed = unicodedata.normalize('NFD', value)
    reasons = []
    if any('\u1e00' <= char <= '\u1eff' for char in composed):
        reasons.append('latin_extended_additional')
    if any(mark in decomposed for mark in _VIETNAMESE_MARKS):
        reasons.append('vietnamese_marks')
    if re.search('[^\u0300-\u036f][\u0300-\u036f]{2,}', decomposed):
        reasons.append('stacked_marks')
    if any(char in composed for char in _TURKISH_LETTERS) or '\u0307' in decomposed:
        reasons.append('turkish_dotted_or_dotless_i')
    if any(char in composed for char in _ICELANDIC_LETTERS):
        reasons.append('icelandic_letters')
    if len(_letter_scripts(value)) > 1:
        reasons.append('mixed_scripts')
    return tuple(reasons)


def _is_plain(value: str) -> bool:
    """Nom sans signe diacritique ni lettre de la table N2 : sa forme N2 est le nom lui-même (casse près)."""
    decomposed = unicodedata.normalize('NFKD', value)
    if any(0x0300 <= ord(char) <= 0x036F for char in decomposed):
        return False
    return not any(char in _N2_TABLE_LETTERS for char in value.lower())


def _n2_pair_sensitive(first: str, second: str) -> bool:
    if n2_sensitive_reasons(first) or n2_sensitive_reasons(second):
        return True
    # Deux graphies accentuées différentes (Hà / Há) : aucune n'est la forme simple, donc ambiguïté.
    return not (_is_plain(first) or _is_plain(second))


def classify_name_pair(first: object, second: object) -> str:
    """Classe la ressemblance de deux noms (voir ``RESEMBLANCE_LEVELS``) ; jamais une preuve d'identité.

    ``identical`` est la seule classe qui établit une identité (égalité conservatrice).
    """
    if not isinstance(first, str) or not isinstance(second, str):
        return 'distinct'
    if conservative_name(first) and conservative_name(first) == conservative_name(second):
        return 'identical'
    if n1_key(first) and n1_key(first) == n1_key(second):
        return 'n1'
    if n2_key(first) and n2_key(first) == n2_key(second):
        return 'n2_sensitive' if _n2_pair_sensitive(first, second) else 'n2'
    key = ascii_key(first)
    if (key and key == ascii_key(second)) or names_linked(first, second):
        return 'detection'
    return 'distinct'


def names_possibly_same(first: object, second: object) -> bool:
    """Vrai si deux noms se ressemblent assez pour exiger une revue (détection seulement).

    Couvre l'égalité conservatrice, les niveaux N1 et N2, l'égalité de la clé historique ASCII et le lien
    entre clés de détection. Ce n'est jamais une preuve d'identité.
    """
    return classify_name_pair(first, second) != 'distinct'


def fighters_share_key(first: object, second: object) -> bool:
    """Vrai si les deux combattants d'un même combat produisent la même clé (jusqu'à N2) : combat refusé."""
    return classify_name_pair(first, second) in ('identical', 'n1', 'n2', 'n2_sensitive')


def fight_resemblance(first: dict, second: dict) -> str:
    """Niveau de ressemblance de deux combats, quel que soit l'ordre des combattants (le plus proche)."""
    rank = {level: index for index, level in enumerate(RESEMBLANCE_LEVELS)}
    a1, b1 = first.get('fighter_a'), first.get('fighter_b')
    a2, b2 = second.get('fighter_a'), second.get('fighter_b')
    straight = max(rank[classify_name_pair(a1, a2)], rank[classify_name_pair(b1, b2)])
    crossed = max(rank[classify_name_pair(a1, b2)], rank[classify_name_pair(b1, a2)])
    return RESEMBLANCE_LEVELS[min(straight, crossed)]


def fights_possibly_same(first: dict, second: dict) -> bool:
    """Vrai si deux combats pourraient être le même combat, quel que soit l'ordre des deux combattants.

    Détection uniquement : un résultat vrai sans égalité conservatrice impose une revue humaine
    et ne doit autoriser ni mise à jour, ni déplacement, ni insertion.
    """
    a1, b1 = first.get('fighter_a'), first.get('fighter_b')
    a2, b2 = second.get('fighter_a'), second.get('fighter_b')
    return ((names_possibly_same(a1, a2) and names_possibly_same(b1, b2))
            or (names_possibly_same(a1, b2) and names_possibly_same(b1, a2)))

"""Collecteur PFL de rapprochement des cartes.

Lit les fiches officielles PFL, extrait prudemment les combats affichés,
les compare à Supabase et produit un rapport. Aucune publication automatique
n'est déclenchée par ce module : les propositions restent à valider.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

try:
    from .source_validation import assess_source
    from .pfl_discovery import event_identity_key
except ImportError:
    from source_validation import assess_source
    from pfl_discovery import event_identity_key

try:
    from .pfl_card_structure import extract_structured_fights
except ImportError:
    from pfl_card_structure import extract_structured_fights

try:
    from .pfl_primary_identity import primary_identity_matches
    from .pfl_section_candidates import TextTree, extract_section_assignments
except ImportError:
    from pfl_primary_identity import primary_identity_matches
    from pfl_section_candidates import TextTree, extract_section_assignments

try:
    from .update_reconciliation import compare_event, summarize, pair_key, normalize_name
except ImportError:
    from update_reconciliation import compare_event, summarize, pair_key, normalize_name

try:
    from .pfl_identity import (conservative_name, conservative_pair, fight_resemblance, fighters_share_key,
                               fights_possibly_same, has_non_latin_letters, name_has_usable_key)
except ImportError:
    from pfl_identity import (conservative_name, conservative_pair, fight_resemblance, fighters_share_key,
                              fights_possibly_same, has_non_latin_letters, name_has_usable_key)
PFL_HOSTS = {'pflmma.com', 'www.pflmma.com'}
TAG_RE = re.compile(r'<[^>]+>')
NOISE = ('pfl record', 'career record', 'professional record', 'winner', 'method', 'round', 'time', 'faceoff', 'face-off')
DATE_RE = re.compile(r'\b(?:(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+)?(\d{1,2})\s+(janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+(\d{4})\b', re.IGNORECASE)
MONTHS = {'janvier': 1, 'février': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'août': 8, 'septembre': 9, 'octobre': 10, 'novembre': 11, 'décembre': 12}
EN_DATE_RE = re.compile(r'\b(MON|TUE|WED|THU|FRI|SAT|SUN)\s+([A-Z]{3})\s+(\d{1,2})(?:,?\s+(20\d{2}))?\b', re.IGNORECASE)
EN_MONTHS = {'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6, 'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12}

# Preuves de collecte produites par collector/pfl_browser_discovery.cjs.
# Les empreintes portent sur les chaînes HTML telles qu'elles sont stockées dans le rapport, c'est-à-dire
# après redact() côté Node.js : SHA-256 de l'encodage UTF-8, en hexadécimal minuscule.
HTML_FINGERPRINT_ALGORITHM = 'sha256_utf8_after_redact'
EVIDENCE_FIELDS = ('card_html_sha256', 'page_html_sha256', 'http_status', 'fetched_at')
SHA256_HEX_RE = re.compile(r'[0-9a-f]{64}')
# Équivalent exact de redact() de pfl_browser_discovery.cjs : /(['"])X-CSRF-TOKEN(['"])\s*:\s*(['"])[^'"]*/gi.
# \s de JavaScript est écrit explicitement et la casse n'est ignorée que pour l'ASCII, comme dans V8 sans le drapeau u.
_JS_WHITESPACE = '[\\t\\n\\x0b\\x0c\\r \\xa0\\u1680\\u2000-\\u200a\\u2028\\u2029\\u202f\\u205f\\u3000\\ufeff]'
CSRF_TOKEN_RE = re.compile(
    r"""(['"])X-CSRF-TOKEN(['"])""" + _JS_WHITESPACE + '*:' + _JS_WHITESPACE + r"""*(['"])[^'"]*""",
    re.IGNORECASE | re.ASCII,
)


def redact_csrf_tokens(value: str) -> str:
    """Reproduit la redaction Node.js ; sert à vérifier qu'un HTML stocké est déjà expurgé, jamais à le corriger."""
    return CSRF_TOKEN_RE.sub(r'\1X-CSRF-TOKEN\2\3[redacted]', value)


def html_sha256(value: str) -> str:
    """SHA-256 hexadécimal de l'encodage UTF-8 ; lève UnicodeEncodeError pour un caractère de substitution isolé."""
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def _evidence_invalid(reason: str, received: dict, algorithm_present: bool, algorithm: object,
                      computed: dict | None = None) -> dict:
    result = {'status': 'invalid', 'reason': reason, 'received': received}
    if algorithm_present:
        result['algorithm'] = algorithm
    if computed:
        result['computed'] = computed
    return result


def verify_discovery_evidence(item: dict, report: dict, card_html: str, page_html: str) -> dict:
    """Vérifie les preuves de collecte d'un candidat sans jamais les corriger ni les compléter.

    ``status`` vaut ``absent`` (rapport ancien sans aucune preuve), ``verified`` ou ``invalid``.
    Les valeurs reçues sont conservées telles quelles dans ``received`` ; les empreintes recalculées
    sont rapportées à part dans ``computed``. Seul ``verified`` peut servir de preuve ultérieure.
    """
    received = {field: item[field] for field in EVIDENCE_FIELDS if field in item}
    algorithm_present = 'html_fingerprint_algorithm' in report
    algorithm = report.get('html_fingerprint_algorithm')
    if not received and not algorithm_present:
        return {'status': 'absent', 'reason': 'evidence_absent'}

    def invalid(reason: str, computed: dict | None = None) -> dict:
        return _evidence_invalid(reason, received, algorithm_present, algorithm, computed)

    if not algorithm_present:
        return invalid('fingerprint_algorithm_missing')
    if not isinstance(algorithm, str) or algorithm != HTML_FINGERPRINT_ALGORITHM:
        return invalid('fingerprint_algorithm_unknown')
    missing = [field for field in EVIDENCE_FIELDS if field not in received]
    if missing:
        return invalid('evidence_incomplete')
    for field in ('card_html_sha256', 'page_html_sha256'):
        value = received[field]
        if not isinstance(value, str) or (value != '' and not SHA256_HEX_RE.fullmatch(value)):
            return invalid('fingerprint_malformed')
    status = received['http_status']
    if status is not None and (not isinstance(status, int) or isinstance(status, bool)):
        return invalid('http_status_malformed')
    if not isinstance(received['fetched_at'], str):
        return invalid('fetched_at_malformed')
    for name, field, html in (('card', 'card_html_sha256', card_html), ('page', 'page_html_sha256', page_html)):
        if not isinstance(html, str):
            return invalid(f'{name}_html_malformed')
    if 'card_html' not in item:
        return invalid('card_html_field_absent')
    if 'page_html' not in item:
        return invalid('page_html_field_absent')
    computed: dict = {}
    for name, field, html in (('card', 'card_html_sha256', card_html), ('page', 'page_html_sha256', page_html)):
        if html != '' and redact_csrf_tokens(html) != html:
            return invalid(f'{name}_html_not_redacted', computed)
        try:
            computed[field] = html_sha256(html) if html != '' else ''
        except UnicodeEncodeError:
            return invalid(f'{name}_html_not_utf8_encodable', computed)
        if html == '' and received[field] != '':
            return invalid(f'{name}_fingerprint_for_missing_html', computed)
        if html != '' and received[field] == '':
            return invalid(f'{name}_fingerprint_missing_for_html', computed)
        if received[field] != computed[field]:
            return invalid(f'{name}_fingerprint_mismatch', computed)
    if status is None or not 200 <= status <= 299:
        return invalid('http_status_not_successful', computed)
    fetched_at = received['fetched_at']
    try:
        parsed = dt.datetime.fromisoformat(fetched_at.replace('Z', '+00:00'))
    except ValueError:
        return invalid('fetched_at_invalid', computed)
    if parsed.tzinfo is None:
        return invalid('fetched_at_invalid', computed)
    result = {'status': 'verified', 'reason': '', 'algorithm': algorithm, 'received': received, 'computed': computed}
    return result


def clean_text(value: str) -> str:
    return re.sub(r'\s+', ' ', TAG_RE.sub(' ', value or '')).strip()


def extract_fights(html: str) -> list[dict]:
    """Extraction textuelle conservée pour les diagnostics ; non utilisée pour valider une carte."""
    if not isinstance(html, str):
        return []
    fights = []
    seen = set()
    for segment in re.split(r'<[^>]+>', html):
        text = clean_text(segment)
        if not text:
            continue
        match = re.search(r'^(.{2,80}?)\s+(?:vs\.?|VS)\s+(.{2,80})$', text, re.IGNORECASE)
        if not match:
            continue
        fighter_a = match.group(1).strip()
        fighter_b = match.group(2).strip()
        if not fighter_a or not fighter_b:
            continue
        lowered = (fighter_a + ' ' + fighter_b).lower()
        if any(word in lowered for word in NOISE):
            continue
        key = tuple(sorted((fighter_a.casefold(), fighter_b.casefold())))
        if key in seen:
            continue
        seen.add(key)
        fights.append({'fighter_a': fighter_a, 'fighter_b': fighter_b, 'card_position': 0, 'position': len(fights)})
    return fights


def extract_event_date(html: str, source_url: str = '') -> str | None:
    """Date complète visible dans la fiche ; aucune année n'est déduite du calendrier ou du slug."""
    if not isinstance(html, str):
        return None
    tree = TextTree(html)
    if tree.malformed or len(tree.stack) != 1:
        return None
    excluded = {'header', 'nav', 'footer', 'aside', 'script', 'style', 'template'}
    def visible(node):
        if node.tag in excluded:
            return
        yield node
        for child in node.children:
            yield from visible(child)
    mains = [n for n in visible(tree.root) if n.tag == 'main']
    if len(mains) > 1:
        return None
    scope = mains[0] if mains else tree.root
    nodes = list(visible(scope))
    if sum(n.tag == 'h1' for n in nodes) != 1:
        return None

    weekdays_en = ('MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN')
    weekdays_fr = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')

    def slug_year_conflicts(candidate: dt.date) -> bool:
        slug = urlsplit(source_url or '').path.rstrip('/').split('/')[-1]
        match = re.search(r'-(20\d{2})$', slug)
        return bool(match and int(match.group(1)) != candidate.year)

    french_dates = set()
    for node in nodes:
        for weekday, day, month, year in DATE_RE.findall(getattr(node, 'text', '')):
            try:
                candidate = dt.date(int(year), MONTHS[month.lower()], int(day))
            except (ValueError, KeyError):
                return None
            if weekday and weekdays_fr[candidate.weekday()] != weekday.lower():
                return None
            french_dates.add(candidate)
    if len(french_dates) == 1:
        candidate = next(iter(french_dates))
        return None if slug_year_conflicts(candidate) else candidate.isoformat()
    if len(french_dates) > 1:
        return None

    english_dates = set()
    for node in nodes:
        for weekday, month_text, day_text, year_text in EN_DATE_RE.findall(getattr(node, 'text', '')):
            month = EN_MONTHS.get(month_text.upper())
            if not month:
                continue
            year = int(year_text) if year_text else None
            english_dates.add((weekday.upper(), month, int(day_text), year))
    if len(english_dates) != 1:
        return None
    weekday, month, day, year = next(iter(english_dates))
    if year is None:
        return None
    try:
        candidate = dt.date(year, month, day)
    except ValueError:
        return None
    if weekday and weekdays_en[candidate.weekday()] != weekday:
        return None
    if slug_year_conflicts(candidate):
        return None
    return candidate.isoformat()

def extract_event_identity(html: str, event: dict) -> bool:
    return primary_identity_matches(html, event)


def fetch_page(url: str) -> str:
    """Récupère uniquement une fiche PFL officielle en HTTPS."""
    source = urlsplit(url)
    if (source.scheme != 'https' or source.netloc not in PFL_HOSTS
            or source.query or source.fragment or not re.fullmatch(r'/event/[a-zA-Z0-9-]+/?', source.path)):
        raise ValueError('Fiche PFL officielle requise')
    request = Request(url, headers={'User-Agent': 'mma-agenda/1.0 (+https://github.com/Snip693Zz/mma-agenda)'})
    with urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise ValueError('Fiche PFL non valide')
        return response.read().decode('utf-8')


def normalized_slug(url: str, event_date: str | None = None) -> str:
    identity = event_identity_key(url, event_date)
    if not identity:
        return ''
    slug, year = identity
    return f'{slug}@{year or "unknown"}'


def load_discovery_candidates(path: str) -> dict[str, dict]:
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    if report.get('mode') != 'pfl_browser_discovery_report' or not isinstance(report.get('candidates'), list):
        raise ValueError('Rapport de découverte PFL invalide')
    if report.get('errors'):
        raise ValueError('Collecte PFL incomplète : erreurs de découverte présentes')
    if report.get('summary', {}).get('pages_fetched', 0) < 1:
        raise ValueError('Collecte PFL vide : aucune fiche événement récupérée')
    candidates = {}
    for item in report.get('candidates', []):
        metadata = item.get('metadata') or {}
        date = str(metadata.get('date') or '').strip()
        card_html = item.get('card_html', '')
        page_html = item.get('page_html', '')
        try:
            if date:
                dt.date.fromisoformat(date)
        except ValueError:
            date = ''
        slug = normalized_slug(item.get('source_url') or '', date)
        if slug:
            if slug in candidates:
                raise ValueError('Identité PFL ambiguë dans le rapport de découverte')
            candidates[slug] = {
                'source_url': item.get('source_url') or '',
                'date': date,
                'card_html': card_html or '',
                'page_html': page_html or '',
                'evidence': verify_discovery_evidence(item, report, card_html, page_html),
            }
    return candidates


class NoActiveCard(ValueError):
    """Événement sans carte active : pas encore de carte connue, ce n'est pas une panne."""


def active_card_fights(event_id: str, fights: list[dict], cards: list[dict]) -> list[dict]:
    """Never compare historical or orphaned fights as current fights."""
    active_positions = {c['position'] for c in cards
                        if c.get('event_id') == event_id and c.get('is_active') is True}
    if not active_positions:
        raise NoActiveCard('Aucune carte active connue : rapprochement refusé')
    return [dict(f) for f in fights if f.get('event_id') == event_id
            and f.get('card_position') in active_positions]


def guard_unknown_allocation(proposals: list[dict]) -> None:
    """Keep only section allocations backed by an explicit official heading."""
    for proposal in proposals:
        proposal['auto_publishable'] = False
        if proposal['kind'] != 'add_fight':
            continue
        payload = proposal['payload']
        allocation = payload.get('allocation')
        card_position = payload.get('card_position')
        if allocation in ('main_card', 'early_card') and type(card_position) is int:
            proposal['evidence']['allocation'] = allocation
            proposal['evidence']['card_section'] = payload.get('card_section_evidence')
            proposal['evidence']['source_position'] = payload.get('position')
            proposal['evidence']['publication_requires_card_assignment'] = False
            proposal['reason'] += ' ; section identifiée dans la fiche officielle'
        else:
            payload['card_position'] = None
            payload['allocation'] = 'unassigned'
            proposal['evidence']['allocation'] = 'unassigned'
            proposal['evidence']['source_position'] = payload.get('position')
            proposal['evidence']['publication_requires_card_assignment'] = True
            proposal['reason'] += ' ; répartition de carte non validée, affectation requise avant publication'


def _card_section_positions(cards: list[dict], section_rows: list[dict]) -> dict[str, int]:
    """Map source section labels to existing active event_cards positions."""
    active = [card for card in cards if card.get('is_active') is True
              and type(card.get('position')) is int]
    aliases = {
        'main_card': {'main card', 'carte principale'},
        'early_card': {'early card', 'preliminary card', 'prelims', 'prelim', 'carte preliminaire', 'carte préliminaire'},
    }
    positions: dict[str, int] = {}
    for section, names in aliases.items():
        matches = [card for card in active
                   if ' '.join(str(card.get('name') or '').casefold().split()) in names]
        if len(matches) == 1:
            positions[section] = matches[0]['position']
    observed_sections = {row.get('section') for row in section_rows if row.get('section') != 'unassigned'}
    if (len(active) == 1 and len(observed_sections) == 1 and not positions
            and ' '.join(str(active[0].get('name') or '').casefold().split())
            in {'carte complète', 'carte complete', 'full card', 'complete card'}):
        positions[next(iter(observed_sections))] = active[0]['position']
    return positions


def allocate_observed_sections(observed: list[dict], html: str, source_url: str,
                               cards: list[dict] | None = None) -> dict:
    """Apply a section only when every structural row maps one-to-one to an extracted fight."""
    report = extract_section_assignments(html, source_url)
    if len(report.get('rows', [])) != len(observed):
        for index, fight in enumerate(observed):
            fight.update(card_position=None, allocation='unassigned', position=index)
        report['allocation'] = 'unassigned'
        if not report.get('reason'):
            report['reason'] = 'section_rows_do_not_match_extracted_fights'
        return report

    positions = _card_section_positions(cards or [], report['rows'])
    counters: dict[str, int] = {}
    assigned = 0
    for index, (fight, row) in enumerate(zip(observed, report['rows'])):
        section = row.get('section')
        card_position = positions.get(section)
        if type(card_position) is int:
            fight['card_position'] = card_position
            fight['allocation'] = section
            fight['position'] = counters.get(section, 0)
            fight['card_section_evidence'] = row.get('evidence')
            counters[section] = fight['position'] + 1
            assigned += 1
        else:
            fight.update(card_position=None, allocation='unassigned', position=index)
    report['allocation'] = 'complete' if assigned == len(observed) and observed else 'partial' if assigned else 'unassigned'
    report['mapped_card_positions'] = positions
    return report



def _fight_identity(fight: dict) -> tuple[str, str]:
    """Identité conservatrice d'un combat : seule clé autorisée à établir qu'un combat observé est déjà enregistré."""
    pair = conservative_pair(fight.get('fighter_a'), fight.get('fighter_b'))
    if pair[0] == pair[1]:
        raise ValueError('Combat incomplet : deux identités distinctes sont requises')
    if not (name_has_usable_key(fight.get('fighter_a')) and name_has_usable_key(fight.get('fighter_b'))):
        raise ValueError('Combat invalide : clé d\'identité vide')
    if fighters_share_key(fight.get('fighter_a'), fight.get('fighter_b')):
        raise ValueError('Combat invalide : les deux combattants produisent la même clé')
    return pair


def _brief_fight(fight: dict) -> dict:
    return {'fighter_a': fight.get('fighter_a'), 'fighter_b': fight.get('fighter_b')}


def identity_review_items(existing_by_pair: dict, observed_by_pair: dict) -> list[dict]:
    """Ressemblances de combats sans identité conservatrice commune : elles exigent une revue humaine.

    Une ressemblance (même clé ASCII, clés de détection liées) n'autorise jamais un déplacement,
    une mise à jour ou une insertion automatique.
    """
    items = []
    observed = list(observed_by_pair.items())
    existing = list(existing_by_pair.items())
    for scope, group in (('observed_pair', observed), ('existing_pair', existing)):
        for index, (_, first) in enumerate(group):
            for _, second in group[index + 1:]:
                if fights_possibly_same(first, second):
                    items.append({'scope': scope, 'first': _brief_fight(first), 'second': _brief_fight(second),
                                  'resemblance': fight_resemblance(first, second)})
    for observed_key, observed_fight in observed:
        for existing_key, existing_fight in existing:
            if observed_key == existing_key:
                continue
            if fights_possibly_same(observed_fight, existing_fight):
                items.append({'scope': 'observed_vs_existing', 'observed': _brief_fight(observed_fight),
                              'existing': _brief_fight(existing_fight),
                              'resemblance': fight_resemblance(observed_fight, existing_fight)})
    return items


def build_position_reconciliation(existing_fights: list[dict], observed_fights: list[dict],
                                  section_report: dict, source_validation: dict,
                                  event_id: str | None,
                                  cards: list[dict] | None = None) -> dict:
    """Build a complete, collision-checked desired lineup without writing to Supabase.

    A plan is emitted only when the official source is validated, every observed
    fight has an explicit card section, and every currently active fight is
    accounted for. The eventual writer must re-check the snapshot and apply
    moves plus additions atomically.
    """
    plan = {
        'status': 'blocked',
        'event_id': event_id,
        'reason': '',
        'observed_fights': len(observed_fights),
        'existing_fights': len(existing_fights),
        'desired_fights': [],
        'card_snapshot': [
            {'position': card['position'], 'name': card.get('name'), 'is_active': True}
            for card in sorted(cards or [], key=lambda item: item.get('position', -1))
            if card.get('event_id') == event_id and card.get('is_active') is True
            and type(card.get('position')) is int
        ],
        'position_updates': [],
        'new_fights': [],
        'occupied_target_collisions': [],
        'final_positions_unique': False,
        'write_plan_valid': False,
        'write_implemented': False,
        'requires_atomic_transaction': True,
        'atomic_strategy': 'temporary_position_offset_then_final_positions_in_one_transaction',
    }
    if source_validation.get('can_reconcile') is not True:
        plan['reason'] = 'source_validation_failed'
        return plan
    if section_report.get('complete') is not True or section_report.get('allocation') != 'complete':
        plan['reason'] = 'source_sections_incomplete_or_ambiguous'
        return plan
    if not observed_fights:
        plan['reason'] = 'no_observed_fights'
        return plan

    existing_by_pair = {}
    current_slots = {}
    try:
        for fight in existing_fights:
            key = _fight_identity(fight)
            if key in existing_by_pair:
                plan['reason'] = 'duplicate_existing_fight_identity'
                return plan
            existing_by_pair[key] = fight
            slot = (fight.get('card_position'), fight.get('position'))
            if slot in current_slots:
                plan['reason'] = 'duplicate_existing_position'
                return plan
            current_slots[slot] = key

        observed_by_pair = {}
        for fight in observed_fights:
            key = _fight_identity(fight)
            if key in observed_by_pair:
                plan['reason'] = 'duplicate_observed_fight_identity'
                return plan
            if type(fight.get('card_position')) is not int or fight['card_position'] < 0:
                plan['reason'] = 'observed_fight_has_no_valid_card_position'
                return plan
            if type(fight.get('position')) is not int or fight['position'] < 0:
                plan['reason'] = 'observed_fight_has_no_valid_position'
                return plan
            observed_by_pair[key] = fight
    except (TypeError, ValueError):
        plan['reason'] = 'fight_identity_invalid'
        return plan

    review_items = identity_review_items(existing_by_pair, observed_by_pair)
    if review_items:
        plan['reason'] = 'fight_identity_ambiguous'
        plan['identity_review_required'] = True
        plan['identity_review'] = review_items
        return plan

    missing_existing = set(existing_by_pair) - set(observed_by_pair)
    if missing_existing:
        plan['reason'] = 'existing_fights_missing_from_complete_source'
        plan['missing_existing_fights'] = len(missing_existing)
        return plan

    target_slots = set()
    for key, observed in observed_by_pair.items():
        slot = (observed['card_position'], observed['position'])
        if slot in target_slots:
            plan['reason'] = 'duplicate_target_position'
            return plan
        target_slots.add(slot)
        current = existing_by_pair.get(key)
        item = {
            'fighter_a': observed.get('fighter_a'),
            'fighter_b': observed.get('fighter_b'),
            'card_position': observed['card_position'],
            'position': observed['position'],
            'allocation': observed.get('allocation'),
            'existing': current is not None,
            'current': ({
                'card_position': current.get('card_position'),
                'position': current.get('position'),
            } if current is not None else None),
        }
        plan['desired_fights'].append(item)
        if current is None:
            plan['new_fights'].append(item)
        elif (current.get('card_position'), current.get('position')) != slot:
            plan['position_updates'].append({
                'fighter_a': current.get('fighter_a'),
                'fighter_b': current.get('fighter_b'),
                'from': {
                    'card_position': current.get('card_position'),
                    'position': current.get('position'),
                },
                'to': {
                    'card_position': observed['card_position'],
                    'position': observed['position'],
                },
            })
        occupant = current_slots.get(slot)
        if occupant is not None and occupant != key:
            plan['occupied_target_collisions'].append({
                'card_position': slot[0],
                'position': slot[1],
                'target_fighter_a': observed.get('fighter_a'),
                'target_fighter_b': observed.get('fighter_b'),
            })

    plan['final_positions_unique'] = len(target_slots) == len(observed_by_pair)
    if not plan['final_positions_unique']:
        plan['reason'] = 'final_positions_not_unique'
        return plan
    plan['status'] = 'ready' if plan['position_updates'] or plan['new_fights'] else 'no_changes'
    plan['reason'] = ''
    plan['write_plan_valid'] = True
    unfaithful = _legacy_unfaithful_names(existing_fights, observed_fights)
    blocked_reason = ''
    if plan['status'] == 'ready':
        if not all(_legacy_key_available(fight, unfaithful)
                   for fight in list(existing_fights) + list(observed_fights)):
            # La clé de publication SQL actuelle (ASCII) est vide, tronquée (nom non latin ou mixte), en collision avec
            # un autre nom de l'événement ou éclatée (même identité, deux clés : O'Brien / O’Brien) : la fonction SQL
            # refuserait la carte (active_fight_not_in_plan). Aucun plan d'écriture n'est émis pour la carte entière
            # tant que cette parité n'est pas établie (étape 2).
            blocked_reason = 'publication_key_unavailable'
        elif _legacy_repeated_names(observed_fights):
            # La fonction SQL refuse une carte dont un combattant (même clé ASCII) figure dans deux combats observés.
            # Aucun appel RPC ne doit être tenté pour un plan que SQL refusera.
            blocked_reason = 'fighter_appears_in_multiple_fights'
    if blocked_reason:
        for field in ('desired_fights', 'position_updates', 'new_fights', 'occupied_target_collisions'):
            plan[field] = []
        plan.update(status='blocked', reason=blocked_reason, write_plan_valid=False,
                    final_positions_unique=False)
    return plan


def _name_is_present(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _legacy_unfaithful_names(existing_fights: list[dict], observed_fights: list[dict]) -> frozenset:
    """Identités conservatrices que la clé ASCII historique ne représente pas fidèlement dans cet événement.

    La clé ASCII n'est fidèle que si elle est une bijection avec l'identité conservatrice sur l'ensemble des noms
    de l'événement (combats enregistrés et observés) :

    - collision : deux identités conservatrices différentes partagent une clé ASCII (Þór / Or, Weiß / Wei,
      José / Jose, Hà / Há). Le chemin historique les prendrait pour le même combattant ;
    - éclatement : une même identité conservatrice a deux clés ASCII (O'Brien / O’Brien). Le chemin historique
      y verrait deux combattants.

    Le même ensemble sert au chemin de comparaison (``reconcile_event``) et au garde du plan de positions : la clé de
    publication SQL est la même clé ASCII, donc un nom infidèle ne peut pas être publié (étape 2).
    """
    keys_by_name: dict[str, set] = {}
    names_by_key: dict[str, set] = {}
    for fight in list(existing_fights) + list(observed_fights):
        for field in ('fighter_a', 'fighter_b'):
            name = fight.get(field)
            if not isinstance(name, str):
                continue
            identity, key = conservative_name(name), normalize_name(name)
            keys_by_name.setdefault(identity, set()).add(key)
            names_by_key.setdefault(key, set()).add(identity)
    return frozenset(identity for identity, keys in keys_by_name.items()
                     if len(keys) > 1 or any(len(names_by_key[key]) > 1 for key in keys))


def _legacy_key_available(fight: dict, unfaithful: frozenset = frozenset()) -> bool:
    """Vrai si la clé ASCII historique représente fidèlement les deux noms du combat.

    Refus : nom sans clé ASCII, lettre non latine, deux combattants de même clé ASCII, ou nom présent dans
    ``unfaithful`` (collision ou éclatement de clé dans l'événement, voir ``_legacy_unfaithful_names``).
    """
    first, second = fight.get('fighter_a'), fight.get('fighter_b')
    key_first, key_second = normalize_name(first), normalize_name(second)
    return bool(key_first and key_second and key_first != key_second
                and not has_non_latin_letters(first) and not has_non_latin_letters(second)
                and conservative_name(first) not in unfaithful and conservative_name(second) not in unfaithful)


def _legacy_repeated_names(observed_fights: list[dict]) -> frozenset:
    """Clés ASCII (``normalize_name``) présentes dans plus d'un combat observé.

    Reproduit le contrôle ``fighter_appears_in_multiple_fights`` de ``publish_pfl_position_reconciliation_v1`` : la
    fonction SQL parcourt les combats observés, calcule pour chacun les deux clés de ``pfl_position_pair_v1`` (même
    normalisation que ``normalize_name``) et refuse la carte dès qu'une clé a déjà été vue dans un autre combat.
    Les noms vides ou identiques dans un même combat sont déjà écartés par ``_legacy_key_available``.
    """
    seen: set = set()
    repeated: set = set()
    for fight in observed_fights:
        keys = {normalize_name(fight.get(field)) for field in ('fighter_a', 'fighter_b')} - {''}
        repeated |= keys & seen
        seen |= keys
    return frozenset(repeated)


def _legacy_key_unavailable_fights(existing_fights: list[dict], observed_fights: list[dict]) -> int:
    """Nombre de combats dont un nom ne peut pas être comparé fidèlement par la clé ASCII historique.

    C'est le cas d'un nom sans clé ASCII (entièrement non latin), contenant une lettre d'une écriture non latine
    (nom mixte), ou dont la clé ASCII entre en collision avec un autre nom de l'événement ou éclate une même
    identité en deux clés : la clé ASCII supprimerait des lettres ou confondrait des personnes.

    Retourne 0 dès qu'un combat est réellement incomplet : le chemin partagé lève alors son erreur
    technique habituelle, qui n'est jamais confondue avec une identité non résolue.
    """
    unfaithful = _legacy_unfaithful_names(existing_fights, observed_fights)
    unavailable = 0
    for fight in list(existing_fights) + list(observed_fights):
        first, second = fight.get('fighter_a'), fight.get('fighter_b')
        if not (_name_is_present(first) and _name_is_present(second)):
            return 0
        if not _legacy_key_available(fight, unfaithful):
            unavailable += 1
    return unavailable


def _legacy_key_unavailable_summary(existing_fights: list[dict], observed_fights: list[dict]) -> dict:
    """Combats dont la clé ASCII historique n'est pas fidèle, comptés par liste puis sans doublon.

    ``existing`` et ``observed`` comptent les occurrences dans chaque liste ; ``distinct`` compte les combats
    uniques selon l'identité conservatrice (un combat exactement présent des deux côtés compte une seule fois).
    """
    counts = {'existing': 0, 'observed': 0}
    distinct = set()
    unfaithful = _legacy_unfaithful_names(existing_fights, observed_fights)
    for scope, fights in (('existing', existing_fights), ('observed', observed_fights)):
        for fight in fights:
            if _legacy_key_available(fight, unfaithful):
                continue
            counts[scope] += 1
            try:
                distinct.add(conservative_pair(fight.get('fighter_a'), fight.get('fighter_b')))
            except ValueError:
                distinct.add((scope, counts[scope]))
    return {**counts, 'distinct': len(distinct)}


def _identity_review(event_id: str, source_url: str, source_kind: str, payload: dict, reason: str) -> dict:
    return {
        'kind': 'review_discrepancy',
        'status': 'pending',
        'event_id': event_id,
        'source_url': source_url,
        'source_kind': source_kind,
        'payload': payload,
        'evidence': {
            'source_url': source_url,
            'checked_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        },
        'reason': reason,
        'auto_publishable': False,
    }


def _resolved_proposals(event: dict, existing: list[dict], observed: list[dict]) -> list[dict]:
    """Propositions du chemin partagé pour les seuls combats représentables par la clé ASCII historique."""
    proposals = compare_event(event, existing, observed)
    observed_by_key = {pair_key(fight): fight for fight in observed}
    for proposal in proposals:
        if proposal.get('kind') != 'add_fight':
            continue
        fight = observed_by_key.get(pair_key(proposal.get('payload') or {}))
        if fight:
            proposal['payload']['allocation'] = fight.get('allocation', 'unassigned')
            if fight.get('card_section_evidence'):
                proposal['payload']['card_section_evidence'] = fight['card_section_evidence']
    return proposals


def pfl_identity_proposals(event: dict, existing_fights: list[dict], observed_fights: list[dict]) -> list[dict]:
    """Propositions d'un événement dont au moins un nom n'est pas représentable par la clé ASCII historique.

    Les combats dont les deux noms sont représentables gardent exactement les propositions du chemin partagé.
    Seule l'identité conservatrice établit qu'un combat est déjà enregistré ; tout combat non représentable,
    ou ressemblant à un combat non représentable, devient un élément de revue. Rien n'est publié ici :
    le plan de positions bloque la carte entière tant qu'une identité reste non résolue.
    """
    event_id = str(event.get('id') or '')
    source_url = str(event.get('source_url') or event.get('url') or '')
    source_kind = str(event.get('source_kind') or 'official')
    existing: dict = {}
    for fight in existing_fights:
        existing.setdefault(conservative_pair(fight.get('fighter_a'), fight.get('fighter_b')), fight)
    observed: dict = {}
    for fight in observed_fights:
        observed.setdefault(conservative_pair(fight.get('fighter_a'), fight.get('fighter_b')), fight)
    matched = {key for key in observed if key in existing}
    unfaithful = _legacy_unfaithful_names(existing_fights, observed_fights)
    reason = 'Identité non résolue : revue requise avant tout ajout, déplacement ou suppression'

    def review(scope: str, fight: dict, similar: list) -> dict:
        payload = {'scope': scope, 'identity_status': 'unresolved', 'candidates': len(similar),
                   'resemblance': fight_resemblance(fight, similar[0]) if similar else 'none'}
        own, other = ('observed', 'current') if scope == 'observed' else ('current', 'observed')
        payload[f'{own}_fighter_a'], payload[f'{own}_fighter_b'] = fight.get('fighter_a'), fight.get('fighter_b')
        if similar:
            payload[f'{other}_fighter_a'] = similar[0].get('fighter_a')
            payload[f'{other}_fighter_b'] = similar[0].get('fighter_b')
        return _identity_review(event_id, source_url, source_kind, payload, reason)

    reviews, reviewed_observed, reviewed_existing = [], set(), set()
    for key, fight in observed.items():
        if key in matched:
            continue
        unresolved = not _legacy_key_available(fight, unfaithful)
        similar = [(other_key, other) for other_key, other in existing.items()
                   if other_key not in matched and (unresolved or not _legacy_key_available(other, unfaithful))
                   and fights_possibly_same(fight, other)]
        if unresolved or similar:
            reviewed_observed.add(key)
            reviewed_existing.update(other_key for other_key, _ in similar)
            reviews.append(review('observed', fight, [other for _, other in similar]))
    for key, fight in existing.items():
        if key not in reviewed_existing and key not in matched and not _legacy_key_available(fight, unfaithful):
            reviewed_existing.add(key)
            reviews.append(review('existing', fight, []))
    shared = _resolved_proposals(
        {**event, 'id': event_id, 'source_url': source_url, 'source_kind': source_kind},
        [fight for key, fight in existing.items() if key not in reviewed_existing and _legacy_key_available(fight, unfaithful)],
        [fight for key, fight in observed.items() if key not in reviewed_observed and _legacy_key_available(fight, unfaithful)],
    )
    for proposal in shared:
        proposal['evidence']['identity_context'] = 'event_has_unrepresentable_legacy_key'
    return shared + reviews


def reconcile_event(event: dict, existing_fights: list[dict], html: str, discovery: dict | None = None,
                    cards: list[dict] | None = None) -> dict:
    source_url = str(event.get('url') or '')
    page_html = ''
    if discovery:
        source_url = str(discovery.get('source_url') or source_url)
        html = str(discovery.get('card_html') or html)
        page_html = str(discovery.get('page_html') or '')
    observed = extract_structured_fights(html, source_url, allow_fragment=True)
    section_report = allocate_observed_sections(observed, html, source_url, cards)
    source_kind = 'official' if event.get('official') else 'secondary'
    if discovery:
        observed_date = str(discovery.get('date') or '')
    else:
        observed_date = extract_event_date(html, source_url) or ''
    validation = assess_source(
        str(event.get('date') or event.get('event_date') or observed_date),
        observed_date,
        identity_verified=extract_event_identity(page_html or html, event),
        structured_card=bool(observed),
        fight_count=len(observed),
    )
    payload_event = dict(event)
    payload_event['source_kind'] = source_kind
    payload_event['source_url'] = source_url
    proposals = []
    identity_resolution = None
    if validation['can_reconcile'] and observed:
        unavailable = _legacy_key_unavailable_fights(existing_fights, observed)
        if unavailable:
            # Clé ASCII indisponible ou infidèle (nom non latin, collision, éclatement) : le chemin partagé ne peut pas
            # comparer fidèlement cette carte, l'identité conservatrice prend le relais.
            proposals = pfl_identity_proposals(payload_event, existing_fights, observed)
            reviews = [p for p in proposals if p.get('kind') == 'review_discrepancy']
            identity_reviews = [p for p in reviews if (p.get('payload') or {}).get('identity_status') == 'unresolved']
            # L'indisponibilité de la clé ASCII (legacy_key_status) n'est pas une incertitude d'identité :
            # seul un élément de revue d'identité réellement en attente rend le statut « unresolved ».
            without_key = _legacy_key_unavailable_summary(existing_fights, observed)
            identity_resolution = {'status': 'unresolved' if identity_reviews else 'exact_identity',
                                   'comparator': 'pfl_identity',
                                   'legacy_key_status': 'unavailable',
                                   # Combats uniques sans clé ASCII fidèle ; les deux compteurs suivants donnent les occurrences par liste.
                                   'fights_without_ascii_key': without_key['distinct'],
                                   'existing_fights_without_ascii_key': without_key['existing'],
                                   'observed_fights_without_ascii_key': without_key['observed'],
                                   'review_items': len(reviews),
                                   'identity_reviews': len(identity_reviews),
                                   'other_proposals': len(proposals) - len(reviews)}
        else:
            proposals = compare_event(payload_event, existing_fights, observed)
            observed_by_key = {pair_key(fight): fight for fight in observed}
            for proposal in proposals:
                if proposal.get('kind') != 'add_fight':
                    continue
                fight = observed_by_key.get(pair_key(proposal.get('payload') or {}))
                if fight:
                    proposal['payload']['allocation'] = fight.get('allocation', 'unassigned')
                    if fight.get('card_section_evidence'):
                        proposal['payload']['card_section_evidence'] = fight['card_section_evidence']
        guard_unknown_allocation(proposals)
    position_reconciliation = build_position_reconciliation(
        existing_fights, observed, section_report, validation, event.get('id'), cards
    )
    result = {
        'event_id': event.get('id'),
        'event': event.get('title'),
        'source_url': source_url,
        'source_validation': validation,
        'observed_fights': observed,
        'section_detection': section_report,
        'position_reconciliation': position_reconciliation,
        'proposals': proposals,
        'summary': summarize(proposals),
    }
    if identity_resolution:
        result['identity_resolution'] = identity_resolution
    if discovery:
        result['source_evidence'] = discovery.get('evidence') or {'status': 'absent', 'reason': 'evidence_absent'}
    return result


def supabase_client():
    from supabase import create_client

    url = os.environ.get('SUPABASE_URL')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not url or not key:
        raise RuntimeError('SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont requis')
    return create_client(url, key)


def build_report(events: list[dict], fights_by_event: dict[str, list[dict]], fetcher=fetch_page, discovery_candidates: dict[str, dict] | None = None, cards: list[dict] | None = None) -> dict:
    reports, errors, skipped, identity_unresolved = [], [], [], []
    discovery_required = discovery_candidates is not None
    discovery_candidates = discovery_candidates or {}
    matched_events = 0
    for event in events:
        try:
            if cards is None:
                raise ValueError('Métadonnées de cartes requises pour exclure les cartes inactives')
            existing = active_card_fights(event['id'], fights_by_event.get(event['id'], []), cards)
            event_key = normalized_slug(event.get('url') or '', event.get('event_date') or event.get('date'))
            discovery = discovery_candidates.get(event_key)
            if discovery_required and not discovery:
                errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': 'discovery_candidate_missing'})
                continue
            if discovery:
                evidence = discovery.get('evidence')
                if isinstance(evidence, dict) and evidence.get('status') == 'invalid':
                    errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': 'discovery_evidence_invalid', 'evidence_reason': evidence.get('reason')})
                    continue
                if not discovery.get('date') or not discovery.get('card_html') or not discovery.get('page_html'):
                    errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': 'discovery_candidate_incomplete'})
                    continue
                event_cards = [card for card in cards if card.get('event_id') == event['id'] and card.get('is_active') is True]
                result = reconcile_event(event, existing, '', discovery, cards=event_cards)
            else:
                event_cards = [card for card in cards if card.get('event_id') == event['id'] and card.get('is_active') is True]
                html = fetcher(event.get('url') or '')
                result = reconcile_event(event, existing, html, cards=event_cards)
            reports.append(result)
            matched_events += 1
            if (result.get('identity_resolution') or {}).get('status') == 'unresolved':
                # Identité non résolue : refus de rapprochement tracé en revue, pas une erreur technique.
                identity_unresolved.append({'event_id': event.get('id'), 'url': event.get('url'),
                                            **result['identity_resolution']})
            if not result['source_validation'].get('can_reconcile'):
                errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': result['source_validation'].get('reason') or 'source_validation_failed'})
        except NoActiveCard as error:
            skipped.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': str(error)})
        except (HTTPError, URLError, ValueError) as error:
            errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': str(error)})
    proposals = [proposal for report in reports for proposal in report['proposals']]
    missing_events = len(events) - matched_events - len(skipped)
    return {
        'mode': 'pfl_reconciliation_report',
        'automatic_publication': False,
        'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'events_observed': len(reports),
        'fights_observed': sum(len(report['observed_fights']) for report in reports),
        'coverage': {'events_in_database': len(events), 'events_matched': matched_events, 'events_without_active_card': len(skipped), 'events_missing_or_invalid': max(0, missing_events), 'complete': missing_events == 0},
        'errors': errors,
        'skipped': skipped,
        'identity_unresolved': identity_unresolved,
        'reports': reports,
        'summary': summarize(proposals),
    }


def save_report(client, report: dict) -> dict:
    payload = {
        'mode': report.get('mode', 'pfl_reconciliation_report'),
        'source_report': 'pfl_reconciliation_report',
        'status': 'success' if not report.get('errors') else 'partial',
        'events_observed': report.get('events_observed', 0),
        'fights_observed': report.get('fights_observed', 0),
        'errors': len(report.get('errors', [])),
        'extra': {'report': report},
    }
    payload['source_sha256'] = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    result = client.rpc('record_pfl_reconciliation_v2', {'p_report': payload}).execute()
    data = result.data
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data:
        return data[0]
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description='Rapprochement PFL en mode rapport')
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--output', default='reports/pfl-reconciliation.json')
    parser.add_argument('--discovery', required=True, help='Rapport PFL issu de la découverte navigateur et du rapprochement des métadonnées')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    client = supabase_client()
    events = client.table('events').select('*').eq('org', 'PFL').execute().data or []
    if args.limit > 0:
        events = events[:args.limit]
    fights_by_event = {}
    cards = []
    if events:
        event_ids = [event['id'] for event in events]
        cards = client.table('event_cards').select('event_id,position,is_active,name').in_('event_id', event_ids).execute().data or []
        fights = client.table('fights').select('event_id,card_position,position,fighter_a,fighter_b').in_('event_id', event_ids).execute().data or []
        for fight in fights:
            fights_by_event.setdefault(fight['event_id'], []).append(fight)

    discovery_candidates = load_discovery_candidates(args.discovery)
    report = build_report(events, fights_by_event, discovery_candidates=discovery_candidates, cards=cards)
    if args.apply and not report['errors'] and report['coverage']['complete']:
        report['saved'] = save_report(client, report)
    elif args.apply:
        report['save_blocked'] = 'collecte_incomplete_or_source_validation_failed'

    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({'events': len(events), 'proposals': report['summary']['total'], 'errors': len(report['errors']), 'skipped': len(report['skipped']), 'identity_unresolved': len(report['identity_unresolved']), 'coverage_complete': report['coverage']['complete'], 'saved': report.get('saved'), 'save_blocked': report.get('save_blocked')}, ensure_ascii=False))
    return 2 if report['errors'] or not report['coverage']['complete'] else 0


if __name__ == '__main__':
    raise SystemExit(main())

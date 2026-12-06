"""Lecture des sections d'une carte PFL a partir du HTML rendu (rapport seul, aucune ecriture).

Le composant ``#fight_card_component`` contient un titre par section (``h2#main-tab`` et ``h2#prelim-tab``,
avec « Main Card: 3:00 PM ET »), puis une ligne ``.matchupRow`` par combat. La vue developpee de chaque
ligne donne le nom complet (``<h4>Prenom<br>Nom</h4>``) et la ligne « CAREER RECORD » le palmares des deux
combattants. Rien n'est devine : au moindre doute la carte est bloquee avec une raison.

Cas particulier : quand le composant ne contient qu'une seule section dont le titre n'a pas d'heure etiquetee
(il n'affiche alors qu'une horloge), les combats forment une carte unique dont l'heure est celle de l'en-tete
de la page, marquee ``start_probable`` (c'est le seul cas ou « AST » est lu comme l'heure d'Arabie, UTC+3).
L'en-tete doit donner une seule heure distincte, sinon la carte reste bloquee.
"""
from __future__ import annotations

import datetime as dt
import re
from zoneinfo import ZoneInfo

try:
    from .pfl_card_structure import Tree, _fighter_url, _row_names
except ImportError:
    from pfl_card_structure import Tree, _fighter_url, _row_names

TIMEZONES = {
    'ET': 'America/New_York', 'CT': 'America/Chicago', 'MT': 'America/Denver', 'PT': 'America/Los_Angeles',
    'CET': 'Europe/Paris', 'CEST': 'Europe/Paris', 'CAT': 'Africa/Kigali', 'GST': 'Asia/Dubai',
}
PROBABLE_TIMEZONES = {'AST': 'Asia/Riyadh'}
SECTIONS = {
    'main-tab': ('main', 1, 'Carte principale', r'main'),
    'prelim-tab': ('preliminary', 0, 'Early Card', r'(?:early|prelim\w*)'),
}
SINGLE_CARD_NAME = 'Carte complète'
TIME_TEMPLATE = r'\b{label}\s+card\s*:\s*(\d{{1,2}}):(\d{{2}})\s*(AM|PM)\s*([A-Za-z]{{2,4}})\b'
HEADER_TIME = re.compile(r'\b(\d{1,2}):(\d{2})\s*(AM|PM)\s*([A-Za-z]{2,4})\b', re.IGNORECASE)
RECORD = re.compile(r'^(\d{1,3})-(\d{1,3})-(\d{1,3})(?:\s*,\s*(\d{1,3})\s*NC)?$', re.IGNORECASE)


def _text(node) -> str:
    parts: list[str] = []

    def visit(current):
        for kind, value in current.content:
            if kind == 'text':
                parts.append(value)
            else:
                visit(value)

    visit(node)
    return ' '.join(' '.join(parts).split())


def _page_header_time(page_html: str):
    """Heure unique de l'en-tete de la page, hors composant de carte (qui contient une horloge)."""
    if not page_html:
        return None
    parts: list[str] = []

    def visit(current):
        for kind, value in current.content:
            if kind == 'text':
                parts.append(value)
            elif value.attrs.get('id') == 'fight_card_component' or value.tag in ('script', 'style'):
                continue
            else:
                visit(value)

    visit(Tree(page_html).root)
    found = {(h, m, ap.upper(), z.upper()) for h, m, ap, z in HEADER_TIME.findall(' '.join(' '.join(parts).split()))}
    return next(iter(found)) if len(found) == 1 else None


def _record(value):
    match = RECORD.match(' '.join(str(value or '').split()))
    if not match:
        return None
    return {'record': '-'.join(match.group(1, 2, 3)), 'nc': int(match.group(4)) if match.group(4) else None}


def _start(day: dt.date, hour: str, minute: str, meridiem: str, zone: str, zones=TIMEZONES) -> tuple[str, str, str]:
    name = zones.get(zone.upper())
    if name is None:
        raise ValueError('section_timezone_unknown')
    h, m = int(hour), int(minute)
    if not 1 <= h <= 12 or m > 59:
        raise ValueError('section_time_invalid')
    h = h % 12 + (12 if meridiem.upper() == 'PM' else 0)
    local = dt.datetime.combine(day, dt.time(h, m), tzinfo=ZoneInfo(name))
    return f'{h:02d}:{m:02d}', name, local.astimezone(dt.timezone.utc).isoformat()


def _career(row, parent):
    for node in row.walk():
        if node.tag == 'h6' and _text(node).upper() == 'CAREER RECORD':
            container = parent.get(parent.get(node))
            if container is None:
                return None
            values = [_text(n) for n in container.walk() if n.tag == 'h6']
            return (values[0], values[2]) if len(values) == 3 else None
    return None


def _parse_row(row, parent, source_url):
    try:
        names = _row_names(row, source_url)
        order: list[str] = []
        for node in row.walk():
            if node.tag == 'a':
                url = _fighter_url(node.attrs.get('href'), source_url)
                if url and url not in order:
                    order.append(url)
    except ValueError:
        return None, 'invalid_fighter_url'
    if len(order) != 2 or set(names) != set(order):
        return None, 'ambiguous_fighters'
    a, b = order
    if names[a].casefold() == names[b].casefold():
        return None, 'duplicate_fighter_names'
    weight = next((_text(n) for n in row.walk() if n.tag == 'h5'), '')
    values = _career(row, parent)
    rec_a = _record(values[0]) if values else None
    rec_b = _record(values[1]) if values else None
    fight = {
        'fighter_a': names[a], 'fighter_b': names[b], 'fighter_a_url': a, 'fighter_b_url': b,
        'weight_class': weight,
        'record_a': rec_a['record'] if rec_a else None, 'nc_a': rec_a['nc'] if rec_a else None,
        'record_b': rec_b['record'] if rec_b else None, 'nc_b': rec_b['nc'] if rec_b else None,
    }
    return fight, ''


def _blocked(result: dict, reason: str) -> dict:
    result.update(status='blocked', reason=reason)
    return result


def parse_card_sections(html: str, source_url: str, event_date: str, page_html: str = '') -> dict:
    result = {'status': 'blocked', 'reason': '', 'sections': [], 'warnings': [], 'headings': [], 'row_count': 0,
              'source_url': source_url, 'automatic_publication': False, 'database_writes': False}
    try:
        day = dt.date.fromisoformat(str(event_date))
    except ValueError:
        return _blocked(result, 'event_date_invalid')
    tree = Tree(html or '')
    if tree.malformed:
        result['warnings'].append('html_malformed')
    components = [n for n in tree.root.walk() if n.attrs.get('id') == 'fight_card_component']
    if len(components) != 1:
        return _blocked(result, 'component_missing_or_ambiguous')
    component = components[0]
    parent = {child: node for node in component.walk() for child in node.children}
    heading_count = sum(1 for n in component.walk() if n.tag == 'h2' and n.attrs.get('id') in SECTIONS)
    current = None
    seen_pairs: set = set()
    for node in component.walk():
        node_id = node.attrs.get('id')
        if node.tag == 'h2' and node_id in SECTIONS:
            kind, position, name, label = SECTIONS[node_id]
            heading = _text(node)
            result['headings'].append(heading)
            if any(s['kind'] == kind for s in result['sections']):
                return _blocked(result, 'duplicate_section')
            match = re.search(TIME_TEMPLATE.format(label=label), heading, re.IGNORECASE)
            probable = False
            if match:
                groups = match.groups()
            elif kind == 'main' and heading_count == 1:
                groups = _page_header_time(page_html)
                if groups is None:
                    return _blocked(result, 'section_time_missing')
                name, probable = SINGLE_CARD_NAME, True
            else:
                return _blocked(result, 'section_time_missing')
            try:
                zones = {**TIMEZONES, **PROBABLE_TIMEZONES} if probable else TIMEZONES
                start_local, tz, start_at = _start(day, *groups, zones=zones)
            except ValueError as error:
                return _blocked(result, str(error))
            current = {'kind': kind, 'position': position, 'name': name, 'start_local': start_local,
                       'tz': tz, 'start_at': start_at, 'fights': []}
            if probable:
                current['start_probable'] = True
                result['warnings'].append('start_time_probable')
            result['sections'].append(current)
        elif 'matchupRow' in (node.attrs.get('class') or '').split():
            result['row_count'] += 1
            if current is None:
                return _blocked(result, 'row_before_section')
            fight, reason = _parse_row(node, parent, source_url)
            if reason:
                return _blocked(result, reason)
            key = frozenset((fight['fighter_a_url'], fight['fighter_b_url']))
            if key in seen_pairs:
                return _blocked(result, 'duplicate_fight')
            seen_pairs.add(key)
            fight['position'] = len(current['fights'])
            fight['card_position'] = current['position']
            current['fights'].append(fight)
    if not result['sections']:
        return _blocked(result, 'no_sections')
    if any(not s['fights'] for s in result['sections']):
        return _blocked(result, 'empty_section')
    if not any(s['kind'] == 'preliminary' for s in result['sections']):
        result['warnings'].append('no_preliminary_section')
    result.update(status='card_candidate', reason='')
    return result

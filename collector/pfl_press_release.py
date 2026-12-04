"""Parseur du communiqué officiel PFL « full card confirmed ».

Lecture seule : aucune écriture en base, aucune publication. Le texte doit
provenir d'une page https://pflmma.com/news/... ; toute ambiguïté produit
un statut review_required plutôt qu'une carte partielle.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

PFL_HOSTS = {'pflmma.com', 'www.pflmma.com'}
NEWS_PATH_RE = re.compile(r'/news/[a-z0-9-]+/?')
SECTION_RE = re.compile(r'^\**\s*Completed\s+PFL\s+.+?\s+(Main|Preliminary|Early Prelim\w*)\s+Card\s*:?\s*\**\s*$', re.IGNORECASE)
TIME_RE = re.compile(r'(\d{1,2}):(\d{2})\s*(am|pm)\s+(CET|CEST)\b', re.IGNORECASE)
BOUT_RE = re.compile(r'^\*?(?P<label>[^*]+?\bBout|[^*]+?\bEvent)\s*:\*?\s*(?P<body>.+)$', re.IGNORECASE)
NAME_RE = re.compile(r'\*\*\s*(?:#\d+\s*-\s*)?(?P<name>[^*]+?)\s*\*\*\s*\((?P<record>\d+-\d+(?:-\d+)?)\)')
SECTION_KEYS = {'main': 'main', 'preliminary': 'preliminary'}


def validate_news_url(value: str) -> str:
    parsed = urlsplit(value or '')
    if (parsed.scheme != 'https' or parsed.hostname not in PFL_HOSTS or parsed.query
            or parsed.fragment or not NEWS_PATH_RE.fullmatch(parsed.path)):
        raise ValueError('Communiqué PFL officiel attendu')
    return value


def _clean_name(raw: str) -> str:
    name = unicodedata.normalize('NFC', raw.replace('\u201c', '"').replace('\u201d', '"'))
    name = re.sub(r'\s*"[^"]*"\s*', ' ', name)
    return ' '.join(name.split())


def _local_time(match) -> str:
    hour, minute, meridiem = int(match.group(1)), int(match.group(2)), match.group(3).lower()
    hour = hour % 12 + (12 if meridiem == 'pm' else 0)
    return f'{hour:02d}:{minute:02d}'


def _join_wrapped(lines: list[str]) -> list[str]:
    joined: list[str] = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        if joined and re.search(r'\bvs\.?\s*$', joined[-1]) and text.startswith('**'):
            joined[-1] = joined[-1] + ' ' + text
        else:
            joined.append(text)
    return joined


def parse_full_card(text: str, source_url: str) -> dict:
    validate_news_url(source_url)
    result = {
        'status': 'review_required', 'reason': '', 'source_url': source_url,
        'announced_fights': None, 'sections': [], 'fights_total': 0,
        'automatic_publication': False, 'database_writes': False,
    }
    body = text or ''
    count = re.search(r'In\s+a\s+(\d+)-fight\s+card', body, re.IGNORECASE)
    result['announced_fights'] = int(count.group(1)) if count else None
    sections: list[dict] = []
    current = None
    for line in _join_wrapped(body.splitlines()):
        header = SECTION_RE.match(line)
        if header:
            kind = header.group(1).lower()
            current = {'kind': 'main' if kind == 'main' else 'preliminary',
                       'start_local': '', 'fights': []}
            sections.append(current)
            continue
        if current is None:
            continue
        if line.upper().startswith('UPCOMING PFL SCHEDULE'):
            current = None
            continue
        time_match = TIME_RE.search(line)
        if time_match and not current['start_local'] and not current['fights']:
            current['start_local'] = _local_time(time_match)
            continue
        bout = BOUT_RE.match(line)
        if not bout:
            continue
        names = [m for m in NAME_RE.finditer(bout.group('body'))]
        if len(names) != 2 or bout.group('body').count(' vs') != 1:
            result['reason'] = 'ambiguous_bout_line'
            result['sections'] = sections
            return result
        a, b = (_clean_name(m.group('name')) for m in names)
        if not a or not b or a.casefold() == b.casefold():
            result['reason'] = 'invalid_fighter_names'
            return result
        current['fights'].append({
            'fighter_a': a, 'fighter_b': b,
            'label': ' '.join(bout.group('label').split()),
            'position': len(current['fights']),
        })
    if not sections or any(not s['fights'] or not s['start_local'] for s in sections):
        result['reason'] = 'missing_section_time_or_fights'
        result['sections'] = sections
        return result
    total = sum(len(s['fights']) for s in sections)
    names = [frozenset((f['fighter_a'].casefold(), f['fighter_b'].casefold())) for s in sections for f in s['fights']]
    result.update(sections=sections, fights_total=total)
    if len(set(names)) != len(names):
        result['reason'] = 'duplicate_fight'
    elif result['announced_fights'] is None or result['announced_fights'] != total:
        result['reason'] = 'announced_count_mismatch'
    else:
        result.update(status='card_confirmed', reason='')
    return result

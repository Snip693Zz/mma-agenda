"""Parseur du communiqué officiel PFL « full card confirmed ».

Lecture seule : aucune écriture en base, aucune publication. Le texte doit
provenir d'une page https://pflmma.com/news/... ; toute ambiguïté produit
un statut review_required plutôt qu'une carte partielle.

Les heures sont lues dans le fuseau annoncé (CET, GST, ET, PT...), puis
converties en UTC par le planificateur. Le site public affiche l'heure de Paris.
"""
from __future__ import annotations

import re
import unicodedata
from urllib.parse import urlsplit

PFL_HOSTS = {'pflmma.com', 'www.pflmma.com'}
NEWS_PATH_RE = re.compile(r'/news/[a-z0-9-]+/?')
PARIS = 'Europe/Paris'
TIMEZONES = {
    'CET': PARIS, 'CEST': PARIS, 'GST': 'Asia/Dubai', 'UTC': 'UTC',
    'ET': 'America/New_York', 'EST': 'America/New_York', 'EDT': 'America/New_York',
    'CT': 'America/Chicago', 'CDT': 'America/Chicago',
    'MT': 'America/Denver', 'MDT': 'America/Denver',
    'PT': 'America/Los_Angeles', 'PST': 'America/Los_Angeles', 'PDT': 'America/Los_Angeles',
}
# Abréviations ambiguës : acceptées seulement si le communiqué cite un pays ou une
# ville du fuseau. GST = Gulf Standard Time (UTC+4) : Émirats arabes unis, Oman.
COUNTRY_GUARDS = {'GST': re.compile(
    r'\b(?:UAE|United\s+Arab\s+Emirates|Oman|Dubai|Abu\s+Dhabi|Sharjah|Muscat)\b', re.IGNORECASE)}
SECTION_RE = re.compile(r'^Completed\s+PFL\s+(?P<name>.+?)(?:\s+(?P<kind>Main|Preliminary|Early\s+Prelim\w*))?\s+Card\s*:?$', re.IGNORECASE)
TIME_RE = re.compile(r'(\d{1,2}):(\d{2})\s*(am|pm)\s+([A-Za-z]{2,4})\b', re.IGNORECASE)
COUNT_RE = re.compile(r'(?:In\s+a|The)\s+(\d+)-fight\s+card', re.IGNORECASE)
BOUT_RE = re.compile(r'^\*?(?P<label>[^*]+?\bBout|[^*]+?\bEvent)\s*:\*?\s*(?P<body>.+)$', re.IGNORECASE)
NAME_RE = re.compile(r'\*\*\s*(?:#\d+\s*-\s*)?(?P<name>[^*]+?)\s*(?:\(\s*)?\*\*\s*(?:\(\s*)?(?P<record>\d+-\d+(?:-\d+)?)\s*\)')
CONTINUATION_RE = re.compile(r'^(?:#\d+\s*-\s*|C\s*-\s*)?\*\*')
LABEL_TAIL_RE = re.compile(r'^(?:Bout|Event)\s*:', re.IGNORECASE)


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


def _local_time(hour: int, minute: int, meridiem: str) -> str:
    hour = hour % 12 + (12 if meridiem.lower() == 'pm' else 0)
    return f'{hour:02d}:{minute:02d}'


def parse_time_line(line: str, context: str = ''):
    """Retourne (principal, controles) ou None si la ligne n'a aucune heure.

    principal : (heure locale HH:MM, fuseau IANA, abréviation). CET/CEST est
    préféré, sinon le premier fuseau connu. Lève ValueError pour un fuseau inconnu
    (CST, IST, BST... ambigus) ou pour une abréviation ambiguë (GST) sans pays
    ni ville du fuseau cité dans `context`.
    """
    found = []
    for m in TIME_RE.finditer(line):
        abbr = m.group(4).upper()
        if abbr not in TIMEZONES:
            raise ValueError('unknown_timezone')
        guard = COUNTRY_GUARDS.get(abbr)
        if guard and not guard.search(context):
            raise ValueError('timezone_country_missing')
        found.append((_local_time(int(m.group(1)), int(m.group(2)), m.group(3)), TIMEZONES[abbr], abbr))
    if not found:
        return None
    primary = next((f for f in found if f[2] in ('CET', 'CEST')), found[0])
    return primary, [f for f in found if f is not primary]


def _join_wrapped(lines: list[str]) -> list[str]:
    joined: list[str] = []
    for line in lines:
        text = line.strip()
        if not text:
            continue
        if joined and re.search(r'\bvs\.?\s*$', joined[-1]) and CONTINUATION_RE.match(text):
            joined[-1] = joined[-1] + ' ' + text
        elif joined and LABEL_TAIL_RE.match(text) and ' vs' not in joined[-1]:
            joined[-1] = joined[-1] + ' ' + text
        else:
            joined.append(text)
    return joined


def parse_full_card(text: str, source_url: str) -> dict:
    validate_news_url(source_url)
    result = {
        'status': 'review_required', 'reason': '', 'source_url': source_url,
        'announced_fights': None, 'sections': [], 'fights_total': 0, 'time_checks': [],
        'automatic_publication': False, 'database_writes': False,
    }
    body = text or ''
    count = COUNT_RE.search(body)
    result['announced_fights'] = int(count.group(1)) if count else None
    sections: list[dict] = []
    current = None
    for line in _join_wrapped(body.splitlines()):
        header = SECTION_RE.match(line.replace('*', '').strip())
        if header:
            kind = (header.group('kind') or 'main').lower()
            current = {'kind': 'preliminary' if kind.startswith(('prelim', 'early')) else 'main',
                       'start_local': '', 'fights': []}
            sections.append(current)
            continue
        if current is None:
            continue
        if line.upper().startswith('UPCOMING PFL SCHEDULE'):
            current = None
            continue
        if not current['start_local'] and not current['fights']:
            try:
                parsed_time = parse_time_line(line, body)
            except ValueError as error:
                result['reason'] = str(error)
                result['sections'] = sections
                return result
            if parsed_time:
                (local, tz, _abbr), checks = parsed_time
                current['start_local'] = local
                if tz != PARIS:
                    current['tz'] = tz
                result['time_checks'] += [{'section': len(sections) - 1, 'local': c[0], 'tz': c[1]} for c in checks]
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

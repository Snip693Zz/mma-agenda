"""Propositions de creation d'evenements a partir d'un rapport de decouverte (simulation).

Ce module ne publie rien et n'ecrit pas en base : il produit un rapport montrant
quels evenements seraient crees (titre, date, lieu, provenance). L'ecriture des
propositions et la publication seront ajoutees dans une PR separee.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import re
from pathlib import Path

DATE_LINE = re.compile(r'^(Mon|Tue|Wed|Thu|Fri|Sat|Sun), ([A-Z][a-z]{2}) (\d{1,2})$')
MONTHS = {m: i for i, m in enumerate(['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'], 1)}
SKIP = {'buy tickets', 'view results', 'matchups', 'where to watch', 'event highlights'}
OFFICIAL_DATE_SOURCES = {'', 'jsonld', 'time_datetime', 'official_page'}
ORG_PREFIX = {'PFL': 'pfl'}


def _lines(html: str) -> list[str]:
    text = re.sub(r'<[^>]+>', '\n', html or '')
    return [re.sub(r'\s+', ' ', line).strip() for line in text.splitlines() if line.strip()]


def parse_listing(html: str) -> dict[tuple[int, int, str], str]:
    """Lieux lus sur la page de listing : cle (mois, jour, titre en minuscules)."""
    lines = _lines(html)
    places: dict[tuple[int, int, str], str] = {}
    for index, line in enumerate(lines):
        match = DATE_LINE.match(line)
        if not match or match.group(2) not in MONTHS:
            continue
        cursor = index + 1
        if cursor < len(lines) and 'card' in lines[cursor].lower():
            cursor += 1
        if cursor + 1 >= len(lines):
            continue
        title, place = lines[cursor], lines[cursor + 1]
        if DATE_LINE.match(title) or DATE_LINE.match(place) or place.lower() in SKIP:
            continue
        places.setdefault((MONTHS[match.group(2)], int(match.group(3)), title.casefold()), place)
    return places


def event_id(org: str, source_url: str) -> str:
    return f"{ORG_PREFIX[org]}-auto-{hashlib.sha256(source_url.encode('utf-8')).hexdigest()[:12]}"


def find_place(places: dict, date: str, title: str) -> str:
    day = dt.date.fromisoformat(date)
    same_day = {key[2]: place for key, place in places.items() if key[0] == day.month and key[1] == day.day}
    if title.casefold() in same_day:
        return same_day[title.casefold()]
    return next(iter(same_day.values())) if len(same_day) == 1 else ''


def resolve_date_change(current: dict, observed: dict) -> dict:
    """La date observee la plus recente remplace l'ancienne ; a egalite, on conserve l'existante."""
    if observed['date'] == current['date']:
        return current
    if observed['observed_at'] > current['observed_at']:
        return observed
    return current


def build_proposals(discovery: dict, listing_html: str, existing: list[dict], org: str, today: str, observed_at: str) -> dict:
    places = parse_listing(listing_html)
    known_urls = {(e.get('url') or '').rstrip('/') for e in existing} | {(e.get('official_card_url') or '').rstrip('/') for e in existing}
    known_days = {e.get('event_date') for e in existing if e.get('org') == org}
    proposals, skipped = [], []
    for item in discovery.get('candidates', []):
        meta = item.get('metadata') or {}
        url = (item.get('source_url') or '').rstrip('/')
        if item.get('proposal') != 'new_candidate':
            continue
        title, date = (meta.get('title') or '').strip(), meta.get('date') or ''
        if not title or not date:
            skipped.append({'source_url': url, 'reason': 'titre_ou_date_manquant'})
            continue
        if date < today:
            skipped.append({'source_url': url, 'reason': 'date_passee'})
            continue
        if url in known_urls or date in known_days:
            skipped.append({'source_url': url, 'reason': 'doublon_a_revoir'})
            continue
        place = find_place(places, date, title)
        provisional = (meta.get('date_source') or '') not in OFFICIAL_DATE_SOURCES
        proposals.append({
            'kind': 'create_event', 'org': org, 'event_id': event_id(org, url), 'source_url': url,
            'source_kind': 'official', 'title': title, 'date': date,
            'place': place or 'Lieu à confirmer', 'start_at': meta.get('start_at') or '',
            'date_status': 'provisional' if provisional else 'official',
            'evidence': {'listing_place_found': bool(place), 'date_source': meta.get('date_source') or 'official_page', 'observed_at': observed_at},
        })
    return {'mode': 'create_event_proposal_report', 'org': org, 'as_of': today, 'database_writes': False,
            'automatic_publication': False, 'proposals': proposals, 'skipped': skipped,
            'summary': {'proposals': len(proposals), 'skipped': len(skipped)}}


def main() -> int:
    parser = argparse.ArgumentParser(description='Simulation de creation d evenements')
    parser.add_argument('--org', default='PFL')
    parser.add_argument('--discovery', required=True)
    parser.add_argument('--listing-html', required=True)
    parser.add_argument('--existing-json', required=True, help='JSON liste des evenements deja en base')
    parser.add_argument('--output', default='reports/create-event-proposals.json')
    parser.add_argument('--as-of', default=dt.date.today().isoformat())
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    report = build_proposals(
        json.loads(Path(args.discovery).read_text(encoding='utf-8')),
        Path(args.listing_html).read_text(encoding='utf-8'),
        json.loads(Path(args.existing_json).read_text(encoding='utf-8')),
        args.org, args.as_of, now)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['summary'], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

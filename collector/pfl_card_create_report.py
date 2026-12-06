"""Rapport de creation de cartes PFL (lecture seule).

Pour chaque evenement PFL a venir sans carte active, lit la carte rendue par le navigateur (rapport
``pfl_browser_discovery``), en extrait sections, heures, combats, noms complets et palmares, et ecrit un rapport.
Aucune ecriture en base, aucune publication : l'enregistrement fera l'objet d'une etape separee.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

try:
    from .create_event_proposals import normalize_url
    from .pfl_card_sections import parse_card_sections
    from .pfl_update_event_run import supabase_client
    from .update_event_proposals import _index
except ImportError:
    from create_event_proposals import normalize_url
    from pfl_card_sections import parse_card_sections
    from pfl_update_event_run import supabase_client
    from update_event_proposals import _index

ORG = 'PFL'
EVENT_COLUMNS = 'id,org,url,official_card_url,event_date,official'


def _summary(sections: list[dict]) -> list[dict]:
    return [{'kind': s['kind'], 'position': s['position'], 'name': s['name'], 'start_at': s['start_at'],
             'fights': len(s['fights'])} for s in sections]


def build_report(discovery: dict, events: list[dict], active_event_ids, today: str, generated_at: str) -> dict:
    by_url = _index(events, ORG)
    active = set(active_event_ids)
    targets = {e['id']: e for e in events
               if e.get('org') == ORG and e.get('id') and str(e.get('event_date') or '') >= today and e['id'] not in active}
    entries: dict[str, dict] = {}
    for item in discovery.get('candidates', []):
        url = (item.get('source_url') or '').rstrip('/')
        matches = by_url.get(normalize_url(url)) or {}
        if len(matches) != 1:
            continue
        event = next(iter(matches.values()))
        if event['id'] not in targets:
            continue
        known = entries.get(event['id'])
        if known is not None:
            known['warnings'].append('duplicate_candidate')
            continue
        card = parse_card_sections(item.get('card_html') or '', url, event['event_date'], item.get('page_html') or '')
        entries[event['id']] = {
            'event_id': event['id'], 'event_date': event['event_date'], 'source_url': url,
            'status': card['status'], 'reason': card['reason'], 'warnings': list(card['warnings']),
            'headings': card['headings'], 'row_count': card['row_count'],
            'sections_summary': _summary(card['sections']), 'sections': card['sections'],
        }
    for event_id, event in targets.items():
        if event_id not in entries:
            entries[event_id] = {'event_id': event_id, 'event_date': event['event_date'], 'source_url': event.get('url') or '',
                                 'status': 'no_candidate', 'reason': 'aucune_page_candidate_avec_carte', 'warnings': [],
                                 'headings': [], 'row_count': 0, 'sections_summary': [], 'sections': []}
    ordered = sorted(entries.values(), key=lambda e: (e['event_date'], e['event_id']))
    count = lambda status: sum(1 for e in ordered if e['status'] == status)
    return {'mode': 'pfl_card_create_report', 'org': ORG, 'as_of': today, 'generated_at': generated_at,
            'database_writes': False, 'automatic_publication': False, 'events': ordered,
            'summary': {'events_without_card': len(ordered), 'card_candidate': count('card_candidate'),
                        'blocked': count('blocked'), 'no_candidate': count('no_candidate')}}


def _record(record, nc) -> str:
    if not record:
        return '?'
    return f'{record}, {nc} NC' if nc else record


def log_lines(report: dict) -> list[str]:
    lines: list[str] = []
    for entry in report['events']:
        lines.append(f"EVENT {entry['event_id']} {entry['event_date']} status={entry['status']} reason={entry['reason'] or '-'} "
                     f"rows={entry['row_count']} warnings={','.join(entry['warnings']) or '-'}")
        for heading in entry['headings']:
            lines.append(f'  TITRE {heading}')
        for section in entry['sections']:
            lines.append(f"  SECTION {section['name']} position={section['position']} {section['start_local']} {section['tz']} "
                         f"-> {section['start_at']} combats={len(section['fights'])}"
                         f"{' heure_probable' if section.get('start_probable') else ''}")
            for fight in section['fights']:
                lines.append(f"    {fight['position'] + 1}. {fight['fighter_a']} ({_record(fight['record_a'], fight['nc_a'])}) vs "
                             f"{fight['fighter_b']} ({_record(fight['record_b'], fight['nc_b'])}) | {fight['weight_class'] or '?'}"
                             f" | {fight.get('fighter_a_url') or '?'} | {fight.get('fighter_b_url') or '?'}")
    return lines


def main() -> int:
    parser = argparse.ArgumentParser(description='Rapport de creation de cartes PFL (lecture seule)')
    parser.add_argument('--discovery', default='reports/pfl-browser-discovery.json')
    parser.add_argument('--output', default='reports/pfl-card-create-report.json')
    args = parser.parse_args()
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    now = dt.datetime.now(dt.timezone.utc)
    try:
        discovery = json.loads(Path(args.discovery).read_text(encoding='utf-8'))
        client = supabase_client()
        events = client.table('events').select(EVENT_COLUMNS).eq('org', ORG).execute().data or []
        cards = client.table('event_cards').select('event_id').eq('is_active', True).execute().data or []
    except (OSError, ValueError, RuntimeError) as error:
        target.write_text(json.dumps({'mode': 'pfl_card_create_report', 'status': 'stopped', 'reason': str(error)},
                                     ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'status': 'stopped', 'reason': str(error)}, ensure_ascii=False))
        return 1
    report = build_report(discovery, events, [c['event_id'] for c in cards], now.date().isoformat(), now.isoformat())
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    lines = log_lines(report)
    print('\n'.join(lines))
    summary_path = os.environ.get('GITHUB_STEP_SUMMARY')
    if summary_path and lines:
        with open(summary_path, 'a', encoding='utf-8') as handle:
            handle.write('## Rapport de cartes PFL\n\n```\n' + '\n'.join(lines) + '\n```\n')
    print(json.dumps(report['summary'], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

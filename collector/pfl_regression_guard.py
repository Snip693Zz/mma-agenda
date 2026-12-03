"""Garde de régression PFL : un rapport vide pour un événement à venir doit échouer.

Lecture seule : compare le rapport de réconciliation au nombre de combats
actifs en base. Aucune écriture, aucune publication.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
from pathlib import Path


def find_regressions(report: dict, events: list[dict], cards: list[dict], fights: list[dict], today: str) -> list[dict]:
    """Événements à venir qui ont des combats actifs en base mais 0 combat observé."""
    reported = {entry.get('event_id'): entry for entry in report.get('reports', [])}
    regressions = []
    for event in events:
        event_id = event.get('id')
        event_date = str(event.get('event_date') or event.get('date') or '')
        if not event_id or event_date < today:
            continue
        active = {c['position'] for c in cards if c.get('event_id') == event_id and c.get('is_active') is True}
        stored = sum(1 for f in fights if f.get('event_id') == event_id and f.get('card_position') in active)
        if stored == 0:
            continue
        entry = reported.get(event_id)
        observed = len((entry or {}).get('observed_fights') or [])
        if observed == 0:
            regressions.append({
                'event_id': event_id,
                'event_date': event_date,
                'stored_active_fights': stored,
                'observed_fights': 0,
                'reason': 'event_not_reported' if entry is None else 'source_returned_no_fights',
            })
    return regressions


def main() -> int:
    from supabase import create_client

    report = json.loads(Path(os.environ.get('PFL_REPORT', 'reports/pfl-reconciliation.json')).read_text(encoding='utf-8'))
    client = create_client(os.environ['SUPABASE_URL'], os.environ['SUPABASE_SERVICE_ROLE_KEY'])
    events = client.table('events').select('id,event_date').eq('org', 'PFL').execute().data or []
    ids = [event['id'] for event in events]
    cards = client.table('event_cards').select('event_id,position,is_active').in_('event_id', ids).execute().data or [] if ids else []
    fights = client.table('fights').select('event_id,card_position').in_('event_id', ids).execute().data or [] if ids else []
    today = dt.datetime.now(dt.timezone.utc).date().isoformat()
    regressions = find_regressions(report, events, cards, fights, today)
    print(json.dumps({'regressions': regressions}, ensure_ascii=False))
    if regressions:
        print('ECHEC : la source ne renvoie plus les combats d\'un événement à venir.', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

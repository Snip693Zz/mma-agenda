'''Exécution du pilote : au plus quatre appels REST, puis rapport JSON. Aucune base de données n'est touchée.'''
import argparse
import datetime as dt
import json
import os
import re
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from . import adapter
from .client import ApiError, Client, MAX_CALLS
from .report import build_report

FATAL = {'unauthorized', 'forbidden', 'rate_limited', 'redirect_not_followed', 'call_budget_exhausted', 'missing_api_key'}


def _page(payload):
    pagination = (payload.get('meta') or {}).get('pagination') or {}
    cursor = pagination.get('next_cursor')
    return bool(pagination.get('has_more')) and isinstance(cursor, str) and bool(cursor), cursor


def _items(payload, state, path):
    data = payload.get('data')
    if not isinstance(data, list):
        state['errors'].append({'path': path, 'code': 'invalid_data'})
        return []
    return data


def pick_targets(observations, changes, new_ids, today, existing_ids=()):
    """Sélectionne un échantillon de cartes existantes et nouvelles sous le même budget."""
    by_id = {str(o['provider_event_id']): o for o in observations}
    existing_ids, new_ids = set(map(str, existing_ids)), set(map(str, new_ids))
    ok = lambda i: i in by_id and by_id[i]['date'] >= today and by_id[i].get('provider_status') not in adapter.CLOSED
    changed_existing = sorted((i for i, r in changes.items() if r['card_affecting'] and i in existing_ids and ok(i)),
                              key=lambda i: changes[i]['last_observed_at'] or '', reverse=True)
    changed_new = sorted((i for i, r in changes.items() if r['card_affecting'] and i in new_ids and ok(i)),
                         key=lambda i: changes[i]['last_observed_at'] or '', reverse=True)
    # Les événements ayant déjà un changement non lié à la carte (horaire, lieu, etc.)
    # ne servent pas d'échantillon de secours : on réserve les appels aux cartes sans changement.
    existing = sorted((i for i in existing_ids if i not in changes and ok(i)), key=lambda i: by_id[i]['date'])
    fresh = sorted((i for i in new_ids if i not in changes and ok(i)), key=lambda i: by_id[i]['date'])

    # Réserver en priorité un appel à un événement déjà rapproché, puis un à un nouveau candidat.
    # Les changements de carte restent prioritaires à l'intérieur de chaque catégorie.
    selected = []
    first_existing = (changed_existing[0], 'card_change') if changed_existing else ((existing[0], 'existing_sample') if existing else None)
    first_new = (changed_new[0], 'card_change') if changed_new else ((fresh[0], 'new_event') if fresh else None)
    for target in (first_existing, first_new):
        if target and target[0] not in {i for i, _ in selected}:
            selected.append(target)

    remaining = sorted(
        ((i, 'card_change') for i in changes if changes[i].get('card_affecting') and i in existing_ids | new_ids and ok(i) and i not in {x for x, _ in selected}),
        key=lambda item: changes[item[0]]['last_observed_at'] or '', reverse=True)
    remaining += [(i, 'existing_sample') for i in existing if i not in {x for x, _ in selected}]
    remaining += [(i, 'new_event') for i in fresh if i not in {x for x, _ in selected}]
    return selected + remaining


def collect(client, since, baseline, today):
    from collector.v2 import refine
    collection_started_at = dt.datetime.now(dt.timezone.utc).isoformat()
    collection_id = 'ufcalendar-rest-' + uuid.uuid4().hex
    state = {'errors': [], 'truncated': [], 'not_fetched': [], 'fatal': None, 'pages': {'changes': 0, 'events': 0}}
    data = {'changes': [], 'events': []}
    cursors = {}

    def call(path, params, kind):
        if state['fatal']:
            return None
        try:
            payload = client.get(path, params)
        except ApiError as error:
            state['errors'].append({'path': path, 'code': error.code, 'status': error.status, 'retry_after': error.retry_after, 'detail': error.message})
            if error.code in FATAL:
                state['fatal'] = error.code
            return None
        state['pages'][kind] += 1
        data[kind].extend(_items(payload, state, path))
        more, cursors[kind] = _page(payload)
        if not more:
            cursors[kind] = None
        return payload

    call('/v1/changes', {'since': since, 'limit': 100}, 'changes')
    call('/v1/events', {'limit': 100}, 'events')
    cards = {}

    def analyse():
        obs, rejected, orgs, dup = adapter.collect_events(data['events'])
        changes, merges, skipped = adapter.summarize_changes(data['changes'], data['events'])
        relations, relations_skipped = adapter.build_relation_observations(data['changes'], collection_id)
        return obs, rejected, orgs, dup, changes, merges, skipped, relations, relations_skipped

    obs, rejected, orgs, dup, changes, merges, skipped, relations, relations_skipped = analyse()
    groups = refine({'as_of': today, 'sources': [], 'candidates': obs, 'review': []}, baseline)['events']
    new_ids = {str(o['provider_event_id']) for g in groups if g['proposal'] == 'new_candidate' for o in g['observations']}
    existing_ids = {str(o['provider_event_id']) for g in groups if g['proposal'] == 'existing_review_only' for o in g['observations']}
    for eid, reason in pick_targets(obs, changes, new_ids, today, existing_ids):
        if state['fatal'] or client.remaining_calls <= 0 or not re.fullmatch(r'[A-Za-z0-9_-]+', eid):
            state['not_fetched'].append({'provider_event_id': eid, 'reason': 'call_budget' if client.remaining_calls <= 0 else 'unsafe_id' if state['fatal'] is None else state['fatal'], 'wanted_for': reason})
            continue
        try:
            payload = client.get('/v1/events/' + eid, None)
        except ApiError as error:
            state['errors'].append({'path': '/v1/events/{id}', 'code': error.code, 'status': error.status, 'provider_event_id': eid})
            if error.code in FATAL:
                state['fatal'] = error.code
            continue
        cards[eid] = {**adapter.parse_card(payload, merges), 'provider_event_id': eid, 'wanted_for': reason}
    for kind, path in (('changes', '/v1/changes'), ('events', '/v1/events')):
        if cursors.get(kind) and not state['fatal'] and client.remaining_calls > 0:
            call(path, {'since': since, 'limit': 100, 'cursor': cursors[kind]} if kind == 'changes' else {'limit': 100, 'cursor': cursors[kind]}, kind)
        if cursors.get(kind):
            state['truncated'].append({'feed': kind, 'reason': 'call_budget' if client.remaining_calls <= 0 else state['fatal'] or 'not_requested'})
    obs, rejected, orgs, dup, changes, merges, skipped, relations, relations_skipped = analyse()
    return dict(observations=obs, rejected=rejected, orgs=orgs, duplicates=dup, changes=changes, merges=merges, skipped_changes=skipped, entity_relation_observations=relations, entity_relation_skipped=relations_skipped, relation_collection_id=collection_id, collection_started_at=collection_started_at, cards=cards, state=state)


def main(argv=None, env=None, opener=None, sleep=None, out=print):
    env = os.environ if env is None else env
    today = dt.datetime.now(ZoneInfo('Europe/Paris')).date()
    parser = argparse.ArgumentParser(description='Pilote UFCalendar REST, rapport seul')
    parser.add_argument('--baseline', default='mma-data.json')
    parser.add_argument('--output', default='reports/ufcalendar-report.json')
    parser.add_argument('--since', default=(today - dt.timedelta(days=7)).isoformat())
    parser.add_argument('--as-of', default=today.isoformat())
    parser.add_argument('--max-calls', type=int, default=MAX_CALLS)
    args = parser.parse_args(argv)
    if not 1 <= args.max_calls <= MAX_CALLS:
        parser.error('max-calls doit être compris entre 1 et %d' % MAX_CALLS)
    key = env.get('UFCALENDAR_API_KEY')
    if not key:
        out('UFCALENDAR_API_KEY absente : aucun appel réseau effectué.')
        return 3
    destination = Path(args.output)
    if destination.resolve() == Path(args.baseline).resolve():
        parser.error('Le rapport ne doit pas remplacer la base de référence')
    baseline = json.loads(Path(args.baseline).read_text(encoding='utf-8'))['events']
    extra = {'opener': opener} if opener else {}
    if sleep:
        extra['sleep'] = sleep
    client = Client(key, args.max_calls, **extra)
    result = collect(client, args.since, baseline, dt.date.fromisoformat(args.as_of).isoformat())
    observed_at = dt.datetime.now(dt.timezone.utc).isoformat()
    report = build_report(**result, baseline=baseline, today=args.as_of, since=args.since, calls=client.calls, call_cap=args.max_calls, observed_at=observed_at)
    report['generated_at'] = observed_at
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if key in text:
        raise RuntimeError('Fuite de clé détectée : rapport non écrit')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding='utf-8')
    out(json.dumps({'report': str(destination), 'calls_made': len(client.calls), 'event_groups': len(report['events']), 'errors': len(result['state']['errors'])}, ensure_ascii=False))
    return 1 if result['state']['fatal'] else 0

'''Exécution du pilote : appels REST plafonnés (4 par défaut, 16 au maximum), puis rapport JSON. Aucune base de données n'est touchée.'''
import argparse
import datetime as dt
import json
import os
import re
import uuid
from pathlib import Path
from zoneinfo import ZoneInfo

from . import adapter
from .client import ApiError, Client, DEFAULT_CALLS, MAX_CALLS, NOT_MODIFIED, QUOTA_RESERVE
from .report import build_report

FATAL = {'unauthorized', 'forbidden', 'rate_limited', 'redirect_not_followed', 'missing_api_key'}
# Arrêts volontaires : ce qui manque est signalé, sans compter comme une erreur.
STOPS = {'call_budget_exhausted': 'call_budget', 'quota_reserve': 'quota_reserve'}
UNREADABLE = {'invalid_json', 'invalid_response', 'response_too_large', 'invalid_data'}


def _page(payload):
    '''Renvoie (curseur suivant, motif de troncature). (None, None) signifie que la liste est terminée.'''
    meta = payload.get('meta')
    pagination = meta.get('pagination') if isinstance(meta, dict) else None
    if not isinstance(pagination, dict) or not isinstance(pagination.get('has_more'), bool):
        return None, 'pagination_unknown'
    if not pagination['has_more']:
        return None, None
    cursor = pagination.get('next_cursor')
    if not isinstance(cursor, str) or not cursor:
        return None, 'missing_cursor'
    return cursor, None


def card_state(payload, card):
    data = payload.get('data')
    rows = data.get('card') if isinstance(data, dict) else None
    if not isinstance(rows, list):
        return {'state': 'unreadable', 'reason': 'card_absent'}
    if not rows:
        return {'state': 'empty'}
    if not card['bouts']:
        return {'state': 'unreadable', 'reason': 'no_readable_bout'}
    if card['unresolved']:
        return {'state': 'fetched', 'reason': 'unresolved_bouts'}
    return {'state': 'fetched'}


def collection_status(feeds, items, card_states, errors, rejected, skipped_changes):
    '''complete, partial, empty ou failed, dans le seul périmètre du pilote (à venir, UFC et PFL).'''
    if all(f['state'] in ('error', 'unreadable', 'not_requested') for f in feeds.values()):
        return 'failed'
    unreadable_items = rejected or skipped_changes.get('malformed') or skipped_changes.get('no_event')
    lists_complete = all(f['state'] == 'complete' for f in feeds.values())
    cards_complete = all(
        (c['state'] in ('fetched', 'empty') and 'reason' not in c) or c.get('reason') == 'closed_or_past'
        for c in card_states.values())
    if not (lists_complete and cards_complete) or errors or unreadable_items:
        return 'partial'
    return 'complete' if any(items.values()) else 'empty'


def pick_targets(observations, changes, new_ids, today, existing_ids=()):
    """Sélectionne un échantillon de cartes existantes et nouvelles sous le même budget."""
    by_id = {str(o['provider_event_id']): o for o in observations}
    existing_ids, new_ids = set(map(str, existing_ids)), set(map(str, new_ids))
    ok = lambda i: i in by_id and by_id[i]['date'] >= today and by_id[i].get('provider_status') not in adapter.CLOSED
    def change_priority(event_id):
        kinds = set(changes[event_id].get('kinds') or ())
        if kinds.intersection({'fight-added', 'opponent-changed'}):
            return 0
        if 'fight-reinstated' in kinds:
            return 1
        if 'fight-cancelled' in kinds:
            return 2
        return 3

    def change_sort_key(event_id):
        observed_at = adapter.parse_instant(changes[event_id].get('last_observed_at'))
        # Priorité métier d'abord ; à priorité égale, le changement le plus récent.
        return (change_priority(event_id), -observed_at.timestamp() if observed_at else float('inf'), event_id)

    changed_existing = sorted((i for i, r in changes.items() if r['card_affecting'] and i in existing_ids and ok(i)),
                              key=change_sort_key)
    changed_new = sorted((i for i, r in changes.items() if r['card_affecting'] and i in new_ids and ok(i)),
                         key=change_sort_key)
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
        key=lambda item: change_sort_key(item[0]))
    remaining += [(i, 'existing_sample') for i in existing if i not in {x for x, _ in selected}]
    remaining += [(i, 'new_event') for i in fresh if i not in {x for x, _ in selected}]
    targets = selected + remaining
    # En dernier : toutes les autres cartes à venir, pour que rien ne soit omis sans le signaler.
    chosen = {i for i, _ in targets}
    targets += [(i, 'upcoming_sample') for i in sorted(by_id, key=lambda i: by_id[i]['date']) if i not in chosen and ok(i)]
    return targets


def collect(client, since, baseline, today):
    from collector.v2 import refine
    collection_started_at = dt.datetime.now(dt.timezone.utc).isoformat()
    collection_id = str(uuid.uuid4())
    state = {'errors': [], 'truncated': [], 'not_fetched': [], 'fatal': None, 'pages': {'changes': 0, 'events': 0}}
    data = {'changes': [], 'events': []}
    params = {'changes': {'since': since, 'limit': 100}, 'events': {'limit': 100}}
    feeds, cursors = {}, {}

    def read_page(kind, cursor=None):
        '''Lit une page et renvoie le motif qui empêche de terminer la liste, ou None.'''
        path = '/v1/' + kind
        if state['fatal'] or client.stop_reason():
            return state['fatal'] or client.stop_reason()
        try:
            payload = client.get(path, {**params[kind], 'cursor': cursor})
        except ApiError as error:
            if error.code in STOPS:
                return STOPS[error.code]
            state['errors'].append({'path': path, 'code': error.code, 'status': error.status, 'retry_after': error.retry_after, 'detail': error.message})
            if error.code in FATAL:
                state['fatal'] = error.code
            return error.code
        if payload is NOT_MODIFIED:
            return 'not_modified'
        items = payload.get('data')
        if not isinstance(items, list):
            state['errors'].append({'path': path, 'code': 'invalid_data'})
            return 'invalid_data'
        state['pages'][kind] += 1
        data[kind].extend(items)
        cursors[kind], reason = _page(payload)
        return reason

    # Première page de chaque liste, puis les pages suivantes (événements d'abord), avant toute carte.
    reasons = {kind: read_page(kind) for kind in ('changes', 'events')}
    for kind in ('events', 'changes'):
        seen = set()
        while reasons[kind] is None and cursors.get(kind):
            if cursors[kind] in seen:
                reasons[kind] = 'repeated_cursor'
                break
            seen.add(cursors[kind])
            reasons[kind] = read_page(kind, cursors[kind])
    for kind in ('changes', 'events'):
        reason, pages = reasons[kind], state['pages'][kind]
        if reason is None:
            feeds[kind] = {'state': 'complete', 'pages': pages}
            continue
        if pages:
            name = 'truncated'
            state['truncated'].append({'feed': kind, 'reason': reason})
        elif reason == 'not_modified':
            name = 'not_modified'
        elif reason in UNREADABLE:
            name = 'unreadable'
        elif reason in STOPS.values() or not any(e['path'] == '/v1/' + kind for e in state['errors']):
            name = 'not_requested'
        else:
            name = 'error'
        feeds[kind] = {'state': name, 'pages': pages, 'reason': reason}

    obs, rejected, orgs, dup = adapter.collect_events(data['events'])
    changes, merges, skipped = adapter.summarize_changes(data['changes'], data['events'])
    relations, relations_skipped = adapter.build_relation_observations(data['changes'], collection_id)
    groups = refine({'as_of': today, 'sources': [], 'candidates': obs, 'review': []}, baseline)['events']
    new_ids = {str(o['provider_event_id']) for g in groups if g['proposal'] == 'new_candidate' for o in g['observations']}
    existing_ids = {str(o['provider_event_id']) for g in groups if g['proposal'] == 'existing_review_only' for o in g['observations']}
    cards, card_states = {}, {}

    def skip(eid, reason, wanted_for):
        state['not_fetched'].append({'provider_event_id': eid, 'reason': reason, 'wanted_for': wanted_for})
        card_states[eid] = {'state': 'not_requested', 'reason': reason}

    for eid, wanted_for in pick_targets(obs, changes, new_ids, today, existing_ids):
        blocked = state['fatal'] or client.stop_reason()
        if not re.fullmatch(r'[A-Za-z0-9_-]+', eid):
            blocked = 'unsafe_id'
        if blocked:
            skip(eid, blocked, wanted_for)
            continue
        try:
            payload = client.get('/v1/events/' + eid, None)
        except ApiError as error:
            if error.code in STOPS:
                skip(eid, STOPS[error.code], wanted_for)
                continue
            state['errors'].append({'path': '/v1/events/{id}', 'code': error.code, 'status': error.status, 'provider_event_id': eid})
            if error.code in FATAL:
                state['fatal'] = error.code
            card_states[eid] = {'state': 'unreadable' if error.code in UNREADABLE else 'error', 'reason': error.code}
            continue
        if payload is NOT_MODIFIED:
            card_states[eid] = {'state': 'not_modified'}
            continue
        cards[eid] = {**adapter.parse_card(payload, merges), 'provider_event_id': eid, 'wanted_for': wanted_for}
        card_states[eid] = card_state(payload, cards[eid])
    for observation in obs:
        card_states.setdefault(str(observation['provider_event_id']), {'state': 'not_requested', 'reason': 'closed_or_past'})

    state['feeds'], state['card_states'] = feeds, card_states
    state['quota'] = {**client.quota, 'reserve': client.quota_reserve}
    state['status'] = collection_status(feeds, data, card_states, state['errors'], rejected, skipped)
    return dict(observations=obs, rejected=rejected, orgs=orgs, duplicates=dup, changes=changes, merges=merges, skipped_changes=skipped, entity_relation_observations=relations, entity_relation_skipped=relations_skipped, relation_collection_id=collection_id, collection_started_at=collection_started_at, cards=cards, state=state)


def main(argv=None, env=None, opener=None, sleep=None, out=print):
    env = os.environ if env is None else env
    today = dt.datetime.now(ZoneInfo('Europe/Paris')).date()
    parser = argparse.ArgumentParser(description='Pilote UFCalendar REST, rapport seul')
    parser.add_argument('--baseline', default='mma-data.json')
    parser.add_argument('--output', default='reports/ufcalendar-report.json')
    parser.add_argument('--since', default=(today - dt.timedelta(days=7)).isoformat())
    parser.add_argument('--as-of', default=today.isoformat())
    parser.add_argument('--max-calls', type=int, default=DEFAULT_CALLS)
    parser.add_argument('--quota-reserve', type=int, default=QUOTA_RESERVE)
    args = parser.parse_args(argv)
    if not 1 <= args.max_calls <= MAX_CALLS:
        parser.error('max-calls doit être compris entre 1 et %d' % MAX_CALLS)
    if args.quota_reserve < 0:
        parser.error('quota-reserve doit être positif ou nul')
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
    client = Client(key, args.max_calls, quota_reserve=args.quota_reserve, **extra)
    result = collect(client, args.since, baseline, dt.date.fromisoformat(args.as_of).isoformat())
    observed_at = dt.datetime.now(dt.timezone.utc).isoformat()
    report = build_report(**result, baseline=baseline, today=args.as_of, since=args.since, calls=client.calls, call_cap=args.max_calls, observed_at=observed_at)
    report['generated_at'] = observed_at
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if key in text:
        raise RuntimeError('Fuite de clé détectée : rapport non écrit')
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding='utf-8')
    out(json.dumps({
        'report': str(destination),
        'calls_made': len(client.calls),
        'event_groups': len(report['events']),
        'fight_records': report['ufcalendar']['summary']['fight_records'],
        'canonical_observations': report['ufcalendar']['summary']['canonical_observations'],
        'unmapped_observations': report['ufcalendar']['summary']['unmapped_observations'],
        'errors': len(result['state']['errors']),
        'collection_status': result['state']['status'],
    }, ensure_ascii=False))
    status = result['state']['status']
    if status in ('partial', 'failed'):
        out('::%s::Collecte UFCalendar %s : voir feeds, truncated et card_states dans le rapport.'
            % (('error', 'en échec') if status == 'failed' else ('warning', 'partielle')))
    return 1 if status == 'failed' or result['state']['fatal'] else 0

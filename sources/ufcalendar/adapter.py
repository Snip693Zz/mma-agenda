'''Conversion des réponses UFCalendar vers le format commun de collector/v2.py.

Toutes les données restent secondaires. Aucune section, aucun horaire individuel et aucune URL
publique ne sont déduits : ce qui n'est pas fourni par l'API reste vide ou non résolu.
'''
import datetime as dt
import re
from zoneinfo import ZoneInfo

API = 'https://api.ufcalendar.com'
ADMISSIBLE = {'ufc': 'UFC', 'pfl': 'PFL'}
EXCLUDED = frozenset({'bkfc', 'rizin'})
PENDING = frozenset({'oktagon', 'ksw'})
CLOSED = frozenset({'cancelled', 'completed'})


def classify_org(slug):
    value = str(slug or '').strip().lower()
    return 'admissible' if value in ADMISSIBLE else 'excluded' if value in EXCLUDED else 'pending' if value in PENDING else 'unknown'


def ident(value):
    if isinstance(value, dict):
        value = value.get('id')
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    return str(value).strip() or None


def parse_instant(value):
    if not isinstance(value, str):
        return None
    try:
        instant = dt.datetime.fromisoformat(value.replace('Z', '+00:00'))
    except ValueError:
        return None
    return instant if instant.tzinfo else None


def local_date(instant, tz):
    try:
        return instant.astimezone(ZoneInfo(tz)).date().isoformat()
    except (TypeError, ValueError, KeyError, OSError):
        return None


def _place(event):
    venue = event.get('venue')
    if isinstance(venue, dict):
        return ', '.join(str(venue[k]).strip() for k in ('name', 'city') if venue.get(k)) or None
    return (venue.strip() or None) if isinstance(venue, str) else None


def event_observation(event):
    '''Retourne (observation, None) ou (None, motif).'''
    if not isinstance(event, dict):
        return None, 'malformed'
    org_class = classify_org(event.get('org'))
    if org_class != 'admissible':
        return None, 'org_' + org_class
    pid = event.get('id')
    if not ident(pid) or isinstance(pid, dict):
        return None, 'missing_id'
    title = str(event.get('title') or '').strip()
    if not title:
        return None, 'missing_title'
    instant = parse_instant(event.get('starts_at'))
    if not instant:
        return None, 'missing_or_invalid_start'
    date = local_date(instant, event.get('tz'))
    if not date:
        return None, 'missing_or_invalid_timezone'
    org = ADMISSIBLE[str(event['org']).strip().lower()]
    shown = title if re.search(r'(?<![A-Za-z0-9])' + org + r'(?![A-Za-z0-9])', title, re.I) else org + ' ' + title
    return {
        'org': org, 'title': shown, 'date': date, 'place': _place(event),
        'source_url': '%s/v1/events/%s' % (API, ident(pid)), 'source_kind': 'secondary', 'method': 'ufcalendar_rest',
        'raw_date': event['starts_at'], 'start_at_utc': instant.astimezone(dt.timezone.utc).isoformat(),
        'provider': 'ufcalendar', 'provider_event_id': pid, 'provider_slug': event.get('slug'),
        'provider_org': str(event['org']).strip().lower(), 'provider_status': event.get('status'),
        'provider_tz': event.get('tz'), 'provider_title': title, 'title_org_prefixed': shown != title,
    }, None


def collect_events(items):
    '''Dédoublonne par identifiant fournisseur et applique le filtre d'organisation avant tout rapprochement.'''
    observations, rejected, orgs, seen, duplicates = [], [], {}, set(), 0
    for item in items:
        if isinstance(item, dict):
            key = str(item.get('org') or '').strip().lower() or 'unknown'
            orgs[key] = orgs.get(key, 0) + 1
        observation, reason = event_observation(item)
        if reason:
            if reason.startswith('org_'):
                continue
            rejected.append({'reason': reason, 'provider_event_id': item.get('id') if isinstance(item, dict) else None})
            continue
        pid = ident(observation['provider_event_id'])
        if pid in seen:
            duplicates += 1
            continue
        seen.add(pid)
        observations.append(observation)
    return observations, rejected, orgs, duplicates


def _compact(value):
    if isinstance(value, dict):
        return {k: value[k] for k in ('id', 'name', 'starts_at', 'date', 'status', 'section') if k in value}
    return value if isinstance(value, (int, float, bool)) or value is None else str(value)[:80]


def _change_date(value, zone):
    if isinstance(value, dict):
        zone = value.get('tz') or zone
        value = value.get('starts_at') or value.get('date')
    if isinstance(value, str):
        try:
            date = dt.date.fromisoformat(value)
            if date.isoformat() == value:
                return value
        except ValueError:
            pass
    instant = parse_instant(value)
    return local_date(instant, zone) if instant else None


def summarize_changes(entries):
    '''Regroupe les changements par événement, afin de ne télécharger qu'une fois la carte d'un événement.'''
    events, merges, skipped = {}, {}, {'malformed': 0, 'no_event': 0, 'org_not_admissible': 0, 'merge_org_not_admissible': 0}
    for index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            skipped['malformed'] += 1
            continue
        kind = str(entry.get('kind') or '').lower().replace('_', '-')
        event = entry.get('event')
        org = entry.get('org') or (event.get('org') if isinstance(event, dict) else None)
        org_class = classify_org(org) if org else 'undetermined'
        if 'merge' in kind and org_class == 'admissible':
            before, after = ident(entry.get('before')), ident(entry.get('after'))
            if before and after and before != after:
                merges[before] = after
        elif 'merge' in kind:
            skipped['merge_org_not_admissible'] += 1
        eid = ident(entry.get('event_id')) or ident(event)
        if not eid:
            skipped['no_event'] += 1
            continue
        if org_class not in ('admissible', 'undetermined'):
            skipped['org_not_admissible'] += 1
            continue
        at = entry.get('observed_at') if isinstance(entry.get('observed_at'), str) else None
        rec = events.setdefault(eid, {'provider_event_id': eid, 'count': 0, 'kinds': set(), 'first_observed_at': None,
                                      'last_observed_at': None, 'status_trail': [], 'card_affecting': False, 'date_changed': False, 'entries': []})
        rec['count'] += 1
        rec['kinds'].add(kind)
        if at:
            rec['first_observed_at'] = min(filter(None, [rec['first_observed_at'], at]))
            rec['last_observed_at'] = max(filter(None, [rec['last_observed_at'], at]))
        if any(w in kind for w in ('fight', 'bout', 'opponent', 'swap', 'card', 'order')):
            rec['card_affecting'] = True
        if any(w in kind for w in ('date', 'resched', 'moved')):
            rec['date_changed'] = True
        if kind in ('fight-cancelled', 'fight-reinstated'):
            rec.setdefault('fight_status_changes', []).append({
                'kind': kind, 'at': at, 'provider_fight_id': ident(entry.get('fight_id')),
                'status': kind.removeprefix('fight-'),
            })
        if kind == 'time-changed':
            zone = entry.get('tz') or (event.get('tz') if isinstance(event, dict) else None)
            before, after = (_change_date(entry.get(k), zone) for k in ('before', 'after'))
            impact = ('local_date_changed' if before != after else 'same_local_date') if before and after else 'unresolved'
            rec['date_changed'] |= impact == 'local_date_changed'
            rec.setdefault('time_changes', []).append({'impact': impact, 'before_local_date': before,
                'after_local_date': after, 'before': _compact(entry.get('before')), 'after': _compact(entry.get('after')), 'at': at})
        if len(rec['entries']) < 20:
            rec['entries'].append({'kind': kind, 'observed_at': at, 'change_id': entry.get('id'), 'before': _compact(entry.get('before')), 'after': _compact(entry.get('after'))})
    for rec in events.values():
        rec['kinds'] = sorted(rec['kinds'])
        rec['status_trail'] = [{k: v for k, v in t.items() if k != 'n'} for t in sorted(rec['status_trail'], key=lambda t: (t['at'] or '', t['n']))]
    return events, merges, skipped


def _fighter(value):
    if isinstance(value, dict):
        name = value.get('name') or value.get('full_name')
        return {'id': ident(value.get('id')), 'name': str(name).strip() if name else None}
    if isinstance(value, str) and value.strip():
        return {'id': None, 'name': value.strip()}
    return None


def _corner(value):
    if isinstance(value, dict) and isinstance(value.get('fighter'), dict):
        value = value['fighter']
    return _fighter(value)


def _pair(row):
    for a, b in (('fighter_a', 'fighter_b'), ('corner_a', 'corner_b'), ('red', 'blue'), ('fighter1', 'fighter2')):
        if a in row or b in row:
            return _corner(row.get(a)), _corner(row.get(b))
    fighters = row.get('fighters')
    if isinstance(fighters, list) and len(fighters) == 2:
        return _fighter(fighters[0]), _fighter(fighters[1])
    return None, None


def parse_card(payload, merges=None):
    '''Lit une carte détaillée. La section n'est retenue que si elle est explicitement fournie.'''
    merges = merges or {}
    data = payload.get('data') if isinstance(payload.get('data'), dict) else payload
    rows = next((data[k] for k in ('fights', 'bouts', 'card') if isinstance(data.get(k), list)), None)
    card = {'bouts': [], 'unresolved': [], 'duplicates_after_merge': []}
    if rows is None:
        card['unresolved'].append({'reason': 'card_absent'})
        return card
    seen = set()
    for index, row in enumerate(rows):
        a, b = _pair(row) if isinstance(row, dict) else (None, None)
        if not a or not b or not (a['name'] or a['id']) or not (b['name'] or b['id']):
            card['unresolved'].append({'reason': 'incomplete_bout', 'index': index, 'provider_fight_id': ident(row.get('id')) if isinstance(row, dict) else None})
            continue
        key = frozenset(merges.get(f['id'], f['id']) if f['id'] else (f['name'] or '').lower() for f in (a, b))
        bout = {'provider_fight_id': ident(row.get('id')), 'order': next((row[k] for k in ('order', 'position', 'bout_order') if isinstance(row.get(k), int) and not isinstance(row.get(k), bool)), None),
                'section': next((row[k] for k in ('section', 'segment', 'card_section') if isinstance(row.get(k), str) and row[k].strip()), None), 'fighters': [a, b]}
        if key in seen:
            card['duplicates_after_merge'].append(bout['provider_fight_id'])
            continue
        seen.add(key)
        card['bouts'].append(bout)
    return card


def compare_card(bouts, baseline_event, folded):
    cards = (baseline_event or {}).get('cards') or []
    old = {frozenset(folded(n) for n in pair) for c in cards for pair in (c.get('fights') or []) if isinstance(pair, (list, tuple)) and len(pair) == 2}
    if not old:
        return {'comparable': False, 'reason': 'baseline_without_card'}
    new = {frozenset(folded(f['name']) for f in b['fighters'] if f['name']): b for b in bouts if all(f['name'] for f in b['fighters'])}
    return {'comparable': True, 'provider_bouts': len(bouts), 'baseline_bouts': len(old), 'common': len(old & set(new)),
            'only_provider': sorted(' vs '.join(f['name'] for f in new[k]['fighters']) for k in set(new) - old),
            'only_baseline': sorted(' vs '.join(sorted(k)) for k in old - set(new)), 'unnamed_provider_bouts': len(bouts) - len(new)}

'''Conversion des réponses UFCalendar vers le format commun de collector/v2.py.

Toutes les données restent secondaires. Aucune section, aucun horaire individuel et aucune URL
publique ne sont déduits : ce qui n'est pas fourni par l'API reste vide ou non résolu.
'''
import copy
import datetime as dt
import re
from zoneinfo import ZoneInfo

from sources.common.registry import CANONICAL_FIELD_PATHS

API = 'https://api.ufcalendar.com'
ADMISSIBLE = {'ufc': 'UFC', 'pfl': 'PFL'}
OUT_OF_PILOT = frozenset({'bkfc', 'rizin'})
PENDING = frozenset({'oktagon', 'ksw'})
CLOSED = frozenset({'cancelled', 'completed'})


def classify_org(slug):
    value = str(slug or '').strip().lower()
    return 'admissible' if value in ADMISSIBLE else 'out_of_pilot' if value in OUT_OF_PILOT else 'pending' if value in PENDING else 'unknown'


def ident(value):
    if isinstance(value, dict):
        value = value.get('id')
    if isinstance(value, bool) or not isinstance(value, (int, str)):
        return None
    return str(value).strip() or None


def normalize_discipline(value):
    '''Normalise la forme du libellé sans déduire une discipline absente.'''
    if not isinstance(value, str) or not value.strip():
        return None
    return re.sub(r'[^a-z0-9]+', '-', value.strip().lower()).strip('-') or None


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
    provider_sport = event.get('sport') if isinstance(event.get('sport'), str) else None
    discipline = normalize_discipline(provider_sport)
    return {
        'org': org, 'title': shown, 'date': date, 'place': _place(event),
        'discipline': discipline, 'discipline_status': 'identified' if discipline else 'unknown',
        'discipline_source': 'event.sport' if discipline else None, 'provider_sport': provider_sport,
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
            rejected.append({'reason': reason, 'provider_event_id': item.get('id') if isinstance(item, dict) else None, 'provider_title': item.get('title') if isinstance(item, dict) else None, 'provider_org': item.get('org') if isinstance(item, dict) else None, 'starts_at_utc': item.get('starts_at') if isinstance(item, dict) else None, 'provider_tz': item.get('tz') if isinstance(item, dict) else None})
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
        allowed = ('fight_id', 'id', 'name', 'status', 'starts_at_utc', 'prelims_utc',
                   'main_card_utc', 'merged_from_id', 'merged_into_id',
                   'merged_from_slug', 'merged_into_slug')
        return {k: value[k] for k in allowed if k in value}
    return value if isinstance(value, (int, float, bool)) or value is None else str(value)[:120]


def _change_date(value, zone):
    instant = parse_instant(value.get('starts_at_utc')) if isinstance(value, dict) else None
    return local_date(instant, zone) if instant and zone else None


def _resolve_merge(fighter_id, merges):
    current = ident(fighter_id)
    visited = set()
    while current in merges and current not in visited:
        visited.add(current)
        nxt = ident(merges[current])
        if not nxt or nxt == current:
            break
        current = nxt
    return current


def summarize_changes(entries, event_metadata=None):
    '''Interprète le flux global : chaque entrée porte un objet event.'''
    metadata = {ident(e.get('id')): e for e in (event_metadata or [])
                if isinstance(e, dict) and ident(e.get('id'))}
    events, merges = {}, {}
    skipped = {'malformed': 0, 'no_event': 0, 'org_not_admissible': 0,
               'merge_org_not_admissible': 0}
    for entry in entries:
        if not isinstance(entry, dict):
            skipped['malformed'] += 1
            continue
        kind = str(entry.get('kind') or '').strip().lower()
        event = entry.get('event') if isinstance(entry.get('event'), dict) else {}
        eid = ident(event.get('id'))
        org = str(event.get('org') or '').strip().lower()
        org_class = classify_org(org) if org else 'undetermined'
        if kind == 'fighter-merged':
            after = entry.get('after') if isinstance(entry.get('after'), dict) else {}
            source, target = ident(after.get('merged_from_id')), ident(after.get('merged_into_id'))
            if org_class == 'admissible' and source and target and source != target:
                merges[source] = target
            else:
                skipped['merge_org_not_admissible'] += 1
        if not eid:
            skipped['no_event'] += 1
            continue
        if org_class not in ('admissible', 'undetermined'):
            skipped['org_not_admissible'] += 1
            continue
        at = entry.get('observed_at') if isinstance(entry.get('observed_at'), str) else None
        rec = events.setdefault(eid, {'provider_event_id': eid, 'count': 0, 'kinds': set(),
            'first_observed_at': None, 'last_observed_at': None, 'status_trail': [],
            'fight_status_changes': [], 'card_affecting': False, 'date_changed': False, 'entries': []})
        rec['count'] += 1
        rec['kinds'].add(kind)
        if at:
            rec['first_observed_at'] = min(filter(None, [rec['first_observed_at'], at]))
            rec['last_observed_at'] = max(filter(None, [rec['last_observed_at'], at]))
        if kind in ('fight-added', 'fight-cancelled', 'fight-reinstated', 'opponent-changed', 'opponent-swapped'):
            rec['card_affecting'] = True
        before = entry.get('before') if isinstance(entry.get('before'), dict) else {}
        after = entry.get('after') if isinstance(entry.get('after'), dict) else {}
        if kind in ('fight-cancelled', 'fight-reinstated'):
            fid = ident(before.get('fight_id')) or ident(after.get('fight_id'))
            old = before.get('status')
            new = after.get('status') or ('cancelled' if kind == 'fight-cancelled' else None)
            transition = {'kind': kind, 'at': at, 'provider_fight_id': fid,
                          'before_status': old, 'after_status': new}
            rec['fight_status_changes'].append(transition)
            rec['status_trail'].append(transition)
        if kind == 'time-changed':
            zone = metadata.get(eid, {}).get('tz')
            bd, adate = _change_date(before, zone), _change_date(after, zone)
            impact = ('local_date_changed' if bd != adate else 'same_local_date') if bd and adate else 'unresolved'
            rec['date_changed'] |= impact == 'local_date_changed'
            rec.setdefault('time_changes', []).append({
                'impact': impact, 'before_local_date': bd, 'after_local_date': adate,
                'before_starts_at_utc': before.get('starts_at_utc'), 'after_starts_at_utc': after.get('starts_at_utc'),
                'before_prelims_utc': before.get('prelims_utc'), 'after_prelims_utc': after.get('prelims_utc'),
                'before_main_card_utc': before.get('main_card_utc'), 'after_main_card_utc': after.get('main_card_utc'), 'at': at})
        if len(rec['entries']) < 20:
            rec['entries'].append({'kind': kind, 'observed_at': at, 'change_id': entry.get('id'),
                                   'before': _compact(entry.get('before')), 'after': _compact(entry.get('after'))})
    for rec in events.values():
        rec['kinds'] = sorted(rec['kinds'])
        rec['status_trail'].sort(key=lambda row: row.get('at') or '')
    merges = {source: _resolve_merge(target, merges) for source, target in merges.items()}
    return events, merges, skipped



def build_relation_observations(entries, collection_id):
    """Produit les observations communes des redirections d'identité UFCalendar.

    Seules les fusions explicites de combattants rattachées à un événement
    UFC/PFL admissible sont converties. Aucun identifiant local n'est déduit.
    """
    if not isinstance(collection_id, str) or not collection_id.strip():
        raise ValueError('collection_id requis')
    observations = []
    skipped = {
        'malformed': 0,
        'no_event': 0,
        'org_not_admissible': 0,
        'invalid_change_id': 0,
        'invalid_redirect': 0,
        'invalid_observed_at': 0,
    }
    for entry in entries:
        if not isinstance(entry, dict):
            skipped['malformed'] += 1
            continue
        if str(entry.get('kind') or '').strip().lower() != 'fighter-merged':
            continue
        event = entry.get('event') if isinstance(entry.get('event'), dict) else {}
        event_id = ident(event.get('id'))
        if not event_id:
            skipped['no_event'] += 1
            continue
        organization_slug = str(event.get('org') or '').strip().lower()
        if classify_org(organization_slug) != 'admissible':
            skipped['org_not_admissible'] += 1
            continue
        change_id = ident(entry.get('id'))
        if not change_id:
            skipped['invalid_change_id'] += 1
            continue
        observed_at = entry.get('observed_at')
        if not parse_instant(observed_at):
            skipped['invalid_observed_at'] += 1
            continue
        before = entry.get('before') if isinstance(entry.get('before'), dict) else {}
        after = entry.get('after') if isinstance(entry.get('after'), dict) else {}
        source_id = ident(after.get('merged_from_id'))
        target_id = ident(after.get('merged_into_id'))
        if not source_id or not target_id or source_id == target_id:
            skipped['invalid_redirect'] += 1
            continue
        fight_id = ident(after.get('fight_id')) or ident(before.get('fight_id'))
        organization = ADMISSIBLE[organization_slug]
        observations.append({
            'observation_id': 'ufcalendar-%s-fighter-redirect-%s-%s' % (collection_id, event_id, change_id),
            'observation_kind': 'entity_relation',
            'source_record_id': change_id,
            'collection_id': collection_id,
            'contract_version': '1.0-draft',
            'source_id': 'ufcalendar_rest',
            'source_kind': 'secondary',
            'entity_type': 'fighter',
            'external_id': source_id,
            'local_entity_id': None,
            'parent_external_ids': {
                'event': event_id,
                **({'fight': fight_id} if fight_id else {}),
            },
            'organization_scope': organization,
            'organization_code': organization,
            'field_path': 'fighter.identity_redirect',
            'source_field_path': 'changes.after.merged_from_id+merged_into_id',
            'value': {
                'raw': {'before': _compact(entry.get('before')), 'after': _compact(after)},
                'normalized': {
                    'source_external_id': source_id,
                    'target_external_id': target_id,
                },
                'state': 'value',
            },
            'observed_at': observed_at,
            'source_updated_at': None,
            'evidence': {
                'url': API + '/v1/changes',
                'reference': 'ufcalendar_rest:change:' + change_id,
                'locator': 'data[].after.merged_from_id+data[].after.merged_into_id',
            },
        })
    return observations, skipped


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


def _fighter_name_source_path(row, index):
    for a, b in (('fighter_a', 'fighter_b'), ('corner_a', 'corner_b'),
                 ('red', 'blue'), ('fighter1', 'fighter2')):
        key = (a, b)[index]
        if key not in row:
            continue
        value = row.get(key)
        prefix = 'data.card[].' + key
        if isinstance(value, dict) and isinstance(value.get('fighter'), dict):
            value = value['fighter']
            prefix += '.fighter'
        if isinstance(value, dict):
            if isinstance(value.get('name'), str) and value['name'].strip():
                return prefix + '.name'
            if isinstance(value.get('full_name'), str) and value['full_name'].strip():
                return prefix + '.full_name'
        elif isinstance(value, str) and value.strip():
            return prefix
        return None
    fighters = row.get('fighters')
    if isinstance(fighters, list) and len(fighters) > index:
        value = fighters[index]
        prefix = 'data.card[].fighters[%d]' % index
        if isinstance(value, dict):
            if isinstance(value.get('name'), str) and value['name'].strip():
                return prefix + '.name'
            if isinstance(value.get('full_name'), str) and value['full_name'].strip():
                return prefix + '.full_name'
        elif isinstance(value, str) and value.strip():
            return prefix
    return None


def parse_card(payload, merges=None):
    '''Lit exclusivement data.card et conserve les attributs du fournisseur.'''
    merges = merges or {}
    data = payload.get('data') if isinstance(payload.get('data'), dict) else {}
    rows = data.get('card')
    card = {'bouts': [], 'unresolved': [], 'duplicates_after_merge': [], 'discipline_unresolved': [], 'discipline_counts': {}}
    if not isinstance(rows, list):
        card['unresolved'].append({'reason': 'card_absent'})
        return card
    seen_ids = set()
    merged_ids = set(merges) | {ident(value) for value in merges.values() if ident(value)}
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            card['unresolved'].append({'reason': 'malformed_fight', 'index': index})
            continue
        a, b = _pair(row)
        fid = ident(row.get('id'))
        if not a or not b or not (a['name'] or a['id']) or not (b['name'] or b['id']):
            card['unresolved'].append({'reason': 'incomplete_bout', 'index': index, 'provider_fight_id': fid})
            continue
        if fid and fid in seen_ids:
            card['duplicates_after_merge'].append(fid)
            continue
        if fid:
            seen_ids.add(fid)
        for fighter in (a, b):
            if fighter.get('id'):
                fighter['canonical_id'] = _resolve_merge(fighter['id'], merges)
                # L'historique ne conserve que les noms : un identifiant source OU cible
                # d'une fusion rend donc une comparaison par nom potentiellement incertaine.
                fighter['merge_affected'] = fighter['id'] in merged_ids
            else:
                fighter['merge_affected'] = False
        provider_sport = row.get('sport') if isinstance(row.get('sport'), str) else None
        discipline = normalize_discipline(provider_sport)
        if not discipline:
            card['discipline_unresolved'].append({'reason': 'missing_or_invalid_sport', 'index': index, 'provider_fight_id': fid})
        ordering = row.get('ordering')
        if isinstance(ordering, bool) or not isinstance(ordering, int):
            ordering = None
        section = row.get('card_section') if isinstance(row.get('card_section'), str) else None
        status = row.get('status')
        source_field_paths = {
            'fight.sport': 'data.card[].sport',
            'fight.weight_class': 'data.card[].weight_class',
            'fight.scheduled_rounds': 'data.card[].scheduled_rounds',
            'fight.order': 'data.card[].ordering',
            'fight.section': 'data.card[].card_section',
            'fight.status': 'data.card[].status',
        }
        source_field_paths['fight.fighter_a.name'] = _fighter_name_source_path(row, 0)
        source_field_paths['fight.fighter_b.name'] = _fighter_name_source_path(row, 1)
        card['bouts'].append({'provider_fight_id': fid, 'order': ordering, 'section': section,
            'status': status, 'sport': row.get('sport'), 'provider_sport': provider_sport,
            'discipline': discipline, 'discipline_status': 'identified' if discipline else 'unknown',
            'discipline_source': 'fight.sport' if discipline else None,
            'is_main': row.get('is_main') if isinstance(row.get('is_main'), bool) else None,
            'weight_class': row.get('weight_class'), 'scheduled_rounds': row.get('scheduled_rounds'),
            'active': status != 'cancelled', 'fighters': [a, b],
            '_source_field_paths': source_field_paths})
    for bout in card['bouts']:
        key = bout.get('discipline') or 'unknown'
        card['discipline_counts'][key] = card['discipline_counts'].get(key, 0) + 1
    return card


def compare_card(bouts, baseline_event, folded):
    # La base historique du pilote est MMA : les autres disciplines et les combats
    # sans discipline identifiée restent dans le rapport mais ne sont pas comparés à cette base.
    # Une annulation reste dans le rapport/historique, mais ne fait plus partie de la carte active.
    mma_bouts = [b for b in bouts if b.get('discipline') == 'mma'
                 and b.get('active') is not False and b.get('status') != 'cancelled']
    non_mma_count = sum(1 for b in bouts if b.get('discipline') not in (None, 'mma'))
    unknown_count = sum(1 for b in bouts if not b.get('discipline'))
    counts = {'provider_bouts_non_mma': non_mma_count, 'provider_bouts_unknown_discipline': unknown_count}
    if not mma_bouts:
        return {'comparable': False, 'reason': 'no_identified_mma_bouts', **counts}
    cards = (baseline_event or {}).get('cards') or []
    old = {frozenset(folded(n) for n in pair) for c in cards for pair in (c.get('fights') or []) if isinstance(pair, (list, tuple)) and len(pair) == 2}
    if not old:
        return {'comparable': False, 'reason': 'baseline_without_card', **counts}
    new = {frozenset(folded(f['name']) for f in b['fighters'] if f['name']): b for b in mma_bouts if all(f['name'] for f in b['fighters'])}
    common = old & set(new)
    provider_only = set(new) - old
    merge_affected = {key for key in provider_only
                      if any(f.get('merge_affected') for f in new[key]['fighters'])}
    baseline_only = old - set(new)
    # La base historique ne stocke pas les IDs de combattants. Si un combat UFCalendar
    # non rapproché implique un profil fusionné, aucun combat historique non rapproché
    # ne peut être déclaré absent avec certitude : il peut s'agir de l'ancien nom.
    unresolved_baseline = baseline_only if merge_affected else set()
    confirmed_baseline_only = set() if merge_affected else baseline_only
    return {'comparable': True, 'provider_bouts': len(mma_bouts), 'provider_bouts_mma': len(mma_bouts), **counts,
            'baseline_bouts': len(old), 'common': len(common),
            'only_provider': sorted(' vs '.join(f['name'] for f in new[k]['fighters']) for k in provider_only - merge_affected),
            'only_baseline': sorted(' vs '.join(sorted(k)) for k in confirmed_baseline_only),
            'identity_unresolved_provider': sorted(' vs '.join(f['name'] for f in new[k]['fighters']) for k in merge_affected),
            'identity_unresolved_baseline': sorted(' vs '.join(sorted(k)) for k in unresolved_baseline),
            'merge_affected_provider_bouts': sum(1 for b in mma_bouts if any(f.get('merge_affected') for f in b['fighters'])),
            'identity_resolution': 'partial_due_to_fighter_merge' if merge_affected else 'name_based',
            'unnamed_provider_bouts': len(mma_bouts) - len(new)}



_UFCALENDAR_CANONICAL_FIELD_MAP = {
    "fight.sport": "fight.discipline",
    "fight.scheduled_rounds": "fight.rounds",
}
_UFCALENDAR_OPPONENT_PATHS = (
    "fight.fighter_a.name",
    "fight.fighter_b.name",
)


def canonicalize_field_observations(collection, observations):
    """Projette les champs du rapport UFCalendar vers le contrat canonique.

    Conversion pure, non branchée sur le rapport opérationnel. Les champs
    sans correspondance sémantique sûre restent visibles dans les diagnostics.
    """
    if not isinstance(collection, dict) or not isinstance(collection.get("scope"), dict):
        raise ValueError("collection et collection.scope doivent être des objets")
    if not isinstance(observations, (list, tuple)):
        raise ValueError("observations doit être une liste")
    requested = collection["scope"].get("fields_requested")
    coverage = collection.get("field_coverage")
    if not isinstance(requested, list) or not isinstance(coverage, dict):
        raise ValueError("champs demandés et couverture doivent être renseignés")

    def canonical_path(path):
        if not isinstance(path, str):
            return None
        if path in _UFCALENDAR_OPPONENT_PATHS:
            return "fight.opponents"
        mapped = _UFCALENDAR_CANONICAL_FIELD_MAP.get(path, path)
        return mapped if mapped in CANONICAL_FIELD_PATHS else None

    def unresolved_reason(path):
        if path == "event.sport":
            return "EVENT_SPORT_ORIGIN_UNVERIFIED"
        return "NO_CANONICAL_FIELD_MAPPING"

    result_collection = copy.deepcopy(collection)
    unmapped, converted, opponent_groups = [], [], {}
    for index, item in enumerate(observations):
        if not isinstance(item, dict):
            unmapped.append({"index": index, "reason": "OBSERVATION_NOT_OBJECT"})
            continue
        path = item.get("field_path")
        if path in _UFCALENDAR_OPPONENT_PATHS:
            identity_fields = ("collection_id", "source_id", "entity_type", "external_id")
            if (
                any(
                    not isinstance(item.get(key), str) or not item[key].strip()
                    for key in identity_fields
                )
                or item.get("entity_type") != "fight"
            ):
                unmapped.append({
                    "observation_id": item.get("observation_id"),
                    "field_path": path,
                    "reason": "OPPONENT_GROUP_IDENTITY_INCOMPLETE",
                })
                continue
            group_key = tuple(item[key] for key in identity_fields)
            opponent_groups.setdefault(group_key, {}).setdefault(path, []).append(item)
            continue
        canonical = canonical_path(path)
        if canonical is None:
            unmapped.append({
                "observation_id": item.get("observation_id"),
                "field_path": path,
                "source_field_path": item.get("source_field_path"),
                "reason": unresolved_reason(path),
            })
            continue
        record = copy.deepcopy(item)
        record["field_path"] = canonical
        if canonical != path:
            record["observation_id"] = (
                str(item.get("observation_id") or "observation")
                + "::canonical::" + canonical
            )
        if path == "fight.sport" and isinstance(record.get("value"), dict):
            normalized = record["value"].get("normalized")
            if isinstance(normalized, str):
                record["value"]["normalized"] = {
                    "discipline": normalized,
                    "origin": "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED",
                }
        converted.append(record)

    for group_key, group in sorted(opponent_groups.items()):
        rows = [group[path][0] for path in _UFCALENDAR_OPPONENT_PATHS if group.get(path)]
        duplicates = [
            row for path in _UFCALENDAR_OPPONENT_PATHS
            for row in group.get(path, [])[1:]
        ]
        if duplicates:
            unmapped.extend({
                "observation_id": row.get("observation_id"),
                "field_path": row.get("field_path"),
                "reason": "DUPLICATE_OPPONENT_FIELD",
            } for row in duplicates)
            unmapped.append({
                "source_record_id": rows[0].get("source_record_id"),
                "field_path": "fight.opponents",
                "reason": "DUPLICATE_OPPONENT_FIELD",
            })
            continue
        if not rows:
            continue
        shared_metadata_fields = (
            "observation_kind", "source_record_id", "contract_version",
            "source_kind", "local_entity_id", "parent_external_ids",
            "organization_scope", "organization_code", "observed_at",
            "source_updated_at",
        )
        mismatched_metadata = [
            field for field in shared_metadata_fields
            if any(row.get(field) != rows[0].get(field) for row in rows[1:])
        ]
        if mismatched_metadata:
            unmapped.append({
                "source_record_id": rows[0].get("source_record_id"),
                "field_path": "fight.opponents",
                "reason": "OPPONENT_METADATA_MISMATCH",
                "mismatched_fields": mismatched_metadata,
                "observation_ids": [
                    row.get("observation_id") for row in rows
                ],
            })
            continue

        evidence = [row.get("evidence") for row in rows]
        evidence_kinds = [
            item.get("kind") if isinstance(item, dict) else None
            for item in evidence
        ]
        if (
            any(not isinstance(item, dict) for item in evidence)
            or not isinstance(evidence[0].get("url"), str)
            or not evidence[0]["url"].strip()
            or any(item.get("url") != evidence[0].get("url") for item in evidence[1:])
            or any(kind != evidence_kinds[0] for kind in evidence_kinds[1:])
        ):
            unmapped.append({
                "source_record_id": rows[0].get("source_record_id"),
                "field_path": "fight.opponents",
                "reason": "OPPONENT_EVIDENCE_INVALID_OR_MISMATCHED",
                "observation_ids": [
                    row.get("observation_id") for row in rows
                ],
            })
            continue
        values_by_path = {}
        unavailable_fields = []
        for path in _UFCALENDAR_OPPONENT_PATHS:
            path_rows = group.get(path, [])
            if not path_rows:
                unavailable_fields.append(path)
                continue
            value = path_rows[0].get("value")
            if (
                not isinstance(value, dict)
                or value.get("state") != "value"
                or not isinstance(value.get("normalized"), str)
                or not value["normalized"].strip()
            ):
                unavailable_fields.append(path)
                continue
            values_by_path[path] = value

        if unavailable_fields:
            unmapped.append({
                "source_record_id": rows[0].get("source_record_id"),
                "external_id": group_key[3],
                "field_path": "fight.opponents",
                "reason": "OPPONENT_DISPLAY_NAMES_UNAVAILABLE",
                "unavailable_fields": unavailable_fields,
                "observation_ids": [
                    row.get("observation_id") for row in rows
                ],
            })
            continue

        # Preserve the provider's A/B order. A partial pair is never compacted
        # into a shorter array, which would silently change an opponent's side.
        values = [
            values_by_path[path] for path in _UFCALENDAR_OPPONENT_PATHS
        ]
        record = copy.deepcopy(rows[0])
        record["extra"] = copy.deepcopy(record.get("extra") or {})
        record["extra"]["provider_fighter_external_ids"] = [
            {
                "corner": corner,
                "external_id": (
                    (group[path][0].get("extra") or {}).get("provider_fighter_external_id")
                    if isinstance(group[path][0].get("extra") or {}, dict) else None
                ),
            }
            for corner, path in (("a", _UFCALENDAR_OPPONENT_PATHS[0]), ("b", _UFCALENDAR_OPPONENT_PATHS[1]))
        ]
        record["field_path"] = "fight.opponents"
        record["observation_id"] = (
            str(rows[0].get("observation_id") or "observation")
            + "::canonical::fight.opponents"
        )
        record["source_field_path"] = " + ".join(
            row["source_field_path"] for row in rows
            if isinstance(row.get("source_field_path"), str)
        ) or "data.card[]"
        record["value"] = {
            "raw": [value.get("raw") for value in values],
            "normalized": [value["normalized"].strip() for value in values],
            "state": "value",
        }
        record["evidence"] = copy.deepcopy(evidence[0])
        references = [
            row["evidence"]["reference"] for row in rows
            if isinstance(row.get("evidence"), dict)
            and isinstance(row["evidence"].get("reference"), str)
        ]
        locators = [
            row["evidence"]["locator"] for row in rows
            if isinstance(row.get("evidence"), dict)
            and isinstance(row["evidence"].get("locator"), str)
        ]
        if references:
            record["evidence"]["reference"] = " + ".join(references)
        if locators:
            record["evidence"]["locator"] = " + ".join(locators)
        converted.append(record)

    mapped_requested = []
    for path in requested:
        canonical = canonical_path(path)
        if canonical is None:
            unmapped.append({
                "field_path": path,
                "reason": unresolved_reason(path),
            })
        elif canonical not in mapped_requested:
            mapped_requested.append(canonical)
    result_collection["scope"]["fields_requested"] = mapped_requested

    mapped_coverage, unmapped_coverage = {}, []
    for entity_type, fields in coverage.items():
        if not isinstance(fields, dict):
            raise ValueError("field_coverage doit contenir un objet par entité")
        for path, item in fields.items():
            canonical = canonical_path(path)
            if canonical is None:
                unmapped_coverage.append({
                    "entity_type": entity_type,
                    "field_path": path,
                    "reason": unresolved_reason(path),
                })
                continue
            target = mapped_coverage.setdefault(entity_type, {})
            if canonical == "fight.opponents":
                target.setdefault(canonical, []).append(item)
            else:
                target[canonical] = copy.deepcopy(item)

    for fields in mapped_coverage.values():
        for path, entries in list(fields.items()):
            if path != "fight.opponents" or not isinstance(entries, list):
                continue
            returned = [
                item for item in entries
                if isinstance(item, dict) and item.get("state") == "returned"
            ]
            if returned:
                evidence = [
                    item["evidence"] for item in returned
                    if isinstance(item.get("evidence"), dict)
                ]
                refs = list(dict.fromkeys(
                    item["reference"] for item in evidence
                    if isinstance(item.get("reference"), str)
                ))
                locators = list(dict.fromkeys(
                    item["locator"] for item in evidence
                    if isinstance(item.get("locator"), str)
                ))
                fields[path] = {
                    "state": "returned",
                    "basis": "response_payload",
                    "evidence": {
                        "kind": "response_payload",
                        "reference": " + ".join(refs) or None,
                        "locator": " + ".join(locators) or "data.card[]",
                    },
                    "limitation": (
                        "Les noms observés sont des libellés, pas des preuves d'identité."
                        if len(returned) == 2 else
                        "Un seul nom d'adversaire est disponible ; l'autre reste inconnu. "
                        "Le nom observé ne prouve pas l'identité."
                    ),
                }
            else:
                fields[path] = entries[0] if entries else {
                    "state": "unknown", "basis": "unknown",
                    "evidence": None,
                    "limitation": "Aucune valeur d'adversaire exploitable n'a été observée.",
                }

    result_collection["field_coverage"] = mapped_coverage
    result_collection["unmapped_field_coverage"] = unmapped_coverage
    result_collection["unmapped_item_count"] = len(unmapped)
    warnings = result_collection.get("warnings")
    if not isinstance(warnings, list):
        warnings = []
    warnings.extend({
        "code": "CANONICAL_FIELD_MAPPING_UNRESOLVED",
        "field_path": path,
    } for path in sorted({
        item.get("field_path") for item in unmapped
        if isinstance(item, dict) and isinstance(item.get("field_path"), str)
    }))
    result_collection["warnings"] = warnings
    counters = result_collection.get("counters")
    if isinstance(counters, dict):
        counters["field_observations"] = sum(
            item.get("observation_kind", "field_value") == "field_value"
            for item in converted
        )
        counters["observations"] = len(converted)
    converted.sort(key=lambda item: (
        str(item.get("entity_type") or ""),
        str(item.get("external_id") or ""),
        str(item.get("field_path") or ""),
    ))
    return {
        "collection": result_collection,
        "observations": converted,
        "unmapped": unmapped,
    }


def build_field_observations(events, cards, collection_id, observed_at):
    """Convertit les valeurs événement/carte en observations communes traçables."""
    if not isinstance(collection_id, str) or not collection_id.strip():
        raise ValueError('collection_id requis')
    if not parse_instant(observed_at):
        raise ValueError('observed_at doit être un instant avec fuseau')
    observations = []

    def add(entity_type, external_id, event_id, organization, field_path,
            source_field_path, raw, normalized, source_url, locator,
            evidence_reference=None, extra=None):
        if not ident(external_id) or normalized is None:
            return
        if isinstance(normalized, str) and not normalized.strip():
            return
        if not isinstance(source_field_path, str) or not source_field_path.strip():
            return
        external = ident(external_id)
        event_external = ident(event_id) if event_id is not None else external
        record_id = ('event:' if entity_type == 'event' else 'fight:') + external
        observation_id = 'ufcalendar-%s-%s-%s-%s' % (collection_id, entity_type, external, field_path)
        observations.append({
            'observation_id': observation_id,
            'observation_kind': 'field_value',
            'source_record_id': record_id,
            'collection_id': collection_id,
            'contract_version': '1.0-draft',
            'source_id': 'ufcalendar_rest',
            'source_kind': 'secondary',
            'entity_type': entity_type,
            'external_id': external,
            'local_entity_id': None,
            'parent_external_ids': {'event': event_external},
            'organization_scope': organization,
            'organization_code': organization,
            'field_path': field_path,
            'source_field_path': source_field_path,
            'value': {'raw': raw, 'normalized': normalized, 'state': 'value'},
            'observed_at': observed_at,
            'source_updated_at': None,
            'extra': copy.deepcopy(extra or {}),
            'evidence': {
                'url': source_url,
                'reference': evidence_reference or 'ufcalendar_rest:event:%s' % event_external,
                'locator': locator or source_field_path,
            },
        })

    events_by_id = {}
    for event in events:
        if not isinstance(event, dict):
            continue
        event_id = ident(event.get('provider_event_id'))
        organization = event.get('org')
        if not event_id or organization not in ADMISSIBLE.values():
            continue
        events_by_id[event_id] = event
        source_paths = event.get('_source_field_paths') or {}
        evidence_map = event.get('_field_evidence') or {}
        defaults = (
            ('event.title', 'data[].title', event.get('provider_title') or event.get('title')),
            ('event.date', 'data[].starts_at', event.get('raw_date'), event.get('date')),
            ('event.sport', 'data[].sport', event.get('provider_sport'), event.get('discipline')),
        )
        for field in defaults:
            field_path, default_path = field[0], field[1]
            raw = field[2]
            normalized = field[3] if len(field) > 3 else raw
            evidence = evidence_map.get(field_path) or {}
            source_path = source_paths.get(field_path) or default_path
            add(
                'event', event_id, event_id, organization, field_path,
                source_path, raw, normalized,
                evidence.get('url') or API + '/v1/events',
                evidence.get('locator') or source_path,
                evidence.get('reference'),
            )

    fight_fields = (
        ('fight.sport', 'provider_sport', 'discipline'),
        ('fight.fighter_a.name', 0, 'name'),
        ('fight.fighter_b.name', 1, 'name'),
        ('fight.weight_class', 'weight_class', 'weight_class'),
        ('fight.scheduled_rounds', 'scheduled_rounds', 'scheduled_rounds'),
        ('fight.order', 'order', 'order'),
        ('fight.section', 'section', 'section'),
        ('fight.status', 'status', 'status'),
    )
    for event_id, card in cards.items():
        event_external = ident(event_id)
        event = events_by_id.get(event_external)
        if not event or not isinstance(card, dict):
            continue
        organization = event['org']
        source_url = '%s/v1/events/%s' % (API, event_external)
        for bout in card.get('bouts', []):
            if not isinstance(bout, dict):
                continue
            fight_id = ident(bout.get('provider_fight_id'))
            if not fight_id:
                continue
            fighters = bout.get('fighters') if isinstance(bout.get('fighters'), list) else []
            source_paths = bout.get('_source_field_paths') or {}
            evidence_map = bout.get('_field_evidence') or {}
            for field_path, raw_key, normalized_key in fight_fields:
                extra = None
                if isinstance(raw_key, int):
                    fighter = fighters[raw_key] if len(fighters) > raw_key and isinstance(fighters[raw_key], dict) else {}
                    raw = normalized = fighter.get('name')
                    extra = {'provider_fighter_external_id': fighter.get('id')}
                else:
                    raw = bout.get(raw_key)
                    normalized = bout.get(normalized_key)
                source_path = source_paths.get(field_path)
                if not source_path:
                    continue
                evidence = evidence_map.get(field_path) or {}
                add(
                    'fight', fight_id, event_external, organization, field_path,
                    source_path, raw, normalized,
                    evidence.get('url') or source_url,
                    evidence.get('locator') or source_path,
                    evidence.get('reference'),
                    extra=extra,
                )
    return observations

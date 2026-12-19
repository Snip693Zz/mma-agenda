"""Collecteur PFL de rapprochement des cartes.

Lit les fiches officielles PFL, extrait prudemment les combats affichés,
les compare à Supabase et produit un rapport. Aucune publication automatique
n'est déclenchée par ce module : les propositions restent à valider.
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

try:
    from .source_validation import assess_source
    from .pfl_discovery import event_identity_key
except ImportError:
    from source_validation import assess_source
    from pfl_discovery import event_identity_key

try:
    from .pfl_card_structure import extract_structured_fights
except ImportError:
    from pfl_card_structure import extract_structured_fights

try:
    from .pfl_primary_identity import primary_identity_matches
    from .pfl_section_candidates import TextTree, extract_section_assignments
except ImportError:
    from pfl_primary_identity import primary_identity_matches
    from pfl_section_candidates import TextTree, extract_section_assignments

try:
    from .update_reconciliation import compare_event, summarize, pair_key
except ImportError:
    from update_reconciliation import compare_event, summarize, pair_key
PFL_HOSTS = {'pflmma.com', 'www.pflmma.com'}
TAG_RE = re.compile(r'<[^>]+>')
NOISE = ('pfl record', 'career record', 'professional record', 'winner', 'method', 'round', 'time', 'faceoff', 'face-off')
DATE_RE = re.compile(r'\b(?:(lundi|mardi|mercredi|jeudi|vendredi|samedi|dimanche)\s+)?(\d{1,2})\s+(janvier|février|mars|avril|mai|juin|juillet|août|septembre|octobre|novembre|décembre)\s+(\d{4})\b', re.IGNORECASE)
MONTHS = {'janvier': 1, 'février': 2, 'mars': 3, 'avril': 4, 'mai': 5, 'juin': 6, 'juillet': 7, 'août': 8, 'septembre': 9, 'octobre': 10, 'novembre': 11, 'décembre': 12}
EN_DATE_RE = re.compile(r'\b(MON|TUE|WED|THU|FRI|SAT|SUN)\s+([A-Z]{3})\s+(\d{1,2})(?:,?\s+(20\d{2}))?\b', re.IGNORECASE)
EN_MONTHS = {'JAN': 1, 'FEB': 2, 'MAR': 3, 'APR': 4, 'MAY': 5, 'JUN': 6, 'JUL': 7, 'AUG': 8, 'SEP': 9, 'OCT': 10, 'NOV': 11, 'DEC': 12}


def clean_text(value: str) -> str:
    return re.sub(r'\s+', ' ', TAG_RE.sub(' ', value or '')).strip()


def extract_fights(html: str) -> list[dict]:
    """Extraction textuelle conservée pour les diagnostics ; non utilisée pour valider une carte."""
    if not isinstance(html, str):
        return []
    fights = []
    seen = set()
    for segment in re.split(r'<[^>]+>', html):
        text = clean_text(segment)
        if not text:
            continue
        match = re.search(r'^(.{2,80}?)\s+(?:vs\.?|VS)\s+(.{2,80})$', text, re.IGNORECASE)
        if not match:
            continue
        fighter_a = match.group(1).strip()
        fighter_b = match.group(2).strip()
        if not fighter_a or not fighter_b:
            continue
        lowered = (fighter_a + ' ' + fighter_b).lower()
        if any(word in lowered for word in NOISE):
            continue
        key = tuple(sorted((fighter_a.casefold(), fighter_b.casefold())))
        if key in seen:
            continue
        seen.add(key)
        fights.append({'fighter_a': fighter_a, 'fighter_b': fighter_b, 'card_position': 0, 'position': len(fights)})
    return fights


def extract_event_date(html: str, source_url: str = '') -> str | None:
    """Date complète visible dans la fiche ; aucune année n'est déduite du calendrier ou du slug."""
    if not isinstance(html, str):
        return None
    tree = TextTree(html)
    if tree.malformed or len(tree.stack) != 1:
        return None
    excluded = {'header', 'nav', 'footer', 'aside', 'script', 'style', 'template'}
    def visible(node):
        if node.tag in excluded:
            return
        yield node
        for child in node.children:
            yield from visible(child)
    mains = [n for n in visible(tree.root) if n.tag == 'main']
    if len(mains) > 1:
        return None
    scope = mains[0] if mains else tree.root
    nodes = list(visible(scope))
    if sum(n.tag == 'h1' for n in nodes) != 1:
        return None

    weekdays_en = ('MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN')
    weekdays_fr = ('lundi', 'mardi', 'mercredi', 'jeudi', 'vendredi', 'samedi', 'dimanche')

    def slug_year_conflicts(candidate: dt.date) -> bool:
        slug = urlsplit(source_url or '').path.rstrip('/').split('/')[-1]
        match = re.search(r'-(20\d{2})$', slug)
        return bool(match and int(match.group(1)) != candidate.year)

    french_dates = set()
    for node in nodes:
        for weekday, day, month, year in DATE_RE.findall(getattr(node, 'text', '')):
            try:
                candidate = dt.date(int(year), MONTHS[month.lower()], int(day))
            except (ValueError, KeyError):
                return None
            if weekday and weekdays_fr[candidate.weekday()] != weekday.lower():
                return None
            french_dates.add(candidate)
    if len(french_dates) == 1:
        candidate = next(iter(french_dates))
        return None if slug_year_conflicts(candidate) else candidate.isoformat()
    if len(french_dates) > 1:
        return None

    english_dates = set()
    for node in nodes:
        for weekday, month_text, day_text, year_text in EN_DATE_RE.findall(getattr(node, 'text', '')):
            month = EN_MONTHS.get(month_text.upper())
            if not month:
                continue
            year = int(year_text) if year_text else None
            english_dates.add((weekday.upper(), month, int(day_text), year))
    if len(english_dates) != 1:
        return None
    weekday, month, day, year = next(iter(english_dates))
    if year is None:
        return None
    try:
        candidate = dt.date(year, month, day)
    except ValueError:
        return None
    if weekday and weekdays_en[candidate.weekday()] != weekday:
        return None
    if slug_year_conflicts(candidate):
        return None
    return candidate.isoformat()

def extract_event_identity(html: str, event: dict) -> bool:
    return primary_identity_matches(html, event)


def fetch_page(url: str) -> str:
    """Récupère uniquement une fiche PFL officielle en HTTPS."""
    source = urlsplit(url)
    if (source.scheme != 'https' or source.netloc not in PFL_HOSTS
            or source.query or source.fragment or not re.fullmatch(r'/event/[a-zA-Z0-9-]+/?', source.path)):
        raise ValueError('Fiche PFL officielle requise')
    request = Request(url, headers={'User-Agent': 'mma-agenda/1.0 (+https://github.com/Snip693Zz/mma-agenda)'})
    with urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise ValueError('Fiche PFL non valide')
        return response.read().decode('utf-8')


def normalized_slug(url: str, event_date: str | None = None) -> str:
    identity = event_identity_key(url, event_date)
    if not identity:
        return ''
    slug, year = identity
    return f'{slug}@{year or "unknown"}'


def load_discovery_candidates(path: str) -> dict[str, dict]:
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    if report.get('mode') != 'pfl_browser_discovery_report' or not isinstance(report.get('candidates'), list):
        raise ValueError('Rapport de découverte PFL invalide')
    if report.get('errors'):
        raise ValueError('Collecte PFL incomplète : erreurs de découverte présentes')
    if report.get('summary', {}).get('pages_fetched', 0) < 1:
        raise ValueError('Collecte PFL vide : aucune fiche événement récupérée')
    candidates = {}
    for item in report.get('candidates', []):
        metadata = item.get('metadata') or {}
        date = str(metadata.get('date') or '').strip()
        card_html = item.get('card_html') or ''
        try:
            if date:
                dt.date.fromisoformat(date)
        except ValueError:
            date = ''
        slug = normalized_slug(item.get('source_url') or '', date)
        if slug:
            if slug in candidates:
                raise ValueError('Identité PFL ambiguë dans le rapport de découverte')
            candidates[slug] = {
                'source_url': item.get('source_url') or '',
                'date': date,
                'card_html': card_html,
                'page_html': item.get('page_html') or '',
            }
    return candidates


class NoActiveCard(ValueError):
    """Événement sans carte active : pas encore de carte connue, ce n'est pas une panne."""


def active_card_fights(event_id: str, fights: list[dict], cards: list[dict]) -> list[dict]:
    """Never compare historical or orphaned fights as current fights."""
    active_positions = {c['position'] for c in cards
                        if c.get('event_id') == event_id and c.get('is_active') is True}
    if not active_positions:
        raise NoActiveCard('Aucune carte active connue : rapprochement refusé')
    return [dict(f) for f in fights if f.get('event_id') == event_id
            and f.get('card_position') in active_positions]


def guard_unknown_allocation(proposals: list[dict]) -> None:
    """Keep only section allocations backed by an explicit official heading."""
    for proposal in proposals:
        proposal['auto_publishable'] = False
        if proposal['kind'] != 'add_fight':
            continue
        payload = proposal['payload']
        allocation = payload.get('allocation')
        card_position = payload.get('card_position')
        if allocation in ('main_card', 'early_card') and type(card_position) is int:
            proposal['evidence']['allocation'] = allocation
            proposal['evidence']['card_section'] = payload.get('card_section_evidence')
            proposal['evidence']['source_position'] = payload.get('position')
            proposal['evidence']['publication_requires_card_assignment'] = False
            proposal['reason'] += ' ; section identifiée dans la fiche officielle'
        else:
            payload['card_position'] = None
            payload['allocation'] = 'unassigned'
            proposal['evidence']['allocation'] = 'unassigned'
            proposal['evidence']['source_position'] = payload.get('position')
            proposal['evidence']['publication_requires_card_assignment'] = True
            proposal['reason'] += ' ; répartition de carte non validée, affectation requise avant publication'


def _card_section_positions(cards: list[dict], section_rows: list[dict]) -> dict[str, int]:
    """Map source section labels to existing active event_cards positions."""
    active = [card for card in cards if card.get('is_active') is True
              and type(card.get('position')) is int]
    aliases = {
        'main_card': {'main card', 'carte principale'},
        'early_card': {'early card', 'preliminary card', 'prelims', 'prelim', 'carte preliminaire', 'carte préliminaire'},
    }
    positions: dict[str, int] = {}
    for section, names in aliases.items():
        matches = [card for card in active
                   if ' '.join(str(card.get('name') or '').casefold().split()) in names]
        if len(matches) == 1:
            positions[section] = matches[0]['position']
    observed_sections = {row.get('section') for row in section_rows if row.get('section') != 'unassigned'}
    if (len(active) == 1 and len(observed_sections) == 1 and not positions
            and ' '.join(str(active[0].get('name') or '').casefold().split())
            in {'carte complète', 'carte complete', 'full card', 'complete card'}):
        positions[next(iter(observed_sections))] = active[0]['position']
    return positions


def allocate_observed_sections(observed: list[dict], html: str, source_url: str,
                               cards: list[dict] | None = None) -> dict:
    """Apply a section only when every structural row maps one-to-one to an extracted fight."""
    report = extract_section_assignments(html, source_url)
    if len(report.get('rows', [])) != len(observed):
        for index, fight in enumerate(observed):
            fight.update(card_position=None, allocation='unassigned', position=index)
        report['allocation'] = 'unassigned'
        if not report.get('reason'):
            report['reason'] = 'section_rows_do_not_match_extracted_fights'
        return report

    positions = _card_section_positions(cards or [], report['rows'])
    counters: dict[str, int] = {}
    assigned = 0
    for index, (fight, row) in enumerate(zip(observed, report['rows'])):
        section = row.get('section')
        card_position = positions.get(section)
        if type(card_position) is int:
            fight['card_position'] = card_position
            fight['allocation'] = section
            fight['position'] = counters.get(section, 0)
            fight['card_section_evidence'] = row.get('evidence')
            counters[section] = fight['position'] + 1
            assigned += 1
        else:
            fight.update(card_position=None, allocation='unassigned', position=index)
    report['allocation'] = 'complete' if assigned == len(observed) and observed else 'partial' if assigned else 'unassigned'
    report['mapped_card_positions'] = positions
    return report



def build_position_reconciliation(existing_fights: list[dict], observed_fights: list[dict],
                                  section_report: dict, source_validation: dict,
                                  event_id: str | None) -> dict:
    """Build a complete, collision-checked desired lineup without writing to Supabase.

    A plan is emitted only when the official source is validated, every observed
    fight has an explicit card section, and every currently active fight is
    accounted for. The eventual writer must re-check the snapshot and apply
    moves plus additions atomically.
    """
    plan = {
        'status': 'blocked',
        'event_id': event_id,
        'reason': '',
        'observed_fights': len(observed_fights),
        'existing_fights': len(existing_fights),
        'desired_fights': [],
        'position_updates': [],
        'new_fights': [],
        'occupied_target_collisions': [],
        'final_positions_unique': False,
        'write_plan_valid': False,
        'write_implemented': False,
        'requires_atomic_transaction': True,
        'atomic_strategy': 'temporary_position_offset_then_final_positions_in_one_transaction',
    }
    if source_validation.get('can_reconcile') is not True:
        plan['reason'] = 'source_validation_failed'
        return plan
    if section_report.get('complete') is not True or section_report.get('allocation') != 'complete':
        plan['reason'] = 'source_sections_incomplete_or_ambiguous'
        return plan
    if not observed_fights:
        plan['reason'] = 'no_observed_fights'
        return plan

    existing_by_pair = {}
    current_slots = {}
    try:
        for fight in existing_fights:
            key = pair_key(fight)
            if key in existing_by_pair:
                plan['reason'] = 'duplicate_existing_fight_identity'
                return plan
            existing_by_pair[key] = fight
            slot = (fight.get('card_position'), fight.get('position'))
            if slot in current_slots:
                plan['reason'] = 'duplicate_existing_position'
                return plan
            current_slots[slot] = key

        observed_by_pair = {}
        for fight in observed_fights:
            key = pair_key(fight)
            if key in observed_by_pair:
                plan['reason'] = 'duplicate_observed_fight_identity'
                return plan
            if type(fight.get('card_position')) is not int or fight['card_position'] < 0:
                plan['reason'] = 'observed_fight_has_no_valid_card_position'
                return plan
            if type(fight.get('position')) is not int or fight['position'] < 0:
                plan['reason'] = 'observed_fight_has_no_valid_position'
                return plan
            observed_by_pair[key] = fight
    except (TypeError, ValueError):
        plan['reason'] = 'fight_identity_invalid'
        return plan

    missing_existing = set(existing_by_pair) - set(observed_by_pair)
    if missing_existing:
        plan['reason'] = 'existing_fights_missing_from_complete_source'
        plan['missing_existing_fights'] = len(missing_existing)
        return plan

    target_slots = set()
    for key, observed in observed_by_pair.items():
        slot = (observed['card_position'], observed['position'])
        if slot in target_slots:
            plan['reason'] = 'duplicate_target_position'
            return plan
        target_slots.add(slot)
        current = existing_by_pair.get(key)
        item = {
            'fighter_a': observed.get('fighter_a'),
            'fighter_b': observed.get('fighter_b'),
            'card_position': observed['card_position'],
            'position': observed['position'],
            'existing': current is not None,
        }
        plan['desired_fights'].append(item)
        if current is None:
            plan['new_fights'].append(item)
        elif (current.get('card_position'), current.get('position')) != slot:
            plan['position_updates'].append({
                'fighter_a': current.get('fighter_a'),
                'fighter_b': current.get('fighter_b'),
                'from': {
                    'card_position': current.get('card_position'),
                    'position': current.get('position'),
                },
                'to': {
                    'card_position': observed['card_position'],
                    'position': observed['position'],
                },
            })
        occupant = current_slots.get(slot)
        if occupant is not None and occupant != key:
            plan['occupied_target_collisions'].append({
                'card_position': slot[0],
                'position': slot[1],
                'target_fighter_a': observed.get('fighter_a'),
                'target_fighter_b': observed.get('fighter_b'),
            })

    plan['final_positions_unique'] = len(target_slots) == len(observed_by_pair)
    if not plan['final_positions_unique']:
        plan['reason'] = 'final_positions_not_unique'
        return plan
    plan['status'] = 'ready' if plan['position_updates'] or plan['new_fights'] else 'no_changes'
    plan['reason'] = ''
    plan['write_plan_valid'] = True
    return plan


def reconcile_event(event: dict, existing_fights: list[dict], html: str, discovery: dict | None = None,
                    cards: list[dict] | None = None) -> dict:
    source_url = str(event.get('url') or '')
    page_html = ''
    if discovery:
        source_url = str(discovery.get('source_url') or source_url)
        html = str(discovery.get('card_html') or html)
        page_html = str(discovery.get('page_html') or '')
    observed = extract_structured_fights(html, source_url, allow_fragment=True)
    section_report = allocate_observed_sections(observed, html, source_url, cards)
    source_kind = 'official' if event.get('official') else 'secondary'
    if discovery:
        observed_date = str(discovery.get('date') or '')
    else:
        observed_date = extract_event_date(html, source_url) or ''
    validation = assess_source(
        str(event.get('date') or event.get('event_date') or observed_date),
        observed_date,
        identity_verified=extract_event_identity(page_html or html, event),
        structured_card=bool(observed),
        fight_count=len(observed),
    )
    payload_event = dict(event)
    payload_event['source_kind'] = source_kind
    payload_event['source_url'] = source_url
    proposals = []
    if validation['can_reconcile'] and observed:
        proposals = compare_event(payload_event, existing_fights, observed)
        observed_by_key = {pair_key(fight): fight for fight in observed}
        for proposal in proposals:
            if proposal.get('kind') != 'add_fight':
                continue
            fight = observed_by_key.get(pair_key(proposal.get('payload') or {}))
            if fight:
                proposal['payload']['allocation'] = fight.get('allocation', 'unassigned')
                if fight.get('card_section_evidence'):
                    proposal['payload']['card_section_evidence'] = fight['card_section_evidence']
        guard_unknown_allocation(proposals)
    position_reconciliation = build_position_reconciliation(
        existing_fights, observed, section_report, validation, event.get('id')
    )
    return {
        'event_id': event.get('id'),
        'event': event.get('title'),
        'source_url': source_url,
        'source_validation': validation,
        'observed_fights': observed,
        'section_detection': section_report,
        'position_reconciliation': position_reconciliation,
        'proposals': proposals,
        'summary': summarize(proposals),
    }


def supabase_client():
    from supabase import create_client

    url = os.environ.get('SUPABASE_URL')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not url or not key:
        raise RuntimeError('SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont requis')
    return create_client(url, key)


def build_report(events: list[dict], fights_by_event: dict[str, list[dict]], fetcher=fetch_page, discovery_candidates: dict[str, dict] | None = None, cards: list[dict] | None = None) -> dict:
    reports, errors, skipped = [], [], []
    discovery_required = discovery_candidates is not None
    discovery_candidates = discovery_candidates or {}
    matched_events = 0
    for event in events:
        try:
            if cards is None:
                raise ValueError('Métadonnées de cartes requises pour exclure les cartes inactives')
            existing = active_card_fights(event['id'], fights_by_event.get(event['id'], []), cards)
            event_key = normalized_slug(event.get('url') or '', event.get('event_date') or event.get('date'))
            discovery = discovery_candidates.get(event_key)
            if discovery_required and not discovery:
                errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': 'discovery_candidate_missing'})
                continue
            if discovery:
                if not discovery.get('date') or not discovery.get('card_html') or not discovery.get('page_html'):
                    errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': 'discovery_candidate_incomplete'})
                    continue
                event_cards = [card for card in cards if card.get('event_id') == event['id'] and card.get('is_active') is True]
                result = reconcile_event(event, existing, '', discovery, cards=event_cards)
            else:
                event_cards = [card for card in cards if card.get('event_id') == event['id'] and card.get('is_active') is True]
                html = fetcher(event.get('url') or '')
                result = reconcile_event(event, existing, html, cards=event_cards)
            reports.append(result)
            matched_events += 1
            if not result['source_validation'].get('can_reconcile'):
                errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': result['source_validation'].get('reason') or 'source_validation_failed'})
        except NoActiveCard as error:
            skipped.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': str(error)})
        except (HTTPError, URLError, ValueError) as error:
            errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': str(error)})
    proposals = [proposal for report in reports for proposal in report['proposals']]
    missing_events = len(events) - matched_events - len(skipped)
    return {
        'mode': 'pfl_reconciliation_report',
        'automatic_publication': False,
        'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'events_observed': len(reports),
        'fights_observed': sum(len(report['observed_fights']) for report in reports),
        'coverage': {'events_in_database': len(events), 'events_matched': matched_events, 'events_without_active_card': len(skipped), 'events_missing_or_invalid': max(0, missing_events), 'complete': missing_events == 0},
        'errors': errors,
        'skipped': skipped,
        'reports': reports,
        'summary': summarize(proposals),
    }


def save_report(client, report: dict) -> dict:
    payload = {
        'mode': report.get('mode', 'pfl_reconciliation_report'),
        'source_report': 'pfl_reconciliation_report',
        'status': 'success' if not report.get('errors') else 'partial',
        'events_observed': report.get('events_observed', 0),
        'fights_observed': report.get('fights_observed', 0),
        'errors': len(report.get('errors', [])),
        'extra': {'report': report},
    }
    payload['source_sha256'] = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    result = client.rpc('record_pfl_reconciliation_v2', {'p_report': payload}).execute()
    data = result.data
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data:
        return data[0]
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description='Rapprochement PFL en mode rapport')
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--output', default='reports/pfl-reconciliation.json')
    parser.add_argument('--discovery', required=True, help='Rapport PFL issu de la découverte navigateur et du rapprochement des métadonnées')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    client = supabase_client()
    events = client.table('events').select('*').eq('org', 'PFL').execute().data or []
    if args.limit > 0:
        events = events[:args.limit]
    fights_by_event = {}
    cards = []
    if events:
        event_ids = [event['id'] for event in events]
        cards = client.table('event_cards').select('event_id,position,is_active,name').in_('event_id', event_ids).execute().data or []
        fights = client.table('fights').select('event_id,card_position,position,fighter_a,fighter_b').in_('event_id', event_ids).execute().data or []
        for fight in fights:
            fights_by_event.setdefault(fight['event_id'], []).append(fight)

    discovery_candidates = load_discovery_candidates(args.discovery)
    report = build_report(events, fights_by_event, discovery_candidates=discovery_candidates, cards=cards)
    if args.apply and not report['errors'] and report['coverage']['complete']:
        report['saved'] = save_report(client, report)
    elif args.apply:
        report['save_blocked'] = 'collecte_incomplete_or_source_validation_failed'

    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({'events': len(events), 'proposals': report['summary']['total'], 'errors': len(report['errors']), 'skipped': len(report['skipped']), 'coverage_complete': report['coverage']['complete'], 'saved': report.get('saved'), 'save_blocked': report.get('save_blocked')}, ensure_ascii=False))
    return 2 if report['errors'] or not report['coverage']['complete'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
, slug)
    if slug_year and int(slug_year.group(1)) != year:
        return None
    weekdays = ('MON', 'TUE', 'WED', 'THU', 'FRI', 'SAT', 'SUN')
    if weekday and weekdays[candidate.weekday()] != weekday:
        return None
    return candidate.isoformat()


def extract_event_identity(html: str, event: dict) -> bool:
    return primary_identity_matches(html, event)


def fetch_page(url: str) -> str:
    """Récupère uniquement une fiche PFL officielle en HTTPS."""
    source = urlsplit(url)
    if (source.scheme != 'https' or source.netloc not in PFL_HOSTS
            or source.query or source.fragment or not re.fullmatch(r'/event/[a-zA-Z0-9-]+/?', source.path)):
        raise ValueError('Fiche PFL officielle requise')
    request = Request(url, headers={'User-Agent': 'mma-agenda/1.0 (+https://github.com/Snip693Zz/mma-agenda)'})
    with urlopen(request, timeout=30) as response:
        if response.status != 200:
            raise ValueError('Fiche PFL non valide')
        return response.read().decode('utf-8')


def normalized_slug(url: str, event_date: str | None = None) -> str:
    identity = event_identity_key(url, event_date)
    if not identity:
        return ''
    slug, year = identity
    return f'{slug}@{year or "unknown"}'


def load_discovery_candidates(path: str) -> dict[str, dict]:
    report = json.loads(Path(path).read_text(encoding='utf-8'))
    if report.get('mode') != 'pfl_browser_discovery_report' or not isinstance(report.get('candidates'), list):
        raise ValueError('Rapport de découverte PFL invalide')
    if report.get('errors'):
        raise ValueError('Collecte PFL incomplète : erreurs de découverte présentes')
    if report.get('summary', {}).get('pages_fetched', 0) < 1:
        raise ValueError('Collecte PFL vide : aucune fiche événement récupérée')
    candidates = {}
    for item in report.get('candidates', []):
        metadata = item.get('metadata') or {}
        date = str(metadata.get('date') or '').strip()
        card_html = item.get('card_html') or ''
        try:
            if date:
                dt.date.fromisoformat(date)
        except ValueError:
            date = ''
        slug = normalized_slug(item.get('source_url') or '', date)
        if slug:
            if slug in candidates:
                raise ValueError('Identité PFL ambiguë dans le rapport de découverte')
            candidates[slug] = {
                'source_url': item.get('source_url') or '',
                'date': date,
                'card_html': card_html,
                'page_html': item.get('page_html') or '',
            }
    return candidates


class NoActiveCard(ValueError):
    """Événement sans carte active : pas encore de carte connue, ce n'est pas une panne."""


def active_card_fights(event_id: str, fights: list[dict], cards: list[dict]) -> list[dict]:
    """Never compare historical or orphaned fights as current fights."""
    active_positions = {c['position'] for c in cards
                        if c.get('event_id') == event_id and c.get('is_active') is True}
    if not active_positions:
        raise NoActiveCard('Aucune carte active connue : rapprochement refusé')
    return [dict(f) for f in fights if f.get('event_id') == event_id
            and f.get('card_position') in active_positions]


def guard_unknown_allocation(proposals: list[dict]) -> None:
    """Keep only section allocations backed by an explicit official heading."""
    for proposal in proposals:
        proposal['auto_publishable'] = False
        if proposal['kind'] != 'add_fight':
            continue
        payload = proposal['payload']
        allocation = payload.get('allocation')
        card_position = payload.get('card_position')
        if allocation in ('main_card', 'early_card') and type(card_position) is int:
            proposal['evidence']['allocation'] = allocation
            proposal['evidence']['card_section'] = payload.get('card_section_evidence')
            proposal['evidence']['source_position'] = payload.get('position')
            proposal['evidence']['publication_requires_card_assignment'] = False
            proposal['reason'] += ' ; section identifiée dans la fiche officielle'
        else:
            payload['card_position'] = None
            payload['allocation'] = 'unassigned'
            proposal['evidence']['allocation'] = 'unassigned'
            proposal['evidence']['source_position'] = payload.get('position')
            proposal['evidence']['publication_requires_card_assignment'] = True
            proposal['reason'] += ' ; répartition de carte non validée, affectation requise avant publication'


def _card_section_positions(cards: list[dict], section_rows: list[dict]) -> dict[str, int]:
    """Map source section labels to existing active event_cards positions."""
    active = [card for card in cards if card.get('is_active') is True
              and type(card.get('position')) is int]
    aliases = {
        'main_card': {'main card', 'carte principale'},
        'early_card': {'early card', 'preliminary card', 'prelims', 'prelim', 'carte preliminaire', 'carte préliminaire'},
    }
    positions: dict[str, int] = {}
    for section, names in aliases.items():
        matches = [card for card in active
                   if ' '.join(str(card.get('name') or '').casefold().split()) in names]
        if len(matches) == 1:
            positions[section] = matches[0]['position']
    observed_sections = {row.get('section') for row in section_rows if row.get('section') != 'unassigned'}
    if (len(active) == 1 and len(observed_sections) == 1 and not positions
            and ' '.join(str(active[0].get('name') or '').casefold().split())
            in {'carte complète', 'carte complete', 'full card', 'complete card'}):
        positions[next(iter(observed_sections))] = active[0]['position']
    return positions


def allocate_observed_sections(observed: list[dict], html: str, source_url: str,
                               cards: list[dict] | None = None) -> dict:
    """Apply a section only when every structural row maps one-to-one to an extracted fight."""
    report = extract_section_assignments(html, source_url)
    if len(report.get('rows', [])) != len(observed):
        for index, fight in enumerate(observed):
            fight.update(card_position=None, allocation='unassigned', position=index)
        report['allocation'] = 'unassigned'
        if not report.get('reason'):
            report['reason'] = 'section_rows_do_not_match_extracted_fights'
        return report

    positions = _card_section_positions(cards or [], report['rows'])
    counters: dict[str, int] = {}
    assigned = 0
    for index, (fight, row) in enumerate(zip(observed, report['rows'])):
        section = row.get('section')
        card_position = positions.get(section)
        if type(card_position) is int:
            fight['card_position'] = card_position
            fight['allocation'] = section
            fight['position'] = counters.get(section, 0)
            fight['card_section_evidence'] = row.get('evidence')
            counters[section] = fight['position'] + 1
            assigned += 1
        else:
            fight.update(card_position=None, allocation='unassigned', position=index)
    report['allocation'] = 'complete' if assigned == len(observed) and observed else 'partial' if assigned else 'unassigned'
    report['mapped_card_positions'] = positions
    return report



def build_position_reconciliation(existing_fights: list[dict], observed_fights: list[dict],
                                  section_report: dict, source_validation: dict,
                                  event_id: str | None) -> dict:
    """Build a complete, collision-checked desired lineup without writing to Supabase.

    A plan is emitted only when the official source is validated, every observed
    fight has an explicit card section, and every currently active fight is
    accounted for. The eventual writer must re-check the snapshot and apply
    moves plus additions atomically.
    """
    plan = {
        'status': 'blocked',
        'event_id': event_id,
        'reason': '',
        'observed_fights': len(observed_fights),
        'existing_fights': len(existing_fights),
        'desired_fights': [],
        'position_updates': [],
        'new_fights': [],
        'occupied_target_collisions': [],
        'final_positions_unique': False,
        'write_plan_valid': False,
        'write_implemented': False,
        'requires_atomic_transaction': True,
        'atomic_strategy': 'temporary_position_offset_then_final_positions_in_one_transaction',
    }
    if source_validation.get('can_reconcile') is not True:
        plan['reason'] = 'source_validation_failed'
        return plan
    if section_report.get('complete') is not True or section_report.get('allocation') != 'complete':
        plan['reason'] = 'source_sections_incomplete_or_ambiguous'
        return plan
    if not observed_fights:
        plan['reason'] = 'no_observed_fights'
        return plan

    existing_by_pair = {}
    current_slots = {}
    try:
        for fight in existing_fights:
            key = pair_key(fight)
            if key in existing_by_pair:
                plan['reason'] = 'duplicate_existing_fight_identity'
                return plan
            existing_by_pair[key] = fight
            slot = (fight.get('card_position'), fight.get('position'))
            if slot in current_slots:
                plan['reason'] = 'duplicate_existing_position'
                return plan
            current_slots[slot] = key

        observed_by_pair = {}
        for fight in observed_fights:
            key = pair_key(fight)
            if key in observed_by_pair:
                plan['reason'] = 'duplicate_observed_fight_identity'
                return plan
            if type(fight.get('card_position')) is not int or fight['card_position'] < 0:
                plan['reason'] = 'observed_fight_has_no_valid_card_position'
                return plan
            if type(fight.get('position')) is not int or fight['position'] < 0:
                plan['reason'] = 'observed_fight_has_no_valid_position'
                return plan
            observed_by_pair[key] = fight
    except (TypeError, ValueError):
        plan['reason'] = 'fight_identity_invalid'
        return plan

    missing_existing = set(existing_by_pair) - set(observed_by_pair)
    if missing_existing:
        plan['reason'] = 'existing_fights_missing_from_complete_source'
        plan['missing_existing_fights'] = len(missing_existing)
        return plan

    target_slots = set()
    for key, observed in observed_by_pair.items():
        slot = (observed['card_position'], observed['position'])
        if slot in target_slots:
            plan['reason'] = 'duplicate_target_position'
            return plan
        target_slots.add(slot)
        current = existing_by_pair.get(key)
        item = {
            'fighter_a': observed.get('fighter_a'),
            'fighter_b': observed.get('fighter_b'),
            'card_position': observed['card_position'],
            'position': observed['position'],
            'existing': current is not None,
        }
        plan['desired_fights'].append(item)
        if current is None:
            plan['new_fights'].append(item)
        elif (current.get('card_position'), current.get('position')) != slot:
            plan['position_updates'].append({
                'fighter_a': current.get('fighter_a'),
                'fighter_b': current.get('fighter_b'),
                'from': {
                    'card_position': current.get('card_position'),
                    'position': current.get('position'),
                },
                'to': {
                    'card_position': observed['card_position'],
                    'position': observed['position'],
                },
            })
        occupant = current_slots.get(slot)
        if occupant is not None and occupant != key:
            plan['occupied_target_collisions'].append({
                'card_position': slot[0],
                'position': slot[1],
                'target_fighter_a': observed.get('fighter_a'),
                'target_fighter_b': observed.get('fighter_b'),
            })

    plan['final_positions_unique'] = len(target_slots) == len(observed_by_pair)
    if not plan['final_positions_unique']:
        plan['reason'] = 'final_positions_not_unique'
        return plan
    plan['status'] = 'ready' if plan['position_updates'] or plan['new_fights'] else 'no_changes'
    plan['reason'] = ''
    plan['write_plan_valid'] = True
    return plan


def reconcile_event(event: dict, existing_fights: list[dict], html: str, discovery: dict | None = None,
                    cards: list[dict] | None = None) -> dict:
    source_url = str(event.get('url') or '')
    page_html = ''
    if discovery:
        source_url = str(discovery.get('source_url') or source_url)
        html = str(discovery.get('card_html') or html)
        page_html = str(discovery.get('page_html') or '')
    observed = extract_structured_fights(html, source_url, allow_fragment=True)
    section_report = allocate_observed_sections(observed, html, source_url, cards)
    source_kind = 'official' if event.get('official') else 'secondary'
    if discovery:
        observed_date = str(discovery.get('date') or '')
    else:
        observed_date = extract_event_date(html, source_url) or ''
    validation = assess_source(
        str(event.get('date') or event.get('event_date') or observed_date),
        observed_date,
        identity_verified=extract_event_identity(page_html or html, event),
        structured_card=bool(observed),
        fight_count=len(observed),
    )
    payload_event = dict(event)
    payload_event['source_kind'] = source_kind
    payload_event['source_url'] = source_url
    proposals = []
    if validation['can_reconcile'] and observed:
        proposals = compare_event(payload_event, existing_fights, observed)
        observed_by_key = {pair_key(fight): fight for fight in observed}
        for proposal in proposals:
            if proposal.get('kind') != 'add_fight':
                continue
            fight = observed_by_key.get(pair_key(proposal.get('payload') or {}))
            if fight:
                proposal['payload']['allocation'] = fight.get('allocation', 'unassigned')
                if fight.get('card_section_evidence'):
                    proposal['payload']['card_section_evidence'] = fight['card_section_evidence']
        guard_unknown_allocation(proposals)
    position_reconciliation = build_position_reconciliation(
        existing_fights, observed, section_report, validation, event.get('id')
    )
    return {
        'event_id': event.get('id'),
        'event': event.get('title'),
        'source_url': source_url,
        'source_validation': validation,
        'observed_fights': observed,
        'section_detection': section_report,
        'position_reconciliation': position_reconciliation,
        'proposals': proposals,
        'summary': summarize(proposals),
    }


def supabase_client():
    from supabase import create_client

    url = os.environ.get('SUPABASE_URL')
    key = os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not url or not key:
        raise RuntimeError('SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont requis')
    return create_client(url, key)


def build_report(events: list[dict], fights_by_event: dict[str, list[dict]], fetcher=fetch_page, discovery_candidates: dict[str, dict] | None = None, cards: list[dict] | None = None) -> dict:
    reports, errors, skipped = [], [], []
    discovery_required = discovery_candidates is not None
    discovery_candidates = discovery_candidates or {}
    matched_events = 0
    for event in events:
        try:
            if cards is None:
                raise ValueError('Métadonnées de cartes requises pour exclure les cartes inactives')
            existing = active_card_fights(event['id'], fights_by_event.get(event['id'], []), cards)
            event_key = normalized_slug(event.get('url') or '', event.get('event_date') or event.get('date'))
            discovery = discovery_candidates.get(event_key)
            if discovery_required and not discovery:
                errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': 'discovery_candidate_missing'})
                continue
            if discovery:
                if not discovery.get('date') or not discovery.get('card_html') or not discovery.get('page_html'):
                    errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': 'discovery_candidate_incomplete'})
                    continue
                event_cards = [card for card in cards if card.get('event_id') == event['id'] and card.get('is_active') is True]
                result = reconcile_event(event, existing, '', discovery, cards=event_cards)
            else:
                event_cards = [card for card in cards if card.get('event_id') == event['id'] and card.get('is_active') is True]
                html = fetcher(event.get('url') or '')
                result = reconcile_event(event, existing, html, cards=event_cards)
            reports.append(result)
            matched_events += 1
            if not result['source_validation'].get('can_reconcile'):
                errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': result['source_validation'].get('reason') or 'source_validation_failed'})
        except NoActiveCard as error:
            skipped.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': str(error)})
        except (HTTPError, URLError, ValueError) as error:
            errors.append({'event_id': event.get('id'), 'url': event.get('url'), 'reason': str(error)})
    proposals = [proposal for report in reports for proposal in report['proposals']]
    missing_events = len(events) - matched_events - len(skipped)
    return {
        'mode': 'pfl_reconciliation_report',
        'automatic_publication': False,
        'generated_at': dt.datetime.now(dt.timezone.utc).isoformat(),
        'events_observed': len(reports),
        'fights_observed': sum(len(report['observed_fights']) for report in reports),
        'coverage': {'events_in_database': len(events), 'events_matched': matched_events, 'events_without_active_card': len(skipped), 'events_missing_or_invalid': max(0, missing_events), 'complete': missing_events == 0},
        'errors': errors,
        'skipped': skipped,
        'reports': reports,
        'summary': summarize(proposals),
    }


def save_report(client, report: dict) -> dict:
    payload = {
        'mode': report.get('mode', 'pfl_reconciliation_report'),
        'source_report': 'pfl_reconciliation_report',
        'status': 'success' if not report.get('errors') else 'partial',
        'events_observed': report.get('events_observed', 0),
        'fights_observed': report.get('fights_observed', 0),
        'errors': len(report.get('errors', [])),
        'extra': {'report': report},
    }
    payload['source_sha256'] = hashlib.sha256(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    result = client.rpc('record_pfl_reconciliation_v2', {'p_report': payload}).execute()
    data = result.data
    if isinstance(data, dict):
        return data
    if isinstance(data, list) and data:
        return data[0]
    return {}


def main() -> int:
    parser = argparse.ArgumentParser(description='Rapprochement PFL en mode rapport')
    parser.add_argument('--limit', type=int, default=0)
    parser.add_argument('--output', default='reports/pfl-reconciliation.json')
    parser.add_argument('--discovery', required=True, help='Rapport PFL issu de la découverte navigateur et du rapprochement des métadonnées')
    parser.add_argument('--apply', action='store_true')
    args = parser.parse_args()

    client = supabase_client()
    events = client.table('events').select('*').eq('org', 'PFL').execute().data or []
    if args.limit > 0:
        events = events[:args.limit]
    fights_by_event = {}
    cards = []
    if events:
        event_ids = [event['id'] for event in events]
        cards = client.table('event_cards').select('event_id,position,is_active,name').in_('event_id', event_ids).execute().data or []
        fights = client.table('fights').select('event_id,card_position,position,fighter_a,fighter_b').in_('event_id', event_ids).execute().data or []
        for fight in fights:
            fights_by_event.setdefault(fight['event_id'], []).append(fight)

    discovery_candidates = load_discovery_candidates(args.discovery)
    report = build_report(events, fights_by_event, discovery_candidates=discovery_candidates, cards=cards)
    if args.apply and not report['errors'] and report['coverage']['complete']:
        report['saved'] = save_report(client, report)
    elif args.apply:
        report['save_blocked'] = 'collecte_incomplete_or_source_validation_failed'

    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps({'events': len(events), 'proposals': report['summary']['total'], 'errors': len(report['errors']), 'skipped': len(report['skipped']), 'coverage_complete': report['coverage']['complete'], 'saved': report.get('saved'), 'save_blocked': report.get('save_blocked')}, ensure_ascii=False))
    return 2 if report['errors'] or not report['coverage']['complete'] else 0


if __name__ == '__main__':
    raise SystemExit(main())

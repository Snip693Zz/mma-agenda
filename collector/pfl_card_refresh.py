"""Planificateur de rafraichissement des cartes PFL (lecture seule).

Compare une carte confirmee par le communique officiel (sortie de
pfl_press_release.parse_full_card) avec les cartes actives de la base et
renvoie un plan. Aucune ecriture : l'application du plan est une etape separee.
Les heures sont converties en UTC depuis le fuseau de la source ; le site public
affiche ensuite l'heure de Paris.
"""
from __future__ import annotations

from datetime import datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo

KIND_TO_POSITION = {'preliminary': 0, 'main': 1}
MAX_CHANGED_RATIO = 0.5
DEFAULT_TZ = 'Europe/Paris'


def _instant(day, start_local: str, tz: str) -> datetime:
    hour, minute = (int(x) for x in start_local.split(':'))
    return datetime.combine(day, time(hour, minute), tzinfo=ZoneInfo(tz)).astimezone(timezone.utc)


def _utc_start(event_date: str, start_local: str, tz: str = DEFAULT_TZ) -> str:
    return _instant(datetime.fromisoformat(event_date).date(), start_local, tz).isoformat()


def _times_consistent(parsed: dict, event_date: str) -> bool:
    """Chaque heure secondaire (ET, PT...) doit designer le meme instant que l'heure principale."""
    day = datetime.fromisoformat(event_date).date()
    sections = parsed.get('sections', [])
    for check in parsed.get('time_checks') or []:
        index = check.get('section')
        if not isinstance(index, int) or not 0 <= index < len(sections):
            return False
        section = sections[index]
        main = _instant(day, section['start_local'], section.get('tz', DEFAULT_TZ))
        candidates = {_instant(day + timedelta(days=d), check['local'], check['tz']) for d in (-1, 0, 1)}
        if main not in candidates:
            return False
    return True


def _pair(fight: dict) -> frozenset:
    return frozenset((fight['fighter_a'].casefold(), fight['fighter_b'].casefold()))


def plan_refresh(parsed: dict, event_id: str, event_date: str, current_cards: list[dict]) -> dict:
    """current_cards : [{'position', 'start_at', 'is_active', 'fights': [{'fighter_a','fighter_b'}]}]."""
    plan = {'status': 'no_change', 'reason': '', 'event_id': event_id, 'actions': [],
            'database_writes': False, 'fights_changed': 0, 'fights_total': 0}
    if parsed.get('status') != 'card_confirmed':
        plan.update(status='blocked', reason=parsed.get('reason') or 'parser_not_confirmed')
        return plan
    if not _times_consistent(parsed, event_date):
        plan.update(status='blocked', reason='timezone_mismatch')
        return plan
    active = {c['position']: c for c in current_cards if c.get('is_active')}
    changed = total = 0
    for section in parsed['sections']:
        position = KIND_TO_POSITION.get(section['kind'])
        if position is None:
            plan.update(status='blocked', reason='unknown_section_kind', actions=[])
            return plan
        wanted = {_pair(f): f for f in section['fights']}
        total += len(wanted)
        start_at = _utc_start(event_date, section['start_local'], section.get('tz', DEFAULT_TZ))
        card = active.get(position)
        if card is None:
            plan.update(status='blocked', reason='missing_active_card', actions=[])
            return plan
        have = {_pair(f) for f in card['fights']}
        added, removed = set(wanted) - have, have - set(wanted)
        current_start = card.get('start_at')
        time_changed = (datetime.fromisoformat(str(current_start).replace(' ', 'T')) !=
                        datetime.fromisoformat(start_at)) if current_start else True
        if added or removed or time_changed:
            changed += len(added) + len(removed)
            plan['actions'].append({
                'position': position, 'start_at': start_at, 'time_changed': time_changed,
                'add': [wanted[k] for k in sorted(added, key=lambda k: wanted[k]['position'])],
                'remove': sorted(tuple(sorted(k)) for k in removed),
                'order': [f['position'] for f in section['fights']],
            })
    plan.update(fights_total=total, fights_changed=changed)
    if not plan['actions']:
        return plan
    if total and changed / total > MAX_CHANGED_RATIO:
        plan.update(status='held_for_review', reason='change_ratio_too_high')
        return plan
    plan['status'] = 'apply'
    return plan

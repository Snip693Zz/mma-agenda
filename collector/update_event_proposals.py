"""Propositions de mise a jour d'evenements officiels deja enregistres (simulation).

Compare les dates officielles observees sur les pages PFL aux evenements en base et produit un
rapport ``update_event_proposal_report``. Ce module ne publie rien et n'ecrit pas en base : le rapport
est enregistre par ``record_update_event_report_v1`` puis publie par ``publish_update_event_v1``.

Regles : la date officielle la plus recente remplace l'ancienne ; une date provisoire, passee, ou
eloignee de plus de 60 jours de l'existante n'est jamais proposee (revue humaine). Seule la date est
proposee ; titre et lieu restent inchanges. Un evenement futur explicitement non officiel
(``official`` faux) dont la page officielle confirme la meme date est propose tel quel : la publication
le passera a ``official=true`` sans toucher a la date.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
from pathlib import Path

try:
    from .create_event_proposals import date_status, normalize_url
except ImportError:
    from create_event_proposals import date_status, normalize_url

MAX_GAP_DAYS = 60


def _stored_url(event: dict, key: str) -> str:
    """URL telle qu'enregistree en base (url ou official_card_url) dont la forme normalisee vaut key."""
    for field in ('url', 'official_card_url'):
        value = (event.get(field) or '').strip()
        if value and normalize_url(value) == key:
            return value
    return ''


def _index(existing: list[dict], org: str) -> dict[str, dict[str, dict]]:
    by_url: dict[str, dict[str, dict]] = {}
    for event in existing:
        if event.get('org') != org or not event.get('id'):
            continue
        for field in ('url', 'official_card_url'):
            key = normalize_url(event.get(field))
            if key:
                by_url.setdefault(key, {})[event['id']] = event
    return by_url


def build_update_proposals(discovery: dict, existing: list[dict], org: str, today: str, observed_at: str) -> dict:
    by_url = _index(existing, org)
    chosen: dict[str, dict] = {}
    conflicted: set[str] = set()
    skipped: list[dict] = []
    for item in discovery.get('candidates', []):
        meta = item.get('metadata') or {}
        url = (item.get('source_url') or '').rstrip('/')
        key = normalize_url(url)
        matches = by_url.get(key)
        if not matches:
            continue
        if len(matches) != 1:
            skipped.append({'source_url': url, 'reason': 'rapprochement_ambigu'})
            continue
        event = next(iter(matches.values()))
        date = meta.get('date') or ''
        if not date:
            skipped.append({'source_url': url, 'event_id': event['id'], 'reason': 'date_manquante'})
            continue
        try:
            new_day = dt.date.fromisoformat(date)
            current_day = dt.date.fromisoformat(str(event.get('event_date') or ''))
        except ValueError:
            skipped.append({'source_url': url, 'event_id': event['id'], 'reason': 'date_invalide'})
            continue
        current = current_day.isoformat()
        if date == current and (event.get('official') is not False or current < today):
            continue
        reason = None
        if current < today:
            reason = 'evenement_passe'
        elif date < today:
            reason = 'date_passee'
        elif abs((new_day - current_day).days) > MAX_GAP_DAYS:
            reason = 'ecart_superieur_60_jours'
        else:
            source = meta.get('date_source') or ''
            page = item.get('page_html') or item.get('card_html') or ''
            if date_status(source, page, date) != 'official':
                reason = 'date_provisoire'
        if reason:
            skipped.append({'source_url': url, 'event_id': event['id'], 'reason': reason})
            continue
        known = chosen.get(event['id'])
        if known and known['updates'][0]['proposed_value'] != date:
            conflicted.add(event['id'])
            continue
        if known:
            continue
        chosen[event['id']] = {
            'kind': 'update_event', 'org': org, 'event_id': event['id'],
            'source_url': _stored_url(event, key) or url, 'source_kind': 'official', 'date_status': 'official',
            'updates': [{'field': 'event_date', 'proposed_value': date}],
            'expected_current': {'event_date': current},
            'evidence': {'date_source': meta.get('date_source') or 'official_page', 'observed_at': observed_at},
        }
    for event_id in sorted(conflicted):
        chosen.pop(event_id, None)
        skipped.append({'event_id': event_id, 'reason': 'dates_en_conflit'})
    proposals = [chosen[event_id] for event_id in sorted(chosen)]
    return {'mode': 'update_event_proposal_report', 'org': org, 'as_of': today, 'generated_at': observed_at,
            'database_writes': False, 'automatic_publication': False, 'proposals': proposals, 'skipped': skipped,
            'summary': {'proposals': len(proposals), 'skipped': len(skipped)}}


def main() -> int:
    parser = argparse.ArgumentParser(description='Simulation de mise a jour d evenements')
    parser.add_argument('--org', default='PFL')
    parser.add_argument('--discovery', required=True)
    parser.add_argument('--existing-json', required=True, help='JSON liste des evenements deja en base')
    parser.add_argument('--output', default='reports/update-event-proposals.json')
    parser.add_argument('--as-of', default=dt.date.today().isoformat())
    args = parser.parse_args()
    now = dt.datetime.now(dt.timezone.utc).isoformat()
    report = build_update_proposals(
        json.loads(Path(args.discovery).read_text(encoding='utf-8')),
        json.loads(Path(args.existing_json).read_text(encoding='utf-8')), args.org, args.as_of, now)
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(report['summary'], ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

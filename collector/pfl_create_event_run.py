"""Creation automatique d'evenements officiels (PFL) : enregistrement des propositions puis publication.

Enchainement : collecte -> garde-fous -> propositions -> enregistrement (record_create_event_report_v1)
-> publication (publish_create_event_v1). Chaque etape ecrit seulement si son drapeau est actif, et la
fonction SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est contourne.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

try:
    from .create_event_proposals import build_proposals
except ImportError:
    from create_event_proposals import build_proposals

ORG = 'PFL'
MIN_CANDIDATES = 10


class StopRun(Exception):
    """Arret volontaire : collecte en echec ou trop pauvre pour decider."""


def first_row(data):
    if isinstance(data, list):
        return data[0] if data else {}
    return data if isinstance(data, dict) else {}


def check_inputs(discovery: dict, existing: list, min_candidates: int) -> None:
    candidates = discovery.get('candidates') if isinstance(discovery, dict) else None
    count = len(candidates) if isinstance(candidates, list) else 0
    if count < min_candidates:
        raise StopRun(f'Collecte insuffisante : {count} candidat(s), minimum {min_candidates}')
    if not existing:
        raise StopRun('Evenements existants illisibles ou vides : comparaison impossible')


def run(client, discovery: dict, listing_html: str, existing: list, *, record: bool, publish: bool,
        min_candidates: int = MIN_CANDIDATES, now: dt.datetime | None = None) -> tuple[dict, dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    check_inputs(discovery, existing, min_candidates)
    report = build_proposals(discovery, listing_html, existing, ORG, now.date().isoformat(), now.isoformat())
    report['generated_at'] = now.isoformat()
    result = {'mode': 'pfl_create_event_run', 'record': record, 'publish': bool(record and publish),
              'summary': report['summary'], 'recorded': None, 'published': []}
    if not record or not report['proposals']:
        return report, result
    recorded = first_row(client.rpc('record_create_event_report_v1', {'p_report': report}).execute().data)
    result['recorded'] = recorded
    if not publish:
        return report, result
    for proposal_id in recorded.get('proposal_ids') or []:
        try:
            outcome = first_row(client.rpc('publish_create_event_v1', {'p_proposal_id': proposal_id}).execute().data)
        except Exception as error:
            outcome = {'status': 'error', 'error': str(error)[:300]}
        result['published'].append({'proposal_id': proposal_id, 'result': outcome})
    return report, result


def supabase_client():
    from supabase import create_client

    url, key = os.environ.get('SUPABASE_URL'), os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not url or not key:
        raise RuntimeError('SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont requis')
    return create_client(url, key)


def main() -> int:
    parser = argparse.ArgumentParser(description='Creation automatique des evenements PFL')
    parser.add_argument('--discovery', default='reports/pfl-daily-discovery.json')
    parser.add_argument('--output', default='reports/pfl-create-event-result.json')
    parser.add_argument('--min-candidates', type=int, default=MIN_CANDIDATES)
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        discovery = json.loads(Path(args.discovery).read_text(encoding='utf-8'))
        client = supabase_client()
        existing = client.table('events').select('org,url,official_card_url,event_date').eq('org', ORG).execute().data or []
        try:
            from . import pfl_daily_discovery as discovery_module
        except ImportError:
            import pfl_daily_discovery as discovery_module
        listing_html = discovery_module.fetch_page(discovery_module.LISTING_URL)
        report, result = run(client, discovery, listing_html, existing, record=args.record,
                             publish=args.publish, min_candidates=args.min_candidates)
    except (StopRun, OSError, ValueError, RuntimeError) as error:
        target.write_text(json.dumps({'mode': 'pfl_create_event_run', 'status': 'stopped', 'reason': str(error)}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'status': 'stopped', 'reason': str(error)}, ensure_ascii=False))
        return 1
    result['report'] = report
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    published = [p for p in result['published'] if p['result'].get('status') == 'published']
    print(json.dumps({'proposals': report['summary']['proposals'], 'recorded': bool(result['recorded']),
                      'published': len(published), 'results': [p['result'].get('status') for p in result['published']]}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

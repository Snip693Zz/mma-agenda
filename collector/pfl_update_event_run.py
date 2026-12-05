"""Mise a jour automatique des evenements officiels (PFL) : enregistrement des propositions puis publication.

Enchainement : collecte -> comparaison -> rapport -> enregistrement (record_update_event_report_v1)
-> publication (publish_update_event_v1). Chaque etape n'ecrit que si son drapeau est actif, et la fonction
SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est contourne.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

try:
    from .pfl_create_event_run import StopRun, check_inputs, first_row
    from .update_event_proposals import build_update_proposals
except ImportError:
    from pfl_create_event_run import StopRun, check_inputs, first_row
    from update_event_proposals import build_update_proposals

ORG = 'PFL'
MIN_CANDIDATES = 10
EVENT_COLUMNS = 'id,org,url,official_card_url,event_date,title,place,official'


def run(client, discovery: dict, existing: list, *, record: bool, publish: bool,
        min_candidates: int = MIN_CANDIDATES, now: dt.datetime | None = None) -> tuple[dict, dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    check_inputs(discovery, existing, min_candidates)
    report = build_update_proposals(discovery, existing, ORG, now.date().isoformat(), now.isoformat())
    result = {'mode': 'pfl_update_event_run', 'record': record, 'publish': bool(record and publish),
              'summary': report['summary'], 'recorded': None, 'published': []}
    if not record or not report['proposals']:
        return report, result
    recorded = first_row(client.rpc('record_update_event_report_v1', {'p_report': report}).execute().data)
    result['recorded'] = recorded
    if not publish:
        return report, result
    for proposal_id in recorded.get('proposal_ids') or []:
        try:
            outcome = first_row(client.rpc('publish_update_event_v1', {'p_proposal_id': proposal_id}).execute().data)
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
    parser = argparse.ArgumentParser(description='Mise a jour automatique des evenements PFL')
    parser.add_argument('--discovery', default='reports/pfl-daily-discovery.json')
    parser.add_argument('--output', default='reports/pfl-update-event-result.json')
    parser.add_argument('--min-candidates', type=int, default=MIN_CANDIDATES)
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        discovery = json.loads(Path(args.discovery).read_text(encoding='utf-8'))
        client = supabase_client()
        existing = client.table('events').select(EVENT_COLUMNS).eq('org', ORG).execute().data or []
        report, result = run(client, discovery, existing, record=args.record, publish=args.publish,
                             min_candidates=args.min_candidates)
    except (StopRun, OSError, ValueError, RuntimeError) as error:
        target.write_text(json.dumps({'mode': 'pfl_update_event_run', 'status': 'stopped', 'reason': str(error)}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'status': 'stopped', 'reason': str(error)}, ensure_ascii=False))
        return 1
    result['report'] = report
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    published = [p for p in result['published'] if p['result'].get('status') == 'published']
    print(json.dumps({'proposals': report['summary']['proposals'], 'skipped': report['summary']['skipped'],
                      'recorded': bool(result['recorded']), 'published': len(published),
                      'results': [p['result'].get('status') for p in result['published']]}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

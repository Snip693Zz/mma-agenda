"""Enregistrement automatique des cartes PFL : rapport de cartes -> propositions -> publication.

Enchainement : rapport (``pfl_card_create_report``) -> enregistrement (``record_card_create_report_v1``)
-> publication (``publish_card_create_v1``). Chaque etape n'ecrit que si son drapeau est actif, et la fonction
SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est contourne.
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

try:
    from .pfl_create_event_run import StopRun, first_row
    from .pfl_update_event_run import supabase_client
except ImportError:
    from pfl_create_event_run import StopRun, first_row
    from pfl_update_event_run import supabase_client


def run(client, report: dict, *, record: bool, publish: bool) -> dict:
    if report.get('mode') != 'pfl_card_create_report' or 'summary' not in report:
        raise StopRun('rapport de cartes absent ou invalide')
    result = {'mode': 'pfl_card_create_run', 'record': record, 'publish': bool(record and publish),
              'summary': report['summary'], 'recorded': None, 'published': []}
    if not record or not report['summary'].get('card_candidate'):
        return result
    recorded = first_row(client.rpc('record_card_create_report_v1', {'p_report': report}).execute().data)
    result['recorded'] = recorded
    if not publish:
        return result
    for proposal_id in recorded.get('proposal_ids') or []:
        try:
            outcome = first_row(client.rpc('publish_card_create_v1', {'p_proposal_id': proposal_id}).execute().data)
        except Exception as error:
            outcome = {'status': 'error', 'error': str(error)[:300]}
        result['published'].append({'proposal_id': proposal_id, 'result': outcome})
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description='Enregistrement automatique des cartes PFL')
    parser.add_argument('--report', default='reports/pfl-card-create-report.json')
    parser.add_argument('--output', default='reports/pfl-card-create-result.json')
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    target = Path(args.output)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        report = json.loads(Path(args.report).read_text(encoding='utf-8'))
        result = run(supabase_client() if args.record else None, report, record=args.record, publish=args.publish)
    except (StopRun, OSError, ValueError, RuntimeError) as error:
        target.write_text(json.dumps({'mode': 'pfl_card_create_run', 'status': 'stopped', 'reason': str(error)},
                                     ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        print(json.dumps({'status': 'stopped', 'reason': str(error)}, ensure_ascii=False))
        return 1
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    statuses = [p['result'].get('status') for p in result['published']]
    recorded = result['recorded'] or {}
    print(json.dumps({'card_candidate': report['summary'].get('card_candidate'),
                      'recorded': bool(result['recorded']),
                      'proposals_recorded': recorded.get('proposals_recorded', 0),
                      'proposals_skipped': recorded.get('proposals_skipped', 0),
                      'published': statuses.count('published'), 'results': statuses}, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

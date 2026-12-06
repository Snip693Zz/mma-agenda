"""Enregistrement automatique des cartes PFL : rapport de cartes -> propositions -> publication.

Enchainement : rapport (``pfl_card_create_report``) -> enregistrement (``record_card_create_report_v1``)
-> publication (``publish_card_create_v1``). Chaque etape n'ecrit que si son drapeau est actif, et la fonction
SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est contourne.
Le resultat est affiche dans le journal et dans le resume du run (GITHUB_STEP_SUMMARY).
"""
from __future__ import annotations

import argparse
import json
import os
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


def summary_lines(result: dict) -> list[str]:
    summary = result['summary']
    lines = [f"drapeaux : enregistrement={'oui' if result['record'] else 'non'} publication={'oui' if result['publish'] else 'non'}",
             f"rapport : cartes_candidates={summary.get('card_candidate', 0)} bloquees={summary.get('blocked', 0)} "
             f"sans_candidat={summary.get('no_candidate', 0)}"]
    recorded = result['recorded']
    if recorded is None:
        lines.append('enregistrement : aucun appel')
    else:
        lines.append(f"enregistrement : propositions={recorded.get('proposals_recorded', 0)} "
                     f"ignorees={recorded.get('proposals_skipped', 0)} deja_enregistre={recorded.get('already_recorded', False)}")
    for item in result['published']:
        outcome = item['result']
        lines.append(f"publication {item['proposal_id']} : {outcome.get('status')} cartes={outcome.get('cards', '-')} "
                     f"combats={outcome.get('fights', '-')} fiches_creees={len(outcome.get('fighters_created') or [])} "
                     f"fiches_mises_a_jour={len(outcome.get('fighters_updated') or [])} "
                     f"fiches_conservees={len(outcome.get('fighters_kept') or [])}"
                     + (f" raison={outcome.get('reason') or outcome.get('error')}" if outcome.get('reason') or outcome.get('error') else ''))
        for kept in outcome.get('fighters_kept') or []:
            lines.append(f"  conservee {kept.get('name')} : {kept.get('reason')}")
    return lines


def write_summary(lines: list[str]) -> None:
    print('\n'.join(lines))
    path = os.environ.get('GITHUB_STEP_SUMMARY')
    if path and lines:
        with open(path, 'a', encoding='utf-8') as handle:
            handle.write('## Enregistrement des cartes PFL\n\n```\n' + '\n'.join(lines) + '\n```\n')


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
        write_summary([f'arret : {error}'])
        return 1
    target.write_text(json.dumps(result, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    write_summary(summary_lines(result))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

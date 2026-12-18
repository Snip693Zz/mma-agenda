"""Enregistrement automatique des cartes PFL : rapport de cartes -> propositions -> publication.

Enchainement : rapport (``pfl_card_create_report``) -> enregistrement (``record_card_create_report_v1``)
-> relecture des propositions -> publication (``publish_card_create_v1``). Chaque etape n'ecrit que si son drapeau est
actif, et la fonction SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est
contourne. Le resultat est affiche dans le journal et dans le resume du run (GITHUB_STEP_SUMMARY).

Contrat des reponses SQL (definitions relues en base le 14 decembre 2026 ; migration 20261206013200 pour les cartes) :
- record_card_create_report_v1 renvoie un objet jsonb unique : run_id, already_recorded, proposals_recorded,
  proposals_skipped, proposal_ids, agenda_writes=false (et report_sha256 a la premiere insertion). Le total attendu est
  le nombre d'entrees du rapport dont status vaut card_candidate (et non len(events), ni summary.card_candidate). Si ce
  total vaut 0, la fonction renvoie run_id null : ce module n'appelle alors pas la fonction.
- publish_card_create_v1 renvoie toujours un objet jsonb unique, dont les cles sont exactement :
  published : status, proposal_id, event_id, cards, fights, fighters_created, fighters_updated, fighters_kept,
  agenda_writes=true, journal_writes=true ;
  already_published, disabled : status, agenda_writes=false, journal_writes=false ;
  review_required : les memes cles plus un reason non vide. Toute autre branche leve une exception SQL.
L'ordre de proposal_ids n'a aucune valeur : la correspondance se verifie par identifiants explicites.
"""
from __future__ import annotations

import argparse
import json
import os
from pathlib import Path

try:
    from . import pfl_rpc_contract as contract
    from .pfl_create_event_run import StopRun, supabase_client
except ImportError:
    import pfl_rpc_contract as contract
    from pfl_create_event_run import StopRun, supabase_client

ORG = 'PFL'
RECORD_FUNCTION = 'record_card_create_report_v1'
PUBLISH_FUNCTION = 'publish_card_create_v1'
PROPOSAL_KIND = 'card_update'
PUBLISHED_KEYS = contract.NON_WRITING_KEYS | {'proposal_id', 'event_id', 'cards', 'fights', 'fighters_created',
                                              'fighters_updated', 'fighters_kept'}
KEPT_KEYS = {'fiche_manuelle_ou_autre_source': frozenset({'name', 'reason', 'record_page', 'record_base'}),
             'adresse_differente': frozenset({'name', 'reason', 'url_page', 'url_base'})}


def candidate_entries(report: dict) -> list:
    """Entrees reellement concernees (status card_candidate), calculees sur events et recoupees avec summary."""
    events = report.get('events')
    if not isinstance(events, list):
        raise contract.ReportShapeError('events_not_a_list')
    entries = [item for item in events if isinstance(item, dict) and item.get('status') == 'card_candidate']
    summary = report.get('summary')
    declared = summary.get('card_candidate') if isinstance(summary, dict) else None
    if not contract.is_count(declared) or declared != len(entries):
        raise contract.ReportShapeError('summary_differs_from_events')
    return entries


def expectations(entries: list) -> dict:
    """Cartes attendues par evenement : {event_id: {'source_url', 'cards', 'fights', 'names'}} (avant tout appel RPC)."""
    expected = {}
    for entry in entries:
        event_id, url, sections = entry.get('event_id'), entry.get('source_url'), entry.get('sections')
        if not (contract.is_text(event_id) and contract.is_text(url)):
            raise contract.ReportShapeError('event_id_or_source_url_missing')
        if event_id in expected:
            raise contract.ReportShapeError('event_id_duplicated')
        if not (isinstance(sections, list) and sections):
            raise contract.ReportShapeError('sections_invalid')
        fights, names = 0, set()
        for section in sections:
            listed = section.get('fights') if isinstance(section, dict) else None
            if not (isinstance(listed, list) and listed):
                raise contract.ReportShapeError('fights_invalid')
            for fight in listed:
                if not isinstance(fight, dict):
                    raise contract.ReportShapeError('fight_invalid')
                for key in ('fighter_a', 'fighter_b'):
                    if not contract.is_text(fight.get(key)):
                        raise contract.ReportShapeError('fighter_name_invalid')
                    names.add(fight[key])
                fights += 1
        expected[event_id] = {'source_url': url, 'cards': len(sections), 'fights': fights, 'names': frozenset(names)}
    return expected


def _fighters_problem(outcome: dict, names) -> str:
    seen = []
    for label in ('created', 'updated'):
        value = outcome.get('fighters_' + label)
        if not (isinstance(value, list) and all(contract.is_text(item) for item in value)):
            return 'fighters_%s_invalid' % label
        seen.extend(value)
    kept = outcome.get('fighters_kept')
    if not isinstance(kept, list):
        return 'fighters_kept_invalid'
    for item in kept:
        reason = item.get('reason') if isinstance(item, dict) else None
        if not (isinstance(reason, str) and reason in KEPT_KEYS and set(item) == KEPT_KEYS[reason]
                and contract.is_text(item.get('name'))):
            return 'fighters_kept_invalid'
        seen.append(item['name'])
    if len(set(seen)) != len(seen):
        return 'fighters_duplicated'
    if not set(seen) <= set(names):
        return 'fighters_unexpected'
    return ''


def inspect_publication(outcome, proposal_id=None, expected=None, mapping=None) -> tuple:
    """(classification, probleme) ; classification : published | already_done | review_required | disabled | indeterminate.

    Une reponse hors contrat est indeterminate, jamais published. expected : resultat de expectations(entries) ;
    mapping : {proposal_id: event_id} issu de la relecture de proposals.
    """
    if not isinstance(outcome, dict):
        return 'indeterminate', 'response_not_an_object'
    status = outcome.get('status')
    agenda, journal = outcome.get('agenda_writes'), outcome.get('journal_writes')
    if status == 'published':
        if set(outcome) != PUBLISHED_KEYS:
            return 'indeterminate', 'response_envelope_ambiguous'
        if not (agenda is True and journal is True):
            return 'indeterminate', 'write_flags_contradict_status'
        event_id = outcome.get('event_id')
        if not (contract.is_text(event_id) and contract.is_text(outcome.get('proposal_id'))
                and (proposal_id is None or outcome['proposal_id'] == proposal_id)):
            return 'indeterminate', 'published_identity_invalid'
        entry = None
        if expected is not None:
            entry = expected.get(event_id)
            if entry is None:
                return 'indeterminate', 'published_event_unexpected'
        if mapping is not None and mapping.get(outcome['proposal_id']) != event_id:
            return 'indeterminate', 'published_event_differs_from_proposal'
        if not (contract.is_count(outcome.get('cards')) and contract.is_count(outcome.get('fights'))):
            return 'indeterminate', 'published_counters_invalid'
        if entry is not None and (outcome['cards'], outcome['fights']) != (entry['cards'], entry['fights']):
            return 'indeterminate', 'published_counters_mismatch'
        problem = _fighters_problem(outcome, entry['names'] if entry is not None else set(_all_names(outcome)))
        return ('indeterminate', problem) if problem else ('published', '')
    if status in ('already_published', 'disabled', 'review_required'):
        if set(outcome) != (contract.REVIEW_KEYS if status == 'review_required' else contract.NON_WRITING_KEYS):
            return 'indeterminate', 'response_envelope_ambiguous'
        if not (agenda is False and journal is False):
            return 'indeterminate', 'write_flags_contradict_status'
        if status == 'review_required' and not contract.is_text(outcome.get('reason')):
            return 'indeterminate', 'review_reason_missing'
        return ('already_done' if status == 'already_published' else status), ''
    return 'indeterminate', 'unknown_status'


def _all_names(outcome: dict):
    for key in ('fighters_created', 'fighters_updated'):
        value = outcome.get(key)
        if isinstance(value, list):
            yield from (item for item in value if isinstance(item, str))
    kept = outcome.get('fighters_kept')
    if isinstance(kept, list):
        yield from (item.get('name') for item in kept if isinstance(item, dict) and isinstance(item.get('name'), str))


def run(client, report: dict, *, record: bool, publish: bool, trace: dict | None = None, checkpoint=None) -> dict:
    if (not isinstance(report, dict) or report.get('mode') != 'pfl_card_create_report'
            or not isinstance(report.get('summary'), dict)):
        raise StopRun('rapport de cartes absent ou invalide')
    result = {'mode': 'pfl_card_create_run', 'record': record, 'publish': bool(record and publish),
              'summary': report['summary'], 'recorded': None, 'published': [],
              'publication_summary': contract.summarize_publication([])}
    if trace is not None:
        trace['partial_result'] = result
    if not record:
        return result
    entries = candidate_entries(report)  # calcule sur les entrees reelles, jamais deduit du seul resume
    if not entries:
        return result
    if report.get('org') != ORG:
        raise contract.ReportShapeError('org_invalid')
    expected = expectations(entries)  # rapport inexploitable : arret ici, avant tout appel RPC
    query = client.rpc(RECORD_FUNCTION, {'p_report': report})  # construction : aucune requete n'est encore emise
    contract.arm_launch(trace, checkpoint, 'record', None)  # checkpoint sauvegarde avant l'envoi, sinon CheckpointError
    if trace is not None:
        trace['record_rpc_called'] = True  # execute() va etre lance : une ecriture est possible, meme sans reponse
    raw = query.execute().data
    if trace is not None:
        trace['record_response_received'] = True
        trace['launch_intent'] = None
    recorded, problem = contract.single_row(raw)
    if problem:
        raise contract.RecordContractError([problem], raw)
    result['recorded'] = recorded
    proposal_ids = contract.check_record_response(recorded, len(entries))
    if not publish or not proposal_ids:
        return result
    mapping = contract.lookup_proposals(client, proposal_ids, recorded['run_id'], expected, PROPOSAL_KIND)
    if trace is not None:
        trace['publication_prepared'] = len(proposal_ids)  # identifiants valides a publier, aucun appel encore emis
    contract.publish_all(client, PUBLISH_FUNCTION, proposal_ids,
                         lambda row, proposal_id: inspect_publication(row, proposal_id, expected, mapping),
                         result, trace, checkpoint)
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
        outcome = item.get('result') or {}
        status = outcome.get('status') or item.get('classification')
        reason = outcome.get('reason') or outcome.get('error') or item.get('failure_kind')
        lines.append(f"publication {item['proposal_id']} : {status} cartes={outcome.get('cards', '-')} "
                     f"combats={outcome.get('fights', '-')} fiches_creees={len(outcome.get('fighters_created') or [])} "
                     f"fiches_mises_a_jour={len(outcome.get('fighters_updated') or [])} "
                     f"fiches_conservees={len(outcome.get('fighters_kept') or [])}"
                     + (f" raison={reason}" if reason else ''))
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
    trace = contract.new_trace()

    def work(checkpoint):
        report = json.loads(Path(args.report).read_text(encoding='utf-8'))
        client = supabase_client() if args.record else None
        return run(client, report, record=args.record, publish=args.publish, trace=trace, checkpoint=checkpoint)

    def finish(result):
        write_summary(summary_lines(result))

    return contract.guarded_main('pfl_card_create_run', Path(args.output), trace, work, stop_types=(StopRun,),
                                 finish=finish, announce=write_summary)


if __name__ == '__main__':
    raise SystemExit(main())

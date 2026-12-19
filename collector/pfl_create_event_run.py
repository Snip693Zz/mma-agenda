"""Creation automatique d'evenements officiels (PFL) : enregistrement des propositions puis publication.

Enchainement : collecte -> garde-fous -> propositions -> enregistrement (record_create_event_report_v1)
-> relecture des propositions -> publication (publish_create_event_v1). Chaque etape n'ecrit que si son drapeau est
actif, et la fonction SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est
contourne.

Contrat des reponses SQL (definitions relues en base le 14 decembre 2026 ; migrations 20261205172828 et 20261205174553) :
- record_create_event_report_v1 renvoie un objet jsonb unique : run_id, already_recorded, proposals_recorded,
  proposals_skipped, proposal_ids, agenda_writes=false (et report_sha256 a la premiere insertion). Le total attendu est
  le nombre de propositions envoyees. L'ordre de proposal_ids n'a aucune valeur : la correspondance avec les evenements
  se verifie par identifiants explicites (relecture de proposals, puis event_id retourne par la publication).
- publish_create_event_v1 renvoie toujours un objet jsonb unique, dont les cles sont exactement :
  published : status, proposal_id, event_id, agenda_writes=true, journal_writes=true ;
  already_published, disabled, duplicate_requires_review : status, agenda_writes=false, journal_writes=false.
  Toute autre branche leve une exception SQL.

La logique commune (enveloppe d'enregistrement, checkpoints, arret apres un resultat incertain, rapport) est dans
pfl_rpc_contract.py. Aucune nouvelle tentative n'est jamais faite : apres un resultat indetermine, les publications
restantes ne sont pas lancees et l'etat doit etre verifie avant toute relance.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
from pathlib import Path

try:
    from . import pfl_rpc_contract as contract
    from .create_event_proposals import build_proposals, event_id as build_event_id
except ImportError:
    import pfl_rpc_contract as contract
    from create_event_proposals import build_proposals, event_id as build_event_id

ORG = 'PFL'
MIN_CANDIDATES = 10
RECORD_FUNCTION = 'record_create_event_report_v1'
PUBLISH_FUNCTION = 'publish_create_event_v1'
PROPOSAL_KIND = 'create_event'
PUBLISHED_KEYS = contract.NON_WRITING_KEYS | {'proposal_id', 'event_id'}
ALREADY_DONE_STATUSES = ('already_published',)
REFUSAL_STATUSES = ('disabled', 'duplicate_requires_review')


class StopRun(Exception):
    """Arret volontaire : collecte en echec ou trop pauvre pour decider."""


def first_row(data):
    """Conserve pour compatibilite : ne plus utiliser pour une reponse d'ecriture (voir pfl_rpc_contract.single_row)."""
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


def expectations(report: dict) -> dict:
    """Evenements attendus, calcules sur le rapport envoye (avant tout appel RPC) : {event_id: {'source_url': ...}}."""
    proposals = report.get('proposals') if isinstance(report, dict) else None
    if not isinstance(proposals, list):
        raise contract.ReportShapeError('proposals_not_a_list')
    expected = {}
    for item in proposals:
        if not isinstance(item, dict):
            raise contract.ReportShapeError('proposal_not_an_object')
        event_id, url = item.get('event_id'), item.get('source_url')
        if not (contract.is_text(event_id) and contract.is_text(url)):
            raise contract.ReportShapeError('event_id_or_source_url_missing')
        if event_id in expected:
            raise contract.ReportShapeError('event_id_duplicated')
        if event_id != build_event_id(ORG, url):
            raise contract.ReportShapeError('event_id_differs_from_source_url')
        expected[event_id] = {'source_url': url}
    return expected


def inspect_publication(outcome, proposal_id=None, expected=None, mapping=None) -> tuple:
    """(classification, probleme) ; classification : published | already_done | review_required | disabled | indeterminate.

    Une reponse hors contrat est indeterminate, jamais published. expected : resultat de expectations(report) ;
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
        if not (contract.is_text(outcome.get('event_id')) and contract.is_text(outcome.get('proposal_id'))
                and (proposal_id is None or outcome['proposal_id'] == proposal_id)):
            return 'indeterminate', 'published_identity_invalid'
        if expected is not None and outcome['event_id'] not in expected:
            return 'indeterminate', 'published_event_unexpected'
        if mapping is not None and mapping.get(outcome['proposal_id']) != outcome['event_id']:
            return 'indeterminate', 'published_event_differs_from_proposal'
        return 'published', ''
    if status in ALREADY_DONE_STATUSES or status in REFUSAL_STATUSES:
        if set(outcome) != contract.NON_WRITING_KEYS:
            return 'indeterminate', 'response_envelope_ambiguous'
        if not (agenda is False and journal is False):
            return 'indeterminate', 'write_flags_contradict_status'
        if status in ALREADY_DONE_STATUSES:
            return 'already_done', ''
        return ('review_required' if status == 'duplicate_requires_review' else 'disabled'), ''
    return 'indeterminate', 'unknown_status'


def run(client, discovery: dict, listing_html: str, existing: list, *, record: bool, publish: bool,
        min_candidates: int = MIN_CANDIDATES, now: dt.datetime | None = None, trace: dict | None = None,
        checkpoint=None) -> tuple[dict, dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    check_inputs(discovery, existing, min_candidates)
    report = build_proposals(discovery, listing_html, existing, ORG, now.date().isoformat(), now.isoformat())
    report['generated_at'] = now.isoformat()
    result = {'mode': 'pfl_create_event_run', 'record': record, 'publish': bool(record and publish),
              'summary': report['summary'], 'recorded': None, 'published': [],
              'publication_skipped_provisional': 0,
              'publication_summary': contract.summarize_publication([])}
    if trace is not None:
        trace['partial_result'] = result
    if not record or not report['proposals']:
        return report, result
    expected = expectations(report)  # rapport inexploitable : arret ici, avant tout appel RPC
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
    proposal_ids = contract.check_record_response(recorded, len(report['proposals']))
    if not publish or not proposal_ids:
        return report, result
    mapping = contract.lookup_proposals(client, proposal_ids, recorded['run_id'], expected, PROPOSAL_KIND)
    eligible_event_ids = {item['event_id'] for item in report['proposals']
                          if item.get('date_status') == 'official'}
    eligible_proposal_ids = [proposal_id for proposal_id in proposal_ids
                             if mapping.get(proposal_id) in eligible_event_ids]
    result['publication_skipped_provisional'] = len(proposal_ids) - len(eligible_proposal_ids)
    if not eligible_proposal_ids:
        return report, result
    if trace is not None:
        trace['publication_prepared'] = len(eligible_proposal_ids)  # seules les dates officielles sont admissibles
    contract.publish_all(client, PUBLISH_FUNCTION, eligible_proposal_ids,
                         lambda row, proposal_id: inspect_publication(row, proposal_id, expected, mapping),
                         result, trace, checkpoint)
    return report, result


def supabase_client():
    from supabase import create_client

    url, key = os.environ.get('SUPABASE_URL'), os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not url or not key:
        raise contract.ConfigurationError('SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont requis')
    return create_client(url, key)


def main() -> int:
    parser = argparse.ArgumentParser(description='Creation automatique des evenements PFL')
    parser.add_argument('--discovery', default='reports/pfl-daily-discovery.json')
    parser.add_argument('--output', default='reports/pfl-create-event-result.json')
    parser.add_argument('--min-candidates', type=int, default=MIN_CANDIDATES)
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    trace = contract.new_trace()

    def work(checkpoint):
        discovery = json.loads(Path(args.discovery).read_text(encoding='utf-8'))
        client = supabase_client()
        existing = client.table('events').select('org,url,official_card_url,event_date').eq('org', ORG).execute().data or []
        try:
            from . import pfl_daily_discovery as discovery_module
        except ImportError:
            import pfl_daily_discovery as discovery_module
        listing_html = discovery_module.fetch_page(discovery_module.LISTING_URL)
        report, result = run(client, discovery, listing_html, existing, record=args.record, publish=args.publish,
                             min_candidates=args.min_candidates, trace=trace, checkpoint=checkpoint)
        result['report'] = report
        return result

    def finish(result):
        summary = result['publication_summary']
        print(json.dumps({'proposals': result['report']['summary']['proposals'], 'recorded': bool(result['recorded']),
                          'published': summary['published'], 'already_done': summary['already_done'],
                          'review_required': summary['review_required'], 'disabled': summary['disabled'],
                          'failed': summary['failed'], 'indeterminate': summary['indeterminate'],
                          'not_attempted': summary['not_attempted'],
                          'provisional_not_published': result.get('publication_skipped_provisional', 0),
                          'state': result['state'],
                          'results': [(p.get('result') or {}).get('status') for p in result['published']]},
                         ensure_ascii=False))

    return contract.guarded_main('pfl_create_event_run', Path(args.output), trace, work, stop_types=(StopRun,),
                                 finish=finish)


if __name__ == '__main__':
    raise SystemExit(main())

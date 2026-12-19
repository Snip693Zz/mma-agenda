"""Mise a jour automatique des evenements officiels (PFL) : enregistrement des propositions puis publication.

Enchainement : collecte -> comparaison -> rapport -> enregistrement (record_update_event_report_v1)
-> relecture des propositions -> publication (publish_update_event_v1). Chaque etape n'ecrit que si son drapeau est
actif, et la fonction SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est
contourne.

Contrat des reponses SQL (migrations 20261205200318 pour la publication, 20261205211746 pour l'enregistrement) :
- publish_update_event_v1 renvoie toujours un objet jsonb unique, dont les cles sont exactement :
  published : status, proposal_id, event_id, applied_updates, agenda_writes=true, journal_writes=true ;
  already_published, already_present, disabled : status, agenda_writes=false, journal_writes=false ;
  review_required : les memes cles plus un reason non vide. Toute autre branche leve une exception SQL.
- record_update_event_report_v1 renvoie un objet jsonb unique : run_id, already_recorded, proposals_recorded,
  proposals_skipped, proposal_ids, agenda_writes=false (et report_sha256 a la premiere insertion). Elle enregistre
  source_url tel qu'il figure dans le rapport (celui que build_update_proposals retient, y compris l'URL stockee en base
  quand elle differe de l'URL brute de la decouverte).

La logique commune est dans pfl_rpc_contract.py (PR #113) : validation de l'enveloppe d'enregistrement, relecture des
propositions (lookup_proposals), publication une par une avec arret apres un resultat incertain, checkpoints ecrits
avant chaque RPC d'ecriture, etats d'ecriture (publication_resolved, publication_resolved_incomplete,
publication_state_unknown), rapport final et code de sortie. Ce module ne garde que ce qui est propre aux mises a jour :
les attentes calculees sur le rapport (evenement, source_url, changements) et la validation metier de la reponse de
publication (inspect_outcome). La relecture ne remplace pas les validations SQL de la publication.

Avant le premier appel de publication, le lot complet des propositions annoncees est relu et rapproche du rapport : type
update_event, statut pending, run d'ingestion retourne par l'enregistrement, evenement et source_url du rapport, aucun
identifiant manquant, supplementaire ou duplique. Au moindre ecart, aucune publication n'est lancee (rapport
proposal_lookup_invalid, code de sortie 1) ; l'enregistrement, lui, a deja pu avoir lieu.

Aucune nouvelle tentative n'est jamais faite : apres un resultat indetermine, les publications restantes ne sont pas
lancees et l'etat doit etre verifie avant toute relance.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import re
from pathlib import Path

try:
    from . import pfl_rpc_contract as contract
    from .pfl_create_event_run import StopRun, check_inputs, supabase_client
    from .update_event_proposals import build_update_proposals
except ImportError:
    import pfl_rpc_contract as contract
    from pfl_create_event_run import StopRun, check_inputs, supabase_client
    from update_event_proposals import build_update_proposals

ORG = 'PFL'
MIN_CANDIDATES = 10
EVENT_COLUMNS = 'id,org,url,official_card_url,event_date,title,place,official'
RECORD_FUNCTION = 'record_update_event_report_v1'
PUBLISH_FUNCTION = 'publish_update_event_v1'
PROPOSAL_KIND = 'update_event'

REPORT_FIELDS = ('event_date', 'place', 'title')
UPDATE_FIELDS = REPORT_FIELDS + ('official',)
ALREADY_DONE_STATUSES = ('already_published', 'already_present')
REFUSAL_STATUSES = ('review_required', 'disabled')
PUBLISHED_KEYS = contract.NON_WRITING_KEYS | {'proposal_id', 'event_id', 'applied_updates'}
DATE_RE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')


def _valid_date(value) -> bool:
    """Format AAAA-MM-JJ ET date calendaire reelle (le SQL fait val::date avant d'ecrire)."""
    if not (isinstance(value, str) and DATE_RE.fullmatch(value)):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def expectations(report: dict, existing: list[dict]) -> dict:
    """Attentes liees a l'etat officiel relu avant l'enregistrement.

    Chaque entree contient source_url, changes et promote_official. L'etat officiel doit etre un booleen :
    la fonction SQL ecrit official=true meme lorsque sa reponse n'ajoute pas de transition explicite pour NULL.
    """
    if not isinstance(existing, list):
        raise contract.ReportShapeError('existing_events_not_a_list')
    existing_by_id = {event.get('id'): event for event in existing if isinstance(event, dict)}
    proposals = report.get('proposals') if isinstance(report, dict) else None
    if not isinstance(proposals, list):
        raise contract.ReportShapeError('proposals_not_a_list')
    expected = {}
    for item in proposals:
        if not isinstance(item, dict):
            raise contract.ReportShapeError('proposal_not_an_object')
        event_id, updates, current = item.get('event_id'), item.get('updates'), item.get('expected_current')
        if not contract.is_text(event_id) or event_id in expected:
            raise contract.ReportShapeError('event_id_missing_or_duplicated')
        if not contract.is_text(item.get('source_url')):
            raise contract.ReportShapeError('source_url_missing')
        event = existing_by_id.get(event_id)
        if event is None or not isinstance(event.get('official'), bool):
            raise contract.ReportShapeError('existing_event_official_invalid')
        if not (isinstance(updates, list) and 1 <= len(updates) <= len(REPORT_FIELDS) and isinstance(current, dict)):
            raise contract.ReportShapeError('updates_or_expected_current_invalid')
        wanted = {}
        for update in updates:
            field, value = (update.get('field'), update.get('proposed_value')) if isinstance(update, dict) else (None, None)
            if field not in REPORT_FIELDS or field in wanted or not contract.is_text(value):
                raise contract.ReportShapeError('update_invalid')
            if field not in current:
                raise contract.ReportShapeError('expected_current_field_missing')
            wanted[field] = value.strip(' ')
        expected[event_id] = {'source_url': item['source_url'],
                              'changes': {field: (current.get(field), value) for field, value in wanted.items()
                                          if current.get(field) != value},
                              'promote_official': event['official'] is False}
    return expected


def _applied_problem(applied, entry) -> str:
    if not (isinstance(applied, list) and 1 <= len(applied) <= len(UPDATE_FIELDS)):
        return 'published_updates_invalid'
    seen = []
    for item in applied:
        if not (isinstance(item, dict) and set(item) == {'field', 'from', 'to'}):
            return 'published_updates_invalid'
        field, before, after = item['field'], item['from'], item['to']
        if field not in UPDATE_FIELDS or field in seen or (before is not None and not isinstance(before, str)) or not contract.is_text(after):
            return 'published_updates_invalid'
        seen.append(field)
        if field == 'official':
            if (before, after) != ('false', 'true'):
                return 'published_updates_invalid'
            continue
        if before == after:
            return 'published_update_without_change'
        if before is None and field != 'event_date':
            if entry is None or field not in entry.get('changes', {}) or entry['changes'][field][0] is not None:
                return 'published_updates_mismatch'
        if field == 'event_date' and not (_valid_date(before) and _valid_date(after)):
            return 'published_updates_invalid'
    if entry is not None:
        applied_fields = {item['field']: item for item in applied}
        expected_fields = set(entry['changes'])
        if entry.get('promote_official', False):
            expected_fields.add('official')
        if set(applied_fields) != expected_fields:
            return 'published_updates_mismatch'
        for field, item in applied_fields.items():
            if field != 'official' and (item['from'], item['to']) != entry['changes'][field]:
                return 'published_updates_mismatch'
    return ''


def inspect_outcome(outcome, proposal_id=None, expected=None, mapping=None) -> tuple:
    """(classification, probleme) ; classification : published | already_done | review_required | disabled | indeterminate.

    expected : resultat de expectations(report, existing) ; permet de verifier que l'evenement retourne et les changements
    annonces sont bien ceux du rapport enregistre. mapping : {proposal_id: event_id} issu de la relecture de proposals ;
    l'evenement retourne doit etre celui de la proposition publiee. Une reponse hors contrat est indeterminate, jamais
    published.
    """
    if not isinstance(outcome, dict):
        return 'indeterminate', 'response_not_an_object'
    status = outcome.get('status')
    agenda, journal = outcome.get('agenda_writes'), outcome.get('journal_writes')
    if status == 'published':
        if set(outcome) - PUBLISHED_KEYS:
            return 'indeterminate', 'response_envelope_ambiguous'
        if not (agenda is True and journal is True):
            return 'indeterminate', 'write_flags_contradict_status'
        if not (contract.is_text(outcome.get('event_id')) and contract.is_text(outcome.get('proposal_id'))
                and (proposal_id is None or outcome['proposal_id'] == proposal_id)):
            return 'indeterminate', 'published_identity_invalid'
        entry = None
        if expected is not None:
            entry = expected.get(outcome['event_id'])
            if entry is None:
                return 'indeterminate', 'published_event_unexpected'
        if mapping is not None and mapping.get(outcome['proposal_id']) != outcome['event_id']:
            return 'indeterminate', 'published_event_differs_from_proposal'
        problem = _applied_problem(outcome.get('applied_updates'), entry)
        return ('indeterminate', problem) if problem else ('published', '')
    if status in ALREADY_DONE_STATUSES or status in REFUSAL_STATUSES:
        if set(outcome) - (contract.REVIEW_KEYS if status == 'review_required' else contract.NON_WRITING_KEYS):
            return 'indeterminate', 'response_envelope_ambiguous'
        if not (agenda is False and journal is False):
            return 'indeterminate', 'write_flags_contradict_status'
        if status == 'review_required' and not contract.is_text(outcome.get('reason')):
            return 'indeterminate', 'review_reason_missing'
        return ('already_done' if status in ALREADY_DONE_STATUSES else status), ''
    return 'indeterminate', 'unknown_status'


def classify_outcome(outcome, proposal_id=None, expected=None, mapping=None) -> str:
    return inspect_outcome(outcome, proposal_id, expected, mapping)[0]


def run(client, discovery: dict, existing: list, *, record: bool, publish: bool,
        min_candidates: int = MIN_CANDIDATES, now: dt.datetime | None = None, trace: dict | None = None,
        checkpoint=None) -> tuple[dict, dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    check_inputs(discovery, existing, min_candidates)
    report = build_update_proposals(discovery, existing, ORG, now.date().isoformat(), now.isoformat())
    result = {'mode': 'pfl_update_event_run', 'record': record, 'publish': bool(record and publish),
              'summary': report['summary'], 'recorded': None, 'published': [],
              'publication_skipped_provisional': 0,
              'publication_summary': contract.summarize_publication([])}
    if trace is not None:
        trace['partial_result'] = result
    if not record or not report['proposals']:
        return report, result
    expected = expectations(report, existing)  # rapport inexploitable : arret ici, avant tout appel RPC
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
    # Relecture du lot complet AVANT le premier appel de publication : aucune publication sur la seule foi de la reponse.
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
                         lambda row, proposal_id: inspect_outcome(row, proposal_id, expected, mapping),
                         result, trace, checkpoint)
    return report, result


def main() -> int:
    parser = argparse.ArgumentParser(description='Mise a jour automatique des evenements PFL')
    parser.add_argument('--discovery', default='reports/pfl-daily-discovery.json')
    parser.add_argument('--output', default='reports/pfl-update-event-result.json')
    parser.add_argument('--min-candidates', type=int, default=MIN_CANDIDATES)
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    trace = contract.new_trace()

    def work(checkpoint):
        discovery = json.loads(Path(args.discovery).read_text(encoding='utf-8'))
        client = supabase_client()
        existing = client.table('events').select(EVENT_COLUMNS).eq('org', ORG).execute().data or []
        report, result = run(client, discovery, existing, record=args.record, publish=args.publish,
                             min_candidates=args.min_candidates, trace=trace, checkpoint=checkpoint)
        result['report'] = report
        return result

    def finish(result):
        summary = result['publication_summary']
        print(json.dumps({'proposals': result['report']['summary']['proposals'],
                          'skipped': result['report']['summary']['skipped'], 'recorded': bool(result['recorded']),
                          'published': summary['published'], 'already_done': summary['already_done'],
                          'review_required': summary['review_required'], 'disabled': summary['disabled'],
                          'failed': summary['failed'], 'indeterminate': summary['indeterminate'],
                          'not_attempted': summary['not_attempted'],
                          'provisional_not_published': result.get('publication_skipped_provisional', 0),
                          'state': result['state'],
                          'results': [(p.get('result') or {}).get('status') for p in result['published']]},
                         ensure_ascii=False))

    return contract.guarded_main('pfl_update_event_run', Path(args.output), trace, work, stop_types=(StopRun,),
                                 finish=finish)


if __name__ == '__main__':
    raise SystemExit(main())

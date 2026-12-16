"""Contrat commun des chaines PFL de creation (evenements, cartes) : validation stricte des reponses Supabase.

Ce module ne se connecte a rien. Il fournit aux scripts pfl_create_event_run.py et pfl_card_create_run.py :
- la validation de l'enveloppe renvoyee par une fonction SQL d'enregistrement (premier enregistrement ou rejeu) ;
- la lecture prealable (lecture seule) des propositions enregistrees, avec verification par identifiants explicites ;
- une boucle de publication qui n'envoie plus rien apres un resultat incertain ;
- les checkpoints ecrits avant chaque appel RPC susceptible d'ecrire, la trace d'avancement et le rapport final.

Etats d'une publication (phase) : confirmed (reponse coherente, status published), answered (refus ou etat deja
atteint, repondu sans ecriture), indeterminate (appel lance, reponse absente, mal formee, ambigue ou incoherente : une
ecriture a pu avoir lieu), not_launched (la requete n'a pas pu etre construite ou le checkpoint n'a pas pu etre sauvegarde : rien
n'a ete envoye), not_attempted (non tentee apres un resultat indetermine ou un checkpoint non sauvegarde).
Aucune nouvelle tentative n'est jamais faite par ce module.

Etat d'ecriture du rapport (state) : no_write_possible, record_state_unknown, record_answered_no_publication_launched,
puis, une fois au moins un appel de publication lance :
- publication_state_unknown : au moins un appel lance reste sans reponse classee (interruption, exception apres envoi,
  reponse absente, mal formee, ambigue ou incoherente) ou les traces ne permettent pas de prouver le contraire ;
- publication_resolved : tous les appels lances ont recu une reponse coherente et tous les elements prepares ont ete traites ;
- publication_resolved_incomplete : les appels lances sont resolus, mais certains elements prepares n'ont pas ete envoyes
  (requete non construite, checkpoint non sauvegarde, elements non traites). Aucune incertitude : ce qui n'a pas ete envoye
  n'a rien ecrit.
Dans le doute, l'etat reste publication_state_unknown : une reponse invalide, une exception apres envoi ou un resultat
indetermine ne deviennent jamais un succes. Le code de sortie ne depend pas de cet etat (voir exit_code_for).

Checkpoints : avant chaque RPC d'ecriture (enregistrement, publication), le rapport est sauvegarde sur disque avec
launch_pending = {step, proposal_id} et un etat prudent (record_state_unknown ou publication_state_unknown). Si cette
sauvegarde echoue, le RPC n'est PAS lance (CheckpointError).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

UUID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
SHA256_RE = re.compile(r'[0-9a-f]{64}')
SECRET_RE = re.compile(r'eyJ[A-Za-z0-9_\-.]{10,}|sb_[a-z]+_[A-Za-z0-9_\-]{8,}|[Bb]earer\s+\S+')
NON_WRITING_KEYS = frozenset({'status', 'agenda_writes', 'journal_writes'})
REVIEW_KEYS = NON_WRITING_KEYS | {'reason'}
RECORD_KEYS = frozenset({'run_id', 'already_recorded', 'proposals_recorded', 'proposals_skipped', 'proposal_ids',
                         'agenda_writes', 'report_sha256'})
CLASSIFICATIONS = ('published', 'already_done', 'review_required', 'disabled', 'failed', 'indeterminate', 'not_attempted')
PROPOSAL_COLUMNS = 'id,ingest_run_id,kind,status,source_url,event_id'
RETRY_GUIDANCE = ('Ne pas relancer a l aveugle : verifier d abord dans Supabase (proposals, ingest_runs, publication_log) '
                  'ce qui a ete ecrit avant toute relance.')
# Phase d'une entree de publication -> classifications admises. Toute autre combinaison empeche de conclure.
PHASE_CLASSIFICATIONS = {'confirmed': ('published',), 'answered': ('already_done', 'review_required', 'disabled'),
                         'indeterminate': ('indeterminate',), 'not_launched': ('failed',),
                         'not_attempted': ('not_attempted',)}
LAUNCHED_PHASES = ('confirmed', 'answered', 'indeterminate')
UNSENT_PHASES = ('not_launched', 'not_attempted')
UNCERTAIN_STATES = ('record_state_unknown', 'publication_state_unknown')


class ConfigurationError(RuntimeError):
    """Configuration absente (variables d'environnement). Sous-classe de RuntimeError par compatibilite."""


class ReportShapeError(Exception):
    """Rapport d'entree inexploitable : detecte avant tout appel RPC, aucune ecriture n'a eu lieu."""


class CheckpointError(Exception):
    """Le checkpoint precedant un appel RPC d'ecriture n'a pas pu etre sauvegarde : le RPC n'a PAS ete lance."""

    def __init__(self, step, proposal_id, problem):
        super().__init__('Checkpoint %s non sauvegarde (%s) : appel RPC non lance' % (step, problem))
        self.step, self.proposal_id, self.problem = step, proposal_id, problem


class RecordContractError(Exception):
    """Reponse de la fonction d'enregistrement non conforme au contrat. L'appel a pu ecrire avant cette detection."""

    def __init__(self, problems, recorded):
        super().__init__("Reponse invalide de l'enregistrement : " + ', '.join(problems))
        self.problems, self.recorded = list(problems), recorded


class ProposalLookupError(Exception):
    """Les propositions relues en base ne correspondent pas a l'enregistrement : aucune publication n'est lancee."""

    def __init__(self, problems, detail=None):
        super().__init__('Propositions relues non conformes : ' + ', '.join(problems))
        self.problems, self.detail = list(problems), detail


def scrub(text, limit: int = 200) -> str:
    """Texte d'erreur borne, sans jeton ni cle reconnaissable."""
    return SECRET_RE.sub('[redacted]', str(text))[:limit]


def bounded(value, limit: int = 4000) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = repr(value)
    text = SECRET_RE.sub('[redacted]', text)
    return text if len(text) <= limit else text[:limit] + '...[tronque]'


def error_info(error) -> dict:
    return {'status': 'error', 'error_type': type(error).__name__,
            'error_code': str(getattr(error, 'code', '') or '')[:20], 'error': scrub(error)}


def is_text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def is_count(value) -> bool:
    return type(value) is int and value >= 0


def is_uuid(value) -> bool:
    return isinstance(value, str) and UUID_RE.fullmatch(value) is not None


def classify_failure(error) -> str:
    """Nature d'un echec, deduite du type de l'exception et jamais de son message."""
    if isinstance(error, ConfigurationError):
        return 'configuration'
    if isinstance(error, ReportShapeError):
        return 'report_shape_invalid'
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        return 'invalid_input'
    if isinstance(error, OSError):
        return 'io'
    return 'unexpected'


def single_row(data) -> tuple:
    """(ligne, probleme) : un objet unique, ou une liste d'exactement un objet. Tout autre cas est ambigu."""
    if isinstance(data, dict):
        return data, ''
    if isinstance(data, list):
        if len(data) != 1:
            return None, 'response_cardinality_invalid'
        if not isinstance(data[0], dict):
            return None, 'response_not_an_object'
        return data[0], ''
    return None, 'response_not_an_object'


def check_record_response(recorded, total: int) -> list:
    """Valide strictement la reponse d'une fonction d'enregistrement et renvoie proposal_ids (ou leve RecordContractError).

    total : nombre d'elements envoyes qui peuvent donner lieu a une proposition (au moins 1). Pour les evenements, c'est
    len(proposals) ; pour les cartes, c'est le nombre d'entrees dont status vaut card_candidate (et non len(events)).
    Premiere insertion : report_sha256 present, proposals_recorded == len(proposal_ids) et
    proposals_recorded + proposals_skipped == total. Rejeu (already_recorded vrai) : les deux compteurs valent 0 et
    proposal_ids (propositions encore en attente du run) ne depasse pas total. Une liste vide est legitime.
    run_id doit toujours etre un UUID canonique, car total >= 1.
    """
    if type(total) is not int or total < 1:
        raise ValueError('total doit etre un entier >= 1')
    if not isinstance(recorded, dict):
        raise RecordContractError(['response_not_an_object'], recorded)
    problems = []
    if set(recorded) - RECORD_KEYS:
        problems.append('response_envelope_ambiguous')
    flag, ids = recorded.get('already_recorded'), recorded.get('proposal_ids')
    if not isinstance(flag, bool):
        problems.append('already_recorded_invalid')
    if not (isinstance(ids, list) and all(is_uuid(item) for item in ids) and len(set(ids)) == len(ids)):
        problems.append('proposal_ids_invalid')
    for key in ('proposals_recorded', 'proposals_skipped'):
        if not is_count(recorded.get(key)):
            problems.append(key + '_invalid')
    if recorded.get('agenda_writes') is not False:
        problems.append('agenda_writes_not_false')
    if not is_uuid(recorded.get('run_id')):
        problems.append('run_id_invalid')
    if 'report_sha256' in recorded and not (isinstance(recorded['report_sha256'], str)
                                            and SHA256_RE.fullmatch(recorded['report_sha256'])):
        problems.append('report_sha256_invalid')
    if not problems:
        done, skipped = recorded['proposals_recorded'], recorded['proposals_skipped']
        if flag is False:
            if 'report_sha256' not in recorded:
                problems.append('report_sha256_missing')
            if done != len(ids):
                problems.append('recorded_differs_from_ids')
            if done + skipped != total:
                problems.append('counters_differ_from_total')
        else:
            if done != 0 or skipped != 0:
                problems.append('replay_counters_not_zero')
            if len(ids) > total:
                problems.append('replay_ids_exceed_total')
    if problems:
        raise RecordContractError(problems, recorded)
    return ids


def lookup_proposals(client, proposal_ids, run_id, expected: dict, kind: str) -> dict:
    """Relit (lecture seule) les propositions annoncees et verifie la correspondance par identifiants explicites.

    expected : {event_id: {'source_url': ...}} calcule sur le rapport envoye. Chaque identifiant annonce doit exister une
    seule fois, avoir le type attendu, l'etat pending, le run d'ingestion retourne par l'enregistrement, un event_id et une
    source_url du rapport, et deux propositions ne peuvent pas viser le meme evenement. L'ordre n'est jamais utilise.
    Cette lecture ne remplace pas les validations SQL de la publication. Renvoie {proposal_id: event_id}.
    """
    ids = list(proposal_ids)
    try:
        raw = client.table('proposals').select(PROPOSAL_COLUMNS).in_('id', ids).execute().data
    except Exception as error:
        raise ProposalLookupError(['lookup_failed'], error_info(error))
    if not isinstance(raw, list):
        raise ProposalLookupError(['lookup_response_not_a_list'], bounded(raw, 500))
    problems, found, events = [], {}, set()
    for row in raw:
        if not isinstance(row, dict) or not is_uuid(row.get('id')):
            problems.append('lookup_row_invalid')
            continue
        if row['id'] in found:
            problems.append('lookup_row_duplicated')
            continue
        found[row['id']] = row
    if set(found) != set(ids):
        problems.append('lookup_ids_differ')
    mapping = {}
    for proposal_id, row in found.items():
        entry = expected.get(row.get('event_id')) if isinstance(row.get('event_id'), str) else None
        if row.get('kind') != kind:
            problems.append('lookup_kind_unexpected')
        if row.get('status') != 'pending':
            problems.append('lookup_status_not_pending')
        if row.get('ingest_run_id') != run_id:
            problems.append('lookup_run_differs')
        if entry is None:
            problems.append('lookup_event_unexpected')
            continue
        if row.get('source_url') != entry['source_url']:
            problems.append('lookup_source_url_differs')
        if row['event_id'] in events:
            problems.append('lookup_event_duplicated')
        events.add(row['event_id'])
        mapping[proposal_id] = row['event_id']
    if problems:
        raise ProposalLookupError(sorted(set(problems)))
    return mapping


def new_trace() -> dict:
    return {'record_rpc_called': False, 'record_response_received': False, 'publication_prepared': 0,
            'publication_rpc_executions_started': 0, 'launch_intent': None, 'checkpoint_failure': None,
            'partial_result': None}


def arm_launch(trace, checkpoint, step, proposal_id) -> None:
    """Declare l'intention d'appeler un RPC d'ecriture et sauvegarde le checkpoint AVANT tout envoi.

    L'intention est posee avant la sauvegarde : le rapport persistant decrit donc un etat prudent. Si la sauvegarde
    echoue, l'intention est retiree (rien n'a ete envoye), l'echec est trace et CheckpointError est levee.
    """
    if trace is not None:
        trace['launch_intent'] = {'step': step, 'proposal_id': proposal_id}
    if checkpoint is None:
        return
    problem = checkpoint(step, proposal_id)
    if problem is not None:
        problem = str(problem)[:60]
        if trace is not None:
            trace['launch_intent'] = None
            trace['checkpoint_failure'] = {'step': step, 'proposal_id': proposal_id, 'error_type': problem}
        raise CheckpointError(step, proposal_id, problem)


def write_report(target: Path, payload: dict):
    """Ecrit le rapport par remplacement atomique. Renvoie None si tout va bien, sinon le nom du type d'erreur."""
    try:
        temporary = target.with_name(target.name + '.tmp')
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(temporary, target)
    except Exception as error:
        return type(error).__name__
    return None


def publication_resolution(trace: dict, started: int) -> str:
    """Etat d'ecriture une fois `started` (> 0) appels de publication lances, deduit des entrees du rapport.

    Ne renvoie publication_resolved ou publication_resolved_incomplete que si chaque appel lance a une entree dont la phase
    et la classification sont coherentes et aucune n'est indeterminee. Tout autre cas (entrees absentes ou illisibles,
    moins d'entrees que d'appels lances, phase inconnue, classification contradictoire) reste publication_state_unknown.
    """
    partial = trace.get('partial_result')
    entries = partial.get('published') if isinstance(partial, dict) else None
    if not isinstance(entries, list):
        return 'publication_state_unknown'
    for item in entries:
        if not isinstance(item, dict) or item.get('classification') not in PHASE_CLASSIFICATIONS.get(item.get('phase'), ()):
            return 'publication_state_unknown'
    launched = [item for item in entries if item['phase'] in LAUNCHED_PHASES]
    if len(launched) != started or any(item['phase'] == 'indeterminate' for item in launched):
        return 'publication_state_unknown'
    if any(item['phase'] in UNSENT_PHASES for item in entries) or len(entries) < trace.get('publication_prepared', 0):
        return 'publication_resolved_incomplete'
    return 'publication_resolved'


def state_of(trace: dict) -> str:
    """Etat d'ecriture deduit des compteurs de suivi, sans jamais affirmer plus que ce qui est prouve."""
    intent = trace.get('launch_intent')
    if intent:
        return 'publication_state_unknown' if intent.get('step') == 'publish' else 'record_state_unknown'
    started = trace.get('publication_rpc_executions_started', 0)
    if started > 0:
        return publication_resolution(trace, started)
    if trace.get('record_rpc_called') and not trace.get('record_response_received'):
        return 'record_state_unknown'
    if trace.get('record_rpc_called'):
        return 'record_answered_no_publication_launched'
    return 'no_write_possible'


def trace_view(trace: dict) -> dict:
    state = state_of(trace)
    view = {'state': state, 'record_rpc_called': trace['record_rpc_called'],
            'record_response_received': trace['record_response_received'],
            'writes_possible': state != 'no_write_possible',
            'publication_prepared': trace['publication_prepared'],
            'publication_rpc_executions_started': trace['publication_rpc_executions_started'],
            'publication_attempted': trace['publication_rpc_executions_started'] > 0,
            'launch_pending': dict(trace['launch_intent']) if trace.get('launch_intent') else None}
    if trace.get('checkpoint_failure'):
        view['checkpoint_failure'] = dict(trace['checkpoint_failure'])
    partial = trace.get('partial_result')
    if partial is not None:
        view['publication_entries'] = [{'proposal_id': item.get('proposal_id'), 'phase': item.get('phase'),
                                        'classification': item.get('classification')} for item in partial['published']]
    if state in UNCERTAIN_STATES:
        view['retry_guidance'] = RETRY_GUIDANCE
    return view


def summarize_publication(entries: list) -> dict:
    summary = {'examined': len(entries), 'published': 0, 'already_done': 0, 'review_required': 0, 'disabled': 0,
               'failed': 0, 'indeterminate': 0, 'not_attempted': 0}
    for entry in entries:
        classification = entry.get('classification')
        summary[classification if classification in CLASSIFICATIONS else 'indeterminate'] += 1
    return summary


def exit_code_for(result: dict) -> int:
    """0 si rien n'est echoue, indetermine ou non tente ; les refus fonctionnels explicites ne comptent pas."""
    summary = result.get('publication_summary') or {}
    return 1 if (summary.get('failed') or summary.get('indeterminate') or summary.get('not_attempted')) else 0


def _publish_one(client, function_name, proposal_id, inspect, trace, checkpoint) -> dict:
    entry = {'proposal_id': proposal_id}
    try:
        query = client.rpc(function_name, {'p_proposal_id': proposal_id})  # construction : rien n'est envoye
    except Exception as error:
        return {**entry, 'phase': 'not_launched', 'classification': 'failed', 'failure_kind': 'rpc_not_built',
                'result': error_info(error)}
    arm_launch(trace, checkpoint, 'publish', proposal_id)  # checkpoint sauvegarde avant l'envoi, sinon CheckpointError
    if trace is not None:
        trace['publication_rpc_executions_started'] += 1  # execute() va etre lance : engage, sans preuve de reception
    try:
        try:
            raw = query.execute().data
        finally:
            if trace is not None:
                trace['launch_intent'] = None  # le compteur ci-dessus porte desormais l'incertitude
    except Exception as error:
        return {**entry, 'phase': 'indeterminate', 'classification': 'indeterminate',
                'failure_kind': 'exception_after_launch', 'result': error_info(error)}
    row, problem = single_row(raw)
    if problem:
        return {**entry, 'phase': 'indeterminate', 'classification': 'indeterminate', 'failure_kind': problem,
                'result': {'status': 'unreadable', 'raw': bounded(raw, 500)}}
    classification, problem = inspect(row, proposal_id)
    entry.update(result=row, classification=classification)
    if classification == 'indeterminate':
        entry.update(phase='indeterminate', failure_kind=problem)
    else:
        entry['phase'] = 'confirmed' if classification == 'published' else 'answered'
    return entry


def publish_all(client, function_name, proposal_ids, inspect, result, trace, checkpoint) -> None:
    """Publie une proposition a la fois, dans l'ordre fourni, et s'arrete des qu'un resultat est incertain.

    inspect(reponse, proposal_id) -> (classification, probleme). Apres un resultat indetermine, ou un checkpoint non
    sauvegarde, les propositions restantes sont consignees not_attempted et aucun appel n'est emis.
    """
    halted = False
    ids = list(proposal_ids)
    for position, proposal_id in enumerate(ids):
        if halted:
            result['published'].append({'proposal_id': proposal_id, 'phase': 'not_attempted',
                                        'classification': 'not_attempted',
                                        'failure_kind': 'halted_after_indeterminate_result', 'result': None})
        else:
            try:
                entry = _publish_one(client, function_name, proposal_id, inspect, trace, checkpoint)
            except CheckpointError:
                result['published'].append({'proposal_id': proposal_id, 'phase': 'not_launched', 'classification': 'failed',
                                            'failure_kind': 'checkpoint_not_saved', 'result': None})
                for later in ids[position + 1:]:
                    result['published'].append({'proposal_id': later, 'phase': 'not_attempted',
                                                'classification': 'not_attempted',
                                                'failure_kind': 'halted_after_checkpoint_failure', 'result': None})
                result['publication_summary'] = summarize_publication(result['published'])
                raise
            result['published'].append(entry)
            halted = entry['classification'] == 'indeterminate'
        result['publication_summary'] = summarize_publication(result['published'])


def guarded_main(mode, target: Path, trace: dict, work, *, stop_types=(), finish=None, announce=None) -> int:
    """Squelette commun des main() : rapport ecrit avant tout appel, checkpoints, classement des echecs, code de sortie.

    work(checkpoint) -> result (dict). stop_types : exceptions d'arret controle (statut stopped). finish(result) affiche le
    resultat d'un run termine ; announce(lignes) affiche un echec (par exemple dans le resume du run).
    """
    def emit_failure(payload: dict) -> int:
        failure = {'mode': mode, **payload, **trace_view(trace), 'exit_code': 1}
        problem = write_report(target, failure)
        console = {'status': failure.get('status'), 'error_kind': failure.get('error_kind'),
                   'state': failure['state'], 'writes_possible': failure['writes_possible']}
        if problem:
            console.update(report_written=False, report_error_type=problem,
                           publication_entries=failure.get('publication_entries', []))
            print('::error::%s : rapport non ecrit (%s)' % (mode, problem))
        print(json.dumps(console, ensure_ascii=False))
        if announce is not None:
            announce(['%s : %s ; etat=%s' % (failure.get('status'), failure.get('error_kind') or failure.get('reason') or '-',
                                              failure['state'])])
        return 1

    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except Exception as error:
        print('::error::%s : dossier de sortie inutilisable (%s) ; aucune ecriture tentee' % (mode, type(error).__name__))
        print(json.dumps({'status': 'error', 'error_kind': 'output_unavailable', 'state': 'no_write_possible',
                          'writes_possible': False, 'report_written': False}, ensure_ascii=False))
        return 1
    problem = write_report(target, {'mode': mode, 'status': 'started', 'state': 'no_write_possible'})
    if problem:
        print('::error::%s : rapport non ecrit (%s) ; aucune ecriture tentee' % (mode, problem))
        print(json.dumps({'status': 'error', 'error_kind': 'output_unavailable', 'state': 'no_write_possible',
                          'writes_possible': False, 'report_written': False}, ensure_ascii=False))
        return 1

    def checkpoint(step, proposal_id):
        return write_report(target, {'mode': mode, 'status': 'in_progress', 'step': step,
                                     'proposal_id': proposal_id, **trace_view(trace)})

    try:
        result = work(checkpoint)
    except stop_types as error:
        return emit_failure({'status': 'stopped', 'reason': scrub(error, 300)})
    except CheckpointError as error:
        return emit_failure({
            'status': 'error', 'error_kind': 'checkpoint_not_saved', 'reason': scrub(error, 300), 'step': error.step,
            'proposal_id': error.proposal_id, 'checkpoint_error_type': error.problem, 'rpc_launched': False,
            'writes_note': "Le checkpoint precedant l'appel n'a pas pu etre sauvegarde : l'appel RPC concerne n'a pas ete "
                           "lance. Les etats ci-dessous ne portent que sur les appels deja lances avant cet incident."})
    except RecordContractError as error:
        recorded = error.recorded
        return emit_failure({
            'status': 'error', 'error_kind': 'record_contract_invalid', 'reason': scrub(error, 300),
            'problems': error.problems,
            'writes_note': "L'appel d'enregistrement a pu ecrire dans Supabase avant la detection de l'anomalie : rien n'a "
                           "ete verifie, repare ni supprime. Le run_id (s'il est un UUID valide) et la reponse brute bornee "
                           "sont conserves pour verification manuelle ; aucune publication n'a ete lancee.",
            'run_id': recorded.get('run_id') if isinstance(recorded, dict) and is_uuid(recorded.get('run_id')) else None,
            'recorded_response': bounded(recorded)})
    except ProposalLookupError as error:
        return emit_failure({
            'status': 'error', 'error_kind': 'proposal_lookup_invalid', 'reason': scrub(error, 300),
            'problems': error.problems, 'detail': bounded(error.detail, 600),
            'writes_note': "L'enregistrement a ete effectue mais la relecture des propositions est non conforme : aucune "
                           "publication n'a ete lancee. Verifier les propositions du run dans Supabase."})
    except Exception as error:
        return emit_failure({'status': 'error', 'error_kind': classify_failure(error),
                             'reason': '%s: %s' % (type(error).__name__, scrub(error, 300))})
    except BaseException as error:  # interruption (KeyboardInterrupt, SystemExit) : etat a verifier, puis on laisse passer
        emit_failure({'status': 'interrupted', 'error_kind': 'interrupted', 'reason': type(error).__name__})
        raise
    result['exit_code'] = exit_code_for(result)
    result.update(trace_view(trace))
    summary = result['publication_summary']
    result['publication_progress'] = {'prepared': trace['publication_prepared'],
                                      'rpc_executions_started': trace['publication_rpc_executions_started'],
                                      'confirmed': summary['published']}
    problem = write_report(target, result)
    if problem:
        result['exit_code'] = 1
        print('::error::%s : rapport final non ecrit (%s) ; le resultat est resume ci-dessous' % (mode, problem))
        print(json.dumps({'status': 'report_not_written', 'report_error_type': problem, 'state': result['state'],
                          'publication_summary': summary,
                          'publication_entries': result.get('publication_entries', [])}, ensure_ascii=False))
    if finish is not None:
        finish(result)
    if summary['failed'] or summary['indeterminate'] or summary['not_attempted']:
        print('::error::%s : %d echec(s), %d resultat(s) indetermine(s), %d non tentee(s) ; %s'
              % (mode, summary['failed'], summary['indeterminate'], summary['not_attempted'], RETRY_GUIDANCE))
    refused = summary['review_required'] + summary['disabled']
    if refused:
        print('::warning::%s : %d proposition(s) non publiee(s) par refus explicite (review_required ou disabled)'
              % (mode, refused))
    return result['exit_code']

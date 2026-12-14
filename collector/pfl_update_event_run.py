"""Mise a jour automatique des evenements officiels (PFL) : enregistrement des propositions puis publication.

Enchainement : collecte -> comparaison -> rapport -> enregistrement (record_update_event_report_v1)
-> publication (publish_update_event_v1). Chaque etape n'ecrit que si son drapeau est actif, et la fonction
SQL ne publie rien tant que la politique de l'organisation est desactivee. Aucun blocage n'est contourne.

Contrat des reponses SQL (migrations 20261205200318 pour la publication, 20261205211746 pour l'enregistrement) :
- publish_update_event_v1 renvoie toujours un objet jsonb unique, dont les cles sont exactement :
  published : status, proposal_id, event_id, applied_updates, agenda_writes=true, journal_writes=true ;
  already_published, already_present, disabled : status, agenda_writes=false, journal_writes=false ;
  review_required : les memes cles plus un reason non vide. Toute autre branche leve une exception SQL.
- record_update_event_report_v1 renvoie un objet jsonb unique : run_id, already_recorded, proposals_recorded,
  proposals_skipped, proposal_ids, agenda_writes=false (et report_sha256 a la premiere insertion).

Etats d'une publication (phase) : confirmed (reponse coherente, status published), answered (refus ou etat deja
atteint, repondu sans ecriture), indeterminate (appel lance, reponse absente, mal formee, ambigue ou incoherente :
une ecriture a pu avoir lieu), not_launched (la requete n'a pas pu etre construite : aucun envoi),
not_attempted (non tentee apres un resultat indetermine). Aucune nouvelle tentative n'est jamais faite par ce
module : apres un resultat indetermine, les publications restantes ne sont pas lancees et l'etat doit etre verifie
avant toute relance.

Checkpoints : avant chaque appel RPC d'ecriture (record, publish), le rapport est sauvegarde sur disque avec
launch_pending = {step, proposal_id} et un etat prudent (record_state_unknown ou publication_state_unknown) : un rapport
laisse par un processus interrompu ne dit donc jamais qu'aucune ecriture n'a pu avoir lieu. Si cette sauvegarde echoue,
le RPC n'est PAS lance (CheckpointError, error_kind checkpoint_not_saved, rpc_launched false). Les indicateurs
record_rpc_called et publication_rpc_executions_started gardent leur sens : ils ne passent a vrai qu'apres un
checkpoint sauvegarde, juste avant execute().
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
from pathlib import Path

try:
    from .pfl_create_event_run import StopRun, check_inputs
    from .update_event_proposals import build_update_proposals
except ImportError:
    from pfl_create_event_run import StopRun, check_inputs
    from update_event_proposals import build_update_proposals

ORG = 'PFL'
MIN_CANDIDATES = 10
EVENT_COLUMNS = 'id,org,url,official_card_url,event_date,title,place,official'

REPORT_FIELDS = ('event_date', 'place', 'title')
UPDATE_FIELDS = REPORT_FIELDS + ('official',)
ALREADY_DONE_STATUSES = ('already_published', 'already_present')
REFUSAL_STATUSES = ('review_required', 'disabled')
NON_WRITING_KEYS = frozenset({'status', 'agenda_writes', 'journal_writes'})
REVIEW_KEYS = NON_WRITING_KEYS | {'reason'}
PUBLISHED_KEYS = NON_WRITING_KEYS | {'proposal_id', 'event_id', 'applied_updates'}
RECORD_KEYS = frozenset({'run_id', 'already_recorded', 'proposals_recorded', 'proposals_skipped', 'proposal_ids',
                         'agenda_writes', 'report_sha256'})
CLASSIFICATIONS = ('published', 'already_done', 'review_required', 'disabled', 'failed', 'indeterminate', 'not_attempted')
DATE_RE = re.compile(r'[0-9]{4}-[0-9]{2}-[0-9]{2}')
UUID_RE = re.compile(r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}')
SHA256_RE = re.compile(r'[0-9a-f]{64}')
SECRET_RE = re.compile(r'eyJ[A-Za-z0-9_\-.]{10,}|sb_[a-z]+_[A-Za-z0-9_\-]{8,}|[Bb]earer\s+\S+')
RETRY_GUIDANCE = ('Ne pas relancer a l aveugle : verifier d abord dans Supabase (proposals, ingest_runs, publication_log) '
                  'ce qui a ete ecrit ; l enregistrement est idempotent pour un meme rapport, la publication ne l est pas '
                  'avant verification.')


class ConfigurationError(RuntimeError):
    """Configuration absente (variables d'environnement). Sous-classe de RuntimeError : les scripts voisins qui
    importent supabase_client et interceptent RuntimeError ne sont pas modifies."""


class ReportShapeError(Exception):
    """Rapport de propositions inexploitable : detecte avant tout appel RPC, aucune ecriture n'a eu lieu."""


class CheckpointError(Exception):
    """Le checkpoint precedant un appel RPC d'ecriture n'a pas pu etre sauvegarde : le RPC n'a PAS ete lance.

    Volontairement distincte de ValueError, RuntimeError et OSError : main() la classe 'error' (checkpoint_not_saved).
    """

    def __init__(self, step, proposal_id, problem):
        super().__init__('Checkpoint %s non sauvegarde (%s) : appel RPC non lance' % (step, problem))
        self.step, self.proposal_id, self.problem = step, proposal_id, problem


class RecordContractError(Exception):
    """Reponse de record_update_event_report_v1 non conforme au contrat.

    L'appel RPC a pu ecrire dans Supabase avant cette detection. Volontairement distincte de ValueError,
    RuntimeError et OSError : main() la classe 'error' et non 'stopped'.
    """

    def __init__(self, problems, recorded):
        super().__init__('Reponse invalide de record_update_event_report_v1 : ' + ', '.join(problems))
        self.problems, self.recorded = list(problems), recorded


def classify_failure(error) -> str:
    """Nature d'un echec de main(), deduite du type de l'exception et jamais de son message."""
    if isinstance(error, ConfigurationError):
        return 'configuration'
    if isinstance(error, ReportShapeError):
        return 'report_shape_invalid'
    if isinstance(error, (json.JSONDecodeError, UnicodeDecodeError)):
        return 'invalid_input'
    if isinstance(error, OSError):
        return 'io'
    return 'unexpected'


def scrub(text, limit: int = 200) -> str:
    """Texte d'erreur borne, sans jeton ni cle reconnaissable."""
    return SECRET_RE.sub('[redacted]', str(text))[:limit]


def error_info(error) -> dict:
    return {'status': 'error', 'error_type': type(error).__name__,
            'error_code': str(getattr(error, 'code', '') or '')[:20], 'error': scrub(error)}


def _text(value) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _valid_date(value) -> bool:
    """Format AAAA-MM-JJ ET date calendaire reelle (le SQL fait val::date avant d'ecrire)."""
    if not (isinstance(value, str) and DATE_RE.fullmatch(value)):
        return False
    try:
        dt.date.fromisoformat(value)
    except ValueError:
        return False
    return True


def _is_count(value) -> bool:
    return type(value) is int and value >= 0


def _is_uuid(value) -> bool:
    return isinstance(value, str) and UUID_RE.fullmatch(value) is not None


def _bounded(value, limit: int = 4000) -> str:
    try:
        text = json.dumps(value, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        text = repr(value)
    text = SECRET_RE.sub('[redacted]', text)
    return text if len(text) <= limit else text[:limit] + '...[tronque]'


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


def expectations(report: dict) -> dict:
    """Changements attendus par evenement, calcules sur le rapport envoye (avant tout appel RPC)."""
    proposals = report.get('proposals') if isinstance(report, dict) else None
    if not isinstance(proposals, list):
        raise ReportShapeError('proposals_not_a_list')
    expected = {}
    for item in proposals:
        if not isinstance(item, dict):
            raise ReportShapeError('proposal_not_an_object')
        event_id, updates, current = item.get('event_id'), item.get('updates'), item.get('expected_current')
        if not _text(event_id) or event_id in expected:
            raise ReportShapeError('event_id_missing_or_duplicated')
        if not (isinstance(updates, list) and 1 <= len(updates) <= len(REPORT_FIELDS) and isinstance(current, dict)):
            raise ReportShapeError('updates_or_expected_current_invalid')
        wanted = {}
        for update in updates:
            field, value = (update.get('field'), update.get('proposed_value')) if isinstance(update, dict) else (None, None)
            if field not in REPORT_FIELDS or field in wanted or not _text(value):
                raise ReportShapeError('update_invalid')
            wanted[field] = value.strip(' ')
        expected[event_id] = {'changes': {field: (current.get(field), value) for field, value in wanted.items()
                                          if current.get(field) != value}}
    return expected


def _applied_problem(applied, entry) -> str:
    if not (isinstance(applied, list) and 1 <= len(applied) <= len(UPDATE_FIELDS)):
        return 'published_updates_invalid'
    seen = []
    for item in applied:
        if not (isinstance(item, dict) and set(item) == {'field', 'from', 'to'}):
            return 'published_updates_invalid'
        field, before, after = item['field'], item['from'], item['to']
        if field not in UPDATE_FIELDS or field in seen or not isinstance(before, str) or not _text(after):
            return 'published_updates_invalid'
        seen.append(field)
        if field == 'official':
            if (before, after) != ('false', 'true'):
                return 'published_updates_invalid'
            continue
        if before == after:
            return 'published_update_without_change'
        if field == 'event_date' and not (_valid_date(before) and _valid_date(after)):
            return 'published_updates_invalid'
    if entry is not None:
        applied_fields = {item['field']: item for item in applied if item['field'] != 'official'}
        if set(applied_fields) != set(entry['changes']):
            return 'published_updates_mismatch'
        for field, item in applied_fields.items():
            if (item['from'], item['to']) != entry['changes'][field]:
                return 'published_updates_mismatch'
    return ''


def inspect_outcome(outcome, proposal_id=None, expected=None) -> tuple:
    """(classification, probleme) ; classification : published | already_done | review_required | disabled | indeterminate.

    expected : resultat de expectations(report) ; permet de verifier que l'evenement retourne et les changements
    annonces sont bien ceux du rapport enregistre. Une reponse hors contrat est indeterminate, jamais published.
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
        if not (_text(outcome.get('event_id')) and _text(outcome.get('proposal_id'))
                and (proposal_id is None or outcome['proposal_id'] == proposal_id)):
            return 'indeterminate', 'published_identity_invalid'
        entry = None
        if expected is not None:
            entry = expected.get(outcome['event_id'])
            if entry is None:
                return 'indeterminate', 'published_event_unexpected'
        problem = _applied_problem(outcome.get('applied_updates'), entry)
        return ('indeterminate', problem) if problem else ('published', '')
    if status in ALREADY_DONE_STATUSES or status in REFUSAL_STATUSES:
        if set(outcome) - (REVIEW_KEYS if status == 'review_required' else NON_WRITING_KEYS):
            return 'indeterminate', 'response_envelope_ambiguous'
        if not (agenda is False and journal is False):
            return 'indeterminate', 'write_flags_contradict_status'
        if status == 'review_required' and not _text(outcome.get('reason')):
            return 'indeterminate', 'review_reason_missing'
        return ('already_done' if status in ALREADY_DONE_STATUSES else status), ''
    return 'indeterminate', 'unknown_status'


def classify_outcome(outcome, proposal_id=None, expected=None) -> str:
    return inspect_outcome(outcome, proposal_id, expected)[0]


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


def check_recorded(recorded, total: int) -> list:
    """Valide strictement la reponse de record_update_event_report_v1 (contrat de la migration 20261205211746).

    Enveloppe : seules les cles du contrat sont acceptees. run_id et chaque element de proposal_ids sont des UUID
    canoniques. total est le nombre de propositions envoyees (au moins 1). Premiere insertion : report_sha256
    present, proposals_recorded == len(proposal_ids) et proposals_recorded + proposals_skipped == total. Relecture
    idempotente : les deux compteurs valent 0 et proposal_ids (propositions encore en attente) ne depasse pas total.
    Une liste vide est legitime. Aucun message d'exception n'est analyse. Renvoie proposal_ids ou leve
    RecordContractError.
    """
    if not isinstance(recorded, dict):
        raise RecordContractError(['response_not_an_object'], recorded)
    problems = []
    if set(recorded) - RECORD_KEYS:
        problems.append('response_envelope_ambiguous')
    flag, ids = recorded.get('already_recorded'), recorded.get('proposal_ids')
    if not isinstance(flag, bool):
        problems.append('already_recorded_invalid')
    if not (isinstance(ids, list) and all(_is_uuid(item) for item in ids) and len(set(ids)) == len(ids)):
        problems.append('proposal_ids_invalid')
    for key in ('proposals_recorded', 'proposals_skipped'):
        if not _is_count(recorded.get(key)):
            problems.append(key + '_invalid')
    if recorded.get('agenda_writes') is not False:
        problems.append('agenda_writes_not_false')
    if not _is_uuid(recorded.get('run_id')):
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


def _arm_launch(trace, checkpoint, step, proposal_id) -> None:
    """Declare l'intention d'appeler un RPC d'ecriture et sauvegarde le checkpoint AVANT tout envoi.

    L'intention (launch_intent) est posee avant la sauvegarde : le rapport persistant decrit donc un etat prudent. Le
    checkpoint renvoie None si la sauvegarde a reussi, sinon le nom du type d'erreur ; dans ce cas l'intention est
    retiree (rien n'a ete envoye), l'echec est trace et CheckpointError est levee : l'appelant ne doit pas envoyer.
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


def _publish_one(client, proposal_id, expected, trace, checkpoint) -> dict:
    entry = {'proposal_id': proposal_id}
    try:
        query = client.rpc('publish_update_event_v1', {'p_proposal_id': proposal_id})  # construction : rien n'est envoye
    except Exception as error:
        return {**entry, 'phase': 'not_launched', 'classification': 'failed', 'failure_kind': 'rpc_not_built',
                'result': error_info(error)}
    _arm_launch(trace, checkpoint, 'publish', proposal_id)  # checkpoint sauvegarde avant l'envoi, sinon CheckpointError : rien n'est envoye
    if trace is not None:
        trace['publication_rpc_executions_started'] += 1  # execute() va etre lance : engage, sans preuve de reception ni de traitement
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
                'result': {'status': 'unreadable', 'raw': _bounded(raw, 500)}}
    classification, problem = inspect_outcome(row, proposal_id, expected)
    entry.update(result=row, classification=classification)
    if classification == 'indeterminate':
        entry.update(phase='indeterminate', failure_kind=problem)
    else:
        entry['phase'] = 'confirmed' if classification == 'published' else 'answered'
    return entry


def run(client, discovery: dict, existing: list, *, record: bool, publish: bool,
        min_candidates: int = MIN_CANDIDATES, now: dt.datetime | None = None, trace: dict | None = None,
        checkpoint=None) -> tuple[dict, dict]:
    now = now or dt.datetime.now(dt.timezone.utc)
    check_inputs(discovery, existing, min_candidates)
    report = build_update_proposals(discovery, existing, ORG, now.date().isoformat(), now.isoformat())
    result = {'mode': 'pfl_update_event_run', 'record': record, 'publish': bool(record and publish),
              'summary': report['summary'], 'recorded': None, 'published': [],
              'publication_summary': summarize_publication([])}
    if trace is not None:
        trace['partial_result'] = result
    if not record or not report['proposals']:
        return report, result
    expected = expectations(report)  # rapport inexploitable : arret ici, avant tout appel RPC
    query = client.rpc('record_update_event_report_v1', {'p_report': report})  # construction : aucune requete n'est encore emise
    _arm_launch(trace, checkpoint, 'record', None)  # checkpoint sauvegarde avant l'envoi, sinon CheckpointError : rien n'est envoye
    if trace is not None:
        trace['record_rpc_called'] = True  # execute() va etre lance : une ecriture est possible, meme si la reponse n'arrive pas
    raw = query.execute().data
    if trace is not None:
        trace['record_response_received'] = True
        trace['launch_intent'] = None
    recorded, problem = single_row(raw)
    if problem:
        raise RecordContractError([problem], raw)
    result['recorded'] = recorded
    proposal_ids = check_recorded(recorded, len(report['proposals']))
    if not publish:
        return report, result
    if trace is not None:
        trace['publication_prepared'] = len(proposal_ids)  # identifiants valides a publier, aucun appel encore emis
    halted = False
    for proposal_id in proposal_ids:
        if halted:
            result['published'].append({'proposal_id': proposal_id, 'phase': 'not_attempted',
                                        'classification': 'not_attempted',
                                        'failure_kind': 'halted_after_indeterminate_result', 'result': None})
        else:
            try:
                entry = _publish_one(client, proposal_id, expected, trace, checkpoint)
            except CheckpointError:
                # Rien n'a ete envoye pour cette proposition ni pour les suivantes : on le consigne puis on interrompt.
                result['published'].append({'proposal_id': proposal_id, 'phase': 'not_launched', 'classification': 'failed',
                                            'failure_kind': 'checkpoint_not_saved', 'result': None})
                for later in proposal_ids[proposal_ids.index(proposal_id) + 1:]:
                    result['published'].append({'proposal_id': later, 'phase': 'not_attempted',
                                                'classification': 'not_attempted',
                                                'failure_kind': 'halted_after_checkpoint_failure', 'result': None})
                result['publication_summary'] = summarize_publication(result['published'])
                raise
            result['published'].append(entry)
            halted = entry['classification'] == 'indeterminate'
        result['publication_summary'] = summarize_publication(result['published'])
    return report, result


def supabase_client():
    from supabase import create_client

    url, key = os.environ.get('SUPABASE_URL'), os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
    if not url or not key:
        raise ConfigurationError('SUPABASE_URL et SUPABASE_SERVICE_ROLE_KEY sont requis')
    return create_client(url, key)


def write_report(target: Path, payload: dict):
    """Ecrit le rapport par remplacement atomique. Renvoie None si tout va bien, sinon le nom du type d'erreur."""
    try:
        temporary = target.with_name(target.name + '.tmp')
        temporary.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        os.replace(temporary, target)
    except Exception as error:
        return type(error).__name__
    return None


def state_of(trace: dict) -> str:
    """Etat d'ecriture deduit des compteurs de suivi, sans jamais affirmer plus que ce qui est prouve."""
    intent = trace.get('launch_intent')
    if intent:  # checkpoint sauvegarde, RPC sur le point d'etre lance : le resultat est deja incertain
        return 'publication_state_unknown' if intent.get('step') == 'publish' else 'record_state_unknown'
    if trace['publication_rpc_executions_started'] > 0:
        return 'publication_state_unknown'
    if trace['record_rpc_called'] and not trace['record_response_received']:
        return 'record_state_unknown'
    if trace['record_rpc_called']:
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
    if state in ('record_state_unknown', 'publication_state_unknown'):
        view['retry_guidance'] = RETRY_GUIDANCE
    return view


def main() -> int:
    parser = argparse.ArgumentParser(description='Mise a jour automatique des evenements PFL')
    parser.add_argument('--discovery', default='reports/pfl-daily-discovery.json')
    parser.add_argument('--output', default='reports/pfl-update-event-result.json')
    parser.add_argument('--min-candidates', type=int, default=MIN_CANDIDATES)
    parser.add_argument('--record', action='store_true')
    parser.add_argument('--publish', action='store_true')
    args = parser.parse_args()
    target = Path(args.output)
    trace = {'record_rpc_called': False, 'record_response_received': False, 'publication_prepared': 0,
             'publication_rpc_executions_started': 0, 'launch_intent': None, 'checkpoint_failure': None}

    def emit_failure(payload: dict) -> int:
        failure = {'mode': 'pfl_update_event_run', **payload, **trace_view(trace), 'exit_code': 1}
        problem = write_report(target, failure)
        console = {'status': failure.get('status'), 'error_kind': failure.get('error_kind'),
                   'state': failure['state'], 'writes_possible': failure['writes_possible']}
        if problem:
            console.update(report_written=False, report_error_type=problem,
                           publication_entries=failure.get('publication_entries', []))
            print('::error::PFL mises a jour : rapport non ecrit (%s)' % problem)
        print(json.dumps(console, ensure_ascii=False))
        return 1

    # Le rapport doit pouvoir etre ecrit AVANT tout appel : sinon aucune ecriture n'est tentee. Ce marqueur reste en place
    # si le processus est interrompu : il prouve alors que le resultat est inconnu, jamais qu'il n'y a pas eu d'ecriture.
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
    except Exception as error:
        print('::error::PFL mises a jour : dossier de sortie inutilisable (%s) ; aucune ecriture tentee' % type(error).__name__)
        print(json.dumps({'status': 'error', 'error_kind': 'output_unavailable', 'state': 'no_write_possible',
                          'writes_possible': False, 'report_written': False}, ensure_ascii=False))
        return 1
    problem = write_report(target, {'mode': 'pfl_update_event_run', 'status': 'started', 'state': 'no_write_possible'})
    if problem:
        print('::error::PFL mises a jour : rapport non ecrit (%s) ; aucune ecriture tentee' % problem)
        print(json.dumps({'status': 'error', 'error_kind': 'output_unavailable', 'state': 'no_write_possible',
                          'writes_possible': False, 'report_written': False}, ensure_ascii=False))
        return 1

    def checkpoint(step, proposal_id):
        # Renvoie None si le checkpoint est sauvegarde, sinon le nom du type d'erreur : run() n'envoie alors aucun RPC.
        return write_report(target, {'mode': 'pfl_update_event_run', 'status': 'in_progress', 'step': step,
                                     'proposal_id': proposal_id, **trace_view(trace)})

    try:
        discovery = json.loads(Path(args.discovery).read_text(encoding='utf-8'))
        client = supabase_client()
        existing = client.table('events').select(EVENT_COLUMNS).eq('org', ORG).execute().data or []
        report, result = run(client, discovery, existing, record=args.record, publish=args.publish,
                             min_candidates=args.min_candidates, trace=trace, checkpoint=checkpoint)
    except StopRun as error:  # arret controle et attendu : collecte insuffisante ou evenements existants illisibles
        return emit_failure({'status': 'stopped', 'reason': scrub(error, 300)})
    except CheckpointError as error:
        return emit_failure({
            'status': 'error', 'error_kind': 'checkpoint_not_saved', 'reason': scrub(error, 300), 'step': error.step,
            'proposal_id': error.proposal_id, 'checkpoint_error_type': error.problem, 'rpc_launched': False,
            'writes_note': "Le checkpoint precedant l'appel n'a pas pu etre sauvegarde : l'appel RPC concerne n'a pas ete lance. "
                           "Les etats ci-dessous ne portent que sur les appels deja lances avant cet incident."})
    except RecordContractError as error:
        # Classe 'error' (et non 'stopped') : l'enregistrement a pu ecrire avant la detection, rien n'est repare ni supprime.
        recorded = error.recorded
        return emit_failure({
            'status': 'error', 'error_kind': 'record_contract_invalid', 'reason': scrub(error, 300),
            'problems': error.problems,
            'writes_note': "L'appel d'enregistrement a pu ecrire dans Supabase avant la detection de l'anomalie : "
                           "rien n'a ete verifie, repare ni supprime. Le run_id (s'il est un UUID valide) et la reponse brute "
                           "bornee sont conserves pour verification manuelle ; aucune publication n'a ete lancee.",
            'run_id': recorded.get('run_id') if isinstance(recorded, dict) and _is_uuid(recorded.get('run_id')) else None,
            'recorded_response': _bounded(recorded)})
    except Exception as error:  # tout le reste est une erreur : configuration, entree invalide, E/S ou inattendue
        return emit_failure({'status': 'error', 'error_kind': classify_failure(error),
                             'reason': '%s: %s' % (type(error).__name__, scrub(error, 300))})
    except BaseException as error:  # interruption (KeyboardInterrupt, SystemExit) : etat a verifier, puis on laisse passer
        emit_failure({'status': 'interrupted', 'error_kind': 'interrupted', 'reason': type(error).__name__})
        raise
    result['report'] = report
    result['exit_code'] = exit_code_for(result)
    result.update(trace_view(trace))
    result['publication_progress'] = {'prepared': trace['publication_prepared'],
                                      'rpc_executions_started': trace['publication_rpc_executions_started'],
                                      'confirmed': result['publication_summary']['published']}
    problem = write_report(target, result)
    summary = result['publication_summary']
    if problem:
        result['exit_code'] = 1
        print('::error::PFL mises a jour : rapport final non ecrit (%s) ; le resultat est resume ci-dessous' % problem)
        print(json.dumps({'status': 'report_not_written', 'report_error_type': problem, 'state': result['state'],
                          'publication_summary': summary,
                          'publication_entries': result.get('publication_entries', [])}, ensure_ascii=False))
    print(json.dumps({'proposals': report['summary']['proposals'], 'skipped': report['summary']['skipped'],
                      'recorded': bool(result['recorded']), 'published': summary['published'],
                      'already_done': summary['already_done'], 'review_required': summary['review_required'],
                      'disabled': summary['disabled'], 'failed': summary['failed'],
                      'indeterminate': summary['indeterminate'], 'not_attempted': summary['not_attempted'],
                      'results': [(p.get('result') or {}).get('status') for p in result['published']]}, ensure_ascii=False))
    if summary['failed'] or summary['indeterminate'] or summary['not_attempted']:
        print('::error::PFL mises a jour : %d echec(s), %d resultat(s) indetermine(s), %d non tentee(s) ; %s'
              % (summary['failed'], summary['indeterminate'], summary['not_attempted'], RETRY_GUIDANCE))
    refused = summary['review_required'] + summary['disabled']
    if refused:
        print('::warning::PFL mises a jour : %d proposition(s) non publiee(s) par refus explicite (review_required ou disabled)' % refused)
    return result['exit_code']


if __name__ == '__main__':
    raise SystemExit(main())

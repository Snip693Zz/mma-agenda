"""Integration locale de pfl_update_event_run : vrais modules de construction des propositions + emulation Python des fonctions SQL.

L'emulation SQL traduit la LECTURE des migrations 20261205200318 (publication) et 20261205211746 (enregistrement) ; elle n'a
pas ete confrontee a PostgreSQL. Aucun reseau, aucun client Supabase reel, aucun secret : ces tests ne prouvent ni le
comportement de la base de production ni celui de GitHub Actions.
"""
import contextlib
import datetime as dt
import hashlib
import io
import json
import sys
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest import mock

import pfl_update_event_run as r

c = r.contract
TODAY = dt.date.today()
NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
RESOLVED, INCOMPLETE, UNKNOWN = 'publication_resolved', 'publication_resolved_incomplete', 'publication_state_unknown'
FIRST_ID = '00000000-0000-0000-0000-000000000002'
SECOND_ID = '00000000-0000-0000-0000-000000000003'
FOREIGN_ID = '00000000-0000-0000-0000-0000000000f0'
OTHER_RUN = '11111111-2222-4333-8444-555555555555'


def day(offset):
    return (TODAY + dt.timedelta(days=offset)).isoformat()


def event(slug, event_date, official=True):
    return {'id': slug, 'org': 'PFL', 'url': 'https://pflmma.com/event/' + slug, 'official_card_url': '', 'event_date': event_date,
            'title': slug, 'place': 'Lyon', 'official': official}


def candidate(slug, date):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': 'existing', 'page_html': '',
            'metadata': {'title': slug, 'date': date, 'url': url, 'date_source': 'jsonld'}}


def discovery(changes, extra=12):
    fillers = [candidate('pfl-passe-%d' % i, '2020-01-%02d' % (i + 1)) for i in range(extra)]
    return {'candidates': fillers + [candidate(slug, date) for slug, date in changes]}


class Query:
    def __init__(self, call):
        self.call = call

    def execute(self):
        return type('Response', (), {'data': self.call()})()


class ProposalsTable:
    """Simule client.table('proposals').select(...).in_('id', ids).execute() sur les propositions emulees."""

    def __init__(self, sql):
        self.sql, self.ids = sql, None

    def select(self, *_args):
        return self

    def in_(self, _column, values):
        self.ids = list(values)
        return self

    def execute(self):
        sql = self.sql
        sql.order.append('lookup')
        if sql.lookup_error:
            raise sql.lookup_error
        rows = [{'id': pid, 'ingest_run_id': sql.proposals[pid]['run'], 'kind': 'update_event',
                 'status': sql.proposals[pid]['status'], 'source_url': sql.proposals[pid]['source_url'],
                 'event_id': sql.proposals[pid]['event_id']} for pid in self.ids if pid in sql.proposals]
        if sql.lookup_tamper:
            rows = sql.lookup_tamper(rows)
        return type('Response', (), {'data': rows})()


class SqlEmulator:
    """Emulation de record_update_event_report_v1 et publish_update_event_v1 d'apres la lecture des migrations."""

    def __init__(self, events, today, policy_enabled=True):
        self.events = {item['id']: dict(item) for item in events}
        self.today, self.policy_enabled = today.isoformat(), policy_enabled
        self.runs, self.proposals, self.calls, self.counter = {}, {}, [], 0
        self.build_error = {}      # proposal_id -> exception levee a la construction de la requete
        self.execute_error = {}    # proposal_id -> exception levee a execute() APRES que l'emulation a ecrit
        self.tamper = {}           # proposal_id -> fonction qui deforme la reponse
        self.record_tamper = None
        self.lookup_tamper, self.lookup_error = None, None
        self.on_execute = None
        self.executed = []         # appels reellement executes (envoyes), distincts des requetes simplement construites
        self.order = []            # record, lookup, publish dans l'ordre reel

    def new_uuid(self):
        self.counter += 1
        return str(uuid.UUID(int=self.counter))

    def table(self, name):
        return ProposalsTable(self) if name == 'proposals' else self

    def select(self, *_args):
        return self

    def eq(self, *_args):
        return self

    def execute(self):
        return type('Response', (), {'data': [dict(item) for item in self.events.values()]})()

    def rpc(self, name, params):
        self.calls.append(name)
        if name == 'record_update_event_report_v1':
            return Query(lambda: self.record(params['p_report']))
        proposal_id = params['p_proposal_id']
        if proposal_id in self.build_error:
            raise self.build_error[proposal_id]
        return Query(lambda: self.launch(proposal_id))

    def record(self, report):
        self.executed.append('record')
        self.order.append('record')
        if self.on_execute:
            self.on_execute('record')
        sha = hashlib.sha256(json.dumps(report, sort_keys=True).encode()).hexdigest()
        if sha in self.runs:
            run_id = self.runs[sha]
            pending = [pid for pid, item in self.proposals.items() if item['run'] == run_id and item['status'] == 'pending']
            result = {'run_id': run_id, 'already_recorded': True, 'proposals_recorded': 0, 'proposals_skipped': 0,
                      'proposal_ids': pending, 'agenda_writes': False}
        else:
            run_id = self.runs[sha] = self.new_uuid()
            ids, skipped = [], 0
            for item in report['proposals']:
                current_event = self.events[item['event_id']]
                current = current_event['event_date']
                proposed = [update['proposed_value'].strip(' ') for update in item['updates']]
                stale = item['expected_current'].get('event_date') != current
                changed = any(value != current for value in proposed)
                if item['date_status'] != 'official' or stale or (not changed and current_event['official']) or current < self.today:
                    skipped += 1
                    continue
                proposal_id = self.new_uuid()
                self.proposals[proposal_id] = {'run': run_id, 'status': 'pending', 'event_id': item['event_id'],
                                               'source_url': item['source_url'], 'updates': item['updates'],
                                               'expected': item['expected_current']}
                ids.append(proposal_id)
            result = {'run_id': run_id, 'already_recorded': False, 'proposals_recorded': len(ids), 'proposals_skipped': skipped,
                      'proposal_ids': ids, 'report_sha256': sha, 'agenda_writes': False}
        return self.record_tamper(result) if self.record_tamper else result

    def launch(self, proposal_id):
        self.executed.append('publish:' + proposal_id)
        self.order.append('publish')
        if self.on_execute:
            self.on_execute('publish')
        outcome = self.publish(proposal_id)
        if proposal_id in self.execute_error:
            raise self.execute_error[proposal_id]   # l'ecriture a eu lieu, la reponse n'arrive pas
        return self.tamper[proposal_id](outcome) if proposal_id in self.tamper else outcome

    def publish(self, proposal_id):
        flags = {'agenda_writes': False, 'journal_writes': False}
        item = self.proposals[proposal_id]
        if item['status'] == 'published':
            return {'status': 'already_published', **flags}
        if not self.policy_enabled:
            return {'status': 'disabled', **flags}
        stored = self.events[item['event_id']]
        if stored['event_date'] < self.today:
            return {'status': 'review_required', 'reason': 'Evenement passe : aucune modification', **flags}
        changes, new_date = [], stored['event_date']
        for update in item['updates']:
            value = update['proposed_value'].strip(' ')
            if item['expected'].get('event_date') != stored['event_date']:
                return {'status': 'review_required', 'reason': 'L evenement a change depuis le rapport', **flags}
            if value < self.today:
                return {'status': 'review_required', 'reason': 'Nouvelle date passee', **flags}
            if abs((dt.date.fromisoformat(value) - dt.date.fromisoformat(stored['event_date'])).days) > 60:
                return {'status': 'review_required', 'reason': 'Ecart de date superieur a 60 jours', **flags}
            if value != stored['event_date']:
                changes.append({'field': 'event_date', 'from': stored['event_date'], 'to': value})
            new_date = value
        if not stored['official']:
            changes.append({'field': 'official', 'from': 'false', 'to': 'true'})
        if not changes:
            return {'status': 'already_present', **flags}
        stored.update(event_date=new_date, official=True)
        item['status'] = 'published'
        return {'status': 'published', 'proposal_id': proposal_id, 'event_id': stored['id'], 'applied_updates': changes,
                'agenda_writes': True, 'journal_writes': True}


def two_events(today):
    return [event('pfl-lyon', (today + dt.timedelta(days=30)).isoformat()), event('pfl-card-only', (today + dt.timedelta(days=60)).isoformat())]


def changes(today):
    return (('pfl-lyon', (today + dt.timedelta(days=31)).isoformat()), ('pfl-card-only', (today + dt.timedelta(days=61)).isoformat()))


def run_run(client, today=NOW.date(), **kwargs):
    existing = client.execute().data
    return r.run(client, discovery(changes(today)), existing, record=True, publish=True, now=NOW, **kwargs)


class EndToEndContractTests(unittest.TestCase):
    def setUp(self):
        self.sql = SqlEmulator(two_events(NOW.date()), NOW.date())

    def test_nominal_run_confirms_both_publications_and_changes_the_emulated_events(self):
        _, result = run_run(self.sql)
        self.assertEqual([p['phase'] for p in result['published']], ['confirmed', 'confirmed'])
        self.assertEqual(result['publication_summary']['published'], 2)
        self.assertEqual(c.exit_code_for(result), 0)
        self.assertEqual(self.sql.calls, ['record_update_event_report_v1', 'publish_update_event_v1', 'publish_update_event_v1'])
        self.assertEqual(self.sql.order, ['record', 'lookup', 'publish', 'publish'])
        self.assertEqual(self.sql.events['pfl-lyon']['event_date'], (NOW.date() + dt.timedelta(days=31)).isoformat())

    def test_replaying_the_same_report_publishes_nothing_twice(self):
        run_run(self.sql)
        client_events = self.sql.events
        _, second = r.run(self.sql, discovery(changes(NOW.date())), [dict(v, event_date=v['event_date']) for v in client_events.values()],
                          record=True, publish=True, now=NOW)
        # les evenements ont change : le second rapport est different, donc rien de nouveau n'est propose
        self.assertEqual(second['publication_summary']['examined'], 0)
        self.assertEqual(self.sql.calls.count('publish_update_event_v1'), 2)

    def test_a_real_replay_of_an_identical_report_only_publishes_what_is_still_pending(self):
        existing = self.sql.execute().data
        _, first = r.run(self.sql, discovery(changes(NOW.date())), existing, record=True, publish=False, now=NOW)
        self.assertEqual(first['published'], [])
        _, second = r.run(self.sql, discovery(changes(NOW.date())), existing, record=True, publish=True, now=NOW)
        self.assertTrue(second['recorded']['already_recorded'])
        self.assertEqual(second['publication_summary']['published'], 2)
        _, third = r.run(self.sql, discovery(changes(NOW.date())), existing, record=True, publish=True, now=NOW)
        self.assertEqual((third['publication_summary']['examined'], self.sql.calls.count('publish_update_event_v1')), (0, 2))

    def test_official_flag_only_publication_is_confirmed(self):
        self.sql.events['pfl-lyon']['official'] = False
        existing = self.sql.execute().data
        _, result = r.run(self.sql, discovery((('pfl-lyon', self.sql.events['pfl-lyon']['event_date']),)), existing,
                          record=True, publish=True, now=NOW)
        self.assertEqual(result['publication_summary']['published'], 1)
        self.assertEqual(result['published'][0]['result']['applied_updates'], [{'field': 'official', 'from': 'false', 'to': 'true'}])

    def test_missing_official_promotion_confirmation_is_indeterminate_and_stops_the_batch(self):
        sql = SqlEmulator(two_events(NOW.date()), NOW.date())
        sql.events['pfl-card-only']['official'] = False
        sql.tamper[FIRST_ID] = lambda outcome: {**outcome, 'applied_updates': [
            item for item in outcome['applied_updates'] if item['field'] != 'official']}
        existing = sql.execute().data
        _, result = r.run(sql, discovery(changes(NOW.date())), existing, record=True, publish=True, now=NOW)
        self.assertEqual([item['classification'] for item in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][0]['failure_kind'], 'published_updates_mismatch')
        self.assertEqual(sql.calls.count('publish_update_event_v1'), 1)
        self.assertTrue(sql.events['pfl-card-only']['official'])  # l'emulation a ecrit, mais la reponse ne confirme pas la promotion

    def test_explicit_refusals_are_answered_without_failure(self):
        self.sql.policy_enabled = False
        trace = c.new_trace()
        _, result = run_run(self.sql, trace=trace)
        self.assertEqual([p['classification'] for p in result['published']], ['disabled', 'disabled'])
        self.assertEqual([p['phase'] for p in result['published']], ['answered', 'answered'])
        self.assertEqual(c.exit_code_for(result), 0)
        self.assertEqual(c.state_of(trace), RESOLVED)
        self.assertNotIn('retry_guidance', c.trace_view(trace))

    def test_an_event_changed_before_publication_is_a_review_not_a_failure(self):
        original = self.sql.record

        def record_then_change(report):
            outcome = original(report)
            self.sql.events['pfl-lyon']['event_date'] = (NOW.date() + dt.timedelta(days=40)).isoformat()
            return outcome
        self.sql.record = record_then_change
        _, result = run_run(self.sql)
        self.assertEqual(sorted(p['classification'] for p in result['published']), ['published', 'review_required'])
        self.assertEqual(c.exit_code_for(result), 0)

    def test_an_incoherent_publication_response_is_indeterminate_and_halts_the_rest(self):
        existing = self.sql.execute().data
        for label, tamper in (('wrong_event', lambda o: {**o, 'event_id': 'pfl-other'}),
                              ('wrong_date', lambda o: {**o, 'applied_updates': [{**o['applied_updates'][0], 'to': '2999-01-01'}]}),
                              ('extra_key', lambda o: {**o, 'error': 'x'}),
                              ('bad_flags', lambda o: {**o, 'journal_writes': False}),
                              ('list_of_two', lambda o: [o, o]), ('empty_list', lambda o: [])):
            with self.subTest(label=label):
                sql = SqlEmulator(two_events(NOW.date()), NOW.date())
                sql.tamper[FIRST_ID] = tamper
                _, result = r.run(sql, discovery(changes(NOW.date())), existing, record=True, publish=True, now=NOW)
                self.assertEqual([p['classification'] for p in result['published']], ['indeterminate', 'not_attempted'])
                self.assertEqual(sql.calls.count('publish_update_event_v1'), 1)
                self.assertEqual(c.exit_code_for(result), 1)

    def test_a_timeout_after_the_send_is_indeterminate_even_though_the_write_happened(self):
        existing = self.sql.execute().data
        self.sql.execute_error[FIRST_ID] = TimeoutError('delai depasse')
        _, result = r.run(self.sql, discovery(changes(NOW.date())), existing, record=True, publish=True, now=NOW)
        self.assertEqual([p['phase'] for p in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][0]['failure_kind'], 'exception_after_launch')
        self.assertEqual(self.sql.proposals[FIRST_ID]['status'], 'published')   # l'ecriture a bien eu lieu malgre l'erreur cote client
        self.assertEqual(self.sql.calls.count('publish_update_event_v1'), 1)    # aucune nouvelle tentative

    def test_an_invalid_record_response_blocks_every_publication(self):
        self.sql.record_tamper = lambda o: {**o, 'agenda_writes': True}
        with self.assertRaises(c.RecordContractError):
            run_run(self.sql)
        self.assertEqual(self.sql.calls, ['record_update_event_report_v1'])
        self.assertEqual(self.sql.order, ['record'])


class ProposalsOfAnotherReportTests(unittest.TestCase):
    """Une reponse d'enregistrement valide ne suffit pas : la relecture rattache chaque identifiant au rapport."""

    def setUp(self):
        self.sql = SqlEmulator(two_events(NOW.date()), NOW.date())
        self.sql.proposals[FOREIGN_ID] = {'run': OTHER_RUN, 'status': 'pending', 'event_id': 'pfl-lyon',
                                          'source_url': 'https://pflmma.com/event/pfl-lyon',
                                          'updates': [{'field': 'event_date', 'proposed_value': day(5)}],
                                          'expected': {'event_date': day(30)}}

    def replay_with_foreign(self, own_first=True):
        def tamper(outcome):
            ids = [outcome['proposal_ids'][0], FOREIGN_ID] if own_first else [FOREIGN_ID]
            return {'run_id': outcome['run_id'], 'already_recorded': True, 'proposals_recorded': 0, 'proposals_skipped': 0,
                    'proposal_ids': ids, 'agenda_writes': False}
        self.sql.record_tamper = tamper

    def test_a_foreign_pending_proposal_in_a_valid_looking_replay_blocks_every_publication(self):
        self.replay_with_foreign()
        trace = c.new_trace()
        with self.assertRaises(c.ProposalLookupError) as caught:
            run_run(self.sql, trace=trace)
        self.assertEqual(caught.exception.problems, ['lookup_run_differs'])
        self.assertEqual(self.sql.executed, ['record'])            # pas meme la proposition legitime
        self.assertEqual(self.sql.calls, ['record_update_event_report_v1'])
        self.assertEqual(self.sql.proposals[FOREIGN_ID]['status'], 'pending')
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')

    def test_a_replay_made_only_of_a_foreign_proposal_publishes_nothing(self):
        self.replay_with_foreign(own_first=False)
        with self.assertRaises(c.ProposalLookupError):
            run_run(self.sql)
        self.assertEqual(self.sql.executed, ['record'])

    def test_every_lookup_discrepancy_blocks_every_publication(self):
        def change(**changes_):
            def tamper(rows):
                rows[0] = dict(rows[0], **changes_)
                return rows
            return tamper
        cases = ((change(ingest_run_id=OTHER_RUN), 'lookup_run_differs'), (change(kind='create_event'), 'lookup_kind_unexpected'),
                 (change(event_id='pfl-autre'), 'lookup_event_unexpected'),
                 (change(source_url='https://pflmma.com/event/autre'), 'lookup_source_url_differs'),
                 (change(status='published'), 'lookup_status_not_pending'), (lambda rows: rows[:1], 'lookup_ids_differ'),
                 (lambda rows: rows + [dict(rows[0], id=FOREIGN_ID)], 'lookup_ids_differ'),
                 (lambda rows: [rows[0], rows[0]], 'lookup_row_duplicated'),
                 (lambda rows: [rows[0], dict(rows[1], event_id=rows[0]['event_id'])], 'lookup_event_duplicated'),
                 (lambda rows: None, 'lookup_response_not_a_list'))
        for tamper, problem in cases:
            with self.subTest(problem=problem):
                sql = SqlEmulator(two_events(NOW.date()), NOW.date())
                sql.lookup_tamper = tamper
                with self.assertRaises(c.ProposalLookupError) as caught:
                    run_run(sql)
                self.assertIn(problem, caught.exception.problems)
                self.assertEqual((sql.executed, sql.order), (['record'], ['record', 'lookup']))

    def test_a_failed_read_blocks_every_publication(self):
        self.sql.lookup_error = TimeoutError('Bearer abc.def delai')
        with self.assertRaises(c.ProposalLookupError) as caught:
            run_run(self.sql)
        self.assertEqual(caught.exception.problems, ['lookup_failed'])
        self.assertNotIn('abc.def', json.dumps(caught.exception.detail))
        self.assertEqual(self.sql.executed, ['record'])

    def test_the_order_of_the_rows_is_never_relied_upon(self):
        self.sql.lookup_tamper = lambda rows: list(reversed(rows))
        _, result = run_run(self.sql)
        self.assertEqual(result['publication_summary']['published'], 2)


class PublicationStateTests(unittest.TestCase):
    """L'etat du rapport correspond au resultat observe : resolu, resolu incomplet ou reellement incertain."""

    def setUp(self):
        self.sql = SqlEmulator(two_events(NOW.date()), NOW.date())
        self.existing = self.sql.execute().data

    def go(self, **kwargs):
        trace = c.new_trace()
        _, result = r.run(self.sql, discovery(changes(NOW.date())), self.existing, record=True, publish=True, now=NOW,
                          trace=trace, **kwargs)
        return result, trace

    def test_a_confirmed_publication_is_resolved(self):
        result, trace = self.go()
        self.assertEqual((c.state_of(trace), c.exit_code_for(result)), (RESOLVED, 0))
        self.assertNotIn('retry_guidance', c.trace_view(trace))

    def test_already_published_and_already_present_proposals_are_resolved(self):
        flags = {'agenda_writes': False, 'journal_writes': False}
        self.sql.tamper[FIRST_ID] = lambda o: {'status': 'already_published', **flags}
        self.sql.tamper[SECOND_ID] = lambda o: {'status': 'already_present', **flags}
        result, trace = self.go()
        self.assertEqual([p['classification'] for p in result['published']], ['already_done', 'already_done'])
        self.assertEqual((c.state_of(trace), c.exit_code_for(result)), (RESOLVED, 0))
        self.assertNotIn('retry_guidance', c.trace_view(trace))

    def test_an_explicit_review_refusal_is_resolved_not_uncertain(self):
        flags = {'agenda_writes': False, 'journal_writes': False}
        self.sql.tamper[FIRST_ID] = lambda o: {'status': 'review_required', 'reason': 'L evenement a change depuis le rapport', **flags}
        result, trace = self.go()
        self.assertEqual([p['classification'] for p in result['published']], ['review_required', 'published'])
        self.assertEqual((c.state_of(trace), c.exit_code_for(result)), (RESOLVED, 0))

    def test_an_invalid_response_is_unknown_and_stops_the_batch(self):
        self.sql.tamper[FIRST_ID] = lambda o: {**o, 'journal_writes': False}
        result, trace = self.go()
        self.assertEqual([p['classification'] for p in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual((c.state_of(trace), c.exit_code_for(result)), (UNKNOWN, 1))
        self.assertIn('retry_guidance', c.trace_view(trace))
        self.assertEqual(self.sql.calls.count('publish_update_event_v1'), 1)

    def test_a_confirmed_publication_followed_by_an_uncertain_one_is_unknown(self):
        self.sql.execute_error[SECOND_ID] = TimeoutError('delai depasse')
        result, trace = self.go()
        self.assertEqual([p['classification'] for p in result['published']], ['published', 'indeterminate'])
        self.assertEqual((c.state_of(trace), c.exit_code_for(result)), (UNKNOWN, 1))
        self.assertIn('retry_guidance', c.trace_view(trace))

    def test_a_confirmed_publication_followed_by_a_checkpoint_failure_is_resolved_incomplete(self):
        trace = c.new_trace()
        with self.assertRaises(c.CheckpointError):
            r.run(self.sql, discovery(changes(NOW.date())), self.existing, record=True, publish=True, now=NOW, trace=trace,
                  checkpoint=lambda step, proposal_id: 'OSError' if proposal_id == SECOND_ID else None)
        partial = trace['partial_result']
        self.assertEqual([p['classification'] for p in partial['published']], ['published', 'failed'])
        self.assertEqual((c.state_of(trace), c.exit_code_for(partial)), (INCOMPLETE, 1))
        self.assertNotIn('retry_guidance', c.trace_view(trace))
        self.assertEqual(self.sql.executed, ['record', 'publish:' + FIRST_ID])

    def test_a_request_not_built_leaves_the_run_resolved_incomplete(self):
        self.sql.build_error[FIRST_ID] = RuntimeError('construction')
        result, trace = self.go()
        self.assertEqual([p['classification'] for p in result['published']], ['failed', 'published'])
        self.assertEqual((c.state_of(trace), c.exit_code_for(result)), (INCOMPLETE, 1))
        self.assertNotIn('retry_guidance', c.trace_view(trace))

    def test_no_publication_requested_keeps_the_record_state(self):
        trace = c.new_trace()
        r.run(self.sql, discovery(changes(NOW.date())), self.existing, record=True, publish=False, now=NOW, trace=trace)
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')
        self.assertNotIn('retry_guidance', c.trace_view(trace))
        self.assertEqual(self.sql.order, ['record'])

    def test_no_proposal_means_no_write_possible(self):
        trace = c.new_trace()
        r.run(self.sql, discovery(()), self.existing, record=True, publish=True, now=NOW, trace=trace)
        self.assertEqual((c.state_of(trace), self.sql.calls), ('no_write_possible', []))


class ProgressTraceTests(unittest.TestCase):
    def test_counters_follow_preparation_launch_and_confirmation(self):
        sql = SqlEmulator(two_events(NOW.date()), NOW.date())
        sql.build_error[FIRST_ID] = RuntimeError('construction impossible')
        trace = {'record_rpc_called': False, 'record_response_received': False, 'publication_prepared': 0, 'publication_rpc_executions_started': 0}
        _, result = run_run(sql, trace=trace)
        self.assertEqual([p['classification'] for p in result['published']], ['failed', 'published'])
        self.assertEqual((trace['publication_prepared'], trace['publication_rpc_executions_started']), (2, 1))
        self.assertEqual(c.state_of(trace), INCOMPLETE)

    def test_state_names(self):
        base = {'record_rpc_called': False, 'record_response_received': False, 'publication_rpc_executions_started': 0}
        self.assertEqual(c.state_of(base), 'no_write_possible')
        self.assertEqual(c.state_of({**base, 'record_rpc_called': True}), 'record_state_unknown')
        self.assertEqual(c.state_of({**base, 'record_rpc_called': True, 'record_response_received': True}), 'record_answered_no_publication_launched')
        self.assertEqual(c.state_of({**base, 'record_rpc_called': True, 'record_response_received': True, 'publication_rpc_executions_started': 1}),
                         UNKNOWN)   # appel lance sans entree de rapport : jamais presente comme resolue


class MainReportTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tmp = Path(self.directory.name)
        self.sql = SqlEmulator(two_events(TODAY), TODAY)
        self.discovery = self.tmp / 'discovery.json'
        self.discovery.write_text(json.dumps(discovery(changes(TODAY))), encoding='utf-8')
        self.output = self.tmp / 'out' / 'result.json'

    def call_main(self, *, output=None, flags=('--record', '--publish'), client=None, client_error=None, patches=()):
        argv = ['pfl_update_event_run.py', '--discovery', str(self.discovery), '--output', str(output or self.output), *flags]
        out, factory = io.StringIO(), mock.Mock(side_effect=client_error) if client_error else mock.Mock(return_value=client or self.sql)
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(out):
            stack.enter_context(mock.patch.object(sys, 'argv', argv))
            stack.enter_context(mock.patch.object(r, 'supabase_client', factory))
            for patch in patches:
                stack.enter_context(patch)
            code = r.main()
        return code, out.getvalue(), factory

    def written(self):
        return json.loads(self.output.read_text(encoding='utf-8'))

    def test_a_nominal_run_writes_a_complete_report_with_every_state(self):
        code, out, _ = self.call_main()
        self.assertEqual(code, 0)
        report = self.written()
        self.assertEqual((report['exit_code'], report['state']), (0, RESOLVED))
        self.assertNotIn('retry_guidance', report)
        self.assertEqual(report['publication_progress'], {'prepared': 2, 'rpc_executions_started': 2, 'confirmed': 2})
        self.assertEqual([e['phase'] for e in report['publication_entries']], ['confirmed', 'confirmed'])
        self.assertEqual(self.sql.order, ['record', 'lookup', 'publish', 'publish'])
        self.assertNotIn('::error::', out)
        self.assertFalse(list(self.output.parent.glob('*.tmp')))

    def test_a_controlled_stop_stays_a_stop_and_no_write_was_possible(self):
        self.discovery.write_text(json.dumps(discovery(changes(TODAY), extra=1)), encoding='utf-8')
        code, _, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['status'], report['state'], report['writes_possible']), (1, 'stopped', 'no_write_possible', False))
        self.assertEqual(self.sql.calls, [])

    def test_errors_are_classified_by_type_never_by_message(self):
        cases = ((c.ConfigurationError('x'), 'configuration'), (RuntimeError('SUPABASE_URL requis'), 'unexpected'),
                 (ValueError('Collecte insuffisante'), 'unexpected'), (ConnectionError('reseau'), 'io'), (KeyError('x'), 'unexpected'))
        for error, kind in cases:
            with self.subTest(error=repr(error)):
                code, _, _ = self.call_main(client_error=error)
                report = self.written()
                self.assertEqual((code, report['status'], report['error_kind']), (1, 'error', kind))

    def test_unreadable_discovery_is_an_input_error_without_any_call(self):
        self.discovery.write_text('{pas du json', encoding='utf-8')
        code, _, _ = self.call_main()
        self.assertEqual((code, self.written()['error_kind']), (1, 'invalid_input'))
        self.assertEqual(self.sql.calls, [])

    def test_an_unusable_output_directory_blocks_every_write_before_any_call(self):
        blocker = self.tmp / 'file'
        blocker.write_text('x', encoding='utf-8')
        code, out, factory = self.call_main(output=blocker / 'sub' / 'result.json')
        self.assertEqual(code, 1)
        self.assertIn('output_unavailable', out)
        self.assertIn('aucune ecriture tentee', out)
        factory.assert_not_called()
        self.assertEqual(self.sql.calls, [])

    def test_a_report_that_cannot_be_started_blocks_every_write(self):
        with mock.patch.object(c, 'write_report', return_value='PermissionError'):
            code, out, factory = self.call_main(patches=())
        self.assertEqual(code, 1)
        factory.assert_not_called()
        self.assertEqual(self.sql.calls, [])

    def test_a_failure_to_write_the_final_report_is_visible_and_fails_the_run(self):
        real = c.write_report

        def failing_last(target, payload):
            if payload.get('mode') == 'pfl_update_event_run' and 'publication_summary' in payload:
                return 'OSError'
            return real(target, payload)
        code, out, _ = self.call_main(patches=(mock.patch.object(c, 'write_report', failing_last),))
        self.assertEqual(code, 1)
        self.assertIn('report_not_written', out)
        self.assertIn('"confirmed"', out)
        self.assertNotIn('agenda_writes', out)   # aucune reponse brute dans la console

    def test_the_disk_report_shows_an_in_progress_state_before_each_launch(self):
        seen = []
        self.sql.on_execute = lambda step: seen.append((step, self.written()['status'], self.written()['step'], self.written()['record_rpc_called']))
        self.call_main()
        self.assertEqual([item[:3] for item in seen], [('record', 'in_progress', 'record'), ('publish', 'in_progress', 'publish'),
                                                       ('publish', 'in_progress', 'publish')])

    def test_an_interruption_leaves_a_report_saying_the_state_is_unknown(self):
        self.sql.execute_error[FIRST_ID] = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.call_main()
        report = self.written()
        self.assertEqual((report['status'], report['state'], report['writes_possible']), ('interrupted', UNKNOWN, True))
        self.assertIn('Ne pas relancer a l aveugle', report['retry_guidance'])
        self.assertEqual(self.sql.calls.count('publish_update_event_v1'), 1)

    def test_an_indeterminate_result_fails_the_run_and_gives_retry_guidance_without_retrying(self):
        self.sql.execute_error[FIRST_ID] = TimeoutError('Bearer abc.def delai')
        code, out, _ = self.call_main()
        report = self.written()
        self.assertEqual(code, 1)
        self.assertEqual(report['state'], UNKNOWN)
        self.assertEqual(report['publication_summary']['indeterminate'], 1)
        self.assertEqual(report['publication_summary']['not_attempted'], 1)
        self.assertIn('retry_guidance', report)
        self.assertIn('::error::', out)
        self.assertNotIn('abc.def', json.dumps(report))
        self.assertEqual(self.sql.calls.count('publish_update_event_v1'), 1)

    def test_an_invalid_record_response_is_an_error_with_a_bounded_raw_response_and_no_publication(self):
        self.sql.record_tamper = lambda o: {**o, 'agenda_writes': True}
        code, out, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['status'], report['error_kind']), (1, 'error', 'record_contract_invalid'))
        self.assertEqual(report['problems'], ['agenda_writes_not_false'])
        self.assertEqual((report['state'], report['writes_possible']), ('record_answered_no_publication_launched', True))
        self.assertEqual(self.sql.calls, ['record_update_event_report_v1'])
        self.assertLessEqual(len(report['recorded_response']), 4100)

    def test_a_foreign_proposal_makes_the_run_fail_without_any_publication(self):
        def tamper(rows):
            rows[0] = dict(rows[0], ingest_run_id=OTHER_RUN)
            return rows
        self.sql.lookup_tamper = tamper
        code, out, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['status'], report['error_kind'], report['problems']),
                         (1, 'error', 'proposal_lookup_invalid', ['lookup_run_differs']))
        self.assertEqual((report['state'], report['publication_rpc_executions_started'], report['exit_code']),
                         ('record_answered_no_publication_launched', 0, 1))
        self.assertNotIn('retry_guidance', report)
        self.assertIn("L'enregistrement a ete effectue", report['writes_note'])
        self.assertEqual((self.sql.executed, self.sql.order), (['record'], ['record', 'lookup']))

    def test_a_failed_lookup_makes_the_run_fail_without_any_publication(self):
        self.sql.lookup_error = TimeoutError('Bearer abc.def delai')
        code, _, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['error_kind'], report['problems']), (1, 'proposal_lookup_invalid', ['lookup_failed']))
        self.assertNotIn('abc.def', json.dumps(report))
        self.assertEqual(self.sql.executed, ['record'])

    def test_a_record_only_run_neither_reads_back_nor_publishes_and_is_not_uncertain(self):
        code, _, _ = self.call_main(flags=('--record',))
        report = self.written()
        self.assertEqual((code, report['state'], report['exit_code']), (0, 'record_answered_no_publication_launched', 0))
        self.assertNotIn('retry_guidance', report)
        self.assertEqual(self.sql.order, ['record'])

    def test_an_exception_during_the_record_call_leaves_the_record_state_unknown(self):
        class Boom(SqlEmulator):
            def record(self, report):
                raise TimeoutError('delai')
        client = Boom(two_events(TODAY), TODAY)
        code, _, _ = self.call_main(client=client)
        report = self.written()
        self.assertEqual((code, report['state'], report['writes_possible']), (1, 'record_state_unknown', True))
        self.assertEqual(client.calls, ['record_update_event_report_v1'])


class CheckpointReliabilityTests(unittest.TestCase):
    """Le checkpoint precede chaque RPC d'ecriture : s'il n'est pas sauvegarde, rien n'est envoye ; le rapport lu sur disque
    reste prudent. Tous les controles portent sur le fichier reellement ecrit, pas sur la memoire."""

    FIRST, SECOND = FIRST_ID, SECOND_ID

    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tmp = Path(self.directory.name)
        self.sql = SqlEmulator(two_events(TODAY), TODAY)
        self.discovery = self.tmp / 'discovery.json'
        self.discovery.write_text(json.dumps(discovery(changes(TODAY))), encoding='utf-8')
        self.output = self.tmp / 'out' / 'result.json'

    def call_main(self, patches=()):
        argv = ['pfl_update_event_run.py', '--discovery', str(self.discovery), '--output', str(self.output), '--record', '--publish']
        out = io.StringIO()
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(out):
            stack.enter_context(mock.patch.object(sys, 'argv', argv))
            stack.enter_context(mock.patch.object(r, 'supabase_client', mock.Mock(return_value=self.sql)))
            for patch in patches:
                stack.enter_context(patch)
            code = r.main()
        return code, out.getvalue()

    def written(self):
        return json.loads(self.output.read_text(encoding='utf-8'))

    def failing_checkpoint(self, step, proposal_id=None):
        real = c.write_report

        def write(target, payload):
            if payload.get('status') == 'in_progress' and payload.get('step') == step and proposal_id in (None, payload.get('proposal_id')):
                return 'OSError'
            return real(target, payload)
        return mock.patch.object(c, 'write_report', write)

    def capture_then(self, action):
        """A chaque envoi reel, releve le fichier tel qu'un processus interrompu a cet instant l'aurait laisse."""
        seen = []

        def hook(step):
            seen.append((step, self.written()))
            action(step, len(seen))
        self.sql.on_execute = hook
        return seen

    def test_a_record_checkpoint_that_cannot_be_saved_sends_no_record_rpc(self):
        code, out = self.call_main((self.failing_checkpoint('record'),))
        report = self.written()
        self.assertEqual(code, 1)
        self.assertEqual(self.sql.executed, [])
        self.assertEqual((report['status'], report['error_kind'], report['step'], report['rpc_launched']),
                         ('error', 'checkpoint_not_saved', 'record', False))
        self.assertEqual((report['record_rpc_called'], report['state'], report['writes_possible'], report['launch_pending']),
                         (False, 'no_write_possible', False, None))
        self.assertEqual(report['checkpoint_failure'], {'step': 'record', 'proposal_id': None, 'error_type': 'OSError'})
        self.assertEqual(report['checkpoint_error_type'], 'OSError')
        self.assertIn('"error_kind": "checkpoint_not_saved"', out)

    def test_a_publish_checkpoint_that_cannot_be_saved_sends_no_publication_rpc(self):
        code, _ = self.call_main((self.failing_checkpoint('publish'),))
        report = self.written()
        self.assertEqual(code, 1)
        self.assertEqual(self.sql.executed, ['record'])
        self.assertEqual((report['error_kind'], report['step'], report['proposal_id'], report['rpc_launched']),
                         ('checkpoint_not_saved', 'publish', self.FIRST, False))
        self.assertEqual((report['state'], report['publication_rpc_executions_started'], report['publication_attempted']),
                         ('record_answered_no_publication_launched', 0, False))
        self.assertEqual([(e['classification'], e['phase']) for e in report['publication_entries']],
                         [('failed', 'not_launched'), ('not_attempted', 'not_attempted')])
        self.assertNotIn('retry_guidance', report)

    def test_a_later_publish_checkpoint_failure_is_resolved_incomplete_and_keeps_the_earlier_publication_visible(self):
        code, _ = self.call_main((self.failing_checkpoint('publish', self.SECOND),))
        report = self.written()
        self.assertEqual(code, 1)
        self.assertEqual(self.sql.executed, ['record', 'publish:' + self.FIRST])
        self.assertEqual((report['error_kind'], report['proposal_id'], report['state'], report['publication_rpc_executions_started']),
                         ('checkpoint_not_saved', self.SECOND, INCOMPLETE, 1))
        self.assertEqual([e['classification'] for e in report['publication_entries']], ['published', 'failed'])
        self.assertNotIn('retry_guidance', report)
        self.assertTrue(report['writes_possible'])

    def test_the_record_checkpoint_on_disk_is_prudent_when_the_rpc_is_interrupted(self):
        for label, error in (('interruption', KeyboardInterrupt), ('exception', TimeoutError)):
            with self.subTest(label=label):
                self.sql = SqlEmulator(two_events(TODAY), TODAY)

                def action(step, count, error=error):
                    raise error('coupure')
                seen = self.capture_then(action)
                if error is KeyboardInterrupt:
                    with self.assertRaises(KeyboardInterrupt):
                        self.call_main()
                else:
                    self.call_main()
                step, on_disk = seen[0]
                self.assertEqual(step, 'record')
                self.assertEqual((on_disk['status'], on_disk['step'], on_disk['state'], on_disk['writes_possible']),
                                 ('in_progress', 'record', 'record_state_unknown', True))
                self.assertEqual(on_disk['launch_pending'], {'step': 'record', 'proposal_id': None})
                self.assertIn('retry_guidance', on_disk)
                final = self.written()
                self.assertEqual((final['state'], final['writes_possible'], final['record_rpc_called']), ('record_state_unknown', True, True))
                self.assertEqual(final['status'], 'interrupted' if error is KeyboardInterrupt else 'error')
                self.assertEqual(self.sql.executed, ['record'])

    def test_the_publish_checkpoint_on_disk_is_prudent_when_the_rpc_is_interrupted(self):
        for label, error in (('interruption', KeyboardInterrupt), ('exception', TimeoutError)):
            with self.subTest(label=label):
                self.sql = SqlEmulator(two_events(TODAY), TODAY)

                def action(step, count, error=error):
                    if step == 'publish':
                        raise error('coupure')
                seen = self.capture_then(action)
                if error is KeyboardInterrupt:
                    with self.assertRaises(KeyboardInterrupt):
                        self.call_main()
                else:
                    self.call_main()
                step, on_disk = seen[1]
                self.assertEqual(step, 'publish')
                self.assertEqual((on_disk['status'], on_disk['step'], on_disk['proposal_id']), ('in_progress', 'publish', self.FIRST))
                self.assertEqual((on_disk['state'], on_disk['writes_possible']), (UNKNOWN, True))
                self.assertEqual(on_disk['launch_pending'], {'step': 'publish', 'proposal_id': self.FIRST})
                self.assertEqual((on_disk['record_rpc_called'], on_disk['record_response_received']), (True, True))
                self.assertEqual(on_disk['publication_rpc_executions_started'], 0)   # compteur historique inchange : l'etat, lui, est prudent
                self.assertIn('retry_guidance', on_disk)
                final = self.written()
                self.assertEqual((final['state'], final['writes_possible'], final['publication_rpc_executions_started']), (UNKNOWN, True, 1))
                self.assertEqual(self.sql.executed.count('publish:' + self.FIRST), 1)

    def test_with_saved_checkpoints_the_behaviour_is_unchanged_and_each_checkpoint_precedes_its_rpc(self):
        seen = self.capture_then(lambda step, count: None)
        code, out = self.call_main()
        self.assertEqual(code, 0)
        self.assertNotIn('::error::', out)
        self.assertEqual(self.sql.executed, ['record', 'publish:' + self.FIRST, 'publish:' + self.SECOND])
        self.assertEqual([(step, disk['status'], disk['launch_pending']) for step, disk in seen],
                         [('record', 'in_progress', {'step': 'record', 'proposal_id': None}),
                          ('publish', 'in_progress', {'step': 'publish', 'proposal_id': self.FIRST}),
                          ('publish', 'in_progress', {'step': 'publish', 'proposal_id': self.SECOND})])
        final = self.written()
        self.assertEqual((final['exit_code'], final['state'], final['launch_pending']), (0, RESOLVED, None))
        self.assertNotIn('retry_guidance', final)
        self.assertNotIn('checkpoint_failure', final)
        self.assertEqual(final['publication_progress'], {'prepared': 2, 'rpc_executions_started': 2, 'confirmed': 2})
        self.assertEqual([e['phase'] for e in final['publication_entries']], ['confirmed', 'confirmed'])


if __name__ == '__main__':
    unittest.main()

"""Contrat de la chaine de creation d'evenements PFL : enregistrement strict, relecture, publication coherente.

References : record_create_event_report_v1 (migration 20261205172828) et publish_create_event_v1 (migration
20261205174553) ; definitions relues en base le 14 decembre 2026 (md5 1cc13559a482d18168132628eb2df668 et
e71cfccd24034de87903ad7a93e087f0). Le simulateur ci-dessous est une SIMULATION PYTHON des reponses attendues d'apres la
lecture de ces definitions : ce n'est ni PostgreSQL, ni un test d'integration reel, et il n'est jamais connecte a Supabase.
Hors ligne, aucun secret.
"""
import contextlib
import datetime as dt
import io
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

import pfl_create_event_run as r

c = r.contract
NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
TODAY = dt.date.today()
RUN = 'abcdef01-2345-4789-abcd-ef0123456789'
OTHER_RUN = '11111111-2222-4333-8444-555555555555'
UNSET = object()
EXISTING = [{'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'}]


def uid(index):
    return '00000000-0000-4000-8000-%012d' % index


def cand(title, date, slug, source='jsonld', page=''):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': 'new_candidate' if source else 'existing', 'page_html': page,
            'metadata': {'title': title, 'date': date, 'url': url, 'date_source': source}}


def discovery(first_date, second_date, extra=12):
    fillers = [{'source_url': 'https://pflmma.com/event/pfl-passe-%d' % i, 'proposal': 'existing', 'page_html': '',
                'metadata': {'title': 'PFL Passe %d' % i, 'date': '2020-01-%02d' % (i + 1),
                             'url': 'https://pflmma.com/event/pfl-passe-%d' % i, 'date_source': ''}} for i in range(extra)]
    return {'candidates': fillers + [cand('PFL MENA 12 | Professional Fighters League', first_date, 'pflmena-12'),
                                     cand('PFL Africa: Kigali | Professional Fighters League', second_date, 'pfl-africa-kigali')]}


FIXED = discovery('2026-12-11', '2026-12-12')


class Query:
    def __init__(self, action):
        self.action = action

    def execute(self):
        return type('Response', (), {'data': self.action()})()


class Sim:
    """Simulation Python des fonctions SQL de creation (d'apres la lecture des definitions) et de la lecture de proposals."""

    def __init__(self):
        self.log, self.rows, self.report, self.constructed = [], {}, None, []
        self.record_data, self.record_error = UNSET, None
        self.lookup_rows, self.lookup_error = UNSET, None
        self.outcome, self.exec_error, self.build_error, self.on_execute = {}, {}, {}, None
        self.events_rows = [dict(item) for item in EXISTING]

    def table(self, name):
        return Table(self, name)

    def rpc(self, name, params):
        self.constructed.append(name)
        if name == 'record_create_event_report_v1':
            return Query(lambda: self.record(params['p_report']))
        proposal_id = params['p_proposal_id']
        if proposal_id in self.build_error:
            raise self.build_error[proposal_id]
        return Query(lambda: self.publish(proposal_id))

    def record(self, report):
        self.log.append('record')
        if self.on_execute:
            self.on_execute('record')
        if self.record_error:
            raise self.record_error
        self.report = report
        ids = [uid(i + 1) for i in range(len(report['proposals']))]
        for proposal_id, item in zip(ids, report['proposals']):
            self.rows[proposal_id] = {'id': proposal_id, 'ingest_run_id': RUN, 'kind': 'create_event', 'status': 'pending',
                                      'source_url': item['source_url'], 'event_id': item['event_id']}
        default = {'run_id': RUN, 'already_recorded': False, 'proposals_recorded': len(ids), 'proposals_skipped': 0,
                   'proposal_ids': ids, 'report_sha256': 'a' * 64, 'agenda_writes': False}
        if self.record_data is UNSET:
            return default
        return self.record_data(default) if callable(self.record_data) else self.record_data

    def publish(self, proposal_id):
        self.log.append('publish:' + proposal_id)
        if self.on_execute:
            self.on_execute('publish')
        if proposal_id in self.exec_error:
            raise self.exec_error[proposal_id]
        default = {'status': 'published', 'proposal_id': proposal_id, 'event_id': self.rows[proposal_id]['event_id'],
                   'agenda_writes': True, 'journal_writes': True}
        override = self.outcome.get(proposal_id, UNSET)
        if override is UNSET:
            self.rows[proposal_id]['status'] = 'published'
            return default
        return override(default) if callable(override) else override


class Table:
    def __init__(self, sim, name):
        self.sim, self.name, self.ids = sim, name, None

    def select(self, *_args):
        return self

    def eq(self, *_args):
        return self

    def in_(self, _column, values):
        self.ids = list(values)
        return self

    def execute(self):
        if self.name == 'events':
            return type('Response', (), {'data': [dict(item) for item in self.sim.events_rows]})()
        self.sim.log.append('lookup')
        if self.sim.lookup_error:
            raise self.sim.lookup_error
        if self.sim.lookup_rows is not UNSET:
            data = self.sim.lookup_rows(self.sim) if callable(self.sim.lookup_rows) else self.sim.lookup_rows
        else:
            data = [dict(self.sim.rows[i]) for i in self.ids if i in self.sim.rows]
        return type('Response', (), {'data': data})()


def run_with(sim, **kwargs):
    args = dict(record=True, publish=True, now=NOW)
    args.update(kwargs)
    return r.run(sim, FIXED, '', EXISTING, **args)


class RecordResponseBlocksPublicationTests(unittest.TestCase):
    INVALID = (None, {}, [], [1], 'x', {'proposal_ids': 'abc'}, {'run_id': 'run-1', 'proposal_ids': ['id-0', 'id-1']},
               lambda d: {**d, 'agenda_writes': True}, lambda d: {k: v for k, v in d.items() if k != 'already_recorded'},
               lambda d: {**d, 'proposals_recorded': True}, lambda d: {**d, 'proposals_recorded': 1},
               lambda d: {**d, 'proposals_skipped': 1}, lambda d: {**d, 'run_id': 'run-1'},
               lambda d: {**d, 'proposal_ids': [d['proposal_ids'][0], 'id-1']},
               lambda d: {**d, 'proposal_ids': [d['proposal_ids'][0]] * 2}, lambda d: {**d, 'error': 'x'},
               lambda d: [d, d], lambda d: {**d, 'report_sha256': None}, lambda d: {**d, 'already_recorded': 0})

    def test_no_lookup_and_no_publication_follow_an_invalid_record_response(self):
        for bad in self.INVALID:
            with self.subTest(bad=repr(bad)[:60]):
                sim = Sim()
                sim.record_data = bad
                with self.assertRaises(c.RecordContractError):
                    run_with(sim)
                self.assertEqual(sim.log, ['record'])
                self.assertEqual(sim.constructed, ['record_create_event_report_v1'])

    def test_the_dedicated_error_is_not_a_controlled_stop(self):
        for stopped in (ValueError, RuntimeError, OSError, r.StopRun):
            self.assertFalse(issubclass(c.RecordContractError, stopped))

    def test_an_exception_during_the_record_call_publishes_nothing(self):
        sim = Sim()
        sim.record_error = TimeoutError('delai')
        trace = c.new_trace()
        with self.assertRaises(TimeoutError):
            run_with(sim, trace=trace)
        self.assertEqual(sim.log, ['record'])
        self.assertEqual(c.state_of(trace), 'record_state_unknown')

    def test_a_total_skip_publishes_nothing_and_looks_nothing_up(self):
        sim = Sim()
        sim.record_data = lambda d: {**d, 'proposals_recorded': 0, 'proposals_skipped': 2, 'proposal_ids': []}
        _, result = run_with(sim)
        self.assertEqual(sim.log, ['record'])
        self.assertEqual((result['publication_summary']['examined'], c.exit_code_for(result)), (0, 0))


class FirstInsertionAndReplayTests(unittest.TestCase):
    def test_nominal_run_reads_back_the_proposals_before_publishing_each_one_once(self):
        sim = Sim()
        _, result = run_with(sim)
        self.assertEqual(sim.log, ['record', 'lookup', 'publish:' + uid(1), 'publish:' + uid(2)])
        self.assertEqual([e['phase'] for e in result['published']], ['confirmed', 'confirmed'])
        self.assertEqual(c.exit_code_for(result), 0)

    def test_record_only_does_not_read_back_nor_publish(self):
        sim = Sim()
        run_with(sim, publish=False)
        self.assertEqual(sim.log, ['record'])

    def test_a_replay_publishes_only_the_proposals_still_pending(self):
        sim = Sim()
        sim.record_data = lambda d: {'run_id': RUN, 'already_recorded': True, 'proposals_recorded': 0, 'proposals_skipped': 0,
                                     'proposal_ids': d['proposal_ids'][1:], 'agenda_writes': False}
        _, result = run_with(sim)
        self.assertEqual(sim.log, ['record', 'lookup', 'publish:' + uid(2)])
        self.assertEqual(result['publication_summary']['published'], 1)

    def test_a_replay_without_pending_proposal_publishes_nothing(self):
        sim = Sim()
        sim.record_data = lambda d: {'run_id': RUN, 'already_recorded': True, 'proposals_recorded': 0, 'proposals_skipped': 0,
                                     'proposal_ids': [], 'agenda_writes': False}
        run_with(sim)
        self.assertEqual(sim.log, ['record'])

    def test_a_replay_with_counters_or_too_many_ids_is_refused(self):
        for changes in ({'proposals_recorded': 1}, {'proposal_ids': [uid(1), uid(2), uid(3)]}):
            sim = Sim()
            sim.record_data = lambda d, changes=changes: {'run_id': RUN, 'already_recorded': True, 'proposals_recorded': 0,
                                                          'proposals_skipped': 0, 'proposal_ids': d['proposal_ids'],
                                                          'agenda_writes': False, **changes}
            with self.assertRaises(c.RecordContractError):
                run_with(sim)
            self.assertEqual(sim.log, ['record'])


class CorrespondenceTests(unittest.TestCase):
    def test_the_order_of_the_returned_ids_is_never_relied_upon(self):
        sim = Sim()
        sim.record_data = lambda d: {**d, 'proposal_ids': list(reversed(d['proposal_ids']))}
        sim.lookup_rows = lambda s: [dict(s.rows[i]) for i in (uid(1), uid(2))]
        _, result = run_with(sim)
        self.assertEqual(sim.log, ['record', 'lookup', 'publish:' + uid(2), 'publish:' + uid(1)])
        self.assertEqual([e['classification'] for e in result['published']], ['published', 'published'])

    def test_every_lookup_discrepancy_blocks_every_publication(self):
        def change(**changes):
            def rows(sim):
                items = [dict(sim.rows[i]) for i in (uid(1), uid(2))]
                items[0].update(changes)
                return items
            return rows
        cases = (change(event_id='pfl-auto-000000000000'), change(ingest_run_id=OTHER_RUN), change(status='published'),
                 change(kind='card_update'), change(source_url='https://pflmma.com/event/autre'),
                 lambda s: [dict(s.rows[uid(1)])], lambda s: [dict(s.rows[uid(1)]), dict(s.rows[uid(1)])],
                 lambda s: [dict(s.rows[uid(1)]), dict(s.rows[uid(2)], event_id=s.rows[uid(1)]['event_id'])],
                 lambda s: None, lambda s: {'id': uid(1)})
        for rows in cases:
            with self.subTest(rows=getattr(rows, '__qualname__', rows)):
                sim = Sim()
                sim.lookup_rows = rows
                with self.assertRaises(c.ProposalLookupError):
                    run_with(sim)
                self.assertEqual(sim.log, ['record', 'lookup'])

    def test_a_failed_lookup_publishes_nothing_and_keeps_the_record_state(self):
        sim, trace = Sim(), c.new_trace()
        sim.lookup_error = TimeoutError('Bearer abc.def')
        with self.assertRaises(c.ProposalLookupError) as caught:
            run_with(sim, trace=trace)
        self.assertNotIn('abc.def', json.dumps(caught.exception.detail))
        self.assertEqual(sim.log, ['record', 'lookup'])
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')

    def test_the_returned_event_must_be_the_one_of_the_proposal(self):
        for label, tamper in (('other_expected_event', lambda d: {**d, 'event_id': r.build_event_id('PFL', 'https://pflmma.com/event/pfl-africa-kigali')}),
                              ('unknown_event', lambda d: {**d, 'event_id': 'pfl-auto-000000000000'})):
            with self.subTest(label=label):
                sim = Sim()
                sim.outcome[uid(1)] = tamper
                if label == 'other_expected_event':
                    sim.outcome[uid(1)] = lambda d: {**d, 'event_id': sim.rows[uid(2)]['event_id']}
                _, result = run_with(sim)
                self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted'])
                self.assertEqual(sim.log.count('publish:' + uid(2)), 0)


class PublicationOutcomeTests(unittest.TestCase):
    TAMPERS = (('extra_key', lambda d: {**d, 'error': 'x'}), ('missing_key', lambda d: {k: v for k, v in d.items() if k != 'event_id'}),
               ('agenda_false', lambda d: {**d, 'agenda_writes': False}), ('journal_false', lambda d: {**d, 'journal_writes': None}),
               ('flags_as_ints', lambda d: {**d, 'agenda_writes': 1}), ('other_proposal', lambda d: {**d, 'proposal_id': uid(99)}),
               ('unknown_status', lambda d: {**d, 'status': 'weird'}), ('error_status', lambda d: {'status': 'error'}),
               ('empty', lambda d: {}), ('none', lambda d: None), ('list_of_two', lambda d: [d, d]),
               ('empty_list', lambda d: []), ('text', lambda d: 'published'))

    def test_an_incoherent_publication_response_is_indeterminate_and_halts_the_rest(self):
        for label, tamper in self.TAMPERS:
            with self.subTest(label=label):
                sim = Sim()
                sim.outcome[uid(1)] = tamper
                _, result = run_with(sim)
                self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted'])
                self.assertEqual(sim.log.count('publish:' + uid(1)), 1)
                self.assertEqual(sim.log.count('publish:' + uid(2)), 0)
                self.assertEqual(c.exit_code_for(result), 1)

    def test_explicit_non_writing_answers_are_not_errors_and_do_not_halt_the_next(self):
        for status, classification in (('already_published', 'already_done'), ('disabled', 'disabled'),
                                       ('duplicate_requires_review', 'review_required')):
            with self.subTest(status=status):
                sim = Sim()
                sim.outcome[uid(1)] = {'status': status, 'agenda_writes': False, 'journal_writes': False}
                _, result = run_with(sim)
                self.assertEqual([e['classification'] for e in result['published']], [classification, 'published'])
                self.assertEqual(c.exit_code_for(result), 0)

    def test_a_non_writing_status_with_write_flags_or_extra_keys_is_indeterminate(self):
        for answer in ({'status': 'disabled', 'agenda_writes': True, 'journal_writes': False},
                       {'status': 'duplicate_requires_review', 'agenda_writes': False, 'journal_writes': False, 'reason': 'x'},
                       {'status': 'already_published', 'agenda_writes': False}):
            sim = Sim()
            sim.outcome[uid(1)] = answer
            _, result = run_with(sim)
            self.assertEqual(result['published'][0]['classification'], 'indeterminate')
            self.assertEqual(result['published'][1]['classification'], 'not_attempted')

    def test_an_exception_after_the_send_is_indeterminate_and_halts_the_rest(self):
        sim, trace = Sim(), c.new_trace()
        sim.exec_error[uid(1)] = TimeoutError('Bearer abc.def delai')
        _, result = run_with(sim, trace=trace)
        self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted'])
        self.assertNotIn('abc.def', json.dumps(result))
        self.assertEqual(c.state_of(trace), 'publication_state_unknown')
        self.assertEqual(sim.log.count('publish:' + uid(2)), 0)

    def test_a_request_not_built_is_failed_but_the_next_one_is_still_published(self):
        sim = Sim()
        sim.build_error[uid(1)] = RuntimeError('construction')
        _, result = run_with(sim)
        self.assertEqual([e['classification'] for e in result['published']], ['failed', 'published'])
        self.assertEqual(c.exit_code_for(result), 1)


class InspectionTests(unittest.TestCase):
    PID, EID = uid(1), 'pfl-auto-aaaaaaaaaaaa'
    EXPECTED = {'pfl-auto-aaaaaaaaaaaa': {'source_url': 'u'}}

    def published(self, **changes):
        value = {'status': 'published', 'proposal_id': self.PID, 'event_id': self.EID, 'agenda_writes': True, 'journal_writes': True}
        value.update(changes)
        return value

    def test_a_coherent_response_is_accepted(self):
        self.assertEqual(r.inspect_publication(self.published(), self.PID, self.EXPECTED, {self.PID: self.EID}), ('published', ''))
        self.assertEqual(r.inspect_publication(self.published()), ('published', ''))

    def test_each_write_flag_must_be_strictly_true_for_a_publication(self):
        for key in ('agenda_writes', 'journal_writes'):
            for value in (False, None, 0, 1, 'true', [], {}):
                with self.subTest(key=key, value=repr(value)):
                    self.assertEqual(r.inspect_publication(self.published(**{key: value}), self.PID, self.EXPECTED),
                                     ('indeterminate', 'write_flags_contradict_status'))

    def test_identity_checks(self):
        cases = (({'event_id': None}, 'published_identity_invalid'), ({'event_id': ''}, 'published_identity_invalid'),
                 ({'proposal_id': uid(2)}, 'published_identity_invalid'), ({'proposal_id': None}, 'published_identity_invalid'),
                 ({'event_id': 'pfl-auto-bbbbbbbbbbbb'}, 'published_event_unexpected'))
        for changes, problem in cases:
            self.assertEqual(r.inspect_publication(self.published(**changes), self.PID, self.EXPECTED), ('indeterminate', problem))
        self.assertEqual(r.inspect_publication(self.published(), self.PID, self.EXPECTED, {self.PID: 'pfl-auto-bbbbbbbbbbbb'}),
                         ('indeterminate', 'published_event_differs_from_proposal'))

    def test_a_published_status_alone_is_never_a_confirmation(self):
        self.assertEqual(r.inspect_publication({'status': 'published'}, self.PID, self.EXPECTED),
                         ('indeterminate', 'response_envelope_ambiguous'))

    def test_non_dictionaries_are_indeterminate(self):
        for bad in (None, [], 'published', 0, True):
            self.assertEqual(r.inspect_publication(bad), ('indeterminate', 'response_not_an_object'))


class ExpectationsTests(unittest.TestCase):
    def proposal(self, **changes):
        url = 'https://pflmma.com/event/pflmena-12'
        value = {'kind': 'create_event', 'org': 'PFL', 'event_id': r.build_event_id('PFL', url), 'source_url': url}
        value.update(changes)
        return value

    def test_expected_events_are_computed_from_the_sent_report(self):
        expected = r.expectations({'proposals': [self.proposal()]})
        self.assertEqual(list(expected.values()), [{'source_url': 'https://pflmma.com/event/pflmena-12'}])

    def test_an_unusable_report_is_refused_before_any_call(self):
        for report in ({}, {'proposals': None}, {'proposals': ['x']}, {'proposals': [self.proposal(event_id='')]},
                       {'proposals': [self.proposal(source_url=None)]}, {'proposals': [self.proposal(), self.proposal()]},
                       {'proposals': [self.proposal(event_id='pfl-auto-000000000000')]}):
            with self.subTest(report=repr(report)[:60]):
                with self.assertRaises(c.ReportShapeError):
                    r.expectations(report)

    def test_a_malformed_report_never_reaches_the_record_function(self):
        sim = Sim()
        bad = {'mode': 'create_event_proposal_report', 'summary': {'proposals': 1, 'skipped': 0},
               'proposals': [self.proposal(event_id='pfl-auto-000000000000')]}
        with mock.patch.object(r, 'build_proposals', return_value=bad):
            with self.assertRaises(c.ReportShapeError):
                run_with(sim)
        self.assertEqual((sim.constructed, sim.log), ([], []))


class CheckpointTests(unittest.TestCase):
    def test_a_checkpoint_failure_for_the_record_sends_nothing(self):
        sim, trace = Sim(), c.new_trace()
        with self.assertRaises(c.CheckpointError) as caught:
            run_with(sim, trace=trace, checkpoint=lambda step, proposal_id: 'OSError')
        self.assertEqual((caught.exception.step, sim.log), ('record', []))
        self.assertEqual((trace['record_rpc_called'], c.state_of(trace)), (False, 'no_write_possible'))

    def test_a_checkpoint_failure_for_a_publication_sends_no_publication(self):
        sim, trace = Sim(), c.new_trace()
        with self.assertRaises(c.CheckpointError):
            run_with(sim, trace=trace, checkpoint=lambda step, proposal_id: 'OSError' if step == 'publish' else None)
        self.assertEqual(sim.log, ['record', 'lookup'])
        entries = trace['partial_result']['published']
        self.assertEqual([(e['classification'], e['phase']) for e in entries], [('failed', 'not_launched'), ('not_attempted', 'not_attempted')])

    def test_the_state_is_prudent_when_each_checkpoint_is_saved(self):
        sim, trace, seen = Sim(), c.new_trace(), []

        def checkpoint(step, proposal_id):
            seen.append((step, proposal_id, c.state_of(trace), list(sim.log)))
        run_with(sim, trace=trace, checkpoint=checkpoint)
        self.assertEqual(seen, [('record', None, 'record_state_unknown', []),
                                ('publish', uid(1), 'publication_state_unknown', ['record', 'lookup']),
                                ('publish', uid(2), 'publication_state_unknown', ['record', 'lookup', 'publish:' + uid(1)])])


class MainTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tmp = Path(self.directory.name)
        self.sim = Sim()
        self.input = self.tmp / 'discovery.json'
        self.set_discovery(discovery((TODAY + dt.timedelta(days=20)).isoformat(), (TODAY + dt.timedelta(days=21)).isoformat()))
        self.output = self.tmp / 'out' / 'result.json'
        fake = types.ModuleType('pfl_daily_discovery')
        fake.LISTING_URL, fake.fetch_page = 'https://pflmma.com/events', lambda url: ''
        self.fake_module = fake

    def set_discovery(self, payload):
        self.input.write_text(json.dumps(payload), encoding='utf-8')

    def call_main(self, flags=('--record', '--publish'), client_error=None, output=None):
        argv = ['pfl_create_event_run.py', '--discovery', str(self.input), '--output', str(output or self.output), *flags]
        factory = mock.Mock(side_effect=client_error) if client_error else mock.Mock(return_value=self.sim)
        out = io.StringIO()
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(out):
            stack.enter_context(mock.patch.object(sys, 'argv', argv))
            stack.enter_context(mock.patch.object(r, 'supabase_client', factory))
            stack.enter_context(mock.patch.dict(sys.modules, {'pfl_daily_discovery': self.fake_module}))
            code = r.main()
        return code, out.getvalue(), factory

    def written(self):
        return json.loads(self.output.read_text(encoding='utf-8'))

    def test_a_nominal_run_writes_a_complete_report_and_exits_zero(self):
        code, out, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['exit_code'], report['state']), (0, 0, 'publication_resolved'))
        self.assertNotIn('retry_guidance', report)
        self.assertEqual(report['publication_progress'], {'prepared': 2, 'rpc_executions_started': 2, 'confirmed': 2})
        self.assertEqual([e['phase'] for e in report['publication_entries']], ['confirmed', 'confirmed'])
        self.assertEqual(self.sim.log, ['record', 'lookup', 'publish:' + uid(1), 'publish:' + uid(2)])
        self.assertNotIn('::error::', out)
        self.assertFalse(list(self.output.parent.glob('*.tmp')))

    def test_without_the_record_flag_no_rpc_is_made_and_the_run_succeeds(self):
        code, _, _ = self.call_main(flags=())
        self.assertEqual((code, self.sim.constructed, self.written()['state']), (0, [], 'no_write_possible'))

    def test_a_controlled_stop_stays_a_stop(self):
        self.set_discovery(discovery('2999-01-01', '2999-01-02', extra=1))
        code, _, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['status'], report['state'], report['writes_possible']), (1, 'stopped', 'no_write_possible', False))
        self.assertEqual(self.sim.constructed, [])

    def test_configuration_and_input_errors_are_classified_by_type(self):
        code, _, _ = self.call_main(client_error=c.ConfigurationError('SUPABASE_URL requis'))
        self.assertEqual((code, self.written()['error_kind']), (1, 'configuration'))
        self.input.write_text('{pas du json', encoding='utf-8')
        code, _, factory = self.call_main()
        self.assertEqual((code, self.written()['error_kind']), (1, 'invalid_input'))
        factory.assert_not_called()

    def test_an_invalid_record_response_is_an_error_without_publication(self):
        self.sim.record_data = lambda d: {**d, 'agenda_writes': True}
        code, _, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['error_kind'], report['problems']), (1, 'record_contract_invalid', ['agenda_writes_not_false']))
        self.assertEqual(self.sim.log, ['record'])

    def test_an_indeterminate_publication_fails_the_run_without_retrying(self):
        self.sim.exec_error[uid(1)] = TimeoutError('Bearer abc.def delai')
        code, out, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['publication_summary']['indeterminate'], report['publication_summary']['not_attempted']), (1, 1, 1))
        self.assertIn('retry_guidance', report)
        self.assertIn('::error::', out)
        self.assertNotIn('abc.def', json.dumps(report))
        self.assertEqual(self.sim.log.count('publish:' + uid(1)), 1)

    def test_an_interruption_leaves_a_report_saying_the_state_is_unknown(self):
        self.sim.exec_error[uid(1)] = KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.call_main()
        report = self.written()
        self.assertEqual((report['status'], report['state'], report['writes_possible']), ('interrupted', 'publication_state_unknown', True))

    def test_the_disk_report_shows_an_in_progress_state_before_each_launch(self):
        seen = []
        self.sim.on_execute = lambda step: seen.append((step, self.written()['status'], self.written()['step']))
        self.call_main()
        self.assertEqual(seen, [('record', 'in_progress', 'record'), ('publish', 'in_progress', 'publish'), ('publish', 'in_progress', 'publish')])

    def test_a_record_checkpoint_that_cannot_be_saved_sends_no_rpc(self):
        real = c.write_report

        def failing(target, payload):
            return 'OSError' if payload.get('status') == 'in_progress' and payload.get('step') == 'record' else real(target, payload)
        with mock.patch.object(c, 'write_report', failing):
            code, _, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['error_kind'], report['rpc_launched']), (1, 'checkpoint_not_saved', False))
        self.assertEqual(self.sim.log, [])

    def test_an_unusable_output_directory_blocks_every_call(self):
        blocker = self.tmp / 'file'
        blocker.write_text('x', encoding='utf-8')
        code, out, factory = self.call_main(output=blocker / 'sub' / 'result.json')
        self.assertEqual(code, 1)
        self.assertIn('output_unavailable', out)
        factory.assert_not_called()


if __name__ == '__main__':
    unittest.main()

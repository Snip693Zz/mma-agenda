"""Contrat de la chaine de creation de cartes PFL : enregistrement strict, relecture, publication coherente.

References : record_card_create_report_v1 et publish_card_create_v1 (migration 20261206013200), card_report_item_error_v1 ;
definitions relues en base le 14 decembre 2026 (md5 b476a91f30b34b6cdc9748dfc2653e10, 72f95a32df77bc04b2e4a5834613f73c et
f54461056031a3603e6ef3bb052b9091). Le simulateur ci-dessous est une SIMULATION PYTHON des reponses attendues d'apres la
lecture de ces definitions : ce n'est ni PostgreSQL, ni un test d'integration reel, et il n'est jamais connecte a Supabase.
Hors ligne, aucun secret.
"""
import contextlib
import io
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pfl_card_create_run as r

c = r.contract
RUN = 'abcdef01-2345-4789-abcd-ef0123456789'
OTHER_RUN = '11111111-2222-4333-8444-555555555555'
UNSET = object()


def uid(index):
    return '00000000-0000-4000-8000-%012d' % index


def fight(a, b, position, card_position=1):
    return {'fighter_a': a, 'fighter_b': b, 'fighter_a_url': 'https://pflmma.com/fighter/' + a.lower(),
            'fighter_b_url': 'https://pflmma.com/fighter/' + b.lower(), 'weight_class': '', 'record_a': '1-0-0', 'nc_a': None,
            'record_b': '2-1-0', 'nc_b': None, 'position': position, 'card_position': card_position}


def entry(event_id, status='card_candidate', two_sections=False):
    sections = [{'kind': 'main', 'position': 1, 'name': 'Carte principale', 'start_at': '2026-12-12T18:00:00+00:00',
                 'fights': [fight('Alpha', 'Bravo', 0), fight('Charlie', 'Delta', 1)]}]
    if two_sections:
        sections.append({'kind': 'preliminary', 'position': 0, 'name': 'Early Card', 'start_at': '2026-12-12T16:00:00+00:00',
                         'fights': [fight('Echo', 'Foxtrot', 0, 0)]})
    return {'event_id': event_id, 'event_date': '2026-12-12', 'source_url': 'https://pflmma.com/event/' + event_id,
            'status': status, 'reason': '', 'warnings': [], 'headings': [], 'row_count': 2,
            'sections_summary': [], 'sections': sections if status == 'card_candidate' else []}


def make_report(specs=(('pfl-a', 'card_candidate', True), ('pfl-b', 'card_candidate', False), ('pfl-c', 'blocked', False),
                       ('pfl-d', 'no_candidate', False))):
    events = [entry(event_id, status, two) for event_id, status, two in specs]
    count = lambda status: sum(1 for e in events if e['status'] == status)
    return {'mode': 'pfl_card_create_report', 'org': 'PFL', 'as_of': '2026-12-05', 'generated_at': '2026-12-05T06:00:00+00:00',
            'database_writes': False, 'automatic_publication': False, 'events': events,
            'summary': {'events_without_card': len(events), 'card_candidate': count('card_candidate'),
                        'blocked': count('blocked'), 'no_candidate': count('no_candidate')}}


class Query:
    def __init__(self, action):
        self.action = action

    def execute(self):
        return type('Response', (), {'data': self.action()})()


class Sim:
    """Simulation Python des fonctions SQL de cartes (d'apres la lecture des definitions) et de la lecture de proposals."""

    def __init__(self):
        self.log, self.rows, self.entries, self.constructed = [], {}, {}, []
        self.record_data, self.record_error, self.lookup_rows, self.lookup_error = UNSET, None, UNSET, None
        self.outcome, self.exec_error, self.build_error, self.on_execute = {}, {}, {}, None

    def table(self, name):
        return Table(self)

    def rpc(self, name, params):
        self.constructed.append(name)
        if name == 'record_card_create_report_v1':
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
        candidates = [e for e in report['events'] if e['status'] == 'card_candidate']
        ids = [uid(i + 1) for i in range(len(candidates))]
        for proposal_id, item in zip(ids, candidates):
            self.entries[proposal_id] = item
            self.rows[proposal_id] = {'id': proposal_id, 'ingest_run_id': RUN, 'kind': 'card_update', 'status': 'pending',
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
        item = self.entries[proposal_id]
        names = sorted({f[k] for s in item['sections'] for f in s['fights'] for k in ('fighter_a', 'fighter_b')})
        default = {'status': 'published', 'proposal_id': proposal_id, 'event_id': item['event_id'], 'cards': len(item['sections']),
                   'fights': sum(len(s['fights']) for s in item['sections']), 'fighters_created': names,
                   'fighters_updated': [], 'fighters_kept': [], 'agenda_writes': True, 'journal_writes': True}
        override = self.outcome.get(proposal_id, UNSET)
        if override is UNSET:
            self.rows[proposal_id]['status'] = 'published'
            return default
        return override(default) if callable(override) else override


class Table:
    def __init__(self, sim):
        self.sim, self.ids = sim, None

    def select(self, *_args):
        return self

    def in_(self, _column, values):
        self.ids = list(values)
        return self

    def execute(self):
        self.sim.log.append('lookup')
        if self.sim.lookup_error:
            raise self.sim.lookup_error
        if self.sim.lookup_rows is not UNSET:
            data = self.sim.lookup_rows(self.sim) if callable(self.sim.lookup_rows) else self.sim.lookup_rows
        else:
            data = [dict(self.sim.rows[i]) for i in self.ids if i in self.sim.rows]
        return type('Response', (), {'data': data})()


def go(sim, report=None, **kwargs):
    args = dict(record=True, publish=True)
    args.update(kwargs)
    return r.run(sim, report if report is not None else make_report(), **args)


class CandidatesAreComputedFromTheEntriesTests(unittest.TestCase):
    def test_the_expected_total_is_the_number_of_candidates_not_the_number_of_entries(self):
        report = make_report()
        self.assertEqual((len(report['events']), len(r.candidate_entries(report))), (4, 2))
        sim = Sim()
        sim.record_data = lambda d: {**d, 'proposals_recorded': 2, 'proposals_skipped': 2}
        with self.assertRaises(c.RecordContractError) as caught:
            go(sim)
        self.assertEqual(caught.exception.problems, ['counters_differ_from_total'])
        self.assertEqual(sim.log, ['record'])

    def test_a_skipped_candidate_is_counted_in_the_candidate_total(self):
        sim = Sim()
        sim.record_data = lambda d: {**d, 'proposals_recorded': 1, 'proposals_skipped': 1, 'proposal_ids': d['proposal_ids'][:1]}
        result = go(sim)
        self.assertEqual(sim.log, ['record', 'lookup', 'publish:' + uid(1)])
        self.assertEqual(result['publication_summary']['published'], 1)

    def test_a_summary_that_disagrees_with_the_entries_stops_before_any_call(self):
        for declared in (0, 1, 3, True, None, '2'):
            with self.subTest(declared=declared):
                report = make_report()
                report['summary']['card_candidate'] = declared
                sim = Sim()
                with self.assertRaises(c.ReportShapeError):
                    go(sim, report)
                self.assertEqual(sim.constructed, [])

    def test_missing_or_invalid_entries_stop_before_any_call(self):
        for events in (None, 'x', {}):
            report = make_report()
            report['events'] = events
            sim = Sim()
            with self.assertRaises(c.ReportShapeError):
                go(sim, report)
            self.assertEqual(sim.constructed, [])

    def test_without_any_candidate_the_function_is_never_called(self):
        sim = Sim()
        report = make_report((('pfl-c', 'blocked', False), ('pfl-d', 'no_candidate', False)))
        result = go(sim, report)
        self.assertEqual((sim.constructed, result['recorded']), ([], None))

    def test_a_wrong_organisation_or_a_malformed_candidate_stops_before_any_call(self):
        def break_(report):
            report['org'] = 'UFC'
            return report

        def no_sections(report):
            report['events'][0]['sections'] = []
            return report

        def empty_fights(report):
            report['events'][0]['sections'][0]['fights'] = []
            return report

        def blank_name(report):
            report['events'][0]['sections'][0]['fights'][0]['fighter_a'] = ' '
            return report

        def duplicate_event(report):
            report['events'][1]['event_id'] = report['events'][0]['event_id']
            return report

        def missing_url(report):
            report['events'][0]['source_url'] = None
            return report
        for mutate in (break_, no_sections, empty_fights, blank_name, duplicate_event, missing_url):
            with self.subTest(case=mutate.__name__):
                sim = Sim()
                with self.assertRaises(c.ReportShapeError):
                    go(sim, mutate(make_report()))
                self.assertEqual(sim.constructed, [])


class RecordResponseBlocksPublicationTests(unittest.TestCase):
    INVALID = (None, {}, [], 'x', {'proposal_ids': 'abc'}, {'run_id': None, 'proposal_ids': [], 'proposals_recorded': 0},
               lambda d: {**d, 'run_id': None}, lambda d: {**d, 'agenda_writes': True}, lambda d: {**d, 'proposals_skipped': True},
               lambda d: {**d, 'proposal_ids': ['p1', 'p2']}, lambda d: {**d, 'proposal_ids': [d['proposal_ids'][0]] * 2},
               lambda d: {**d, 'extra': 1}, lambda d: [d, d], lambda d: {k: v for k, v in d.items() if k != 'report_sha256'},
               lambda d: {**d, 'proposals_recorded': 1})

    def test_no_lookup_and_no_publication_follow_an_invalid_record_response(self):
        for bad in self.INVALID:
            with self.subTest(bad=repr(bad)[:60]):
                sim = Sim()
                sim.record_data = bad
                with self.assertRaises(c.RecordContractError):
                    go(sim)
                self.assertEqual(sim.log, ['record'])

    def test_an_exception_during_the_record_call_leaves_the_state_unknown_and_publishes_nothing(self):
        sim, trace = Sim(), c.new_trace()
        sim.record_error = TimeoutError('delai')
        with self.assertRaises(TimeoutError):
            go(sim, trace=trace)
        self.assertEqual((sim.log, c.state_of(trace)), (['record'], 'record_state_unknown'))

    def test_a_replay_publishes_only_the_proposals_still_pending(self):
        sim = Sim()
        sim.record_data = lambda d: {'run_id': RUN, 'already_recorded': True, 'proposals_recorded': 0, 'proposals_skipped': 0,
                                     'proposal_ids': d['proposal_ids'][1:], 'agenda_writes': False}
        result = go(sim)
        self.assertEqual(sim.log, ['record', 'lookup', 'publish:' + uid(2)])
        self.assertEqual(result['publication_summary']['published'], 1)

    def test_a_replay_that_reports_a_total_of_zero_is_refused(self):
        sim = Sim()
        sim.record_data = {'run_id': None, 'already_recorded': False, 'proposals_recorded': 0, 'proposals_skipped': 0,
                           'proposal_ids': [], 'agenda_writes': False}
        with self.assertRaises(c.RecordContractError):
            go(sim)


class CorrespondenceTests(unittest.TestCase):
    def test_the_nominal_run_reads_the_proposals_back_before_publishing(self):
        sim = Sim()
        result = go(sim)
        self.assertEqual(sim.log, ['record', 'lookup', 'publish:' + uid(1), 'publish:' + uid(2)])
        self.assertEqual([e['phase'] for e in result['published']], ['confirmed', 'confirmed'])
        self.assertEqual(c.exit_code_for(result), 0)

    def test_the_order_of_the_returned_ids_is_never_relied_upon(self):
        sim = Sim()
        sim.record_data = lambda d: {**d, 'proposal_ids': list(reversed(d['proposal_ids']))}
        sim.lookup_rows = lambda s: [dict(s.rows[i]) for i in (uid(1), uid(2))]
        result = go(sim)
        self.assertEqual(sim.log, ['record', 'lookup', 'publish:' + uid(2), 'publish:' + uid(1)])
        self.assertEqual([e['classification'] for e in result['published']], ['published', 'published'])

    def test_every_lookup_discrepancy_blocks_every_publication(self):
        def change(**changes):
            def rows(sim):
                items = [dict(sim.rows[i]) for i in (uid(1), uid(2))]
                items[0].update(changes)
                return items
            return rows
        cases = (change(event_id='pfl-other'), change(ingest_run_id=OTHER_RUN), change(status='published'),
                 change(kind='create_event'), change(source_url='https://pflmma.com/event/autre'),
                 lambda s: [dict(s.rows[uid(1)])], lambda s: [dict(s.rows[uid(1)]), dict(s.rows[uid(2)], event_id=s.rows[uid(1)]['event_id'])],
                 lambda s: None)
        for rows in cases:
            with self.subTest(rows=getattr(rows, '__qualname__', rows)):
                sim = Sim()
                sim.lookup_rows = rows
                with self.assertRaises(c.ProposalLookupError):
                    go(sim)
                self.assertEqual(sim.log, ['record', 'lookup'])

    def test_a_failed_lookup_publishes_nothing(self):
        sim = Sim()
        sim.lookup_error = TimeoutError('delai')
        with self.assertRaises(c.ProposalLookupError):
            go(sim)
        self.assertEqual(sim.log, ['record', 'lookup'])

    def test_the_returned_event_must_be_the_one_of_the_proposal(self):
        sim = Sim()
        sim.outcome[uid(1)] = lambda d: {**d, 'event_id': sim.rows[uid(2)]['event_id']}
        result = go(sim)
        self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][0]['failure_kind'], 'published_event_differs_from_proposal')
        self.assertNotIn('publish:' + uid(2), sim.log)


class PublicationOutcomeTests(unittest.TestCase):
    KEPT = {'name': 'Delta', 'reason': 'fiche_manuelle_ou_autre_source', 'record_page': '1-0-0', 'record_base': '2-0-0'}
    TAMPERS = (('extra_key', lambda d: {**d, 'error': 'x'}), ('missing_cards', lambda d: {k: v for k, v in d.items() if k != 'cards'}),
               ('agenda_false', lambda d: {**d, 'agenda_writes': False}), ('journal_none', lambda d: {**d, 'journal_writes': None}),
               ('other_proposal', lambda d: {**d, 'proposal_id': uid(99)}), ('unknown_event', lambda d: {**d, 'event_id': 'pfl-zzz'}),
               ('cards_mismatch', lambda d: {**d, 'cards': d['cards'] + 1}), ('cards_bool', lambda d: {**d, 'cards': True}),
               ('fights_mismatch', lambda d: {**d, 'fights': d['fights'] - 1}), ('fights_negative', lambda d: {**d, 'fights': -1}),
               ('created_not_list', lambda d: {**d, 'fighters_created': 'Alpha'}), ('created_item_not_text', lambda d: {**d, 'fighters_created': [1]}),
               ('updated_unexpected_name', lambda d: {**d, 'fighters_updated': ['Inconnu']}),
               ('duplicate_names', lambda d: {**d, 'fighters_updated': [d['fighters_created'][0]]}),
               ('kept_not_list', lambda d: {**d, 'fighters_kept': {}}), ('kept_unknown_reason', lambda d: {**d, 'fighters_kept': [{**PublicationOutcomeTests.KEPT, 'reason': 'autre'}]}),
               ('kept_wrong_keys', lambda d: {**d, 'fighters_kept': [{'name': 'Delta', 'reason': 'adresse_differente', 'record_page': None, 'record_base': None}]}),
               ('kept_not_object', lambda d: {**d, 'fighters_kept': ['Delta']}), ('unknown_status', lambda d: {**d, 'status': 'weird'}),
               ('empty', lambda d: {}), ('none', lambda d: None), ('list_of_two', lambda d: [d, d]), ('text', lambda d: 'published'))

    def test_an_incoherent_publication_response_is_indeterminate_and_halts_the_rest(self):
        for label, tamper in self.TAMPERS:
            with self.subTest(label=label):
                sim = Sim()
                sim.outcome[uid(1)] = tamper
                result = go(sim)
                self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted'])
                self.assertEqual((sim.log.count('publish:' + uid(1)), sim.log.count('publish:' + uid(2))), (1, 0))
                self.assertEqual(c.exit_code_for(result), 1)

    def test_kept_fighters_with_a_known_reason_and_exact_keys_are_accepted(self):
        for kept in (self.KEPT, {'name': 'Delta', 'reason': 'adresse_differente', 'url_page': 'u', 'url_base': None}):
            sim = Sim()
            sim.outcome[uid(1)] = lambda d, kept=kept: {**d, 'fighters_created': ['Alpha', 'Bravo', 'Charlie', 'Echo', 'Foxtrot'],
                                                       'fighters_kept': [kept]}
            result = go(sim)
            self.assertEqual(result['published'][0]['classification'], 'published')

    def test_explicit_non_writing_answers_are_not_errors_and_do_not_halt_the_next(self):
        cases = (({'status': 'already_published', 'agenda_writes': False, 'journal_writes': False}, 'already_done'),
                 ({'status': 'disabled', 'agenda_writes': False, 'journal_writes': False}, 'disabled'),
                 ({'status': 'review_required', 'reason': 'Cartes deja presentes', 'agenda_writes': False, 'journal_writes': False},
                  'review_required'))
        for answer, classification in cases:
            with self.subTest(status=answer['status']):
                sim = Sim()
                sim.outcome[uid(1)] = answer
                result = go(sim)
                self.assertEqual([e['classification'] for e in result['published']], [classification, 'published'])
                self.assertEqual(c.exit_code_for(result), 0)

    def test_a_non_writing_status_with_write_flags_or_without_reason_is_indeterminate(self):
        for answer in ({'status': 'disabled', 'agenda_writes': True, 'journal_writes': False},
                       {'status': 'review_required', 'agenda_writes': False, 'journal_writes': False},
                       {'status': 'review_required', 'reason': ' ', 'agenda_writes': False, 'journal_writes': False},
                       {'status': 'already_published', 'agenda_writes': False, 'journal_writes': False, 'reason': 'x'},
                       {'status': 'duplicate_requires_review', 'agenda_writes': False, 'journal_writes': False}):
            sim = Sim()
            sim.outcome[uid(1)] = answer
            result = go(sim)
            self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted'])

    def test_an_exception_after_the_send_is_indeterminate_and_halts_the_rest(self):
        sim, trace = Sim(), c.new_trace()
        sim.exec_error[uid(1)] = TimeoutError('Bearer abc.def delai')
        result = go(sim, trace=trace)
        self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted'])
        self.assertNotIn('abc.def', json.dumps(result))
        self.assertEqual((c.state_of(trace), sim.log.count('publish:' + uid(2))), ('publication_state_unknown', 0))

    def test_a_request_not_built_is_failed_but_the_next_one_is_still_published(self):
        sim = Sim()
        sim.build_error[uid(1)] = RuntimeError('construction')
        result = go(sim)
        self.assertEqual([e['classification'] for e in result['published']], ['failed', 'published'])
        self.assertEqual(c.exit_code_for(result), 1)


class CheckpointTests(unittest.TestCase):
    def test_a_checkpoint_failure_for_the_record_sends_nothing(self):
        sim, trace = Sim(), c.new_trace()
        with self.assertRaises(c.CheckpointError):
            go(sim, trace=trace, checkpoint=lambda step, proposal_id: 'OSError')
        self.assertEqual((sim.log, c.state_of(trace)), ([], 'no_write_possible'))

    def test_a_checkpoint_failure_for_a_publication_sends_no_publication(self):
        sim, trace = Sim(), c.new_trace()
        with self.assertRaises(c.CheckpointError):
            go(sim, trace=trace, checkpoint=lambda step, proposal_id: 'OSError' if step == 'publish' else None)
        self.assertEqual(sim.log, ['record', 'lookup'])
        entries = trace['partial_result']['published']
        self.assertEqual([(e['classification'], e['phase']) for e in entries], [('failed', 'not_launched'), ('not_attempted', 'not_attempted')])

    def test_the_state_is_prudent_when_each_checkpoint_is_saved(self):
        sim, trace, seen = Sim(), c.new_trace(), []
        go(sim, trace=trace, checkpoint=lambda step, proposal_id: seen.append((step, proposal_id, c.state_of(trace), list(sim.log))))
        self.assertEqual([item[:3] for item in seen], [('record', None, 'record_state_unknown'),
                                                       ('publish', uid(1), 'publication_state_unknown'),
                                                       ('publish', uid(2), 'publication_state_unknown')])


class MainTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.tmp = Path(self.directory.name)
        self.sim = Sim()
        self.input = self.tmp / 'report.json'
        self.input.write_text(json.dumps(make_report()), encoding='utf-8')
        self.output = self.tmp / 'out' / 'result.json'
        self.step_summary = self.tmp / 'step-summary.md'

    def call_main(self, flags=('--record', '--publish'), client_error=None, output=None):
        argv = ['pfl_card_create_run.py', '--report', str(self.input), '--output', str(output or self.output), *flags]
        factory = mock.Mock(side_effect=client_error) if client_error else mock.Mock(return_value=self.sim)
        out = io.StringIO()
        with contextlib.ExitStack() as stack, contextlib.redirect_stdout(out):
            stack.enter_context(mock.patch.object(sys, 'argv', argv))
            stack.enter_context(mock.patch.object(r, 'supabase_client', factory))
            stack.enter_context(mock.patch.dict(os.environ, {'GITHUB_STEP_SUMMARY': str(self.step_summary)}))
            code = r.main()
        return code, out.getvalue(), factory

    def written(self):
        return json.loads(self.output.read_text(encoding='utf-8'))

    def test_a_nominal_run_writes_a_complete_report_a_step_summary_and_exits_zero(self):
        code, out, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['exit_code']), (0, 0))
        self.assertEqual(report['publication_progress'], {'prepared': 2, 'rpc_executions_started': 2, 'confirmed': 2})
        self.assertEqual(self.sim.log, ['record', 'lookup', 'publish:' + uid(1), 'publish:' + uid(2)])
        self.assertIn('Enregistrement des cartes PFL', self.step_summary.read_text(encoding='utf-8'))
        self.assertIn('rapport : cartes_candidates=2 bloquees=1 sans_candidat=1', out)
        self.assertNotIn('::error::', out)

    def test_without_the_record_flag_no_client_is_created(self):
        code, _, factory = self.call_main(flags=())
        self.assertEqual((code, self.sim.constructed), (0, []))
        factory.assert_not_called()

    def test_an_invalid_report_is_a_controlled_stop(self):
        self.input.write_text(json.dumps({'mode': 'pfl_card_create_report', 'status': 'stopped'}), encoding='utf-8')
        code, _, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['status'], report['state']), (1, 'stopped', 'no_write_possible'))

    def test_input_and_configuration_errors_are_classified_by_type(self):
        self.input.write_text('{pas du json', encoding='utf-8')
        code, _, _ = self.call_main()
        self.assertEqual((code, self.written()['error_kind']), (1, 'invalid_input'))
        self.input.unlink()
        code, _, _ = self.call_main()
        self.assertEqual((code, self.written()['error_kind']), (1, 'io'))
        self.input.write_text(json.dumps(make_report()), encoding='utf-8')
        code, _, _ = self.call_main(client_error=c.ConfigurationError('SUPABASE_URL requis'))
        self.assertEqual((code, self.written()['error_kind']), (1, 'configuration'))

    def test_a_summary_that_disagrees_with_the_entries_is_an_error_without_any_call(self):
        report = make_report()
        report['summary']['card_candidate'] = 5
        self.input.write_text(json.dumps(report), encoding='utf-8')
        code, _, _ = self.call_main()
        self.assertEqual((code, self.written()['error_kind'], self.sim.constructed), (1, 'report_shape_invalid', []))

    def test_an_invalid_record_response_is_an_error_without_publication(self):
        self.sim.record_data = lambda d: {**d, 'agenda_writes': True}
        code, _, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['error_kind'], self.sim.log), (1, 'record_contract_invalid', ['record']))

    def test_an_indeterminate_publication_fails_the_run_without_retrying(self):
        self.sim.exec_error[uid(1)] = TimeoutError('Bearer abc.def delai')
        code, out, _ = self.call_main()
        report = self.written()
        self.assertEqual((code, report['publication_summary']['indeterminate'], report['publication_summary']['not_attempted']), (1, 1, 1))
        self.assertIn('::error::', out)
        self.assertNotIn('abc.def', json.dumps(report))
        self.assertEqual(self.sim.log.count('publish:' + uid(1)), 1)
        self.assertIn('not_attempted', out)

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

    def test_a_failure_is_announced_in_the_step_summary(self):
        self.call_main(client_error=c.ConfigurationError('x'))
        self.assertIn('configuration', self.step_summary.read_text(encoding='utf-8'))

    def test_an_unusable_output_directory_blocks_every_call(self):
        blocker = self.tmp / 'file'
        blocker.write_text('x', encoding='utf-8')
        code, out, factory = self.call_main(output=blocker / 'sub' / 'result.json')
        self.assertEqual(code, 1)
        self.assertIn('output_unavailable', out)
        factory.assert_not_called()


if __name__ == '__main__':
    unittest.main()

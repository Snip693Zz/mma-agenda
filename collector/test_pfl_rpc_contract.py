"""Tests hors ligne de pfl_rpc_contract : validation des reponses, relecture des propositions, publication, rapport.

Simulations Python uniquement : aucun reseau, aucun client Supabase reel, aucun PostgreSQL, aucun secret. Ces tests ne
prouvent ni le comportement de la base de production ni celui de GitHub Actions.
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pfl_rpc_contract as c

RUN = 'abcdef01-2345-4789-abcd-ef0123456789'
A = '0000000a-0000-4000-8000-00000000000a'
B = '0000000b-0000-4000-8000-00000000000b'
C = '0000000c-0000-4000-8000-00000000000c'
SHA = 'f' * 64
UNSET = object()
NON_CANONICAL = ('', ' ', 'run-1', 'abc', RUN.upper(), RUN.replace('-', ''), '{' + RUN + '}', 'urn:uuid:' + RUN, RUN + '\n',
                 ' ' + RUN, RUN[:-1], RUN + '0', RUN.replace('1', 'g', 1), RUN.replace('1', '\u0661', 1))


def first_insert(ids, skipped=0, **changes):
    value = {'run_id': RUN, 'already_recorded': False, 'proposals_recorded': len(ids), 'proposals_skipped': skipped,
             'proposal_ids': list(ids), 'report_sha256': SHA, 'agenda_writes': False}
    for key, new in changes.items():
        if new is UNSET:
            value.pop(key, None)
        else:
            value[key] = new
    return value


def replay(ids, **changes):
    value = {'run_id': RUN, 'already_recorded': True, 'proposals_recorded': 0, 'proposals_skipped': 0,
             'proposal_ids': list(ids), 'agenda_writes': False}
    for key, new in changes.items():
        if new is UNSET:
            value.pop(key, None)
        else:
            value[key] = new
    return value


def problems_of(recorded, total=2):
    try:
        c.check_record_response(recorded, total)
    except c.RecordContractError as error:
        return error.problems
    return []


class ValidatorTests(unittest.TestCase):
    def test_uuid_is_canonical_lowercase_only(self):
        for value in (RUN, A, '00000000-0000-0000-0000-000000000000'):
            self.assertTrue(c.is_uuid(value))
        for value in NON_CANONICAL + (None, 0, True, [], {}, b'x'):
            with self.subTest(value=repr(value)):
                self.assertFalse(c.is_uuid(value))

    def test_counts_exclude_booleans_negatives_and_floats(self):
        for value in (0, 1, 12):
            self.assertTrue(c.is_count(value))
        for value in (True, False, -1, 1.0, '1', None, [], {}):
            with self.subTest(value=repr(value)):
                self.assertFalse(c.is_count(value))

    def test_text_must_be_a_non_blank_string(self):
        self.assertTrue(c.is_text('x'))
        for value in ('', '  ', None, 5, ['x']):
            self.assertFalse(c.is_text(value))

    def test_single_row_accepts_one_object_or_a_one_element_list_only(self):
        self.assertEqual(c.single_row({'a': 1}), ({'a': 1}, ''))
        self.assertEqual(c.single_row([{'a': 1}]), ({'a': 1}, ''))
        for data in ([], [{'a': 1}, {'a': 2}]):
            self.assertEqual(c.single_row(data), (None, 'response_cardinality_invalid'))
        for data in (None, 'x', 3, True, [1], [None], [[{'a': 1}]]):
            self.assertEqual(c.single_row(data), (None, 'response_not_an_object'))

    def test_errors_are_bounded_and_secret_like_values_removed(self):
        token = 'eyJhbGciOiJIUzI1NiJ9.' + 'a' * 40
        info = c.error_info(RuntimeError('boom Bearer abc.def ' + token + ' sb_secret_abcdefgh12345 ' + 'x' * 500))
        self.assertLessEqual(len(info['error']), 200)
        for secret in ('abc.def', token, 'sb_secret_abcdefgh12345'):
            self.assertNotIn(secret, info['error'])
        self.assertNotIn('eyJ', c.bounded({'k': token}))
        self.assertLessEqual(len(c.bounded('y' * 9000)), 4020)

    def test_failures_are_classified_by_type_never_by_message(self):
        self.assertEqual(c.classify_failure(c.ConfigurationError('x')), 'configuration')
        self.assertEqual(c.classify_failure(c.ReportShapeError('x')), 'report_shape_invalid')
        self.assertEqual(c.classify_failure(json.JSONDecodeError('x', '', 0)), 'invalid_input')
        self.assertEqual(c.classify_failure(FileNotFoundError('x')), 'io')
        self.assertEqual(c.classify_failure(RuntimeError('SUPABASE_URL requis')), 'unexpected')


class RecordResponseTests(unittest.TestCase):
    def test_first_insertion_and_replay_are_accepted(self):
        self.assertEqual(c.check_record_response(first_insert([A, B]), 2), [A, B])
        self.assertEqual(c.check_record_response(first_insert([A], skipped=1), 2), [A])
        self.assertEqual(c.check_record_response(first_insert([], skipped=2), 2), [])
        self.assertEqual(c.check_record_response(replay([]), 2), [])
        self.assertEqual(c.check_record_response(replay([A, B]), 2), [A, B])

    def test_the_total_must_be_a_positive_integer(self):
        for total in (0, -1, True, None, '2', 1.5):
            with self.assertRaises(ValueError):
                c.check_record_response(first_insert([A]), total)

    def test_a_response_must_be_an_object(self):
        for bad in (None, [], 'abc', 0, True, [first_insert([A, B])]):
            self.assertEqual(problems_of(bad), ['response_not_an_object'])

    def test_every_field_is_strict(self):
        for value in (UNSET, None, 1, 'false'):
            self.assertIn('already_recorded_invalid', problems_of(first_insert([A, B], already_recorded=value)))
        for key in ('proposals_recorded', 'proposals_skipped'):
            for value in (UNSET, None, '1', 1.0, -1, True, False, [], {}):
                with self.subTest(key=key, value=repr(value)):
                    self.assertIn(key + '_invalid', problems_of(first_insert([A, B], **{key: value})))
        for value in (UNSET, None, True, 0, 'false'):
            self.assertIn('agenda_writes_not_false', problems_of(first_insert([A, B], agenda_writes=value)))
        for value in (UNSET, None, 1) + NON_CANONICAL:
            self.assertEqual(problems_of(first_insert([A, B], run_id=value)), ['run_id_invalid'])
        for value in (UNSET, None, 'abc', {A: 1}, (A, B), [1, 2], [None], [A, [B]], [A, A]):
            self.assertIn('proposal_ids_invalid', problems_of(first_insert([A, B], proposal_ids=value)))
        for bad in NON_CANONICAL:
            self.assertEqual(problems_of(first_insert([A, B], proposal_ids=[A, bad])), ['proposal_ids_invalid'])
        for extra in ({'error': 'x'}, {'data': []}, {'status': 'ok'}):
            self.assertEqual(problems_of({**first_insert([A, B]), **extra}), ['response_envelope_ambiguous'])

    def test_the_report_hash_is_required_on_first_insertion_and_must_be_a_sha256(self):
        self.assertEqual(problems_of(first_insert([A, B], report_sha256=UNSET)), ['report_sha256_missing'])
        for value in (None, 5, '', 'F' * 64, 'f' * 63, 'g' * 64):
            self.assertEqual(problems_of(first_insert([A, B], report_sha256=value)), ['report_sha256_invalid'])
        self.assertEqual(problems_of({**replay([A]), 'report_sha256': SHA}), [])

    def test_first_insertion_counters_must_match_the_ids_and_the_total(self):
        self.assertEqual(problems_of(first_insert([A, B], proposals_recorded=1)),
                         ['recorded_differs_from_ids', 'counters_differ_from_total'])
        self.assertEqual(problems_of(first_insert([A])), ['counters_differ_from_total'])
        self.assertEqual(problems_of(first_insert([A, B], skipped=1)), ['counters_differ_from_total'])

    def test_replay_counters_are_zero_and_ids_bounded_by_the_total(self):
        for changes in ({'proposals_recorded': 1}, {'proposals_skipped': 1}):
            self.assertEqual(problems_of(replay([A], **changes)), ['replay_counters_not_zero'])
        self.assertEqual(problems_of(replay([A, B, C])), ['replay_ids_exceed_total'])

    def test_all_problems_are_reported_together(self):
        problems = problems_of({'proposal_ids': 'abc', 'agenda_writes': True})
        for expected in ('already_recorded_invalid', 'proposal_ids_invalid', 'proposals_recorded_invalid',
                         'proposals_skipped_invalid', 'agenda_writes_not_false', 'run_id_invalid'):
            self.assertIn(expected, problems)


class Query:
    def __init__(self, action):
        self.action = action

    def execute(self):
        return type('Response', (), {'data': self.action()})()


class TableClient:
    """Simule client.table('proposals').select(...).in_('id', ids).execute() sans aucun reseau."""

    def __init__(self, rows=None, error=None, raw=UNSET):
        self.rows, self.error, self.raw, self.asked = rows or [], error, raw, []

    def table(self, name):
        self.asked.append(('table', name))
        return self

    def select(self, columns):
        self.asked.append(('select', columns))
        return self

    def in_(self, column, values):
        self.asked.append(('in', column, list(values)))
        self.values = list(values)
        return self

    def execute(self):
        if self.error:
            raise self.error
        data = self.rows if self.raw is UNSET else self.raw
        return type('Response', (), {'data': data})()


def row(proposal_id, event, **changes):
    value = {'id': proposal_id, 'ingest_run_id': RUN, 'kind': 'create_event', 'status': 'pending',
             'source_url': 'https://pflmma.com/event/' + event, 'event_id': event}
    value.update(changes)
    return value


EXPECTED = {'pfl-auto-1': {'source_url': 'https://pflmma.com/event/pfl-auto-1'},
            'pfl-auto-2': {'source_url': 'https://pflmma.com/event/pfl-auto-2'}}


class LookupTests(unittest.TestCase):
    def lookup(self, rows=None, ids=(A, B), **kwargs):
        client = TableClient(rows if rows is not None else [row(A, 'pfl-auto-1'), row(B, 'pfl-auto-2')], **kwargs)
        return c.lookup_proposals(client, ids, RUN, EXPECTED, 'create_event'), client

    def problems(self, **kwargs):
        with self.assertRaises(c.ProposalLookupError) as caught:
            self.lookup(**kwargs)
        return caught.exception.problems

    def test_the_mapping_is_built_from_explicit_identifiers_and_never_from_the_order(self):
        mapping, client = self.lookup(rows=[row(B, 'pfl-auto-2'), row(A, 'pfl-auto-1')])
        self.assertEqual(mapping, {A: 'pfl-auto-1', B: 'pfl-auto-2'})
        self.assertEqual(client.asked, [('table', 'proposals'), ('select', c.PROPOSAL_COLUMNS), ('in', 'id', [A, B])])
        mapping, _ = self.lookup(rows=[row(A, 'pfl-auto-2'), row(B, 'pfl-auto-1')])
        self.assertEqual(mapping, {A: 'pfl-auto-2', B: 'pfl-auto-1'})

    def test_every_discrepancy_blocks_the_publication(self):
        good = [row(A, 'pfl-auto-1'), row(B, 'pfl-auto-2')]
        cases = ((good[:1], 'lookup_ids_differ'), (good + [row(C, 'pfl-auto-1')], 'lookup_ids_differ'),
                 ([row(A, 'pfl-auto-1'), row(A, 'pfl-auto-2')], 'lookup_row_duplicated'),
                 ([row(A, 'pfl-auto-1', kind='card_update'), good[1]], 'lookup_kind_unexpected'),
                 ([row(A, 'pfl-auto-1', status='published'), good[1]], 'lookup_status_not_pending'),
                 ([row(A, 'pfl-auto-1', ingest_run_id=C), good[1]], 'lookup_run_differs'),
                 ([row(A, 'pfl-other'), good[1]], 'lookup_event_unexpected'),
                 ([row(A, 'pfl-auto-1', event_id=None), good[1]], 'lookup_event_unexpected'),
                 ([row(A, 'pfl-auto-1', source_url='https://pflmma.com/event/x'), good[1]], 'lookup_source_url_differs'),
                 ([row(A, 'pfl-auto-1'), row(B, 'pfl-auto-1')], 'lookup_event_duplicated'),
                 ([row('run-1', 'pfl-auto-1'), good[1]], 'lookup_row_invalid'), ([None, good[1]], 'lookup_row_invalid'))
        for rows, problem in cases:
            with self.subTest(problem=problem):
                self.assertIn(problem, self.problems(rows=rows))

    def test_a_failed_or_unreadable_lookup_blocks_the_publication(self):
        with self.assertRaises(c.ProposalLookupError) as caught:
            self.lookup(error=TimeoutError('Bearer abc.def delai'))
        self.assertEqual(caught.exception.problems, ['lookup_failed'])
        self.assertNotIn('abc.def', json.dumps(caught.exception.detail))
        for raw in (None, {}, 'x', 3):
            self.assertEqual(self.problems(raw=raw), ['lookup_response_not_a_list'])


class FakePublisher:
    def __init__(self, outcomes=None, build_error=None, exec_error=None):
        self.outcomes, self.build_error, self.exec_error = outcomes or {}, build_error or {}, exec_error or {}
        self.built, self.executed = [], []

    def rpc(self, name, params):
        proposal_id = params['p_proposal_id']
        self.built.append((name, proposal_id))
        if proposal_id in self.build_error:
            raise self.build_error[proposal_id]

        def action():
            self.executed.append(proposal_id)
            if proposal_id in self.exec_error:
                raise self.exec_error[proposal_id]
            return self.outcomes.get(proposal_id, {'status': 'published'})
        return Query(action)


def simple_inspect(row_, proposal_id):
    status = row_.get('status')
    if status == 'published':
        return 'published', ''
    if status == 'disabled':
        return 'disabled', ''
    return 'indeterminate', 'unknown_status'


def new_result():
    return {'published': [], 'publication_summary': c.summarize_publication([])}


class PublishAllTests(unittest.TestCase):
    def go(self, client, ids=(A, B, C), checkpoint=None):
        result, trace = new_result(), c.new_trace()
        trace['partial_result'] = result
        error = None
        try:
            c.publish_all(client, 'f', ids, simple_inspect, result, trace, checkpoint)
        except c.CheckpointError as caught:
            error = caught
        return result, trace, error

    def test_every_proposal_is_published_once_in_order(self):
        client = FakePublisher()
        result, trace, _ = self.go(client)
        self.assertEqual(client.executed, [A, B, C])
        self.assertEqual([e['phase'] for e in result['published']], ['confirmed'] * 3)
        self.assertEqual(trace['publication_rpc_executions_started'], 3)
        self.assertEqual(c.exit_code_for(result), 0)

    def test_an_indeterminate_answer_stops_every_later_publication(self):
        client = FakePublisher(outcomes={A: {'status': 'weird'}})
        result, trace, _ = self.go(client)
        self.assertEqual(client.executed, [A])
        self.assertEqual([e['classification'] for e in result['published']], ['indeterminate', 'not_attempted', 'not_attempted'])
        self.assertEqual(c.exit_code_for(result), 1)

    def test_an_exception_after_the_send_is_indeterminate_and_stops_the_rest(self):
        client = FakePublisher(exec_error={B: TimeoutError('Bearer abc.def')})
        result, trace, _ = self.go(client)
        self.assertEqual(client.executed, [A, B])
        self.assertEqual([e['classification'] for e in result['published']], ['published', 'indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][1]['failure_kind'], 'exception_after_launch')
        self.assertNotIn('abc.def', json.dumps(result))
        self.assertEqual(c.state_of(trace), 'publication_state_unknown')

    def test_an_unreadable_response_is_indeterminate(self):
        for bad in (None, [], [{'status': 'published'}, {'status': 'published'}], 'x'):
            with self.subTest(bad=repr(bad)):
                client = FakePublisher(outcomes={A: bad})
                result, _, _ = self.go(client)
                self.assertEqual([e['classification'] for e in result['published']],
                                 ['indeterminate', 'not_attempted', 'not_attempted'])
                self.assertEqual(client.executed, [A])

    def test_a_request_that_cannot_be_built_is_a_definite_failure_and_does_not_stop_the_next(self):
        client = FakePublisher(build_error={A: RuntimeError('construction impossible')})
        result, trace, _ = self.go(client)
        self.assertEqual(client.executed, [B, C])
        self.assertEqual([e['classification'] for e in result['published']], ['failed', 'published', 'published'])
        self.assertEqual(c.exit_code_for(result), 1)
        self.assertEqual(trace['publication_rpc_executions_started'], 2)

    def test_explicit_refusals_do_not_stop_the_next_nor_fail_the_run(self):
        client = FakePublisher(outcomes={A: {'status': 'disabled'}})
        result, _, _ = self.go(client)
        self.assertEqual([e['classification'] for e in result['published']], ['disabled', 'published', 'published'])
        self.assertEqual(c.exit_code_for(result), 0)

    def test_a_checkpoint_that_cannot_be_saved_sends_nothing_and_marks_the_rest_not_attempted(self):
        client = FakePublisher()
        result, trace, error = self.go(client, checkpoint=lambda step, proposal_id: 'OSError' if proposal_id == B else None)
        self.assertIsInstance(error, c.CheckpointError)
        self.assertEqual((error.step, error.proposal_id, error.problem), ('publish', B, 'OSError'))
        self.assertEqual(client.executed, [A])
        self.assertEqual([(e['classification'], e['phase']) for e in result['published']],
                         [('published', 'confirmed'), ('failed', 'not_launched'), ('not_attempted', 'not_attempted')])
        self.assertEqual(trace['checkpoint_failure'], {'step': 'publish', 'proposal_id': B, 'error_type': 'OSError'})
        self.assertIsNone(trace['launch_intent'])

    def test_the_checkpoint_precedes_every_send_and_the_state_is_already_prudent(self):
        client, seen = FakePublisher(), []
        trace, result = c.new_trace(), new_result()

        def checkpoint(step, proposal_id):
            seen.append((step, proposal_id, c.state_of(trace), list(client.executed)))

        c.publish_all(client, 'f', [A, B], simple_inspect, result, trace, checkpoint)
        self.assertEqual(seen, [('publish', A, 'publication_state_unknown', []),
                                ('publish', B, 'publication_state_unknown', [A])])

    def test_an_interruption_during_a_send_leaves_the_state_unknown(self):
        client, trace, result = FakePublisher(exec_error={A: KeyboardInterrupt()}), c.new_trace(), new_result()
        with self.assertRaises(KeyboardInterrupt):
            c.publish_all(client, 'f', [A, B], simple_inspect, result, trace, None)
        self.assertEqual(client.executed, [A])
        self.assertEqual(c.state_of(trace), 'publication_state_unknown')

    def test_the_summary_and_exit_code_distinguish_every_outcome(self):
        entries = [{'classification': name} for name in ('published', 'already_done', 'review_required', 'disabled')]
        self.assertEqual(c.exit_code_for({'publication_summary': c.summarize_publication(entries)}), 0)
        for name in ('failed', 'indeterminate', 'not_attempted'):
            summary = c.summarize_publication(entries + [{'classification': name}])
            self.assertEqual((summary[name], c.exit_code_for({'publication_summary': summary})), (1, 1))
        self.assertEqual(c.summarize_publication([{}, {'classification': 'unknown'}])['indeterminate'], 2)


class TraceTests(unittest.TestCase):
    def test_state_names_follow_the_counters_and_the_pending_intent(self):
        trace = c.new_trace()
        self.assertEqual(c.state_of(trace), 'no_write_possible')
        trace['launch_intent'] = {'step': 'record', 'proposal_id': None}
        self.assertEqual(c.state_of(trace), 'record_state_unknown')
        trace['launch_intent'] = {'step': 'publish', 'proposal_id': A}
        self.assertEqual(c.state_of(trace), 'publication_state_unknown')
        trace['launch_intent'] = None
        trace['record_rpc_called'] = True
        self.assertEqual(c.state_of(trace), 'record_state_unknown')
        trace['record_response_received'] = True
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')
        trace['publication_rpc_executions_started'] = 1
        self.assertEqual(c.state_of(trace), 'publication_state_unknown')
        self.assertIn('retry_guidance', c.trace_view(trace))

    def test_arm_launch_without_checkpoint_only_records_the_intent(self):
        trace = c.new_trace()
        c.arm_launch(trace, None, 'record', None)
        self.assertEqual(trace['launch_intent'], {'step': 'record', 'proposal_id': None})
        c.arm_launch(None, None, 'record', None)

    def test_a_failed_checkpoint_removes_the_intent_and_is_traced(self):
        trace = c.new_trace()
        with self.assertRaises(c.CheckpointError):
            c.arm_launch(trace, lambda step, proposal_id: 'OSError', 'record', None)
        self.assertEqual((trace['launch_intent'], trace['record_rpc_called'], c.state_of(trace)), (None, False, 'no_write_possible'))
        self.assertEqual(trace['checkpoint_failure'], {'step': 'record', 'proposal_id': None, 'error_type': 'OSError'})


class GuardedMainTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name) / 'out' / 'result.json'
        self.trace = c.new_trace()

    def written(self):
        return json.loads(self.output.read_text(encoding='utf-8'))

    def call(self, work, **kwargs):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = c.guarded_main('mode_test', self.output, self.trace, work, **kwargs)
        return code, out.getvalue()

    def clean_result(self):
        return {'mode': 'mode_test', 'published': [], 'publication_summary': c.summarize_publication([])}

    def test_a_clean_run_writes_a_complete_report_and_exits_zero(self):
        shown = []
        code, out = self.call(lambda checkpoint: self.clean_result(), finish=shown.append)
        report = self.written()
        self.assertEqual((code, report['exit_code'], report['state'], report['writes_possible']), (0, 0, 'no_write_possible', False))
        self.assertEqual(len(shown), 1)
        self.assertNotIn('::error::', out)
        self.assertFalse(list(self.output.parent.glob('*.tmp')))

    def test_the_report_exists_before_the_work_starts(self):
        seen = []
        self.call(lambda checkpoint: seen.append(self.written()) or self.clean_result())
        self.assertEqual(seen, [{'mode': 'mode_test', 'status': 'started', 'state': 'no_write_possible'}])

    def test_a_controlled_stop_stays_a_stop_with_no_write_possible(self):
        class Stop(Exception):
            pass

        def work(checkpoint):
            raise Stop('collecte insuffisante')
        code, _ = self.call(work, stop_types=(Stop,))
        report = self.written()
        self.assertEqual((code, report['status'], report['state'], report['writes_possible']), (1, 'stopped', 'no_write_possible', False))

    def test_errors_are_classified_by_type(self):
        cases = ((c.ConfigurationError('x'), 'configuration'), (c.ReportShapeError('x'), 'report_shape_invalid'),
                 (json.JSONDecodeError('x', '', 0), 'invalid_input'), (ConnectionError('reseau'), 'io'),
                 (RuntimeError('Collecte insuffisante'), 'unexpected'), (KeyError('x'), 'unexpected'))
        for error, kind in cases:
            with self.subTest(error=repr(error)):
                def work(checkpoint, error=error):
                    raise error
                code, _ = self.call(work)
                self.assertEqual((code, self.written()['status'], self.written()['error_kind']), (1, 'error', kind))

    def test_a_record_contract_error_is_an_error_with_a_bounded_response(self):
        def work(checkpoint):
            self.trace['record_rpc_called'] = True
            self.trace['record_response_received'] = True
            raise c.RecordContractError(['agenda_writes_not_false'], {'run_id': RUN, 'agenda_writes': True})
        code, _ = self.call(work)
        report = self.written()
        self.assertEqual((code, report['error_kind'], report['problems'], report['run_id']),
                         (1, 'record_contract_invalid', ['agenda_writes_not_false'], RUN))
        self.assertEqual((report['state'], report['writes_possible']), ('record_answered_no_publication_launched', True))

    def test_a_lookup_error_is_an_error_and_no_publication_is_recorded(self):
        def work(checkpoint):
            self.trace['record_rpc_called'] = True
            self.trace['record_response_received'] = True
            raise c.ProposalLookupError(['lookup_run_differs'])
        code, _ = self.call(work)
        report = self.written()
        self.assertEqual((code, report['error_kind'], report['problems']), (1, 'proposal_lookup_invalid', ['lookup_run_differs']))
        self.assertEqual(report['publication_rpc_executions_started'], 0)

    def test_a_checkpoint_failure_is_reported_and_nothing_was_launched(self):
        def work(checkpoint):
            c.arm_launch(self.trace, lambda step, proposal_id: 'OSError', 'record', None)
        code, _ = self.call(work)
        report = self.written()
        self.assertEqual((code, report['error_kind'], report['rpc_launched'], report['state']),
                         (1, 'checkpoint_not_saved', False, 'no_write_possible'))

    def test_the_checkpoint_written_before_an_interruption_is_prudent(self):
        seen = []

        def work(checkpoint):
            c.arm_launch(self.trace, checkpoint, 'record', None)
            seen.append(self.written())
            self.trace['record_rpc_called'] = True
            raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):
            self.call(work)
        self.assertEqual((seen[0]['status'], seen[0]['state'], seen[0]['launch_pending']),
                         ('in_progress', 'record_state_unknown', {'step': 'record', 'proposal_id': None}))
        final = self.written()
        self.assertEqual((final['status'], final['state'], final['writes_possible']), ('interrupted', 'record_state_unknown', True))
        self.assertIn('retry_guidance', final)

    def test_an_unusable_output_directory_blocks_the_work(self):
        blocker = Path(self.directory.name) / 'file'
        blocker.write_text('x', encoding='utf-8')
        self.output = blocker / 'sub' / 'result.json'
        work = mock.Mock()
        code, out = self.call(work)
        self.assertEqual(code, 1)
        self.assertIn('output_unavailable', out)
        work.assert_not_called()

    def test_a_report_that_cannot_be_started_blocks_the_work(self):
        work = mock.Mock()
        with mock.patch.object(c, 'write_report', return_value='PermissionError'):
            code, out = self.call(work)
        self.assertEqual(code, 1)
        self.assertIn('aucune ecriture tentee', out)
        work.assert_not_called()

    def test_a_final_report_that_cannot_be_written_fails_the_run_visibly(self):
        real = c.write_report

        def failing_last(target, payload):
            return 'OSError' if 'publication_summary' in payload else real(target, payload)
        with mock.patch.object(c, 'write_report', failing_last):
            code, out = self.call(lambda checkpoint: self.clean_result())
        self.assertEqual(code, 1)
        self.assertIn('report_not_written', out)

    def test_an_indeterminate_publication_fails_the_run_and_gives_guidance(self):
        def work(checkpoint):
            result = self.clean_result()
            result['published'] = [{'proposal_id': A, 'phase': 'indeterminate', 'classification': 'indeterminate'}]
            result['publication_summary'] = c.summarize_publication(result['published'])
            self.trace['record_rpc_called'] = self.trace['record_response_received'] = True
            self.trace['publication_rpc_executions_started'] = 1
            return result
        code, out = self.call(work)
        self.assertEqual((code, self.written()['exit_code'], self.written()['state']), (1, 1, 'publication_state_unknown'))
        self.assertIn('::error::', out)

    def test_an_explicit_refusal_is_a_warning_and_not_a_failure(self):
        def work(checkpoint):
            result = self.clean_result()
            result['published'] = [{'proposal_id': A, 'phase': 'answered', 'classification': 'disabled'}]
            result['publication_summary'] = c.summarize_publication(result['published'])
            return result
        code, out = self.call(work)
        self.assertEqual(code, 0)
        self.assertIn('::warning::', out)
        self.assertNotIn('::error::', out)

    def test_announce_receives_the_failure_line(self):
        lines = []

        def work(checkpoint):
            raise c.ConfigurationError('x')
        self.call(work, announce=lines.extend)
        self.assertEqual(len(lines), 1)
        self.assertIn('configuration', lines[0])


if __name__ == '__main__':
    unittest.main()

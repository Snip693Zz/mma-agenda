"""Etats d'ecriture des rapports PFL (state_of) : confirme, echec explicite, resultat reellement indetermine.

Hors ligne : aucun reseau, aucun client Supabase reel, aucun PostgreSQL, aucun secret. Ces tests verifient que l'etat et la
consigne de reprise (retry_guidance) correspondent aux resultats obtenus ; ils ne prouvent ni le comportement de la base
de production ni celui de GitHub Actions.
"""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import pfl_rpc_contract as c

A = '0000000a-0000-4000-8000-00000000000a'
B = '0000000b-0000-4000-8000-00000000000b'
C = '0000000c-0000-4000-8000-00000000000c'
UNKNOWN, RESOLVED, INCOMPLETE = 'publication_state_unknown', 'publication_resolved', 'publication_resolved_incomplete'
ANSWERED = {'already_published': 'already_done', 'review_required': 'review_required', 'disabled': 'disabled'}


class Query:
    def __init__(self, action):
        self.action = action

    def execute(self):
        return type('Response', (), {'data': self.action()})()


class Publisher:
    def __init__(self, outcomes=None, exec_error=None, build_error=None):
        self.outcomes, self.exec_error, self.build_error = outcomes or {}, exec_error or {}, build_error or {}
        self.executed, self.on_execute = [], None

    def rpc(self, name, params):
        proposal_id = params['p_proposal_id']
        if proposal_id in self.build_error:
            raise self.build_error[proposal_id]

        def action():
            self.executed.append(proposal_id)
            if self.on_execute:
                self.on_execute(proposal_id)
            if proposal_id in self.exec_error:
                raise self.exec_error[proposal_id]
            return self.outcomes.get(proposal_id, {'status': 'published'})
        return Query(action)


def inspect(row, proposal_id):
    status = row.get('status') if isinstance(row, dict) else None
    if status == 'published':
        return 'published', ''
    if status in ANSWERED:
        return ANSWERED[status], ''
    return 'indeterminate', 'unknown_status'


def new_result():
    return {'mode': 'mode_test', 'published': [], 'publication_summary': c.summarize_publication([])}


def prepared_trace(result, ids):
    trace = c.new_trace()
    trace['partial_result'] = result
    trace['record_rpc_called'] = trace['record_response_received'] = True
    trace['publication_prepared'] = len(ids)
    return trace


def publish(client, ids=(A, B, C), checkpoint=None):
    result = new_result()
    trace = prepared_trace(result, ids)
    error = None
    try:
        c.publish_all(client, 'f', ids, inspect, result, trace, checkpoint)
    except c.CheckpointError as caught:
        error = caught
    except KeyboardInterrupt as caught:
        error = caught
    return result, trace, error


class ConfirmedAndAnsweredTests(unittest.TestCase):
    def test_every_publication_confirmed_is_resolved_without_retry_guidance(self):
        client = Publisher()
        result, trace, _ = publish(client)
        view = c.trace_view(trace)
        self.assertEqual(client.executed, [A, B, C])
        self.assertEqual((view['state'], view['writes_possible'], view['publication_attempted']), (RESOLVED, True, True))
        self.assertNotIn('retry_guidance', view)
        self.assertEqual((result['publication_summary']['published'], c.exit_code_for(result)), (3, 0))

    def test_an_already_published_proposal_is_resolved(self):
        client = Publisher(outcomes={A: {'status': 'already_published'}})
        result, trace, _ = publish(client, ids=(A,))
        self.assertEqual((c.state_of(trace), result['published'][0]['classification']), (RESOLVED, 'already_done'))
        self.assertNotIn('retry_guidance', c.trace_view(trace))
        self.assertEqual(c.exit_code_for(result), 0)

    def test_explicit_refusals_are_resolved_and_do_not_fail_the_run(self):
        for status in ('disabled', 'review_required'):
            with self.subTest(status=status):
                client = Publisher(outcomes={A: {'status': status}, B: {'status': status}})
                result, trace, _ = publish(client, ids=(A, B))
                self.assertEqual(c.state_of(trace), RESOLVED)
                self.assertNotIn('retry_guidance', c.trace_view(trace))
                self.assertEqual(c.exit_code_for(result), 0)


class UncertainResultsStayUnknownTests(unittest.TestCase):
    def assert_unknown(self, trace, result, exit_code=1):
        view = c.trace_view(trace)
        self.assertEqual(view['state'], UNKNOWN)
        self.assertEqual(view['retry_guidance'], c.RETRY_GUIDANCE)
        self.assertEqual(c.exit_code_for(result), exit_code)

    def test_an_invalid_response_is_never_a_success(self):
        for bad in ({'status': 'weird'}, {}, None, [], [{'status': 'published'}, {'status': 'published'}], 'published'):
            with self.subTest(bad=repr(bad)):
                client = Publisher(outcomes={A: bad})
                result, trace, _ = publish(client)
                self.assertEqual(client.executed, [A])
                self.assertEqual([e['classification'] for e in result['published']],
                                 ['indeterminate', 'not_attempted', 'not_attempted'])
                self.assert_unknown(trace, result)

    def test_an_exception_after_the_send_is_unknown_even_after_earlier_confirmations(self):
        client = Publisher(exec_error={B: TimeoutError('Bearer abc.def delai')})
        result, trace, _ = publish(client)
        self.assertEqual([e['classification'] for e in result['published']], ['published', 'indeterminate', 'not_attempted'])
        self.assert_unknown(trace, result)
        self.assertNotIn('abc.def', json.dumps(c.trace_view(trace)))

    def test_an_interruption_during_a_call_leaves_the_state_unknown(self):
        client = Publisher(exec_error={B: KeyboardInterrupt()})
        result, trace, error = publish(client)
        self.assertIsInstance(error, KeyboardInterrupt)
        self.assertEqual(client.executed, [A, B])
        self.assertEqual(len(result['published']), 1)
        self.assert_unknown(trace, result, exit_code=0)

    def test_a_launched_call_without_a_matching_entry_is_unknown(self):
        trace = c.new_trace()
        trace.update(record_rpc_called=True, record_response_received=True, publication_prepared=2,
                     publication_rpc_executions_started=2)
        trace['partial_result'] = {'published': [{'proposal_id': A, 'phase': 'confirmed', 'classification': 'published'}]}
        self.assertEqual(c.state_of(trace), UNKNOWN)
        trace['partial_result'] = None
        self.assertEqual(c.state_of(trace), UNKNOWN)
        self.assertIn('retry_guidance', c.trace_view(dict(trace, partial_result={'published': []})))

    def test_inconsistent_entries_never_resolve_the_state(self):
        base = {'proposal_id': A, 'phase': 'confirmed', 'classification': 'published'}
        for label, entry in (('confirmed_but_failed', {**base, 'classification': 'failed'}),
                             ('answered_but_published', {**base, 'phase': 'answered'}),
                             ('unknown_phase', {**base, 'phase': 'done'}), ('missing_phase', {'classification': 'published'}),
                             ('not_an_object', 'confirmed'),
                             ('indeterminate_phase', {**base, 'phase': 'indeterminate', 'classification': 'indeterminate'})):
            with self.subTest(label=label):
                trace = c.new_trace()
                trace.update(record_rpc_called=True, record_response_received=True, publication_prepared=1,
                             publication_rpc_executions_started=1)
                trace['partial_result'] = {'published': [entry]}
                self.assertEqual(c.state_of(trace), UNKNOWN)

    def test_the_state_stays_prudent_at_every_checkpoint_even_after_confirmations(self):
        client, seen = Publisher(), []
        result = new_result()
        trace = prepared_trace(result, (A, B))
        c.publish_all(client, 'f', (A, B), inspect, result, trace,
                      lambda step, proposal_id: seen.append((proposal_id, c.state_of(trace), list(client.executed))))
        self.assertEqual(seen, [(A, UNKNOWN, []), (B, UNKNOWN, [A])])
        self.assertEqual(c.state_of(trace), RESOLVED)


class IncompleteButResolvedTests(unittest.TestCase):
    def test_a_checkpoint_failure_after_a_confirmation_is_resolved_incomplete(self):
        client = Publisher()
        result, trace, error = publish(client, checkpoint=lambda step, proposal_id: 'OSError' if proposal_id == B else None)
        view = c.trace_view(trace)
        self.assertIsInstance(error, c.CheckpointError)
        self.assertEqual(client.executed, [A])
        self.assertEqual([(e['classification'], e['phase']) for e in result['published']],
                         [('published', 'confirmed'), ('failed', 'not_launched'), ('not_attempted', 'not_attempted')])
        self.assertEqual(view['state'], INCOMPLETE)
        self.assertNotIn('retry_guidance', view)
        self.assertEqual(c.exit_code_for(result), 1)

    def test_a_checkpoint_failure_before_any_publication_keeps_the_record_state(self):
        client = Publisher()
        result, trace, _ = publish(client, checkpoint=lambda step, proposal_id: 'OSError')
        self.assertEqual(client.executed, [])
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')
        self.assertNotIn('retry_guidance', c.trace_view(trace))
        self.assertEqual(c.exit_code_for(result), 1)

    def test_a_request_that_cannot_be_built_leaves_the_run_incomplete_not_uncertain(self):
        client = Publisher(build_error={A: RuntimeError('construction')})
        result, trace, _ = publish(client, ids=(A, B))
        self.assertEqual([e['classification'] for e in result['published']], ['failed', 'published'])
        self.assertEqual(c.state_of(trace), INCOMPLETE)
        self.assertNotIn('retry_guidance', c.trace_view(trace))
        self.assertEqual(c.exit_code_for(result), 1)

    def test_prepared_proposals_never_processed_make_the_run_incomplete(self):
        result = new_result()
        trace = prepared_trace(result, (A, B, C))
        result['published'].append({'proposal_id': A, 'phase': 'confirmed', 'classification': 'published'})
        trace['publication_rpc_executions_started'] = 1
        self.assertEqual(c.state_of(trace), INCOMPLETE)
        result['published'].append({'proposal_id': B, 'phase': 'answered', 'classification': 'disabled'})
        trace['publication_rpc_executions_started'] = 2
        self.assertEqual(c.state_of(trace), INCOMPLETE)
        result['published'].append({'proposal_id': C, 'phase': 'confirmed', 'classification': 'published'})
        trace['publication_rpc_executions_started'] = 3
        self.assertEqual(c.state_of(trace), RESOLVED)

    def test_an_indeterminate_result_after_a_not_built_request_is_still_unknown(self):
        client = Publisher(build_error={A: RuntimeError('construction')}, outcomes={B: {'status': 'weird'}})
        result, trace, _ = publish(client)
        self.assertEqual([e['classification'] for e in result['published']], ['failed', 'indeterminate', 'not_attempted'])
        self.assertEqual(c.state_of(trace), UNKNOWN)
        self.assertIn('retry_guidance', c.trace_view(trace))


class NoPublicationTests(unittest.TestCase):
    def test_states_without_any_publication_are_unchanged(self):
        trace = c.new_trace()
        self.assertEqual(c.state_of(trace), 'no_write_possible')
        trace['record_rpc_called'] = True
        self.assertEqual(c.state_of(trace), 'record_state_unknown')
        trace['record_response_received'] = True
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')
        trace['launch_intent'] = {'step': 'record', 'proposal_id': None}
        self.assertEqual(c.state_of(trace), 'record_state_unknown')
        trace['launch_intent'] = {'step': 'publish', 'proposal_id': A}
        self.assertEqual(c.state_of(trace), UNKNOWN)

    def test_retry_guidance_is_reserved_for_uncertain_states(self):
        for state_trace, guidance in (({}, False), ({'record_rpc_called': True}, True),
                                      ({'record_rpc_called': True, 'record_response_received': True}, False)):
            trace = {**c.new_trace(), **state_trace}
            self.assertEqual('retry_guidance' in c.trace_view(trace), guidance, state_trace)


class ReportOnDiskTests(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.output = Path(self.directory.name) / 'out' / 'result.json'

    def run_main(self, client, checkpoint_fails_for=None, ids=(A, B)):
        trace = c.new_trace()
        trace['record_rpc_called'] = trace['record_response_received'] = True
        trace['publication_prepared'] = len(ids)

        def work(checkpoint):
            result = new_result()
            trace['partial_result'] = result

            def guarded(step, proposal_id):
                return 'OSError' if proposal_id == checkpoint_fails_for else checkpoint(step, proposal_id)
            c.publish_all(client, 'f', ids, inspect, result, trace, guarded)
            return result
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = c.guarded_main('mode_test', self.output, trace, work)
        return code, json.loads(self.output.read_text(encoding='utf-8')), out.getvalue()

    def test_a_confirmed_run_writes_a_resolved_report_without_retry_guidance(self):
        code, report, out = self.run_main(Publisher())
        self.assertEqual((code, report['exit_code'], report['state']), (0, 0, RESOLVED))
        self.assertNotIn('retry_guidance', report)
        self.assertEqual(report['publication_progress'], {'prepared': 2, 'rpc_executions_started': 2, 'confirmed': 2})
        self.assertNotIn('::error::', out)

    def test_an_uncertain_run_writes_an_unknown_report_with_retry_guidance(self):
        code, report, out = self.run_main(Publisher(exec_error={A: TimeoutError('delai')}))
        self.assertEqual((code, report['state'], report['retry_guidance']), (1, UNKNOWN, c.RETRY_GUIDANCE))
        self.assertIn('::error::', out)

    def test_an_incomplete_run_writes_a_resolved_incomplete_report_and_still_fails(self):
        code, report, out = self.run_main(Publisher(), checkpoint_fails_for=B)
        self.assertEqual((code, report['status'], report['error_kind'], report['state']),
                         (1, 'error', 'checkpoint_not_saved', INCOMPLETE))
        self.assertNotIn('retry_guidance', report)
        self.assertEqual([e['classification'] for e in report['publication_entries']], ['published', 'failed'])

    def test_a_checkpoint_saved_before_a_call_is_prudent_on_disk(self):
        seen = []
        client = Publisher()
        client.on_execute = lambda proposal_id: seen.append(json.loads(self.output.read_text(encoding='utf-8')))
        self.run_main(client, ids=(A,))
        self.assertEqual((seen[0]['status'], seen[0]['state'], seen[0]['launch_pending']),
                         ('in_progress', UNKNOWN, {'step': 'publish', 'proposal_id': A}))
        self.assertIn('retry_guidance', seen[0])


if __name__ == '__main__':
    unittest.main()

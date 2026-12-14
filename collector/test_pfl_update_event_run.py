import datetime as dt
import unittest

import pfl_update_event_run as r

NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
EXISTING = [{'id': 'pfl-lyon', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'},
            {'id': 'pfl-card', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-card-only', 'official_card_url': '', 'event_date': '2027-01-16'}]


def uid(index):
    return '00000000-0000-4000-8000-%012d' % index


def cand(slug, date, source='jsonld'):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': 'existing', 'page_html': '',
            'metadata': {'title': slug, 'date': date, 'url': url, 'date_source': source}}


def discovery(extra=12, changes=(('pfl-lyon', '2026-12-20'), ('pfl-card-only', '2027-01-17'))):
    fillers = [cand('pfl-passe-%d' % i, '2026-01-%02d' % (i + 1)) for i in range(extra)]
    return {'candidates': fillers + [cand(slug, date) for slug, date in changes]}


class Result:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class FakeClient:
    """Reponses conformes au contrat SQL, calculees d'apres le rapport recu (les vrais modules de construction sont utilises)."""

    def __init__(self, fail_on=None):
        self.calls, self.fail_on, self.report = [], fail_on, None

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == 'record_update_event_report_v1':
            self.report = params['p_report']
            count = len(self.report['proposals'])
            return Result({'run_id': uid(900), 'already_recorded': False, 'proposals_recorded': count, 'proposals_skipped': 0,
                           'proposal_ids': [uid(i) for i in range(count)], 'report_sha256': 'a' * 64, 'agenda_writes': False})
        if params['p_proposal_id'] == self.fail_on:
            raise RuntimeError('boom')
        proposal = self.report['proposals'][int(params['p_proposal_id'][-12:])]
        update = proposal['updates'][0]
        return Result({'status': 'published', 'proposal_id': params['p_proposal_id'], 'event_id': proposal['event_id'],
                       'applied_updates': [{'field': 'event_date', 'from': proposal['expected_current']['event_date'],
                                            'to': update['proposed_value']}],
                       'agenda_writes': True, 'journal_writes': True})

    def names(self):
        return [name for name, _ in self.calls]


class UpdateEventRunTests(unittest.TestCase):
    def test_too_few_candidates_stops_before_any_write(self):
        client = FakeClient()
        with self.assertRaises(r.StopRun):
            r.run(client, discovery(extra=2), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.calls, [])

    def test_empty_candidates_or_unreadable_events_stop(self):
        for bad in ({}, {'candidates': []}, {'candidates': None}):
            with self.assertRaises(r.StopRun):
                r.run(FakeClient(), bad, EXISTING, record=True, publish=True, now=NOW)
        client = FakeClient()
        with self.assertRaises(r.StopRun):
            r.run(client, discovery(), [], record=True, publish=True, now=NOW)
        self.assertEqual(client.calls, [])

    def test_without_flags_nothing_is_written(self):
        client = FakeClient()
        report, result = r.run(client, discovery(), EXISTING, record=False, publish=True, now=NOW)
        self.assertEqual(client.calls, [])
        self.assertFalse(result['publish'])
        self.assertEqual([p['event_id'] for p in report['proposals']], ['pfl-card', 'pfl-lyon'])

    def test_record_only_does_not_publish(self):
        client = FakeClient()
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=False, now=NOW)
        self.assertEqual(client.names(), ['record_update_event_report_v1'])
        self.assertEqual(result['published'], [])
        self.assertEqual(result['recorded']['run_id'], uid(900))

    def test_record_and_publish_calls_each_proposal_once(self):
        client = FakeClient()
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.names(), ['record_update_event_report_v1', 'publish_update_event_v1', 'publish_update_event_v1'])
        self.assertEqual([p['proposal_id'] for p in result['published']], [uid(0), uid(1)])
        self.assertEqual([p['classification'] for p in result['published']], ['published', 'published'])
        self.assertEqual(r.exit_code_for(result), 0)

    def test_a_request_that_cannot_be_built_is_a_definite_failure_and_does_not_block_the_next(self):
        client = FakeClient(fail_on=uid(0))
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual([p['result']['status'] for p in result['published']], ['error', 'published'])
        self.assertEqual([p['classification'] for p in result['published']], ['failed', 'published'])
        self.assertEqual(r.exit_code_for(result), 1)

    def test_no_change_means_no_record_call(self):
        client = FakeClient()
        _, result = r.run(client, discovery(changes=()), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.calls, [])
        self.assertIsNone(result['recorded'])

    def test_recorded_report_is_a_non_publishing_update_report(self):
        client = FakeClient()
        r.run(client, discovery(), EXISTING, record=True, publish=False, now=NOW)
        sent = client.calls[0][1]['p_report']
        self.assertEqual(sent['mode'], 'update_event_proposal_report')
        self.assertIs(sent['database_writes'], False)
        self.assertIs(sent['automatic_publication'], False)
        self.assertEqual(sent['generated_at'], NOW.isoformat())
        for proposal in sent['proposals']:
            self.assertEqual([u['field'] for u in proposal['updates']], ['event_date'])

    def test_a_response_that_does_not_follow_the_contract_blocks_every_publication(self):
        class Legacy(FakeClient):
            def rpc(self, name, params):
                self.calls.append((name, params))
                return Result({'run_id': 'run-1', 'proposal_ids': ['id-0', 'id-1']})
        client = Legacy()
        with self.assertRaises(r.RecordContractError):
            r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.names(), ['record_update_event_report_v1'])


class Pending:
    """Requete construite mais pas encore envoyee : execute() est le seul moment ou l'ecriture serait declenchee."""

    def __init__(self, client, name, result):
        self.client, self.name, self.result = client, name, result

    def execute(self):
        self.client.executed.append(self.name)
        return self.result


class TrackedClient(FakeClient):
    def __init__(self, fail_on=None):
        super().__init__(fail_on)
        self.executed = []

    def rpc(self, name, params):
        return Pending(self, name, super().rpc(name, params))


def new_trace():
    return {'record_rpc_called': False, 'record_response_received': False, 'publication_prepared': 0,
            'publication_rpc_executions_started': 0, 'launch_intent': None, 'checkpoint_failure': None}


class CheckpointBeforeRpcTests(unittest.TestCase):
    def test_a_checkpoint_that_fails_for_record_sends_nothing_and_leaves_no_write_possible(self):
        client, trace = TrackedClient(), new_trace()
        with self.assertRaises(r.CheckpointError) as caught:
            r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW, trace=trace, checkpoint=lambda step, pid: 'OSError')
        self.assertEqual((caught.exception.step, caught.exception.proposal_id, caught.exception.problem), ('record', None, 'OSError'))
        self.assertEqual(client.executed, [])
        self.assertEqual((trace['record_rpc_called'], trace['launch_intent'], r.state_of(trace)), (False, None, 'no_write_possible'))
        self.assertEqual(trace['checkpoint_failure'], {'step': 'record', 'proposal_id': None, 'error_type': 'OSError'})

    def test_a_checkpoint_that_fails_for_publish_sends_no_publication_and_marks_the_rest_not_attempted(self):
        client, trace = TrackedClient(), new_trace()
        checkpoint = lambda step, pid: 'OSError' if step == 'publish' else None
        with self.assertRaises(r.CheckpointError):
            r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW, trace=trace, checkpoint=checkpoint)
        self.assertEqual(client.executed, ['record_update_event_report_v1'])
        self.assertEqual(trace['publication_rpc_executions_started'], 0)
        self.assertEqual(r.state_of(trace), 'record_answered_no_publication_launched')
        entries = trace['partial_result']['published']
        self.assertEqual([(e['proposal_id'], e['phase'], e['classification']) for e in entries],
                         [(uid(0), 'not_launched', 'failed'), (uid(1), 'not_attempted', 'not_attempted')])
        self.assertEqual(trace['partial_result']['publication_summary']['failed'], 1)
        self.assertEqual(r.exit_code_for(trace['partial_result']), 1)

    def test_the_state_is_already_prudent_when_the_checkpoint_is_saved_and_flags_keep_their_meaning(self):
        client, trace, snapshots = TrackedClient(), new_trace(), []

        def checkpoint(step, proposal_id):
            snapshots.append((step, proposal_id, r.state_of(trace), dict(trace['launch_intent']), trace['record_rpc_called'],
                              trace['publication_rpc_executions_started'], list(client.executed)))
            return None
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW, trace=trace, checkpoint=checkpoint)
        self.assertEqual(snapshots, [
            ('record', None, 'record_state_unknown', {'step': 'record', 'proposal_id': None}, False, 0, []),
            ('publish', uid(0), 'publication_state_unknown', {'step': 'publish', 'proposal_id': uid(0)}, True, 0,
             ['record_update_event_report_v1']),
            ('publish', uid(1), 'publication_state_unknown', {'step': 'publish', 'proposal_id': uid(1)}, True, 1,
             ['record_update_event_report_v1', 'publish_update_event_v1'])])
        self.assertEqual(client.executed, ['record_update_event_report_v1', 'publish_update_event_v1', 'publish_update_event_v1'])
        self.assertEqual((trace['launch_intent'], trace['record_rpc_called'], trace['record_response_received']), (None, True, True))
        self.assertEqual((result['publication_summary']['published'], r.exit_code_for(result)), (2, 0))

    def test_the_intent_survives_an_interrupted_record_call(self):
        class Dies(TrackedClient):
            def rpc(self, name, params):
                class Boom:
                    def execute(self):
                        raise KeyboardInterrupt()
                return Boom()
        trace = new_trace()
        with self.assertRaises(KeyboardInterrupt):
            r.run(Dies(), discovery(), EXISTING, record=True, publish=True, now=NOW, trace=trace, checkpoint=lambda step, pid: None)
        self.assertEqual((trace['record_rpc_called'], trace['record_response_received'], r.state_of(trace)), (True, False, 'record_state_unknown'))

    def test_state_names_follow_the_pending_intent(self):
        trace = new_trace()
        self.assertEqual(r.state_of(trace), 'no_write_possible')
        trace['launch_intent'] = {'step': 'record', 'proposal_id': None}
        self.assertEqual(r.state_of(trace), 'record_state_unknown')
        trace['launch_intent'] = {'step': 'publish', 'proposal_id': uid(0)}
        self.assertEqual(r.state_of(trace), 'publication_state_unknown')
        view = r.trace_view(trace)
        self.assertEqual((view['launch_pending'], view['writes_possible']), ({'step': 'publish', 'proposal_id': uid(0)}, True))
        self.assertEqual(r.state_of({'record_rpc_called': False, 'record_response_received': False, 'publication_rpc_executions_started': 0}),
                         'no_write_possible')   # anciens dictionnaires de suivi sans launch_intent : meme comportement


if __name__ == '__main__':
    unittest.main()

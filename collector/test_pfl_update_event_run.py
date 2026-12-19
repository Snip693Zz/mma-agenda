import datetime as dt
import json
import unittest

import pfl_create_event_run as create
import pfl_update_event_run as r

c = r.contract
NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
UNSET = object()
OTHER_RUN = '11111111-2222-4333-8444-555555555555'
EXISTING = [{'id': 'pfl-lyon', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19', 'official': True},
            {'id': 'pfl-card', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-card-only', 'official_card_url': '', 'event_date': '2027-01-16', 'official': True}]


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


class ProposalsTable:
    """Simule client.table('proposals').select(...).in_('id', ids).execute() : lecture seule, sans reseau."""

    def __init__(self, client):
        self.client, self.ids = client, None

    def select(self, *_args):
        return self

    def in_(self, _column, values):
        self.ids = list(values)
        return self

    def execute(self):
        client = self.client
        client.log.append('lookup')
        client.lookups += 1
        if client.lookup_error:
            raise client.lookup_error
        if client.lookup_rows is not UNSET:
            data = client.lookup_rows(client) if callable(client.lookup_rows) else client.lookup_rows
        else:
            data = [client.proposal_row(i) for i in self.ids]
        return Result(data)


class FakeClient:
    """Reponses conformes au contrat SQL, calculees d'apres le rapport recu (les vrais modules de construction sont utilises)."""

    def __init__(self, fail_on=None):
        self.calls, self.fail_on, self.report, self.log = [], fail_on, None, []
        self.lookups, self.lookup_rows, self.lookup_error = 0, UNSET, None
        self.record_data, self.outcomes = UNSET, {}
        self.event_official = {}

    def proposal_row(self, proposal_id):
        proposal = self.report['proposals'][int(proposal_id[-12:])]
        return {'id': proposal_id, 'ingest_run_id': uid(900), 'kind': 'update_event', 'status': 'pending',
                'source_url': proposal['source_url'], 'event_id': proposal['event_id']}

    def table(self, name):
        assert name == 'proposals'
        return ProposalsTable(self)

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == 'record_update_event_report_v1':
            self.log.append(name)
            self.report = params['p_report']
            count = len(self.report['proposals'])
            default = {'run_id': uid(900), 'already_recorded': False, 'proposals_recorded': count, 'proposals_skipped': 0,
                       'proposal_ids': [uid(i) for i in range(count)], 'report_sha256': 'a' * 64, 'agenda_writes': False}
            if self.record_data is UNSET:
                return Result(default)
            return Result(self.record_data(default) if callable(self.record_data) else self.record_data)
        if params['p_proposal_id'] == self.fail_on:
            raise RuntimeError('boom')
        self.log.append(name)
        proposal = self.report['proposals'][int(params['p_proposal_id'][-12:])]
        update = proposal['updates'][0]
        applied = [{'field': 'event_date', 'from': proposal['expected_current']['event_date'],
                    'to': update['proposed_value']}]
        official = self.event_official.get(proposal['event_id'],
                                            next(item['official'] for item in EXISTING if item['id'] == proposal['event_id']))
        if official is False:
            applied.append({'field': 'official', 'from': 'false', 'to': 'true'})
        default = {'status': 'published', 'proposal_id': params['p_proposal_id'], 'event_id': proposal['event_id'],
                   'applied_updates': applied, 'agenda_writes': True, 'journal_writes': True}
        override = self.outcomes.get(params['p_proposal_id'], UNSET)
        return Result(default if override is UNSET else (override(default) if callable(override) else override))

    def names(self):
        return [name for name, _ in self.calls]

    def publications(self):
        return self.names().count('publish_update_event_v1')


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
        self.assertEqual((client.calls, client.lookups), ([], 0))
        self.assertFalse(result['publish'])
        self.assertEqual([p['event_id'] for p in report['proposals']], ['pfl-card', 'pfl-lyon'])

    def test_record_only_does_not_publish_nor_read_back(self):
        client = FakeClient()
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=False, now=NOW)
        self.assertEqual(client.names(), ['record_update_event_report_v1'])
        self.assertEqual((client.lookups, result['published']), (0, []))
        self.assertEqual(result['recorded']['run_id'], uid(900))

    def test_record_and_publish_reads_back_then_calls_each_proposal_once(self):
        client = FakeClient()
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.names(), ['record_update_event_report_v1', 'publish_update_event_v1', 'publish_update_event_v1'])
        self.assertEqual(client.log, ['record_update_event_report_v1', 'lookup', 'publish_update_event_v1', 'publish_update_event_v1'])
        self.assertEqual([p['proposal_id'] for p in result['published']], [uid(0), uid(1)])
        self.assertEqual([p['classification'] for p in result['published']], ['published', 'published'])
        self.assertEqual(c.exit_code_for(result), 0)

    def test_provisional_date_update_is_recorded_but_not_published(self):
        client = FakeClient()
        disc = discovery(changes=(('pfl-lyon', '2026-12-20'),))
        disc['candidates'][-1]['metadata']['date_source'] = 'url_year'
        report, result = r.run(client, disc, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(len(report['proposals']), 1)
        self.assertEqual(report['proposals'][0]['date_status'], 'provisional')
        self.assertEqual(result['publication_skipped_provisional'], 1)
        self.assertEqual(client.names(), ['record_update_event_report_v1'])
        self.assertEqual(client.lookups, 1)
        self.assertEqual(result['published'], [])

    def test_a_request_that_cannot_be_built_is_a_definite_failure_and_does_not_block_the_next(self):
        client = FakeClient(fail_on=uid(0))
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual([p['result']['status'] for p in result['published']], ['error', 'published'])
        self.assertEqual([p['classification'] for p in result['published']], ['failed', 'published'])
        self.assertEqual(c.exit_code_for(result), 1)

    def test_no_change_means_no_record_call(self):
        client = FakeClient()
        _, result = r.run(client, discovery(changes=()), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual((client.calls, client.lookups), ([], 0))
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
        client = FakeClient()
        client.record_data = {'run_id': 'run-1', 'proposal_ids': ['id-0', 'id-1']}
        with self.assertRaises(c.RecordContractError):
            r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual((client.names(), client.lookups), (['record_update_event_report_v1'], 0))

    def test_the_supabase_client_stays_exported_for_the_card_report(self):
        self.assertIs(r.supabase_client, create.supabase_client)
        self.assertIs(r.StopRun, create.StopRun)


class LookupBeforePublicationTests(unittest.TestCase):
    """Relecture du lot complet avant le premier appel de publication : la reponse du RPC ne suffit jamais."""

    def go(self, client, **kwargs):
        args = dict(record=True, publish=True, now=NOW)
        args.update(kwargs)
        return r.run(client, discovery(), EXISTING, **args)

    def blocked(self, client, problem, **kwargs):
        trace = c.new_trace()
        with self.assertRaises(c.ProposalLookupError) as caught:
            self.go(client, trace=trace, **kwargs)
        self.assertIn(problem, caught.exception.problems)
        self.assertEqual(client.publications(), 0)
        self.assertEqual(client.log, ['record_update_event_report_v1', 'lookup'])
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')
        self.assertNotIn('retry_guidance', c.trace_view(trace))
        return caught.exception

    def test_every_discrepancy_blocks_every_publication(self):
        def rows(**changes):
            def build(client):
                items = [client.proposal_row(uid(0)), client.proposal_row(uid(1))]
                items[0].update(changes)
                return items
            return build

        def first_only(client):
            return [client.proposal_row(uid(0))]

        def extra(client):
            return [client.proposal_row(uid(0)), client.proposal_row(uid(1)), dict(client.proposal_row(uid(0)), id=uid(5))]

        def duplicated(client):
            return [client.proposal_row(uid(0)), client.proposal_row(uid(0))]

        def same_event(client):
            return [client.proposal_row(uid(0)), dict(client.proposal_row(uid(1)), event_id=client.proposal_row(uid(0))['event_id'])]
        cases = (('other_run', rows(ingest_run_id=OTHER_RUN), 'lookup_run_differs'),
                 ('wrong_type', rows(kind='create_event'), 'lookup_kind_unexpected'),
                 ('wrong_event', rows(event_id='pfl-autre'), 'lookup_event_unexpected'),
                 ('wrong_url', rows(source_url='https://pflmma.com/event/autre'), 'lookup_source_url_differs'),
                 ('not_pending', rows(status='published'), 'lookup_status_not_pending'),
                 ('missing_id', first_only, 'lookup_ids_differ'), ('extra_id', extra, 'lookup_ids_differ'),
                 ('duplicated_row', duplicated, 'lookup_row_duplicated'), ('same_event_twice', same_event, 'lookup_event_duplicated'),
                 ('no_rows', [], 'lookup_ids_differ'), ('not_a_list', None, 'lookup_response_not_a_list'),
                 ('a_dict', {'id': uid(0)}, 'lookup_response_not_a_list'),
                 ('invalid_row', lambda client: [None, client.proposal_row(uid(1))], 'lookup_row_invalid'))
        for label, lookup_rows, problem in cases:
            with self.subTest(case=label):
                client = FakeClient()
                client.lookup_rows = lookup_rows
                self.blocked(client, problem)

    def test_a_failed_lookup_blocks_every_publication_and_keeps_the_record_visible(self):
        client = FakeClient()
        client.lookup_error = TimeoutError('Bearer abc.def delai')
        error = self.blocked(client, 'lookup_failed')
        self.assertEqual(error.problems, ['lookup_failed'])
        self.assertNotIn('abc.def', json.dumps(error.detail))

    def test_the_order_of_the_rows_is_never_relied_upon(self):
        client = FakeClient()
        client.lookup_rows = lambda cl: [cl.proposal_row(uid(1)), cl.proposal_row(uid(0))]
        _, result = self.go(client)
        self.assertEqual([p['proposal_id'] for p in result['published']], [uid(0), uid(1)])
        self.assertEqual(client.publications(), 2)

    def test_the_lookup_receives_the_whole_batch_in_a_single_read(self):
        client = FakeClient()
        self.go(client)
        self.assertEqual((client.lookups, client.log.count('lookup')), (1, 1))

    def test_a_replay_without_pending_proposal_reads_nothing_back(self):
        client = FakeClient()
        client.record_data = lambda d: {'run_id': uid(900), 'already_recorded': True, 'proposals_recorded': 0,
                                        'proposals_skipped': 0, 'proposal_ids': [], 'agenda_writes': False}
        _, result = self.go(client)
        self.assertEqual((client.lookups, client.publications(), result['publication_summary']['examined']), (0, 0, 0))

    def test_a_replay_reads_back_and_publishes_only_the_pending_proposals(self):
        client = FakeClient()
        client.record_data = lambda d: {'run_id': uid(900), 'already_recorded': True, 'proposals_recorded': 0,
                                        'proposals_skipped': 0, 'proposal_ids': [uid(1)], 'agenda_writes': False}
        client.lookup_rows = lambda cl: [cl.proposal_row(uid(1))]
        _, result = self.go(client)
        self.assertEqual(client.log, ['record_update_event_report_v1', 'lookup', 'publish_update_event_v1'])
        self.assertEqual([p['proposal_id'] for p in result['published']], [uid(1)])

    def test_official_promotion_is_required_when_the_existing_event_is_unofficial(self):
        existing = [dict(item) for item in EXISTING]
        existing[1]['official'] = False
        client = FakeClient()
        client.event_official['pfl-card'] = False
        _, result = r.run(client, discovery(), existing, record=True, publish=True, now=NOW)
        self.assertEqual(result['published'][0]['classification'], 'published')
        self.assertIn({'field': 'official', 'from': 'false', 'to': 'true'}, result['published'][0]['result']['applied_updates'])

        missing = FakeClient()
        missing.event_official['pfl-card'] = False
        missing.outcomes[uid(0)] = lambda outcome: {**outcome, 'applied_updates': [
            item for item in outcome['applied_updates'] if item['field'] != 'official']}
        _, result = r.run(missing, discovery(), existing, record=True, publish=True, now=NOW)
        self.assertEqual([item['classification'] for item in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][0]['failure_kind'], 'published_updates_mismatch')
        self.assertEqual(missing.publications(), 1)

    def test_an_incorrect_official_transition_is_rejected(self):
        existing = [dict(item) for item in EXISTING]
        existing[1]['official'] = False
        client = FakeClient()
        client.event_official['pfl-card'] = False
        client.outcomes[uid(0)] = lambda outcome: {**outcome, 'applied_updates': [
            {**item, 'to': 'false'} if item['field'] == 'official' else item
            for item in outcome['applied_updates']]}
        _, result = r.run(client, discovery(), existing, record=True, publish=True, now=NOW)
        self.assertEqual([item['classification'] for item in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][0]['failure_kind'], 'published_updates_invalid')
        self.assertEqual(client.publications(), 1)

    def test_an_unexpected_official_promotion_is_rejected_for_an_already_official_event(self):
        client = FakeClient()
        client.outcomes[uid(0)] = lambda outcome: {**outcome, 'applied_updates': outcome['applied_updates'] + [
            {'field': 'official', 'from': 'false', 'to': 'true'}]}
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual([item['classification'] for item in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][0]['failure_kind'], 'published_updates_mismatch')
        self.assertEqual(client.publications(), 1)

    def test_existing_event_without_a_boolean_official_state_is_rejected_before_recording(self):
        for value in (UNSET, None, 'false', 0):
            with self.subTest(value=value):
                existing = [dict(item) for item in EXISTING]
                if value is UNSET:
                    del existing[0]['official']
                else:
                    existing[0]['official'] = value
                client = FakeClient()
                with self.assertRaises(c.ReportShapeError):
                    r.run(client, discovery(), existing, record=True, publish=True, now=NOW)
                self.assertEqual(client.calls, [])

    def test_the_source_url_of_the_report_is_used_and_not_the_raw_discovery_url(self):
        stored = 'https://pflmma.com/event/pfl-lyon-2026'
        raw = 'https://pflmma.com/event/pfl-lyon'
        existing = [dict(EXISTING[0], url=stored), EXISTING[1]]
        client = FakeClient()
        report, result = r.run(client, discovery(), existing, record=True, publish=True, now=NOW)
        urls = {p['event_id']: p['source_url'] for p in report['proposals']}
        self.assertEqual((urls['pfl-lyon'], raw in urls.values()), (stored, False))
        self.assertEqual(r.expectations(report, existing)['pfl-lyon']['source_url'], stored)
        self.assertEqual([p['classification'] for p in result['published']], ['published', 'published'])
        blocked = FakeClient()
        blocked.lookup_rows = lambda cl: [dict(row, source_url=raw) if row['event_id'] == 'pfl-lyon' else row
                                          for row in (cl.proposal_row(uid(0)), cl.proposal_row(uid(1)))]
        with self.assertRaises(c.ProposalLookupError) as caught:
            r.run(blocked, discovery(), existing, record=True, publish=True, now=NOW)
        self.assertIn('lookup_source_url_differs', caught.exception.problems)
        self.assertEqual(blocked.publications(), 0)

    def test_the_returned_event_must_be_the_one_of_the_proposal_that_was_read_back(self):
        client = FakeClient()
        client.outcomes[uid(0)] = lambda d: dict(d, event_id=client.report['proposals'][1]['event_id'])
        _, result = self.go(client)
        self.assertEqual([p['classification'] for p in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(result['published'][0]['failure_kind'], 'published_event_differs_from_proposal')
        self.assertEqual(client.publications(), 1)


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


class CheckpointBeforeRpcTests(unittest.TestCase):
    def test_a_checkpoint_that_fails_for_record_sends_nothing_and_leaves_no_write_possible(self):
        client, trace = TrackedClient(), c.new_trace()
        with self.assertRaises(c.CheckpointError) as caught:
            r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW, trace=trace, checkpoint=lambda step, pid: 'OSError')
        self.assertEqual((caught.exception.step, caught.exception.proposal_id, caught.exception.problem), ('record', None, 'OSError'))
        self.assertEqual((client.executed, client.lookups), ([], 0))
        self.assertEqual((trace['record_rpc_called'], trace['launch_intent'], c.state_of(trace)), (False, None, 'no_write_possible'))
        self.assertEqual(trace['checkpoint_failure'], {'step': 'record', 'proposal_id': None, 'error_type': 'OSError'})

    def test_a_checkpoint_that_fails_for_publish_sends_no_publication_and_marks_the_rest_not_attempted(self):
        client, trace = TrackedClient(), c.new_trace()
        checkpoint = lambda step, pid: 'OSError' if step == 'publish' else None
        with self.assertRaises(c.CheckpointError):
            r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW, trace=trace, checkpoint=checkpoint)
        self.assertEqual(client.executed, ['record_update_event_report_v1'])
        self.assertEqual((client.lookups, trace['publication_rpc_executions_started']), (1, 0))
        self.assertEqual(c.state_of(trace), 'record_answered_no_publication_launched')
        entries = trace['partial_result']['published']
        self.assertEqual([(e['proposal_id'], e['phase'], e['classification']) for e in entries],
                         [(uid(0), 'not_launched', 'failed'), (uid(1), 'not_attempted', 'not_attempted')])
        self.assertEqual(trace['partial_result']['publication_summary']['failed'], 1)
        self.assertEqual(c.exit_code_for(trace['partial_result']), 1)

    def test_the_state_is_already_prudent_when_the_checkpoint_is_saved_and_flags_keep_their_meaning(self):
        client, trace, snapshots = TrackedClient(), c.new_trace(), []

        def checkpoint(step, proposal_id):
            snapshots.append((step, proposal_id, c.state_of(trace), dict(trace['launch_intent']), trace['record_rpc_called'],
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
        self.assertEqual((result['publication_summary']['published'], c.exit_code_for(result)), (2, 0))
        self.assertEqual(c.state_of(trace), 'publication_resolved')

    def test_the_intent_survives_an_interrupted_record_call(self):
        class Dies(TrackedClient):
            def rpc(self, name, params):
                class Boom:
                    def execute(self):
                        raise KeyboardInterrupt()
                return Boom()
        trace = c.new_trace()
        with self.assertRaises(KeyboardInterrupt):
            r.run(Dies(), discovery(), EXISTING, record=True, publish=True, now=NOW, trace=trace, checkpoint=lambda step, pid: None)
        self.assertEqual((trace['record_rpc_called'], trace['record_response_received'], c.state_of(trace)), (True, False, 'record_state_unknown'))

    def test_state_names_follow_the_pending_intent(self):
        trace = c.new_trace()
        self.assertEqual(c.state_of(trace), 'no_write_possible')
        trace['launch_intent'] = {'step': 'record', 'proposal_id': None}
        self.assertEqual(c.state_of(trace), 'record_state_unknown')
        trace['launch_intent'] = {'step': 'publish', 'proposal_id': uid(0)}
        self.assertEqual(c.state_of(trace), 'publication_state_unknown')
        view = c.trace_view(trace)
        self.assertEqual((view['launch_pending'], view['writes_possible']), ({'step': 'publish', 'proposal_id': uid(0)}, True))
        self.assertEqual(c.state_of({'record_rpc_called': False, 'record_response_received': False, 'publication_rpc_executions_started': 0}),
                         'no_write_possible')   # anciens dictionnaires de suivi sans launch_intent : meme comportement


if __name__ == '__main__':
    unittest.main()

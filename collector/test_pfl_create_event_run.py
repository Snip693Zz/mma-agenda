import datetime as dt
import unittest

import pfl_create_event_run as r

NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
RUN = 'abcdef01-2345-4789-abcd-ef0123456789'
LISTING = """
<h6>Fri, Dec 11</h6><h6>5pm AST Early Card</h6><h3>PFL MENA 12</h3><p>Dhahran Expo, Khobar, Saudi Arabia</p>
<h6>Sat, Dec 12</h6><h6>6pm CAT Early Card</h6><h3>PFL Africa: Kigali</h3><p>BK Arena, Kigali, Rwanda</p>
"""
EXISTING = [{'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'}]


def uid(index):
    return '00000000-0000-4000-8000-%012d' % index


def cand(title, date, slug, source='', page='', proposal='new_candidate'):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': proposal, 'page_html': page,
            'metadata': {'title': title, 'date': date, 'url': url, 'date_source': source}}


def discovery(extra=12):
    fillers = [cand('PFL Passe %d' % i, '2026-01-%02d' % (i + 1), 'pfl-passe-%d' % i, proposal='existing') for i in range(extra)]
    return {'candidates': fillers + [
        cand('PFL MENA 12 | Professional Fighters League', '2026-12-11', 'pflmena-12', 'jsonld', '<p>FRI DEC 11, 2026</p>'),
        cand('PFL Africa: Kigali | Professional Fighters League', '2026-12-12', 'pfl-africa-kigali-2026', 'jsonld', '<p>SAT DEC 12, 2026</p>'),
    ]}


class Result:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class Boom:
    def __init__(self, error):
        self.error = error

    def execute(self):
        raise self.error


class FakeClient:
    """Simulation Python des reponses conformes au contrat (aucun reseau, aucun PostgreSQL) : ids UUID, relecture de proposals."""

    def __init__(self, exec_error=None, build_error=None):
        self.calls, self.exec_error, self.build_error, self.report, self.rows = [], exec_error or {}, build_error or {}, None, {}

    def table(self, _name):
        return self

    def select(self, *_args):
        return self

    def in_(self, _column, values):
        self.wanted = list(values)
        return self

    def execute(self):
        return Result([dict(self.rows[i]) for i in self.wanted if i in self.rows])

    def rpc(self, name, params):
        if name == 'record_create_event_report_v1':
            self.calls.append((name, params))
            self.report = params['p_report']
            ids = [uid(i + 1) for i in range(len(self.report['proposals']))]
            for proposal_id, item in zip(ids, self.report['proposals']):
                self.rows[proposal_id] = {'id': proposal_id, 'ingest_run_id': RUN, 'kind': 'create_event', 'status': 'pending',
                                          'source_url': item['source_url'], 'event_id': item['event_id']}
            return Result({'run_id': RUN, 'already_recorded': False, 'proposals_recorded': len(ids), 'proposals_skipped': 0,
                           'proposal_ids': ids, 'report_sha256': 'a' * 64, 'agenda_writes': False})
        proposal_id = params['p_proposal_id']
        if proposal_id in self.build_error:
            raise self.build_error[proposal_id]
        self.calls.append((name, params))
        if proposal_id in self.exec_error:
            return Boom(self.exec_error[proposal_id])
        return Result({'status': 'published', 'proposal_id': proposal_id, 'event_id': self.rows[proposal_id]['event_id'],
                       'agenda_writes': True, 'journal_writes': True})

    def names(self):
        return [name for name, _ in self.calls]


class CreateEventRunTests(unittest.TestCase):
    def test_too_few_candidates_stops_before_any_write(self):
        client = FakeClient()
        with self.assertRaises(r.StopRun):
            r.run(client, discovery(extra=2), LISTING, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.calls, [])

    def test_empty_candidate_list_or_missing_key_stops(self):
        for bad in ({}, {'candidates': []}, {'candidates': None}):
            with self.assertRaises(r.StopRun):
                r.run(FakeClient(), bad, LISTING, EXISTING, record=True, publish=True, now=NOW)

    def test_unreadable_existing_events_stops(self):
        client = FakeClient()
        with self.assertRaises(r.StopRun):
            r.run(client, discovery(), LISTING, [], record=True, publish=True, now=NOW)
        self.assertEqual(client.calls, [])

    def test_without_flags_nothing_is_written(self):
        client = FakeClient()
        report, result = r.run(client, discovery(), LISTING, EXISTING, record=False, publish=True, now=NOW)
        self.assertEqual(client.calls, [])
        self.assertFalse(result['publish'])
        self.assertEqual([p['title'] for p in report['proposals']], ['PFL MENA 12', 'PFL Africa: Kigali'])

    def test_record_only_does_not_publish(self):
        client = FakeClient()
        _, result = r.run(client, discovery(), LISTING, EXISTING, record=True, publish=False, now=NOW)
        self.assertEqual(client.names(), ['record_create_event_report_v1'])
        self.assertEqual(result['published'], [])
        self.assertEqual(result['recorded']['run_id'], RUN)

    def test_record_and_publish_calls_each_proposal_once(self):
        client = FakeClient()
        report, result = r.run(client, discovery(), LISTING, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.names(), ['record_create_event_report_v1', 'publish_create_event_v1', 'publish_create_event_v1'])
        self.assertEqual([p['proposal_id'] for p in result['published']], [uid(1), uid(2)])
        self.assertEqual([p['classification'] for p in result['published']], ['published', 'published'])
        self.assertEqual(report['generated_at'], NOW.isoformat())

    def test_provisional_date_is_recorded_but_never_auto_published(self):
        client = FakeClient()
        disc = discovery()
        disc['candidates'][-1]['metadata']['date_source'] = 'boxemag_date'
        report, result = r.run(client, disc, LISTING, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(len(report['proposals']), 2)
        self.assertEqual(sorted(p['date_status'] for p in report['proposals']), ['official', 'provisional'])
        self.assertEqual(result['publication_skipped_provisional'], 1)
        self.assertEqual(client.names(), ['record_create_event_report_v1', 'publish_create_event_v1'])
        self.assertEqual(len(result['published']), 1)
        self.assertEqual(result['publication_summary']['published'], 1)

    def test_a_request_that_cannot_be_built_is_a_definite_failure_and_does_not_block_the_next(self):
        client = FakeClient(build_error={uid(1): RuntimeError('boom')})
        _, result = r.run(client, discovery(), LISTING, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual([p['classification'] for p in result['published']], ['failed', 'published'])
        self.assertEqual(r.contract.exit_code_for(result), 1)

    def test_an_exception_after_the_send_is_indeterminate_and_blocks_the_next(self):
        client = FakeClient(exec_error={uid(1): RuntimeError('boom')})
        _, result = r.run(client, discovery(), LISTING, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual([p['classification'] for p in result['published']], ['indeterminate', 'not_attempted'])
        self.assertEqual(client.names().count('publish_create_event_v1'), 1)

    def test_no_proposal_means_no_record_call(self):
        client = FakeClient()
        disc = {'candidates': discovery()['candidates'][:12]}
        _, result = r.run(client, disc, LISTING, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.calls, [])
        self.assertIsNone(result['recorded'])

    def test_recorded_report_is_a_non_publishing_report_with_clean_titles(self):
        client = FakeClient()
        r.run(client, discovery(), LISTING, EXISTING, record=True, publish=False, now=NOW)
        sent = client.calls[0][1]['p_report']
        self.assertEqual(sent['mode'], 'create_event_proposal_report')
        self.assertIs(sent['database_writes'], False)
        self.assertIs(sent['automatic_publication'], False)
        for proposal in sent['proposals']:
            self.assertNotIn('|', proposal['title'])
            self.assertEqual(proposal['date_status'], 'official')

    def test_a_response_that_does_not_follow_the_contract_blocks_every_publication(self):
        class Legacy(FakeClient):
            def rpc(self, name, params):
                self.calls.append((name, params))
                return Result({'run_id': 'run-1', 'proposal_ids': ['id-0', 'id-1']})
        client = Legacy()
        with self.assertRaises(r.contract.RecordContractError):
            r.run(client, discovery(), LISTING, EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.names(), ['record_create_event_report_v1'])

    def test_first_row_is_kept_for_compatibility(self):
        self.assertEqual(r.first_row([{'a': 1}]), {'a': 1})
        self.assertEqual(r.first_row([]), {})
        self.assertEqual(r.first_row(None), {})


if __name__ == '__main__':
    unittest.main()

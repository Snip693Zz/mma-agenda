import datetime as dt
import unittest

import pfl_update_event_run as r

NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
EXISTING = [{'id': 'pfl-lyon', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'},
            {'id': 'pfl-card', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-card-only', 'official_card_url': '', 'event_date': '2027-01-16'}]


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
    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == 'record_update_event_report_v1':
            return Result({'run_id': 'run-1', 'proposal_ids': ['id-%d' % i for i in range(len(params['p_report']['proposals']))]})
        if params['p_proposal_id'] == self.fail_on:
            raise RuntimeError('boom')
        return Result({'status': 'published', 'proposal_id': params['p_proposal_id']})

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
        self.assertEqual(result['recorded']['run_id'], 'run-1')

    def test_record_and_publish_calls_each_proposal_once(self):
        client = FakeClient()
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(client.names(), ['record_update_event_report_v1', 'publish_update_event_v1', 'publish_update_event_v1'])
        self.assertEqual([p['proposal_id'] for p in result['published']], ['id-0', 'id-1'])

    def test_one_publication_error_does_not_block_the_next(self):
        client = FakeClient(fail_on='id-0')
        _, result = r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual([p['result']['status'] for p in result['published']], ['error', 'published'])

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


if __name__ == '__main__':
    unittest.main()

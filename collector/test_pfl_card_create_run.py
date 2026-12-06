import unittest

import pfl_card_create_run as r
from pfl_create_event_run import StopRun

REPORT = {'mode': 'pfl_card_create_report', 'summary': {'events_without_card': 2, 'card_candidate': 1, 'blocked': 1, 'no_candidate': 0}}


class FakeClient:
    def __init__(self, recorded, outcome=None):
        self.calls, self.recorded, self.outcome = [], recorded, outcome or {'status': 'published'}

    def rpc(self, name, args):
        self.calls.append((name, args))
        data = self.recorded if name == 'record_card_create_report_v1' else self.outcome
        return type('Q', (), {'execute': lambda _self: type('R', (), {'data': data})()})()


class CardRunTests(unittest.TestCase):
    def test_nothing_is_written_without_the_record_flag(self):
        client = FakeClient({})
        result = r.run(client, REPORT, record=False, publish=True)
        self.assertEqual(client.calls, [])
        self.assertFalse(result['publish'])

    def test_record_without_publish_calls_only_the_record_function(self):
        client = FakeClient({'proposal_ids': ['p1'], 'proposals_recorded': 1})
        result = r.run(client, REPORT, record=True, publish=False)
        self.assertEqual([c[0] for c in client.calls], ['record_card_create_report_v1'])
        self.assertEqual(result['published'], [])

    def test_publish_runs_each_recorded_proposal(self):
        client = FakeClient({'proposal_ids': ['p1', 'p2']})
        result = r.run(client, REPORT, record=True, publish=True)
        self.assertEqual([c[0] for c in client.calls], ['record_card_create_report_v1'] + ['publish_card_create_v1'] * 2)
        self.assertEqual([p['proposal_id'] for p in result['published']], ['p1', 'p2'])

    def test_no_candidate_means_no_call(self):
        client = FakeClient({})
        report = {**REPORT, 'summary': {**REPORT['summary'], 'card_candidate': 0}}
        r.run(client, report, record=True, publish=True)
        self.assertEqual(client.calls, [])

    def test_invalid_report_stops_the_run(self):
        with self.assertRaises(StopRun):
            r.run(FakeClient({}), {'status': 'stopped'}, record=True, publish=True)


if __name__ == '__main__':
    unittest.main()

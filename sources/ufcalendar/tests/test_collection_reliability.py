'''Étape 1A : la collecte dit ce qu'elle a réellement obtenu et respecte la réserve de quota.'''
import urllib.error

from sources.ufcalendar.client import NOT_MODIFIED, Client, QuotaReserveReached
from sources.ufcalendar.tests.support import KEY, FakeOpener, Resp, bout, card, ev, http_error, page
from sources.ufcalendar.tests.test_run import E812, P813, RunCase, paths


def two_cards():
    return [Resp(card(bout(1, 'Alex Pereira', 'Jiri Prochazka'))), Resp(card(bout(2, 'P1', 'P2')))]


def empty_feed():
    return Resp(page([]))


class CollectionCase(RunCase):
    def collect(self, script, argv=()):
        code, report, opener, _, lines = self.run_main(script, argv=argv)
        return code, report['ufcalendar'], opener, lines

    def record(self, info):
        self.assertEqual(info['field_collections_count'], 1)
        self.assertEqual(info['field_resolution']['input_issues'], [])
        return info['field_collections'][0]


class StatusTests(CollectionCase):
    def test_complete(self):
        code, info, _, lines = self.collect([empty_feed(), Resp(page([E812, P813])), *two_cards()])
        self.assertEqual((code, info['collection_status']), (0, 'complete'))
        record = self.record(info)
        self.assertEqual((record['status'], record['coverage'], record['metadata']['collection_status']), ('success', 'partial', 'complete'))
        self.assertFalse([line for line in lines if line.startswith('::')])

    def test_empty(self):
        code, info, _, _ = self.collect([empty_feed(), empty_feed()])
        self.assertEqual((code, info['collection_status']), (0, 'empty'))
        self.assertEqual(self.record(info)['status'], 'success')

    def test_failed_when_both_feeds_fail(self):
        for script in (
            [urllib.error.URLError('x'), urllib.error.URLError('x')],
            [http_error(500), http_error(500), http_error(500), http_error(500)],
        ):
            code, info, _, lines = self.collect(script)
            self.assertEqual((code, info['collection_status']), (1, 'failed'))
            record = self.record(info)
            self.assertEqual((record['status'], record['coverage']), ('failed', 'unknown'))
            self.assertTrue(any(line.startswith('::error::') for line in lines))

    def test_partial_when_one_feed_fails(self):
        code, info, _, lines = self.collect([urllib.error.URLError('x'), Resp(page([E812])), Resp(card(bout(1, 'A', 'B')))])
        self.assertEqual((code, info['collection_status'], info['feeds']['changes']['state']), (0, 'partial', 'error'))
        self.assertTrue(any(line.startswith('::warning::') for line in lines))

    def test_invalid_json_is_unreadable(self):
        code, info, _, _ = self.collect([Resp(b'<html>'), Resp(b'<html>')])
        self.assertEqual((code, info['collection_status']), (1, 'failed'))
        self.assertEqual({f['state'] for f in info['feeds'].values()}, {'unreadable'})

    def test_rejected_event_prevents_complete(self):
        _, info, _, _ = self.collect([empty_feed(), Resp(page([ev(7, tz=None)]))])
        self.assertEqual(info['collection_status'], 'partial')


class PaginationTests(CollectionCase):
    def test_three_pages_are_followed_to_the_end(self):
        script = [empty_feed(), Resp(page([], True, 'p2')), Resp(page([], True, 'p3')), Resp(page([E812])), Resp(card(bout(1, 'A', 'B')))]
        _, info, opener, _ = self.collect(script, argv=['--max-calls', '16'])
        self.assertEqual((info['feeds']['events'], info['collection_status']), ({'state': 'complete', 'pages': 3}, 'complete'))
        self.assertIn('cursor=p3', opener.requests[3].full_url)

    def assert_truncated(self, script, reason):
        _, info, _, _ = self.collect(script, argv=['--max-calls', '16'])
        self.assertEqual(info['truncated'], [{'feed': 'events', 'reason': reason}])
        self.assertEqual(info['collection_status'], 'partial')

    def test_has_more_without_cursor(self):
        self.assert_truncated([empty_feed(), Resp({'data': [], 'meta': {'pagination': {'has_more': True}}})], 'missing_cursor')

    def test_missing_pagination_metadata(self):
        self.assert_truncated([empty_feed(), Resp({'data': []})], 'pagination_unknown')

    def test_repeated_cursor(self):
        self.assert_truncated([empty_feed(), Resp(page([], True, 'p2')), Resp(page([], True, 'p2'))], 'repeated_cursor')

    def test_error_on_second_page(self):
        self.assert_truncated([empty_feed(), Resp(page([], True, 'p2')), urllib.error.URLError('x')], 'network_error')


class QuotaTests(CollectionCase):
    def test_no_call_after_the_reserve_is_reached(self):
        headers = {'X-RateLimit-Remaining': '20', 'X-RateLimit-Limit': '100', 'X-RateLimit-Reset': '1798761600'}
        code, info, opener, _ = self.collect([Resp(page([]), headers=headers)])
        self.assertEqual((code, len(opener.requests), info['collection_status']), (0, 1, 'partial'))
        self.assertEqual(info['feeds']['events'], {'state': 'not_requested', 'pages': 0, 'reason': 'quota_reserve'})
        self.assertEqual(info['quota'], {'remaining': 20, 'limit': 100, 'reset': 1798761600, 'reserve': 20})

    def test_reserve_stops_cards_and_can_be_lowered(self):
        def script():
            return [empty_feed(), Resp(page([E812]), headers={'X-RateLimit-Remaining': '5'}), Resp(card(bout(1, 'A', 'B')))]
        _, info, opener, _ = self.collect(script())
        self.assertEqual((len(opener.requests), info['card_states']['812']), (2, {'state': 'not_requested', 'reason': 'quota_reserve'}))
        _, info, opener, _ = self.collect(script(), argv=['--quota-reserve', '0'])
        self.assertEqual((len(opener.requests), info['card_states']['812']), (3, {'state': 'fetched'}))

    def test_quota_header_on_errors_blocks_the_retry(self):
        opener = FakeOpener([http_error(500, {'X-RateLimit-Remaining': '3'}), empty_feed()])
        client = Client(KEY, opener=opener, sleep=lambda s: None)
        with self.assertRaises(Exception) as caught:
            client.get('/v1/events')
        self.assertEqual((caught.exception.code, len(opener.requests)), ('server_error', 1))
        with self.assertRaises(QuotaReserveReached):
            client.get('/v1/events')

    def test_budget_exhausted_during_retry_is_not_fatal(self):
        code, info, _, _ = self.collect([empty_feed(), Resp(page([E812])), http_error(500)], argv=['--max-calls', '3'])
        self.assertEqual((code, info['card_states']['812']), (0, {'state': 'error', 'reason': 'server_error'}))


class CardAndNotModifiedTests(CollectionCase):
    def test_all_admitted_cards_are_read_within_the_cap(self):
        events = [ev(i, title='UFC %d' % i, starts='2027-02-%02dT03:00:00Z' % i) for i in range(1, 11)]
        script = [empty_feed(), Resp(page(events))] + [Resp(card(bout(i, 'A%d' % i, 'B%d' % i))) for i in range(1, 11)]
        _, info, opener, _ = self.collect(script, argv=['--max-calls', '16'])
        self.assertEqual((len(opener.requests), info['cards_not_fetched'], info['collection_status']), (12, [], 'complete'))

    def test_card_states_are_distinct(self):
        script = [empty_feed(), Resp(page([ev(i, title='UFC %d' % i, starts='2027-02-0%dT03:00:00Z' % i) for i in (1, 2, 3, 4)])),
                  Resp(card()), Resp({'data': {}}), urllib.error.URLError('x')]
        _, info, _, _ = self.collect(script, argv=['--max-calls', '5'])
        self.assertEqual(sorted(s['state'] for s in info['card_states'].values()), ['empty', 'error', 'not_requested', 'unreadable'])
        self.assertEqual(info['collection_status'], 'partial')

    def test_past_and_closed_events_do_not_prevent_complete(self):
        _, info, opener, _ = self.collect([empty_feed(), Resp(page([ev(1, status='cancelled')]))])
        self.assertEqual(info['card_states']['1'], {'state': 'not_requested', 'reason': 'closed_or_past'})
        self.assertEqual((info['collection_status'], len(opener.requests)), ('complete', 2))

    def test_304_is_unchanged_neither_empty_nor_an_error(self):
        opener = FakeOpener([http_error(304)])
        self.assertIs(Client(KEY, opener=opener, sleep=lambda s: None).get('/v1/events'), NOT_MODIFIED)
        code, info, _, _ = self.collect([http_error(304), http_error(304)])
        self.assertEqual((code, info['collection_status'], info['errors']), (0, 'partial', []))
        self.assertEqual({f['state'] for f in info['feeds'].values()}, {'not_modified'})
        _, info, opener, _ = self.collect([empty_feed(), Resp(page([E812])), http_error(304)])
        self.assertEqual((info['card_states']['812'], info['collection_status']), ({'state': 'not_modified'}, 'partial'))
        self.assertEqual(paths(opener)[-1], '/v1/events/812')

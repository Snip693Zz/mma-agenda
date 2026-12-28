import urllib.error
import urllib.request

from sources.ufcalendar import client as api
from sources.ufcalendar.client import ApiError, BudgetExceeded, Client
from sources.ufcalendar.tests.support import KEY, FakeOpener, OfflineCase, Resp, http_error, page


def make(script, max_calls=4, sleeps=None):
    opener = FakeOpener(script)
    return Client(KEY, max_calls, opener=opener, sleep=(sleeps.append if sleeps is not None else (lambda s: None))), opener


class ClientTests(OfflineCase):
    def test_network_is_blocked_in_tests(self):
        with self.assertRaises(OSError):
            __import__('socket').getaddrinfo('api.ufcalendar.com', 443)
        client = Client(KEY)
        with self.assertRaises(ApiError) as caught:
            client.get('/v1/events')
        self.assertEqual(caught.exception.code, 'network_error')
        self.assertEqual(len(client.calls), 1)
        self.assertNotIn(KEY, caught.exception.message)

    def test_hard_cap_of_four_calls(self):
        client, opener = make([Resp(page([])) for _ in range(6)])
        for _ in range(4):
            client.get('/v1/events')
        with self.assertRaises(BudgetExceeded):
            client.get('/v1/events')
        self.assertEqual(len(opener.requests), 4)
        self.assertEqual(len(client.calls), 4)

    def test_cap_defaults_to_four_and_cannot_exceed_sixteen(self):
        self.assertEqual((Client(KEY).max_calls, Client(KEY, 16).max_calls), (4, 16))
        for value in (0, 17, 100):
            with self.assertRaises(ValueError):
                Client(KEY, value)

    def test_429_is_not_retried(self):
        client, opener = make([http_error(429, {'Retry-After': '30'}), Resp(page([]))])
        with self.assertRaises(ApiError) as caught:
            client.get('/v1/events')
        self.assertEqual((caught.exception.code, caught.exception.retry_after), ('rate_limited', '30'))
        self.assertEqual(len(opener.requests), 1)

    def test_401_and_403_are_not_retried(self):
        for status, code in ((401, 'unauthorized'), (403, 'forbidden')):
            client, opener = make([http_error(status), Resp(page([]))])
            with self.assertRaises(ApiError) as caught:
                client.get('/v1/events')
            self.assertEqual(caught.exception.code, code)
            self.assertEqual(len(opener.requests), 1)

    def test_server_error_is_retried_once_and_counts(self):
        client, opener = make([http_error(500), http_error(502), Resp(page([]))])
        with self.assertRaises(ApiError) as caught:
            client.get('/v1/events')
        self.assertEqual(caught.exception.code, 'server_error')
        self.assertEqual((len(opener.requests), len(client.calls)), (2, 2))
        client, opener = make([http_error(503), Resp(page([]))])
        self.assertEqual(client.get('/v1/events')['data'], [])
        self.assertEqual(len(client.calls), 2)

    def test_redirect_is_not_followed(self):
        self.assertIsNone(api._NoRedirect().redirect_request(None, None, 308, 'x', {}, 'https://elsewhere.example/'))
        client, opener = make([http_error(308, {'Location': 'https://elsewhere.example/'})])
        with self.assertRaises(ApiError) as caught:
            client.get('/v1/events/old-slug')
        self.assertEqual(caught.exception.code, 'redirect_not_followed')
        self.assertEqual(len(opener.requests), 1)

    def test_invalid_responses(self):
        for body, code in ((b'<html>', 'invalid_json'), (b'[]', 'invalid_response'), (bytes([255, 254]), 'invalid_json')):
            client, _ = make([Resp(body)])
            with self.assertRaises(ApiError) as caught:
                client.get('/v1/events')
            self.assertEqual(caught.exception.code, code)

    def test_calls_are_spaced(self):
        sleeps = []
        client, _ = make([Resp(page([])) for _ in range(3)], sleeps=sleeps)
        for _ in range(3):
            client.get('/v1/events')
        self.assertEqual(len(sleeps), 2)
        self.assertTrue(all(s >= 6.0 for s in sleeps))

    def test_key_only_in_authorization_header(self):
        client, opener = make([Resp(page([]))])
        client.get('/v1/changes', {'since': '2026-12-16', 'limit': 100, 'cursor': None})
        request = opener.requests[0]
        self.assertEqual(request.get_header('Authorization'), 'Bearer ' + KEY)
        self.assertNotIn(KEY, request.full_url)
        self.assertEqual(request.full_url, 'https://api.ufcalendar.com/v1/changes?since=2026-12-16&limit=100')
        self.assertNotIn(KEY, repr(client.calls))

    def test_error_text_is_scrubbed(self):
        client, _ = make([urllib.error.URLError('échec %s' % KEY)])
        with self.assertRaises(ApiError) as caught:
            client.get('/v1/events')
        self.assertNotIn(KEY, caught.exception.message)

    def test_quota_header_is_recorded_and_paths_are_checked(self):
        client, _ = make([Resp(page([]), headers={'X-RateLimit-Remaining': '42'})])
        client.get('/v1/events')
        self.assertEqual(client.calls[0]['quota_remaining'], 42)
        for path in ('/etc/passwd', '/v1/../x', '/v1/events?org=ufc'):
            with self.assertRaises(ApiError):
                client.get(path)
        self.assertEqual(len(client.calls), 1)

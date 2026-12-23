'''Client REST UFCalendar : lecture seule, plafond d'appels dur, aucune redirection suivie.'''
import json
import time
import urllib.error
import urllib.parse
import urllib.request

HOST = 'api.ufcalendar.com'
BASE = 'https://' + HOST
MAX_CALLS = 4
MIN_INTERVAL = 7.0
USER_AGENT = 'MMAAgendaUFCalendarPilot/0.1 (+https://github.com/Snip693Zz/mma-agenda)'
ERROR_CODES = {401: 'unauthorized', 403: 'forbidden', 429: 'rate_limited'}


class ApiError(Exception):
    def __init__(self, code, status=None, message='', retry_after=None):
        super().__init__(code)
        self.code, self.status, self.message, self.retry_after = code, status, message, retry_after


class BudgetExceeded(ApiError):
    def __init__(self):
        super().__init__('call_budget_exhausted')


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def _lower(headers):
    try:
        return {str(k).lower(): v for k, v in headers.items()}
    except AttributeError:
        return {}


class Client:
    '''Chaque tentative HTTP compte comme un appel, nouvelle tentative et pagination comprises.'''

    def __init__(self, key, max_calls=MAX_CALLS, opener=None, sleep=time.sleep, clock=time.monotonic, timeout=20):
        if not key:
            raise ApiError('missing_api_key')
        if not isinstance(max_calls, int) or not 1 <= max_calls <= MAX_CALLS:
            raise ValueError('max_calls doit être compris entre 1 et %d' % MAX_CALLS)
        self._key, self.max_calls, self.timeout = key, max_calls, timeout
        self._opener = opener or urllib.request.build_opener(_NoRedirect)
        self._sleep, self._clock, self._last = sleep, clock, None
        self.calls = []

    @property
    def remaining_calls(self):
        return self.max_calls - len(self.calls)

    def scrub(self, text):
        return str(text).replace(self._key, '[clé masquée]')[:300]

    def _pace(self):
        if self._last is not None:
            wait = MIN_INTERVAL - (self._clock() - self._last)
            if wait > 0:
                self._sleep(wait)
        self._last = self._clock()

    def _send(self, url):
        request = urllib.request.Request(url, headers={'Authorization': 'Bearer ' + self._key, 'Accept': 'application/json', 'User-Agent': USER_AGENT})
        try:
            with self._opener.open(request, timeout=self.timeout) as response:
                return response.status, _lower(response.headers), response.read(2_000_001)
        except urllib.error.HTTPError as error:
            headers = _lower(error.headers)
            if 300 <= error.code < 400:
                code = 'redirect_not_followed'
            else:
                code = ERROR_CODES.get(error.code, 'server_error' if error.code >= 500 else 'http_error')
            raise ApiError(code, error.code, '', headers.get('retry-after'))
        except (urllib.error.URLError, TimeoutError, OSError) as error:
            raise ApiError('network_error', None, self.scrub(error))

    def get(self, path, params=None):
        if not path.startswith('/v1/') or '..' in path or '?' in path:
            raise ApiError('invalid_path')
        clean = {k: v for k, v in (params or {}).items() if v not in (None, '')}
        url = BASE + path + ('?' + urllib.parse.urlencode(clean) if clean else '')
        retried = False
        while True:
            if self.remaining_calls <= 0:
                raise BudgetExceeded()
            self._pace()
            entry = {'method': 'GET', 'path': path, 'params': clean, 'status': None}
            self.calls.append(entry)
            try:
                status, headers, body = self._send(url)
            except ApiError as error:
                entry['status'], entry['error'] = error.status, error.code
                if error.code == 'server_error' and not retried:
                    retried = True
                    continue
                raise
            entry['status'] = status
            remaining = headers.get('x-ratelimit-remaining')
            if remaining is not None and str(remaining).isdigit():
                entry['quota_remaining'] = int(remaining)
            if len(body) > 2_000_000:
                entry['error'] = 'response_too_large'
                raise ApiError('response_too_large', status)
            try:
                payload = json.loads(body.decode('utf-8'))
            except (ValueError, UnicodeDecodeError):
                entry['error'] = 'invalid_json'
                raise ApiError('invalid_json', status)
            if not isinstance(payload, dict):
                entry['error'] = 'invalid_response'
                raise ApiError('invalid_response', status)
            return payload

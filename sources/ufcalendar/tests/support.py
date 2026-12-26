'''Outils de test : réseau bloqué, réponses HTTP simulées et données entièrement synthétiques.'''
import io
import json
import socket
import unittest
import urllib.error
from unittest import mock

KEY = 'TESTKEY-ufc-9f3a1c-NOT-A-REAL-KEY'


class OfflineCase(unittest.TestCase):
    def setUp(self):
        for target, name in ((socket, 'getaddrinfo'), (socket, 'create_connection'), (socket.socket, 'connect')):
            patcher = mock.patch.object(target, name, side_effect=OSError('réseau bloqué par les tests'))
            patcher.start()
            self.addCleanup(patcher.stop)


class Resp:
    def __init__(self, body, status=200, headers=None):
        self.status, self.headers = status, headers or {}
        self._body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def read(self, size=-1):
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


class FakeOpener:
    def __init__(self, script):
        self.script, self.requests = list(script), []

    def open(self, request, timeout=None):
        self.requests.append(request)
        if not self.script:
            raise AssertionError('appel non prévu : ' + request.full_url)
        item = self.script.pop(0)
        if isinstance(item, BaseException):
            raise item
        return item


def http_error(code, headers=None, body=b'{}'):
    return urllib.error.HTTPError('https://api.ufcalendar.com/v1/x', code, 'erreur', headers or {}, io.BytesIO(body))


def ev(i, org='ufc', title=None, starts='2027-01-17T03:00:00.000Z', tz='America/New_York', status='scheduled', **extra):
    event = {'id': i, 'slug': 'evt-%s' % i, 'title': title or 'UFC Fixture %s' % (i,), 'org': org, 'sport': 'mma', 'starts_at': starts, 'tz': tz, 'status': status}
    event.update(extra)
    return event


def page(items, more=False, cursor=None):
    return {'data': items, 'meta': {'pagination': {'next_cursor': cursor, 'has_more': more}}}


def ch(n, kind, event_id, org='ufc', at='2026-12-22T10:00:00Z', **extra):
    event = {'id': event_id, 'org': org, 'title': 'UFC Synthetic Event', 'slug': 'synthetic-event', 'starts_at': '2027-01-17T03:00:00Z'}
    entry = {'id': n, 'kind': kind, 'event': event, 'observed_at': at, 'before': None, 'after': None}
    if kind == 'fighter-merged':
        entry['after'] = {'merged_from_id': extra.pop('before', None), 'merged_into_id': extra.pop('after', None)}
    elif kind in ('fight-cancelled', 'fight-reinstated'):
        fid = extra.pop('fight_id', None)
        entry['before'] = {'fight_id': fid, 'status': 'scheduled' if kind == 'fight-cancelled' else 'cancelled'}
        entry['after'] = None if kind == 'fight-cancelled' else {'fight_id': fid, 'status': 'announced'}
    entry.update(extra)
    return entry


def bout(i, a, b, **extra):
    row = {'id': i, 'ordering': i, 'card_section': 'main', 'status': 'confirmed', 'sport': 'mma',
           'is_main': i == 1, 'weight_class': 'Lightweight', 'scheduled_rounds': 3,
           'fighter_a': {'id': 'f%s' % i + 'a', 'name': a}, 'fighter_b': {'id': 'f%s' % i + 'b', 'name': b}}
    if 'order' in extra:
        extra['ordering'] = extra.pop('order')
    if 'section' in extra:
        extra['card_section'] = extra.pop('section')
    row.update(extra)
    return row


def card(*rows):
    return {'data': {'id': 0, 'card': list(rows)}}


BASELINE = {'events': [{'id': 'ufc-320', 'org': 'UFC', 'title': 'UFC 320', 'date': '2027-01-16', 'place': 'Las Vegas',
                        'cards': [{'name': 'Carte principale', 'fights': [['Alex Pereira', 'Jiri Prochazka']]}]}]}

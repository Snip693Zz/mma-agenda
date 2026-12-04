import types
import unittest

from collector.pfl_news_refresh import (LISTING_URL, extract_news_links, fetch_html, html_to_text,
                                        match_events, run_refresh)

URL = 'https://pflmma.com/news/pfl-lyon-full-card-confirmed-for-december-19-at-ldlc-arena'
LISTING = ('<a href="/news/pfl-lyon-full-card-confirmed-for-december-19-at-ldlc-arena">x</a>'
           '<a href="https://pflmma.com/news/complete-pfl-dubai-results">r</a>'
           '<a href="/news/pfl-lyon-full-card-confirmed-for-december-19-at-ldlc-arena/">dup</a>'
           '<a href="https://evil.example/news/fake-card">e</a>')
PAGE = (
    '<html><body><h1>PFL LYON FULL CARD</h1><p>In a 3-fight card, the main event.</p>'
    '<p><strong>Completed PFL Lyon Main Card:</strong><br>LDLC Arena<br>9:00 pm CET | 3:00 pm ET</p>'
    '<p><em>Bantamweight (135 lbs) World Title Main Event:</em> <strong>#3-Taylor Lapilus</strong> (25-4) '
    'vs. <strong>#1-Mitch McKee</strong> (11-0)<br><em>Middleweight Co-Main Event:</em> '
    '<strong>#5-Boris Atangana</strong> (9-0) vs.</p><p><strong>#4-Bryan Battle </strong>(13-3)</p>'
    '<p><strong>Completed PFL Lyon Preliminary Card:</strong><br>5:00 pm CET | 11:00 am ET</p>'
    '<p><em>Bantamweight (135 lbs) Bout:</em> <strong>Ciar\u00e1n Clarke</strong> (10-1) vs. '
    '<strong>Gocha Shainidze</strong> (10-0)</p><p>Saturday, December 19</p>'
    '<script>var x = "Completed PFL";</script></body></html>')
OTHER = '<html><body><p>COMPLETE PFL DUBAI RESULTS</p></body></html>'
EVENTS = [{'org': 'PFL', 'id': 'pfl-lyon', 'title': 'PFL Lyon', 'event_date': '2026-12-19'}]


class Query:
    def __init__(self, rows):
        self.rows = rows

    def select(self, *_):
        return self

    def eq(self, key, value):
        self.rows = [r for r in self.rows if r.get(key) == value]
        return self

    def gte(self, key, value):
        self.rows = [r for r in self.rows if r.get(key) >= value]
        return self

    def execute(self):
        return types.SimpleNamespace(data=self.rows)


class Client:
    def __init__(self, tables):
        self.tables = tables

    def table(self, name):
        return Query(list(self.tables[name]))


def tables(prelim=True, events=EVENTS):
    fights = [
        {'event_id': 'pfl-lyon', 'card_position': 1, 'position': 0, 'fighter_a': 'Taylor Lapilus', 'fighter_b': 'Mitch McKee'},
        {'event_id': 'pfl-lyon', 'card_position': 1, 'position': 1, 'fighter_a': 'Boris Atangana', 'fighter_b': 'Bryan Battle'},
    ]
    if prelim:
        fights.append({'event_id': 'pfl-lyon', 'card_position': 0, 'position': 0,
                       'fighter_a': 'Ciar\u00e1n Clarke', 'fighter_b': 'Gocha Shainidze'})
    cards = [
        {'event_id': 'pfl-lyon', 'position': 0, 'start_at': '2026-12-19 16:00:00+00', 'is_active': True},
        {'event_id': 'pfl-lyon', 'position': 1, 'start_at': '2026-12-19 20:00:00+00', 'is_active': True},
        {'event_id': 'pfl-lyon', 'position': 2, 'start_at': None, 'is_active': False},
    ]
    return {'events': events, 'event_cards': cards, 'fights': fights}


def fetcher(pages):
    def fetch(url):
        if url not in pages:
            raise ValueError('absent')
        return pages[url]
    return fetch


def run(client, pages):
    return run_refresh(client, fetcher=fetcher(pages), today='2026-12-04', pause=lambda s: None)


class NewsRefreshTests(unittest.TestCase):
    def test_no_change_when_database_matches(self):
        report = run(Client(tables()), {LISTING_URL: LISTING, URL: PAGE,
                                        'https://pflmma.com/news/complete-pfl-dubai-results': OTHER})
        self.assertEqual(report['summary']['by_status'], {'no_change': 1})
        self.assertFalse(report['database_writes'])
        self.assertFalse(report['automatic_publication'])

    def test_missing_fight_is_planned(self):
        report = run(Client(tables(prelim=False)), {LISTING_URL: LISTING, URL: PAGE})
        item = report['items'][0]
        self.assertEqual((item['status'], item['plan']['fights_changed']), ('apply', 1))
        self.assertEqual(len(item['source_sha256']), 64)

    def test_event_with_other_date_is_blocked(self):
        other = [dict(EVENTS[0], event_date='2026-12-20')]
        report = run(Client(tables(events=other)), {LISTING_URL: LISTING, URL: PAGE})
        self.assertEqual((report['items'][0]['status'], report['items'][0]['reason']), ('blocked', 'event_match_0'))

    def test_non_card_article_is_ignored(self):
        links = '<a href="/news/some-card-recap">r</a>'
        report = run(Client(tables()), {LISTING_URL: links, 'https://pflmma.com/news/some-card-recap': OTHER})
        self.assertEqual(report['items'][0]['status'], 'not_a_card_release')

    def test_fetch_error_is_reported(self):
        report = run(Client(tables()), {LISTING_URL: LISTING})
        self.assertEqual(report['summary']['fetch_errors'], 1)

    def test_links_are_official_card_articles_only(self):
        self.assertEqual(extract_news_links(LISTING), [URL])

    def test_html_to_text_ignores_scripts_and_keeps_bold(self):
        text = html_to_text(PAGE)
        self.assertIn('**#3-Taylor Lapilus**', text)
        self.assertNotIn('var x', text)

    def test_match_requires_slug_and_date(self):
        self.assertEqual(len(match_events('December 19', URL, EVENTS)), 1)
        self.assertEqual(match_events('December 19', 'https://pflmma.com/news/pfl-dubai-card', EVENTS), [])

    def test_fetch_rejects_foreign_host(self):
        with self.assertRaises(ValueError):
            fetch_html('https://evil.example/news/pfl-card')
        with self.assertRaises(ValueError):
            fetch_html('http://pflmma.com/news/pfl-card')


if __name__ == '__main__':
    unittest.main()

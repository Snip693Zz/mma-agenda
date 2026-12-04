import unittest

from collector.pfl_news_refresh import CARD_MARK, LISTING_URL
from collector.test_pfl_news_refresh import OTHER, Client, run, tables

DUBAI_URL = 'https://pflmma.com/news/pfl-dubai-full-card-confirmed-for-december-24'
DUBAI_EVENTS = [{'org': 'PFL', 'id': 'pfl-dubai', 'title': 'PFL Dubai', 'event_date': '2026-12-24'}]
DUBAI_PAGE = ('<html><body><p><strong>Completed <em>PFL Dubai</em> card:</strong><br>10:00 pm GST</p>'
              '<p>Saturday, December 24</p></body></html>')
LISTING = '<a href="/news/pfl-dubai-full-card-confirmed-for-december-24">x</a>'


class CardMarkerTests(unittest.TestCase):
    def test_marker_tolerates_italic_markers(self):
        self.assertTrue(CARD_MARK.search('**Completed *PFL Dubai* card:**'))
        self.assertTrue(CARD_MARK.search('**Completed PFL Lyon Main Card:**'))
        self.assertFalse(CARD_MARK.search('COMPLETE PFL DUBAI RESULTS'))

    def test_italic_marker_is_recognised_then_blocked_by_parser(self):
        client = Client(tables(events=DUBAI_EVENTS))
        report = run(client, {LISTING_URL: LISTING, DUBAI_URL: DUBAI_PAGE})
        item = report['items'][0]
        self.assertEqual((item['status'], item['reason']), ('blocked', 'missing_section_time_or_fights'))

    def test_full_card_slug_without_marker_is_flagged(self):
        report = run(Client(tables()), {LISTING_URL: LISTING, DUBAI_URL: OTHER})
        item = report['items'][0]
        self.assertEqual((item['status'], item['reason']), ('unrecognized_card_release', 'no_card_section_marker'))


if __name__ == '__main__':
    unittest.main()

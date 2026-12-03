import unittest
from collector.pfl_press_release import parse_full_card, validate_news_url

URL = 'https://pflmma.com/news/pfl-lyon-full-card-confirmed-for-december-19-at-ldlc-arena'
MAIN = """In a 2-fight card, the main event.
**Completed PFL Lyon Main Card:**
9:00 pm CET | 3:00 pm ET
*Bantamweight (135 lbs) World Title Main Event:* **#3-Taylor Lapilus** (25-4) vs. **#1-Mitch McKee** (11-0)
*Middleweight (185 lbs) Co-Main Event:* **#5-Boris Atangana** (9-0) vs.

**#4-Bryan Battle** (13-3)
"""
PRELIM = """**Completed PFL Lyon Preliminary Card:**
5:00 pm CET | 11:00 am ET
*Bantamweight (135 lbs) Bout:* **Ciar\u00e1n Clarke** (10-1) vs. **Gocha Shainidze** (10-0)
"""


class PressReleaseTests(unittest.TestCase):
    def test_full_card_with_wrapped_line_and_times(self):
        text = MAIN.replace('2-fight', '3-fight') + PRELIM
        result = parse_full_card(text, URL)
        self.assertEqual(result['status'], 'card_confirmed')
        self.assertEqual([(s['kind'], s['start_local'], len(s['fights'])) for s in result['sections']],
                         [('main', '21:00', 2), ('preliminary', '17:00', 1)])
        self.assertEqual(result['sections'][0]['fights'][1]['fighter_b'], 'Bryan Battle')
        self.assertFalse(result['database_writes'])
        self.assertFalse(result['automatic_publication'])

    def test_count_mismatch_needs_review(self):
        result = parse_full_card(MAIN + PRELIM, URL)
        self.assertEqual((result['status'], result['reason']), ('review_required', 'announced_count_mismatch'))

    def test_missing_announced_count_needs_review(self):
        text = (MAIN + PRELIM).replace('In a 2-fight card', 'The card')
        self.assertEqual(parse_full_card(text, URL)['reason'], 'announced_count_mismatch')

    def test_section_without_time_needs_review(self):
        text = (MAIN + PRELIM).replace('5:00 pm CET | 11:00 am ET', 'TBA')
        self.assertEqual(parse_full_card(text, URL)['reason'], 'missing_section_time_or_fights')

    def test_duplicate_fight_needs_review(self):
        text = (MAIN + PRELIM).replace('2-fight', '3-fight') + '*Bantamweight (135 lbs) Bout:* **Gocha Shainidze** (10-0) vs. **Ciar\u00e1n Clarke** (10-1)\n'
        self.assertEqual(parse_full_card(text, URL)['reason'], 'duplicate_fight')

    def test_ambiguous_bout_line_needs_review(self):
        text = (MAIN + PRELIM).replace('**#1-Mitch McKee** (11-0)', 'TBA')
        self.assertEqual(parse_full_card(text, URL)['reason'], 'ambiguous_bout_line')

    def test_rejects_non_official_url(self):
        for url in ('https://example.com/news/x', 'http://pflmma.com/news/x', 'https://pflmma.com/event/x',
                    'https://pflmma.com/news/x?a=1'):
            with self.assertRaises(ValueError):
                validate_news_url(url)


if __name__ == '__main__':
    unittest.main()

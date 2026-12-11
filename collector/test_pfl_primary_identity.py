"""Synthetic identity regression tests, with no network or database."""
import unittest
from copy import deepcopy
from pfl_reconciliation import extract_event_date, extract_event_identity, reconcile_event

EVENT = dict(id='test', title='PFL Lyon', date='2026-12-19', url='https://pflmma.com/event/test', official=True)
TAIL = '<p>Fight Card</p><p>19 décembre 2026</p><div>Alpha Test vs. Beta Test</div>'
STRUCTURAL_CARD = ('<div id="fight_card_component"><div class="matchupRow">'
                   '<p>Alpha Test vs. Beta Test</p>'
                   '<a href="/fighter/alpha-test">Alpha Test</a>'
                   '<a href="/fighter/beta-test">Beta Test</a>'
                   '</div></div>')
KIGALI_EVENT = dict(id='kigali', title='PFL Africa: Kigali', date='2026-12-12',
                    url='https://pflmma.com/event/pfl-africa-kigali-2026', official=True)
# Reduced, sanitized reproduction of the actual 11 December discovery HTML:
# no H1, an H2 without the colon, matching OG/document titles with the colon,
# a second dated H2, and an unrelated countdown H3 ("PFL Lyon").
KIGALI_PAGE_SHAPE = (
    '<html><head><title>PFL Africa: Kigali | Professional Fighters League</title>'
    '<meta property="og:title" content="PFL Africa: Kigali | Professional Fighters League">'
    '</head><body><h2>PFL Africa Kigali</h2>'
    '<h2>PFL Africa Kigali | SAT DEC 12</h2>'
    '<section class="countdown"><h3>PFL Lyon</h3></section></body></html>'
)


class PrimaryIdentityTests(unittest.TestCase):
    def test_unique_matching_heading(self):
        self.assertTrue(extract_event_identity('<main><h1>PFL <span>Lyon</span></h1>' + TAIL + '</main>', EVENT))

    def test_legacy_fragment_still_supported(self):
        self.assertTrue(extract_event_identity('<h1>  pfl   LYON </h1>' + TAIL, EVENT))

    def test_og_title_identity_without_h1(self):
        html = '<meta property="og:title" content="PFL Lyon">' + TAIL
        self.assertTrue(extract_event_identity(html, EVENT))

    def test_og_title_mismatch_without_h1_blocks(self):
        html = '<meta property="og:title" content="Other Event">' + TAIL
        self.assertFalse(extract_event_identity(html, EVENT))

    def test_og_title_prefix_match_without_h1(self):
        html = '<meta property="og:title" content="PFL">' + TAIL
        self.assertTrue(extract_event_identity(html, EVENT))

    def test_kigali_colon_mismatch_matches_discovery_page_shape(self):
        self.assertTrue(extract_event_identity(KIGALI_PAGE_SHAPE, KIGALI_EVENT))

    def test_punctuation_variants_are_separators(self):
        for title in (
            'PFL Africa: Kigali',
            'PFL Africa : Kigali',
            'PFL Africa — Kigali',
            'PFL Africa’ Kigali',
            'PFL Africa «Kigali»',
        ):
            with self.subTest(title=title):
                event = dict(KIGALI_EVENT, title=title)
                self.assertTrue(extract_event_identity('<h1>PFL Africa Kigali</h1>' + TAIL, event))

    def test_different_event_name_still_blocks(self):
        html = ('<meta property="og:title" content="PFL Africa Lagos">'
                '<h2>PFL Africa Lagos</h2>')
        self.assertFalse(extract_event_identity(html, KIGALI_EVENT))

    def test_og_title_conflict_blocks_matching_h2(self):
        html = ('<meta property="og:title" content="PFL Africa Lagos">'
                '<h2>PFL Africa Kigali</h2>')
        self.assertFalse(extract_event_identity(html, KIGALI_EVENT))

    def test_duplicate_h2_matches_after_normalization_are_ambiguous(self):
        html = ('<meta property="og:title" content="PFL Africa: Kigali">'
                '<h2>PFL Africa Kigali</h2><h2>PFL Africa: Kigali</h2>')
        self.assertFalse(extract_event_identity(html, KIGALI_EVENT))

    def test_single_word_pfl_h2_does_not_confirm_identity(self):
        event = dict(KIGALI_EVENT, title='PFL:')
        html = '<meta property="og:title" content="PFL"><h2>PFL</h2>'
        self.assertFalse(extract_event_identity(html, event))

    def test_same_event_name_with_wrong_year_still_requires_review(self):
        event = dict(EVENT)
        html = ('<main><h1>PFL Lyon</h1><p>19 décembre 2025</p>'
                + STRUCTURAL_CARD + '</main>')
        report = reconcile_event(event, [], html)
        self.assertTrue(extract_event_identity(html, event))
        self.assertEqual(extract_event_date(html), '2025-12-19')
        self.assertEqual(report['source_validation']['status'], 'review_required')
        self.assertEqual(report['source_validation']['reason'], 'event_date_mismatch')
        self.assertFalse(report['source_validation']['can_reconcile'])
        self.assertEqual(report['proposals'], [])

    def test_wrong_or_ambiguous_identity_blocks_reconciliation(self):
        cases = [
            ('<header>PFL Lyon</header><main><h1>Other Event</h1>' + TAIL + '</main>', '2026-12-19', 'event_identity_unverified'),
            ('<nav><h1>PFL Lyon</h1></nav>' + TAIL, None, 'missing_or_invalid_date'),
            ('<h1>PFL Lyon</h1><h1>Other Event</h1>' + TAIL, None, 'missing_or_invalid_date'),
            ('<main><h1>PFL Lyon</h1></main><main>' + TAIL + '</main>', None, 'missing_or_invalid_date'),
            ('<h1>PFL Lyon extra</h1>' + TAIL, '2026-12-19', 'event_identity_unverified'),
            ('<main><h1>PFL Lyon</h1>' + TAIL, None, 'missing_or_invalid_date'),
        ]
        for html, expected_date, expected_reason in cases:
            with self.subTest(html=html):
                self.assertFalse(extract_event_identity(html, EVENT))
                self.assertEqual(extract_event_date(html), expected_date)
                existing = [dict(fighter_a='Old A', fighter_b='Old B')]
                original = deepcopy(existing)
                report = reconcile_event(EVENT, existing, html)
                self.assertEqual(report['source_validation']['status'], 'review_required')
                self.assertFalse(report['source_validation']['can_reconcile'])
                self.assertFalse(report['source_validation']['auto_publishable'])
                self.assertEqual(report['source_validation']['reason'], expected_reason)
                self.assertEqual(report['proposals'], [])
                self.assertEqual(existing, original)

    def test_matching_date_in_distinct_primary_block_is_accepted(self):
        html = ('<main><h1>PFL Lyon</h1>'
                '<section><p>19 décembre 2026</p></section>'
                '<section>' + STRUCTURAL_CARD + '</section></main>')
        self.assertTrue(extract_event_identity(html, EVENT))
        self.assertEqual(extract_event_date(html), '2026-12-19')
        report = reconcile_event(EVENT, [], html)
        self.assertEqual(report['source_validation']['status'], 'parsed_candidate')
        self.assertTrue(report['source_validation']['can_reconcile'])
        self.assertEqual(len(report['proposals']), 1)


if __name__ == '__main__':
    unittest.main()

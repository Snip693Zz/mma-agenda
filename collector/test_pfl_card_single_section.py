import unittest

import pfl_card_sections as s

COMPONENT = '<div id="fight_card_component"><h2 id="main-tab">Fri, Dec 11 12:33 AM AST</h2></div>'
PAGE = '<html><body><h1>PFL MENA 12</h1><p>FRI DEC 11</p><p>5:00 PM AST</p>' + COMPONENT + '</body></html>'


class SingleCardTests(unittest.TestCase):
    def parse(self, page):
        return s.parse_card_sections(COMPONENT, 'https://pflmma.com/event/pflmena-12', '2026-12-11', page)

    def test_page_header_time_is_used_and_marked_probable(self):
        card = self.parse(PAGE)
        self.assertEqual(card['reason'], 'empty_section')
        section = card['sections'][0]
        self.assertEqual((section['name'], section['start_local'], section['tz']), ('Carte complète', '17:00', 'Asia/Riyadh'))
        self.assertEqual(section['start_at'], '2026-12-11T14:00:00+00:00')
        self.assertTrue(section['start_probable'])
        self.assertIn('start_time_probable', card['warnings'])

    def test_the_clock_inside_the_component_is_never_used(self):
        self.assertEqual(self.parse('<body>' + COMPONENT + '</body>')['reason'], 'section_time_missing')
        self.assertEqual(self.parse('')['reason'], 'section_time_missing')

    def test_first_header_time_is_kept_and_still_marked_probable(self):
        page = '<body><p>5:00 PM AST</p><p>6:00 PM AST</p>' + COMPONENT + '</body>'
        section = self.parse(page)['sections'][0]
        self.assertEqual(section['start_at'], '2026-12-11T14:00:00+00:00')
        self.assertTrue(section['start_probable'])

    def test_ast_stays_unknown_for_a_labelled_section(self):
        html = '<div id="fight_card_component"><h2 id="main-tab">Main Card: 6:00 PM AST</h2></div>'
        card = s.parse_card_sections(html, 'https://pflmma.com/event/x', '2026-12-11', PAGE)
        self.assertEqual(card['reason'], 'section_timezone_unknown')


if __name__ == '__main__':
    unittest.main()

import unittest

import pfl_card_create_report as r

REPORT = {'events': [{
    'event_id': 'ev', 'event_date': '2026-12-11', 'status': 'card_candidate', 'reason': '', 'row_count': 1,
    'warnings': [], 'headings': [],
    'sections': [{'name': 'Carte complète', 'position': 1, 'start_local': '17:00', 'tz': 'Asia/Riyadh',
                  'start_at': '2026-12-11T14:00:00+00:00', 'start_probable': True,
                  'fights': [{'position': 0, 'fighter_a': 'Badreddine Diani', 'fighter_b': 'Abdelkrim Zouad',
                              'record_a': '12-4-0', 'record_b': '9-2-0', 'nc_a': None, 'nc_b': None,
                              'weight_class': 'Welterweight Finals (170)',
                              'fighter_a_url': 'https://pflmma.com/mena-fighter/badreddine-diani',
                              'fighter_b_url': 'https://pflmma.com/mena-fighter/abdelkrim-zouad'}]}]}]}


class FighterUrlLogTests(unittest.TestCase):
    def test_fight_line_ends_with_both_fighter_page_urls(self):
        lines = r.log_lines(REPORT)
        self.assertIn('combats=1 heure_probable', lines[1])
        self.assertTrue(lines[2].endswith('| Welterweight Finals (170) | https://pflmma.com/mena-fighter/badreddine-diani | https://pflmma.com/mena-fighter/abdelkrim-zouad'))


if __name__ == '__main__':
    unittest.main()

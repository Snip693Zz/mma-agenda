import unittest

import pfl_card_create_report as r


def fight(position, a, b, rec_a, rec_b, nc_a=None, nc_b=None, weight='Welterweight (170)'):
    return {'position': position, 'fighter_a': a, 'fighter_b': b, 'record_a': rec_a, 'record_b': rec_b,
            'nc_a': nc_a, 'nc_b': nc_b, 'weight_class': weight}


REPORT = {'events': [
    {'event_id': 'ev-new', 'event_date': '2026-12-19', 'status': 'card_candidate', 'reason': '', 'row_count': 2,
     'warnings': ['no_preliminary_section'], 'headings': ['Sat, Dec 19 Main Card: 3:00 PM ET'],
     'sections': [{'name': 'Carte principale', 'position': 1, 'start_local': '15:00', 'tz': 'America/New_York',
                   'start_at': '2026-12-19T20:00:00+00:00',
                   'fights': [fight(0, 'Taylor Lapilus', 'Mitch McKee', '25-4-0', '11-0-0', weight='Bantamweight World Title (135)'),
                              fight(1, 'Boris Atangana', 'Bryan Battle', '20-1-0', None, nc_a=1)]}]},
    {'event_id': 'ev-block', 'event_date': '2026-12-20', 'status': 'blocked', 'reason': 'section_timezone_unknown',
     'row_count': 0, 'warnings': [], 'headings': ['Sat, Dec 20 Main Card: 6:00 PM AST'], 'sections': []},
]}


class LogLinesTests(unittest.TestCase):
    def test_candidate_is_described_section_by_section_and_fight_by_fight(self):
        text = '\n'.join(r.log_lines(REPORT))
        self.assertIn('EVENT ev-new 2026-12-19 status=card_candidate reason=- rows=2 warnings=no_preliminary_section', text)
        self.assertIn('  TITRE Sat, Dec 19 Main Card: 3:00 PM ET', text)
        self.assertIn('SECTION Carte principale position=1 15:00 America/New_York -> 2026-12-19T20:00:00+00:00 combats=2', text)
        self.assertIn('1. Taylor Lapilus (25-4-0) vs Mitch McKee (11-0-0) | Bantamweight World Title (135)', text)
        self.assertIn('2. Boris Atangana (20-1-0, 1 NC) vs Bryan Battle (?) | Welterweight (170)', text)

    def test_blocked_event_shows_reason_and_title(self):
        lines = r.log_lines(REPORT)
        self.assertIn('EVENT ev-block 2026-12-20 status=blocked reason=section_timezone_unknown rows=0 warnings=-', lines)
        self.assertIn('  TITRE Sat, Dec 20 Main Card: 6:00 PM AST', lines)

    def test_empty_report_gives_no_lines(self):
        self.assertEqual(r.log_lines({'events': []}), [])


if __name__ == '__main__':
    unittest.main()

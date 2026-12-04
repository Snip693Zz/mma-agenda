import copy
import unittest

from collector.pfl_card_refresh import plan_refresh
from collector.pfl_press_release import parse_full_card

URL = 'https://pflmma.com/news/pfl-dubai-full-card-confirmed-for-november-14-at-cocacola-arena'
DUBAI = '''The 15-fight card will be headlined by a title bout. PFL Dubai takes place at Coca-Cola Arena in Dubai, UAE.

**Completed *PFL Dubai* card:**
Coca-Cola Arena, Dubai, UAE
10:00 pm GST | 1:00 pm ET | 10:00 am PT | Saturday, November 14
ESPN App (U.S.) | STARZPLAY (MENA)
*PFL Heavyweight (265 lbs.) World Title Main Event:* C-**Vadim Nemkov** (20-2) vs. #3-**Sergei Bilostenniy** (15-4)
*Welterweight (170 lbs.) Co-Main Event:* #4-**Patrick Habirora** (9-0) vs.
#5-**Omar El Dafrawy** (16-6)
*Heavyweight (265 lbs.) Bout:* **Pouya Rahmani** (6-0) vs. #1-**Oleg Popov** (23-2)
*Welterweight (170 lbs.) Bout:* **Abubakar Nurmagomedov** (17-4-1) vs.
**David Martinez** (17-6)
*Bantamweight (135 lbs.) Bout:* #4-**Sergio Pettis** (25-8) vs. **Joji Goto** (21-9-1)
**Completed *PFL Dubai* Preliminary Card:**
6:00 pm GST | 9:00 am ET | 6:00 am PT | Saturday, November 14
ESPN App (U.S.) | STARZPLAY (MENA)
*Lightweight (155 lbs.) Bout:* **Shem Rock (** 12-3-1) vs. **Connor Hughes** (12-3)
*Bantamweight (135 lbs.) Bout:* **Lewis McGrillen** (13-2) vs. **Nawras Abzakh** (15-6)
*Featherweight (145 lbs.) Bout:* #8-**Asaël Adjoudj** (11-1) vs. **Movlid Khaybulaev** (23-0-1)
*Lightweight (155 lbs.) Bout:* #9-**Alexei Pergande** (8-0) vs.
**Akhmed Magomedov** (11-2)
*Featherweight (145 lbs.) Bout:* #10-**Khasan Magomedsharipov** (11-0) vs. #7-**Adam Borics** (20-4)
*Heavyweight (265 lbs.)
Bout:* #2-**Denis Goltsov** (37-9) vs. #6-**Maxwell Djantou Nana** (9-2)
*Welterweight (170 lbs.) Bout:* #7-**Ernesto Rodriguez** (11-2) vs. **Rhys McKee** (15-7-1)
*Light Heavyweight (205 lbs.) Bout:* **Khabib Nabiev** (12-0) vs. **Styve Ngono** (8-1)
*Welterweight (170 lbs.) Bout:* **Khamzat Abaev** (6-1) vs. **Leon Hill** (10-2)
*Women’s Strawweight (115 lbs.) Bout:* **Aleksandra Savicheva** (8-2) vs. **Jacinta Austin** (9-2)
**UPCOMING PFL SCHEDULE:**
'''
LYON = (
    'In a 2-fight card, PFL Lyon.\n'
    '**Completed PFL Lyon Main Card:**\n'
    '8:00 pm CET | 2:00 pm ET | 11:00 am PT | Saturday, December 19\n'
    '*Main Event:* **Fighter One** (10-0) vs. **Fighter Two** (9-1)\n'
    '**Completed PFL Lyon Preliminary Card:**\n'
    '4:00 pm CET | 10:00 am ET | 7:00 am PT | Saturday, December 19\n'
    '*Lightweight Bout:* **Fighter Three** (5-0) vs. **Fighter Four** (4-1)\n'
)


def cards(start_main, start_prelim):
    return [{'position': 1, 'start_at': start_main, 'is_active': True, 'fights': []},
            {'position': 0, 'start_at': start_prelim, 'is_active': True, 'fights': []}]


class TimezoneTests(unittest.TestCase):
    def test_dubai_card_is_parsed_with_gst(self):
        parsed = parse_full_card(DUBAI, URL)
        self.assertEqual(parsed['status'], 'card_confirmed')
        self.assertEqual(parsed['fights_total'], 15)
        self.assertEqual([(s['kind'], s['start_local'], s['tz'], len(s['fights'])) for s in parsed['sections']],
                         [('main', '22:00', 'Asia/Dubai', 5), ('preliminary', '18:00', 'Asia/Dubai', 10)])

    def test_dubai_times_convert_to_utc(self):
        plan = plan_refresh(parse_full_card(DUBAI, URL), 'pfl-dubai', '2026-11-14', cards(None, None))
        starts = {a['position']: a['start_at'] for a in plan['actions']}
        self.assertEqual(starts, {1: '2026-11-14T18:00:00+00:00', 0: '2026-11-14T14:00:00+00:00'})

    def test_lyon_keeps_paris_without_tz_key(self):
        parsed = parse_full_card(LYON, URL)
        self.assertEqual(parsed['status'], 'card_confirmed')
        self.assertTrue(all('tz' not in s for s in parsed['sections']))
        self.assertEqual([s['start_local'] for s in parsed['sections']], ['20:00', '16:00'])
        plan = plan_refresh(parsed, 'pfl-lyon', '2026-12-19', cards(None, None))
        starts = {a['position']: a['start_at'] for a in plan['actions']}
        self.assertEqual(starts, {1: '2026-12-19T19:00:00+00:00', 0: '2026-12-19T15:00:00+00:00'})

    def test_inconsistent_secondary_time_is_blocked(self):
        parsed = parse_full_card(DUBAI.replace('1:00 pm ET', '3:00 pm ET'), URL)
        plan = plan_refresh(parsed, 'pfl-dubai', '2026-11-14', cards(None, None))
        self.assertEqual((plan['status'], plan['reason']), ('blocked', 'timezone_mismatch'))

    def test_unknown_timezone_is_refused(self):
        parsed = parse_full_card(DUBAI.replace('10:00 pm GST', '10:00 pm CST'), URL)
        self.assertEqual((parsed['status'], parsed['reason']), ('review_required', 'unknown_timezone'))

    def test_gst_accepts_a_city_or_a_country_of_that_zone(self):
        city_only = DUBAI.replace(', UAE', '').replace('Dubai, UAE', 'Dubai')
        self.assertNotIn('UAE', city_only)
        self.assertEqual(parse_full_card(city_only, URL)['status'], 'card_confirmed')
        country_only = DUBAI.replace('Dubai', 'Venue')
        self.assertIn('UAE', country_only)
        self.assertEqual(parse_full_card(country_only, URL)['status'], 'card_confirmed')

    def test_gst_without_any_place_of_that_zone_is_refused(self):
        elsewhere = DUBAI.replace('Dubai', 'Venue').replace('UAE', 'Nowhere')
        parsed = parse_full_card(elsewhere, URL)
        self.assertEqual((parsed['status'], parsed['reason']), ('review_required', 'timezone_country_missing'))

    def test_unchanged_dubai_card_is_no_change(self):
        parsed = parse_full_card(DUBAI, URL)
        first = plan_refresh(parsed, 'pfl-dubai', '2026-11-14', cards(None, None))
        current = []
        for action in first['actions']:
            fights = [f for s in parsed['sections'] if {'main': 1, 'preliminary': 0}[s['kind']] == action['position']
                      for f in s['fights']]
            current.append({'position': action['position'], 'start_at': action['start_at'],
                            'is_active': True, 'fights': copy.deepcopy(fights)})
        again = plan_refresh(parsed, 'pfl-dubai', '2026-11-14', current)
        self.assertEqual(again['status'], 'no_change')


if __name__ == '__main__':
    unittest.main()

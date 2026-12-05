import unittest

import pfl_card_create_report as r
import pfl_card_sections as s

URL = 'https://pflmma.com/event/pfl-test'
A = ('taylor-lapilus', 'Taylor', 'Lapilus')
B = ('mitch-mckee', 'Mitch', 'McKee')
C = ('boris-atangana', 'Boris', 'Atangana')
D = ('bryan-battle', 'Bryan', 'Battle')
E = ('oualy-tandia', 'Oualy', 'Tandia')
F = ('alex-lohor', 'Alex', 'Lohor')


def row(n, a, b, weight='Welterweight (170)', rec_a='10-0-0', rec_b='9-1-0'):
    ua, ub = 'https://pflmma.com/fighter/' + a[0], 'https://pflmma.com/fighter/' + b[0]
    return (
        f'<div class="matchupRow" id="fightCardWrapper{n}">'
        f'<div class="row fightcard"><a href="{ua}"><img src="x.png"></a><h4 class="mb-0">{a[2]}</h4>'
        f'<a href="{ua}">MORE INFO</a><h5>{weight}</h5><h3>VS</h3><h4 class="mb-0">{b[2]}</h4>'
        f'<a href="{ub}">MORE INFO</a><a href="{ub}"><img src="y.png"></a></div>'
        f'<div class="row fightcard d-none"><h4>{a[1]}<br>{a[2]}</h4><a href="{ua}">MORE INFO</a><h3>VS</h3>'
        f'<h4>{b[1]}<br>{b[2]}</h4><a href="{ub}">MORE INFO</a>'
        f'<div class="row"><div class="col-3"><h6>{rec_a}</h6></div><div class="col-6"><h6>CAREER RECORD</h6></div>'
        f'<div class="col-3"><h6>{rec_b}</h6></div></div></div></div>')


def heading(tab, label, when, tz='ET'):
    return (f'<h2 class="fight-card-title" id="{tab}"><span class="lead">Sat, Dec 19<span class="card-date">'
            f'{label}: {when} {tz}</span></span><a href="#prelim-tab">View Early Card</a></h2>')


def component(*parts):
    return '<div id="fight_card_component"><style>.a{color:red}</style>' + ''.join(parts) + '</div>'


def full_card(**kwargs):
    return component(
        heading('main-tab', 'Main Card', '3:00 PM', kwargs.get('tz', 'ET')),
        row(1, A, B, 'Bantamweight World Title (135)', '25-4-0', '11-0-0'),
        row(2, C, D, 'Middleweight (185)', '20-1-0, 1 NC', '-'),
        heading('prelim-tab', 'Early Card', '11:00 AM', kwargs.get('tz', 'ET')),
        row(3, E, F))


class CardSectionTests(unittest.TestCase):
    def parse(self, html, date='2026-12-19'):
        return s.parse_card_sections(html, URL, date)

    def test_two_sections_with_times_names_and_records(self):
        card = self.parse(full_card())
        self.assertEqual((card['status'], card['reason']), ('card_candidate', ''))
        main, early = card['sections']
        self.assertEqual((main['position'], main['name'], main['start_at']), (1, 'Carte principale', '2026-12-19T20:00:00+00:00'))
        self.assertEqual((early['position'], early['name'], early['start_at']), (0, 'Early Card', '2026-12-19T16:00:00+00:00'))
        first = main['fights'][0]
        self.assertEqual((first['fighter_a'], first['fighter_b']), ('Taylor Lapilus', 'Mitch McKee'))
        self.assertEqual(first['weight_class'], 'Bantamweight World Title (135)')
        self.assertEqual((first['record_a'], first['record_b']), ('25-4-0', '11-0-0'))
        self.assertEqual((first['position'], first['card_position']), (0, 1))
        self.assertEqual([f['position'] for f in main['fights']], [0, 1])
        self.assertEqual(len(early['fights']), 1)
        self.assertEqual(card['row_count'], 3)

    def test_no_contest_suffix_and_missing_record(self):
        second = self.parse(full_card())['sections'][0]['fights'][1]
        self.assertEqual((second['record_a'], second['nc_a']), ('20-1-0', 1))
        self.assertEqual((second['record_b'], second['nc_b']), (None, None))

    def test_unknown_timezone_blocks_the_card(self):
        card = self.parse(full_card(tz='AST'))
        self.assertEqual((card['status'], card['reason']), ('blocked', 'section_timezone_unknown'))

    def test_row_before_any_section_is_blocked(self):
        card = self.parse(component(row(1, A, B)))
        self.assertEqual(card['reason'], 'row_before_section')

    def test_missing_component_is_blocked(self):
        self.assertEqual(self.parse('<div></div>')['reason'], 'component_missing_or_ambiguous')

    def test_invalid_event_date_is_blocked(self):
        self.assertEqual(self.parse(full_card(), date='bientot')['reason'], 'event_date_invalid')

    def test_identical_names_are_blocked(self):
        x, y = ('a-lee', 'Sam', 'Lee'), ('b-lee', 'Sam', 'Lee')
        card = self.parse(component(heading('main-tab', 'Main Card', '3:00 PM'), row(1, x, y)))
        self.assertEqual(card['reason'], 'duplicate_fighter_names')

    def test_same_fight_twice_is_blocked(self):
        card = self.parse(component(heading('main-tab', 'Main Card', '3:00 PM'), row(1, A, B), row(2, B, A)))
        self.assertEqual(card['reason'], 'duplicate_fight')

    def test_section_without_fights_is_blocked(self):
        card = self.parse(component(heading('main-tab', 'Main Card', '3:00 PM'), row(1, A, B), heading('prelim-tab', 'Early Card', '11:00 AM')))
        self.assertEqual(card['reason'], 'empty_section')

    def test_main_card_only_is_a_candidate_with_a_warning(self):
        card = self.parse(component(heading('main-tab', 'Main Card', '3:00 PM'), row(1, A, B)))
        self.assertEqual(card['status'], 'card_candidate')
        self.assertIn('no_preliminary_section', card['warnings'])


class ReportTests(unittest.TestCase):
    EVENTS = [
        {'id': 'ev-new', 'org': 'PFL', 'url': URL, 'official_card_url': '', 'event_date': '2026-12-19', 'official': True},
        {'id': 'ev-has', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-has', 'official_card_url': '', 'event_date': '2026-12-20', 'official': True},
        {'id': 'ev-past', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-past', 'official_card_url': '', 'event_date': '2026-11-01', 'official': True},
        {'id': 'ev-none', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-none', 'official_card_url': '', 'event_date': '2026-12-30', 'official': True},
        {'id': 'ev-ufc', 'org': 'UFC', 'url': 'https://pflmma.com/event/pfl-ufc', 'official_card_url': '', 'event_date': '2026-12-30', 'official': True},
    ]

    def discovery(self):
        card = full_card()
        return {'candidates': [{'source_url': URL, 'card_html': card},
                               {'source_url': 'https://pflmma.com/event/pfl-has', 'card_html': card}]}

    def build(self):
        return r.build_report(self.discovery(), self.EVENTS, ['ev-has'], '2026-12-05', '2026-12-05T10:00:00+00:00')

    def test_only_future_events_without_active_card_are_reported(self):
        report = self.build()
        self.assertEqual({e['event_id']: e['status'] for e in report['events']},
                         {'ev-new': 'card_candidate', 'ev-none': 'no_candidate'})
        self.assertEqual(report['summary'], {'events_without_card': 2, 'card_candidate': 1, 'blocked': 0, 'no_candidate': 1})

    def test_report_never_writes(self):
        report = self.build()
        self.assertIs(report['database_writes'], False)
        self.assertIs(report['automatic_publication'], False)

    def test_candidate_carries_sections_and_fights(self):
        entry = next(e for e in self.build()['events'] if e['event_id'] == 'ev-new')
        self.assertEqual([(x['position'], x['fights']) for x in entry['sections_summary']], [(1, 2), (0, 1)])
        self.assertEqual(entry['sections'][0]['fights'][0]['fighter_a'], 'Taylor Lapilus')

    def test_blocked_card_keeps_its_reason(self):
        discovery = {'candidates': [{'source_url': URL, 'card_html': full_card(tz='AST')}]}
        report = r.build_report(discovery, self.EVENTS, [], '2026-12-05', 'x')
        entry = next(e for e in report['events'] if e['event_id'] == 'ev-new')
        self.assertEqual((entry['status'], entry['reason']), ('blocked', 'section_timezone_unknown'))

    def test_duplicate_candidate_is_flagged_not_reparsed(self):
        discovery = {'candidates': self.discovery()['candidates'][:1] * 2}
        entry = next(e for e in r.build_report(discovery, self.EVENTS, [], '2026-12-05', 'x')['events'] if e['event_id'] == 'ev-new')
        self.assertIn('duplicate_candidate', entry['warnings'])


if __name__ == '__main__':
    unittest.main()

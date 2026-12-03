"""Tests de la garde de régression PFL."""
import unittest
from collector.pfl_regression_guard import find_regressions

EVENTS = [{'id': 'pfl-lyon', 'event_date': '2026-12-19'}]
CARDS = [{'event_id': 'pfl-lyon', 'position': 0, 'is_active': True},
         {'event_id': 'pfl-lyon', 'position': 2, 'is_active': False}]
FIGHTS = [{'event_id': 'pfl-lyon', 'card_position': 0}, {'event_id': 'pfl-lyon', 'card_position': 2}]
TODAY = '2026-12-04'


class RegressionGuardTests(unittest.TestCase):
    def test_empty_report_for_stored_card_fails(self):
        report = {'reports': [{'event_id': 'pfl-lyon', 'observed_fights': []}]}
        result = find_regressions(report, EVENTS, CARDS, FIGHTS, TODAY)
        self.assertEqual(result[0]['reason'], 'source_returned_no_fights')
        self.assertEqual(result[0]['stored_active_fights'], 1)

    def test_missing_event_fails(self):
        self.assertEqual(find_regressions({'reports': []}, EVENTS, CARDS, FIGHTS, TODAY)[0]['reason'], 'event_not_reported')

    def test_observed_fights_pass(self):
        report = {'reports': [{'event_id': 'pfl-lyon', 'observed_fights': [{'fighter_a': 'A', 'fighter_b': 'B'}]}]}
        self.assertEqual(find_regressions(report, EVENTS, CARDS, FIGHTS, TODAY), [])

    def test_past_event_ignored(self):
        self.assertEqual(find_regressions({'reports': []}, EVENTS, CARDS, FIGHTS, '2027-01-01'), [])

    def test_event_without_stored_fights_ignored(self):
        self.assertEqual(find_regressions({'reports': []}, EVENTS, CARDS, [], TODAY), [])

    def test_inactive_card_fights_not_counted(self):
        inactive_only = [{'event_id': 'pfl-lyon', 'card_position': 2}]
        self.assertEqual(find_regressions({'reports': []}, EVENTS, CARDS, inactive_only, TODAY), [])


if __name__ == '__main__':
    unittest.main()

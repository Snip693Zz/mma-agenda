import unittest

import pfl_reconciliation as rec

NEW_EVENT = {'id': 'pfl-auto-test', 'title': 'PFL Test', 'url': 'https://pflmma.com/event/pfl-test', 'date': '2026-12-11'}


def must_not_fetch(url):
    raise AssertionError('Aucune page ne doit etre lue pour un evenement sans carte active')


class NoActiveCardTests(unittest.TestCase):
    def test_event_without_card_is_skipped_not_an_error(self):
        report = rec.build_report([NEW_EVENT], {}, fetcher=must_not_fetch, cards=[])
        self.assertEqual(report['errors'], [])
        self.assertEqual([s['event_id'] for s in report['skipped']], ['pfl-auto-test'])
        self.assertEqual(report['events_observed'], 0)

    def test_inactive_cards_only_is_also_skipped(self):
        cards = [{'event_id': 'pfl-auto-test', 'position': 1, 'is_active': False}]
        report = rec.build_report([NEW_EVENT], {}, fetcher=must_not_fetch, cards=cards)
        self.assertEqual(report['errors'], [])
        self.assertEqual(len(report['skipped']), 1)

    def test_missing_card_metadata_is_still_an_error(self):
        report = rec.build_report([NEW_EVENT], {}, fetcher=must_not_fetch, cards=None)
        self.assertEqual(len(report['errors']), 1)
        self.assertEqual(report['skipped'], [])

    def test_active_card_fights_still_raises_a_value_error(self):
        with self.assertRaises(ValueError):
            rec.active_card_fights('pfl-auto-test', [], [])
        self.assertTrue(issubclass(rec.NoActiveCard, ValueError))

    def test_a_failing_event_still_blocks_even_with_a_skipped_one(self):
        broken = {'id': 'pfl-lyon', 'title': 'PFL Lyon', 'url': 'https://pflmma.com/event/pfl-lyon', 'date': '2026-12-19'}
        cards = [{'event_id': 'pfl-lyon', 'position': 1, 'is_active': True}]

        def failing_fetch(url):
            raise ValueError('Fiche PFL non valide')

        report = rec.build_report([NEW_EVENT, broken], {}, fetcher=failing_fetch, cards=cards)
        self.assertEqual([e['event_id'] for e in report['errors']], ['pfl-lyon'])
        self.assertEqual([s['event_id'] for s in report['skipped']], ['pfl-auto-test'])


if __name__ == '__main__':
    unittest.main()

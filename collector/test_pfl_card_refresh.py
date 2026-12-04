import unittest
from collector.pfl_card_refresh import plan_refresh


def fights(*pairs):
    return [{'fighter_a': a, 'fighter_b': b, 'position': i} for i, (a, b) in enumerate(pairs)]


def parsed(main, prelim, status='card_confirmed'):
    return {'status': status, 'reason': '' if status == 'card_confirmed' else 'announced_count_mismatch',
            'sections': [{'kind': 'main', 'start_local': '21:00', 'fights': fights(*main)},
                         {'kind': 'preliminary', 'start_local': '17:00', 'fights': fights(*prelim)}]}


def cards(main, prelim):
    return [
        {'position': 0, 'start_at': '2026-12-19 16:00:00+00', 'is_active': True, 'fights': fights(*prelim)},
        {'position': 1, 'start_at': '2026-12-19 20:00:00+00', 'is_active': True, 'fights': fights(*main)},
        {'position': 2, 'start_at': None, 'is_active': False, 'fights': []},
    ]


MAIN = [('A', 'B'), ('C', 'D'), ('E', 'F'), ('G', 'H')]
PRELIM = [('I', 'J'), ('K', 'L'), ('M', 'N'), ('O', 'P')]


class PlanTests(unittest.TestCase):
    def plan(self, p, c):
        return plan_refresh(p, 'pfl-lyon', '2026-12-19', c)

    def test_no_change(self):
        r = self.plan(parsed(MAIN, PRELIM), cards(MAIN, PRELIM))
        self.assertEqual((r['status'], r['actions'], r['database_writes']), ('no_change', [], False))

    def test_order_and_case_insensitive(self):
        swapped = [(b.lower(), a) for a, b in MAIN]
        self.assertEqual(self.plan(parsed(swapped, PRELIM), cards(MAIN, PRELIM))['status'], 'no_change')

    def test_added_fight_applies(self):
        r = self.plan(parsed(MAIN + [('Q', 'R')], PRELIM), cards(MAIN, PRELIM))
        self.assertEqual(r['status'], 'apply')
        self.assertEqual(r['actions'][0]['position'], 1)
        self.assertEqual(r['actions'][0]['add'][0]['fighter_a'], 'Q')

    def test_replaced_fight_applies(self):
        changed = MAIN[:3] + [('X', 'Y')]
        r = self.plan(parsed(changed, PRELIM), cards(MAIN, PRELIM))
        self.assertEqual(r['status'], 'apply')
        self.assertEqual((r['fights_changed'], len(r['actions'][0]['remove'])), (2, 1))

    def test_time_change_applies(self):
        c = cards(MAIN, PRELIM)
        c[1]['start_at'] = '2026-12-19 19:00:00+00'
        r = self.plan(parsed(MAIN, PRELIM), c)
        self.assertEqual((r['status'], r['actions'][0]['start_at']), ('apply', '2026-12-19T20:00:00+00:00'))

    def test_large_change_is_held(self):
        other = [('S', 'T'), ('U', 'V'), ('W', 'X'), ('Y', 'Z')]
        self.assertEqual(self.plan(parsed(other, PRELIM), cards(MAIN, PRELIM))['status'], 'held_for_review')

    def test_review_required_blocks(self):
        r = self.plan(parsed(MAIN, PRELIM, 'review_required'), cards(MAIN, PRELIM))
        self.assertEqual((r['status'], r['reason']), ('blocked', 'announced_count_mismatch'))

    def test_inactive_card_is_ignored(self):
        c = [x for x in cards(MAIN, PRELIM) if x['position'] != 1]
        self.assertEqual(self.plan(parsed(MAIN, PRELIM), c)['reason'], 'missing_active_card')


if __name__ == '__main__':
    unittest.main()

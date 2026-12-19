import unittest

import update_event_proposals as u

TODAY = '2026-12-05'
OBSERVED = '2026-12-05T06:00:00+00:00'
EXISTING = [
    {'id': 'pfl-lyon', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'},
    {'id': 'pfl-dubai', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-returns-to-dubai', 'official_card_url': '', 'event_date': '2026-11-14'},
    {'id': 'pfl-card', 'org': 'PFL', 'url': '', 'official_card_url': 'https://pflmma.com/event/pfl-card-only', 'event_date': '2027-01-16'},
    {'id': 'other', 'org': 'UFC', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'},
]


def cand(slug, date, source='jsonld', page=''):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': 'existing', 'page_html': page,
            'metadata': {'title': slug, 'date': date, 'url': url, 'date_source': source}}


def build(*candidates, existing=EXISTING):
    return u.build_update_proposals({'candidates': list(candidates)}, existing, 'PFL', TODAY, OBSERVED)


def reasons(report):
    return [s['reason'] for s in report['skipped']]


class UpdateProposalTests(unittest.TestCase):
    def test_changed_official_date_becomes_one_grouped_proposal(self):
        report = build(cand('pfl-lyon-2026', '2026-12-20'))
        self.assertEqual(len(report['proposals']), 1)
        proposal = report['proposals'][0]
        self.assertEqual(proposal['event_id'], 'pfl-lyon')
        self.assertEqual(proposal['source_url'], 'https://pflmma.com/event/pfl-lyon')
        self.assertEqual(proposal['updates'], [{'field': 'event_date', 'proposed_value': '2026-12-20'}])
        self.assertEqual(proposal['expected_current'], {'event_date': '2026-12-19'})
        self.assertEqual(proposal['date_status'], 'official')

    def test_report_is_a_non_writing_update_report(self):
        report = build(cand('pfl-lyon', '2026-12-20'))
        self.assertEqual(report['mode'], 'update_event_proposal_report')
        self.assertIs(report['database_writes'], False)
        self.assertIs(report['automatic_publication'], False)
        self.assertEqual(report['generated_at'], OBSERVED)

    def test_same_date_produces_nothing(self):
        report = build(cand('pfl-lyon', '2026-12-19'))
        self.assertEqual((report['proposals'], report['skipped']), ([], []))

    def test_official_event_with_same_date_produces_nothing(self):
        existing = [dict(EXISTING[0], official=True)]
        report = build(cand('pfl-lyon', '2026-12-19'), existing=existing)
        self.assertEqual((report['proposals'], report['skipped']), ([], []))

    def test_unofficial_event_with_same_official_date_is_confirmed(self):
        existing = [dict(EXISTING[0], official=False)]
        report = build(cand('pfl-lyon', '2026-12-19'), existing=existing)
        self.assertEqual(len(report['proposals']), 1)
        proposal = report['proposals'][0]
        self.assertEqual(proposal['event_id'], 'pfl-lyon')
        self.assertEqual(proposal['updates'], [{'field': 'event_date', 'proposed_value': '2026-12-19'}])
        self.assertEqual(proposal['expected_current'], {'event_date': '2026-12-19'})
        self.assertEqual(proposal['date_status'], 'official')

    def test_unofficial_event_with_provisional_same_date_remains_a_review_proposal(self):
        existing = [dict(EXISTING[0], official=False)]
        report = build(cand('pfl-lyon', '2026-12-19', 'url_year', '<p>no weekday here</p>'), existing=existing)
        self.assertEqual(len(report['proposals']), 1)
        self.assertEqual(report['proposals'][0]['date_status'], 'provisional')

    def test_unofficial_past_event_with_same_date_is_left_alone(self):
        existing = [dict(EXISTING[1], official=False)]
        report = build(cand('pfl-returns-to-dubai', '2026-11-14'), existing=existing)
        self.assertEqual((report['proposals'], report['skipped']), ([], []))

    def test_unknown_url_is_left_to_creation(self):
        report = build(cand('pfl-new-event', '2026-12-30'))
        self.assertEqual((report['proposals'], report['skipped']), ([], []))

    def test_other_organisation_is_ignored(self):
        existing = [e for e in EXISTING if e['id'] == 'other']
        report = build(cand('pfl-lyon', '2026-12-20'), existing=existing)
        self.assertEqual((report['proposals'], report['skipped']), ([], []))

    def test_provisional_date_remains_a_review_proposal(self):
        report = build(cand('pfl-lyon', '2026-12-20', 'url_year', '<p>no weekday here</p>'))
        self.assertEqual(len(report['proposals']), 1)
        self.assertEqual(report['proposals'][0]['date_status'], 'provisional')

    def test_inferred_year_confirmed_by_weekday_remains_provisional(self):
        report = build(cand('pfl-lyon', '2026-12-20', 'url_year', '<p>SUN DEC 20</p>'))
        self.assertEqual(len(report['proposals']), 1)
        self.assertEqual(report['proposals'][0]['date_status'], 'provisional')

    def test_gap_over_60_days_goes_to_review(self):
        report = build(cand('pfl-lyon', '2027-03-01'))
        self.assertEqual(report['proposals'], [])
        self.assertEqual(reasons(report), ['ecart_superieur_60_jours'])

    def test_new_date_in_the_past_is_skipped(self):
        report = build(cand('pfl-lyon', '2026-12-01'))
        self.assertEqual(reasons(report), ['date_passee'])

    def test_past_event_is_never_modified(self):
        report = build(cand('pfl-returns-to-dubai', '2026-12-30'))
        self.assertEqual(report['proposals'], [])
        self.assertEqual(reasons(report), ['evenement_passe'])

    def test_missing_or_invalid_date_is_skipped(self):
        report = build(cand('pfl-lyon', ''), cand('pfl-card-only', 'demain'))
        self.assertEqual(sorted(reasons(report)), ['date_invalide', 'date_manquante'])

    def test_match_on_official_card_url_uses_stored_form(self):
        report = build(cand('pfl-card-only-2027', '2027-01-17'))
        self.assertEqual(report['proposals'][0]['source_url'], 'https://pflmma.com/event/pfl-card-only')

    def test_duplicate_candidates_with_same_date_give_one_proposal(self):
        report = build(cand('pfl-lyon', '2026-12-20'), cand('pfl-lyon-2026', '2026-12-20'))
        self.assertEqual(len(report['proposals']), 1)

    def test_conflicting_candidates_block_the_event(self):
        report = build(cand('pfl-lyon', '2026-12-20'), cand('pfl-lyon-2026', '2026-12-21'))
        self.assertEqual(report['proposals'], [])
        self.assertEqual(reasons(report), ['dates_en_conflit'])

    def test_ambiguous_url_match_is_skipped(self):
        existing = EXISTING[:1] + [{'id': 'pfl-lyon-bis', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon-2026', 'official_card_url': '', 'event_date': '2026-12-19'}]
        report = build(cand('pfl-lyon', '2026-12-20'), existing=existing)
        self.assertEqual(reasons(report), ['rapprochement_ambigu'])

    def test_proposals_are_sorted_by_event_id(self):
        report = build(cand('pfl-card-only', '2027-01-17'), cand('pfl-lyon', '2026-12-20'))
        self.assertEqual([p['event_id'] for p in report['proposals']], ['pfl-card', 'pfl-lyon'])


if __name__ == '__main__':
    unittest.main()

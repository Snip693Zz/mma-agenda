from sources.ufcalendar import adapter as ad
from sources.ufcalendar.tests.support import OfflineCase, bout, card, ch, ev


def fold(value):
    return ' '.join(str(value).lower().replace('š', 's').replace('é', 'e').split())


class OrganizationTests(OfflineCase):
    def test_classification(self):
        self.assertEqual([ad.classify_org(x) for x in ('ufc', 'UFC', ' pfl ')], ['admissible'] * 3)
        self.assertEqual([ad.classify_org(x) for x in ('bkfc', 'rizin')], ['out_of_pilot'] * 2)
        self.assertEqual([ad.classify_org(x) for x in ('oktagon', 'ksw')], ['pending'] * 2)
        self.assertEqual([ad.classify_org(x) for x in (None, '', 'xyz', 'one')], ['unknown'] * 4)

    def test_only_ufc_and_pfl_become_observations(self):
        items = [ev(1), ev(2, 'pfl', 'PFL 1'), ev(3, 'bkfc', 'BKFC 80'), ev(4, 'oktagon', 'OKTAGON 90'), ev(5, 'rizin', 'RIZIN 50'), ev(6, 'xyz', 'UFC fake')]
        obs, rejected, orgs, dup = ad.collect_events(items)
        self.assertEqual([o['org'] for o in obs], ['UFC', 'PFL'])
        self.assertEqual(rejected, [])
        self.assertEqual(orgs, {'ufc': 1, 'pfl': 1, 'bkfc': 1, 'oktagon': 1, 'rizin': 1, 'xyz': 1})
        self.assertNotIn('BKFC', repr(obs))


class EventTests(OfflineCase):
    def test_local_date_uses_venue_timezone(self):
        self.assertEqual(ad.event_observation(ev(1))[0]['date'], '2027-01-16')
        self.assertEqual(ad.event_observation(ev(2, 'pfl', 'PFL 2', starts='2027-02-20T19:30:00Z', tz='Europe/Paris'))[0]['date'], '2027-02-20')
        self.assertEqual(ad.event_observation(ev(3, starts='2027-01-17T23:30:00Z', tz='Europe/Paris'))[0]['date'], '2027-01-18')

    def test_missing_or_malformed_data_is_rejected_not_guessed(self):
        cases = {'missing_or_invalid_timezone': [ev(1, tz=None), ev(2, tz='Mars/Phobos'), ev(3, tz='')],
                 'missing_or_invalid_start': [ev(4, starts=None), ev(5, starts='demain'), ev(6, starts='2027-01-17T03:00:00')],
                 'missing_id': [ev(None), ev(True), ev({'id': 3})], 'missing_title': [ev(7, title='  ')], 'malformed': ['x', 3, None]}
        for reason, items in cases.items():
            for item in items:
                self.assertEqual(ad.event_observation(item), (None, reason), item)

    def test_event_sport_is_preserved_and_not_assumed(self):
        kickboxing = ad.event_observation(ev(811, sport='Kick Boxing'))[0]
        unknown = ad.event_observation(ev(812, sport=None))[0]
        self.assertEqual((kickboxing['provider_sport'], kickboxing['discipline'], kickboxing['discipline_status']), ('Kick Boxing', 'kick-boxing', 'identified'))
        self.assertEqual((unknown['provider_sport'], unknown['discipline'], unknown['discipline_status']), (None, None, 'unknown'))

    def test_event_fields_and_provenance(self):
        obs = ad.event_observation(ev(812, title='Fight Night: A vs B', venue={'name': 'Arena', 'city': 'Paris'}, updated_at='x'))[0]
        self.assertEqual((obs['title'], obs['provider_title'], obs['title_org_prefixed']), ('UFC Fight Night: A vs B', 'Fight Night: A vs B', True))
        self.assertEqual((obs['source_kind'], obs['method'], obs['provider'], obs['place']), ('secondary', 'ufcalendar_rest', 'ufcalendar', 'Arena, Paris'))
        self.assertEqual((obs['provider_sport'], obs['discipline'], obs['discipline_status']), ('mma', 'mma', 'identified'))
        self.assertEqual((obs['provider_event_id'], obs['provider_slug'], obs['provider_org']), (812, 'evt-812', 'ufc'))
        self.assertEqual(obs['source_url'], 'https://api.ufcalendar.com/v1/events/812')
        self.assertNotIn('event_url', obs)
        self.assertIsNone(ad.event_observation(ev(1))[0]['place'])
        self.assertFalse(ad.event_observation(ev(2, title='UFC 320'))[0]['title_org_prefixed'])

    def test_duplicates_by_provider_id(self):
        obs, _, _, dup = ad.collect_events([ev(1), ev(1, slug='renamed'), ev('1'), ev(2)])
        self.assertEqual((len(obs), dup), (2, 2))


class ChangeTests(OfflineCase):
    def test_multiple_changes_are_grouped_per_event(self):
        entries = [ch(1, 'fight-added', 812, at='2026-12-22T10:00:00Z'), ch(2, 'fight-added', '812', at='2026-12-22T12:00:00Z'), ch(3, 'opponent-swapped', {'id': 812}, at='2026-12-21T09:00:00Z'),
                   ch(4, 'time-changed', 900, at='2026-12-20T09:00:00Z', before={'starts_at_utc': '2027-01-17T03:00:00Z'}, after={'starts_at_utc': '2027-01-18T03:00:00Z'})]
        events, merges, skipped = ad.summarize_changes(entries, [ev(900, tz='America/New_York')])
        self.assertEqual(sorted(events), ['812', '900'])
        rec = events['812']
        self.assertEqual((rec['count'], rec['kinds'], rec['card_affecting'], rec['date_changed']), (3, ['fight-added', 'opponent-swapped'], True, False))
        self.assertEqual((rec['first_observed_at'], rec['last_observed_at']), ('2026-12-21T09:00:00Z', '2026-12-22T12:00:00Z'))
        self.assertTrue(events['900']['date_changed'] and not events['900']['card_affecting'])
        self.assertTrue(all('section' not in e for e in rec['entries']))

    def test_opponent_swapped_alone_marks_card_as_affecting(self):
        events, _, skipped = ad.summarize_changes([
            ch(1, 'opponent-swapped', 812, at='2026-12-22T10:00:00Z')
        ])
        self.assertEqual(skipped['malformed'], 0)
        self.assertEqual(events['812']['kinds'], ['opponent-swapped'])
        self.assertTrue(events['812']['card_affecting'])

    def test_time_changed_distinguishes_local_day_and_missing_evidence(self):
        before = {'starts_at_utc': '2027-01-17T03:00:00Z'}
        ends = ({'starts_at_utc': '2027-01-17T04:00:00Z'},
                {'starts_at_utc': '2027-01-17T06:00:00Z'}, {})
        entries = [ch(i, 'time-changed', 5, before=before, after=end) for i, end in enumerate(ends)]
        metadata = [ev(5, tz='America/New_York')]
        record = ad.summarize_changes(entries, metadata)[0]['5']
        self.assertEqual([x['impact'] for x in record['time_changes']], ['same_local_date', 'local_date_changed', 'unresolved'])
        self.assertTrue(record['date_changed'])
        self.assertFalse(ad.summarize_changes(entries[:1], metadata)[0]['5']['date_changed'])

    def test_fighter_merge_requires_admissible_org(self):
        for org in ('bkfc', 'rizin', 'oktagon', 'ksw', 'unknown', None):
            with self.subTest(org=org):
                events, merges, skipped = ad.summarize_changes([
                    ch(1, 'fighter-merged', None, org=org, before=77, after=78)])
                self.assertEqual((events, merges, skipped['merge_org_not_admissible']), ({}, {}, 1))

    def test_fighter_merge_from_ufc_is_kept(self):
        self.assertEqual(ad.summarize_changes([ch(1, 'fighter-merged', None, before=77, after=78)])[1], {'77': '78'})

    def test_relation_observations_reject_incomplete_or_inadmissible_merges(self):
        entries = [
            ch(1, 'fighter-merged', 812, before=77, after=78),
            ch(2, 'fighter-merged', 812, org='bkfc', before=79, after=80),
            ch(3, 'fighter-merged', None, before=81, after=82),
            ch(4, 'fighter-merged', 812, before=83, after=83),
            ch(None, 'fighter-merged', 812, before=84, after=85),
            ch(6, 'fighter-merged', 812, at='not-a-timestamp', before=86, after=87),
            'malformed',
        ]
        observations, skipped = ad.build_relation_observations(
            entries, collection_id='ufcalendar-test-collection'
        )
        self.assertEqual(len(observations), 1)
        self.assertEqual(observations[0]['value']['normalized'], {
            'source_external_id': '77',
            'target_external_id': '78',
        })
        self.assertEqual(skipped, {
            'malformed': 1,
            'no_event': 1,
            'org_not_admissible': 1,
            'invalid_change_id': 1,
            'invalid_redirect': 1,
            'invalid_observed_at': 1,
        })

    def test_filtering_and_malformed_entries(self):
        entries = [ch(1, 'fight-added', 1, org='bkfc'), ch(2, 'fight-added', None), 'x', ch(3, 'fight-added', 7, org=None), ch(4, 'fight-added', 8, org='pfl')]
        events, _, skipped = ad.summarize_changes(entries)
        self.assertEqual(sorted(events), ['7', '8'])
        self.assertEqual(skipped, {'malformed': 1, 'no_event': 1, 'org_not_admissible': 1, 'merge_org_not_admissible': 0})

    def test_fighter_merges_are_collected_even_without_event(self):
        entries = [ch(1, 'fighter-merged', None, before={'id': 77}, after={'id': 78}), ch(2, 'fighter-merged', None, before=5, after=5)]
        self.assertEqual(ad.summarize_changes(entries)[1], {'77': '78'})


class CardTests(OfflineCase):
    def test_section_only_when_explicit(self):
        parsed = ad.parse_card(card(bout(1, 'A', 'B'), bout(2, 'C', 'D', section='prelims', order=3)))
        self.assertEqual([b['section'] for b in parsed['bouts']], [None, 'prelims'])
        self.assertEqual([b['order'] for b in parsed['bouts']], [1, 3])
        self.assertEqual(parsed['bouts'][0]['provider_fight_id'], '1')

    def test_corner_shapes_and_incomplete_bouts(self):
        rows = [{'id': 1, 'red': {'fighter': {'id': 9, 'name': 'Red'}}, 'blue': 'Blue'}, {'id': 2, 'fighters': [{'name': 'X'}, {'name': 'Y'}]}, {'id': 3, 'fighter_a': {'name': 'Solo'}}, 'x']
        parsed = ad.parse_card({'data': {'card': [{'id': 1, 'ordering': 1, 'card_section': 'main', 'status': 'confirmed', 'sport': 'mma', 'is_main': True, 'weight_class': 'Lightweight', 'scheduled_rounds': 3, 'fighter_a': {'id': 9, 'name': 'Red'}, 'fighter_b': {'id': 10, 'name': 'Blue'}}, {'id': 2, 'ordering': 2, 'card_section': 'prelims', 'status': 'confirmed', 'sport': 'mma', 'fighter_a': {'name': 'X'}, 'fighter_b': {'name': 'Y'}}, {'id': 3, 'fighter_a': {'name': 'Solo'}}, 'x']}})
        self.assertEqual(len(parsed['bouts']), 2)
        self.assertEqual([u['reason'] for u in parsed['unresolved']], ['incomplete_bout', 'malformed_fight'])
        self.assertEqual(parsed['bouts'][0]['fighters'][0]['id'], '9')
        self.assertEqual((parsed['bouts'][0]['order'], parsed['bouts'][0]['sport'], parsed['bouts'][0]['status']), (1, 'mma', 'confirmed'))

    def test_mixed_disciplines_and_unknown_fights_are_preserved(self):
        parsed = ad.parse_card(card(bout(1, 'MMA A', 'MMA B'),
                                    bout(2, 'Kick A', 'Kick B', sport='kickboxing'),
                                    bout(3, 'Unknown A', 'Unknown B', sport=None)))
        self.assertEqual([b['discipline'] for b in parsed['bouts']], ['mma', 'kickboxing', None])
        self.assertEqual([b['discipline_source'] for b in parsed['bouts']], ['fight.sport', 'fight.sport', None])
        self.assertEqual(parsed['discipline_counts'], {'mma': 1, 'kickboxing': 1, 'unknown': 1})
        self.assertEqual(parsed['discipline_unresolved'], [{'reason': 'missing_or_invalid_sport', 'index': 2, 'provider_fight_id': '3'}])
        base = {'cards': [{'fights': [['MMA A', 'MMA B']]}]}
        comparison = ad.compare_card(parsed['bouts'], base, fold)
        self.assertTrue(comparison['comparable'])
        self.assertEqual((comparison['provider_bouts_mma'], comparison['provider_bouts_non_mma'], comparison['provider_bouts_unknown_discipline']), (1, 1, 1))

    def test_missing_card_is_reported(self):
        self.assertEqual(ad.parse_card({'data': {'id': 1}})['unresolved'], [{'reason': 'card_absent'}])

    def test_merged_fighters_do_not_duplicate_bouts(self):
        rows = [{'id': 1, 'fighter_a': {'id': '77', 'name': 'Old'}, 'fighter_b': {'id': '2', 'name': 'Z'}}, {'id': 2, 'fighter_a': {'id': '78', 'name': 'New'}, 'fighter_b': {'id': '2', 'name': 'Z'}}]
        parsed = ad.parse_card({'data': {'card': rows}}, {'77': '78'})
        self.assertEqual((len(parsed['bouts']), parsed['duplicates_after_merge']), (2, []))
        self.assertEqual(parsed['bouts'][0]['fighters'][0]['canonical_id'], '78')
        self.assertTrue(parsed['bouts'][0]['fighters'][0]['merge_affected'])
        self.assertTrue(parsed['bouts'][1]['fighters'][0]['merge_affected'])

    def test_comparison_after_fighter_merge_reports_identity_uncertainty_not_false_divergence(self):
        rows = [bout(1, 'New Name', 'Opponent'), bout(2, 'Stable A', 'Stable B')]
        rows[0]['fighter_a'] = {'id': '78', 'name': 'New Name'}
        parsed = ad.parse_card(card(*rows), {'77': '78'})
        baseline = {'cards': [{'fights': [
            ['Old Name', 'Opponent'], ['Stable A', 'Stable B'], ['Missing A', 'Missing B']
        ]}]}

        result = ad.compare_card(parsed['bouts'], baseline, fold)

        self.assertEqual(result['common'], 1)
        self.assertEqual(result['only_provider'], [])
        self.assertEqual(result['only_baseline'], [])
        self.assertEqual(result['identity_unresolved_provider'], ['New Name vs Opponent'])
        self.assertEqual(result['identity_unresolved_baseline'], [
            'missing a vs missing b', 'old name vs opponent'
        ])
        self.assertEqual(result['merge_affected_provider_bouts'], 1)
        self.assertEqual(result['identity_resolution'], 'partial_due_to_fighter_merge')

        # Si les noms concordent malgré la fusion, le combat reste rapprochable par nom.
        unchanged_row = bout(1, 'Old Name', 'Opponent')
        unchanged_row['fighter_a'] = {'id': '78', 'name': 'Old Name'}
        unchanged = ad.compare_card(
            ad.parse_card(card(unchanged_row), {'77': '78'})['bouts'],
            {'cards': [{'fights': [['Old Name', 'Opponent']]}]}, fold
        )
        self.assertEqual((unchanged['common'], unchanged['only_baseline']), (1, []))
        self.assertEqual(unchanged['identity_unresolved_provider'], [])
        self.assertEqual(unchanged['merge_affected_provider_bouts'], 1)

    def test_comparison_with_baseline(self):
        base = {'cards': [{'fights': [['Alex Pereira', 'Jiri Prochazka'], ['Éric Mas', 'Bo Nickal']]}]}
        bouts = ad.parse_card(card(bout(1, 'Jiri Prochazka', 'Alex Pereira'), bout(2, 'New One', 'Other')))['bouts']
        result = ad.compare_card(bouts, base, fold)
        self.assertEqual((result['common'], result['only_provider'], len(result['only_baseline'])), (1, ['New One vs Other'], 1))
        self.assertEqual(ad.compare_card(bouts, {'cards': []}, fold), {'comparable': False, 'reason': 'baseline_without_card', 'provider_bouts_non_mma': 0, 'provider_bouts_unknown_discipline': 0})
        self.assertEqual(ad.compare_card(bouts, None, fold)['comparable'], False)

    def test_cancelled_bouts_are_excluded_from_active_card_comparison(self):
        parsed = ad.parse_card(card(bout(1, 'Active A', 'Active B'),
                                    bout(2, 'Cancelled A', 'Cancelled B', status='cancelled')))
        base = {'cards': [{'fights': [['Active A', 'Active B'], ['Cancelled A', 'Cancelled B']]}]}
        result = ad.compare_card(parsed['bouts'], base, fold)
        self.assertEqual(result['provider_bouts_mma'], 1)
        self.assertEqual(result['common'], 1)
        self.assertEqual(result['only_provider'], [])
        self.assertEqual(result['only_baseline'], ['cancelled a vs cancelled b'])
        cancelled_only = ad.compare_card(parsed['bouts'][1:], base, fold)
        self.assertEqual((cancelled_only['comparable'], cancelled_only['reason']), (False, 'no_identified_mma_bouts'))

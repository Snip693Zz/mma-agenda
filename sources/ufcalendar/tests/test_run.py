import contextlib
import io
import json
import re
import uuid
import shutil
import tempfile
import urllib.error
from pathlib import Path

from sources.ufcalendar.run import main, pick_targets
from sources.ufcalendar.tests.support import BASELINE, KEY, FakeOpener, OfflineCase, Resp, bout, card, ch, ev, http_error, page

ROOT = Path(__file__).resolve().parents[3]
E812 = ev(812, title='UFC 320')
P813 = ev(813, 'pfl', 'PFL Paris', starts='2027-02-20T19:30:00Z', tz='Europe/Paris')


def paths(opener):
    return [r.full_url.split('?')[0].replace('https://api.ufcalendar.com', '') for r in opener.requests]


class RunCase(OfflineCase):
    def run_main(self, script, argv=(), env=None, baseline=BASELINE):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp, True)
        (tmp / 'base.json').write_text(json.dumps(baseline))
        self.out = tmp / 'out' / 'report.json'
        opener, sleeps, lines = FakeOpener(script), [], []
        args = ['--baseline', str(tmp / 'base.json'), '--output', str(self.out), '--as-of', '2026-12-23', '--since', '2026-12-16', *argv]
        code = main(args, env={'UFCALENDAR_API_KEY': KEY} if env is None else env, opener=opener, sleep=sleeps.append, out=lines.append)
        report = json.loads(self.out.read_text()) if self.out.exists() else None
        return code, report, opener, sleeps, lines


class FlowTests(RunCase):
    def test_basic_run_downloads_each_card_once(self):
        changes = page([ch(1, 'fight-added', 812), ch(2, 'fight-added', 812), ch(3, 'opponent-swapped', 812)])
        events = page([E812, P813, ev(900, 'bkfc', 'BKFC 90'), ev(901, 'oktagon', 'OKTAGON 99')])
        code, report, opener, sleeps, _ = self.run_main([Resp(changes), Resp(events), Resp(card(bout(1, 'Alex Pereira', 'Jiri Prochazka'), bout(2, 'New', 'Fighter'))), Resp(card(bout(3, 'P1', 'P2')))])
        self.assertEqual(code, 0)
        self.assertEqual(paths(opener), ['/v1/changes', '/v1/events', '/v1/events/812', '/v1/events/813'])
        self.assertEqual(report['ufcalendar']['calls_made'], 4)
        self.assertEqual(str(uuid.UUID(report['ufcalendar']['relation_collection_id'])), report['ufcalendar']['relation_collection_id'])
        self.assertEqual(len(sleeps), 3)
        groups = {g['org']: g for g in report['events']}
        self.assertEqual(set(groups), {'UFC', 'PFL'})
        self.assertEqual((groups['UFC']['proposal'], groups['UFC']['existing_ids'], groups['UFC']['provider_event_ids']), ('existing_review_only', ['ufc-320'], ['812']))
        self.assertEqual(groups['PFL']['proposal'], 'new_candidate')
        self.assertEqual(groups['PFL']['proposal_scope'], 'report_only_secondary_candidate')
        self.assertEqual(groups['UFC']['provider_event_disciplines'], ['mma'])
        self.assertEqual(groups['UFC']['observations'][0]['provider_event_id'], 812)
        self.assertEqual(groups['UFC']['ufcalendar_changes'][0]['count'], 3)
        comparison = report['ufcalendar']['cards']['812']['comparison']
        self.assertEqual((comparison['common'], comparison['only_provider']), (1, ['New vs Fighter']))
        self.assertEqual((report['database_writes'], report['automatic_publication'], report['source_kind'], report['pilot']), (False, False, 'secondary', 'ufcalendar_rest'))
        self.assertEqual({o['source_kind'] for g in report['events'] for o in g['observations']}, {'secondary'})
        self.assertNotIn('BKFC', json.dumps(report))
        self.assertTrue(report['ufcalendar']['discipline_policy']['unknown_never_inferred_as_mma'])
        self.assertEqual(report['bout_observations'], [])
        self.assertGreater(len(report['ufcalendar']['field_observations']), 0)
        self.assertEqual(report['ufcalendar']['field_collections_count'], 1)
        self.assertEqual(len(report['ufcalendar']['field_collections']), 1)
        self.assertEqual(
            len({item['collection_id'] for item in report['ufcalendar']['field_observations']}),
            1,
        )
        self.assertEqual(report['ufcalendar']['field_resolution']['mode'], 'simulation_only')
        self.assertFalse(report['ufcalendar']['field_resolution']['side_effects'])
        self.assertEqual(report['ufcalendar']['field_resolution']['input_issues'], [])
        self.assertEqual(report['ufcalendar']['organizations_seen']['bkfc'], 1)
        counters = report['ufcalendar']['summary']
        self.assertEqual(counters['fight_records'], 3)
        self.assertEqual(counters['fight_field_observations'], 21)
        self.assertEqual(counters['legacy_v2_bout_observations'], 0)
        self.assertEqual(counters['canonical_fight_observations'], 18)

    def test_card_selection_puts_events_with_only_non_card_changes_last(self):
        observations = [
            {'provider_event_id': 812, 'date': '2027-01-16', 'provider_status': 'scheduled'},
            {'provider_event_id': 813, 'date': '2027-01-23', 'provider_status': 'scheduled'},
            {'provider_event_id': 814, 'date': '2027-01-30', 'provider_status': 'scheduled'},
        ]
        changes = {'812': {'card_affecting': False, 'last_observed_at': '2026-12-22T10:00:00Z'}}
        selected = pick_targets(observations, changes, {'814'}, '2026-12-23', {'812', '813'})
        self.assertEqual(selected, [('813', 'existing_sample'), ('814', 'new_event'), ('812', 'upcoming_sample')])

    def test_card_selection_prioritizes_card_changes_globally_across_existing_and_new_events(self):
        observations = [
            {'provider_event_id': '812', 'date': '2027-01-16', 'provider_status': 'scheduled'},
            {'provider_event_id': '813', 'date': '2027-01-23', 'provider_status': 'scheduled'},
            {'provider_event_id': '814', 'date': '2027-01-30', 'provider_status': 'scheduled'},
        ]
        changes = {
            '812': {'card_affecting': True, 'kinds': ['fight-cancelled'], 'last_observed_at': '2026-12-30T12:00:00Z'},
            '813': {'card_affecting': True, 'kinds': ['opponent-swapped'], 'last_observed_at': '2026-12-29T12:00:00Z'},
            '814': {'card_affecting': True, 'kinds': ['fight-added'], 'last_observed_at': '2026-12-28T12:00:00Z'},
        }
        selected = pick_targets(observations, changes, {'813'}, '2026-12-23', {'812', '814'})
        self.assertEqual(selected[:3], [
            ('813', 'card_change'),
            ('814', 'card_change'),
            ('812', 'card_change'),
        ])

    def test_card_selection_samples_existing_and_new_without_changes(self):
        events = page([E812, P813])
        code, report, opener, _, _ = self.run_main(
            [Resp(page([])), Resp(events), Resp(card(bout(1, 'Alex Pereira', 'Jiri Prochazka'))), Resp(card(bout(2, 'P1', 'P2')))])
        self.assertEqual(code, 0)
        self.assertEqual(paths(opener), ['/v1/changes', '/v1/events', '/v1/events/812', '/v1/events/813'])
        cards = report['ufcalendar']['cards']
        self.assertEqual((cards['812']['wanted_for'], cards['813']['wanted_for']), ('existing_sample', 'new_event'))
        self.assertTrue(cards['812']['comparison']['comparable'])
        self.assertEqual(report['ufcalendar']['calls_made'], 4)

    def test_new_ufc_event_is_a_report_only_candidate(self):
        new_event = ev(814, title='UFC Fight Night New', sport='kickboxing')
        code, report, opener, _, _ = self.run_main(
            [Resp(page([])), Resp(page([new_event])), Resp(card(bout(1, 'A', 'B', sport='kickboxing'), bout(2, 'C', 'D', sport=None)))],
            baseline={'events': []})
        self.assertEqual(code, 0)
        group = report['events'][0]
        self.assertEqual(group['proposal'], 'new_candidate')
        self.assertEqual(group['proposal_scope'], 'report_only_secondary_candidate')
        self.assertEqual(group['provider_event_disciplines'], ['kickboxing'])
        self.assertEqual((report['database_writes'], report['automatic_publication']), (False, False))
        self.assertEqual(paths(opener), ['/v1/changes', '/v1/events', '/v1/events/814'])
        self.assertEqual(report['ufcalendar']['cards']['814']['discipline_counts'], {'kickboxing': 1, 'unknown': 1})
        self.assertEqual(len(report['ufcalendar']['discipline_unresolved']), 1)

    def test_cap_of_four_reads_list_pages_before_cards(self):
        ids = [810, 811, 812, 813, 814]
        changes = page([ch(i, 'fight-added', e, at='2026-12-2%dT10:00:00Z' % (e - 810)) for i, e in enumerate(ids)], more=True, cursor='c1')
        events = page([ev(e, title='UFC %d' % (330 + e - 810), starts='2027-02-0%dT03:00:00Z' % (e - 809)) for e in ids], more=True, cursor='e1')
        code, report, opener, _, _ = self.run_main([Resp(changes), Resp(events), Resp(page([])), Resp(page([]))])
        self.assertEqual(code, 0)
        self.assertEqual(paths(opener), ['/v1/changes', '/v1/events', '/v1/events', '/v1/changes'])
        info = report['ufcalendar']
        self.assertEqual((info['calls_made'], info['collection_status']), (4, 'partial'))
        self.assertEqual(sorted(x['provider_event_id'] for x in info['cards_not_fetched']), ['810', '811', '812', '813', '814'])
        self.assertTrue(all(x['reason'] == 'call_budget' for x in info['cards_not_fetched']))
        self.assertEqual(info['truncated'], [])

    def test_list_pages_stop_at_the_cap(self):
        first_c, first_e = page([], more=True, cursor='cc'), page([], more=True, cursor='ee')
        _, report, opener, _, _ = self.run_main([Resp(first_c), Resp(first_e), Resp(page([])), Resp(page([]))])
        self.assertIn('cursor=ee', opener.requests[2].full_url)
        self.assertIn('cursor=cc', opener.requests[3].full_url)
        self.assertEqual(report['ufcalendar']['truncated'], [])
        _, report, opener, _, _ = self.run_main([Resp(first_c), Resp(first_e), Resp(page([], more=True, cursor='ee2')), Resp(page([], more=True, cursor='ee3'))])
        self.assertEqual(len(opener.requests), 4)
        self.assertEqual(report['ufcalendar']['truncated'], [{'feed': 'changes', 'reason': 'call_budget'}, {'feed': 'events', 'reason': 'call_budget'}])

    def test_429_stops_everything(self):
        code, report, opener, _, _ = self.run_main([http_error(429, {'Retry-After': '60'}), Resp(page([]))])
        self.assertEqual((code, len(opener.requests), report['ufcalendar']['calls_made']), (1, 1, 1))
        self.assertEqual((report['ufcalendar']['errors'][0]['code'], report['ufcalendar']['errors'][0]['retry_after']), ('rate_limited', '60'))

    def test_auth_errors_stop_after_the_refusal(self):
        for status in (401, 403):
            code, report, opener, _, _ = self.run_main([Resp(page([])), http_error(status), Resp(page([]))])
            self.assertEqual((code, len(opener.requests)), (1, 2))

    def test_server_error_retry_counts_in_the_cap(self):
        script = [http_error(500), Resp(page([ch(1, 'fight-added', 812)])), Resp(page([E812])), Resp(card(bout(1, 'A', 'B')))]
        code, report, opener, _, _ = self.run_main(script)
        self.assertEqual((code, len(opener.requests), report['ufcalendar']['calls_made']), (0, 4, 4))

    def test_fight_status_does_not_conflict_with_scheduled_event(self):
        changes = page([ch(1, 'fight-cancelled', 812, fight_id=11),
                        ch(2, 'fight-reinstated', 812, fight_id=12)])
        _, report, _, _, _ = self.run_main([Resp(changes), Resp(page([E812])), Resp(card())])
        group = report['events'][0]
        self.assertEqual(group['provider_statuses'], ['scheduled'])
        self.assertEqual(report['ufcalendar']['status_conflicts'], [])
        record = group['ufcalendar_changes'][0]
        self.assertEqual([x['provider_fight_id'] for x in record['status_trail']], ['11', '12'])
        self.assertEqual([x['after_status'] for x in record['fight_status_changes']], ['cancelled', None])

    def test_date_change_is_flagged_not_treated_as_a_new_event(self):
        moved = ev(812, title='UFC 320', starts='2027-01-24T03:00:00Z')
        _, report, _, _, _ = self.run_main([Resp(page([ch(1, 'date-moved', 812)])), Resp(page([moved])), Resp(card(bout(1, 'A', 'B')))])
        group = report['events'][0]
        self.assertEqual((group['date'], group['possible_reschedule_of']), ('2027-01-23', ['ufc-320']))
        self.assertIn('changement de date', group['note'])

    def test_fighter_merge_is_emitted_as_entity_relation_in_report(self):
        change = {
            'id': 2422,
            'kind': 'fighter-merged',
            'observed_at': '2026-12-22T18:40:06.854Z',
            'event': {'id': 812, 'org': 'ufc', 'title': 'UFC 320'},
            'before': {'fight_id': 95694},
            'after': {
                'fight_id': 95694,
                'merged_from_id': 314521,
                'merged_into_id': 33100,
                'merged_from_slug': 'preston-la-grange',
                'merged_into_slug': 'preston-lagrange',
            },
        }
        code, report, opener, _, _ = self.run_main([
            Resp(page([change])),
            Resp(page([E812])),
            Resp(card()),
        ])
        self.assertEqual(code, 0)
        self.assertEqual(paths(opener), ['/v1/changes', '/v1/events', '/v1/events/812'])
        relations = report['ufcalendar']['entity_relation_observations']
        self.assertEqual(len(relations), 1)
        self.assertEqual(relations[0]['value']['normalized'], {
            'source_external_id': '314521',
            'target_external_id': '33100',
        })
        self.assertEqual(relations[0]['parent_external_ids'], {
            'event': '812', 'fight': '95694'
        })
        grouped_relations = report['events'][0]['ufcalendar_entity_relations']
        self.assertEqual(len(grouped_relations), 1)
        self.assertEqual(grouped_relations[0]['observation_id'], relations[0]['observation_id'])
        resolution = report['ufcalendar']['entity_relation_resolution']
        self.assertEqual(resolution['mode'], 'simulation_only')
        self.assertFalse(resolution['side_effects'])
        self.assertEqual(resolution['input_issues'], [])
        self.assertEqual(resolution['relations'][0]['identity_status'], 'redirect_recorded')
        self.assertFalse(resolution['relations'][0]['local_identity_merged'])
        self.assertFalse(resolution['relations'][0]['automatic_local_mutation'])
        self.assertEqual(grouped_relations[0]['resolution']['identity_status'], 'redirect_recorded')
        self.assertEqual(report['database_writes'], False)
        self.assertEqual(report['automatic_publication'], False)

    def test_fighter_merge_does_not_create_a_second_bout(self):
        rows = [{'id': 1, 'fighter_a': {'id': '77', 'name': 'Old Name'}, 'fighter_b': {'id': '2', 'name': 'Z'}}, {'id': 2, 'fighter_a': {'id': '78', 'name': 'New Name'}, 'fighter_b': {'id': '2', 'name': 'Z'}}]
        changes = page([ch(1, 'fighter-merged', None, before={'id': 77}, after={'id': 78}), ch(2, 'fight-added', 812)])
        _, report, _, _, _ = self.run_main([Resp(changes), Resp(page([E812])), Resp({'data': {'card': rows}})])
        parsed = report['ufcalendar']['cards']['812']
        self.assertEqual((len(parsed['bouts']), parsed['duplicates_after_merge']), (2, []))
        self.assertEqual(report['ufcalendar']['fighter_merges'], {'77': '78'})
        opponent_rows = [
            row for row in report['ufcalendar']['source_batch_preview']['observations']
            if row.get('field_path') == 'fight.opponents'
        ]
        self.assertEqual(len(opponent_rows), 2)
        self.assertEqual(
            opponent_rows[0]['extra']['provider_fighter_external_ids'],
            [{'corner': 'a', 'external_id': '77'}, {'corner': 'b', 'external_id': '2'}],
        )
        self.assertEqual(opponent_rows[1]['extra']['provider_fighter_external_ids'],
                         [{'corner': 'a', 'external_id': '78'}, {'corner': 'b', 'external_id': '2'}])
        self.assertTrue(all(row['local_entity_id'] is None for row in opponent_rows))
        self.assertEqual(report['ufcalendar']['summary']['provider_fighter_external_ids_preserved'], 4)

    def test_malformed_responses_do_not_crash(self):
        code, report, _, _, _ = self.run_main([Resp({'data': 'oops'}), Resp(page([None, 5, {'id': 1}, ev(7, tz=None)]))])
        self.assertEqual(code, 0)
        self.assertEqual(report['events'], [])
        self.assertEqual(report['ufcalendar']['errors'][0]['code'], 'invalid_data')
        self.assertEqual(len(report['ufcalendar']['events_rejected']), 3)


class SafetyTests(RunCase):
    def test_missing_key_means_no_network_and_no_report(self):
        code, report, opener, _, lines = self.run_main([], env={})
        self.assertEqual((code, report, opener.requests), (3, None, []))
        self.assertNotIn(KEY, ' '.join(lines))

    def test_arguments_are_validated(self):
        for argv in (['--max-calls', '17'], ['--max-calls', '0'], ['--quota-reserve', '-1']):
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                self.run_main([], argv=argv)

    def test_key_never_appears_in_report_or_output(self):
        script = [urllib.error.URLError('échec réseau avec %s' % KEY), Resp(page([ev(1, title='UFC Fixture')])), Resp(card(bout(1, 'A', 'B')))]
        _, report, opener, _, lines = self.run_main(script)
        text = json.dumps(report, ensure_ascii=False) + ' '.join(lines)
        self.assertNotIn(KEY, text)
        self.assertEqual(report['ufcalendar']['errors'][0]['code'], 'network_error')
        self.assertIn('[clé masquée]', text)
        self.assertTrue(all(KEY not in r.full_url for r in opener.requests))

    def test_package_contains_no_database_access(self):
        forbidden = [''.join(p) for p in (('supa', 'base'), ('service', '_role'), ('psy', 'copg'), ('create', '_client'), ('SUPA', 'BASE'))]
        for source in (ROOT / 'sources' / 'ufcalendar').glob('*.py'):
            for word in forbidden:
                self.assertNotIn(word, source.read_text(), (source.name, word))

    def test_report_workflow_is_manual_read_only_and_database_free(self):
        text = (ROOT / '.github/workflows/ufcalendar-report.yml').read_text()
        self.assertIn('workflow_dispatch:', text)
        for trigger in ('schedule:', 'push:', 'pull_request', 'workflow_run'):
            self.assertNotIn(trigger, text)
        self.assertIn('permissions:' + chr(10) + '  contents: read', text)
        self.assertEqual(re.findall(r'secrets[.]([A-Za-z_]+)', text), ['UFCALENDAR_API_KEY'])
        self.assertNotIn('SUPABASE', text.upper())
        self.assertIn('retention-days: 14', text)
        self.assertIn('concurrency:' + chr(10) + '  group: ufcalendar-report', text)
        self.assertNotIn('collector/pfl', text)
        self.assertIn('args=(--output reports/ufcalendar-report.json --max-calls "$INPUT_MAX_CALLS")', text)
        self.assertIn('args+=(--since "$INPUT_SINCE")', text)
        self.assertIn('python -m sources.ufcalendar "${args[@]}"', text)

    def test_test_workflow_has_no_secret_and_no_push_trigger(self):
        text = (ROOT / '.github/workflows/ufcalendar-tests.yml').read_text()
        self.assertNotIn('secrets.', text)
        self.assertNotIn(chr(10) + '  push:', text)
        self.assertNotIn('schedule:', text)
        self.assertIn('permissions:' + chr(10) + '  contents: read', text)

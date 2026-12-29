"""Identité PFL : noms non latins, niveaux de ressemblance et isolement des événements indépendants.

Aucun accès réseau ni base : le client Supabase est un faux client en mémoire qui ne sait que lire.
"""
from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unicodedata
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import pfl_reconciliation as rec
from pfl_position_publisher import run as publisher_run
from pfl_identity import (
    classify_name_pair,
    conservative_name,
    fight_resemblance,
    fighters_share_key,
    n1_key,
    n2_key,
    n2_sensitive_reasons,
    name_has_usable_key,
    names_possibly_same,
)
from update_reconciliation import compare_event, normalize_name, pair_key

GREEK_ALPHA = '\u0391'
LEVEL_VECTORS = (
    ('Jon Jones', 'JON  JONES', 'identical'),
    ('O\u2019Brien', "O'Brien", 'identical'),
    ('Νίκος', 'Νίκος', 'identical'),
    ('ΝΊΚΟΣ', 'Νίκος', 'n1'),
    ('Jose', 'JOSÉ', 'n2'),
    ('José', 'Jose', 'n2'),
    ('Łukasz', 'Lukasz', 'n2'),
    ('Straße', 'Strasse', 'n2'),
    ('Æneas', 'Aeneas', 'n2'),
    ('Đorđe', 'Dorde', 'n2'),
    ('Jørgensen', 'Jorgensen', 'n2'),
    ('Jörgensen', 'Jorgensen', 'n2'),
    ('Νίκος', 'Νικος', 'n2'),
    ('И\u0301ван', 'Иван', 'n2'),
    ('Jørgensen', 'Jörgensen', 'n2_sensitive'),
    ('Hà', 'Hả', 'n2_sensitive'),
    ('Hà', 'Há', 'n2_sensitive'),
    ('Hạ', 'Hã', 'n2_sensitive'),
    ('Ha', 'Hạ', 'n2_sensitive'),
    ('Nguyễn', 'Nguyen', 'n2_sensitive'),
    ('Ọlá', 'Ola', 'n2_sensitive'),
    ('İsmail', 'Ismail', 'n2_sensitive'),
    ('ısmail', 'ismail', 'detection'),
    ('İsmail', 'ısmail', 'detection'),
    ('Işık', 'Isik', 'detection'),
    ('Þór', 'Thor', 'detection'),
    ('Ðorðe', 'Đorđe', 'detection'),
    ('Alexandr Smith', 'Смит Alexandr Smith', 'detection'),
    ('Йован', 'Иован', 'distinct'),
    ('Ёлкин', 'Елкин', 'distinct'),
    ('Νίκος', 'Nikos', 'distinct'),
    (GREEK_ALPHA + 'lex', 'Alex', 'distinct'),
    ('محمد', 'محمّد', 'distinct'),
    ('Jon Jones', 'Jon Smith', 'distinct'),
)


class IdentityLevelTests(unittest.TestCase):
    def test_levels_match_the_reference_vectors_in_both_directions(self):
        for first, second, expected in LEVEL_VECTORS:
            with self.subTest(first=ascii(first), second=ascii(second)):
                self.assertEqual(classify_name_pair(first, second), expected)
                self.assertEqual(classify_name_pair(second, first), expected)

    def test_only_conservative_equality_establishes_an_identity(self):
        for first, second, expected in LEVEL_VECTORS:
            with self.subTest(first=ascii(first), second=ascii(second)):
                same = conservative_name(first) == conservative_name(second)
                self.assertEqual(same, expected == 'identical')
                self.assertEqual(names_possibly_same(first, second), expected != 'distinct')

    def test_n2_table_is_limited_to_six_letters(self):
        self.assertEqual(n2_key('ł ø đ ß æ œ'), 'l o d ss ae oe')
        self.assertEqual(n2_key('\u00fe\u00f0\u0131'), '\u00fe\u00f0\u0131')
        self.assertEqual(n1_key('ΝΊΚΟΣ'), n1_key('Νίκος'))

    def test_cyrillic_only_loses_the_stress_mark(self):
        self.assertEqual(n2_key('И\u0301ван'), 'иван')
        for distinct, plain in (('Йован', 'Иован'), ('Ёлкин', 'Елкин'), ('Їжак', 'Іжак')):
            with self.subTest(distinct=distinct):
                self.assertNotEqual(n2_key(distinct), n2_key(plain))

    def test_sensitive_reasons(self):
        self.assertIn('vietnamese_marks', n2_sensitive_reasons('Hả'))
        self.assertIn('vietnamese_marks', n2_sensitive_reasons('Hạ'))
        self.assertIn('stacked_marks', n2_sensitive_reasons('Nguyễn'))
        self.assertIn('turkish_dotted_or_dotless_i', n2_sensitive_reasons('İsmail'))
        self.assertIn('turkish_dotted_or_dotless_i', n2_sensitive_reasons('Işık'))
        self.assertIn('icelandic_letters', n2_sensitive_reasons('Þór'))
        self.assertIn('mixed_scripts', n2_sensitive_reasons(GREEK_ALPHA + 'lex'))
        self.assertIn('mixed_scripts', n2_sensitive_reasons('Александр Smith'))
        self.assertEqual(n2_sensitive_reasons('Νίκος'), ())
        self.assertEqual(n2_sensitive_reasons('José'), ())
        self.assertEqual(n2_sensitive_reasons(None), ())

    def test_empty_keys_and_same_key_fighters_are_refused(self):
        for value in (None, '', '   ', '\u0301', 0, b'x'):
            with self.subTest(value=repr(value)):
                self.assertFalse(name_has_usable_key(value))
        for value in ('Νίκος', 'محمد', '李小龍', 'Jon'):
            with self.subTest(value=value):
                self.assertTrue(name_has_usable_key(value))
        self.assertTrue(fighters_share_key('José', 'Jose'))
        self.assertTrue(fighters_share_key('Νίκος', 'νικος'))
        self.assertFalse(fighters_share_key('Jon Jones', 'Jon Smith'))
        self.assertFalse(fighters_share_key('Νίκος', 'Γιώργος'))

    def test_two_distinct_people_with_one_key_are_flagged_as_resemblance_not_identity(self):
        left = {'fighter_a': 'Hà', 'fighter_b': 'Zed Ray'}
        right = {'fighter_a': 'Há', 'fighter_b': 'Zed Ray'}
        self.assertEqual(fight_resemblance(left, right), 'n2_sensitive')
        self.assertEqual(fight_resemblance(left, {'fighter_a': 'Zed Ray', 'fighter_b': 'Hà'}), 'identical')
        self.assertEqual(fight_resemblance(left, {'fighter_a': 'Ana Lee', 'fighter_b': 'Bob Roy'}), 'distinct')

    def test_functions_are_total_and_deterministic(self):
        for sample in (None, 0, b'bytes', [], '', ' ', 'A' * 500, 'Νίκος', '\x00', '\u202e', 'a\u0301' * 40):
            with self.subTest(sample=repr(sample)[:30]):
                self.assertEqual(n2_key(sample), n2_key(sample))
                self.assertIsInstance(n2_key(sample), str)
                self.assertIsInstance(classify_name_pair(sample, sample), str)


SECTIONS = {'complete': True, 'allocation': 'complete'}
SOURCE = {'can_reconcile': True}
EVENT_ID = 'pfl-test'
CARDS = [{'event_id': EVENT_ID, 'position': 0, 'name': 'Main Card', 'is_active': True}]


def stored(a, b, card=0, position=0):
    return {'event_id': EVENT_ID, 'fighter_a': a, 'fighter_b': b, 'card_position': card, 'position': position}


def seen(a, b, card=0, position=0):
    return {'fighter_a': a, 'fighter_b': b, 'card_position': card, 'position': position, 'allocation': 'main_card'}


def plan(existing, observed):
    return rec.build_position_reconciliation(existing, observed, SECTIONS, SOURCE, EVENT_ID, CARDS)


class PositionPlanIdentityTests(unittest.TestCase):
    def test_non_latin_variants_are_reviewed_with_their_level(self):
        result = plan([stored('Νίκος', 'Zed Ray')], [seen('Νικος', 'Zed Ray')])
        self.assertEqual(result['reason'], 'fight_identity_ambiguous')
        self.assertFalse(result['write_plan_valid'])
        self.assertEqual(result['identity_review'][0]['resemblance'], 'n2')
        self.assertEqual(result['new_fights'] + result['position_updates'] + result['desired_fights'], [])

    def test_sensitive_variants_are_reviewed_as_sensitive(self):
        for existing_name, observed_name in (('Hà', 'Há'), ('Hạ', 'Hã'), ('Nguyen', 'Nguyễn'), ('Ola', 'Ọlá')):
            with self.subTest(existing=existing_name, observed=observed_name):
                result = plan([stored(existing_name, 'Zed Ray')], [seen(observed_name, 'Zed Ray')])
                self.assertEqual(result['reason'], 'fight_identity_ambiguous')
                self.assertEqual(result['identity_review'][0]['resemblance'], 'n2_sensitive')
                self.assertFalse(result['write_plan_valid'])

    def test_cyrillic_letters_that_differ_are_not_flagged_as_the_same_person(self):
        result = plan([stored('Йован', 'Zed Ray')], [seen('Иован', 'Zed Ray')])
        self.assertEqual(result['reason'], 'existing_fights_missing_from_complete_source')
        self.assertNotIn('identity_review', result)

    def test_a_fight_whose_fighters_share_a_key_is_refused(self):
        for names in (('José', 'Jose'), ('Νίκος', 'νικος'), ('Hà', 'Hả')):
            with self.subTest(names=names):
                self.assertEqual(plan([], [seen(*names)])['reason'], 'fight_identity_invalid')
                self.assertEqual(plan([stored(*names)], [seen('Ana Lee', 'Bob Roy')])['reason'], 'fight_identity_invalid')

    def test_an_empty_key_is_refused(self):
        self.assertEqual(plan([], [seen('\u0301', 'Zed Ray')])['reason'], 'fight_identity_invalid')

    def test_collision_between_two_known_people_is_reviewed_not_merged(self):
        existing = [stored('Hà', 'Zed Ray', position=0), stored('Há', 'Ana Lee', position=1)]
        observed = [seen('Hà', 'Zed Ray', position=0), seen('Há', 'Ana Lee', position=1)]
        result = plan(existing, observed)
        self.assertEqual(result['status'], 'no_changes')
        crossed = plan(existing, [seen('Há', 'Zed Ray', position=0), seen('Hà', 'Ana Lee', position=1)])
        self.assertEqual(crossed['reason'], 'fight_identity_ambiguous')
        self.assertTrue(all(item['resemblance'] == 'n2_sensitive' for item in crossed['identity_review']))

    def test_ha_and_ha_grave_stay_a_known_ambiguity_and_are_never_associated_automatically(self):
        self.assertEqual(classify_name_pair('Ha', 'H\u00e0'), 'n2')
        for existing_name, observed_name in (('Ha', 'H\u00e0'), ('H\u00e0', 'Ha')):
            with self.subTest(existing=existing_name, observed=observed_name):
                result = plan([stored(existing_name, 'Zed Ray')], [seen(observed_name, 'Zed Ray')])
                self.assertEqual(result['reason'], 'fight_identity_ambiguous')
                self.assertFalse(result['write_plan_valid'])
                self.assertEqual(result['identity_review'][0]['resemblance'], 'n2')
                self.assertEqual(result['position_updates'] + result['new_fights'] + result['desired_fights'], [])

    def test_exact_non_latin_identity_without_change_stays_valid(self):
        result = plan([stored('Νίκος', 'محمد')], [seen('Νίκος', 'محمد')])
        self.assertEqual((result['status'], result['write_plan_valid']), ('no_changes', True))

    def test_a_plan_that_must_write_is_blocked_while_the_publication_key_is_ascii_only(self):
        result = plan([stored('Νίκος', 'Zed Ray', position=0)], [seen('Νίκος', 'Zed Ray', position=1)])
        self.assertEqual(result['reason'], 'publication_key_unavailable')
        self.assertEqual(result['status'], 'blocked')
        self.assertFalse(result['write_plan_valid'])
        self.assertEqual(result['position_updates'] + result['new_fights'] + result['desired_fights'], [])
        accented_latin = plan([stored('Shido Esperança', 'Zed Ray', position=0)], [seen('Shido Esperança', 'Zed Ray', position=1)])
        self.assertEqual((accented_latin['status'], accented_latin['write_plan_valid']), ('ready', True))


def row(first, second, slug_first, slug_second):
    return (f'<div class="matchupRow"><a href="/fighter/{slug_first}">{first}</a>'
            f'<a href="/fighter/{slug_second}">{second}</a></div>')


def page(title, date, rows):
    return (f'<html><body><h1>{title}</h1><p>{date}</p>'
            f'<div id="fight_card_component">{"".join(rows)}</div></body></html>')


LYON = {'id': 'pfl-lyon', 'title': 'PFL Lyon', 'date': '2026-12-19', 'url': 'https://pflmma.com/event/pfl-lyon', 'official': True}
PARIS = {'id': 'pfl-paris', 'title': 'PFL Paris', 'date': '2026-12-20', 'url': 'https://pflmma.com/event/pfl-paris', 'official': True}
LATIN_ROWS = [row('Boris Atangana', 'Bryan Battle', 'boris-atangana', 'bryan-battle'),
              row('Denis Goltsov', 'Test Opponent', 'denis-goltsov', 'test-opponent')]
NON_LATIN_ROWS = {
    'greek': ('Νίκος Παπαδόπουλος', 'Γιώργος Ιωάννου'),
    'cyrillic': ('Александр Иванов', 'Йован Петров'),
    'arabic': ('محمد علي', 'أحمد حسن'),
    'mixed': ('Александр Smith', 'Smith Νίκος'),
    'one_latin_side': ('Νίκος Παπαδόπουλος', 'Boris Atangana'),
}


def non_latin_page(kind):
    first, second = NON_LATIN_ROWS[kind]
    return page('PFL Lyon', '19 décembre 2026', [row(first, second, 'first-fighter', 'second-fighter')])


def lyon_cards():
    return [{'event_id': 'pfl-lyon', 'position': 0, 'is_active': True, 'name': 'Carte complète'}]


def paris_cards():
    return [{'event_id': 'pfl-paris', 'position': 0, 'is_active': True, 'name': 'Carte complète'}]


def comparable(entry):
    """Retire les seules valeurs horodatées pour comparer deux résultats."""
    copy = json.loads(json.dumps(entry))
    for proposal in copy.get('proposals', []):
        proposal.get('evidence', {}).pop('checked_at', None)
    return copy


class UnresolvedIdentityReconciliationTests(unittest.TestCase):
    def test_shared_comparison_still_refuses_non_latin_names_and_is_not_used_for_them(self):
        fights = [{'fighter_a': 'Νίκος', 'fighter_b': 'Zed Ray'}]
        with self.assertRaises(ValueError):
            pair_key(fights[0])
        with self.assertRaises(ValueError):
            compare_event({'id': 'x'}, fights, [])
        self.assertEqual(normalize_name('Νίκος'), '')
        self.assertEqual(normalize_name('Élodie Yañez'), 'elodie yanez')

    def test_each_script_family_is_reconciled_without_an_error(self):
        for kind in NON_LATIN_ROWS:
            with self.subTest(kind=kind):
                entry = rec.reconcile_event(LYON, [], non_latin_page(kind))
                self.assertTrue(entry['source_validation']['can_reconcile'])
                self.assertEqual(entry['identity_resolution']['status'], 'unresolved')
                self.assertEqual(entry['summary']['add_fight'], 0)
                self.assertEqual(entry['summary']['blocked'], 0)
                self.assertEqual(entry['summary']['review_discrepancy'], 1)
                self.assertEqual(entry['summary']['auto_publishable'], 0)
                proposal = entry['proposals'][0]
                self.assertEqual(proposal['kind'], 'review_discrepancy')
                self.assertEqual(proposal['payload']['identity_status'], 'unresolved')
                self.assertIs(proposal['auto_publishable'], False)
                self.assertFalse(entry['position_reconciliation']['write_plan_valid'])

    def test_an_exact_non_latin_identity_is_established_and_creates_no_review(self):
        first, second = NON_LATIN_ROWS['greek']
        existing = [{'event_id': 'pfl-lyon', 'fighter_a': second, 'fighter_b': first, 'card_position': 0, 'position': 0}]
        entry = rec.reconcile_event(LYON, existing, non_latin_page('greek'))
        self.assertEqual(entry['proposals'], [])
        self.assertEqual(entry['identity_resolution']['status'], 'exact_identity')

    def test_a_missing_non_latin_fight_is_reviewed_not_blocked_or_deleted(self):
        existing = [{'event_id': 'pfl-lyon', 'fighter_a': 'Παναγιώτης', 'fighter_b': 'Δημήτρης', 'card_position': 0, 'position': 0}]
        entry = rec.reconcile_event(LYON, existing, non_latin_page('greek'))
        scopes = sorted(proposal['payload']['scope'] for proposal in entry['proposals'])
        self.assertEqual(scopes, ['existing', 'observed'])
        self.assertEqual(entry['summary']['blocked'], 0)
        self.assertEqual(entry['summary']['add_fight'], 0)

    def test_a_non_latin_variant_is_reviewed_with_its_resemblance_level(self):
        first, second = NON_LATIN_ROWS['greek']
        plain = ''.join(char for char in unicodedata.normalize('NFD', first) if not unicodedata.combining(char))
        partial = first.replace('ί', 'ι')
        for variant, level in ((plain, 'n2'), (partial, 'n2_sensitive')):
            with self.subTest(variant=variant):
                existing = [{'event_id': 'pfl-lyon', 'fighter_a': variant, 'fighter_b': second, 'card_position': 0, 'position': 0}]
                entry = rec.reconcile_event(LYON, existing, non_latin_page('greek'))
                self.assertEqual([proposal['payload']['resemblance'] for proposal in entry['proposals']], [level])
                self.assertEqual(entry['proposals'][0]['payload']['candidates'], 1)
                self.assertFalse(entry['position_reconciliation']['write_plan_valid'])

    def test_unresolved_proposals_are_deterministic_for_idempotent_journaling(self):
        first = rec.reconcile_event(LYON, [], non_latin_page('cyrillic'))
        second = rec.reconcile_event(LYON, [], non_latin_page('cyrillic'))
        self.assertEqual([p['payload'] for p in first['proposals']], [p['payload'] for p in second['proposals']])

    def test_latin_cards_without_ascii_collision_keep_the_shared_comparison_unchanged(self):
        html = page('PFL Lyon', '19 décembre 2026', [row('Nguyễn Văn', 'Zed Ray', 'nguyen-van', 'zed-ray')])
        existing = [{'event_id': 'pfl-lyon', 'fighter_a': 'Nguyễn Văn', 'fighter_b': 'Zed Ray', 'card_position': 0, 'position': 0}]
        entry = rec.reconcile_event(LYON, existing, html)
        self.assertNotIn('identity_resolution', entry)
        self.assertEqual(entry['proposals'], [])
        self.assertEqual(entry['position_reconciliation']['reason'], 'source_sections_incomplete_or_ambiguous')

    def test_an_ascii_collision_is_reviewed_and_never_merged_by_the_shared_comparison(self):
        html = page('PFL Lyon', '19 décembre 2026', [row('Nguyễn Văn', 'Zed Ray', 'nguyen-van', 'zed-ray')])
        existing = [{'event_id': 'pfl-lyon', 'fighter_a': 'Nguyen Van', 'fighter_b': 'Zed Ray', 'card_position': 0, 'position': 0}]
        entry = rec.reconcile_event(LYON, existing, html)
        self.assertEqual(entry['identity_resolution']['status'], 'unresolved')
        self.assertEqual([p['kind'] for p in entry['proposals']], ['review_discrepancy'])
        self.assertEqual(entry['proposals'][0]['payload']['resemblance'], 'n2_sensitive')
        self.assertEqual(entry['position_reconciliation']['reason'], 'source_sections_incomplete_or_ambiguous')


    def test_an_incomplete_fight_is_still_a_technical_error_not_an_identity_refusal(self):
        existing = [{'event_id': 'pfl-lyon', 'fighter_a': 'Νίκος', 'fighter_b': '', 'card_position': 0, 'position': 0}]
        self.assertEqual(rec._legacy_key_unavailable_fights(existing, []), 0)
        with self.assertRaises(ValueError):
            rec.reconcile_event(LYON, existing, non_latin_page('greek'))


FULL_CARD = [{'event_id': 'pfl-lyon', 'position': 7, 'is_active': True, 'name': 'Carte complète'}]


def sectioned_page(rows):
    return ('<html><body><h1>PFL Lyon</h1><p>19 décembre 2026</p><div id="fight_card_component">'
            f'<h2>Main Card</h2>{"".join(rows)}</div></body></html>')


def stored_lyon(first, second, position):
    return {'event_id': 'pfl-lyon', 'fighter_a': first, 'fighter_b': second, 'card_position': 7, 'position': position}


GREEK_ROW = row('Νίκος Παπαδόπουλος', 'Γιώργος Ιωάννου', 'nikos-p', 'giorgos-i')
LATIN_A = row('Boris Atangana', 'Bryan Battle', 'boris-atangana', 'bryan-battle')
LATIN_B = row('Denis Goltsov', 'Test Opponent', 'denis-goltsov', 'test-opponent')
LATIN_C = row('Ana Lee', 'Bob Roy', 'ana-lee', 'bob-roy')


class IndependentFightsInAnUnresolvedEventTests(unittest.TestCase):
    def reconcile(self, rows, existing):
        return rec.reconcile_event(LYON, existing, sectioned_page(rows), cards=FULL_CARD)

    def test_reliable_proposals_of_independent_latin_fights_are_kept(self):
        existing = [stored_lyon('Boris Atangana', 'Bryan Battle', 3)]
        mixed = self.reconcile([GREEK_ROW, LATIN_A, LATIN_B, LATIN_C], existing)
        latin_only = self.reconcile([LATIN_A, LATIN_B, LATIN_C], existing)
        self.assertEqual(mixed['identity_resolution']['status'], 'unresolved')
        self.assertNotIn('identity_resolution', latin_only)
        shared = [proposal for proposal in mixed['proposals'] if proposal['kind'] != 'review_discrepancy']
        self.assertEqual(sorted((p['kind'], p['payload']['fighter_a']) for p in shared),
                         sorted((p['kind'], p['payload']['fighter_a']) for p in latin_only['proposals']))
        self.assertEqual(mixed['summary']['add_fight'], 2)
        reviews = [proposal for proposal in mixed['proposals'] if proposal['kind'] == 'review_discrepancy']
        self.assertEqual([proposal['payload']['scope'] for proposal in reviews], ['observed'])
        self.assertTrue(all(proposal['auto_publishable'] is False for proposal in mixed['proposals']))
        self.assertTrue(all(proposal['evidence']['identity_context'] == 'event_has_unrepresentable_legacy_key' for proposal in shared))

    def test_a_latin_fight_resembling_a_non_latin_stored_fight_is_reviewed_not_added(self):
        existing = [stored_lyon('Смит Alexandr Smith', 'Zed Ray', 0)]
        entry = self.reconcile([row('Alexandr Smith', 'Zed Ray', 'alexandr-smith', 'zed-ray')], existing)
        self.assertEqual(entry['summary']['add_fight'], 0)
        self.assertEqual(entry['summary']['blocked'], 0)
        self.assertEqual([p['payload']['resemblance'] for p in entry['proposals']], ['detection'])

    def test_the_whole_card_cannot_be_published_while_one_identity_is_unresolved(self):
        existing = [stored_lyon('Boris Atangana', 'Bryan Battle', 3)]
        entry = self.reconcile([GREEK_ROW, LATIN_A, LATIN_B], existing)
        plan = entry['position_reconciliation']
        self.assertEqual(entry['section_detection']['allocation'], 'complete')
        self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']), ('blocked', 'publication_key_unavailable', False))
        self.assertEqual(plan['position_updates'] + plan['new_fights'] + plan['desired_fights'], [])
        client = Mock(spec=['rpc'])
        report = {'mode': 'pfl_reconciliation_report', 'saved': {'ingest_run_id': 'run-1'}, 'reports': [
            dict(entry, source_evidence={'status': 'verified'})]}
        result = publisher_run(client, report, publish=True)
        self.assertEqual((result['outcome'], result['exit_code'], result['database_writes']), ('publication_blocked', 2, False))
        client.rpc.assert_not_called()

    def test_a_mixed_script_name_also_blocks_the_whole_card(self):
        existing = [stored_lyon('Boris Atangana', 'Bryan Battle', 3)]
        mixed = row('Александр Smith', 'Zed Ray', 'alexandr-smith', 'zed-ray')
        entry = self.reconcile([mixed, LATIN_A], existing)
        self.assertEqual(entry['position_reconciliation']['reason'], 'publication_key_unavailable')
        self.assertFalse(entry['position_reconciliation']['write_plan_valid'])

    def test_a_purely_latin_event_still_gets_a_valid_writing_plan(self):
        existing = [stored_lyon('Boris Atangana', 'Bryan Battle', 3)]
        entry = self.reconcile([LATIN_A, LATIN_B], existing)
        plan = entry['position_reconciliation']
        self.assertNotIn('identity_resolution', entry)
        self.assertEqual((plan['status'], plan['write_plan_valid']), ('ready', True))
        self.assertEqual(len(plan['new_fights']), 1)
        self.assertEqual(len(plan['position_updates']), 1)

    def test_an_exact_non_latin_fight_next_to_latin_changes_blocks_publication_only_when_writing(self):
        greek_first, greek_second = NON_LATIN_ROWS['greek']
        unchanged = [stored_lyon(greek_first, greek_second, 0)]
        quiet = self.reconcile([GREEK_ROW], unchanged)
        self.assertEqual((quiet['position_reconciliation']['status'], quiet['position_reconciliation']['write_plan_valid']),
                         ('no_changes', True))
        writing = self.reconcile([GREEK_ROW, LATIN_A], unchanged)
        self.assertEqual(writing['position_reconciliation']['reason'], 'publication_key_unavailable')
        self.assertEqual([p['kind'] for p in writing['proposals']], ['add_fight'])


class IdentityResolutionStatusTests(unittest.TestCase):
    """Indisponibilité de la clé ASCII historique et incertitude réelle d'identité sont deux choses distinctes."""

    def entry(self, rows, existing):
        return rec.reconcile_event(LYON, existing, sectioned_page(rows), cards=FULL_CARD)

    def report(self, rows, existing):
        return rec.build_report([LYON], {'pfl-lyon': existing}, fetcher=lambda url: sectioned_page(rows), cards=FULL_CARD)

    def test_an_exactly_recognised_non_latin_fight_with_a_reliable_latin_addition_is_not_unresolved(self):
        greek_first, greek_second = NON_LATIN_ROWS['greek']
        existing = [stored_lyon(greek_first, greek_second, 0)]
        rows = [GREEK_ROW, LATIN_A]
        entry = self.entry(rows, existing)
        resolution = entry['identity_resolution']
        self.assertEqual(resolution['status'], 'exact_identity')
        self.assertEqual(resolution['legacy_key_status'], 'unavailable')
        self.assertEqual((resolution['fights_without_ascii_key'], resolution['existing_fights_without_ascii_key'],
                          resolution['observed_fights_without_ascii_key']), (1, 1, 1))
        self.assertEqual((resolution['review_items'], resolution['identity_reviews'], resolution['other_proposals']), (0, 0, 1))
        self.assertEqual([proposal['kind'] for proposal in entry['proposals']], ['add_fight'])
        marker = entry['proposals'][0]['evidence']['identity_context']
        self.assertEqual(marker, 'event_has_unrepresentable_legacy_key')
        self.assertNotIn('unresolved', marker)
        report = self.report(rows, existing)
        self.assertEqual(report['errors'], [])
        self.assertEqual(report['identity_unresolved'], [])

    def test_the_whole_card_stays_blocked_even_when_no_identity_is_pending(self):
        greek_first, greek_second = NON_LATIN_ROWS['greek']
        entry = self.entry([GREEK_ROW, LATIN_A], [stored_lyon(greek_first, greek_second, 0)])
        plan = entry['position_reconciliation']
        self.assertEqual(entry['identity_resolution']['status'], 'exact_identity')
        self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']),
                         ('blocked', 'publication_key_unavailable', False))
        self.assertEqual(plan['position_updates'] + plan['new_fights'] + plan['desired_fights'], [])

    def test_a_really_uncertain_non_latin_fight_is_unresolved_with_exact_counters(self):
        rows = [GREEK_ROW]
        entry = self.entry(rows, [])
        resolution = entry['identity_resolution']
        self.assertEqual(resolution['status'], 'unresolved')
        self.assertEqual((resolution['review_items'], resolution['identity_reviews'], resolution['other_proposals']), (1, 1, 0))
        self.assertEqual((resolution['fights_without_ascii_key'], resolution['existing_fights_without_ascii_key'],
                          resolution['observed_fights_without_ascii_key']), (1, 0, 1))
        report = self.report(rows, [])
        self.assertEqual([item['event_id'] for item in report['identity_unresolved']], ['pfl-lyon'])
        self.assertEqual(report['identity_unresolved'][0]['identity_reviews'], 1)

    def test_a_latin_fight_resembling_a_non_latin_stored_fight_is_counted_as_one_identity_review(self):
        existing = [stored_lyon('Смит Alexandr Smith', 'Zed Ray', 0)]
        entry = self.entry([row('Alexandr Smith', 'Zed Ray', 'alexandr-smith', 'zed-ray')], existing)
        resolution = entry['identity_resolution']
        self.assertEqual(resolution['status'], 'unresolved')
        self.assertEqual((resolution['review_items'], resolution['identity_reviews'], resolution['other_proposals']), (1, 1, 0))

    def test_reliable_proposals_and_identity_reviews_are_counted_separately(self):
        existing = [stored_lyon('Boris Atangana', 'Bryan Battle', 3)]
        rows = [GREEK_ROW, LATIN_A, LATIN_B, LATIN_C]
        entry = self.entry(rows, existing)
        resolution = entry['identity_resolution']
        self.assertEqual(resolution['status'], 'unresolved')
        self.assertEqual((resolution['review_items'], resolution['identity_reviews'], resolution['other_proposals']), (1, 1, 2))
        self.assertEqual(len(entry['proposals']), 3)
        self.assertEqual((entry['summary']['add_fight'], entry['summary']['review_discrepancy']), (2, 1))
        report = self.report(rows, existing)
        self.assertEqual(len(report['identity_unresolved']), 1)
        self.assertEqual((report['identity_unresolved'][0]['review_items'], report['identity_unresolved'][0]['other_proposals']), (1, 2))

    def test_a_shared_path_review_is_a_review_item_but_not_an_identity_uncertainty(self):
        greek_first, greek_second = NON_LATIN_ROWS['greek']
        existing = [stored_lyon(greek_first, greek_second, 0), stored_lyon('Ana Lee', 'Bob Roy', 1)]
        rows = [GREEK_ROW, row('Ana Lee', 'Zed Ray', 'ana-lee', 'zed-ray')]
        entry = self.entry(rows, existing)
        resolution = entry['identity_resolution']
        self.assertEqual([proposal['kind'] for proposal in entry['proposals']], ['review_discrepancy'])
        self.assertNotIn('identity_status', entry['proposals'][0]['payload'])
        self.assertEqual((resolution['status'], resolution['review_items'], resolution['identity_reviews']), ('exact_identity', 1, 0))
        self.assertEqual(self.report(rows, existing)['identity_unresolved'], [])

    def test_a_non_latin_fight_present_on_both_sides_is_counted_once_and_different_fights_twice(self):
        greek_first, greek_second = NON_LATIN_ROWS['greek']
        cyrillic_first, cyrillic_second = NON_LATIN_ROWS['cyrillic']
        same = self.entry([GREEK_ROW], [stored_lyon(greek_first, greek_second, 0)])['identity_resolution']
        self.assertEqual((same['fights_without_ascii_key'], same['existing_fights_without_ascii_key'],
                          same['observed_fights_without_ascii_key']), (1, 1, 1))
        different = self.entry([GREEK_ROW], [stored_lyon(cyrillic_first, cyrillic_second, 0)])['identity_resolution']
        self.assertEqual((different['fights_without_ascii_key'], different['existing_fights_without_ascii_key'],
                          different['observed_fights_without_ascii_key']), (2, 1, 1))
        self.assertEqual((different['status'], different['identity_reviews']), ('unresolved', 2))

    def test_the_context_marker_describes_the_key_limit_never_an_identity_uncertainty(self):
        greek_first, greek_second = NON_LATIN_ROWS['greek']
        exact = self.entry([GREEK_ROW, LATIN_A], [stored_lyon(greek_first, greek_second, 0)])
        uncertain = self.entry([GREEK_ROW, LATIN_A, LATIN_B], [stored_lyon('Boris Atangana', 'Bryan Battle', 3)])
        for entry in (exact, uncertain):
            markers = {proposal['evidence'].get('identity_context') for proposal in entry['proposals']
                       if proposal['kind'] == 'add_fight'}
            self.assertEqual(markers, {'event_has_unrepresentable_legacy_key'})
        self.assertEqual(exact['identity_resolution']['status'], 'exact_identity')
        self.assertEqual(uncertain['identity_resolution']['status'], 'unresolved')
        review = next(p for p in uncertain['proposals'] if p['kind'] == 'review_discrepancy')
        self.assertNotIn('identity_context', review['evidence'])
        self.assertEqual(review['payload']['identity_status'], 'unresolved')


def accounted(entry, existing):
    """Chaque combat observé est soit identique à un combat enregistré, soit porté par une proposition."""
    known = {rec.conservative_pair(f['fighter_a'], f['fighter_b']) for f in existing}
    carried = set()
    for proposal in entry['proposals']:
        payload = proposal['payload']
        for first, second in (('fighter_a', 'fighter_b'), ('observed_fighter_a', 'observed_fighter_b')):
            if payload.get(first) and payload.get(second):
                carried.add(rec.conservative_pair(payload[first], payload[second]))
    return [fight for fight in entry['observed_fights']
            if rec.conservative_pair(fight['fighter_a'], fight['fighter_b']) not in known | carried]


COLLISION_PAIRS = (
    ('José', 'Jose'), ('Jose', 'JOSÉ'), ('Nguyễn Văn', 'Nguyen Van'), ('Hà', 'Há'), ('Ha', 'Hà'),
    ('Þór', 'Or'), ('Søren', 'Sren'), ('Weiß', 'Wei'), ('Łukasz', 'Ukasz'), ('Ðorðe', 'Đorđe'),
    ('Ismail', 'İsmail'), ('Smail', 'ısmail'), ('Neas', 'Æneas'), ('Uvre', 'Œuvre'), ('Ore', 'Ðorðe'),
)


class AsciiKeyFaithfulnessTests(unittest.TestCase):
    """La clé ASCII historique n'est utilisée que si elle représente fidèlement l'identité conservatrice."""

    def entry(self, existing_names, observed_rows):
        existing = [stored_lyon(first, second, index) for index, (first, second) in enumerate(existing_names)]
        return rec.reconcile_event(LYON, existing, sectioned_page(observed_rows), cards=FULL_CARD), existing

    def one_fight(self, existing_name, observed_name):
        return self.entry([(existing_name, 'Zed Ray')], [row(observed_name, 'Zed Ray', 'first-slug', 'second-slug')])

    def test_every_collision_pair_is_reviewed_never_merged_in_both_directions(self):
        for first, second in COLLISION_PAIRS:
            for existing_name, observed_name in ((first, second), (second, first)):
                with self.subTest(existing=existing_name, observed=observed_name):
                    entry, existing = self.one_fight(existing_name, observed_name)
                    level = classify_name_pair(existing_name, observed_name)
                    self.assertNotEqual(level, 'identical')
                    self.assertEqual(normalize_name(existing_name), normalize_name(observed_name))
                    self.assertEqual([p['kind'] for p in entry['proposals']], ['review_discrepancy'])
                    self.assertEqual(entry['proposals'][0]['payload']['identity_status'], 'unresolved')
                    self.assertEqual(entry['proposals'][0]['payload']['resemblance'], level)
                    self.assertEqual(entry['identity_resolution']['status'], 'unresolved')
                    self.assertFalse(entry['position_reconciliation']['write_plan_valid'])
                    self.assertEqual(entry['position_reconciliation']['reason'], 'fight_identity_ambiguous')
                    self.assertEqual(len(entry['observed_fights']), 1)
                    self.assertEqual(accounted(entry, existing), [])

    def test_proposals_are_empty_exactly_when_the_identity_is_conservatively_identical(self):
        for first, second, expected in LEVEL_VECTORS:
            for existing_name, observed_name in ((first, second), (second, first)):
                with self.subTest(existing=ascii(existing_name), observed=ascii(observed_name), level=expected):
                    entry, existing = self.one_fight(existing_name, observed_name)
                    self.assertEqual(entry['proposals'] == [], expected == 'identical')
                    self.assertEqual(accounted(entry, existing), [])

    def test_identical_names_with_special_letters_are_still_matched(self):
        for name in ('Þór Smith', 'Søren Lee', 'Weiß Müller', 'Łukasz Brzeski', 'Ðorðe Petrov', 'İsmail Kaya', 'Nguyễn Văn'):
            with self.subTest(name=name):
                entry, existing = self.one_fight(name, name)
                self.assertEqual(entry['proposals'], [])
                self.assertNotIn('identity_resolution', entry)
                plan = entry['position_reconciliation']
                self.assertEqual((plan['status'], plan['write_plan_valid']), ('no_changes', True))

    def test_ordinary_latin_names_keep_exactly_the_shared_comparison(self):
        existing_names = [('Boris Atangana', 'Bryan Battle')]
        rows = [LATIN_A, LATIN_B, LATIN_C]
        entry, existing = self.entry(existing_names, rows)
        shared = compare_event({'id': 'pfl-lyon', 'source_url': LYON['url'], 'source_kind': 'official'},
                               existing, entry['observed_fights'])
        self.assertNotIn('identity_resolution', entry)
        self.assertEqual(sorted((p['kind'], p['payload']['fighter_a']) for p in entry['proposals']),
                         sorted((p['kind'], p['payload']['fighter_a']) for p in shared))
        self.assertEqual(entry['summary']['add_fight'], 2)
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['write_plan_valid']), ('ready', True))

    def test_consistent_accents_on_both_sides_are_not_a_collision(self):
        entry, _existing = self.entry([('José Silva', 'Zed Ray')], [row('José Silva', 'Zed Ray', 'jose-silva', 'zed-ray'), LATIN_A])
        self.assertNotIn('identity_resolution', entry)
        self.assertEqual([p['kind'] for p in entry['proposals']], ['add_fight'])

    def test_typographic_apostrophes_are_one_identity_and_create_no_false_proposal(self):
        for existing_pair, observed_pair in ((("Conor O'Brien", "Pat O'Hara"), ("Conor O\u2019Brien", "Pat O\u2019Hara")),
                                             (("Conor O\u2019Brien", "Pat O\u2019Hara"), ("Conor O'Brien", "Pat O'Hara")),
                                             (("Conor O'Brien", 'Zed Ray'), ("Conor O\u2019Brien", 'Zed Ray'))):
            with self.subTest(existing=existing_pair, observed=observed_pair):
                entry, _existing = self.entry([existing_pair], [row(*observed_pair, 'first-slug', 'second-slug')])
                self.assertEqual(entry['proposals'], [])
                self.assertEqual(entry['identity_resolution']['status'], 'exact_identity')
                plan = entry['position_reconciliation']
                self.assertEqual((plan['status'], plan['write_plan_valid']), ('no_changes', True))

    def test_lookalike_observed_fights_are_both_kept_and_both_reviewed(self):
        rows = [row('Þór Smith', 'Zed Ray', 'a-1', 'b-1'), row('Or Smith', 'Zed Ray', 'a-2', 'b-2')]
        entry, existing = self.entry([], rows)
        self.assertEqual(len(entry['observed_fights']), 2)
        self.assertEqual([p['kind'] for p in entry['proposals']], ['review_discrepancy', 'review_discrepancy'])
        self.assertEqual(entry['summary']['add_fight'], 0)
        self.assertEqual(accounted(entry, existing), [])
        self.assertEqual(entry['position_reconciliation']['reason'], 'fight_identity_ambiguous')

    def test_a_name_colliding_across_different_fights_blocks_the_whole_plan(self):
        rows = [row('Þór Smith', 'Zed Ray', 'a-1', 'b-1'), row('Or Smith', 'Bob Roy', 'a-2', 'b-2')]
        entry, existing = self.entry([], rows)
        self.assertEqual(len(entry['observed_fights']), 2)
        self.assertEqual([p['kind'] for p in entry['proposals']], ['review_discrepancy', 'review_discrepancy'])
        self.assertEqual(accounted(entry, existing), [])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']), ('blocked', 'publication_key_unavailable', False))

    def test_a_fight_whose_two_fighters_share_an_ascii_key_is_reviewed_and_blocks_the_plan(self):
        rows = [row('Þór Smith', 'Or Smith', 'a-1', 'b-1'), LATIN_A]
        entry, existing = self.entry([('Boris Atangana', 'Bryan Battle')], rows)
        self.assertEqual(len(entry['observed_fights']), 2)
        self.assertEqual([p['kind'] for p in entry['proposals']], ['review_discrepancy'])
        self.assertEqual(accounted(entry, existing), [])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['reason'], plan['write_plan_valid']), ('publication_key_unavailable', False))

    def test_collision_next_to_ordinary_fights_keeps_their_reliable_proposals(self):
        rows = [row('Þór Smith', 'Zed Ray', 'a-1', 'b-1'), LATIN_B, LATIN_C]
        entry, existing = self.entry([('Or Smith', 'Zed Ray')], rows)
        kinds = sorted(p['kind'] for p in entry['proposals'])
        self.assertEqual(kinds, ['add_fight', 'add_fight', 'review_discrepancy'])
        self.assertEqual(entry['identity_resolution']['status'], 'unresolved')
        self.assertEqual(accounted(entry, existing), [])
        self.assertEqual(entry['position_reconciliation']['write_plan_valid'], False)

    def test_proposals_are_deterministic_and_idempotent_for_the_journal(self):
        rows = [row('Þór Smith', 'Zed Ray', 'a-1', 'b-1'), row('Or Smith', 'Bob Roy', 'a-2', 'b-2'), LATIN_A]
        first, _existing = self.entry([('Weiß', 'Zed Ray')], rows)
        second, _existing = self.entry([('Weiß', 'Zed Ray')], rows)
        self.assertEqual(comparable(first)['proposals'], comparable(second)['proposals'])
        self.assertEqual(first['identity_resolution'], second['identity_resolution'])

    def test_unfaithful_names_are_computed_per_event_with_collisions_and_splits(self):
        collision = rec._legacy_unfaithful_names([stored_lyon('José', 'Zed Ray', 0)], [seen_fight('Jose', 'Zed Ray')])
        self.assertEqual(collision, frozenset({'josé', 'jose'}))
        split = rec._legacy_unfaithful_names([stored_lyon("Conor O'Brien", 'Zed Ray', 0)], [seen_fight('Conor O\u2019Brien', 'Zed Ray')])
        self.assertEqual(split, frozenset({"conor o'brien"}))
        self.assertEqual(rec._legacy_unfaithful_names([stored_lyon('Boris Atangana', 'Bryan Battle', 0)], []), frozenset())
        self.assertFalse(rec._legacy_key_available({'fighter_a': 'Þór Smith', 'fighter_b': 'Or Smith'}))
        self.assertFalse(rec._legacy_key_available({'fighter_a': 'José', 'fighter_b': 'Zed Ray'}, collision))
        self.assertTrue(rec._legacy_key_available({'fighter_a': 'Þór Smith', 'fighter_b': 'Zed Ray'}))

    def test_the_shared_comparator_used_by_ufc_is_untouched(self):
        import update_reconciliation
        self.assertIs(rec.compare_event, update_reconciliation.compare_event)
        self.assertIs(rec.pair_key, update_reconciliation.pair_key)
        self.assertIs(rec.normalize_name, update_reconciliation.normalize_name)
        self.assertEqual([normalize_name(name) for name in ('Þór', 'Søren', 'Weiß', 'Łukasz', 'José')],
                         ['or', 'sren', 'wei', 'ukasz', 'jose'])
        event = {'id': 'x', 'source_url': 'https://example.test', 'source_kind': 'official'}
        merged = compare_event(event, [{'fighter_a': 'José', 'fighter_b': 'Zed Ray'}], [{'fighter_a': 'Jose', 'fighter_b': 'Zed Ray'}])
        self.assertEqual(merged, [])


def sql_pair_token(first, second):
    """Émulation Python de public.pfl_position_pair_v1 (docs/proposals/pfl_position_reconciliation_v1.sql).

    Même clé que normalize_name() ; la fonction SQL refuse une paire vide ou dont les deux clés sont égales.
    Cette émulation traduit la lecture du SQL : elle n'a pas été exécutée sur PostgreSQL.
    """
    key_first, key_second = normalize_name(first), normalize_name(second)
    if not key_first or not key_second or key_first == key_second:
        return None
    return tuple(sorted((key_first, key_second)))


def sql_would_refuse(entry, stored_fights):
    """Refus que la fonction SQL opposerait à un plan Python « ready » (émulation des contrôles à clé ASCII)."""
    plan = entry['position_reconciliation']
    desired_existing = {sql_pair_token(item['fighter_a'], item['fighter_b'])
                        for item in plan['desired_fights'] if item['existing']}
    seen_names = []
    for fight in entry['observed_fights']:
        token = sql_pair_token(fight['fighter_a'], fight['fighter_b'])
        if token is None:
            return 'invalid_fighter_pair'
        for name in token:
            if name in seen_names:
                return 'fighter_appears_in_multiple_fights'
            seen_names.append(name)
    for fight in stored_fights:
        if sql_pair_token(fight['fighter_a'], fight['fighter_b']) not in desired_existing:
            return 'active_fight_not_in_plan'
    return None


STRAIGHT, CURLY = "Conor O'Brien", "Conor O\u2019Brien"


class PlanSqlKeyConsistencyTests(unittest.TestCase):
    """Le plan Python n'est « ready » que si la clé SQL (ASCII) représente fidèlement toutes les identités."""

    def entry(self, existing_names, observed_rows):
        existing = [stored_lyon(first, second, index) for index, (first, second) in enumerate(existing_names)]
        return rec.reconcile_event(LYON, existing, sectioned_page(observed_rows), cards=FULL_CARD), existing

    def swapped(self, stored_name, observed_name):
        return self.entry([('Boris Atangana', 'Bryan Battle'), (stored_name, 'Zed Ray')],
                          [row(observed_name, 'Zed Ray', 'a-1', 'b-1'), row('Boris Atangana', 'Bryan Battle', 'c-1', 'd-1')])

    def test_typographic_apostrophe_with_moves_is_blocked_in_both_directions(self):
        for stored_name, observed_name in ((STRAIGHT, CURLY), (CURLY, STRAIGHT)):
            with self.subTest(stored=stored_name, observed=observed_name):
                self.assertEqual(classify_name_pair(stored_name, observed_name), 'identical')
                entry, existing = self.swapped(stored_name, observed_name)
                self.assertEqual(entry['proposals'], [])
                self.assertEqual(entry['identity_resolution']['status'], 'exact_identity')
                plan = entry['position_reconciliation']
                self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']),
                                 ('blocked', 'publication_key_unavailable', False))
                self.assertFalse(plan['final_positions_unique'])
                for field in ('desired_fights', 'position_updates', 'new_fights', 'occupied_target_collisions'):
                    self.assertEqual(plan[field], [])
                # Sans ce garde, la fonction SQL refuserait la carte : le plan Python aurait été « ready » à tort.
                self.assertEqual(sql_pair_token(*(stored_name, 'Zed Ray')) == sql_pair_token(*(observed_name, 'Zed Ray')), False)

    def test_blocked_plan_makes_no_rpc_call_and_cannot_be_published(self):
        import pfl_position_publisher
        from unittest.mock import Mock
        entry, _existing = self.swapped(STRAIGHT, CURLY)
        entry['source_evidence'] = {'status': 'verified'}
        report = {'mode': 'pfl_reconciliation_report', 'saved': {'ingest_run_id': 'run-1'}, 'reports': [entry]}
        client = Mock(spec=['rpc'])
        published = pfl_position_publisher.run(client, report, publish=True)
        self.assertEqual((published['outcome'], published['exit_code'], published['database_writes']),
                         ('publication_blocked', 2, False))
        self.assertEqual(published['events'][0]['status'], 'blocked')
        self.assertEqual(published['events'][0]['reason'], 'publication_key_unavailable')
        previewed = pfl_position_publisher.run(client, report, publish=False)
        self.assertEqual((previewed['outcome'], previewed['database_writes']), ('preview', False))
        self.assertEqual(previewed['events'][0]['status'], 'blocked')
        client.rpc.assert_not_called()

    def test_new_fight_does_not_hide_an_unfaithful_name_on_a_stored_fight(self):
        entry, existing = self.entry([(STRAIGHT, 'Zed Ray')],
                                     [row(CURLY, 'Zed Ray', 'a-1', 'b-1'), row('Dan Smith', 'Ana Lee', 'c-1', 'd-1')])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']), ('blocked', 'publication_key_unavailable', False))
        self.assertEqual(plan['new_fights'], [])
        self.assertEqual([p['kind'] for p in entry['proposals']], ['add_fight'])
        self.assertFalse(entry['proposals'][0]['auto_publishable'])

    def test_event_without_change_is_not_blocked_by_the_guard(self):
        import pfl_position_publisher
        from unittest.mock import Mock
        entry, _existing = self.entry([(STRAIGHT, 'Zed Ray')], [row(CURLY, 'Zed Ray', 'a-1', 'b-1')])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['write_plan_valid']), ('no_changes', True))
        self.assertEqual(entry['identity_resolution']['status'], 'exact_identity')
        client = Mock(spec=['rpc'])
        result = pfl_position_publisher.run(client, {'mode': 'pfl_reconciliation_report', 'saved': {'ingest_run_id': 'run-1'},
                                                     'reports': [entry]}, publish=True)
        self.assertEqual((result['outcome'], result['exit_code']), ('no_change', 0))
        client.rpc.assert_not_called()

    def test_faithful_names_with_special_letters_and_a_single_apostrophe_spelling_stay_ready(self):
        for stored_name, observed_name in (('Þór Smith', 'Þór Smith'), ('Weiß Müller', 'Weiß Müller'),
                                           ("Dan O'Neil", "Dan O'Neil"), ('Dan O\u2019Neil', 'Dan O\u2019Neil')):
            with self.subTest(name=observed_name):
                entry, existing = self.swapped(stored_name, observed_name)
                plan = entry['position_reconciliation']
                self.assertEqual((plan['status'], plan['write_plan_valid']), ('ready', True))
                self.assertEqual(len(plan['position_updates']), 2)
                self.assertIsNone(sql_would_refuse(entry, existing))

    def test_a_new_fight_with_one_apostrophe_spelling_stays_ready(self):
        entry, existing = self.entry([('Boris Atangana', 'Bryan Battle')],
                                     [row('Boris Atangana', 'Bryan Battle', 'c-1', 'd-1'), row('Dan O\u2019Neil', 'Ana Lee', 'e-1', 'f-1')])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['write_plan_valid'], len(plan['new_fights'])), ('ready', True, 1))
        self.assertIsNone(sql_would_refuse(entry, existing))

    def test_collisions_keep_their_blocking_reasons(self):
        for first, second in COLLISION_PAIRS:
            with self.subTest(first=first, second=second):
                entry, _existing = self.swapped(first, second)
                plan = entry['position_reconciliation']
                self.assertFalse(plan['write_plan_valid'])
                self.assertIn(plan['reason'], ('fight_identity_ambiguous', 'publication_key_unavailable'))
                self.assertEqual(entry['identity_resolution']['status'], 'unresolved')

    def test_no_ready_plan_is_ever_refused_by_the_sql_ascii_key(self):
        scenarios = [self.swapped(a, b) for a, b in COLLISION_PAIRS]
        scenarios += [self.swapped(b, a) for a, b in COLLISION_PAIRS]
        scenarios += [self.swapped(STRAIGHT, CURLY), self.swapped(CURLY, STRAIGHT), self.swapped('Ana Lee', 'Ana Lee'),
                      self.swapped('Þór Smith', 'Þór Smith'), self.swapped('Nguyễn Văn', 'Nguyễn Văn')]
        scenarios.append(self.entry([], [row('Þór Smith', 'Zed Ray', 'a-1', 'b-1'), row('Or Smith', 'Bob Roy', 'a-2', 'b-2')]))
        scenarios.append(self.entry([], [row('Þór Smith', 'Or Smith', 'a-1', 'b-1'), row('Ana Lee', 'Bob Roy', 'a-2', 'b-2')]))
        scenarios.append(self.entry([(STRAIGHT, 'Zed Ray')], [row(CURLY, 'Zed Ray', 'a-1', 'b-1'), row('Dan Smith', 'Ana Lee', 'c-1', 'd-1')]))
        ready = 0
        for entry, existing in scenarios:
            plan = entry['position_reconciliation']
            if plan['status'] == 'ready':
                ready += 1
                self.assertIsNone(sql_would_refuse(entry, existing), (existing, entry['observed_fights']))
        self.assertGreaterEqual(ready, 3)


def reconcile_names(existing_names, observed_rows):
    existing = [stored_lyon(first, second, index) for index, (first, second) in enumerate(existing_names)]
    return rec.reconcile_event(LYON, existing, sectioned_page(observed_rows), cards=FULL_CARD), existing


def repeated_fighter_cases():
    """S1, S2, S4, S5 : un même combattant figure dans plusieurs combats observés, avec un plan à publier."""
    return {
        'S1 deux combats, ordres inversés': (
            [('Ana Lee', 'Zed Ray'), ('Ana Lee', 'Bob Roy')],
            [row('Ana Lee', 'Bob Roy', 'a-1', 'b-1'), row('Ana Lee', 'Zed Ray', 'a-1', 'c-1')]),
        'S2 nouveau combat répétant un combattant': (
            [('Ana Lee', 'Zed Ray'), ('Cal Roy', 'Bob Roy')],
            [row('Ana Lee', 'Zed Ray', 'a-1', 'b-1'), row('Cal Roy', 'Bob Roy', 'c-1', 'd-1'),
             row('Ana Lee', 'Eli Fox', 'a-1', 'e-1')]),
        'S4 même combattant en première puis en seconde position': (
            [('Ana Lee', 'Zed Ray'), ('Bob Roy', 'Ana Lee')],
            [row('Bob Roy', 'Ana Lee', 'b-1', 'a-1'), row('Ana Lee', 'Zed Ray', 'a-1', 'c-1')]),
        'S5 graphies de casse différentes': (
            [('Ana Lee', 'Zed Ray'), ('ana lee', 'Bob Roy')],
            [row('ana lee', 'Bob Roy', 'a-1', 'b-1'), row('Ana Lee', 'Zed Ray', 'a-1', 'c-1')]),
    }


def sql_name_key(name):
    """Port Python indépendant de la normalisation de public.pfl_position_pair_v1 (lecture du SQL, non exécuté)."""
    import re as _re
    import unicodedata as _unicodedata
    text = _unicodedata.normalize('NFKD', name.strip())
    text = ''.join(char for char in text if ord(char) < 128)
    text = ''.join(char.lower() if 'A' <= char <= 'Z' else char for char in text)
    return _re.sub(r'[^a-z0-9]+', ' ', text).strip()


def sql_repeated_name(observed_fights):
    """Boucle des combats observés de la fonction SQL : vrai si une clé ASCII figure dans deux combats."""
    seen = []
    for fight in observed_fights:
        for name in sorted({sql_name_key(fight['fighter_a']), sql_name_key(fight['fighter_b'])}):
            if name in seen:
                return True
            seen.append(name)
    return False


class StubRpcClient:
    """Client de publication simulé : compte les appels RPC et répond comme un refus SQL."""

    def __init__(self):
        self.calls = []

    def rpc(self, name, arguments):
        self.calls.append((name, arguments))
        return self

    def execute(self):
        return type('Response', (), {'data': [{'status': 'review_required', 'agenda_writes': False}]})()


def published_report(entry):
    entry['source_evidence'] = {'status': 'verified'}
    return {'mode': 'pfl_reconciliation_report', 'saved': {'ingest_run_id': 'run-1'}, 'reports': [entry]}


class RepeatedFighterGuardTests(unittest.TestCase):
    """Un plan « ready » ne peut pas contenir un combattant répété : SQL le refuserait (fighter_appears_in_multiple_fights)."""

    def test_repeated_fighter_blocks_the_plan_with_the_sql_reason(self):
        for label, (existing_names, rows) in repeated_fighter_cases().items():
            with self.subTest(case=label):
                entry, existing = reconcile_names(existing_names, rows)
                plan = entry['position_reconciliation']
                self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']),
                                 ('blocked', 'fighter_appears_in_multiple_fights', False))
                self.assertFalse(plan['final_positions_unique'])
                for field in ('desired_fights', 'position_updates', 'new_fights', 'occupied_target_collisions'):
                    self.assertEqual(plan[field], [])
                self.assertTrue(sql_repeated_name(entry['observed_fights']))
                for proposal in entry['proposals']:
                    self.assertFalse(proposal.get('auto_publishable'))

    def test_blocked_plans_make_no_rpc_call_and_report_publication_blocked(self):
        for label, (existing_names, rows) in repeated_fighter_cases().items():
            with self.subTest(case=label):
                entry, _existing = reconcile_names(existing_names, rows)
                client = StubRpcClient()
                result = publisher_run(client, published_report(entry), publish=True)
                self.assertEqual((result['outcome'], result['exit_code'], result['database_writes']),
                                 ('publication_blocked', 2, False))
                self.assertEqual((result['events'][0]['status'], result['events'][0]['reason']),
                                 ('blocked', 'fighter_appears_in_multiple_fights'))
                self.assertEqual(client.calls, [])

    def test_ordinary_card_without_stable_provider_identity_is_blocked_before_rpc(self):
        entry, existing = reconcile_names([('Ana Lee', 'Zed Ray'), ('Cal Roy', 'Bob Roy')],
                                          [row('Cal Roy', 'Bob Roy', 'c-1', 'd-1'), row('Ana Lee', 'Zed Ray', 'a-1', 'b-1')])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['write_plan_valid'], len(plan['position_updates'])), ('ready', True, 2))
        self.assertIsNone(sql_would_refuse(entry, existing))
        self.assertFalse(sql_repeated_name(entry['observed_fights']))
        client = StubRpcClient()
        result = publisher_run(client, published_report(entry), publish=True)
        self.assertEqual(client.calls, [])
        self.assertEqual(result['events'][0]['reason'], 'stable_fight_identity_unavailable')
        self.assertIs(result['database_writes'], False)

    def test_a_repetition_only_in_the_stored_fights_keeps_its_existing_reason(self):
        entry, _existing = reconcile_names([('Ana Lee', 'Zed Ray'), ('Ana Lee', 'Bob Roy')],
                                           [row('Ana Lee', 'Zed Ray', 'a-1', 'b-1'), row('Cal Roy', 'Dan Fox', 'c-1', 'd-1')])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']),
                         ('blocked', 'existing_fights_missing_from_complete_source', False))
        client = StubRpcClient()
        publisher_run(client, published_report(entry), publish=True)
        self.assertEqual(client.calls, [])

    def test_no_changes_is_not_blocked_by_a_repeated_fighter(self):
        entry, _existing = reconcile_names([('Ana Lee', 'Zed Ray'), ('Ana Lee', 'Bob Roy')],
                                           [row('Ana Lee', 'Zed Ray', 'a-1', 'b-1'), row('Ana Lee', 'Bob Roy', 'a-1', 'c-1')])
        plan = entry['position_reconciliation']
        self.assertEqual((plan['status'], plan['reason'], plan['write_plan_valid']), ('no_changes', '', True))
        client = StubRpcClient()
        result = publisher_run(client, published_report(entry), publish=True)
        self.assertEqual((result['outcome'], result['exit_code']), ('no_change', 0))
        self.assertEqual(client.calls, [])

    def test_publication_key_unavailable_keeps_priority_over_the_repetition(self):
        entry, _existing = reconcile_names([('José Silva', 'Zed Ray'), ('Jose Silva', 'Bob Roy')],
                                           [row('Jose Silva', 'Bob Roy', 'a-1', 'b-1'), row('José Silva', 'Zed Ray', 'c-1', 'd-1')])
        self.assertEqual(entry['position_reconciliation']['reason'], 'publication_key_unavailable')
        entry, _existing = self.apostrophe_entry()
        self.assertEqual(entry['position_reconciliation']['reason'], 'publication_key_unavailable')

    def apostrophe_entry(self):
        return reconcile_names([('Boris Atangana', 'Bryan Battle'), (STRAIGHT, 'Zed Ray')],
                               [row(CURLY, 'Zed Ray', 'a-1', 'b-1'), row('Boris Atangana', 'Bryan Battle', 'c-1', 'd-1')])

    def test_names_are_compared_with_the_same_normalization_as_the_sql_function(self):
        import update_reconciliation
        self.assertIs(rec.normalize_name, update_reconciliation.normalize_name)
        for name in ('Ana Lee', 'ANA  LEE', 'Ana-Lee', "Ana O'Lee", 'Ana O\u2019Lee', 'Élodie Yañez', 'Straße', 'Æneas',
                     'ﬀernandez', 'Łukasz Brzeski', 'Ødegaard', '  Zed   Ray ', 'Dr. Ana Lee', 'Ana\tLee'):
            with self.subTest(name=name):
                self.assertEqual(normalize_name(name), sql_name_key(name))
        # Casse et espaces : même identité conservatrice, donc même combattant répété. Ponctuation : la clé ASCII de SQL
        # les confond alors que l'identité conservatrice les distingue, le garde de clé (B+P) garde la priorité.
        for first, second, reason in (('Ana Lee', 'ANA  LEE', 'fighter_appears_in_multiple_fights'),
                                      ('Ana Lee', ' ana lee ', 'fighter_appears_in_multiple_fights'),
                                      ('Ana Lee', 'Ana-Lee', 'publication_key_unavailable'),
                                      ("Ana O'Lee", 'Ana O Lee', 'publication_key_unavailable'),
                                      ('Ana Lee', 'Ana Lee.', 'publication_key_unavailable')):
            with self.subTest(first=first, second=second):
                self.assertEqual(normalize_name(first), normalize_name(second))
                entry, _existing = reconcile_names(
                    [(first, 'Zed Ray'), (second, 'Bob Roy')],
                    [row(second, 'Bob Roy', 'a-1', 'b-1'), row(first, 'Zed Ray', 'c-1', 'd-1')])
                self.assertEqual(entry['position_reconciliation']['reason'], reason)
                self.assertFalse(entry['position_reconciliation']['write_plan_valid'])
        entry, _existing = reconcile_names([('Ana Lee', 'Zed Ray'), ('Ana Leen', 'Bob Roy')],
                                           [row('Ana Leen', 'Bob Roy', 'a-1', 'b-1'), row('Ana Lee', 'Zed Ray', 'c-1', 'd-1')])
        self.assertEqual(entry['position_reconciliation']['status'], 'ready')

    def test_the_guard_agrees_with_the_sql_loop_on_every_scenario(self):
        scenarios = [reconcile_names(*case)[0] for case in repeated_fighter_cases().values()]
        scenarios.append(reconcile_names([('Ana Lee', 'Zed Ray'), ('Cal Roy', 'Bob Roy')],
                                         [row('Cal Roy', 'Bob Roy', 'c-1', 'd-1'), row('Ana Lee', 'Zed Ray', 'a-1', 'b-1')])[0])
        scenarios.append(reconcile_names([('Ana Lee', 'Zed Ray')], [row('Ana Lee', 'Zed Ray', 'a-1', 'b-1')])[0])
        for entry in scenarios:
            expected = sql_repeated_name(entry['observed_fights'])
            self.assertEqual(bool(rec._legacy_repeated_names(entry['observed_fights'])), expected)
            if expected and entry['position_reconciliation']['status'] != 'no_changes':
                self.assertFalse(entry['position_reconciliation']['write_plan_valid'])


def seen_fight(first, second):
    return {'fighter_a': first, 'fighter_b': second, 'card_position': 7, 'position': 0}


def fetcher_for(pages):
    return lambda url: pages[url]


class MultiEventReportTests(unittest.TestCase):
    def build(self, lyon_html, lyon_existing=None, paris_existing=None):
        pages = {LYON['url']: lyon_html,
                 PARIS['url']: page('PFL Paris', '20 décembre 2026', LATIN_ROWS)}
        fights = {'pfl-lyon': lyon_existing or [], 'pfl-paris': paris_existing or []}
        return rec.build_report([LYON, PARIS], fights, fetcher=fetcher_for(pages), cards=lyon_cards() + paris_cards())

    def test_one_unresolved_event_does_not_fail_the_whole_report(self):
        report = self.build(non_latin_page('greek'))
        self.assertEqual(report['errors'], [])
        self.assertTrue(report['coverage']['complete'])
        self.assertEqual(report['events_observed'], 2)
        self.assertEqual([item['event_id'] for item in report['identity_unresolved']], ['pfl-lyon'])
        self.assertIs(report['automatic_publication'], False)

    def test_independent_events_keep_exactly_the_same_result(self):
        report = self.build(non_latin_page('greek'))
        alone = rec.reconcile_event(PARIS, [], page('PFL Paris', '20 décembre 2026', LATIN_ROWS), cards=paris_cards())
        paris = next(entry for entry in report['reports'] if entry['event_id'] == 'pfl-paris')
        self.assertEqual(comparable(paris), comparable(alone))
        self.assertEqual(paris['summary']['add_fight'], 2)
        baseline = self.build(page('PFL Lyon', '19 décembre 2026', LATIN_ROWS))
        baseline_paris = next(entry for entry in baseline['reports'] if entry['event_id'] == 'pfl-paris')
        self.assertEqual(comparable(paris), comparable(baseline_paris))

    def test_a_technical_error_in_one_event_is_reported_apart_from_identity_refusals(self):
        broken = [{'event_id': 'pfl-lyon', 'fighter_a': 'Old A', 'fighter_b': '', 'card_position': 0, 'position': 0}]
        report = self.build(page('PFL Lyon', '19 décembre 2026', LATIN_ROWS), lyon_existing=broken)
        self.assertEqual([item['event_id'] for item in report['errors']], ['pfl-lyon'])
        self.assertEqual(report['identity_unresolved'], [])
        self.assertFalse(report['coverage']['complete'])
        self.assertEqual([entry['event_id'] for entry in report['reports']], ['pfl-paris'])


class FakeQuery:
    def __init__(self, rows):
        self.rows = rows

    def select(self, *args, **kwargs):
        return self

    def eq(self, *args, **kwargs):
        return self

    def in_(self, *args, **kwargs):
        return self

    def execute(self):
        return SimpleNamespace(data=self.rows)


class FakeRpc:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return SimpleNamespace(data=self.data)


class FakeClient:
    """Lecture seule : aucune méthode d'écriture de table n'existe ; seul le RPC du journal est journalisé."""

    def __init__(self, events, cards, fights):
        self.tables = {'events': events, 'event_cards': cards, 'fights': fights}
        self.calls = []

    def table(self, name):
        return FakeQuery(self.tables[name])

    def rpc(self, name, params):
        self.calls.append((name, params))
        return FakeRpc({'ingest_run_id': 'run-1'})


def candidate(event, html, date):
    return {rec.normalized_slug(event['url'], date): {
        'source_url': event['url'], 'date': date, 'card_html': html, 'page_html': html,
        'evidence': {'status': 'verified', 'reason': ''}}}


class MainEntryPointTests(unittest.TestCase):
    def run_main(self, client, candidates):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'report.json'
            argv = ['pfl_reconciliation.py', '--discovery', 'unused.json', '--output', str(output), '--apply']
            stdout = io.StringIO()
            with patch('sys.argv', argv), patch.object(rec, 'supabase_client', return_value=client), \
                    patch.object(rec, 'load_discovery_candidates', return_value=candidates), \
                    contextlib.redirect_stdout(stdout):
                code = rec.main()
            return code, json.loads(stdout.getvalue()), json.loads(output.read_text(encoding='utf-8'))

    def candidates(self, lyon_html):
        found = candidate(LYON, lyon_html, '2026-12-19')
        found.update(candidate(PARIS, page('PFL Paris', '20 décembre 2026', LATIN_ROWS), '2026-12-20'))
        return found

    def test_main_saves_the_complete_report_when_one_event_has_an_unresolved_identity(self):
        client = FakeClient([dict(LYON), dict(PARIS)], lyon_cards() + paris_cards(), [])
        code, printed, saved = self.run_main(client, self.candidates(non_latin_page('arabic')))
        self.assertEqual(code, 0)
        self.assertEqual((printed['errors'], printed['identity_unresolved'], printed['coverage_complete']), (0, 1, True))
        self.assertEqual(printed['saved'], {'ingest_run_id': 'run-1'})
        self.assertIsNone(printed['save_blocked'])
        self.assertEqual([name for name, _ in client.calls], ['record_pfl_reconciliation_v2'])
        journaled = client.calls[0][1]['p_report']['extra']['report']
        self.assertEqual(journaled['errors'], [])
        self.assertEqual(len(journaled['reports']), 2)
        self.assertEqual([item['event_id'] for item in saved['identity_unresolved']], ['pfl-lyon'])
        self.assertIs(saved['automatic_publication'], False)

    def test_main_still_refuses_to_save_after_a_real_technical_error(self):
        broken = [{'event_id': 'pfl-lyon', 'fighter_a': 'Old A', 'fighter_b': '', 'card_position': 0, 'position': 0}]
        client = FakeClient([dict(LYON), dict(PARIS)], lyon_cards() + paris_cards(), broken)
        code, printed, saved = self.run_main(client, self.candidates(page('PFL Lyon', '19 décembre 2026', LATIN_ROWS)))
        self.assertEqual(code, 2)
        self.assertEqual(printed['errors'], 1)
        self.assertEqual(printed['save_blocked'], 'collecte_incomplete_or_source_validation_failed')
        self.assertEqual(client.calls, [])
        self.assertNotIn('saved', saved)


if __name__ == '__main__':
    unittest.main()

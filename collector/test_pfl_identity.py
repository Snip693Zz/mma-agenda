"""Contrat d'identité PFL : identité conservatrice, clé ASCII et ``recall_keys_v1``."""
import json
import unicodedata
import unittest
from pathlib import Path

from pfl_identity import (
    RECALL_KEYS_VERSION,
    ascii_key,
    conservative_name,
    conservative_pair,
    names_linked,
    recall_keys_v1,
)
from update_reconciliation import normalize_name

CORPUS_PATH = Path(__file__).resolve().parents[1] / 'tests' / 'fixtures' / 'pfl_identity_vectors.json'
CORPUS = json.loads(CORPUS_PATH.read_text(encoding='utf-8'))


class PflIdentityContractTests(unittest.TestCase):
    def test_corpus_is_the_declared_version(self):
        self.assertEqual(CORPUS['version'], 'pfl_identity_vectors_v1')
        self.assertEqual(RECALL_KEYS_VERSION, 'recall_keys_v1')
        self.assertLessEqual({'recall_keys', 'linked', 'conservative', 'ascii'}, set(CORPUS))
        self.assertEqual(len(CORPUS['recall_keys']), 82)
        self.assertEqual(len(CORPUS['linked']), 29)

    def test_recall_keys_match_corpus(self):
        for item in CORPUS['recall_keys']:
            with self.subTest(name=ascii(item['name'])):
                self.assertEqual(list(recall_keys_v1(item['name'])), item['keys'])

    def test_links_match_corpus_and_are_symmetric(self):
        for item in CORPUS['linked']:
            with self.subTest(a=ascii(item['a']), b=ascii(item['b'])):
                self.assertIs(names_linked(item['a'], item['b']), item['linked'])
                self.assertIs(names_linked(item['b'], item['a']), item['linked'])

    def test_conservative_names_match_corpus(self):
        for item in CORPUS['conservative']:
            with self.subTest(name=ascii(item['name'])):
                self.assertEqual(conservative_name(item['name']), item['expected'])

    def test_ascii_key_matches_historic_normalizer(self):
        for item in CORPUS['ascii']:
            with self.subTest(name=ascii(item['name'])):
                self.assertEqual(ascii_key(item['name']), item['expected'])
                self.assertEqual(ascii_key(item['name']), normalize_name(item['name']))

    def test_required_german_and_transliteration_vectors(self):
        self.assertEqual(recall_keys_v1('Müller'), ('mueller', 'muller'))
        self.assertEqual(recall_keys_v1('Mueller'), ('mueller',))
        self.assertEqual(recall_keys_v1('Straße'), ('strasse',))
        self.assertEqual(recall_keys_v1('Strasse'), ('strasse',))
        self.assertEqual(recall_keys_v1('Ødegaard'), ('odegaard',))
        self.assertEqual(recall_keys_v1('Odegaard'), ('odegaard',))
        self.assertEqual(recall_keys_v1('Łukasz'), ('lukasz',))
        self.assertEqual(recall_keys_v1('Lukasz'), ('lukasz',))
        self.assertEqual(recall_keys_v1('Æneas'), ('aeneas',))
        self.assertEqual(recall_keys_v1('Aeneas'), ('aeneas',))

    def test_non_latin_and_mixed_scripts_are_unusable_not_truncated(self):
        for name in ('Νίκος', 'Александр', 'Александр Smith', 'Smith Александр', '李小龍'):
            with self.subTest(name=name):
                self.assertEqual(recall_keys_v1(name), ())
        self.assertFalse(names_linked('Александр Smith', 'Smith'))

    def test_combining_marks_outside_the_first_block_make_a_name_unusable(self):
        for name in ('a\u1dc4bc', 'e\u1ab0lla', 'a\u20d0b', 'a\u0483b', 'Jo\u200bn', 'Jon\u200dJones', 'Jon\ufeff', 'Jon\ufe0f'):
            with self.subTest(name=ascii(name)):
                self.assertEqual(recall_keys_v1(name), ())
        self.assertEqual(recall_keys_v1('\u0301'), ())
        self.assertEqual(recall_keys_v1('Ŀuis'), ())
        self.assertEqual(recall_keys_v1('ŉ'), ())

    def test_precomposed_and_decomposed_names_have_the_same_keys(self):
        self.assertEqual(recall_keys_v1('Mu\u0308ller'), recall_keys_v1('Müller'))
        self.assertEqual(recall_keys_v1('Müller'), ('mueller', 'muller'))
        self.assertEqual(recall_keys_v1('Jose\u0301'), recall_keys_v1('José'))
        self.assertEqual(recall_keys_v1('José'), ('jose',))

    def test_concatenation_collisions_are_documented_and_only_signal_possible_variants(self):
        for first, second in (('Al Kurdi', 'Alk Urdi'), ('Ed Ward', 'Edward'), ('Marc Antoine', 'Mar Cantoine'),
                              ("D'Angelo", 'Dan Gelo'), ('Li Ming', 'Lim Ing'), ('Anne Lee', 'Ann Elee')):
            with self.subTest(first=first, second=second):
                self.assertTrue(names_linked(first, second))
                self.assertNotEqual(conservative_name(first), conservative_name(second))

    def test_recall_keys_never_prove_identity(self):
        for item in CORPUS['linked']:
            if item['linked'] and conservative_name(item['a']) != conservative_name(item['b']):
                with self.subTest(a=ascii(item['a']), b=ascii(item['b'])):
                    self.assertNotEqual(conservative_pair(item['a'], 'Zed Ray'), conservative_pair(item['b'], 'Zed Ray'))

    def test_known_limits_remain_unlinked(self):
        for first, second in (('Đorđe', 'Djordje'), ('Mike', 'Michael'), ('Mac Gregor', 'McGregor')):
            with self.subTest(first=first, second=second):
                self.assertFalse(names_linked(first, second))

    def test_conservative_pair_is_unordered_and_rejects_incomplete_fights(self):
        self.assertEqual(conservative_pair('Jon Jones', 'Zed  Ray'), conservative_pair('zed ray', 'JON JONES'))
        for first, second in (('', 'Zed Ray'), ('Jon Jones', '   '), (None, 'Zed Ray')):
            with self.subTest(first=first, second=second):
                with self.assertRaises(ValueError):
                    conservative_pair(first, second)

    def test_conservative_identity_keeps_accents_and_other_unicode_spaces(self):
        self.assertNotEqual(conservative_name('Müller'), conservative_name('Muller'))
        self.assertNotEqual(conservative_name('Jon\u00a0Jones'), conservative_name('Jon Jones'))
        self.assertEqual(conservative_name('O\u2019Brien'), conservative_name("O'Brien"))

    def test_functions_are_total_and_deterministic(self):
        samples = [None, 0, b'bytes', [], '', ' ', 'A' * 500, 'Jon Jones', 'Müller', '\x00', '\u202e']
        for sample in samples:
            with self.subTest(sample=repr(sample)[:40]):
                self.assertEqual(recall_keys_v1(sample), recall_keys_v1(sample))
                self.assertIsInstance(recall_keys_v1(sample), tuple)
                self.assertIsInstance(conservative_name(sample), str)
        self.assertEqual(recall_keys_v1(None), ())
        self.assertEqual(conservative_name(None), '')

    def test_keys_are_ascii_sorted_and_bounded(self):
        for item in CORPUS['recall_keys']:
            with self.subTest(name=ascii(item['name'])):
                keys = recall_keys_v1(item['name'])
                self.assertEqual(list(keys), sorted(keys))
                self.assertLessEqual(len(keys), 4)
                for key in keys:
                    self.assertTrue(key.isascii())
                    self.assertTrue(all(c.isdigit() or ('a' <= c <= 'z') for c in key))

    def test_unicode_data_version_is_reported_for_parity_diagnostics(self):
        self.assertTrue(unicodedata.unidata_version)


if __name__ == '__main__':
    unittest.main()

"""Contrat d'identité PFL : identité conservatrice, clé ASCII et ``recall_keys_v1``."""
import json
import unicodedata
from pathlib import Path

import pytest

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


def test_corpus_is_the_declared_version():
    assert CORPUS['version'] == 'pfl_identity_vectors_v1'
    assert RECALL_KEYS_VERSION == 'recall_keys_v1'
    assert {'recall_keys', 'linked', 'conservative', 'ascii'} <= set(CORPUS)


@pytest.mark.parametrize('item', CORPUS['recall_keys'], ids=lambda item: ascii(item['name']))
def test_recall_keys_match_corpus(item):
    assert list(recall_keys_v1(item['name'])) == item['keys']


@pytest.mark.parametrize('item', CORPUS['linked'], ids=lambda item: f"{ascii(item['a'])}|{ascii(item['b'])}")
def test_links_match_corpus_and_are_symmetric(item):
    assert names_linked(item['a'], item['b']) is item['linked']
    assert names_linked(item['b'], item['a']) is item['linked']


@pytest.mark.parametrize('item', CORPUS['conservative'], ids=lambda item: ascii(item['name']))
def test_conservative_names_match_corpus(item):
    assert conservative_name(item['name']) == item['expected']


@pytest.mark.parametrize('item', CORPUS['ascii'], ids=lambda item: ascii(item['name']))
def test_ascii_key_matches_historic_normalizer(item):
    assert ascii_key(item['name']) == item['expected']
    assert ascii_key(item['name']) == normalize_name(item['name'])


def test_required_german_and_transliteration_vectors():
    assert recall_keys_v1('Müller') == ('mueller', 'muller')
    assert recall_keys_v1('Mueller') == ('mueller',)
    assert recall_keys_v1('Straße') == recall_keys_v1('Strasse') == ('strasse',)
    assert recall_keys_v1('Ødegaard') == recall_keys_v1('Odegaard') == ('odegaard',)
    assert recall_keys_v1('Łukasz') == recall_keys_v1('Lukasz') == ('lukasz',)
    assert recall_keys_v1('Æneas') == recall_keys_v1('Aeneas') == ('aeneas',)


def test_non_latin_and_mixed_scripts_are_unusable_not_truncated():
    for name in ('Νίκος', 'Александр', 'Александр Smith', 'Smith Александр', '李小龍'):
        assert recall_keys_v1(name) == (), name
    assert not names_linked('Александр Smith', 'Smith')


def test_combining_marks_outside_the_first_block_make_a_name_unusable():
    for name in ('a\u1dc4bc', 'e\u1ab0lla', 'a\u20d0b', 'a\u0483b', 'Jo\u200bn', 'Jon\u200dJones', 'Jon\ufeff', 'Jon\ufe0f'):
        assert recall_keys_v1(name) == (), ascii(name)
    assert recall_keys_v1('\u0301') == ()
    assert recall_keys_v1('Ŀuis') == () and recall_keys_v1('ŉ') == ()


def test_precomposed_and_decomposed_names_have_the_same_keys():
    assert recall_keys_v1('Mu\u0308ller') == recall_keys_v1('Müller') == ('mueller', 'muller')
    assert recall_keys_v1('Jose\u0301') == recall_keys_v1('José') == ('jose',)


def test_concatenation_collisions_are_documented_and_only_signal_possible_variants():
    for first, second in (('Al Kurdi', 'Alk Urdi'), ('Ed Ward', 'Edward'), ('Marc Antoine', 'Mar Cantoine'),
                          ("D'Angelo", 'Dan Gelo'), ('Li Ming', 'Lim Ing'), ('Anne Lee', 'Ann Elee')):
        assert names_linked(first, second), (first, second)
        assert conservative_name(first) != conservative_name(second)


def test_recall_keys_never_prove_identity():
    for item in CORPUS['linked']:
        if item['linked'] and conservative_name(item['a']) != conservative_name(item['b']):
            assert conservative_pair(item['a'], 'Zed Ray') != conservative_pair(item['b'], 'Zed Ray'), item


def test_known_limits_remain_unlinked():
    for first, second in (('Đorđe', 'Djordje'), ('Mike', 'Michael'), ('Mac Gregor', 'McGregor')):
        assert not names_linked(first, second)


def test_conservative_pair_is_unordered_and_rejects_incomplete_fights():
    assert conservative_pair('Jon Jones', 'Zed  Ray') == conservative_pair('zed ray', 'JON JONES')
    for first, second in (('', 'Zed Ray'), ('Jon Jones', '   '), (None, 'Zed Ray')):
        with pytest.raises(ValueError):
            conservative_pair(first, second)


def test_conservative_identity_keeps_accents_and_other_unicode_spaces():
    assert conservative_name('Müller') != conservative_name('Muller')
    assert conservative_name('Jon\u00a0Jones') != conservative_name('Jon Jones')
    assert conservative_name('O\u2019Brien') == conservative_name("O'Brien")


def test_functions_are_total_and_deterministic():
    samples = [None, 0, b'bytes', [], '', ' ', 'A' * 500, 'Jon Jones', 'Müller', '\x00', '\u202e']
    for sample in samples:
        assert recall_keys_v1(sample) == recall_keys_v1(sample)
        assert isinstance(recall_keys_v1(sample), tuple)
        assert isinstance(conservative_name(sample), str)
    assert recall_keys_v1(None) == () and conservative_name(None) == ''


def test_keys_are_ascii_sorted_and_bounded():
    for item in CORPUS['recall_keys']:
        keys = recall_keys_v1(item['name'])
        assert list(keys) == sorted(keys) and len(keys) <= 4
        assert all(key.isascii() and key == ''.join(c for c in key if c.isalnum() and c.islower() or c.isdigit()) for key in keys)


def test_unicode_data_version_is_reported_for_parity_diagnostics():
    assert unicodedata.unidata_version

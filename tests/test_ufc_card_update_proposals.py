"""Tests des propositions card_update issues des détails officiels."""
import copy
from ufc_proposals import build

URL = 'https://www.ufc.com/event/ufc-300'

def base():
    return {'events': [{'id': 'e1', 'org': 'UFC', 'title': 'UFC 300', 'date': '2026-12-01', 'place': 'Las Vegas', 'url': URL, 'officialCardUrl': None, 'cards': [{'fights': [['A', 'B'], ['C', 'D']]}]}]}

def fight(a, b):
    return {'source_kind': 'official', 'source_url': URL, 'fighters': [a, b]}

def cards(details=None):
    result = {'generated_at': '2026-01-01T00:00:00Z', 'errors': [], 'events': [{'source_url': URL, 'status': 'parsed', 'issues': [], 'fights': [fight('A', 'B'), fight('E', 'F')]}]}
    if details is not None: result['details'] = {URL: details}
    return result

def catalog(date='2026-12-01'):
    return {'events': [{'source_url': URL, 'source_kind': 'official', 'method': 'ufc_hero_timestamp', 'title': 'UFC 300', 'place': 'Las Vegas', 'date': date}]}

def details(**changes):
    value = {'status': 'parsed', 'issues': [], 'source_url': URL, 'event_patch': {'title': 'UFC 300 — Championship', 'place': 'Las Vegas, NV', 'date': '2026-12-01'},
             'cards': [{'name': 'Carte principale', 'start': '2026-12-02T03:00:00Z', 'fights': [['A', 'B']]}, {'name': 'Préliminaires', 'start': '2026-12-02T01:00:00Z', 'fights': [['E', 'F']]}]}
    value.update(changes)
    return value

def entry(card_details=None, catalog_value=None):
    return build(cards(card_details), base(), catalog_value or catalog())['entries'][0]

def test_divergent_card_becomes_card_update():
    e = entry(details())
    assert e['type'] == 'card_update_proposal'
    assert e['existing_id'] == 'e1' and e['existing_sha256']
    assert [s['name'] for s in e['sections']] == ['Main Card', 'Prelims']
    assert e['sections'][0]['start_at'] == '2026-12-02T03:00:00Z'
    assert e['sections'][1]['fights'] == [['E', 'F']]
    assert e['event_updates'] == {'title': 'UFC 300 — Championship', 'place': 'Las Vegas, NV'}

def test_card_update_flags_required_by_publisher():
    e = entry(details())
    assert e['auto_publishable'] is False and e['ready_to_publish'] is False
    assert e['requires_review'] is True and e['deletions_allowed'] is False

def test_unrelated_title_is_not_proposed():
    patch = {'title': 'UFC Autre', 'place': 'Las Vegas, NV', 'date': '2026-12-01'}
    e = entry(details(event_patch=patch))
    assert e['type'] == 'card_update_proposal'
    assert e['event_updates'] == {'place': 'Las Vegas, NV'}
    assert e['title_comparison']['action'] == 'review'

def test_no_event_updates_key_when_nothing_changes():
    patch = {'title': 'UFC 300', 'place': 'Las Vegas', 'date': '2026-12-01'}
    assert 'event_updates' not in entry(details(event_patch=patch))

def test_inconsistent_details_stay_in_review():
    extra = details(cards=[{'name': 'Carte principale', 'start': None, 'fights': [['A', 'B'], ['G', 'H']]}])
    assert entry(extra)['type'] == 'review_discrepancy'

def test_details_missing_one_observed_fight_stay_in_review():
    short = details(cards=[{'name': 'Carte principale', 'start': None, 'fights': [['A', 'B']]}])
    assert entry(short)['type'] == 'review_discrepancy'

def test_duplicate_fight_across_sections_stays_in_review():
    twice = details(cards=[{'name': 'Carte principale', 'start': None, 'fights': [['A', 'B'], ['E', 'F']]}, {'name': 'Préliminaires', 'start': None, 'fights': [['F', 'E']]}])
    assert entry(twice)['type'] == 'review_discrepancy'

def test_unknown_section_name_stays_in_review():
    other = details(cards=[{'name': 'Combats officiels', 'start': None, 'fights': [['A', 'B'], ['E', 'F']]}])
    assert entry(other)['type'] == 'review_discrepancy'

def test_catalog_date_change_stays_in_review():
    e = entry(details(), catalog('2026-12-02'))
    assert e['type'] == 'review_discrepancy'
    assert 'sections' not in e

def test_details_date_change_stays_in_review():
    patch = {'title': 'UFC 300', 'place': 'Las Vegas', 'date': '2026-12-02'}
    assert entry(details(event_patch=patch))['type'] == 'review_discrepancy'

def test_missing_details_stay_in_review():
    assert entry(None)['type'] == 'review_discrepancy'

def test_unparsed_details_stay_in_review():
    assert entry(details(status='needs_review'))['type'] == 'review_discrepancy'
    assert entry(details(issues=['Combat incomplet']))['type'] == 'review_discrepancy'

def test_details_for_another_event_are_ignored():
    assert entry(details(source_url='https://www.ufc.com/event/ufc-301'))['type'] == 'review_discrepancy'

def test_added_fights_without_missing_keep_add_fights_path():
    observed = cards(details())
    observed['events'][0]['fights'] = [fight('A', 'B'), fight('C', 'D'), fight('E', 'F')]
    assert build(observed, base(), catalog())['entries'][0]['type'] == 'add_fights_proposal'

def test_build_does_not_mutate_inputs():
    observed, existing, meta = cards(details()), base(), catalog()
    before = copy.deepcopy((observed, existing, meta))
    build(observed, existing, meta)
    assert (observed, existing, meta) == before

def test_summary_counts_card_update():
    assert build(cards(details()), base(), catalog())['summary'] == {'card_update_proposal': 1}

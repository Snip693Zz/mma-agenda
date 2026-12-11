"""Tests du collecteur PFL de rapprochement."""
from pfl_reconciliation import build_report, extract_event_date, extract_fights, normalized_slug, reconcile_event


HTML = """
<html><body>
<h1>PFL Lyon</h1>
<p>19 décembre 2026</p>
<div id="fight_card_component">
  <div class="matchupRow">Boris Atangana vs. Bryan Battle <a href="/fighter/boris-atangana">Boris Atangana</a> <a href="/fighter/bryan-battle">Bryan Battle</a></div>
  <div class="matchupRow">Denis Goltsov vs. Test Opponent <a href="/fighter/denis-goltsov">Denis Goltsov</a> <a href="/fighter/test-opponent">Test Opponent</a></div>
</div>
</body></html>
"""

PROMOTIONAL_HTML = """
<html><body>
<h1>PFL Lyon</h1>
<p>Fight Card</p>
<p>19 décembre 2026</p>
<div>Boris Atangana vs. Bryan Battle</div>
<div>Denis Goltsov vs. Test Opponent</div>
</body></html>
"""

EVENT = {'id': 'pfl-lyon', 'title': 'PFL Lyon', 'date': '2026-12-19', 'url': 'https://pflmma.com/event/test', 'official': True}


def test_extract_fights_finds_pairs():
    fights = extract_fights(PROMOTIONAL_HTML)
    assert len(fights) == 2
    assert fights[0]['fighter_a'] == 'Boris Atangana'
    assert fights[0]['fighter_b'] == 'Bryan Battle'


def test_extract_event_date_parses_french_date():
    assert extract_event_date(HTML) == '2026-12-19'


def test_structured_source_creates_add_proposals():
    report = reconcile_event(EVENT, [], HTML)
    assert report['source_validation']['can_reconcile'] is True
    assert report['summary']['add_fight'] == 2
    assert report['summary']['auto_publishable'] == 0
    assert all(proposal['auto_publishable'] is False for proposal in report['proposals'])
    assert all(proposal['payload']['card_position'] is None for proposal in report['proposals'])
    assert all(proposal['payload']['allocation'] == 'unassigned' for proposal in report['proposals'])
    assert all(proposal['evidence']['publication_requires_card_assignment'] is True for proposal in report['proposals'])


def test_missing_date_blocks_all_proposals():
    report = reconcile_event(EVENT, [], HTML.replace('19 décembre 2026', ''))
    assert report['source_validation']['reason'] == 'missing_or_invalid_date'
    assert report['proposals'] == []


def test_wrong_date_blocks_all_proposals():
    report = reconcile_event(EVENT, [], HTML.replace('19 décembre 2026', '19 décembre 2025'))
    assert report['source_validation']['reason'] == 'event_date_mismatch'
    assert report['proposals'] == []


def test_missing_title_blocks_all_proposals():
    report = reconcile_event(EVENT, [], HTML.replace('PFL Lyon', 'Autre événement'))
    assert report['source_validation']['reason'] == 'event_identity_unverified'
    assert report['proposals'] == []


def test_missing_card_structure_blocks_all_proposals():
    report = reconcile_event(EVENT, [], HTML.replace('<div id="fight_card_component">', '<div>').replace('class="matchupRow"', ''))
    assert report['source_validation']['reason'] == 'card_structure_unverified'
    assert report['proposals'] == []


def test_promotional_card_without_structure_blocks_all_proposals():
    report = reconcile_event(EVENT, [], PROMOTIONAL_HTML)
    assert report['source_validation']['reason'] == 'card_structure_unverified'
    assert report['proposals'] == []


def test_zero_structured_fights_blocks_all_proposals():
    html = HTML.replace('<a href="/fighter/boris-atangana">Boris Atangana</a>', '').replace('<a href="/fighter/bryan-battle">Bryan Battle</a>', '')
    report = reconcile_event(EVENT, [], html)
    assert report['source_validation']['reason'] == 'card_structure_unverified'
    assert report['proposals'] == []


def test_existing_fight_is_not_duplicated():
    existing = [{'fighter_a': 'Boris Atangana', 'fighter_b': 'Bryan Battle'}]
    report = reconcile_event(EVENT, existing, HTML)
    assert report['summary']['add_fight'] == 1


def test_missing_fight_is_blocked():
    existing = [{'fighter_a': 'Old A', 'fighter_b': 'Old B'}]
    report = reconcile_event(EVENT, existing, HTML)
    assert report['summary']['blocked'] == 1


def test_date_in_event_heading_context_is_accepted():
    html = """
    <html><body>
    <main>
      <section>
        <h1>PFL Lyon</h1>
        <p>19 décembre 2026</p>
      </section>
      <section>
        <div id="fight_card_component">
          <div class="matchupRow">Boris Atangana vs. Bryan Battle <a href="/fighter/boris-atangana">Boris Atangana</a> <a href="/fighter/bryan-battle">Bryan Battle</a></div>
        </div>
      </section>
    </main>
    </body></html>
    """
    report = reconcile_event(EVENT, [], html)
    assert report['source_validation']['status'] == 'parsed_candidate'
    assert report['source_validation']['can_reconcile'] is True
    assert report['summary']['add_fight'] == 1


def test_date_without_event_context_blocks_proposals():
    html = """
    <html><body>
    <main>
      <section>
        <h1>PFL Lyon</h1>
      </section>
      <section>
        <div id="fight_card_component">
          <div class="matchupRow">Boris Atangana vs. Bryan Battle <a href="/fighter/boris-atangana">Boris Atangana</a> <a href="/fighter/bryan-battle">Bryan Battle</a></div>
        </div>
      </section>
      <aside>
        <p>19 décembre 2026</p>
      </aside>
    </main>
    </body></html>
    """
    report = reconcile_event(EVENT, [], html)
    assert report['source_validation']['reason'] == 'missing_or_invalid_date'
    assert report['proposals'] == []



def test_annual_url_identity_keeps_editions_separate():
    assert normalized_slug('https://pflmma.com/event/pfl-lyon', '2025-12-19') != normalized_slug('https://pflmma.com/event/pfl-lyon-2026', '2026-12-19')
    assert normalized_slug('https://pflmma.com/event/pfl-lyon', '2026-12-19') == normalized_slug('https://pflmma.com/event/pfl-lyon-2026', '2026-12-19')


def test_missing_discovery_candidate_is_an_error_and_never_fetches_directly():
    def forbidden_fetch(_url):
        raise AssertionError('La collecte HTTP implicite ne doit pas être appelée')

    event = {'id': 'pfl-lyon-2026', 'title': 'PFL Lyon', 'date': '2026-12-19', 'url': 'https://pflmma.com/event/pfl-lyon-2026', 'official': True}
    cards = [{'event_id': event['id'], 'position': 0, 'is_active': True}]
    report = build_report([event], {}, fetcher=forbidden_fetch, discovery_candidates={}, cards=cards)
    assert report['errors'][0]['reason'] == 'discovery_candidate_missing'
    assert report['coverage']['complete'] is False

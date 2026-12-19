import create_event_proposals as c

LISTING = """
<h6>Fri, Dec 11</h6><h6>5pm AST Early Card | AST Main Card</h6><h3>PFL MENA 12</h3><p>Dhahran Expo, Khobar, Saudi Arabia</p><a>Buy Tickets</a>
<h6>Sat, Dec 12</h6><h6>6pm CAT Early Card | 6pm CAT Main Card</h6><h3>PFL Africa: Kigali</h3><p>BK Arena, Kigali, Rwanda</p>
<h6>Sat, Dec 19</h6><h6>11am ET Early Card | 3pm ET Main Card</h6><h3>PFL Lyon</h3><p>LDLC Arena, Lyon, France</p>
"""

def cand(title, date, slug, proposal='new_candidate', source='', page=''):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': proposal, 'page_html': page, 'metadata': {'title': title, 'date': date, 'url': url, 'date_source': source}}

DISCOVERY = {'candidates': [
    cand('PFL MENA 12', '2026-12-11', 'pflmena-12', source='jsonld', page='<h2>PFL MENA 12</h2><p>FRI DEC 11</p>'),
    cand('PFL Africa: Kigali', '2026-12-12', 'pfl-africa-kigali-2026', source='jsonld', page='<h2>PFL Africa Kigali</h2><p>SAT DEC 12</p>'),
    cand('PFL Lyon', '2026-12-19', 'pfl-lyon-2026', 'new_candidate', 'jsonld', '<p>SAT DEC 19</p>'),
]}
EXISTING = [{'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'}]


def run(discovery=DISCOVERY, existing=EXISTING):
    return c.build_proposals(discovery, LISTING, existing, 'PFL', '2026-12-05', '2026-12-05T06:00:00+00:00')


def test_two_december_events_are_proposed_with_place():
    report = run()
    got = {p['title']: p for p in report['proposals']}
    assert set(got) == {'PFL MENA 12', 'PFL Africa: Kigali'}
    assert got['PFL MENA 12']['place'] == 'Dhahran Expo, Khobar, Saudi Arabia'
    assert got['PFL Africa: Kigali']['date'] == '2026-12-12'
    assert all(p['source_kind'] == 'official' for p in report['proposals'])
    assert report['database_writes'] is False and report['automatic_publication'] is False


def test_lyon_with_year_suffix_is_not_recreated():
    report = run()
    assert all(p['title'] != 'PFL Lyon' for p in report['proposals'])
    assert any(s['reason'] == 'doublon_a_revoir' for s in report['skipped'])


def test_duplicate_url_or_day_goes_to_review():
    existing = EXISTING + [{'org': 'PFL', 'url': 'https://pflmma.com/event/pflmena-12', 'event_date': '2026-12-11'}]
    report = run(existing=existing)
    assert [p['title'] for p in report['proposals']] == ['PFL Africa: Kigali']


def test_past_or_incomplete_candidates_are_skipped():
    disc = {'candidates': [cand('PFL Dubai', '2026-11-14', 'pfl-dubai'), cand('', '2027-01-01', 'x')]}
    reasons = sorted(s['reason'] for s in run(disc)['skipped'])
    assert reasons == ['date_passee', 'titre_ou_date_manquant']


def test_missing_place_uses_placeholder():
    disc = {'candidates': [cand('PFL Inconnu', '2027-02-01', 'pfl-inconnu', source='jsonld')]}
    proposal = run(disc)['proposals'][0]
    assert proposal['place'] == 'Lieu à confirmer'
    assert proposal['date_status'] == 'official'


def test_inferred_year_with_matching_weekday_is_not_proposed():
    disc = {'candidates': [cand('PFL Test', '2027-02-05', 'pfl-test-2027',
                                source='visible_date+current_year_for_future', page='<p>FRI FEB 5</p>')]}
    report = run(disc)
    assert report['proposals'] == []
    assert report['skipped'][0]['reason'] == 'date_provisoire'


def test_explicit_visible_year_is_an_official_date_source():
    disc = {'candidates': [cand('PFL Test', '2027-02-05', 'pfl-test',
                                source='visible_date+explicit_year')]}
    assert run(disc)['proposals'][0]['date_status'] == 'official'


def test_missing_date_source_is_not_assumed_official():
    disc = {'candidates': [cand('PFL Test', '2027-02-05', 'pfl-test')]}
    report = run(disc)
    assert report['proposals'] == []
    assert report['skipped'][0]['reason'] == 'date_provisoire'


def test_inferred_year_without_or_with_wrong_weekday_is_not_proposed():
    no_page = {'candidates': [cand('PFL Test', '2027-02-05', 'pfl-test-2027', source='url_year')]}
    wrong = {'candidates': [cand('PFL Test', '2027-02-05', 'pfl-test-2027', source='url_year', page='<p>SAT FEB 5</p>')]}
    assert run(no_page)['proposals'] == []
    assert run(wrong)['proposals'] == []
    assert all(item['reason'] == 'date_provisoire' for item in run(no_page)['skipped'] + run(wrong)['skipped'])


def test_secondary_boxemag_date_is_not_sent_to_automatic_creation():
    disc = {'candidates': [cand('PFL Test', '2027-02-05', 'pfl-test', source='boxemag_date')]}
    report = run(disc)
    assert report['proposals'] == []
    assert report['skipped'][0]['reason'] == 'date_provisoire'


def test_url_year_alias_is_recognised_as_existing_even_on_another_date():
    disc = {'candidates': [cand('PFL Lyon', '2026-12-26', 'pfl-lyon-2026', source='url_year')]}
    report = run(disc)
    assert report['proposals'] == [] and report['skipped'][0]['reason'] == 'doublon_a_revoir'


def test_same_slug_from_previous_year_is_not_treated_as_same_edition():
    previous_year = [{'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'event_date': '2025-12-19'}]
    disc = {'candidates': [cand('PFL Lyon', '2026-12-19', 'pfl-lyon-2026', source='jsonld')]}
    report = run(disc, previous_year)
    assert [proposal['title'] for proposal in report['proposals']] == ['PFL Lyon']


def test_event_id_is_stable():
    url = 'https://pflmma.com/event/pflmena-12'
    assert c.event_id('PFL', url) == c.event_id('PFL', url)
    assert c.event_id('PFL', url).startswith('pfl-auto-')


def test_most_recent_date_replaces_older_one():
    old = {'date': '2026-12-11', 'observed_at': '2026-12-01T00:00:00+00:00'}
    new = {'date': '2026-12-12', 'observed_at': '2026-12-05T00:00:00+00:00'}
    assert c.resolve_date_change(old, new)['date'] == '2026-12-12'
    assert c.resolve_date_change(new, old)['date'] == '2026-12-12'


def test_clean_title_removes_site_suffix():
    assert c.clean_title('PFL MENA 12 | Professional Fighters League') == 'PFL MENA 12'
    assert c.clean_title('PFL Africa: Kigali | Professional Fighters League') == 'PFL Africa: Kigali'
    assert c.clean_title('PFL Lyon - Professional Fighters League') == 'PFL Lyon'
    assert c.clean_title('PFL Paris – PFL') == 'PFL Paris'
    assert c.clean_title('PFL Paris | Main Event | Professional Fighters League') == 'PFL Paris'


def test_clean_title_keeps_legitimate_titles():
    assert c.clean_title('PFL Africa - Kigali') == 'PFL Africa - Kigali'
    assert c.clean_title('PFL MENA 12') == 'PFL MENA 12'
    assert c.clean_title('  PFL   Lyon ') == 'PFL Lyon'


def test_site_name_alone_is_not_a_title():
    for raw in ['Professional Fighters League', '| Professional Fighters League', 'PFL', None, '']:
        assert c.clean_title(raw) == ''
    disc = {'candidates': [cand('| Professional Fighters League', '2027-03-01', 'pfl-sans-titre')]}
    assert run(disc)['skipped'][0]['reason'] == 'titre_ou_date_manquant'


def test_proposed_titles_never_carry_the_site_name():
    disc = {'candidates': [
        cand('PFL MENA 12 | Professional Fighters League', '2026-12-11', 'pflmena-12', source='jsonld', page='<p>FRI DEC 11, 2026</p>'),
        cand('PFL Africa: Kigali | Professional Fighters League', '2026-12-12', 'pfl-africa-kigali-2026', source='jsonld', page='<p>SAT DEC 12, 2026</p>'),
    ]}
    proposals = run(disc)['proposals']
    assert [p['title'] for p in proposals] == ['PFL MENA 12', 'PFL Africa: Kigali']
    assert all('|' not in p['title'] and 'Professional Fighters League' not in p['title'] for p in proposals)
    assert proposals[0]['place'] == 'Dhahran Expo, Khobar, Saudi Arabia'

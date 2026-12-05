import create_event_proposals as c

LISTING = """
<h6>Fri, Dec 11</h6><h6>5pm AST Early Card | AST Main Card</h6><h3>PFL MENA 12</h3><p>Dhahran Expo, Khobar, Saudi Arabia</p><a>Buy Tickets</a>
<h6>Sat, Dec 12</h6><h6>6pm CAT Early Card | 6pm CAT Main Card</h6><h3>PFL Africa: Kigali</h3><p>BK Arena, Kigali, Rwanda</p>
<h6>Sat, Dec 19</h6><h6>11am ET Early Card | 3pm ET Main Card</h6><h3>PFL Lyon</h3><p>LDLC Arena, Lyon, France</p>
"""

def cand(title, date, slug, proposal='new_candidate', source=''):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': proposal, 'metadata': {'title': title, 'date': date, 'url': url, 'date_source': source}}

DISCOVERY = {'candidates': [
    cand('PFL MENA 12', '2026-12-11', 'pfl-mena-12'),
    cand('PFL Africa: Kigali', '2026-12-12', 'pfl-africa-kigali'),
    cand('PFL Lyon', '2026-12-19', 'pfl-lyon', 'existing_event'),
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
    assert all(p['source_kind'] == 'official' and p['date_status'] == 'official' for p in report['proposals'])
    assert report['database_writes'] is False and report['automatic_publication'] is False


def test_existing_event_is_not_recreated():
    report = run()
    assert all(p['title'] != 'PFL Lyon' for p in report['proposals'])


def test_duplicate_url_or_day_goes_to_review():
    existing = EXISTING + [{'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-mena-12', 'event_date': '2026-12-11'}]
    report = run(existing=existing)
    assert [p['title'] for p in report['proposals']] == ['PFL Africa: Kigali']
    assert report['skipped'][0]['reason'] == 'doublon_a_revoir'


def test_past_or_incomplete_candidates_are_skipped():
    disc = {'candidates': [cand('PFL Dubai', '2026-11-14', 'pfl-dubai'), cand('', '2027-01-01', 'x')]}
    reasons = sorted(s['reason'] for s in run(disc)['skipped'])
    assert reasons == ['date_passee', 'titre_ou_date_manquant']


def test_missing_place_uses_placeholder_and_provisional_date_is_flagged():
    disc = {'candidates': [cand('PFL Inconnu', '2027-02-01', 'pfl-inconnu', source='boxemag')]}
    proposal = run(disc)['proposals'][0]
    assert proposal['place'] == 'Lieu à confirmer'
    assert proposal['date_status'] == 'provisional'


def test_event_id_is_stable():
    url = 'https://pflmma.com/event/pfl-mena-12'
    assert c.event_id('PFL', url) == c.event_id('PFL', url)
    assert c.event_id('PFL', url).startswith('pfl-auto-')


def test_most_recent_date_replaces_older_one():
    old = {'date': '2026-12-11', 'observed_at': '2026-12-01T00:00:00+00:00'}
    new = {'date': '2026-12-12', 'observed_at': '2026-12-05T00:00:00+00:00'}
    assert c.resolve_date_change(old, new)['date'] == '2026-12-12'
    assert c.resolve_date_change(new, old)['date'] == '2026-12-12'

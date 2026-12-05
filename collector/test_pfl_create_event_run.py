import datetime as dt

import pytest

import pfl_create_event_run as r

NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
LISTING = """
<h6>Fri, Dec 11</h6><h6>5pm AST Early Card</h6><h3>PFL MENA 12</h3><p>Dhahran Expo, Khobar, Saudi Arabia</p>
<h6>Sat, Dec 12</h6><h6>6pm CAT Early Card</h6><h3>PFL Africa: Kigali</h3><p>BK Arena, Kigali, Rwanda</p>
"""


def cand(title, date, slug, source='', page='', proposal='new_candidate'):
    url = 'https://pflmma.com/event/' + slug
    return {'source_url': url, 'proposal': proposal, 'page_html': page,
            'metadata': {'title': title, 'date': date, 'url': url, 'date_source': source}}


def discovery(extra=12):
    fillers = [cand('PFL Passe %d' % i, '2026-01-%02d' % (i + 1), 'pfl-passe-%d' % i, proposal='existing') for i in range(extra)]
    return {'candidates': fillers + [
        cand('PFL MENA 12 | Professional Fighters League', '2026-12-11', 'pflmena-12', 'visible_date+current_year_for_future', '<p>FRI DEC 11</p>'),
        cand('PFL Africa: Kigali | Professional Fighters League', '2026-12-12', 'pfl-africa-kigali-2026', 'url_year', '<p>SAT DEC 12</p>'),
    ]}


EXISTING = [{'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19'}]


class Result:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class FakeClient:
    def __init__(self, fail_on=None):
        self.calls, self.fail_on = [], fail_on

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == 'record_create_event_report_v1':
            ids = ['id-%d' % i for i in range(len(params['p_report']['proposals']))]
            return Result({'run_id': 'run-1', 'proposal_ids': ids})
        if params['p_proposal_id'] == self.fail_on:
            raise RuntimeError('boom')
        return Result({'status': 'published', 'proposal_id': params['p_proposal_id']})


def names(client):
    return [name for name, _ in client.calls]


def test_too_few_candidates_stops_before_any_write():
    client = FakeClient()
    with pytest.raises(r.StopRun):
        r.run(client, discovery(extra=2), LISTING, EXISTING, record=True, publish=True, now=NOW)
    assert client.calls == []


def test_empty_candidate_list_or_missing_key_stops():
    for bad in ({}, {'candidates': []}, {'candidates': None}):
        with pytest.raises(r.StopRun):
            r.run(FakeClient(), bad, LISTING, EXISTING, record=True, publish=True, now=NOW)


def test_unreadable_existing_events_stops():
    client = FakeClient()
    with pytest.raises(r.StopRun):
        r.run(client, discovery(), LISTING, [], record=True, publish=True, now=NOW)
    assert client.calls == []


def test_without_flags_nothing_is_written():
    client = FakeClient()
    report, result = r.run(client, discovery(), LISTING, EXISTING, record=False, publish=True, now=NOW)
    assert client.calls == [] and result['publish'] is False
    assert [p['title'] for p in report['proposals']] == ['PFL MENA 12', 'PFL Africa: Kigali']


def test_record_only_does_not_publish():
    client = FakeClient()
    _, result = r.run(client, discovery(), LISTING, EXISTING, record=True, publish=False, now=NOW)
    assert names(client) == ['record_create_event_report_v1']
    assert result['published'] == [] and result['recorded']['run_id'] == 'run-1'


def test_record_and_publish_calls_each_proposal_once():
    client = FakeClient()
    report, result = r.run(client, discovery(), LISTING, EXISTING, record=True, publish=True, now=NOW)
    assert names(client) == ['record_create_event_report_v1', 'publish_create_event_v1', 'publish_create_event_v1']
    assert [p['proposal_id'] for p in result['published']] == ['id-0', 'id-1']
    assert report['generated_at'] == NOW.isoformat()


def test_one_publication_error_does_not_block_the_next():
    client = FakeClient(fail_on='id-0')
    _, result = r.run(client, discovery(), LISTING, EXISTING, record=True, publish=True, now=NOW)
    assert [p['result']['status'] for p in result['published']] == ['error', 'published']


def test_no_proposal_means_no_record_call():
    client = FakeClient()
    disc = {'candidates': discovery()['candidates'][:12]}
    _, result = r.run(client, disc, LISTING, EXISTING, record=True, publish=True, now=NOW)
    assert client.calls == [] and result['recorded'] is None


def test_recorded_report_is_a_non_publishing_report_with_clean_titles():
    client = FakeClient()
    r.run(client, discovery(), LISTING, EXISTING, record=True, publish=False, now=NOW)
    sent = client.calls[0][1]['p_report']
    assert sent['mode'] == 'create_event_proposal_report'
    assert sent['database_writes'] is False and sent['automatic_publication'] is False
    assert all('|' not in p['title'] and p['date_status'] == 'official' for p in sent['proposals'])

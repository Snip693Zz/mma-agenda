"""Transmission des preuves de collecte du rapport navigateur PFL vers le rapport quotidien.

Hors ligne : aucun réseau, aucun accès Supabase. Les empreintes sont transmises telles quelles ;
leur recalcul et leur vérification relèvent de l'étape de réconciliation.
"""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path

from pfl_daily_discovery import EVIDENCE_FIELDS, run_browser_discovery

TODAY = '2026-12-12'
ALGORITHM = 'sha256_utf8_after_redact'
CARD_HTML = '<div id="fight_card_component"><div class="matchupRow">A vs B</div></div>'
PAGE_HTML = '<html><h1>PFL Lyon</h1>' + CARD_HTML + '</html>'
OK_URL = 'https://pflmma.com/event/pfl-lyon-2026'
NO_CARD_URL = 'https://pflmma.com/event/pfl-nocard-2026'
STATUS_URL = 'https://pflmma.com/event/pfl-status-2026'
NETWORK_URL = 'https://pflmma.com/event/pfl-network-2026'
LEGACY_URL = 'https://pflmma.com/event/pfl-legacy-2026'


def sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def candidate(url, **extra):
    base = {
        'source_url': url, 'title': 'PFL Test', 'date': '2026-12-19', 'start_at': '2026-12-19',
        'pairs': [], 'row_count': 0, 'extraction_status': 'not_available', 'date_found': True,
        'date_source': 'url_year', 'text_excerpt': '', 'jsonld_found': False, 'jsonld_start_date': '',
        'card_html': '', 'page_html': '', 'boxemag_date': '', 'boxemag_url': '',
    }
    base.update(extra)
    return base


def evidence(card_hash, page_hash, status, fetched_at):
    return {'card_html_sha256': card_hash, 'page_html_sha256': page_hash, 'http_status': status, 'fetched_at': fetched_at}


def browser_report(with_algorithm=True):
    report = {
        'schema_version': 1, 'mode': 'pfl_browser_discovery', 'listing_url': 'https://pflmma.com/events',
        'generated_at': '2026-12-12T04:00:00.000Z', 'automatic_publication': False, 'database_writes': False,
        'summary': {'event_links': 5, 'pages_fetched': 3, 'fetch_errors': 2, 'metadata_found': 5, 'not_inspected': 0, 'truncated': False},
        'candidates': [
            candidate(OK_URL, card_html=CARD_HTML, page_html=PAGE_HTML, row_count=1,
                      **evidence(sha(CARD_HTML), sha(PAGE_HTML), 200, '2026-12-12T03:59:58.123Z')),
            candidate(NO_CARD_URL, page_html=PAGE_HTML,
                      **evidence('', sha(PAGE_HTML), 200, '2026-12-12T03:59:59.001Z')),
            candidate(STATUS_URL, error='Error: Navigation PFL non reussie',
                      **evidence('', '', 503, '')),
            candidate(NETWORK_URL, error='Error: net::ERR_CONNECTION_RESET',
                      **evidence('', '', None, '')),
            candidate(LEGACY_URL, card_html=CARD_HTML, page_html=PAGE_HTML),
        ],
    }
    if with_algorithm:
        report['html_fingerprint_algorithm'] = ALGORITHM
    return report


class FakeClient:
    """Client en lecture seule : toute méthode d'écriture lève AttributeError."""

    def __init__(self, events=None):
        self.events = events or []
        self.tables = []

    class _Query:
        def __init__(self, rows):
            self._rows = rows

        def select(self, *_args):
            return self

        def eq(self, *_args):
            return self

        def execute(self):
            return type('Result', (), {'data': self._rows})()

    def table(self, name):
        self.tables.append(name)
        return self._Query(self.events)


def transform(report, events=None):
    client = FakeClient(events)
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'browser.json'
        path.write_text(json.dumps(report), encoding='utf-8')
        result = run_browser_discovery(client, str(path), TODAY, 50)
    return result, client


class BrowserEvidenceTransmissionTests(unittest.TestCase):
    def setUp(self):
        self.source = browser_report()
        self.result, self.client = transform(self.source)
        self.by_url = {item['source_url']: item for item in self.result['candidates']}

    def test_four_evidence_fields_are_present_after_transformation(self):
        for url in (OK_URL, NO_CARD_URL, STATUS_URL, NETWORK_URL):
            with self.subTest(url=url):
                for field in EVIDENCE_FIELDS:
                    self.assertIn(field, self.by_url[url])
        self.assertEqual(set(EVIDENCE_FIELDS), {'card_html_sha256', 'page_html_sha256', 'http_status', 'fetched_at'})

    def test_values_are_strictly_identical_to_the_input_report(self):
        for item in self.source['candidates']:
            output = self.by_url[item['source_url']]
            for field in EVIDENCE_FIELDS:
                if field in item:
                    with self.subTest(url=item['source_url'], field=field):
                        self.assertEqual(output[field], item[field])
                        self.assertIs(type(output[field]), type(item[field]))

    def test_inconsistent_fingerprints_are_never_recomputed_or_corrected(self):
        source = browser_report()
        source['candidates'][0]['card_html_sha256'] = 'f' * 64
        source['candidates'][0]['page_html_sha256'] = 'not-a-hash'
        result, _client = transform(source)
        first = result['candidates'][0]
        self.assertEqual(first['card_html_sha256'], 'f' * 64)
        self.assertEqual(first['page_html_sha256'], 'not-a-hash')
        self.assertNotEqual(first['card_html_sha256'], sha(first['card_html']))

    def test_null_and_empty_string_stay_distinct(self):
        self.assertIsNone(self.by_url[NETWORK_URL]['http_status'])
        self.assertEqual(self.by_url[STATUS_URL]['http_status'], 503)
        self.assertEqual(self.by_url[NO_CARD_URL]['card_html_sha256'], '')
        self.assertNotEqual(self.by_url[NO_CARD_URL]['page_html_sha256'], '')
        self.assertEqual(self.by_url[NETWORK_URL]['fetched_at'], '')
        self.assertIsNot(self.by_url[NETWORK_URL]['http_status'], self.by_url[NETWORK_URL]['fetched_at'])
        self.assertNotEqual(self.by_url[NETWORK_URL]['card_html_sha256'], sha(''))

    def test_fingerprint_algorithm_is_preserved_explicitly(self):
        self.assertEqual(self.result['html_fingerprint_algorithm'], ALGORITHM)

    def test_missing_algorithm_or_evidence_is_not_invented(self):
        result, _client = transform(browser_report(with_algorithm=False))
        self.assertNotIn('html_fingerprint_algorithm', result)
        legacy = {item['source_url']: item for item in result['candidates']}[LEGACY_URL]
        for field in EVIDENCE_FIELDS:
            self.assertNotIn(field, legacy)

    def test_failed_observations_do_not_become_successful_observations(self):
        failed_urls = {entry['source_url'] for entry in self.result['errors']}
        self.assertEqual(failed_urls, {STATUS_URL, NETWORK_URL})
        self.assertEqual(self.result['summary']['fetch_errors'], 2)
        self.assertEqual(self.result['summary']['pages_fetched'], 3)
        for url in (STATUS_URL, NETWORK_URL):
            item = self.by_url[url]
            self.assertEqual(item['card_html_sha256'], '')
            self.assertEqual(item['page_html_sha256'], '')
            self.assertEqual(item['fetched_at'], '')
            self.assertEqual(item['card_html'], '')
        self.assertEqual(self.by_url[STATUS_URL]['http_status'], 503)

    def test_historical_fields_and_classification_are_unchanged(self):
        stripped = copy.deepcopy(self.source)
        stripped.pop('html_fingerprint_algorithm')
        for item in stripped['candidates']:
            for field in EVIDENCE_FIELDS:
                item.pop(field, None)
        baseline, _client = transform(stripped)
        ignored = set(EVIDENCE_FIELDS)
        self.assertEqual(len(baseline['candidates']), len(self.result['candidates']))
        for before, after in zip(baseline['candidates'], self.result['candidates']):
            self.assertEqual(before, {key: value for key, value in after.items() if key not in ignored})
            for key in ('proposal', 'upcoming', 'metadata', 'observed_pairs', 'row_count', 'extraction_status'):
                self.assertEqual(before[key], after[key])
        for key in baseline:
            if key != 'candidates':
                self.assertEqual(baseline[key], self.result[key], key)
        self.assertEqual(set(self.result) - set(baseline), {'html_fingerprint_algorithm'})

    def test_existing_event_classification_is_not_affected_by_evidence(self):
        events = [{'id': 'pfl-1', 'url': 'https://pflmma.com/event/pfl-lyon', 'event_date': '2026-12-19'}]
        with_evidence, _client = transform(self.source, events)
        stripped = copy.deepcopy(self.source)
        for item in stripped['candidates']:
            for field in EVIDENCE_FIELDS:
                item.pop(field, None)
        without_evidence, _client = transform(stripped, events)
        self.assertEqual([item['proposal'] for item in with_evidence['candidates']],
                         [item['proposal'] for item in without_evidence['candidates']])
        self.assertIn('existing_event', [item['proposal'] for item in with_evidence['candidates']])

    def test_discovery_stays_read_only_and_never_publishes(self):
        self.assertIs(self.result['database_writes'], False)
        self.assertIs(self.result['automatic_publication'], False)
        for item in self.result['candidates']:
            self.assertIs(item['database_writes'], False)
            self.assertIs(item['automatic_publication'], False)
        self.assertEqual(set(self.client.tables), {'events'})
        for method in ('insert', 'upsert', 'update', 'delete', 'rpc'):
            self.assertFalse(hasattr(self.client, method))
        self.assertEqual(self.result['mode'], 'pfl_browser_discovery_report')

    def test_input_report_is_not_modified_by_the_transformation(self):
        before = copy.deepcopy(self.source)
        transform(self.source)
        self.assertEqual(self.source, before)


if __name__ == '__main__':
    unittest.main()

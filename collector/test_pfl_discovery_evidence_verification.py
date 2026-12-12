"""Validation indépendante des preuves HTML du rapport de découverte PFL.

Hors ligne : aucun réseau, aucun accès Supabase, aucune publication. Les vecteurs ci-dessous ont été produits
par la fonction redact() et le hachage SHA-256 de collector/pfl_browser_discovery.cjs exécutés avec Node.js.
"""
import copy
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pfl_reconciliation as rec
from pfl_reconciliation import (
    EVIDENCE_FIELDS,
    HTML_FINGERPRINT_ALGORITHM,
    build_report,
    html_sha256,
    load_discovery_candidates,
    normalized_slug,
    reconcile_event,
    redact_csrf_tokens,
    verify_discovery_evidence,
)

NODE_VECTORS = json.loads(r"""
[
 {"input":"","redacted":"","sha_stored":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855","sha_redacted":"e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855"},
 {"input":"<div id=\"fight_card_component\"><div class=\"matchupRow\">A vs B</div></div>","redacted":"<div id=\"fight_card_component\"><div class=\"matchupRow\">A vs B</div></div>","sha_stored":"d5457e81e1ab944ac240e8cdd8e118720a20de1a21345e0b204fb8d3af25ae06","sha_redacted":"d5457e81e1ab944ac240e8cdd8e118720a20de1a21345e0b204fb8d3af25ae06"},
 {"input":"M\u00fcller \u00c6neas \u00d8degaard Stra\u00dfe Jos\u00e9 \u0141ukasz \u0110or\u0111e","redacted":"M\u00fcller \u00c6neas \u00d8degaard Stra\u00dfe Jos\u00e9 \u0141ukasz \u0110or\u0111e","sha_stored":"c45e3aee0ae28632e7c7e59673fc5e08cf31135d2b83cfb91c98cefe9c00daeb","sha_redacted":"c45e3aee0ae28632e7c7e59673fc5e08cf31135d2b83cfb91c98cefe9c00daeb"},
 {"input":"\ud83d\ude00 combat \ud83e\udd4a \u674e\u5c0f\u9f8d \u039d\u03af\u03ba\u03bf\u03c2","redacted":"\ud83d\ude00 combat \ud83e\udd4a \u674e\u5c0f\u9f8d \u039d\u03af\u03ba\u03bf\u03c2","sha_stored":"4a282cb2bb3cd86827aa5d35dab61aead8c8dabe7ce1301757a5adf5a8f74855","sha_redacted":"4a282cb2bb3cd86827aa5d35dab61aead8c8dabe7ce1301757a5adf5a8f74855"},
 {"input":"ligne1\r\nligne2\n\tindent\u00a0nbsp\u2028ls","redacted":"ligne1\r\nligne2\n\tindent\u00a0nbsp\u2028ls","sha_stored":"e7a38f0e350fd4b152dccd4d65cb77b5cdd23746b6cf7a90de3e6ec4c2599238","sha_redacted":"e7a38f0e350fd4b152dccd4d65cb77b5cdd23746b6cf7a90de3e6ec4c2599238"},
 {"input":"<script>fetch(u,{headers:{\"X-CSRF-TOKEN\":\"abc123\"}})</script>","redacted":"<script>fetch(u,{headers:{\"X-CSRF-TOKEN\"\"[redacted]\"}})</script>","sha_stored":"736f073ebc6127db1e60b73932f0887b40eaf55c505f97131677beb900497520","sha_redacted":"21ad88a6ec281ecedab86cc0f40fe6c49880cb5dc30c40c1f8ecf93e6a54b0ac"},
 {"input":"<script>fetch(u,{headers:{'x-csrf-token' : 'zzz999'}})</script>","redacted":"<script>fetch(u,{headers:{'X-CSRF-TOKEN''[redacted]'}})</script>","sha_stored":"7e0839880be31273b77c37c176aa65f8e634bec1d91f6f9f1065d7693fa18e4b","sha_redacted":"7afdb24ed81cfbc580f6c193aa0074690b63586e2873b74c65329cb4bcdc0b19"},
 {"input":"{\"X-CSRF-TOKEN\":\"abc\", \"other\":\"keep\"}","redacted":"{\"X-CSRF-TOKEN\"\"[redacted]\", \"other\":\"keep\"}","sha_stored":"0720561cfdbdca632c49e403cb1fc93c5e3dc70b6a209508c9c3839f4a19f1d6","sha_redacted":"8cf72c603bc5a9852ae8e0672d981f134a1c31922e17e221c5a916dd53d1c762"},
 {"input":"{\"X-CSRF-TOKEN\"\ufeff:\u00a0\"tok-with-bom\"}","redacted":"{\"X-CSRF-TOKEN\"\"[redacted]\"}","sha_stored":"8243466436c27fb67efea524b2b404758568a50aa6c5d7ce33af8d07eec32099","sha_redacted":"809360f3804df1ea77e6b87c957e104dcd494706170b0a4bb3ebf43976ac8f51"},
 {"input":"{\"X-CSRF-TOKEN\": \"[redacted]\"}","redacted":"{\"X-CSRF-TOKEN\"\"[redacted]\"}","sha_stored":"a2c825bb1c89bdab1ecbb8f10dc470c342543f38402ed5f77e74b9cee3826db7","sha_redacted":"809360f3804df1ea77e6b87c957e104dcd494706170b0a4bb3ebf43976ac8f51"},
 {"input":"{\"X-CSRF-TOKEN\":\"tok\"} puis {\"X-Csrf-Token\":'second'}","redacted":"{\"X-CSRF-TOKEN\"\"[redacted]\"} puis {\"X-CSRF-TOKEN\"'[redacted]'}","sha_stored":"588f7807da87a2825edb033272263f264758d5df28d28a81f620b3d841e5df45","sha_redacted":"f50cf1d1cab368cb2e3b02302e5be5f09662ba638922a85f4aab7f0bd4b3279f"},
 {"input":"{\"X-CSRF-TOKEN\":\"a\nb\nc\"} fin","redacted":"{\"X-CSRF-TOKEN\"\"[redacted]\"} fin","sha_stored":"10733d98ff136f0d24b2d60a8226e5e86a3b37aad255b8d8408334666f39846b","sha_redacted":"d5803fc26b0dff6c932834d1e31f9392018204cfc182a78117d13db9468061ad"},
 {"input":"{\"X-CSRF-TO\u212aEN\":\"kelvin-sign\"}","redacted":"{\"X-CSRF-TO\u212aEN\":\"kelvin-sign\"}","sha_stored":"05e9ca2cb8ac5da818287c0a008635e9732fcfedcdb47a725785989faa0edeef","sha_redacted":"05e9ca2cb8ac5da818287c0a008635e9732fcfedcdb47a725785989faa0edeef"},
 {"input":"{\"X-CSRF-TOKEN\":\"abc\"","redacted":"{\"X-CSRF-TOKEN\"\"[redacted]\"","sha_stored":"fa0a0b8da0045558492f01ea84be0a0a06e8f87ed588956ac5a7bbfd131d426b","sha_redacted":"5788d1e9107565548e014f68184b5dc695fefd927022a1aaf9511f6d47d718df"},
 {"input":"\"X-CSRF-TOKEN\":","redacted":"\"X-CSRF-TOKEN\":","sha_stored":"5fbb8723738c64c24e202d4d2d9f029f4b1fc1ec6edcb66b94e5b5e2a579b21b","sha_redacted":"5fbb8723738c64c24e202d4d2d9f029f4b1fc1ec6edcb66b94e5b5e2a579b21b"}
]
""")

ALGORITHM = 'sha256_utf8_after_redact'
FETCHED_AT = '2026-12-12T03:59:58.123Z'
LYON_URL = 'https://pflmma.com/event/pfl-lyon-2026'
DUBAI_URL = 'https://pflmma.com/event/pfl-dubai-2026'
LYON_CARD = (
    '<div id="fight_card_component">'
    '<div class="matchupRow">Boris Atangana vs. Bryan Battle <a href="/fighter/boris-atangana">Boris Atangana</a> '
    '<a href="/fighter/bryan-battle">Bryan Battle</a></div></div>'
)
LYON_PAGE = '<html><body><h1>PFL Lyon</h1><p>19 d\u00e9cembre 2026</p>' + LYON_CARD + '</body></html>'
DUBAI_CARD = (
    '<div id="fight_card_component">'
    '<div class="matchupRow">Jon Jones vs. Zed Ray <a href="/fighter/jon-jones">Jon Jones</a> '
    '<a href="/fighter/zed-ray">Zed Ray</a></div></div>'
)
DUBAI_PAGE = '<html><body><h1>PFL Dubai</h1><p>14 novembre 2026</p>' + DUBAI_CARD + '</body></html>'
EVENT = {'id': 'pfl-lyon-2026', 'title': 'PFL Lyon', 'date': '2026-12-19', 'url': LYON_URL, 'official': True}
CARDS = [{'event_id': EVENT['id'], 'position': 0, 'is_active': True, 'name': 'Carte compl\u00e8te'}]


def sha(value):
    return hashlib.sha256(value.encode('utf-8')).hexdigest()


def evidence_fields(card, page, status=200, fetched_at=FETCHED_AT):
    return {
        'card_html_sha256': sha(card) if card else '',
        'page_html_sha256': sha(page) if page else '',
        'http_status': status,
        'fetched_at': fetched_at,
    }


def item(url, date, card, page, **overrides):
    value = {
        'source_url': url,
        'metadata': {'date': date, 'status': 'metadata_found'},
        'card_html': card,
        'page_html': page,
    }
    value.update(evidence_fields(card, page))
    value.update(overrides)
    return value


def daily_report(items, **extra):
    report = {
        'mode': 'pfl_browser_discovery_report',
        'candidates': items,
        'errors': [],
        'summary': {'pages_fetched': len(items)},
        'html_fingerprint_algorithm': ALGORITHM,
    }
    report.update(extra)
    return report


def load(report):
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / 'daily.json'
        path.write_text(json.dumps(report), encoding='utf-8')
        return load_discovery_candidates(str(path))


def evidence_of(candidate_item, report_extra=None, remove_report_keys=()):
    report = daily_report([candidate_item], **(report_extra or {}))
    for key in remove_report_keys:
        report.pop(key, None)
    return load(report)[normalized_slug(candidate_item['source_url'], candidate_item['metadata']['date'])]['evidence']


class NodeParityTests(unittest.TestCase):
    def test_vectors_cover_redaction_and_non_ascii_text(self):
        self.assertGreaterEqual(len(NODE_VECTORS), 15)
        self.assertGreaterEqual(sum(v['input'] != v['redacted'] for v in NODE_VECTORS), 5)
        self.assertTrue(any(any(ord(c) > 0xFFFF for c in v['input']) for v in NODE_VECTORS))

    def test_python_sha256_of_stored_strings_matches_node(self):
        for index, vector in enumerate(NODE_VECTORS):
            with self.subTest(index=index):
                self.assertEqual(html_sha256(vector['input']), vector['sha_stored'])

    def test_python_redaction_matches_node_output_exactly(self):
        for index, vector in enumerate(NODE_VECTORS):
            with self.subTest(index=index):
                self.assertEqual(redact_csrf_tokens(vector['input']), vector['redacted'])
                self.assertEqual(html_sha256(redact_csrf_tokens(vector['input'])), vector['sha_redacted'])

    def test_node_output_is_a_fixed_point_of_the_redaction(self):
        for index, vector in enumerate(NODE_VECTORS):
            with self.subTest(index=index):
                self.assertEqual(redact_csrf_tokens(vector['redacted']), vector['redacted'])

    def test_redaction_removes_the_secret_value(self):
        for vector in NODE_VECTORS:
            for secret in ('abc123', 'zzz999', 'tok-with-bom', 'second'):
                if secret in vector['input']:
                    self.assertNotIn(secret, vector['redacted'])

    def test_fingerprint_algorithm_name_is_the_node_one(self):
        self.assertEqual(HTML_FINGERPRINT_ALGORITHM, ALGORITHM)
        self.assertEqual(EVIDENCE_FIELDS, ('card_html_sha256', 'page_html_sha256', 'http_status', 'fetched_at'))


class LoaderEvidenceTests(unittest.TestCase):
    def test_verified_evidence_keeps_exact_values_for_the_right_candidate(self):
        lyon = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        dubai = item(DUBAI_URL, '2026-11-14', DUBAI_CARD, DUBAI_PAGE)
        loaded = load(daily_report([lyon, dubai]))
        for source in (lyon, dubai):
            candidate = loaded[normalized_slug(source['source_url'], source['metadata']['date'])]
            evidence = candidate['evidence']
            self.assertEqual(evidence['status'], 'verified')
            self.assertEqual(evidence['reason'], '')
            self.assertEqual(evidence['algorithm'], ALGORITHM)
            for field in EVIDENCE_FIELDS:
                self.assertEqual(evidence['received'][field], source[field])
                self.assertIs(type(evidence['received'][field]), type(source[field]))
            self.assertEqual(evidence['computed'], {
                'card_html_sha256': source['card_html_sha256'],
                'page_html_sha256': source['page_html_sha256'],
            })
        self.assertNotEqual(
            loaded[normalized_slug(LYON_URL, '2026-12-19')]['evidence']['received']['card_html_sha256'],
            loaded[normalized_slug(DUBAI_URL, '2026-11-14')]['evidence']['received']['card_html_sha256'],
        )

    def test_null_html_is_rejected_without_changing_received_evidence(self):
        for name in ('card', 'page'):
            for fingerprint in ('', sha('')):
                with self.subTest(name=name, fingerprint=fingerprint):
                    source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
                    source[f'{name}_html'] = None
                    source[f'{name}_html_sha256'] = fingerprint
                    evidence = evidence_of(source)
                    self.assertEqual(evidence['status'], 'invalid')
                    self.assertEqual(evidence['reason'], f'{name}_html_malformed')
                    self.assertEqual(evidence['received'], {key: source[key] for key in EVIDENCE_FIELDS})
                    self.assertNotIn('computed', evidence)

    def test_empty_page_is_distinct_from_null(self):
        source = item(LYON_URL, '2026-12-19', LYON_CARD, '')
        evidence = evidence_of(source)
        self.assertEqual(evidence['status'], 'verified')
        self.assertEqual(evidence['received']['page_html_sha256'], '')

    def test_legacy_null_html_keeps_historical_incomplete_result(self):
        source = item(LYON_URL, '2026-12-19', None, LYON_PAGE)
        for key in EVIDENCE_FIELDS:
            del source[key]
        data = daily_report([source])
        del data['html_fingerprint_algorithm']
        candidates = load(data)
        candidate = next(iter(candidates.values()))
        self.assertEqual(candidate['card_html'], '')
        self.assertEqual(candidate['evidence'], {'status': 'absent', 'reason': 'evidence_absent'})
        result = build_report([EVENT], {}, discovery_candidates=candidates, cards=CARDS)
        self.assertEqual(result['errors'][0]['reason'], 'discovery_candidate_incomplete')

    def test_null_html_evidence_refuses_event_with_specific_reason(self):
        for name in ('card', 'page'):
            with self.subTest(name=name):
                source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
                source[f'{name}_html'] = None
                source[f'{name}_html_sha256'] = ''
                with mock.patch.object(rec, 'reconcile_event', side_effect=AssertionError('unexpected reconciliation')):
                    result = build_report([EVENT], {}, discovery_candidates=load(daily_report([source])), cards=CARDS)
                self.assertEqual(result['reports'], [])
                self.assertEqual(result['errors'][0]['reason'], 'discovery_evidence_invalid')
                self.assertEqual(result['errors'][0]['evidence_reason'], f'{name}_html_malformed')

    def test_historical_candidate_fields_are_unchanged(self):
        loaded = load(daily_report([item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)]))
        candidate = loaded[normalized_slug(LYON_URL, '2026-12-19')]
        self.assertEqual({key: value for key, value in candidate.items() if key != 'evidence'}, {
            'source_url': LYON_URL, 'date': '2026-12-19', 'card_html': LYON_CARD, 'page_html': LYON_PAGE,
        })

    def test_old_report_without_evidence_gets_no_artificial_proof(self):
        legacy = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        for field in EVIDENCE_FIELDS:
            legacy.pop(field)
        evidence = evidence_of(legacy, remove_report_keys=('html_fingerprint_algorithm',))
        self.assertEqual(evidence, {'status': 'absent', 'reason': 'evidence_absent'})
        self.assertNotIn('received', evidence)
        self.assertNotIn('computed', evidence)

    def test_candidate_without_evidence_in_a_report_declaring_fingerprints_is_invalid(self):
        legacy = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        for field in EVIDENCE_FIELDS:
            legacy.pop(field)
        evidence = evidence_of(legacy)
        self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'evidence_incomplete'))
        self.assertEqual(evidence['received'], {})

    def test_partial_evidence_is_invalid(self):
        partial = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        partial.pop('fetched_at')
        evidence = evidence_of(partial)
        self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'evidence_incomplete'))
        self.assertNotIn('fetched_at', evidence['received'])

    def test_missing_or_unknown_algorithm_is_refused_explicitly(self):
        source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        missing = evidence_of(source, remove_report_keys=('html_fingerprint_algorithm',))
        self.assertEqual((missing['status'], missing['reason']), ('invalid', 'fingerprint_algorithm_missing'))
        self.assertNotIn('algorithm', missing)
        for value in ('sha1_utf8_after_redact', 'SHA256_UTF8_AFTER_REDACT', '', None, 256, ['sha256_utf8_after_redact']):
            with self.subTest(algorithm=value):
                unknown = evidence_of(source, report_extra={'html_fingerprint_algorithm': value})
                self.assertEqual((unknown['status'], unknown['reason']), ('invalid', 'fingerprint_algorithm_unknown'))
                self.assertEqual(unknown['algorithm'], value)

    def test_html_modified_after_fingerprint_is_rejected_without_correction(self):
        source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        source['card_html'] = LYON_CARD.replace('Bryan Battle', 'Someone Else')
        evidence = evidence_of(source)
        self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'card_fingerprint_mismatch'))
        self.assertEqual(evidence['received']['card_html_sha256'], sha(LYON_CARD))
        self.assertEqual(evidence['computed']['card_html_sha256'], sha(source['card_html']))
        self.assertNotEqual(evidence['received']['card_html_sha256'], evidence['computed']['card_html_sha256'])
        page_changed = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        page_changed['page_html'] = LYON_PAGE + '<!-- ajout -->'
        evidence = evidence_of(page_changed)
        self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'page_fingerprint_mismatch'))

    def test_deliberately_wrong_fingerprint_is_rejected(self):
        for field, reason in (('card_html_sha256', 'card_fingerprint_mismatch'), ('page_html_sha256', 'page_fingerprint_mismatch')):
            with self.subTest(field=field):
                source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, **{field: 'f' * 64})
                evidence = evidence_of(source)
                self.assertEqual((evidence['status'], evidence['reason']), ('invalid', reason))
                self.assertEqual(evidence['received'][field], 'f' * 64)

    def test_malformed_fingerprints_are_rejected(self):
        good = sha(LYON_CARD)
        for value in (good.upper(), good[:-1], good + '0', 'g' * 64, ' ' + good, None, 12, [good], {'sha': good}, True):
            with self.subTest(value=repr(value)[:30]):
                source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, card_html_sha256=value)
                evidence = evidence_of(source)
                self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'fingerprint_malformed'))
                self.assertEqual(evidence['received']['card_html_sha256'], value)

    def test_empty_html_absent_html_and_missing_fingerprint_are_distinguished(self):
        empty_card = item(LYON_URL, '2026-12-19', '', LYON_PAGE)
        evidence = evidence_of(empty_card)
        self.assertEqual(evidence['status'], 'verified')
        self.assertEqual(evidence['received']['card_html_sha256'], '')
        self.assertEqual(evidence['computed']['card_html_sha256'], '')

        for_empty = item(LYON_URL, '2026-12-19', '', LYON_PAGE, card_html_sha256=sha('x'))
        self.assertEqual(evidence_of(for_empty)['reason'], 'card_fingerprint_for_missing_html')

        missing_for_html = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, card_html_sha256='')
        self.assertEqual(evidence_of(missing_for_html)['reason'], 'card_fingerprint_missing_for_html')

        absent_field = item(LYON_URL, '2026-12-19', '', LYON_PAGE)
        absent_field.pop('card_html')
        self.assertEqual(evidence_of(absent_field)['reason'], 'card_html_field_absent')
        absent_page = item(LYON_URL, '2026-12-19', LYON_CARD, '')
        absent_page.pop('page_html')
        self.assertEqual(evidence_of(absent_page)['reason'], 'page_html_field_absent')

    def test_none_empty_string_and_zero_are_not_interchangeable(self):
        none_status = evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, http_status=None))
        zero_status = evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, http_status=0))
        for evidence in (none_status, zero_status):
            self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'http_status_not_successful'))
        self.assertIsNone(none_status['received']['http_status'])
        self.assertEqual(zero_status['received']['http_status'], 0)
        self.assertIsNotNone(zero_status['received']['http_status'])
        self.assertIs(type(zero_status['received']['http_status']), int)

        empty_time = evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, fetched_at=''))
        none_time = evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, fetched_at=None))
        self.assertEqual(empty_time['reason'], 'fetched_at_invalid')
        self.assertEqual(empty_time['received']['fetched_at'], '')
        self.assertEqual(none_time['reason'], 'fetched_at_malformed')
        self.assertIsNone(none_time['received']['fetched_at'])

        for value in (True, '200', 200.0):
            with self.subTest(status=repr(value)):
                evidence = evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, http_status=value))
                self.assertEqual(evidence['reason'], 'http_status_malformed')

        for value in ('2026-12-12 03:59:58', 'hier', '2026-12-12T03:59:58'):
            with self.subTest(fetched_at=value):
                evidence = evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, fetched_at=value))
                self.assertEqual(evidence['reason'], 'fetched_at_invalid')

    def test_failed_observations_never_become_verified_evidence(self):
        for status in (503, 404, 301, None, 0):
            with self.subTest(status=status):
                failed = item(LYON_URL, '2026-12-19', '', '', http_status=status, fetched_at='')
                evidence = evidence_of(failed)
                self.assertEqual(evidence['status'], 'invalid')
                self.assertEqual(evidence['reason'], 'http_status_not_successful')

    def test_report_with_discovery_errors_is_still_refused_by_the_loader(self):
        report = daily_report([item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)], errors=[{'source_url': DUBAI_URL, 'reason': 'x'}])
        with self.assertRaises(ValueError):
            load(report)

    def test_html_that_still_contains_a_csrf_token_is_rejected_even_with_a_matching_fingerprint(self):
        leaking = LYON_PAGE + '<script>x({"X-CSRF-TOKEN":"abc123"})</script>'
        evidence = evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, leaking))
        self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'page_html_not_redacted'))
        redacted = redact_csrf_tokens(leaking)
        self.assertEqual(evidence_of(item(LYON_URL, '2026-12-19', LYON_CARD, redacted))['status'], 'verified')

    def test_html_that_cannot_be_encoded_as_utf8_is_rejected(self):
        broken = LYON_CARD + '\ud800'
        source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, card_html_sha256='a' * 64)
        source['card_html'] = broken
        evidence = verify_discovery_evidence(source, {'html_fingerprint_algorithm': ALGORITHM}, broken, LYON_PAGE)
        self.assertEqual((evidence['status'], evidence['reason']), ('invalid', 'card_html_not_utf8_encodable'))

    def test_verification_does_not_mutate_its_inputs(self):
        source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, card_html_sha256='f' * 64)
        before = copy.deepcopy(source)
        report = daily_report([source])
        report_before = copy.deepcopy(report)
        verify_discovery_evidence(source, report, source['card_html'], source['page_html'])
        self.assertEqual(source, before)
        self.assertEqual(report, report_before)


class ReconciliationEvidenceTests(unittest.TestCase):
    def candidates_for(self, source):
        return load(daily_report([source]))

    def test_invalid_evidence_refuses_the_event_without_reconciling_it(self):
        source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE, card_html_sha256='f' * 64)
        with mock.patch.object(rec, 'reconcile_event', side_effect=AssertionError('ne doit pas être appelé')):
            report = build_report([EVENT], {}, discovery_candidates=self.candidates_for(source), cards=CARDS)
        self.assertEqual(report['reports'], [])
        self.assertEqual(report['errors'], [{
            'event_id': EVENT['id'], 'url': LYON_URL,
            'reason': 'discovery_evidence_invalid', 'evidence_reason': 'card_fingerprint_mismatch',
        }])
        self.assertIs(report['coverage']['complete'], False)
        self.assertEqual(report['events_observed'], 0)

    def test_verified_evidence_reaches_the_event_report_unchanged(self):
        source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        candidates = self.candidates_for(source)
        seen = {}

        def fake_reconcile(event, existing, html, discovery=None, cards=None):
            seen['discovery'] = discovery
            return {'event_id': event['id'], 'source_validation': {'can_reconcile': True}, 'proposals': [],
                    'observed_fights': [], 'source_evidence': discovery['evidence']}

        with mock.patch.object(rec, 'reconcile_event', side_effect=fake_reconcile):
            report = build_report([EVENT], {}, discovery_candidates=candidates, cards=CARDS)
        expected = candidates[normalized_slug(LYON_URL, '2026-12-19')]['evidence']
        self.assertEqual(seen['discovery']['evidence'], expected)
        self.assertEqual(report['reports'][0]['source_evidence'], expected)
        self.assertEqual(report['errors'], [])

    def test_old_report_still_reconciles_and_is_marked_without_proof(self):
        legacy = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        for field in EVIDENCE_FIELDS:
            legacy.pop(field)
        report_data = daily_report([legacy])
        report_data.pop('html_fingerprint_algorithm')
        candidates = load(report_data)
        with mock.patch.object(rec, 'reconcile_event', side_effect=lambda event, existing, html, discovery=None, cards=None: {
                'event_id': event['id'], 'source_validation': {'can_reconcile': True}, 'proposals': [],
                'observed_fights': [], 'source_evidence': discovery['evidence']}):
            report = build_report([EVENT], {}, discovery_candidates=candidates, cards=CARDS)
        self.assertEqual(report['errors'], [])
        self.assertEqual(report['reports'][0]['source_evidence'], {'status': 'absent', 'reason': 'evidence_absent'})

    def test_event_report_marks_missing_evidence_without_inventing_values(self):
        discovery = {'source_url': LYON_URL, 'date': '2026-12-19', 'card_html': LYON_CARD, 'page_html': LYON_PAGE}
        result = reconcile_event(EVENT, [], '', discovery, cards=CARDS)
        self.assertEqual(result['source_evidence'], {'status': 'absent', 'reason': 'evidence_absent'})
        self.assertNotIn('source_evidence', reconcile_event(EVENT, [], LYON_PAGE, cards=CARDS))

    def test_historical_fields_and_classification_are_unchanged_by_evidence(self):
        base = {'source_url': LYON_URL, 'date': '2026-12-19', 'card_html': LYON_CARD, 'page_html': LYON_PAGE}
        verified = dict(base, evidence={'status': 'verified', 'reason': '', 'algorithm': ALGORITHM,
                                        'received': evidence_fields(LYON_CARD, LYON_PAGE),
                                        'computed': {'card_html_sha256': sha(LYON_CARD), 'page_html_sha256': sha(LYON_PAGE)}})
        with_evidence = reconcile_event(EVENT, [], '', verified, cards=CARDS)
        without_evidence = reconcile_event(EVENT, [], '', base, cards=CARDS)
        for result in (with_evidence, without_evidence):
            for proposal in result['proposals']:
                proposal['evidence'].pop('checked_at', None)
        self.assertEqual(with_evidence.pop('source_evidence')['status'], 'verified')
        self.assertEqual(without_evidence.pop('source_evidence')['status'], 'absent')
        self.assertEqual(with_evidence, without_evidence)

    def test_loader_and_report_never_write_or_publish(self):
        source = item(LYON_URL, '2026-12-19', LYON_CARD, LYON_PAGE)
        with mock.patch.object(rec, 'supabase_client', side_effect=AssertionError('accès base interdit')), \
                mock.patch.object(rec, 'save_report', side_effect=AssertionError('écriture interdite')):
            candidates = self.candidates_for(source)
            report = build_report([EVENT], {}, discovery_candidates=candidates, cards=CARDS)
        self.assertIs(report['automatic_publication'], False)
        self.assertNotIn('saved', report)
        self.assertIsInstance(json.dumps(report), str)


if __name__ == '__main__':
    unittest.main()

"""Contrat de publication de publish_update_event_v1 : une publication n'est confirmee que si la reponse est coherente.

Reference : supabase/migrations/20261205200318_publish_update_event_v1.sql (toutes les branches de retour).
Hors ligne : aucun reseau, aucun client Supabase reel.
"""
import unittest

import pfl_update_event_run as r

c = r.contract
PID = '00000000-0000-4000-8000-000000000001'
DATE_CHANGE = {'field': 'event_date', 'from': '2026-12-19', 'to': '2026-12-20'}
EXPECTED = {'pfl-lyon': {'changes': {'event_date': ('2026-12-19', '2026-12-20')}, 'promote_official': False},
            'pfl-official-only': {'changes': {}, 'promote_official': True}}


def published(**changes):
    value = {'status': 'published', 'proposal_id': PID, 'event_id': 'pfl-lyon', 'applied_updates': [dict(DATE_CHANGE)],
             'agenda_writes': True, 'journal_writes': True}
    value.update(changes)
    return value


def non_writing(status, **extra):
    return {'status': status, 'agenda_writes': False, 'journal_writes': False, **extra}


def without(response, key):
    return {name: value for name, value in response.items() if name != key}


class StatusContractTests(unittest.TestCase):
    def test_every_status_with_its_coherent_sql_response(self):
        cases = ((published(), 'published'), (non_writing('already_published'), 'already_done'),
                 (non_writing('already_present'), 'already_done'),
                 (non_writing('review_required', reason='Evenement passe : aucune modification'), 'review_required'),
                 (non_writing('review_required', reason='Ecart de date superieur a 60 jours'), 'review_required'),
                 (non_writing('disabled'), 'disabled'))
        for response, expected in cases:
            with self.subTest(status=response['status']):
                self.assertEqual(r.inspect_outcome(response, PID, EXPECTED), (expected, ''))

    def test_published_requires_both_write_flags_to_be_strictly_true(self):
        for key in ('agenda_writes', 'journal_writes'):
            for value in (False, None, 0, 1, 'true', [], {}):
                with self.subTest(key=key, value=repr(value)):
                    self.assertEqual(r.inspect_outcome(published(**{key: value}), PID, EXPECTED),
                                     ('indeterminate', 'write_flags_contradict_status'))
            self.assertEqual(r.inspect_outcome(without(published(), key), PID, EXPECTED),
                             ('indeterminate', 'write_flags_contradict_status'))

    def test_a_published_status_alone_is_never_a_confirmation(self):
        self.assertEqual(r.inspect_outcome({'status': 'published'}, PID, EXPECTED), ('indeterminate', 'write_flags_contradict_status'))

    def test_non_writing_statuses_must_report_no_write(self):
        for status in ('already_published', 'already_present', 'review_required', 'disabled'):
            for agenda, journal in ((True, False), (False, True), (True, True), (None, False), (0, 0), ('false', 'false')):
                with self.subTest(status=status, flags=(agenda, journal)):
                    response = {'status': status, 'agenda_writes': agenda, 'journal_writes': journal}
                    if status == 'review_required':
                        response['reason'] = 'x'
                    self.assertEqual(r.inspect_outcome(response, PID, EXPECTED), ('indeterminate', 'write_flags_contradict_status'))
            self.assertEqual(r.inspect_outcome({'status': status}, PID, EXPECTED), ('indeterminate', 'write_flags_contradict_status'))

    def test_review_required_needs_a_non_empty_text_reason(self):
        for reason in (None, '', '   ', 5, True, ['x']):
            with self.subTest(reason=repr(reason)):
                self.assertEqual(r.inspect_outcome(non_writing('review_required', reason=reason), PID, EXPECTED),
                                 ('indeterminate', 'review_reason_missing'))
        self.assertEqual(r.inspect_outcome(non_writing('review_required'), PID, EXPECTED), ('indeterminate', 'review_reason_missing'))

    def test_unknown_malformed_or_absent_responses_are_indeterminate(self):
        for bad in (None, [], 'published', 0, True):
            with self.subTest(bad=repr(bad)):
                self.assertEqual(r.inspect_outcome(bad, PID, EXPECTED), ('indeterminate', 'response_not_an_object'))
        for bad in ({}, {'status': None}, {'status': ''}, {'status': 'weird'}, {'status': 'Published'}, {'status': ['published']},
                    {'status': 'error'}, {'ok': True}, {'status': 'failed'}):
            with self.subTest(bad=bad):
                self.assertEqual(r.inspect_outcome({**bad, 'agenda_writes': False, 'journal_writes': False}, PID, EXPECTED),
                                 ('indeterminate', 'unknown_status'))


class EnvelopeAndCardinalityTests(unittest.TestCase):
    def test_extra_keys_make_the_envelope_ambiguous_for_every_status(self):
        for response in (published(), non_writing('already_published'), non_writing('already_present'), non_writing('disabled'),
                         non_writing('review_required', reason='x')):
            for extra in ({'error': 'boom'}, {'error_type': 'RpcError'}, {'data': {}}, {'note': 'x'}):
                with self.subTest(status=response['status'], extra=sorted(extra)):
                    self.assertEqual(r.inspect_outcome({**response, **extra}, PID, EXPECTED), ('indeterminate', 'response_envelope_ambiguous'))

    def test_reason_is_only_allowed_on_review_required(self):
        self.assertEqual(r.inspect_outcome(non_writing('disabled', reason='x'), PID, EXPECTED), ('indeterminate', 'response_envelope_ambiguous'))

    def test_single_row_accepts_one_object_or_a_one_element_list_only(self):
        self.assertEqual(c.single_row({'a': 1}), ({'a': 1}, ''))
        self.assertEqual(c.single_row([{'a': 1}]), ({'a': 1}, ''))
        for data in ([], [{'a': 1}, {'a': 2}], [{'a': 1}, {}]):
            with self.subTest(data=data):
                self.assertEqual(c.single_row(data), (None, 'response_cardinality_invalid'))
        for data in (None, 'x', 3, True, [1], [None], [[{'a': 1}]]):
            with self.subTest(data=data):
                self.assertEqual(c.single_row(data), (None, 'response_not_an_object'))


class IdentityTests(unittest.TestCase):
    def test_proposal_and_event_identity_must_match(self):
        for changes, problem in (({'event_id': None}, 'published_identity_invalid'), ({'event_id': ''}, 'published_identity_invalid'),
                                 ({'event_id': 5}, 'published_identity_invalid'), ({'proposal_id': None}, 'published_identity_invalid'),
                                 ({'proposal_id': '00000000-0000-4000-8000-000000000002'}, 'published_identity_invalid')):
            with self.subTest(changes=changes):
                self.assertEqual(r.inspect_outcome(published(**changes), PID, EXPECTED), ('indeterminate', problem))
        for key in ('event_id', 'proposal_id'):
            self.assertEqual(r.inspect_outcome(without(published(), key), PID, EXPECTED), ('indeterminate', 'published_identity_invalid'))

    def test_the_returned_event_must_be_one_of_the_recorded_report(self):
        self.assertEqual(r.inspect_outcome(published(event_id='pfl-dubai'), PID, EXPECTED), ('indeterminate', 'published_event_unexpected'))
        self.assertEqual(r.inspect_outcome(published(event_id='pfl-dubai'), PID, None), ('published', ''))

    def test_the_returned_event_must_be_the_one_of_the_proposal_that_was_read_back(self):
        self.assertEqual(r.inspect_outcome(published(), PID, EXPECTED, {PID: 'pfl-lyon'}), ('published', ''))
        for mapping in ({PID: 'pfl-official-only'}, {}, {'00000000-0000-4000-8000-000000000002': 'pfl-lyon'}):
            with self.subTest(mapping=mapping):
                self.assertEqual(r.inspect_outcome(published(), PID, EXPECTED, mapping),
                                 ('indeterminate', 'published_event_differs_from_proposal'))
        self.assertEqual(r.inspect_outcome(published(), PID, EXPECTED, None), ('published', ''))

    def test_a_mapping_never_turns_a_refusal_or_a_known_state_into_a_publication(self):
        for response, expected in ((non_writing('already_published'), 'already_done'), (non_writing('disabled'), 'disabled')):
            self.assertEqual(r.inspect_outcome(response, PID, EXPECTED, {PID: 'pfl-other'}), (expected, ''))


class AppliedUpdatesTests(unittest.TestCase):
    def check(self, applied, event_id='pfl-lyon'):
        return r.inspect_outcome(published(applied_updates=applied, event_id=event_id), PID, EXPECTED)

    def test_valid_changes(self):
        self.assertEqual(self.check([dict(DATE_CHANGE)]), ('published', ''))
        self.assertEqual(self.check([dict(DATE_CHANGE), {'field': 'official', 'from': 'false', 'to': 'true'}]),
                         ('indeterminate', 'published_updates_mismatch'))
        self.assertEqual(self.check([{'field': 'official', 'from': 'false', 'to': 'true'}], 'pfl-official-only'), ('published', ''))

    def test_nullable_previous_value_is_accepted_only_when_expected(self):
        expected = {'pfl-lyon': {'changes': {'place': (None, 'Lyon')}, 'promote_official': False}}
        response = published(applied_updates=[{'field': 'place', 'from': None, 'to': 'Lyon'}])
        self.assertEqual(r.inspect_outcome(response, PID, expected), ('published', ''))
        for before in ('Paris', '', 0, False):
            with self.subTest(before=repr(before)):
                response = published(applied_updates=[{'field': 'place', 'from': before, 'to': 'Lyon'}])
                problem = 'published_updates_mismatch' if isinstance(before, str) else 'published_updates_invalid'
                self.assertEqual(r.inspect_outcome(response, PID, expected), ('indeterminate', problem))
        wrong_expected = {'pfl-lyon': {'changes': {'place': ('Paris', 'Lyon')}, 'promote_official': False}}
        self.assertEqual(r.inspect_outcome(
            published(applied_updates=[{'field': 'place', 'from': None, 'to': 'Lyon'}]), PID, wrong_expected),
            ('indeterminate', 'published_updates_mismatch'))
        null_response = published(applied_updates=[{'field': 'place', 'from': None, 'to': 'Lyon'}])
        self.assertEqual(r.inspect_outcome(null_response, PID, None),
                         ('indeterminate', 'published_updates_mismatch'))


    def test_list_shape_and_size(self):
        item = dict(DATE_CHANGE)
        for applied in (None, [], {}, 'x', (item,), [item, item], [item, 'x'], [None], ['x'],
                        [{'field': name, 'from': 'a', 'to': 'b'} for name in ('event_date', 'place', 'title', 'official', 'place')]):
            with self.subTest(applied=repr(applied)[:50]):
                self.assertEqual(self.check(applied)[0], 'indeterminate')

    def test_each_key_is_required_and_extra_keys_are_refused(self):
        for key in ('field', 'from', 'to'):
            self.assertEqual(self.check([without(DATE_CHANGE, key)]), ('indeterminate', 'published_updates_invalid'))
        self.assertEqual(self.check([{**DATE_CHANGE, 'source_url': 'x'}]), ('indeterminate', 'published_updates_invalid'))
        for key, value in (('field', 'country'), ('field', None), ('from', None), ('from', 5), ('to', None), ('to', ''), ('to', '  '), ('to', ['x'])):
            with self.subTest(key=key, value=value):
                self.assertEqual(self.check([{**DATE_CHANGE, key: value}])[0], 'indeterminate')

    def test_dates_must_be_real_calendar_dates(self):
        for bad in ('2026-02-30', '2026-13-01', '2026-00-10', '2026-12-32', '2027-02-29', '2026-12-2', '2026/12/20', '2026-12-20T00:00:00',
                    '2026-12-20\n', '\uff12026-12-20'):
            with self.subTest(bad=bad):
                self.assertEqual(self.check([{**DATE_CHANGE, 'to': bad}]), ('indeterminate', 'published_updates_invalid'))
                self.assertEqual(self.check([{**DATE_CHANGE, 'from': bad}]), ('indeterminate', 'published_updates_invalid'))
        self.assertTrue(r._valid_date('2028-02-29'))
        self.assertFalse(r._valid_date(None))

    def test_a_change_with_identical_before_and_after_is_refused(self):
        self.assertEqual(self.check([{'field': 'event_date', 'from': '2026-12-20', 'to': '2026-12-20'}]),
                         ('indeterminate', 'published_update_without_change'))
        self.assertEqual(self.check([{'field': 'place', 'from': 'Lyon', 'to': 'Lyon'}]), ('indeterminate', 'published_update_without_change'))

    def test_official_change_is_exactly_false_to_true(self):
        for before, after in (('true', 'false'), ('true', 'true'), ('false', 'false'), ('False', 'True'), ('', 'true')):
            with self.subTest(before=before, after=after):
                self.assertEqual(self.check([{'field': 'official', 'from': before, 'to': after}], 'pfl-official-only'),
                                 ('indeterminate', 'published_updates_invalid'))

    def test_announced_changes_must_match_the_recorded_proposal(self):
        for applied in ([{'field': 'event_date', 'from': '2026-12-19', 'to': '2026-12-21'}],
                        [{'field': 'event_date', 'from': '2026-12-18', 'to': '2026-12-20'}],
                        [{'field': 'place', 'from': 'a', 'to': 'b'}],
                        [dict(DATE_CHANGE), {'field': 'title', 'from': 'a', 'to': 'b'}],
                        [{'field': 'official', 'from': 'false', 'to': 'true'}]):
            with self.subTest(applied=applied):
                self.assertEqual(self.check(applied), ('indeterminate', 'published_updates_mismatch'))
        self.assertEqual(self.check([dict(DATE_CHANGE)], 'pfl-official-only'), ('indeterminate', 'published_updates_mismatch'))


class ExpectationsTests(unittest.TestCase):
    URL = 'https://pflmma.com/event/pfl-lyon'

    def proposal(self, **changes):
        value = {'kind': 'update_event', 'event_id': 'pfl-lyon', 'source_url': self.URL,
                 'updates': [{'field': 'event_date', 'proposed_value': '2026-12-20'}],
                 'expected_current': {'event_date': '2026-12-19'}}
        value.update(changes)
        return value

    def test_expected_changes_and_source_url_are_computed_from_the_sent_report(self):
        existing = [{'id': 'pfl-lyon', 'official': True}]
        self.assertEqual(r.expectations({'proposals': [self.proposal()]}, existing),
                         {'pfl-lyon': {'source_url': self.URL, 'changes': {'event_date': ('2026-12-19', '2026-12-20')},
                                       'promote_official': False}})
        same = self.proposal(updates=[{'field': 'event_date', 'proposed_value': ' 2026-12-19 '}])
        self.assertEqual(r.expectations({'proposals': [same]}, existing),
                         {'pfl-lyon': {'source_url': self.URL, 'changes': {}, 'promote_official': False}})

    def test_explicit_null_is_preserved_as_the_expected_previous_value(self):
        proposal = self.proposal(updates=[{'field': 'place', 'proposed_value': 'Lyon'}],
                                 expected_current={'place': None})
        self.assertEqual(r.expectations({'proposals': [proposal]}, [{'id': 'pfl-lyon', 'official': True}]),
                         {'pfl-lyon': {'source_url': self.URL, 'changes': {'place': (None, 'Lyon')},
                                       'promote_official': False}})

    def test_the_source_url_is_the_one_of_the_report_not_a_normalised_form(self):
        stored = 'https://pflmma.com/event/pfl-lyon-2026'
        self.assertEqual(r.expectations({'proposals': [self.proposal(source_url=stored)]},
                                         [{'id': 'pfl-lyon', 'official': True}])['pfl-lyon']['source_url'], stored)

    def test_an_unusable_report_is_refused_before_any_call(self):
        for report in ({}, {'proposals': None}, {'proposals': ['x']}, {'proposals': [self.proposal(event_id='')]},
                       {'proposals': [self.proposal(), self.proposal()]}, {'proposals': [self.proposal(updates=[])]},
                       {'proposals': [self.proposal(source_url=None)]}, {'proposals': [self.proposal(source_url='  ')]},
                       {'proposals': [{key: value for key, value in self.proposal().items() if key != 'source_url'}]},
                       {'proposals': [self.proposal(updates=[{'field': 'official', 'proposed_value': 'true'}])]},
                       {'proposals': [self.proposal(updates=[{'field': 'event_date', 'proposed_value': ' '}])]},
                       {'proposals': [self.proposal(updates=[{'field': 'place', 'proposed_value': 'Lyon'}], expected_current={})]},
                       {'proposals': [self.proposal(expected_current=None)]}):
            with self.subTest(report=repr(report)[:60]):
                with self.assertRaises(c.ReportShapeError):
                    r.expectations(report, [{'id': 'pfl-lyon', 'official': True}])


class SummaryAndDiagnosticsTests(unittest.TestCase):
    def test_summary_and_exit_code_distinguish_every_outcome(self):
        entries = [{'classification': name} for name in ('published', 'already_done', 'review_required', 'disabled')]
        self.assertEqual(c.exit_code_for({'publication_summary': c.summarize_publication(entries)}), 0)
        for name in ('failed', 'indeterminate', 'not_attempted'):
            summary = c.summarize_publication(entries + [{'classification': name}])
            self.assertEqual((summary[name], c.exit_code_for({'publication_summary': summary})), (1, 1))
        self.assertEqual(c.summarize_publication([{}, {'classification': 'unknown'}])['indeterminate'], 2)

    def test_error_text_is_bounded_and_secret_like_values_are_removed(self):
        token = 'eyJhbGciOiJIUzI1NiJ9.' + 'a' * 40
        info = c.error_info(RuntimeError('boom Bearer abc.def ' + token + ' sb_secret_abcdefgh12345 ' + 'x' * 500))
        self.assertLessEqual(len(info['error']), 200)
        for secret in ('abc.def', token, 'sb_secret_abcdefgh12345'):
            self.assertNotIn(secret, info['error'])
        self.assertEqual((info['status'], info['error_type']), ('error', 'RuntimeError'))
        self.assertNotIn('eyJ', c.bounded({'k': token}))


if __name__ == '__main__':
    unittest.main()

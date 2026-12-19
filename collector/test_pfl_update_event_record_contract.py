"""Contrat strict de record_update_event_report_v1 (migration 20261205211746) : une reponse invalide bloque toute publication.

Les vrais modules de construction des propositions (update_event_proposals, create_event_proposals) et le vrai check_inputs sont
utilises ; seul le client Supabase est simule. Hors ligne, aucun secret.
"""
import copy
import datetime as dt
import unittest

import pfl_update_event_run as r

c = r.contract
NOW = dt.datetime(2026, 12, 5, 6, 0, tzinfo=dt.timezone.utc)
UNSET = object()
RUN = 'abcdef01-2345-4789-abcd-ef0123456789'
OTHER_RUN = '11111111-2222-4333-8444-555555555555'
A = '0000000a-0000-4000-8000-00000000000a'
B = '0000000b-0000-4000-8000-00000000000b'
C = '0000000c-0000-4000-8000-00000000000c'
SHA = 'f' * 64
EXISTING = [{'id': 'pfl-lyon', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-lyon', 'official_card_url': '', 'event_date': '2026-12-19', 'official': True},
            {'id': 'pfl-card', 'org': 'PFL', 'url': 'https://pflmma.com/event/pfl-card-only', 'official_card_url': '', 'event_date': '2027-01-16', 'official': True}]


def discovery():
    def cand(slug, date):
        url = 'https://pflmma.com/event/' + slug
        return {'source_url': url, 'proposal': 'existing', 'page_html': '',
                'metadata': {'title': slug, 'date': date, 'url': url, 'date_source': 'jsonld'}}
    fillers = [cand('pfl-passe-%d' % i, '2026-01-%02d' % (i + 1)) for i in range(12)]
    return {'candidates': fillers + [cand('pfl-lyon', '2026-12-20'), cand('pfl-card-only', '2027-01-17')]}


def new_run(ids, skipped=0):
    return {'run_id': RUN, 'already_recorded': False, 'proposals_recorded': len(ids), 'proposals_skipped': skipped,
            'proposal_ids': list(ids), 'report_sha256': SHA, 'agenda_writes': False}


def replay(ids):
    return {'run_id': RUN, 'already_recorded': True, 'proposals_recorded': 0, 'proposals_skipped': 0,
            'proposal_ids': list(ids), 'agenda_writes': False}


def variant(base, **changes):
    value = copy.deepcopy(base)
    for key, new in changes.items():
        if new is UNSET:
            value.pop(key, None)
        else:
            value[key] = new
    return value


def problems_of(recorded, total=2):
    try:
        c.check_record_response(recorded, total)
    except c.RecordContractError as error:
        return error.problems
    return []


class Query:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class Lookup:
    """Simule client.table('proposals').select(...).in_('id', ids).execute() : lecture seule, sans reseau."""

    def __init__(self, client):
        self.client, self.ids = client, None

    def select(self, *_args):
        return self

    def in_(self, _column, values):
        self.ids = list(values)
        return self

    def execute(self):
        self.client.lookups += 1
        rows = []
        for proposal_id in self.ids:
            proposal = self.client.report['proposals'][0 if proposal_id in (A, RUN) else 1]
            rows.append({'id': proposal_id, 'ingest_run_id': self.client.lookup_run, 'kind': 'update_event', 'status': 'pending',
                         'source_url': proposal['source_url'], 'event_id': proposal['event_id']})
        return Query(rows)


class Client:
    """record renvoie la reponse donnee ; toute publication renvoie une reponse conforme au rapport recu."""

    def __init__(self, recorded):
        self.recorded, self.calls, self.report, self.lookups, self.lookup_run = recorded, [], None, 0, RUN

    def table(self, name):
        assert name == 'proposals'
        return Lookup(self)

    def rpc(self, name, params):
        self.calls.append(name)
        if name == 'record_update_event_report_v1':
            self.report = params['p_report']
            return Query(self.recorded)
        proposal = self.report['proposals'][0 if params['p_proposal_id'] in (A, RUN) else 1]
        return Query({'status': 'published', 'proposal_id': params['p_proposal_id'], 'event_id': proposal['event_id'],
                      'applied_updates': [{'field': 'event_date', 'from': proposal['expected_current']['event_date'],
                                           'to': proposal['updates'][0]['proposed_value']}],
                      'agenda_writes': True, 'journal_writes': True})


def run_with(recorded, publish=True):
    client = Client(recorded)
    _, result = r.run(client, discovery(), EXISTING, record=True, publish=publish, now=NOW)
    return client, result


NON_CANONICAL = ('', ' ', 'run-1', 'abc', RUN.upper(), RUN.replace('-', ''), '{' + RUN + '}', 'urn:uuid:' + RUN, RUN + '\n', ' ' + RUN,
                 RUN[:-1], RUN + '0', RUN.replace('1', 'g', 1), RUN.replace('1', '\u0661', 1))


class UuidTests(unittest.TestCase):
    def test_only_canonical_lowercase_uuids_are_accepted(self):
        for value in (RUN, A, '00000000-0000-0000-0000-000000000000'):
            self.assertTrue(c.is_uuid(value))
        for value in NON_CANONICAL + (None, 0, True, [], {}, b'x'):
            with self.subTest(value=repr(value)):
                self.assertFalse(c.is_uuid(value))

    def test_run_id_and_every_proposal_id_must_be_canonical(self):
        for value in (UNSET, None, 1) + NON_CANONICAL:
            with self.subTest(run_id=repr(value)):
                self.assertEqual(problems_of(variant(new_run([A, B]), run_id=value)), ['run_id_invalid'])
        for bad in NON_CANONICAL:
            with self.subTest(proposal_id=repr(bad)):
                self.assertEqual(problems_of(new_run([A, bad])), ['proposal_ids_invalid'])
                self.assertEqual(problems_of(replay([bad, B])), ['proposal_ids_invalid'])

    def test_duplicated_identifiers_are_refused(self):
        self.assertIn('proposal_ids_invalid', problems_of(variant(new_run([A, B]), proposal_ids=[A, A])))


class StrictFieldTests(unittest.TestCase):
    def test_a_response_must_be_an_object(self):
        for bad in (None, [], 'abc', 0, True, [new_run([A, B])]):
            self.assertEqual(problems_of(bad), ['response_not_an_object'])

    def test_already_recorded_must_be_a_strict_boolean(self):
        for value in (UNSET, None, 0, 1, 'false', [], {}):
            with self.subTest(value=repr(value)):
                self.assertIn('already_recorded_invalid', problems_of(variant(new_run([A, B]), already_recorded=value)))

    def test_counters_are_non_negative_integers_and_booleans_are_refused(self):
        for key in ('proposals_recorded', 'proposals_skipped'):
            for value in (UNSET, None, '1', 1.0, 1.5, -1, [], {}, True, False):
                with self.subTest(key=key, value=repr(value)):
                    self.assertIn(key + '_invalid', problems_of(variant(new_run([A, B]), **{key: value})))

    def test_agenda_writes_must_be_strictly_false(self):
        for value in (UNSET, None, True, 0, 1, 'false', [], {}):
            with self.subTest(value=repr(value)):
                self.assertIn('agenda_writes_not_false', problems_of(variant(new_run([A, B]), agenda_writes=value)))

    def test_proposal_ids_must_be_a_list(self):
        for value in (UNSET, None, 'abc', {A: 1}, (A, B), [1, 2], [None], [A, [B]]):
            with self.subTest(value=repr(value)):
                self.assertIn('proposal_ids_invalid', problems_of(variant(new_run([A, B]), proposal_ids=value)))

    def test_the_envelope_only_holds_the_keys_of_the_contract(self):
        for extra in ({'error': 'x'}, {'data': []}, {'status': 'ok'}):
            with self.subTest(extra=sorted(extra)):
                self.assertEqual(problems_of({**new_run([A, B]), **extra}), ['response_envelope_ambiguous'])

    def test_the_report_hash_is_required_on_first_insertion_and_must_be_a_sha256(self):
        self.assertEqual(problems_of(variant(new_run([A, B]), report_sha256=UNSET)), ['report_sha256_missing'])
        for value in (None, 5, '', 'F' * 64, 'f' * 63, 'g' * 64):
            self.assertEqual(problems_of(variant(new_run([A, B]), report_sha256=value)), ['report_sha256_invalid'])
        self.assertEqual(problems_of({**replay([A]), 'report_sha256': SHA}), [])

    def test_all_problems_are_reported_together(self):
        problems = problems_of({'proposal_ids': 'abc', 'agenda_writes': True})
        for expected in ('already_recorded_invalid', 'proposal_ids_invalid', 'proposals_recorded_invalid', 'proposals_skipped_invalid',
                         'agenda_writes_not_false', 'run_id_invalid'):
            self.assertIn(expected, problems)


class CoherenceTests(unittest.TestCase):
    def test_first_insertion_counters_must_match_ids_and_total(self):
        self.assertEqual(problems_of(variant(new_run([A, B]), proposals_recorded=1)), ['recorded_differs_from_ids', 'counters_differ_from_total'])
        self.assertEqual(problems_of(new_run([A])), ['counters_differ_from_total'])
        self.assertEqual(problems_of(new_run([A, B], skipped=1)), ['counters_differ_from_total'])
        self.assertEqual(problems_of(new_run([A], skipped=1)), [])
        self.assertEqual(problems_of(new_run([], skipped=2)), [])

    def test_replay_counters_must_be_zero_and_ids_bounded_by_the_total(self):
        for changes in ({'proposals_recorded': 1}, {'proposals_skipped': 1}):
            self.assertEqual(problems_of(variant(replay([A]), **changes)), ['replay_counters_not_zero'])
        self.assertEqual(problems_of(replay([A, B, C])), ['replay_ids_exceed_total'])
        for ids in ([], [A], [A, B]):
            self.assertEqual(problems_of(replay(ids)), [])


class InvalidResponseBlocksPublicationTests(unittest.TestCase):
    INVALID = (None, {}, [], [new_run([A, B]), new_run([A, B])], 'x', {'proposal_ids': 'abc'}, {'run_id': 'run-1', 'proposal_ids': ['id-0', 'id-1']},
               variant(new_run([A, B]), agenda_writes=True), variant(new_run([A, B]), already_recorded=UNSET),
               variant(new_run([A, B]), proposals_recorded=True), new_run([A]), replay([A, B, C]),
               variant(new_run([A, B]), run_id='run-1'), variant(new_run([A, B]), proposal_ids=[A, 'id-1']),
               variant(new_run([A, B]), proposal_ids=[A, B.replace('-', '')]), {**new_run([A, B]), 'error': 'x'})

    def test_no_lookup_and_no_publication_follow_an_invalid_response(self):
        for bad in self.INVALID:
            for publish in (True, False):
                with self.subTest(bad=repr(bad)[:70], publish=publish):
                    client = Client(bad)
                    with self.assertRaises(c.RecordContractError):
                        r.run(client, discovery(), EXISTING, record=True, publish=publish, now=NOW)
                    self.assertEqual((client.calls, client.lookups), (['record_update_event_report_v1'], 0))

    def test_the_cardinality_of_the_record_response_is_checked(self):
        for data, problem in (([], 'response_cardinality_invalid'), ([new_run([A, B]), new_run([A, B])], 'response_cardinality_invalid'),
                              (None, 'response_not_an_object'), ([None], 'response_not_an_object')):
            with self.subTest(data=repr(data)[:40]):
                with self.assertRaises(c.RecordContractError) as caught:
                    r.run(Client(data), discovery(), EXISTING, record=True, publish=True, now=NOW)
                self.assertEqual(caught.exception.problems, [problem])
                self.assertEqual(caught.exception.recorded, data)

    def test_the_dedicated_error_is_not_a_controlled_stop(self):
        for stopped_type in (ValueError, RuntimeError, OSError, r.StopRun):
            self.assertFalse(issubclass(c.RecordContractError, stopped_type))


class ValidResponseStillNeedsTheLookupTests(unittest.TestCase):
    def test_identifiers_from_another_run_never_reach_a_publication(self):
        client = Client(new_run([A, B]))
        client.lookup_run = OTHER_RUN
        with self.assertRaises(c.ProposalLookupError) as caught:
            r.run(client, discovery(), EXISTING, record=True, publish=True, now=NOW)
        self.assertEqual(caught.exception.problems, ['lookup_run_differs'])
        self.assertEqual((client.calls, client.lookups), (['record_update_event_report_v1'], 1))


class LegitimateResponsesTests(unittest.TestCase):
    def test_first_insertion_reads_back_then_publishes_each_recorded_proposal_once(self):
        client, result = run_with(new_run([A, B]))
        self.assertEqual(client.calls, ['record_update_event_report_v1', 'publish_update_event_v1', 'publish_update_event_v1'])
        self.assertEqual(client.lookups, 1)
        self.assertEqual(result['publication_summary']['published'], 2)
        self.assertEqual(c.exit_code_for(result), 0)

    def test_a_one_element_list_is_an_acceptable_envelope(self):
        client, result = run_with([new_run([A, B])])
        self.assertEqual(result['publication_summary']['published'], 2)

    def test_partial_skip_and_full_skip(self):
        client, result = run_with(new_run([A], skipped=1))
        self.assertEqual((client.calls.count('publish_update_event_v1'), client.lookups), (1, 1))
        client, result = run_with(new_run([], skipped=2))
        self.assertEqual((client.calls, client.lookups), (['record_update_event_report_v1'], 0))
        self.assertEqual((result['publication_summary']['examined'], c.exit_code_for(result)), (0, 0))

    def test_idempotent_replay_publishes_only_what_is_still_pending(self):
        for ids in ([], [A], [A, B]):
            with self.subTest(ids=ids):
                client, result = run_with(replay(ids))
                self.assertEqual(client.calls.count('publish_update_event_v1'), len(ids))
                self.assertEqual((result['publication_summary']['examined'], client.lookups), (len(ids), 1 if ids else 0))

    def test_the_valid_shapes_pass_validation(self):
        self.assertEqual(c.check_record_response(new_run([A, B]), 2), [A, B])
        self.assertEqual(c.check_record_response(replay([A]), 2), [A])


if __name__ == '__main__':
    unittest.main()

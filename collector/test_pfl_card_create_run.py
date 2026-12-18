import unittest

import pfl_card_create_run as r
from pfl_create_event_run import StopRun

RUN = 'abcdef01-2345-4789-abcd-ef0123456789'


def uid(index):
    return '00000000-0000-4000-8000-%012d' % index


def fight(a, b, position):
    return {'fighter_a': a, 'fighter_b': b, 'fighter_a_url': 'https://pflmma.com/fighter/' + a.lower(),
            'fighter_b_url': 'https://pflmma.com/fighter/' + b.lower(), 'weight_class': '', 'record_a': '1-0-0', 'nc_a': None,
            'record_b': '2-1-0', 'nc_b': None, 'position': position, 'card_position': 1}


def entry(event_id, status='card_candidate'):
    sections = [{'kind': 'main', 'position': 1, 'name': 'Carte principale', 'start_at': '2026-12-12T18:00:00+00:00',
                 'fights': [fight('Alpha', 'Bravo', 0), fight('Charlie', 'Delta', 1)]}]
    return {'event_id': event_id, 'event_date': '2026-12-12', 'source_url': 'https://pflmma.com/event/' + event_id,
            'status': status, 'reason': '', 'warnings': [], 'headings': [], 'row_count': 2,
            'sections_summary': [], 'sections': sections if status == 'card_candidate' else []}


def make_report(candidates=1, blocked=1, no_candidate=0):
    events = [entry('pfl-lyon-%d' % i) for i in range(candidates)]
    events += [entry('pfl-blocked-%d' % i, 'blocked') for i in range(blocked)]
    events += [entry('pfl-none-%d' % i, 'no_candidate') for i in range(no_candidate)]
    return {'mode': 'pfl_card_create_report', 'org': 'PFL', 'as_of': '2026-12-05', 'generated_at': '2026-12-05T06:00:00+00:00',
            'database_writes': False, 'automatic_publication': False, 'events': events,
            'summary': {'events_without_card': len(events), 'card_candidate': candidates, 'blocked': blocked,
                        'no_candidate': no_candidate}}


class Result:
    def __init__(self, data):
        self.data = data

    def execute(self):
        return self


class Boom:
    def __init__(self, error):
        self.error = error

    def execute(self):
        raise self.error


class FakeClient:
    """Simulation Python des reponses conformes au contrat (aucun reseau, aucun PostgreSQL) : ids UUID, relecture de proposals."""

    def __init__(self, outcome=None, exec_error=None):
        self.calls, self.outcome, self.exec_error, self.rows, self.entries = [], outcome, exec_error or {}, {}, {}

    def table(self, _name):
        return self

    def select(self, *_args):
        return self

    def in_(self, _column, values):
        self.wanted = list(values)
        return self

    def execute(self):
        return Result([dict(self.rows[i]) for i in self.wanted if i in self.rows])

    def rpc(self, name, params):
        self.calls.append((name, params))
        if name == 'record_card_create_report_v1':
            candidates = [e for e in params['p_report']['events'] if e['status'] == 'card_candidate']
            ids = [uid(i + 1) for i in range(len(candidates))]
            for proposal_id, item in zip(ids, candidates):
                self.entries[proposal_id] = item
                self.rows[proposal_id] = {'id': proposal_id, 'ingest_run_id': RUN, 'kind': 'card_update', 'status': 'pending',
                                          'source_url': item['source_url'], 'event_id': item['event_id']}
            return Result({'run_id': RUN, 'already_recorded': False, 'proposals_recorded': len(ids), 'proposals_skipped': 0,
                           'proposal_ids': ids, 'report_sha256': 'a' * 64, 'agenda_writes': False})
        proposal_id = params['p_proposal_id']
        if proposal_id in self.exec_error:
            return Boom(self.exec_error[proposal_id])
        item = self.entries[proposal_id]
        names = sorted({f[k] for s in item['sections'] for f in s['fights'] for k in ('fighter_a', 'fighter_b')})
        default = {'status': 'published', 'proposal_id': proposal_id, 'event_id': item['event_id'], 'cards': len(item['sections']),
                   'fights': sum(len(s['fights']) for s in item['sections']), 'fighters_created': names,
                   'fighters_updated': [], 'fighters_kept': [], 'agenda_writes': True, 'journal_writes': True}
        return Result(self.outcome(default) if callable(self.outcome) else (self.outcome or default))


REPORT = make_report(candidates=1, blocked=1)


class CardRunTests(unittest.TestCase):
    def test_nothing_is_written_without_the_record_flag(self):
        client = FakeClient()
        result = r.run(client, REPORT, record=False, publish=True)
        self.assertEqual(client.calls, [])
        self.assertFalse(result['publish'])

    def test_record_without_publish_calls_only_the_record_function(self):
        client = FakeClient()
        result = r.run(client, REPORT, record=True, publish=False)
        self.assertEqual([c[0] for c in client.calls], ['record_card_create_report_v1'])
        self.assertEqual(result['published'], [])

    def test_publish_runs_each_recorded_proposal(self):
        client = FakeClient()
        result = r.run(client, make_report(candidates=2, blocked=1), record=True, publish=True)
        self.assertEqual([c[0] for c in client.calls], ['record_card_create_report_v1'] + ['publish_card_create_v1'] * 2)
        self.assertEqual([p['proposal_id'] for p in result['published']], [uid(1), uid(2)])
        self.assertEqual([p['classification'] for p in result['published']], ['published', 'published'])

    def test_no_candidate_means_no_call(self):
        client = FakeClient()
        r.run(client, make_report(candidates=0, blocked=1), record=True, publish=True)
        self.assertEqual(client.calls, [])

    def test_invalid_report_stops_the_run(self):
        for bad in ({'status': 'stopped'}, None, [], {'mode': 'pfl_card_create_report'}, {'mode': 'pfl_card_create_report', 'summary': []}):
            with self.assertRaises(StopRun):
                r.run(FakeClient(), bad, record=True, publish=True)

    def test_summary_lines_without_any_write(self):
        lines = r.summary_lines(r.run(None, REPORT, record=False, publish=False))
        self.assertEqual(lines[0], 'drapeaux : enregistrement=non publication=non')
        self.assertIn('rapport : cartes_candidates=1 bloquees=1 sans_candidat=0', lines)
        self.assertIn('enregistrement : aucun appel', lines)

    def test_summary_lines_describe_each_publication_and_kept_fighters(self):
        def outcome(default):
            return {**default, 'cards': 1, 'fights': 2, 'fighters_created': ['Alpha', 'Bravo'], 'fighters_updated': ['Charlie'],
                    'fighters_kept': [{'name': 'Delta', 'reason': 'fiche_manuelle_ou_autre_source', 'record_page': '1-0-0',
                                       'record_base': '2-0-0'}]}
        result = r.run(FakeClient(outcome), REPORT, record=True, publish=True)
        text = '\n'.join(r.summary_lines(result))
        self.assertIn('enregistrement : propositions=1 ignorees=0 deja_enregistre=False', text)
        self.assertIn('publication %s : published cartes=1 combats=2 fiches_creees=2 fiches_mises_a_jour=1 fiches_conservees=1' % uid(1), text)
        self.assertIn('  conservee Delta : fiche_manuelle_ou_autre_source', text)

    def test_summary_lines_name_the_state_of_a_publication_that_was_not_attempted(self):
        result = r.run(FakeClient(exec_error={uid(1): RuntimeError('x')}), make_report(candidates=2), record=True, publish=True)
        text = '\n'.join(r.summary_lines(result))
        self.assertIn('publication %s : error' % uid(1), text)
        self.assertIn('publication %s : not_attempted' % uid(2), text)


if __name__ == '__main__':
    unittest.main()

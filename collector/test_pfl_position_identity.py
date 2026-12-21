"""Identité des combattants dans le plan de positions : l'identité conservatrice autorise, la ressemblance bloque."""
from __future__ import annotations

import unittest
from unittest.mock import patch

import pfl_reconciliation as reconciliation
from pfl_position_publisher import run
from pfl_identity import ascii_key, names_linked

from pfl_identity import fights_possibly_same, names_possibly_same
from pfl_reconciliation import build_position_reconciliation

EVENT_ID = "pfl-test"
VALID_SECTIONS = {"complete": True, "allocation": "complete"}
VALID_SOURCE = {"can_reconcile": True}
CARDS = [{"event_id": EVENT_ID, "position": 0, "name": "Main Card", "is_active": True}]


def stored(a, b, card=0, position=0):
    return {"event_id": EVENT_ID, "fighter_a": a, "fighter_b": b, "card_position": card, "position": position}


def seen(a, b, card=0, position=0):
    return {"fighter_a": a, "fighter_b": b, "card_position": card, "position": position, "allocation": "main_card"}


def plan(existing, observed):
    return build_position_reconciliation(existing, observed, VALID_SECTIONS, VALID_SOURCE, EVENT_ID, CARDS)


def assert_blocked_for_review(result):
    assert result["status"] == "blocked"
    assert result["reason"] == "fight_identity_ambiguous"
    assert result["write_plan_valid"] is False
    assert result["identity_review_required"] is True
    assert result["identity_review"]
    assert result["position_updates"] == [] and result["new_fights"] == [] and result["desired_fights"] == []


class PositionIdentityTests(unittest.TestCase):
    def test_accent_difference_is_not_a_certain_identity(self):
        result = plan([stored("Jose Silva", "Zed Ray")], [seen("José Silva", "Zed Ray")])
        assert_blocked_for_review(result)
        item = result["identity_review"][0]
        assert item["scope"] == "observed_vs_existing"
        assert item["observed"] == {"fighter_a": "José Silva", "fighter_b": "Zed Ray"}
        assert item["existing"] == {"fighter_a": "Jose Silva", "fighter_b": "Zed Ray"}


    def test_accent_difference_is_detected_whichever_side_carries_the_accent(self):
        assert_blocked_for_review(plan([stored("José Silva", "Zed Ray")], [seen("Jose Silva", "Zed Ray")]))
        assert_blocked_for_review(plan([stored("Zed Ray", "Jose Silva")], [seen("José Silva", "Zed Ray")]))


    def test_similar_names_block_without_authorising_an_update(self):
        for existing_name, observed_name in (
            ("Muller", "Müller"),
            ("Mueller", "Müller"),
            ("Strasse", "Straße"),
            ("Aeneas", "Æneas"),
            ("Neas", "Æneas"),
            ("Lukasz", "Łukasz"),
            ("Odegaard", "Ødegaard"),
            ("Al Kurdi", "Alkurdi"),
            ("O Brien", "O'Brien"),
            ("OBrien", "O'Brien"),
            ("José", "JOSÉ"),
        ):
            with self.subTest(existing_name=existing_name, observed_name=observed_name):
                assert_blocked_for_review(plan([stored(existing_name, "Zed Ray")], [seen(observed_name, "Zed Ray")]))


    def test_unicode_composition_variants_are_the_same_identity(self):
        existing = [stored("Jose\u0301 Silva", "Zed Ray", position=0)]
        result = plan(existing, [seen("Jos\u00e9 Silva", "Zed Ray", position=1)])
        assert result["status"] == "ready" and result["write_plan_valid"] is True
        assert "identity_review" not in result
        assert result["position_updates"] and not result["new_fights"]


    def test_case_spacing_and_typographic_apostrophes_are_the_same_identity(self):
        from pfl_identity import classify_name_pair, conservative_pair
        existing = [stored("Conor O'Brien", "Zed  Ray", position=0)]
        observed = [seen("conor o\u2019brien", "ZED RAY", position=1)]
        # L'identité conservatrice reste certaine...
        assert classify_name_pair("Conor O'Brien", "conor o\u2019brien") == "identical"
        assert conservative_pair("Conor O'Brien", "Zed  Ray") == conservative_pair("conor o\u2019brien", "ZED RAY")
        # ...mais la clé SQL (ASCII) sépare « o brien » de « obrien » : le plan ne doit pas être publiable.
        result = plan(existing, observed)
        assert result["status"] == "blocked" and result["reason"] == "publication_key_unavailable"
        assert result["write_plan_valid"] is False
        assert result["position_updates"] == [] and result["new_fights"] == [] and result["desired_fights"] == []

    def test_case_and_spacing_with_one_apostrophe_spelling_stay_publishable(self):
        existing = [stored("Conor O'Brien", "Zed  Ray", position=0)]
        result = plan(existing, [seen("conor o'brien", "ZED RAY", position=1)])
        assert result["status"] == "ready" and result["write_plan_valid"] is True
        assert len(result["position_updates"]) == 1 and result["new_fights"] == []


    def test_fighter_order_does_not_change_the_identity(self):
        result = plan([stored("Jon Jones", "Zed Ray")], [seen("Zed Ray", "Jon Jones")])
        assert result["status"] == "no_changes" and result["write_plan_valid"] is True


    def test_distinct_names_are_not_flagged_and_new_fights_remain_possible(self):
        result = plan([stored("Jon Jones", "Zed Ray")], [seen("Jon Jones", "Zed Ray"), seen("Jon Smith", "Ana Lee", position=1)])
        assert result["status"] == "ready" and "identity_review" not in result
        assert len(result["new_fights"]) == 1 and result["position_updates"] == []


    def test_non_latin_names_use_the_conservative_identity_only(self):
        exact = plan([stored("Νίκος", "Zed Ray")], [seen("Νίκος", "Zed Ray")])
        assert exact["status"] == "no_changes"
        different = plan([stored("Νίκος", "Zed Ray")], [seen("Γιώργος", "Zed Ray")])
        assert different["reason"] == "existing_fights_missing_from_complete_source"
        assert "identity_review" not in different


    def test_lookalike_fights_inside_the_source_are_ambiguous(self):
        result = plan([], [seen("Jose Silva", "Zed Ray", position=0), seen("José Silva", "Zed Ray", position=1)])
        assert_blocked_for_review(result)
        assert result["identity_review"][0]["scope"] == "observed_pair"


    def test_lookalike_fights_already_stored_are_ambiguous(self):
        result = plan([stored("Jose Silva", "Zed Ray", position=0), stored("José Silva", "Zed Ray", position=1)],
                      [seen("Jose Silva", "Zed Ray", position=0), seen("José Silva", "Zed Ray", position=1)])
        assert_blocked_for_review(result)
        assert result["identity_review"][0]["scope"] in ("observed_pair", "existing_pair")


    def test_existing_protections_are_preserved(self):
        missing = plan([stored("Jon Jones", "Zed Ray"), stored("Ana Lee", "Bob Roy", position=1)], [seen("Jon Jones", "Zed Ray")])
        assert missing["reason"] == "existing_fights_missing_from_complete_source" and missing["write_plan_valid"] is False
        duplicate_stored = plan([stored("Jon Jones", "Zed Ray", position=0), stored("zed ray", "jon jones", position=1)],
                                [seen("Jon Jones", "Zed Ray")])
        assert duplicate_stored["reason"] == "duplicate_existing_fight_identity"
        duplicate_seen = plan([], [seen("Jon Jones", "Zed Ray", position=0), seen("zed ray", "jon jones", position=1)])
        assert duplicate_seen["reason"] == "duplicate_observed_fight_identity"
        same_slot = plan([], [seen("Jon Jones", "Zed Ray", position=0), seen("Ana Lee", "Bob Roy", position=0)])
        assert same_slot["reason"] == "duplicate_target_position"
        incomplete = plan([stored("Jon Jones", "")], [seen("Jon Jones", "Zed Ray")])
        assert incomplete["reason"] == "fight_identity_invalid"


    def test_position_collisions_are_still_planned_atomically_for_exact_identities(self):
        existing = [stored("Ana Lee", "Bob Roy", position=0), stored("Jon Jones", "Zed Ray", position=1)]
        observed = [seen("Jon Jones", "Zed Ray", position=0), seen("Ana Lee", "Bob Roy", position=1)]
        result = plan(existing, observed)
        assert result["status"] == "ready" and result["write_plan_valid"] is True
        assert len(result["position_updates"]) == 2 and len(result["occupied_target_collisions"]) == 2


    def test_source_validation_failure_is_still_reported_first(self):
        result = build_position_reconciliation([stored("Jose Silva", "Zed Ray")], [seen("José Silva", "Zed Ray")],
                                               VALID_SECTIONS, {"can_reconcile": False}, EVENT_ID, CARDS)
        assert result["reason"] == "source_validation_failed"


    def test_detection_helpers_never_claim_identity_for_distinct_people(self):
        assert names_possibly_same("José Silva", "Jose Silva")
        assert not names_possibly_same("Jon Jones", "Jon Smith")
        assert not names_possibly_same(None, "Jon Jones")
        assert not names_possibly_same("", "")
        assert fights_possibly_same({"fighter_a": "A Lee", "fighter_b": "B Roy"}, {"fighter_a": "B Roy", "fighter_b": "A Lee"})
        assert not fights_possibly_same({"fighter_a": "A Lee", "fighter_b": "B Roy"}, {"fighter_a": "A Lee", "fighter_b": "C Roy"})

    def test_ascii_only_collision(self):
        self.assertFalse(names_linked('Ødegaard', 'Degaard'))
        self.assertEqual(ascii_key('Ødegaard'), ascii_key('Degaard'))
        assert_blocked_for_review(plan([stored('Ødegaard', 'Zed Ray')], [seen('Zed Ray', 'Degaard')]))

    def test_exact_match_does_not_hide_another_candidate(self):
        existing = [stored('José Silva', 'Zed Ray'), stored('Jose Silva', 'Zed Ray', position=1)]
        result = plan(existing, [seen('José Silva', 'Zed Ray')])
        assert_blocked_for_review(result)
        self.assertTrue(any(item['scope'] == 'observed_vs_existing' for item in result['identity_review']))

    def test_permissive_proposals_cannot_publish_ambiguous_positions(self):
        from unittest.mock import Mock

        event = {'id': EVENT_ID, 'official': True, 'url': 'https://pflmma.com/event/pfl-test'}
        existing = [stored('José Silva', 'Zed Ray')]
        observed = [seen('Jose Silva', 'Zed Ray'), seen('Ana Lee', 'Bob Roy', position=1)]
        discovery = {'date': '2026-12-19', 'evidence': {'status': 'verified'}}
        with (patch.object(reconciliation, 'extract_structured_fights', return_value=observed),
              patch.object(reconciliation, 'allocate_observed_sections', return_value=VALID_SECTIONS),
              patch.object(reconciliation, 'assess_source', return_value=VALID_SOURCE)):
            entry = reconciliation.reconcile_event(event, existing, '', discovery, cards=CARDS)
        self.assertEqual(sorted(p['kind'] for p in entry['proposals']), ['add_fight', 'review_discrepancy'])
        added = next(p for p in entry['proposals'] if p['kind'] == 'add_fight')
        reviewed = next(p for p in entry['proposals'] if p['kind'] == 'review_discrepancy')
        self.assertEqual((added['payload']['fighter_a'], added['payload']['fighter_b']), ('Ana Lee', 'Bob Roy'))
        self.assertEqual(reviewed['payload']['identity_status'], 'unresolved')
        self.assertTrue(all(p['auto_publishable'] is False for p in entry['proposals']))
        assert_blocked_for_review(entry['position_reconciliation'])
        client = Mock(spec=['rpc'])
        result = run(client, {'mode': 'pfl_reconciliation_report',
                              'saved': {'ingest_run_id': 'test-run'}, 'reports': [entry]}, publish=True)
        self.assertEqual((result['outcome'], result['exit_code']), ('publication_blocked', 2))
        self.assertFalse(result['database_writes'])
        client.rpc.assert_not_called()

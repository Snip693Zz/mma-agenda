"""Vecteurs de référence pour la normalisation des noms de combattants."""

from update_reconciliation import normalize_name


def test_normalize_name_matches_ascii_nfkd_contract():
    vectors = {
        "Élodie Yañez": "elodie yanez",
        "Straße": "strae",
        "Æneas O’Flannagan": "neas oflannagan",
        "Łukasz Brzeski": "ukasz brzeski",
        "ﬀernandez": "ffernandez",
        "Ødegaard": "degaard",
        "Νίκος": "",
    }
    for raw, expected in vectors.items():
        assert normalize_name(raw) == expected, raw

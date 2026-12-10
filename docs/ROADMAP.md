# Feuille de route

État au 10 décembre 2026. Sauf mention, vérifié par lecture du dépôt et de Supabase.

## Opérationnel

- Site statique avec calendrier, liste (à venir, historique), fiches d'événements et de combats.
- Lecture Supabase par le site avec repli sur `mma-data.json` puis sur les données intégrées.
- Statut de chargement visible (« Données synchronisées » ou « Affichage des données de secours »).
- Collecte et journalisation UFC quotidiennes ; publication UFC avec quatre politiques activées.
- Découverte PFL par navigateur, garde-fous, rapprochement quotidien et rapport PFL affiché sur le site.
- Export quotidien de Supabase vers `mma-data.json`.
- Tests Playwright (`verify.yml`) et tests Python du collecteur.
- Cartes PFL : enregistrement et publication activés (variables déclarées par le propriétaire, non vérifiables) ; MENA 12, Kigali et Lyon ont leurs cartes.

## En attente ou à clarifier

- `pfl_card_refresh_policy` est désactivée dans Supabase : le rafraîchissement de cartes PFL (`publish_pfl_card_refresh_v1`) n'est pas actif.
- Propositions `pending` : add_fight 36, card_update 52, create_event 4, review_discrepancy 21, watch_only 75. Leur traitement attendu n'est pas documenté.
- Proposition UFC `0712d0e5-cc43-4a15-be31-d1695aa6f29e` refusée avec `Soiree non admissible` (P0001) : cause non analysée.
- Variables GitHub Actions `PFL_*` autres que `PFL_CARD_*` : valeurs non vérifiées.
- Adresse publique et réglage GitHub Pages : non vérifiés.

## À développer

- Versionner dans `supabase/migrations/` les 23 migrations appliquées mais absentes du dépôt.
- Automatiser ARES et Hexagone (aucun workflow dédié trouvé ; 3 événements présents en base).
- Palmarès : `fighter_records.py` ne cible que le PFL et se lance manuellement.
- Nettoyer ou regrouper les workflows de diagnostic liés à des branches `fix/...`.
- Rendre les tests indépendants de l'horloge réelle (les tests suivent le mois en cours).

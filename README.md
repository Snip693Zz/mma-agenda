# MMA Agenda

Agenda MMA personnel : calendrier, liste, fiches d'événements et de combats pour UFC, PFL, ARES et Hexagone. Le site est statique ; les données viennent de Supabase et sont alimentées par des automatisations GitHub Actions.

État de la documentation : vérifié le 10 décembre 2026 (lecture du dépôt `main` et du projet Supabase). Chaque affirmation non vérifiable est marquée « non vérifié ».

## Documentation

- [Architecture](docs/ARCHITECTURE.md) : composants, flux de données, interface.
- [Supabase](docs/SUPABASE.md) : tables, relations, fonctions SQL, politiques, migrations.
- [Automatisations](docs/AUTOMATION.md) : collecte, publication, synchronisation, 28 workflows.
- [Feuille de route](docs/ROADMAP.md) : opérationnel, en attente, à développer.

## État réel

- Interface : `index.html`, `app.js`, `month-nav.js`, `list-tabs.js`, `supabase-sync.js`, données de secours `mma-data.json`.
- Données Supabase vérifiées le 10 décembre 2026 : 12 tables, 18 événements (UFC 11, PFL 4, ARES 2, Hexagone 1), 32 cartes (28 actives), 172 combats, 89 fiches combattants, 318 propositions.
- Collecte automatique : UFC et PFL. Aucun workflow dédié à ARES ni Hexagone.
- Tests navigateur Playwright et tests Python du collecteur exécutés par GitHub Actions.
- Adresse publique du site et réglage GitHub Pages : non vérifiés.

## Critères de validation conservés

1. Le calendrier affiche les événements du mois en cours et permet de naviguer entre les mois.
2. Le bouton Liste, les filtres et les fiches fonctionnent sur smartphone via HTTPS.
3. Les compteurs sont calculés depuis les données exécutées, pas considérés comme une preuve à partir du HTML statique.
4. Un JSON absent ou invalide ne supprime pas les données intégrées.
5. Aucun secret ni mot de passe n'est enregistré dans ce dépôt public.

## Règles à respecter

- Aucun palmarès ne doit être inventé pour compléter la table `fighters`.
- Les noms de combattants sont conservés même sans fiche.
- Les clés secrètes (`SUPABASE_SERVICE_ROLE_KEY`) restent dans les secrets GitHub ; le site n'utilise qu'une clé publique en lecture.
- Les cartes existantes ne sont ni remplacées ni désactivées par l'automatisation PFL.

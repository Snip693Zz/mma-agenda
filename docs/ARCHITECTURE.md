# Architecture

Constats fondés sur le dépôt et le relevé Supabase du 10 décembre 2026, pas sur un test du déploiement public.

| Composant | Rôle |
|---|---|
| `index.html`, `app.js`, `month-nav.js`, `list-tabs.js` | Interface statique, calendrier, navigation et listes |
| `supabase-sync.js` | Lecture REST et reconstruction des données de l’agenda |
| `mma-data.json` | Export de secours versionné |
| `collector/` | Collecte, comparaison, journalisation, publication et tests Python/Node |
| `.github/workflows/` | [Automatisations, diagnostics et tests](AUTOMATION.md) |
| `supabase/migrations/` | [Sous-ensemble versionné des migrations](SUPABASE.md) |
| `maintenance/`, `tests/` | Scripts ponctuels et tests, notamment Playwright |

## Flux de données

Les collecteurs lisent les sources UFC et PFL et les rapprochent des données en base. Les traitements d’écriture peuvent journaliser des propositions, puis publier celles que les contrôles jugent admissibles. L’interface lit les tables de l’agenda ; elle n’exécute pas la chaîne de publication.

Le navigateur commence avec les données intégrées à `app.js` et applique `mma-data.json` si le fichier est valide. `supabase-sync.js` attend le chargement du secours, puis lit `events`, `event_cards`, `fights` et `fighters` par pages de 500 lignes avec un délai de 12 secondes pour les lectures. Il vérifie notamment les doublons, les liens, les volumes et les relations entre lignes. En cas d’échec, l’interface conserve le secours. Le statut distingue « Données synchronisées » et « Affichage des données de secours ».

Les cartes inactives et leurs combats sont ignorés par la synchronisation navigateur. Les compteurs de l’interface dépendent des données chargées et ne sont pas un inventaire SQL. Les valeurs 8 événements, 61 combats et 59 fiches sont les attentes du test pour le secours intégré, pas un relevé de `mma-data.json` ni de la base. Le navigateur n’interroge plus le rapport de réconciliation PFL et n’affiche plus cette section. La fonction RPC `pfl_reconciliation_reports_v1` reste distincte de l’interface ; ce retrait ne modifie ni son existence ni ses permissions.

## Export et déploiement

`fallback-refresh.yml` exporte la base vers `mma-data.json` selon les déclencheurs décrits dans [Automatisations](AUTOMATION.md). Il ne pousse sur `main` que si le fichier change. Un déclencheur configuré ne prouve ni l’exécution ni le redéploiement du site. L’URL publique et la configuration GitHub Pages restent non vérifiées.

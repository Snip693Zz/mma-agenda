# Automatisations

Vérifié le 10 décembre 2026 par lecture du code des 28 workflows de `.github/workflows/` sur `main`.

## Chaîne de collecte et de publication

1. Collecte : lecture des pages officielles (UFC : `collector/ufc_*.py`, `daily_refresh_readonly.py` ; PFL : navigateur Playwright via `pfl_browser_discovery.cjs` puis `pfl_daily_discovery.py`).
2. Comparaison : création de propositions (`proposals`) avec preuve et type (création, ajout de combat, mise à jour, carte, écart à revoir, à surveiller).
3. Journalisation : `journal_ufc_report.py` et les fonctions `record_*` écrivent dans `ingest_runs` et `proposals`.
4. Contrôle : `publisher_control.py`, `pfl_publication_guardrails.py`, politiques SQL activées ou non.
5. Publication : `publisher_run.py` (UFC) et `pfl_publisher.py` (PFL) appellent les fonctions `publish_*`, qui écrivent dans les tables publiques et dans `publication_log`.
6. Synchronisation : `fallback_sync.py`, `pfl_fallback_sync.py` et `fallback-refresh.yml` régénèrent `mma-data.json`.
7. Affichage : le site relit Supabase (voir docs/ARCHITECTURE.md).

## Planification (UTC)

| Heure | Workflow |
|---|---|
| 04:30 | `fallback-refresh.yml` (aussi après chaque `daily-refresh` réussi) |
| 05:00 | `pfl-reconciliation.yml`, `ufc-reconciliation.yml` |
| 05:30 | `daily-refresh.yml`, `pfl-news-refresh-simulation.yml` |

Paris : UTC+1 en hiver, UTC+2 en été.

## `daily-refresh.yml` (workflow principal)

Tâche `tests` (non bloquante) puis tâche `refresh` : collecte UFC, journal, contrôle du publieur, publication, synchronisation du secours, puis étapes PFL. Les étapes PFL sont `continue-on-error`, et une étape finale signale en erreur toute étape PFL en échec.

Étapes PFL pilotées par des variables GitHub Actions (`vars`) : `PFL_CREATE_RECORD` / `PFL_CREATE_PUBLISH` (création d'événements), `PFL_UPDATE_RECORD` / `PFL_UPDATE_PUBLISH` (mise à jour), `PFL_CARD_RECORD` / `PFL_CARD_PUBLISH` (cartes), `PFL_APPLY` (journal de rapprochement), `PFL_PUBLISH`, `PFL_FALLBACK`. Sans `true`, l'étape tourne en lecture seule. Les valeurs ne sont pas lisibles par le dépôt : seules `PFL_CARD_RECORD=true` et `PFL_CARD_PUBLISH=true` sont déclarées par le propriétaire, les autres sont non vérifiées. Secrets utilisés : `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` (existence non vérifiée).

Dernier run connu (#169, lancé manuellement, succès) : aucune carte PFL candidate ; une proposition UFC `0712d0e5-cc43-4a15-be31-d1695aa6f29e` non publiée avec l'erreur `Soiree non admissible` (code P0001), cause non analysée.

## Les 28 workflows

Écrit = peut écrire dans Supabase ou dans le dépôt.

| Fichier | Déclencheur | Rôle | Écrit |
|---|---|---|---|
| `daily-refresh.yml` | cron 05:30, manuel, push main sur `collector/**` | Chaîne quotidienne UFC + PFL | Oui (Supabase) |
| `daily-refresh-write.yml` | manuel | Chaîne UFC à écriture contrôlée | Oui (Supabase) |
| `fallback-refresh.yml` | cron 04:30, manuel, après daily-refresh | Exporte Supabase vers `mma-data.json` et commite sur main | Oui (dépôt) |
| `pfl-reconciliation.yml` | cron 05:00, manuel | Rapport PFL quotidien avec `--apply` + garde anti-régression | Oui (journal) |
| `ufc-reconciliation.yml` | cron 05:00, manuel | Rapprochement des cartes UFC, lecture seule | Non |
| `pfl-news-refresh-simulation.yml` | cron 05:30, manuel, PR | Simule les communiqués PFL, échoue si bloqués ou non reconnus | Non |
| `verify.yml` | push (fichiers du site, tests), PR main, manuel | Syntaxe JS et tests Playwright | Non |
| `collector-tests.yml` | manuel, push main ou fix/pfl-source-validation sur `collector/**` | Tests Python du collecteur | Non |
| `discovery-dry-run.yml` | manuel, push sur `collector/**` | Tests et découverte `v2.py` sans écriture | Non |
| `ufc-cards.yml` | manuel, push main | Extraction des cartes UFC, rapport | Non |
| `ufc-proposals.yml` | manuel, push main | Propositions UFC sans publication | Non |
| `ufc-details-probe.yml` | manuel, push main | Capture et extraction des détails UFC ; copie validée sur la branche `diagnostics/ufc-details` | Oui (branche diagnostics) |
| `publication-preview.yml` | manuel, push main | Simulation des ajouts UFC | Non |
| `fighter-records.yml` | manuel (limit, apply) | Palmarès PFL ; `apply=true` crée des propositions | Option |
| `pfl-card-report.yml` | manuel | Découverte, rapport de cartes, enregistrement et publication selon `PFL_CARD_*` | Oui (si variables) |
| `pfl-create-test.yml` | manuel | Simulation de création d'événements PFL | Non |
| `pfl-discovery.yml` | manuel | Découverte PFL par navigateur | Non |
| `pfl-discovery-loop.yml` | manuel | Découverte PFL lecture seule avec contrôles d'intégrité | Non |
| `pfl-event-capture.yml` | manuel | Capture d'une fiche PFL | Non |
| `pfl-browser-probe.yml` | manuel, push fix/pfl-source-validation | Diagnostic navigateur d'une fiche PFL | Non |
| `pfl-pipeline-diagnostic.yml` | manuel | Diagnostic identité et structure (Lyon, Dubaï) | Non |
| `pfl-safety-tests.yml` | push fix/pfl-safe-extraction, PR main | Tests PFL sans secrets | Non |
| `pfl-selector-regressions.yml` | push fix/pfl-order-scoped-selectors, PR main | Régressions de sélecteurs PFL | Non |
| `pfl-capture-review.yml` | push fix/pfl-source-validation | Revue de captures PFL | Non |
| `pfl-identity-evidence.yml` | push fix/pfl-source-validation | Preuves d'identité PFL | Non |
| `pfl-section-candidates.yml` | push fix/pfl-source-validation | Sections candidates (early, principale) | Non |
| `pfl-section-probe.yml` | push fix/pfl-source-validation | Repères de sections PFL | Non |
| `pfl-source-capture.yml` | push fix/pfl-source-validation | Capture de trois pages PFL officielles | Non |

Plusieurs workflows PFL de diagnostic ne se déclenchent que sur des branches `fix/...` : l'existence actuelle de ces branches n'a pas été vérifiée.

## Garde-fous documentés dans le code

- Les rapports portent `automatic_publication: false` et `database_writes: false` pour les diagnostics.
- Les captures PFL n'autorisent qu'une liste d'hôtes et des requêtes contrôlées.
- L'automatisation PFL ne remplace ni ne désactive les cartes existantes (règle du propriétaire).
- Les cartes à heure probable sont publiables avec leur marqueur.

## Modules du collecteur (`collector/`)

- UFC : `ufc_cards.py`, `ufc_cards_review.py`, `ufc_proposals.py`, `ufc_event_details.py`, `ufc_details_probe.py`, `ufc_daily_reconciliation.py`, `ufc_reconciliation_run.py`, `ufc_reallocation_plan.py`, `update_event_proposals.py`, `update_reconciliation.py`.
- PFL : `pfl_browser_discovery.cjs`, `pfl_daily_discovery.py`, `pfl_card_structure.py`, `pfl_card_sections.py`, `pfl_card_create_report.py`, `pfl_card_create_run.py`, `pfl_card_refresh.py`, `pfl_create_event_run.py`, `pfl_update_event_run.py`, `pfl_reconciliation.py`, `pfl_publisher.py`, `pfl_publication_guardrails.py`, `pfl_news_refresh.py`, `pfl_press_release.py`, `pfl_event_identity.py`, `pfl_regression_guard.py`.
- Communs : `daily_refresh.py`, `daily_refresh_readonly.py`, `journal_ufc_report.py`, `publisher_control.py`, `publisher_run.py`, `publication_preview.py`, `create_event_proposals.py`, `fallback_sync.py`, `export_fallback.py`, `fighter_records.py`, `source_validation.py`, `v2.py`, `discover.py`.

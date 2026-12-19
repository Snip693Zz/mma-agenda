# Automatisations

Inventaire des 28 fichiers YAML sur `main` au 10 décembre 2026. Les déclencheurs sont ceux du code, pas une preuve d’exécution. Les heures de cron sont en UTC (Paris : UTC+1 en hiver, UTC+2 en été).

## Chaîne principale

`daily-refresh.yml` déclare deux jobs indépendants, `tests` et `refresh`, sans dépendance `needs`. Le premier exécute les tests du collecteur et est non bloquant. Dans `refresh`, `daily_refresh_readonly.py` collecte et compare, `journal_ufc_report.py` journalise, puis `publisher_control.py` et `publisher_run.py` contrôlent et publient les propositions éligibles. `fallback_sync.py` intervient si le rapport de publication est présent.

Le volet PFL enchaîne découverte Chromium (`pfl_browser_discovery.cjs`), rapprochement des métadonnées (`pfl_daily_discovery.py`), garde-fous, création et mise à jour d’événements, rapport et création de cartes, réconciliation, publication et synchronisation de secours. Les étapes PFL sont tolérantes aux erreurs pour laisser la suite s’exécuter ; le contrôle final signale les étapes en échec. Les fichiers de résultat du rapport et de la création de cartes PFL ne figurent pas dans la liste des artefacts du workflow principal ; consulter le résumé et les logs du run.

Les couples `PFL_CREATE_RECORD`/`PFL_CREATE_PUBLISH`, `PFL_UPDATE_RECORD`/`PFL_UPDATE_PUBLISH` et `PFL_CARD_RECORD`/`PFL_CARD_PUBLISH` pilotent les trois voies d’écriture. Dans le workflow principal, `--publish` n’est passé que si le drapeau d’enregistrement correspondant est activé. Le workflow manuel de cartes teste les deux variables séparément. `PFL_APPLY`, `PFL_PUBLISH` et `PFL_FALLBACK` contrôlent respectivement la journalisation du rapprochement, le publieur PFL et sa synchronisation de secours dans le workflow principal. Le rapprochement PFL planifié à 05:00 passe, lui, `--apply` explicitement. Les valeurs actuelles des variables et la configuration des secrets n’ont pas été vérifiées. Les drapeaux de cartes ont été rapportés comme actifs sur le run #169 ; ce run n’a pas eu de candidat ni d’appel SQL d’enregistrement de cartes.

## Inventaire

« Écriture » signifie écriture possible dans Supabase ou dans le dépôt, hors artefacts et journaux Actions. « Filtres » renvoie aux chemins détaillés dans le YAML correspondant.

| Workflow | Déclencheur déclaré | Rôle et écriture |
|---|---|---|
| `daily-refresh.yml` | 05:30, manuel, push `main` sur `collector/**`, `tests/test_ufc_update_proposals.py` ou le YAML | Chaîne UFC et PFL ; écriture Supabase selon étape et admissibilité |
| `daily-refresh-write.yml` | Manuel | Collecte, journal, contrôle et publication UFC ; écriture Supabase |
| `fallback-refresh.yml` | 04:30, manuel ou fin réussie de l’un des deux workflows précédents sur `main` depuis le même dépôt | Teste puis exporte `mma-data.json` ; push `main` seulement si changement |
| `pfl-reconciliation.yml` | 05:00 ou manuel | Rapprochement PFL `--apply` et contrôle anti-régression ; écrit le journal |
| `ufc-reconciliation.yml` | 05:00 ou manuel | Tests et rapport de rapprochement UFC ; lecture seule |
| `pfl-news-refresh-simulation.yml` | 05:30, manuel ou PR touchant son YAML | Simulation en lecture seule ; `blocked/event_match_0` avertit, les autres `blocked`, `held_for_review` et `unrecognized_card_release` font échouer le contrôle |
| `verify.yml` | Manuel, PR vers `main` sans filtre de chemins, push filtré sur HTML/JS/CSS, JSON de secours, tests ou YAML | Syntaxe et tests Playwright ; pas d’écriture métier |
| `collector-tests.yml` | Manuel ou push filtré sur `main` / `fix/pfl-source-validation` | Tests Python sans secrets de production |
| `discovery-dry-run.yml` | Manuel ou push sur `collector/**` ou son YAML | Tests et découverte `v2.py` sans écriture |
| `ufc-cards.yml` | Manuel ou push `main` filtré | Extraction et rapport de cartes UFC |
| `ufc-proposals.yml` | Manuel ou push `main` filtré | Préparation de propositions UFC sans écriture |
| `ufc-details-probe.yml` | Manuel ou push `main` filtré | Capture et extraction ; depuis `main`, enregistre les preuves validées sur `diagnostics/ufc-details`, pas dans Supabase |
| `publication-preview.yml` | Manuel ou push `main` filtré | Simule les ajouts UFC sans écriture |
| `fighter-records.yml` | Manuel (`limit`, `apply`) | Vérifie des palmarès PFL ; `apply` autorise la création de propositions |
| `pfl-card-report.yml` | Manuel | Découvre et prépare les cartes ; appels d’écriture conditionnés par les variables et les candidats |
| `pfl-create-test.yml` | Manuel | Simule la création d’événements PFL à partir du listing et de la base sans écrire |
| `pfl-discovery.yml` | Manuel (`listing_url`, `limit`) | Découverte PFL par navigateur et rapport |
| `pfl-discovery-loop.yml` | Manuel (`limit`) | Découverte PFL en lecture seule et contrôles d’intégrité |
| `pfl-event-capture.yml` | Manuel (`event_url`) | Capture d’une fiche PFL |
| `pfl-browser-probe.yml` | Manuel ou push `fix/pfl-source-validation` filtré | Sonde du navigateur PFL sans publication |
| `pfl-pipeline-diagnostic.yml` | Manuel | Diagnostic de l’identité et de la structure (Lyon, Dubaï), sans base |
| `pfl-safety-tests.yml` | Push `fix/pfl-safe-extraction` ou PR vers `main`, filtrés | Tests PFL isolés sans secrets |
| `pfl-selector-regressions.yml` | Push `fix/pfl-order-scoped-selectors` ou PR vers `main` filtrée | Tests du collecteur et régressions PFL |
| `pfl-capture-review.yml` | Push `fix/pfl-source-validation` filtré | Rejoue l’extraction sur des captures PFL, revue requise |
| `pfl-identity-evidence.yml` | Push `fix/pfl-source-validation` filtré | Capture et vérifie les preuves d’identité PFL sans publication |
| `pfl-section-candidates.yml` | Push `fix/pfl-source-validation` filtré | Analyse les sections candidates et la couverture des lignes, sans validation finale |
| `pfl-section-probe.yml` | Push `fix/pfl-source-validation` touchant son YAML | Examine les repères sans attribuer de section |
| `pfl-source-capture.yml` | Push `fix/pfl-source-validation` filtré | Capture trois pages officielles PFL en lecture seule |

Les branches `fix/pfl-source-validation`, `fix/pfl-safe-extraction` et `fix/pfl-order-scoped-selectors` apparaissent dans la liste des branches GitHub consultée le 10 décembre 2026. Les workflows concernés déclarent des déclencheurs sur ces branches, avec les filtres indiqués dans leurs YAML. L’existence d’une branche ne confirme pas qu’un run s’y est déclenché. Le succès global d’un run n’implique pas que chaque proposition a été publiée.

## PFL — garde-fous de collecte et de publication

Les limites de découverte sont des plafonds de charge, pas une preuve de couverture complète. Le collecteur navigateur rapporte le nombre de liens du listing, le nombre de fiches récupérées, le nombre non inspecté et l'indicateur `truncated`. Le plafond configuré par défaut est de 50 fiches ; si le listing contient davantage de liens, le rapport le signale explicitement. Les événements PFL déjà présents en base doivent être couverts par la découverte avant qu'un rapprochement avec `--apply` puisse enregistrer son rapport.

Le rapport de découverte conserve une photographie en lecture seule des événements PFL existants sous `baseline.events`. Les garde-fous utilisent cette liste réelle ; ils ne doivent pas recevoir le rapport de découverte comme une baseline vide ni lire un champ `events` inexistant à la racine. L'identité d'une URL annuelle est comparée avec son année d'édition : un alias `pfl-lyon` / `pfl-lyon-2026` correspond à la même édition 2026, mais pas automatiquement à l'édition 2025.

Le workflow isolé `pfl-reconciliation.yml` suit maintenant la même séquence de découverte navigateur et de validation des métadonnées que le pipeline quotidien. Il n'appelle plus le rapprochement avec collecte HTTP directe implicite. Une découverte en erreur, incomplète ou ne couvrant pas les événements à rapprocher bloque l'enregistrement du rapport. Les erreurs et événements sans carte active restent distingués.

Les états de publication PFL doivent être interprétés selon le code réellement exécuté :
- `pfl_create_event_run.py`, `pfl_update_event_run.py` et `pfl_card_create_run.py` possèdent des chemins d'enregistrement/publication conditionnés par leurs options et variables de workflow. Leur présence ne signifie pas que chaque run a écrit ou publié.
- `pfl_publisher.py` est neutralisé : même avec `--publish`, il ne contacte pas Supabase et retourne `blocked_by_guardrails`, zéro publication.
- `pfl_fallback_sync.py` est neutralisé : même avec `--sync`, il ne synchronise rien et retourne `blocked_by_guardrails`, zéro synchronisation.
- Les variables `PFL_PUBLISH` et `PFL_FALLBACK` peuvent donc indiquer une demande, mais ne réactivent pas ces deux scripts neutralisés.
- `PFL_APPLY` concerne l'enregistrement du rapport de rapprochement, pas la publication des combats.

## Évolution proposée — PR #109 (20 décembre 2026, non intégrée à main)

La branche `feat/pfl-atomic-position-publisher-20261211` de la PR #109 ajoute au workflow `daily-refresh.yml` une étape de prévisualisation ou de publication de la répartition complète des cartes PFL, après le rapprochement.

- La variable indépendante `PFL_POSITION_PUBLISH` sélectionne le mode : `--publish` uniquement si sa valeur est exactement `true` ; sinon le script reste en prévisualisation.
- La publication nécessite aussi un rapport de rapprochement enregistré, donc la voie dépend de `PFL_APPLY`.
- L'étape conserve un rapport de résultat comme artefact et son échec est repris dans le contrôle final des étapes PFL.
- Le workflow `collector-tests.yml` de cette branche ajoute une base PostgreSQL 17 éphémère pour les tests d'intégration du publisher et élargit ses filtres de déclenchement aux tests PostgreSQL et aux propositions SQL.

**Important :** ces changements sont dans la PR #109, qui est ouverte et non fusionnée. Ils ne décrivent pas le workflow actuellement intégré à `main` au commit `1498e253`. La fonction SQL et sa table de politique sont absentes du projet Supabase de production lors du contrôle en lecture seule du 20 décembre. La valeur de `PFL_POSITION_PUBLISH` n'a pas été vérifiée ; ne pas activer ce drapeau avant la revue et l'application autorisée de la migration correspondante.

Dans le code examiné, `pfl_publisher.py` et `pfl_fallback_sync.py` restent neutralisés : ils produisent un rapport de blocage et ne réalisent respectivement aucune publication ni synchronisation.

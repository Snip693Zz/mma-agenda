# Supabase

## Relevé historique du 10 décembre 2026

Les constats et quantités de cette première section sont un instantané en lecture seule du 10 décembre 2026. Ils ne doivent pas être interprétés comme l'état actuel lorsqu'un contrôle plus récent est présenté ci-dessous. Le schéma `public` comptait alors 12 tables avec RLS (sécurité au niveau des lignes) activée. Les quantités ci-dessous sont des lignes en base, pas les compteurs de l’interface ni ceux du secours.

| Table | Lignes | Clé primaire | Rôle |
|---|---:|---|---|
| `events` | 18 | `id` | Soirées, organisation, date, lieu, provenance et liens |
| `event_cards` | 32 | `event_id`, `position` | Sections de carte ; `start_at` nullable, `level`, `source`, `is_active` |
| `fights` | 172 | `event_id`, `card_position`, `position` | Participants et ordre dans la carte, pas horaire individuel |
| `fighters` | 89 | `name` | Palmarès disponibles, sources, liens et NC éventuel |
| `ingest_runs` | 299 | `id` | Collectes, statuts, compteurs, erreurs et empreinte source |
| `proposals` | 318 | `id` | Propositions, preuves, statut et admissibilité |
| `proposal_decisions` | 130 | `id` | Décisions sur les propositions |
| `publication_log` | 86 | `id` | Journal des insertions et mises à jour publiées |
| `ufc_publication_policy` | 4 | `policy_key` | Politiques UFC |
| `publication_policy` | 1 | `org` | Politique de publication par organisation |
| `pfl_card_refresh_policy` | 1 | `policy_key` | Politique de rafraîchissement des cartes PFL |
| `create_event_policy` | 1 | `org` | Politique de création d’événements |

Relations : `event_cards.event_id` référence `events.id` ; `fights (event_id, card_position)` référence `event_cards (event_id, position)`. `proposals.ingest_run_id` référence `ingest_runs.id`. `proposal_decisions.proposal_id` et `publication_log.proposal_id` référencent `proposals.id`. Les noms dans `fights` ne référencent pas `fighters` par clé étrangère : une fiche peut manquer.

### Répartition observée

- UFC : 11 événements du 14 novembre 2026 au 27 février 2027 ; PFL : 4 du 14 novembre au 19 décembre 2026 ; ARES : 2 du 20 novembre au 11 décembre 2026 ; Hexagone : 1 le 27 novembre 2026.
- Cartes : 28 actives et 4 inactives.
- Propositions : `add_fight` 36 en attente / 20 publiées ; `card_update` 52 en attente / 5 publiées ; `create_event` 4 en attente / 7 publiées ; `review_discrepancy` 21 en attente / 98 bloquées ; `watch_only` 75 en attente. Le schéma autorise aussi le type `update_event` et les statuts `auto_publishable` et `rejected`.

### Politiques et fonctions

Les quatre politiques UFC (`add_fights_v1`, `update_event_v1`, `create_event_v1`, `card_update_v1`) étaient activées. Pour le PFL, `publication_policy` était activée (`pfl_reconciliation_journal_v2`, mode `pfl_reconciliation_report`) et `create_event_policy` était activée (préfixe `pfl`). `pfl_card_refresh_policy.card_refresh_v1` était désactivée. Ces valeurs ne confirment pas les variables Actions ni le résultat d’une exécution.

La requête de catalogue a retourné 25 fonctions ordinaires dans `public` :

- Publication : `publish_ufc_add_fights_v1`, `publish_ufc_update_event_v1`, `publish_ufc_create_event_v1`, `publish_ufc_card_update_v1`, `publish_create_event_v1`, `publish_update_event_v1`, `publish_update_add_fight_v1`, `publish_event_additions_v1`, `publish_card_create_v1`, `publish_pfl_card_refresh_v1`.
- Journalisation : `record_ufc_report_v1`, `record_create_event_report_v1`, `record_update_event_report_v1`, `record_update_reconciliation_v1`, `record_card_create_report_v1`, `record_pfl_reconciliation_v2`.
- Lecture : `pfl_reconciliation_reports_v1`.
- Utilitaires : `publication_pair_v1`, `publication_url_v1`, `card_report_item_error_v1`, `ufc_canonical_json_v1`, `ufc_norm_name_v1`, `ufc_pair_token_v1`.
- Simulation et sécurité : `simulate_ufc_add_fights_v1`, `rls_auto_enable`.

Les fonctions de publication et la lecture des rapports PFL sont marquées `SECURITY DEFINER` dans le catalogue. Le corps des fonctions et les droits effectifs n’ont pas été audités.

## Historique des migrations

33 entrées figurent dans l’historique Supabase ; 10 ont un fichier de même version et de même nom sur `main`. Le contenu des fichiers n’a pas été comparé aux migrations enregistrées. Les 10 versions communes sont `20261204001357`, `20261205033218`, `20261205033417`, `20261205035642`, `20261205071852`, `20261205172828`, `20261205174553`, `20261205200318`, `20261205203045` et `20261205211746`.

Les 23 versions suivantes figurent dans Supabase mais pas dans `supabase/migrations/` sur le `main` examiné :

- `20261112081305`, `20261112082203`, `20261112082341`, `20261112130004`, `20261112134208`, `20261112135728`, `20261112142733`, `20261112144107`, `20261112202816`, `20261112204008`, `20261112204413`, `20261112205508`, `20261112214621`, `20261112230051`.
- `20261114172634`, `20261114174922`, `20261117212142`, `20261118011934`, `20261118012537`, `20261118013511`, `20261118042316`, `20261118042549`.
- `20261206013200` (`pfl_card_create_v1`).

Le dossier versionné ne constitue pas un historique de reconstruction complet ; il manque notamment la migration initiale. Aucune migration n’a été lancée lors de cet audit.

## Vérification ciblée du 11 décembre 2026 — migration S0

Contrôle en lecture seule réalisé après la fusion de la PR #102. Cette section complète l'instantané historique du 10 décembre ; elle ne constitue pas un nouvel audit exhaustif du projet Supabase.

### Projet et historique des migrations

- Projet : `mma-agenda`, statut `ACTIVE_HEALTHY`, PostgreSQL 17.11, région `eu-central-1`.
- L'historique Supabase contient 34 migrations.
- La migration `20261211155934_s0_restrict_publish_update_functions` est enregistrée dans Supabase.
- Le fichier `supabase/migrations/20261211155934_s0_restrict_publish_update_functions.sql` est versionné sur GitHub `main` depuis la fusion squash de la PR #102.
- Le bloc SQL du fichier versionné a été comparé au texte de la migration enregistré dans `supabase_migrations.schema_migrations` : ils correspondent exactement.

### Permissions des deux fonctions ciblées

Le catalogue PostgreSQL a été interrogé en lecture seule pour :

- `public.publish_ufc_update_event_v1(uuid)` ;
- `public.publish_update_event_v1(uuid)`.

Pour chacune :

- propriétaire : `postgres` ;
- `SECURITY DEFINER` : actif ;
- ACL : `{postgres=X/postgres,service_role=X/postgres}` ;
- `PUBLIC`, `anon` et `authenticated` : aucun droit `EXECUTE` ;
- `service_role` : droit `EXECUTE` conservé.

Ces résultats confirment l'application de S0 sur les deux fonctions visées. Ils ne prouvent pas le fonctionnement complet des workflows appelants : aucun appel métier ni test applicatif de bout en bout n'a été exécuté pendant ce contrôle.

### Limites et sujets distincts

- Ce relevé ne réaudite pas l'ensemble des tables, politiques RLS, fonctions, rôles, clés, workflows ou paramètres d'intégration.
- `public.record_update_event_report_v1(jsonb)` n'est pas couverte par la migration S0. Son examen et toute éventuelle restriction constituent une mission distincte.
- L'historique des migrations n'est pas encore un historique de reconstruction complet ; les écarts historiques décrits dans le relevé du 10 décembre doivent faire l'objet d'un inventaire séparé avant toute tentative de reconstitution ou de réapplication.

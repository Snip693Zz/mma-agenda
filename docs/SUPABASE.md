# Supabase

Projet : `wxrxjwfktdviiasixupk`. Vérifié le 10 décembre 2026 par lecture seule. Le RLS est activé sur les 12 tables.

## Tables publiques (lignes au 10 décembre 2026)

| Table | Lignes | Clé primaire | Contenu |
|---|---|---|---|
| `events` | 18 | `id` | Événements : `org`, `title`, `event_date`, `place`, `official`, `url`, `official_card_url`, `box_url`, `note`, `verified`, `extra` |
| `event_cards` | 32 | `event_id`, `position` | Cartes : `name`, `start_at` (peut être nul), `level` (official, confirmed, secondary), `source`, `is_active` |
| `fights` | 172 | `event_id`, `card_position`, `position` | Combats : `fighter_a`, `fighter_b`. La position suit l'ordre de la source, pas un horaire. |
| `fighters` | 89 | `name` | Palmarès : `record`, `url`, `source`, `note`, `nc`, `nc_source`, `compare_url`. Ne couvre pas tous les participants. |
| `ingest_runs` | 299 | `id` | Journal des collectes : statut, empreinte de la source, compteurs, erreurs |
| `proposals` | 318 | `id` | Propositions de modification issues de la collecte |
| `proposal_decisions` | 130 | `id` | Décisions (accepted, rejected, blocked, published) |
| `publication_log` | 86 | `id` | Journal des publications (insert ou update) |
| `ufc_publication_policy` | 4 | `policy_key` | Interrupteurs UFC |
| `publication_policy` | 1 | `org` | Politique de publication par organisation |
| `pfl_card_refresh_policy` | 1 | `policy_key` | Interrupteur du rafraîchissement de cartes PFL |
| `create_event_policy` | 1 | `org` | Politique de création d'événements |

## Relations

- `event_cards.event_id` -> `events.id`
- `fights (event_id, card_position)` -> `event_cards (event_id, position)`
- `proposals.ingest_run_id` -> `ingest_runs.id`
- `proposal_decisions.proposal_id` -> `proposals.id`
- `publication_log.proposal_id` -> `proposals.id`

`fights` et `fighters` ne sont pas reliés par clé étrangère : les noms sont conservés même sans fiche.

## Répartition vérifiée

- Événements : UFC 11 (2026-11-14 à 2027-02-27), PFL 4 (2026-11-14 à 2026-12-19), ARES 2 (2026-11-20 à 2026-12-11), Hexagone 1 (2026-11-27).
- Cartes : 28 actives, 4 inactives.
- Types de propositions (`kind`) : create_event, add_fight, update_event, review_discrepancy, watch_only, card_update. États (`status`) : pending, auto_publishable, published, rejected, blocked.
- Propositions par type et état : add_fight 36 pending / 20 published ; card_update 52 pending / 5 published ; create_event 4 pending / 7 published ; review_discrepancy 21 pending / 98 blocked ; watch_only 75 pending.

## Politiques

- `ufc_publication_policy` : add_fights_v1, update_event_v1, create_event_v1, card_update_v1, tous activés.
- `publication_policy` : PFL activée, source `pfl_reconciliation_journal_v2`, mode `pfl_reconciliation_report`.
- `create_event_policy` : PFL activée, préfixe d'identifiant `pfl`.
- `pfl_card_refresh_policy` : `card_refresh_v1` désactivée.

## Fonctions SQL (schéma public, 28)

- Publication : `publish_ufc_add_fights_v1`, `publish_ufc_update_event_v1`, `publish_ufc_create_event_v1`, `publish_ufc_card_update_v1`, `publish_create_event_v1`, `publish_update_event_v1`, `publish_update_add_fight_v1`, `publish_event_additions_v1`, `publish_card_create_v1`, `publish_pfl_card_refresh_v1`.
- Journalisation : `record_ufc_report_v1`, `record_create_event_report_v1`, `record_update_event_report_v1`, `record_update_reconciliation_v1`, `record_card_create_report_v1`, `record_pfl_reconciliation_v2`.
- Lecture publique : `pfl_reconciliation_reports_v1`.
- Utilitaires : `publication_pair_v1`, `publication_url_v1`, `card_report_item_error_v1`, `ufc_canonical_json_v1`, `ufc_norm_name_v1`, `ufc_pair_token_v1`.
- Simulation et sécurité : `simulate_ufc_add_fights_v1`, `rls_auto_enable`.

Les fonctions de publication et `pfl_reconciliation_reports_v1` sont en `security definer`. Le contenu des fonctions n'a pas été relu dans cette mise à jour.

## Migrations : GitHub et Supabase

Supabase a appliqué 33 migrations. Le dossier `supabase/migrations/` du dépôt en contient 10.

Présentes dans le dépôt et dans Supabase (noms identiques ; contenu non comparé) :
20261204001357 pfl_card_refresh_v1 ; 20261205033218 ufc_card_update_v1 ; 20261205033417 ufc_card_update_function_v1 ; 20261205035642 ufc_card_names_fr_v1 ; 20261205071852 publish_create_event_v1 ; 20261205172828 record_create_event_report_v1 ; 20261205174553 publish_create_event_v1_official ; 20261205200318 publish_update_event_v1 ; 20261205203045 record_update_event_report_v1 ; 20261205211746 record_update_event_report_v1_official_flag.

Appliquées dans Supabase, absentes du dépôt (23) :
- 20261112081305 create_mma_agenda_v5_schema ; 20261112082203 enable_read_only_mma_data_api ; 20261112082341 restrict_rls_auto_enable_function_execution ; 20261112130004 create_automation_tables ; 20261112134208 record_ufc_reports_transactionally_v1 ; 20261112135728 grant_minimal_ufc_journal_permissions ; 20261112142733 simulate_ufc_add_fights_transaction_v1 ; 20261112144107 create_disabled_ufc_add_fights_publisher_v1 ; 20261112202816 create_update_reconciliation_functions_v1 ; 20261112204008 fix_update_reconciliation_sha_v1 ; 20261112204413 fix_update_reconciliation_blocked_status_v1 ; 20261112205508 fix_publish_update_add_fight_jsonb_v1 ; 20261112214621 fix_publisher_null_probe ; 20261112230051 add_public_pfl_report_reader.
- 20261114172634 ufc_create_event_v1_disabled ; 20261114174922 fix_ufc_create_event_execution_permissions ; 20261117212142 ufc_journal_review_discrepancy_nonblocking ; 20261118011934 validate_pfl_proposal_identity_on_temporary_table ; 20261118012537 add_journal_proposal_keys_preserving_legacy_uniqueness ; 20261118013511 create_pfl_reconciliation_journal_v2_with_rollback_test ; 20261118042316 create_shared_publication_additions_v1 ; 20261118042549 fix_shared_publication_event_lookup_v1.
- 20261206013200 pfl_card_create_v1.

Conséquence : le dépôt ne permet pas de recréer seul le schéma complet. L'historique de référence est celui de Supabase (`list_migrations`).

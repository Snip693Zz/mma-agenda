# Supabase

## État courant — 29 décembre 2026, après déploiement en production

- **[Fait vérifié]** Le projet de production `mma-agenda` (`wxrxjwfktdviiasixupk`), PostgreSQL 17.11, a reçu les sept migrations versionnées de `main` listées ci-dessous. Elles ont été appliquées dans l'ordre chronologique le 29 décembre 2026.
- Versions appliquées : `20261228120100`, `20261228120200`, `20261228120300`, `20261228120400`, `20261228120500`, `20261228234912`, `20261229120000`. L'historique Supabase a été contrôlé après réalignement sur ces versions exactes ; 43 migrations sont enregistrées.
- Les cinq premières migrations créent le registre des observations, les identités canoniques et lignées, l'historique des décisions, les RPC de persistance et les snapshots du résolveur.
- `public.fights.fight_id` existe désormais : UUID non nul, unique, valeur par défaut `gen_random_uuid()`, protégé contre la modification par un trigger. La clé primaire historique `(event_id, card_position, position)` est conservée.
- La migration finale installe les gardes des publieurs UFC/PFL contre les mises à jour de combats sans identité source stable.
- Contrôles après application : 19 événements, 36 cartes, 188 combats et 419 propositions. Les 188 `fight_id` sont non nuls et distincts. Les tables `private.event_projections` et `private.fight_projections` sont créées et vides, sans backfill.
- Les 11 tables privées contrôlées ont RLS activée ; pas d'accès direct aux tables pour `anon` et `authenticated`. Les RPC du registre contrôlées sont exécutables par `service_role` uniquement.
- La politique UFC `card_update_v1` reste **désactivée**. Les autres politiques UFC sont restées inchangées ; aucune politique PFL n'a été modifiée. Ne pas réactiver `card_update_v1` sans autorisation distincte.
- Supabase signale toujours l'avertissement préexistant sur `public.pfl_reconciliation_reports_v1()`, fonction `SECURITY DEFINER` exécutable par `anon` et `authenticated`. À examiner séparément.
- Aucun collecteur, appel UFCalendar réel, publisher métier, publication ou workflow métier n'a été lancé. Aucune identité canonique n'a été reliée aux lignes publiques ; aucun test d'écriture RPC hébergé n'a été effectué.
- Le propriétaire a autorisé le déploiement sans sauvegarde préalable (plan Free). Aucune sauvegarde n'a été créée et aucun test de restauration n'a été effectué. Les tests CI PostgreSQL 17 jetables ne prouvent pas à eux seuls le fonctionnement de bout en bout en production.

### Migrations déployées

1. `20261228120100_create_source_observation_registry.sql`
2. `20261228120200_create_canonical_identity_lineage.sql`
3. `20261228120300_create_resolution_decision_history.sql`
4. `20261228120400_create_registry_persistence_rpcs.sql`
5. `20261228120500_create_resolver_context_snapshots.sql`
6. `20261228234912_add_permanent_fight_id.sql`
7. `20261229120000_preserve_fight_identity_in_publishers.sql`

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

## Relevé du 16 décembre 2026

Cette section distingue trois niveaux de vérification. Elle ne publie ni détail de droits d'accès, ni corps de fonctions.

### Vérifié le 16 décembre pendant cette mission

- Deux projets existent : `mma-agenda` (production) et `mma-agenda-test` (test, créé le 15 décembre). Les deux sont signalés `ACTIVE_HEALTHY` par la plateforme. Ce statut ne démontre pas la parité des schémas.
- Le registre de production liste 34 migrations. Le répertoire `supabase/migrations/` de `main` contient 11 fichiers. Ces 11 fichiers correspondent à des migrations de production par version et par nom ; le contenu SQL n'a pas été comparé dans cette mission. Les 23 autres entrées n'ont pas de fichier dans ce répertoire.
- Projet de test : l'outil de listage des tables (schéma `public`) et celui des migrations, interrogés le 16 décembre, ont tous deux renvoyé une liste vide. Ces deux constats ne sont pas recoupés par une requête SQL, car une requête de catalogue sur ce projet a été refusée par le connecteur. Le nombre de fonctions et de politiques du projet de test n'a pas été vérifié. Ce projet n'est pas un environnement représentatif de la production.

### Repris du précédent audit du 16 décembre (non réinterrogé dans cette mission)

- Production : 12 tables, 25 fonctions ordinaires et 8 politiques de sécurité au niveau des lignes (RLS) dans le schéma `public`.
- Les empreintes des 25 définitions de fonctions de production correspondaient à celles du relevé initial. Seules 7 transcriptions d'annexe ont été comparées intégralement ; 18 restent à comparer.
- La colonne `event_cards.is_active` existe en production (booléen obligatoire, vrai par défaut). Son ajout n'a pas été retrouvé dans les migrations recensées ; l'auteur du changement n'est pas établi.
- Défaut de permission : trois fonctions d'enregistrement PFL lisent une table de politique avec les droits de l'appelant ; le rôle d'automatisation du collecteur n'a pas le droit de lecture correspondant. DÉDUCTION : un appel qui atteindrait cette lecture devrait échouer avant l'enregistrement. Aucun refus n'a été observé dans les journaux disponibles. Les exécutions comptabilisées étaient sous un rôle d'administration. Cette absence ne prouve pas l'absence de tentative, car les journaux et statistiques sont partiels.
- L'audit a aussi relevé des droits résiduels à réexaminer et des différences de restriction selon les fonctions. Aucun usage abusif n'est établi. Les détails ne sont pas publiés.

### Non revérifié dans cette mission

Une requête SQL de catalogue sur le projet de test a été refusée par le connecteur, et le catalogue de production n'a pas été réinterrogé. Les chiffres du paragraphe précédent, le défaut de permission et les droits ne sont donc pas le résultat d'un nouveau contrôle du catalogue. Les journaux couvrent seulement des fenêtres partielles. Les traces du prochain run planifié ne sont pas encore disponibles.

### Limites

- Les comparaisons de migrations portent sur les versions et les noms, pas sur les contenus SQL.
- Le répertoire versionné ne suffit pas à reconstruire la production.
- Aucune écriture, aucune migration et aucune exécution de fonction métier n'ont été effectuées dans cette mission.
- Restent à vérifier : l'alignement du contenu des migrations, les droits effectifs avant toute correction, la création d'un environnement de test représentatif, la comparaison des 18 transcriptions restantes et les traces du prochain run.

## Contrôle ciblé du publisher de positions PFL — 20 décembre 2026

Contrôle en lecture seule du projet de production `mma-agenda` (PostgreSQL 17.11), dans le cadre de la revue de la PR #109.

- `to_regclass('public.pfl_position_publication_policy')` a renvoyé `NULL` : la table de politique n'existe pas.
- `to_regprocedure('public.publish_pfl_position_reconciliation_v1(uuid,text,boolean)')` a renvoyé `NULL` : la fonction de publication n'existe pas.
- L'absence de la fonction signifie que son propriétaire, son attribut `SECURITY DEFINER` et ses droits effectifs ne sont pas vérifiables en production à cette date.
- La proposition SQL est présente uniquement dans la branche de la PR #109. Aucune migration n'a été appliquée et aucun objet ou donnée de production n'a été modifié pendant ce contrôle.
- La valeur GitHub Actions `PFL_POSITION_PUBLISH` n'a pas été vérifiée. Elle doit rester absente ou désactivée tant que la migration n'a pas fait l'objet d'une revue distincte et d'une autorisation d'application.

Ce contrôle ne constitue pas un audit général des permissions Supabase, ni une validation de la migration proposée. Il porte uniquement sur l'existence des deux objets requis par le publisher de positions.


## Reconstitution des migrations historiques manquantes — 20 décembre 2026

Un contrôle en lecture seule du projet de production a établi que les 23 versions précédemment absentes de `supabase/migrations/` conservent leur instruction SQL dans `supabase_migrations.schema_migrations.statements[1]`. Les 23 entrées ont chacune une instruction, un nom et une version cohérents avec l'historique Supabase ; aucune ne possède de valeur de rollback enregistrée.

La branche `chore/restore-remote-migrations-20261220` propose de rétablir les 23 fichiers à partir de ces instructions SQL enregistrées en production. La source de restauration est donc l'historique de la base, et non un fichier GitHub historique retrouvé. Les fichiers sont conservés avec leurs versions et noms enregistrés ; leur contenu n'est pas réécrit ni modernisé.

### Portée et limites

- Cette restauration complète la couverture documentaire des versions : 23 fichiers sont ajoutés aux 12 déjà présents. Elle ne constitue pas une preuve que l'ensemble de la base peut être reconstruit de zéro sans vérifications complémentaires.
- Les 23 migrations sont déjà enregistrées comme appliquées en production. Les fichiers restaurés sont destinés à rétablir l'historique du dépôt ; ils ne doivent pas être réappliqués à la production.
- Les 23 enregistrements ne contiennent aucune instruction de rollback. Ne pas inventer de procédure de retour arrière.
- Une comparaison des 12 fichiers déjà présents avec les instructions enregistrées montre 8 correspondances octet pour octet. Les quatre autres présentent uniquement des différences de présentation : deux différences de fin de ligne / mise en forme et deux ajouts de commentaires sur des lignes entières. Après neutralisation de ces différences de présentation, les 12 instructions SQL correspondent. Aucun de ces 12 fichiers n'est remplacé par cette branche. Cette comparaison textuelle ne remplace pas un test d'exécution PostgreSQL.
- Aucun `db push`, `migration repair`, `apply_migration` ou autre changement Supabase n'a été exécuté pendant cette reconstitution. Aucune donnée ni aucun objet de production n'a été modifié.

Avant toute opération future de synchronisation, vérifier à nouveau la liste des migrations locales et distantes, examiner les quatre divergences des fichiers existants, puis obtenir une autorisation distincte pour toute opération sur la base.

## Relevé de compatibilité du 27 décembre 2026 — audit en lecture seule

Ce relevé actualise les anciennes sections historiques ci-dessus. Il décrit le projet de production contrôlé le 27 décembre 2026 ; il ne signifie pas que les projets, droits ou volumes resteront inchangés.

### Projets et migrations
- Projet de production `mma-agenda` : actif.
- Projet `mma-agenda-test` : signalé inactif lors du contrôle. Il n'a pas été réactivé et ne doit pas être considéré comme un environnement de test disponible.
- Historique de production : 36 migrations. Le dépôt `main` contient 36 fichiers dans `supabase/migrations/`. Les versions et noms correspondent exactement entre le registre Supabase et les fichiers de `main`.
- Cette concordance version/nom ne prouve pas à elle seule qu'une reconstruction complète de la base à partir de zéro fonctionnerait. Aucune migration n'a été appliquée pendant ce contrôle.

### Schéma applicatif constaté
Le schéma `public` comporte 13 tables applicatives : `create_event_policy`, `event_cards`, `events`, `fighters`, `fights`, `ingest_runs`, `pfl_card_refresh_policy`, `pfl_position_publication_policy`, `proposal_decisions`, `proposals`, `publication_log`, `publication_policy` et `ufc_publication_policy`.

Clés locales constatées :
- `events` : identifiant texte local ;
- `event_cards` : clé liée à l'événement et à la position ;
- `fights` : clé liée à l'événement, à la position de carte et à la position du combat ;
- `fighters` : nom comme clé primaire.
Aucune table générique de registre d'observations, de correspondance d'identifiants externes ou d'historique de résolution n'a été trouvée dans les schémas applicatifs inspectés. Les clés par position et par nom ne constituent pas des identifiants stables suffisants pour le résolveur.

### Volumes et provenance observés
- 19 événements, 36 cartes, 188 combats et 89 combattants.
- Les cartes comportent 34 entrées de niveau officiel et 2 entrées secondaires. Les deux cartes secondaires identifiées proviennent de Sherdog : ARES 45 et Hexagone MMA 49.
- 395 propositions ont été relevées ; toutes portent `source_kind=official`. Cela ne signifie donc pas qu'il n'existe aucune donnée secondaire en base : les deux cartes secondaires sont présentes, mais la chaîne de propositions observée ne constitue pas un pipeline secondaire générique.
- 141 décisions de propositions, 109 entrées de journal de publication et 341 exécutions d'ingestion ont été relevées au même contrôle.

### Sécurité et limites de permissions
- RLS est activée sur les tables métier contrôlées.
- Les rôles `anon` et `authenticated` disposent de droits de lecture sur les tables publiques d'événements, cartes, combats et combattants examinées ; aucun droit d'insertion ou de mise à jour sur ces tables n'a été relevé pour ces rôles.
- Les tables internes de propositions, décisions, collectes, journaux et politiques ne sont pas ouvertes en lecture aux rôles publics examinés. Les droits précis des autres rôles et toutes les fonctions ne sont pas résumés ici ; consulter un audit dédié avant toute décision de sécurité.
- Le contrôle n'a effectué aucune écriture, migration, appel de fonction métier ou modification de politique.

### Conséquence pour le résolveur
La base actuelle ne fournit pas encore les identifiants locaux, le registre d'observations, les correspondances externes ni l'historique nécessaires à une intégration générique persistante. La première phase recommandée est un moteur de résolution hors ligne, sans Supabase. Toute évolution du schéma fera l'objet d'un chantier séparé, avec comparaison des options, migration réversible lorsque possible et autorisation explicite.

## Audit de préparation du registre commun — 28 décembre 2026 (lecture seule)

Ce contrôle complète le relevé de compatibilité du 27 décembre. Il porte sur le projet de production `wxrxjwfktdviiasixupk`, les migrations de `main` au commit `be5118f278cba54965351002620accb6fe877856` et les scripts candidats du registre. Aucune migration ni écriture de schéma ou de donnée métier n'a été effectuée.

### État réel de la production

- L'historique Supabase contient 36 migrations. Le dépôt `main` contient 36 fichiers sous `supabase/migrations/` ; les versions et noms correspondent exactement, dans le même ordre.
- Le schéma `public` contient les 13 tables applicatives déjà listées dans le relevé du 27 décembre. Le relevé du 28 décembre compte 19 événements, 36 cartes, 188 combats, 89 combattants et 415 propositions.
- Le schéma `private` n'existe pas dans le catalogue PostgreSQL contrôlé. Il ne s'agit donc pas d'un schéma présent mais vide.
- Aucune table, vue ou fonction RPC du registre commun n'est présente dans la base hébergée : pas de registre de collectes/observations, d'identités canoniques, de décisions de liens, de lignées, d'historique de résolution, de suivi des requêtes ni de snapshots.
- Le projet Supabase de test était signalé inactif au contrôle du 27 décembre ; il n'a pas été réactivé.

### Scripts candidats présents dans le dépôt

Les cinq scripts SQL exécutés par la CI sur PostgreSQL 17 jetable sont, dans leur ordre de dépendance :

1. `tests/postgres/source_observation_registry.sql` — `source_collections`, `source_observations`, index, triggers d'immutabilité et RPC de collecte/lecture.
2. `tests/postgres/canonical_identity_lineage.sql` — `canonical_entities`, `identity_link_decisions`, `source_lineages`, vues courantes et contrôles de chaîne.
3. `tests/postgres/resolution_decision_history.sql` — `resolution_decisions`, liens aux observations, vues courantes et contrôles différés de cohérence.
4. `tests/postgres/resolver_persistence_rpcs.sql` — suivi des requêtes idempotentes et RPC de persistance des identités et décisions, plus lecture du contexte.
5. `tests/postgres/resolver_context_snapshots.sql` — table privée de snapshots, création et lecture paginée d'une photographie cohérente.

**Ces fichiers ne sont pas des migrations.** Ils contiennent des données synthétiques, des scénarios de test, des changements de rôle, des `SET ROLE`, des vérifications de permissions et des tentatives de mutation qui doivent échouer. Le premier script crée le schéma `private` et contient aussi une instruction `ALTER ROLE service_role BYPASSRLS` destinée à son environnement de test. Il ne faut pas exécuter ces fichiers tels quels sur un projet hébergé ni reprendre cette instruction de rôle sans justification indépendante.

### Sécurité et comportement des candidats

- Les tables candidates sont placées dans `private`, avec RLS activée et sans accès direct accordé à `PUBLIC`, `anon` ou `authenticated` dans les scripts de test.
- Les RPC candidates exposées sous `public` sont déclarées `SECURITY INVOKER`, utilisent `search_path = ''` et réservent `EXECUTE` à `service_role`. Les vues restent dans le schéma privé non exposé.
- La création de snapshot est une écriture SQL technique : elle capture le contexte dans une ligne temporaire. Elle supprime aussi les snapshots expirés. Ce mécanisme ne modifie pas les observations, identités, lignées, décisions métier ou publications.
- Le lecteur Python exige une URL explicitement autorisée et un opt-in distinct pour les projets hébergés. Il ne doit jamais être raccordé à la production par simple présence d'une variable d'environnement.
- La PR #180 valide le transport HTTP via PostgREST v16.8 local et PostgreSQL 17 jetable. Ce test n'interroge pas Supabase hébergé. Les paramètres réels de schémas exposés par la Data API et la disponibilité des futures RPC sur l'API hébergée restent à vérifier.

### Conséquence et méthode de déploiement à préparer

- Ne pas convertir les scripts de test en migrations par simple renommage. Extraire uniquement les objets de production nécessaires, retirer fixtures et scénarios négatifs, examiner les rôles préexistants, les propriétaires, les privilèges par défaut, les grants explicites, RLS, triggers, index, contraintes et fonctions.
- Répéter d'abord une reconstruction propre des 36 migrations existantes sur PostgreSQL 17 jetable. La concordance version/nom entre Git et Supabase ne prouve pas cette reconstruction.
- Appliquer ensuite le lot de migrations candidat sur cette base jetable, dans l'ordre des dépendances, puis rejouer les tests SQL et PostgREST locaux. Comparer les objets et permissions attendus, et tester les échecs de transaction ainsi que les reprises idempotentes.
- Prévoir sauvegarde, ordre exact, stratégie de retour arrière, contrôle de l'absence de suppression/cascade sur les tables historiques et critères d'arrêt. Les migrations candidates ne doivent pas écrire ni transformer les 13 tables métier existantes.
- Le registre déployé serait initialement vide : aucun backfill des événements, cartes, combats, combattants ou mappings d'identité existants n'est livré par les scripts. Le bootstrap des identités vérifiées et l'alimentation par un collecteur sont des chantiers distincts.
- Aucun déploiement hébergé, appel RPC hébergé, création de projet ou de branche Supabase, activation de workflow, écriture d'observations, publication ou modification de configuration n'est autorisé par le présent audit.


## Validation des migrations candidates et dérive historique — 28 décembre 2026

### PR #182 et contrôles locaux

- Au moment de la rédaction de ce relevé historique, la PR [#182](https://github.com/Snip693Zz/mma-agenda/pull/182) préparait cinq migrations candidates. Elle a depuis été fusionnée ; voir l'état courant en tête de ce document.
- La CI [run 52282570376](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570376) a réussi : rejeu PostgreSQL 17 jetable, neuf tables privées, quatre vues privées, contrôles RLS/ACL, données synthétiques et PostgREST local. Les trois tests d'intégration PostgREST ont réussi. La vérification générale [run 52282570365](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570365) a également réussi.
- Le rejeu a exécuté le DDL/RPC des 36 migrations historiques et les cinq nouvelles migrations. Il omet uniquement le bloc DO de test de `20261118013511`, qui dépend d'une collecte PFL réelle précise (24 propositions, 9 `add_fight`, 14 bloquées) absente d'une base vierge.

### Précondition UFC non versionnée

- La migration `20261205033218_ufc_card_update_v1` effectue un patch dynamique de `public.record_ufc_report_v1(jsonb)` et exige que cette fonction contienne déjà le type `update_event_proposal`.
- La recherche en lecture seule dans `supabase_migrations.schema_migrations` confirme qu'aucune instruction de migration antérieure au 5 décembre ne contient `update_event_proposal`. La migration `20261112134208` crée la fonction sans cette branche ; `20261117212142` ne l'ajoute pas.
- La définition actuelle lue en production contient pourtant `update_event_proposal` et `card_update_proposal`, ainsi que les règles de statut attendues après le patch du 5 décembre.
- **[Faits vérifiés]** Le code `collector/ufc_proposals.py` commence à émettre `update_event_proposal` dans le commit `fce53f37e0329e7dda73681372dbadf8cdd73dbe` du 14 novembre 2026. La migration `20261112134208` crée la fonction sans cette branche ; `20261117212142` ne l'ajoute pas ; `20261205033218` suppose que la branche est déjà présente. La fonction lue en production contient actuellement `update_event_proposal` et `card_update_proposal`.
- Les recherches en lecture seule dans `public.proposals` et dans les rapports conservés sous `ingest_runs.extra->report->entries` n'ont trouvé aucune utilisation persistée de `update_event_proposal`. Le rapport UFC du run du 14 novembre consulté contient `create_event_proposal`, pas ce type.
- Les journaux PostgreSQL accessibles pour le 14 novembre n'ont fourni aucun enregistrement exploitable. Il est donc impossible de dater ou d'attribuer le changement à partir des traces consultées ; l'absence de logs disponibles ne démontre pas qu'aucune opération n'a eu lieu.
- **Conclusion :** la dérive de versionnement est confirmée, mais pas son origine opérationnelle. Une modification SQL directe hors migration est plausible ; l'auteur, le mécanisme et la date exacte restent inconnus.
- Le rejeu CI utilise `tests/postgres/fixtures/registry_replay_ufc_update_event_precondition.sql` pour reconstruire cette précondition uniquement dans la base jetable. Ce fichier n'est pas une migration et ne doit jamais être appliqué à Supabase.

### Conclusion et limites

- Les 36 versions et noms de migration correspondent entre Git et Supabase, mais cela ne suffit pas à démontrer que les fichiers versionnés reproduisent exactement l'état intermédiaire des fonctions.
- Le rejeu CI est donc une validation contrôlée avec deux exceptions de test explicites, pas une preuve de reconstruction historique totalement autonome.
- Aucun SQL, migration, rôle, permission, table, donnée métier ou configuration n'a été modifié dans Supabase hébergé. Le schéma `private` y reste absent ; aucun objet du registre n'y est déployé.
- Avant toute application hébergée, choisir une stratégie de référence/reconstruction compatible avec les migrations déjà enregistrées et rendant explicite la précondition UFC non versionnée, puis effectuer une revue distincte des nouvelles migrations et des ACL/RLS. Le mécanisme historique n'étant pas établi, ne pas inventer d'attribution ni réécrire silencieusement les migrations. Le projet Supabase de production ne doit pas servir de base de répétition.

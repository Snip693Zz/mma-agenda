# Feuille de route

État documentaire actualisé le 28 décembre 2026 à partir de `main` après fusion de la PR #189 au commit `f6c55caf55b2a1bda677edb045391ec73fdd2315`. La PR #189 ajoute la feuille de route dédiée [ROADMAP_SECONDARY_SOURCES_UFCALENDAR.md](ROADMAP_SECONDARY_SOURCES_UFCALENDAR.md). Pour ce chantier, UFCalendar est l'unique source secondaire jusqu'à la validation de la publication automatique de bout en bout et de l'enrichissement des événements déjà publiés. Voir [PROJECT_STATUS.md](PROJECT_STATUS.md), section 80.

La PR #184 introduit le registre fournisseur-neutre et le catalogue canonique v1.0-draft. La PR #187 ajoute `SourceDeclaration` pour les métadonnées techniques des connecteurs, facultatives source par source, et une projection pure UFCalendar vers les champs canoniques. La passe corrective vérifie la cohérence des métadonnées, des preuves et des doublons avant de regrouper les noms d'adversaires. Le code correctif a passé 78 tests UFCalendar, 46 tests du registre commun, les contrôles collecteur/PostgreSQL 17 et la CI générale ; voir `PROJECT_STATUS.md`, section 78. La projection reste hors du rapport opérationnel. Aucun connecteur réel, appel fournisseur, persistance métier ou publication n'est ajouté.

**Aucune migration ni RPC du registre n'est déployée dans Supabase hébergé.** Le dernier audit de production a relevé 36 migrations enregistrées, 13 tables applicatives dans `public`, l'absence du schéma `private` et l'absence de tout objet du registre commun. Le rejeu local conserve deux exceptions historiques explicites : un shim de test pour la précondition UFC non versionnée et l'omission d'un bloc de test PFL dépendant d'une collecte réelle.

La revue finale a conduit à une dernière correction de validation des URL de référence et à des tests négatifs supplémentaires. La PR #187 est désormais fusionnée ; son contrôle post-fusion est consigné dans `PROJECT_STATUS.md`, section 79. La prochaine étape reste un premier raccordement fournisseur isolé, sans appel réseau ni écriture, après définition du périmètre et des contrôles. Le chantier reste transversal et ne doit pas se réduire à une correction PFL. Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), l'architecture cible dans [ARCHITECTURE_COMMUNE.md](ARCHITECTURE_COMMUNE.md), les méthodes détaillées dans [CHANTIER_SOURCES_OFFICIELLES.md](CHANTIER_SOURCES_OFFICIELLES.md) et [CHANTIER_SOURCES_SECONDAIRES.md](CHANTIER_SOURCES_SECONDAIRES.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié au 28 décembre 2026 — main `b8c448e1`

- `main` est au commit `b8c448e1cbb164867920cd28d1e92d2ff712e3a2` après fusion des PR #182 à #187.
- **Registre commun des sources — PR #184 :** paquet `sources/common/` fusionné ; catalogue de champs v1.0-draft, validation de registre/observations/lignées et qualification de discipline. Les 37 tests dédiés et les workflows CI de la PR ont réussi. Aucun raccordement fournisseur ou publication. Voir `PROJECT_STATUS.md`, section 77.
- **Stabilisation du contrat commun — PR #187 :** fusionnée par squash au commit `b8c448e1cbb164867920cd28d1e92d2ff712e3a2`. Le contrôle post-fusion du workflow collecteur/Python [52379888008](https://github.com/Snip693Zz/mma-agenda/actions/runs/52379888008) a réussi ; aucun daily-refresh, contrôle général/navigateur ou déploiement Pages post-fusion n'a été retrouvé. Aucun appel fournisseur ni raccordement opérationnel. Voir `PROJECT_STATUS.md`, section 79.
- **Registre Supabase — PR #182 et #183 :** migrations versionnées et tests sur PostgreSQL 17/PostgREST locaux ; aucune migration ou RPC déployée dans Supabase hébergé. Voir `PROJECT_STATUS.md`, sections 76 et 77.
- La PR [#174](https://github.com/Snip693Zz/mma-agenda/pull/174), documentaire, a été fusionnée par squash au commit `09adc11f6d613dfe258518c6ff56d2e8a33d494e`. Elle ne modifie que `PROJECT_STATUS.md`, `ROADMAP.md` et `AI_CONTEXT.md`. La CI finale #944 a réussi sur sa tête ; aucun workflow post-fusion n'était présent dans la liste des exécutions associées au commit lors du contrôle. Voir [PROJECT_STATUS.md](PROJECT_STATUS.md), section 71.
- Les contrôles post-fusion de la PR #171 ont réussi pour le collecteur/PostgreSQL 17 éphémère [52237796804](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796804), la vérification générale/navigateur [52237796919](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796919) et la découverte MMA sans écriture [52237796809](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796809). Le daily-refresh [52237796870](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796870) a une conclusion GitHub `success`, mais la réconciliation PFL a échoué en interne et bloqué sa sauvegarde ; aucune publication UFC n'est confirmée.
- La PR #173 a ajouté un workflow manuel de comparaison entre la réponse AJAX PFL observée dans Chromium et son rejeu HTTP direct. Le workflow n'a pas encore été exécuté sur le réseau réel ; ce diagnostic ne prouve pas une collecte HTTP autonome ni une correction de production. Les contrôles post-fusion collecteur, navigateur, découverte, quotidien et Pages ont réussi (runs 52246589150, 52246589175, 52246589264, 52246589155 et 52246587351). Le rapport PFL reste incomplet : 145 liens, 50 pages inspectées, 95 non inspectées, 0 métadonnée complète, 5 mises à jour écartées pour `date_manquante`, 4 erreurs et sauvegarde bloquée.
- La PR #172, documentaire, a été fusionnée au commit `c7f531ada943711818a23f1144e4009a919e726b`. Le contrôle post-fusion GitHub Pages [52250338156](https://github.com/Snip693Zz/mma-agenda/actions/runs/52250338156) a réussi pour les jobs `build`, `report-build-status` et `deploy`.
- Les Phases 1, 2 et 3 du registre sont intégrées dans le dépôt et validées sur PostgreSQL 17 éphémère. La PR #180 ajoute une validation PostgREST locale avec PostgreSQL 17 et PostgREST v16.8. Aucun registre, table privée ou RPC du registre n'est déployé dans Supabase hébergé ; aucune validation de la Data API hébergée n'est acquise.
- Le lecteur `collector/registry_supabase_reader.py` est intégré, mais sa création de snapshot est une écriture SQL technique temporaire. Il n'est raccordé à aucun collecteur, workflow, résolveur, persistance métier ou publication.
- Le pilote UFCalendar reste en mode rapport/simulation ; l'adaptateur prépare des structures mais n'appelle aucune RPC et ne persiste aucune observation.
- Le projet Supabase de test est inactif. Ne pas utiliser la production comme environnement de test par défaut.
- Le prévisualiseur secondaire titre/date, l'adaptateur d'identités vérifiées et les tests d'intégration hors ligne sont fusionnés. Ils ne constituent pas une voie de persistance/publication. Les contrôles post-fusion #180 sont tous réussis ; le rapport PFL reste bloqué et la découverte MMA reste partielle. Prochaine étape : établir l'origine de la précondition UFC non versionnée et choisir une stratégie de reconstruction fidèle ; ne pas appliquer les migrations candidates à Supabase hébergé ni créer de voie d'écriture/publication sans mission distincte autorisée.

## Objectif produit et décisions structurantes

MMA Agenda doit maximiser progressivement le nombre d'organisations MMA couvertes et les informations fiables publiables. Les quatre organisations historiques UFC, PFL, ARES et Hexagone MMA sont un socle à préserver, pas une limite.

- Exploiter les sources officielles et secondaires sérieuses de façon complémentaire, en privilégiant les solutions gratuites.
- Ne pas exclure une organisation parce qu'elle est multidisciplinaire ou dépourvue d'une API officielle exploitable.
- Qualifier séparément la discipline de l'organisation, de l'événement et de chaque combat. Ne jamais assimiler une discipline inconnue ou un sport de combat voisin au MMA.
- Qualifier les combats individuellement avant de les inclure comme combats MMA. Pour l'affichage d'un événement dans le calendrier, le titre exploitable et la date exploitable sont les seuls prérequis de contenu : une carte mixte ou encore inconnue ne bloque pas l'événement. Préparer une structure multidisciplinaire extensible pour activer d'autres disciplines après validation.
- Résoudre les informations champ par champ : officiel prioritaire sur le même champ ; secondaire crédible autorisé à compléter un champ absent, avec provenance et niveau de fiabilité visibles.
- Préserver les pipelines officiels historiques. Une source secondaire ne doit jamais écraser ou dégrader une valeur officielle pertinente et actuelle.
- Les trois niveaux d'information restent distincts : officiel ; confirmé par au moins deux sources réellement indépendantes ; secondaire à confirmer. Une seule source secondaire crédible peut suffire à publier avec ce dernier niveau lorsque les conditions minimales et contrôles sont satisfaits.
- L'affichage d'un événement dans le calendrier exige toujours un titre exploitable et une date exploitable. Les autres champs peuvent être enrichis indépendamment.

## Priorités de travail

### 0. Stabiliser l'orchestration quotidienne face aux erreurs PFL — TERMINÉ (PR #152)

- Le contrôle PFL conserve les annotations d'erreur, mais son échec ne fait plus échouer à lui seul le workflow quotidien.
- L'échec de collecte UFC reste bloquant et le workflow de secours continue d'exiger le succès du quotidien.
- La validation post-fusion a confirmé un run quotidien réussi avec erreurs PFL signalées, puis un workflow de secours réussi : voir `PROJECT_STATUS.md`, section 51.
- Cette correction stabilise l'orchestration ; elle ne répare pas la collecte ni le rapprochement PFL. Les travaux PFL spécifiques restent en pause sauf nécessité de stabilité générale.

### 1. Audit de raccordement commun — TERMINÉ (lecture seule)

- Le diagnostic a confirmé des chemins spécialisés UFC/PFL, une découverte d'événements ARES/Hexagone sans collecte complète de cartes et combats démontrée, et un pilote UFCalendar rapport seul.
- Aucun registre commun d'observations persistant, résolveur multi-sources opérationnel ou pipeline générique de publication secondaire n'est opérationnel ; la PR #151 n'a livré qu'une brique expérimentale hors ligne.
- Les fonctions de réconciliation génériques présentes dans le dépôt ne sont pas démontrées comme raccordées à un workflow de production.
- L'audit des workflows a relevé le couplage du rafraîchissement quotidien au résultat PFL, des tests non bloquants et un risque de saut du workflow de secours après un échec quotidien.
- Les contrôles Supabase et de l'interface sont détaillés dans [PROJECT_STATUS.md](PROJECT_STATUS.md), section 43. Aucun changement de code, de workflow ou de base n'a été effectué.

### 2. Définir le contrat commun des sources — TERMINÉ (PR #148, contrat v1.0-draft)

- Le contrat est documenté dans `ARCHITECTURE_COMMUNE.md`, section 17 : enveloppes de collecte, observations par entité/champ, identifiants, couverture, provenance, fiabilité, lignées de sources, discipline, horodatages, absences, erreurs et relations fournisseur.
- Onze fixtures synthétiques et quinze tests `unittest` hors ligne couvrent les principaux invariants représentés par le contrat.
- La CI de PR #148 a réussi sur sa tête avant fusion. Les fixtures restent synthétiques : aucune validation fournisseur réelle n'est acquise.
- Cette étape formalise le langage commun ; elle ne livre ni connecteur générique, ni résolveur, ni persistance, ni publication.

### 3. Concevoir le résolveur multi-sources — TERMINÉ (conception validée le 27 décembre 2026)

- La spécification fonctionnelle validée par le propriétaire est consignée dans `ARCHITECTURE_COMMUNE.md`, section 18.
- Elle couvre les cinq types d'entités, les correspondances d'identité, la résolution champ par champ, les lignées de sources, les contradictions, les collectes officielles incomplètes, l'historique, les disciplines, les simulations explicables, les codes de raison, les tests et les critères d'arrêt.
- La conception a été confrontée en lecture seule au code, au schéma Supabase et au contrat commun. Les limites techniques initiales et leur correction hors ligne sont consignées dans `PROJECT_STATUS.md`, sections 50 à 52.
- **La validation de conception n'est pas une validation d'implémentation.** Aucun résolveur opérationnel, registre d'identité, persistance générique ou publication secondaire n'est démontré.

### 4. Auditer la première implémentation du résolveur — TERMINÉ (lecture seule)

- L'audit de `collector/multisource_resolver.py`, de ses tests et des fixtures a été réalisé par rapport au contrat commun et à la conception validée dans `ARCHITECTURE_COMMUNE.md`, sections 17 et 18.
- Les limites confirmées et les corrections prioritaires ont été consignées avant toute modification.
- Le résolveur de la PR #151 était une brique expérimentale hors ligne, pas un moteur opérationnel. Voir `PROJECT_STATUS.md`, sections 50 à 52.

### 5. Corriger et renforcer le résolveur hors ligne — TERMINÉ (PR #154 fusionnée)

- La PR [#154](https://github.com/Snip693Zz/mma-agenda/pull/154) a renforcé la portée organisation × champ, le registre de confiance, les preuves d'absence officielle, la qualification de discipline, les redirections d'identité, la validation des entrées et le déterminisme.
- Le fichier dédié contient 72 fonctions de test ; les quatre contrôles CI de la tête finale de PR ont réussi.
- Les modifications restent confinées au moteur expérimental et à ses tests. Aucun collecteur de production, workflow, schéma, migration, donnée Supabase ou publication n'a été modifié.
- Le workflow `discovery-dry-run.yml` a été déclenché automatiquement par les commits de la branche et a effectué des requêtes HTTP GET de lecture. Les 22 exécutions sont terminées (12 succès, 10 échecs, aucune active) ; aucune écriture Supabase n'a été constatée. Voir `PROJECT_STATUS.md`, section 52.
- **Le résolveur reste hors ligne et expérimental.** Ne pas le raccorder aux collecteurs ou à Supabase sur la seule base de cette fusion.

### 6. Valider des échantillons réels et raccorder progressivement le résolveur au rapport pilote — TERMINÉ pour le raccordement en simulation (PR #161 fusionnée)

- **Réalisé par #156 :** un événement et un combat UFCalendar réels ont été traités par le véritable `collector/multisource_resolver.py` en simulation hors ligne ; voir `PROJECT_STATUS.md`, section 53.
- **Intégré à main par la PR #158 :** les 13 combats de l'événement UFC 3554 sont traités individuellement, avec 107 observations de champs (3 événement + 8 par combat). Les 53 tests UFCalendar et les contrôles généraux de PR, dont 8 tests navigateur, ont réussi avant fusion. Voir `PROJECT_STATUS.md`, section 54.
- **Intégré à main par la PR #159 :** l'adaptateur UFCalendar produit directement les observations `entity_relation` à partir des changements `fighter-merged` admissibles ; le rapport les expose globalement et dans le groupe de l'événement concerné. La PR #159 est fusionnée au commit `c275d2d`. Ses contrôles CI ont réussi : 56 tests UFCalendar, 15 tests du contrat commun, 30 tests de contrôle des migrations et 8 tests navigateur ; le déploiement Pages post-fusion a également réussi. Voir `PROJECT_STATUS.md`, section 55.
- **Intégré à main par la PR #160 :** `report.py` transmet automatiquement les seules observations relationnelles au résolveur commun en mode `simulation_only`. Le résultat complet est exposé dans `ufcalendar.entity_relation_resolution` et ajouté à chaque relation du groupe d'événement. La tête finale de PR a validé 59 tests UFCalendar et les contrôles généraux (30 migrations, 15 contrat commun, 8 navigateur, syntaxe et actionlint). Le déploiement Pages post-fusion a réussi.
- **Raccordement des valeurs de champs intégré par la PR #161 :** l'adaptateur construit les observations événement et combat à partir des données déjà collectées ; le rapport construit les enveloppes de couverture partielle et transmet ces observations au résolveur en simulation. Un test hors ligne réutilise la fixture réelle existante couvrant 1 événement, 13 combats et 107 champs. Une revue sémantique a corrigé la granularité des collectes, l'identifiant de collecte partagé, les identifiants d'observation uniques, les champs obligatoires de couverture et les localisateurs source. La PR a été fusionnée le 27 décembre au commit `27d849f90de4195f21171af8cc47029a10f3d4c4`.
- **Phase 0 — TERMINÉE (PR #163 fusionnée) :** le rapport UFCalendar est aligné sur le contrat commun pour `counters`, `local_entity_id`, l'unicité des identifiants de relation et la couverture explicite des champs demandés mais non observés. Les tests utilisent les fixtures déjà présentes, sans nouvel appel fournisseur.
- **Limite actuelle :** aucun registre d'identité persistant, aucune persistance des observations, aucun autre connecteur, aucune écriture Supabase et aucune publication secondaire ne sont raccordés.
- **Échantillons disponibles :** le dépôt ne contient pas de deuxième fixture complète événement/carte ; l'autre fixture réelle porte uniquement sur une fusion d'identité de combattant. Aucun nouvel appel fournisseur n'est prévu à ce stade.
- **Phases 1 à 3 — terminées en tests éphémères :** les contrats de collecte, d'observation, d'identité, de lignées et d'historique de résolution sont intégrés au dépôt et validés sur PostgreSQL 17 éphémère. Cela ne vaut pas déploiement Supabase hébergé ni validation PostgREST/Data API.
- Ne pas inférer de correspondance d'identité à partir d'un nom, d'une position, d'une paire de combattants ou d'un texte de section.
- Cette étape ne vaut pas autorisation de connecter le résolveur aux collecteurs, d'activer une collecte élargie, de persister des observations, d'écrire dans Supabase ou de publier.

### 7. Concevoir puis mettre en place la persistance — Phases 0 à 3 validées en local ; déploiement hébergé à préparer

- **Conception :** `ARCHITECTURE_COMMUNE.md`, section 19. Elle décrit le schéma privé, le registre append-only des collectes et observations, les identités canoniques, les lignées et les décisions de résolution historisées.
- **Phase 0 — terminée (PR #163 fusionnée) :** alignement du contrat d'observation et du rapport UFCalendar.
- **Phase 1 — terminée (PR #164 fusionnée) :** `source_collections`, `source_observations` et RPC de registre validés sur PostgreSQL 17 éphémère ; aucun déploiement hébergé.
- **Phase 2 — terminée (PR #165 fusionnée) :** `canonical_entities`, `identity_link_decisions`, `source_lineages` et vues courantes validés sur PostgreSQL 17 éphémère. Commit de fusion `f1d88b8f940e3f9b7d92624c3ddadf06962c293f`. Contrôles post-fusion agenda [52180920181](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180920181), collecteur [52180920209](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180920209) et Pages [52180918728](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180918728).
- **Phase 3 — intégrée (PR #166 fusionnée) :** historique des décisions par entité/champ, observations sélectionnées/alternatives, identité canonique vérifiée, cohérence champ/type, niveaux de fiabilité, indépendance démontrée pour chaque paire de sources et vues privées. Les tests négatifs couvrent les identités candidates, les observations d'un mauvais champ/type, plusieurs observations d'une seule source, les lignées globales contradictoires et les permissions. PostgreSQL 17 éphémère [run 52198716474](https://github.com/Snip693Zz/mma-agenda/actions/runs/52198716474) et vérification générale [run 52198716396](https://github.com/Snip693Zz/mma-agenda/actions/runs/52198716396) réussis. Fusion : commit `b3e9b876edcf5f59cd4466d44eba54642ae5cdd9`. Contrôles post-fusion [52201660363](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201660363), [52201660304](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201660304) et [52201658513](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201658513) réussis.
- **Adaptateur UFCalendar / résolveur — préparé hors ligne (PR #168 fusionnée) :** `sources/ufcalendar/persistence.py` convertit les observations vers le contrat SQL candidat, reconstruit le contexte d'identités vérifiées et prépare les décisions Phase 3. Le rapport transmet les observations de champs et relations au résolveur en simulation ; la casse des portées UFC/PFL est normalisée. Les 71 tests UFCalendar [52216854290](https://github.com/Snip693Zz/mma-agenda/actions/runs/52216854290), les contrôles collecteur/PostgreSQL [52216854279](https://github.com/Snip693Zz/mma-agenda/actions/runs/52216854279) et la vérification générale [52216854286](https://github.com/Snip693Zz/mma-agenda/actions/runs/52216854286) réussissent ; les contrôles post-fusion [52217002570](https://github.com/Snip693Zz/mma-agenda/actions/runs/52217002570) et [52217002563](https://github.com/Snip693Zz/mma-agenda/actions/runs/52217002563) réussissent aussi. **Limite :** aucune RPC, migration ou écriture Supabase hébergée ; aucune collecte réelle ni publication.

- **Durcissement du raccordement — PR #170 corrigée après audit :** rejeu Phase 1 strict, empreintes SHA-256 Phase 2/3, normalisation `ufcalendar_rest`/`organization_scope`, contrôle SQL de la source amont `same_origin`, RPC candidates avec vérifications de permissions, tests d'atomicité et de concurrence. Les workflows CI ont réussi sur la tête code/tests validée. La PR #170 a été fusionnée par squash le 28 décembre 2026 au commit `50c3e49822171313df491b5dc6c14655c8d1bf6a` ; aucun déploiement Supabase hébergé ni raccordement du client n'est réalisé. Voir `PROJECT_STATUS.md`, section 65.
- **PR #180 — lecteur PostgREST local :** le test CI utilise une base PostgreSQL 17 jetable et PostgREST v16.8 local ; il valide les RPC par HTTP, le rôle de service, le refus anonyme, la pagination et le contrôle d'origine. Aucun endpoint Supabase hébergé n'est testé et le lecteur n'est raccordé à aucun workflow.
- **Audit de production du 28 décembre :** 36 migrations distantes et locales correspondent exactement par version/nom ; 13 tables applicatives dans `public` ; schéma `private` absent ; aucun objet du registre commun. Les 5 scripts SQL sous `tests/postgres/` sont des tests avec fixtures et scénarios négatifs, pas des migrations à appliquer.
- Le projet Supabase de test était `INACTIVE` au contrôle du 27 décembre 2026. Ne pas le considérer comme un environnement isolé disponible ; ne pas créer de branche Supabase susceptible d'entraîner des coûts.
- **Étape suivante :** extraire le DDL et les RPC des scripts de test dans des migrations dédiées, puis répéter l'installation sur une base PostgreSQL 17 jetable reconstruite à partir des 36 migrations existantes. Vérifier les objets, ACL, RLS, fonctions, vues et PostgREST. Vérifier séparément la configuration Data API hébergée avant tout déploiement.
- Aucune migration Supabase hébergée, écriture métier, activation de configuration ou publication sans revue spécifique et autorisation explicite. Une réussite PostgreSQL éphémère ne vaut pas validation Data API Supabase.

#### État des migrations candidates au 28 décembre 2026

- La PR #182 prépare cinq migrations dédiées et ajoute un rejeu CI sur PostgreSQL 17 jetable, suivi d'un test PostgREST local contre ces migrations.
- Les contrôles CI de la tête de PR ont réussi : [collecteur/PostgreSQL 17](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570376) et [vérification générale](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570365). Le rejeu produit neuf tables privées et quatre vues ; trois tests PostgREST passent.
- Le rejeu utilise un shim de test pour une précondition UFC non versionnée avant la migration du 5 décembre et omet uniquement un bloc de test PFL historique dépendant d'une collecte réelle. La chaîne SQL historique n'est donc pas encore démontrée comme reproductible sans précondition externe.
- L'audit de provenance du 28 décembre est terminé : le code Python attend ce type depuis le commit du 14 novembre, la migration du 5 décembre le présuppose, mais aucune migration antérieure, proposition/rapport conservé ni trace de journal exploitable ne permet d'établir l'auteur, la date ou le mécanisme de l'ajout SQL. Une modification directe hors migration reste une hypothèse, pas un fait.
- Priorité avant tout déploiement : définir une stratégie de référence/reconstruction pour les environnements neufs qui rende la précondition explicite, sans réécrire l'historique appliqué ni inclure le shim test-only dans les migrations de production. Faire ensuite une revue finale des migrations candidates. La PR #182 était encore ouverte au moment de ce relevé historique ; elle a depuis été fusionnée. Aucune migration hébergée n'est autorisée par cette étape.

### 8. Préparer et tester la publication secondaire commune — après validation des étapes précédentes

- Le prévisualiseur secondaire commun titre/date est livré hors ligne (PR #176), son adaptateur d'identités vérifiées est livré (PR #177) et le parcours registre → résolveur → aperçu est couvert par tests synthétiques (PR #178). Ces éléments ne persistent et ne publient aucune donnée.
- L'audit Supabase du 28 décembre n'a trouvé aucun registre ni mapping canonique en production : le schéma `private` est absent. Les liens d'identité initiaux devront être constitués uniquement à partir de preuves historiques explicites et vérifiées, après déploiement contrôlé du registre ; ne jamais déduire un lien depuis un nom, une date, un lieu, un slug ou une position.
- Réutiliser autant que possible le mécanisme de propositions, contrôles, journalisation et publication existant.
- Permettre à une source secondaire crédible de compléter un champ officiel absent, y compris pour les quatre organisations historiques, sans écraser une valeur officielle actuelle.
- Afficher clairement les niveaux officiel, confirmé et secondaire à confirmer, ainsi que la provenance et les limites de couverture.
- Tester sur un environnement réellement isolé et vérifié, avec fixtures et données de test. Le projet Supabase de test actuellement inactif ne peut pas être présumé utilisable ; privilégier d'abord une répétition PostgreSQL 17 + PostgREST locaux.
- Garder toute nouvelle voie d'écriture ou de publication désactivée jusqu'à autorisation explicite.

### 9. Après validation complète d'UFCalendar : étendre progressivement la couverture des organisations et sources

**Cette section est différée jusqu'à la validation de la feuille de route [UFCalendar de bout en bout](ROADMAP_SECONDARY_SOURCES_UFCALENDAR.md).** Aucun connecteur secondaire supplémentaire ne doit être commencé avant que la collecte, la persistance, la résolution, les propositions, la publication automatique et l'enrichissement d'événements déjà publiés aient été vérifiés avec UFCalendar.

- UFCalendar : exploiter le pilote rapport seul comme base technique ; la PR #156 valide un premier échantillon réel réduit et la PR #158, fusionnée, étend le test à 13 combats. Une fixture de fusion réelle d'identité valide l'émission directe par l'adaptateur et sa propagation au rapport sur la tête de PR #159 (56 tests UFCalendar réussis) ; aucun nouvel appel API n'est requis. Qualifier progressivement les organisations et les données de discipline. Aucun nouvel appel API authentifié sans autorisation distincte.
- Next Fight : évaluer les flux ICS, UID, annulations, changements et indépendance.
- BoxeMag : réexaminer l'API WordPress, ses taxonomies, relations et données de discipline.
- Fight Forensics : poursuivre uniquement par le parcours fournisseur normal et selon les conditions d'accès annoncées ; crédit visible accepté par le propriétaire.
- Cito : piste non validée ; ne pas supposer sa couverture ou ses limites.
- Continuer à rechercher d'autres sources sérieuses, en évaluant leur apport réel, leur coût nul, leur stabilité et leur capacité à fournir des données exploitables.

### 10. Simplifier les collectes officielles sans régression

- UFC : comparer le flux JSON candidat au collecteur existant.
- PFL : comparer l'appel HTTP direct aux résultats Playwright.
- ARES : examiner les pages par compétition et l'extraction HTML.
- Hexagone MMA : vérifier l'API WordPress et les relations.
- Ne remplacer aucune méthode avant comparaison documentée, tests de non-régression, retour arrière possible et autorisation explicite.

## Garde-fous de pilotage

- Commencer les audits en lecture seule.
- Aucun service payant, abonnement, API payante ou crédit supplémentaire sans décision expresse.
- Ne jamais demander ni enregistrer de secrets, clés API ou mots de passe.
- Ne contourner aucune authentification, CAPTCHA, protection anti-automatisation, quota, limitation de débit ou blocage volontaire.
- Une donnée secondaire reste identifiée comme secondaire, même si elle provient d'une API structurée.
- Une donnée secondaire crédible ne doit pas être bloquée uniquement parce que l'officiel ne l'a pas encore publiée ; les contrôles d'identité, de discipline, de cohérence et d'intégrité restent obligatoires.
- Une discipline inconnue n'est jamais présumée MMA. Pour UFCalendar, la discipline effective du combat peut qualifier celui-ci au niveau secondaire même si elle est héritée de l'organisation ; l'origine doit alors rester explicitement indéterminée lorsque l'API ne permet pas de la distinguer. Voir `AI_CONTEXT.md` section 3.2.
- Préserver les données existantes ; aucune suppression ni fusion d'identité locale sans règle traçable et retour arrière.
- La fusion d'une PR, une migration de production, l'activation d'une publication et le lancement d'un workflow d'écriture sont des décisions distinctes.
- Toute première évolution de code doit être limitée, testable, réversible et accompagnée de critères d'arrêt.

## Repères historiques

- La PR #139 a livré le pilote UFCalendar REST en rapport seul ; elle est fusionnée sur `main`. Voir [PROJECT_STATUS.md](PROJECT_STATUS.md), section 40.
- La PR #156 a ajouté un test hors ligne du résolveur sur un échantillon UFCalendar réel réduit ; la PR #158, fusionnée, étend le test aux 13 combats de l'événement 3554. La PR #159 porte maintenant l'émission directe des relations d'identité dans le pilote et sa validation hors ligne ; elle reste ouverte jusqu'à réussite des nouveaux contrôles CI et décision du propriétaire. Voir [PROJECT_STATUS.md](PROJECT_STATUS.md), sections 53 à 55.
- L'audit transversal en lecture seule est clôturé et consigné dans [PROJECT_STATUS.md](PROJECT_STATUS.md), section 43.
- Le contrat commun d'observation v1.0-draft a été intégré par la PR #148 ; voir [PROJECT_STATUS.md](PROJECT_STATUS.md), section 49.
- La conception du résolveur a été validée et documentée dans `ARCHITECTURE_COMMUNE.md`, section 18 ; voir [PROJECT_STATUS.md](PROJECT_STATUS.md), section 50. L'audit de la première implémentation et son renforcement hors ligne sont terminés (PR #151 et #154) ; un premier test sur échantillon réel réduit a été ajouté par la PR #156. Voir [PROJECT_STATUS.md](PROJECT_STATUS.md), sections 52 et 53.
- L'architecture commune reste une proposition de conception : les adaptateurs, la résolution et la publication secondaire génériques ne sont pas considérés comme opérationnels tant qu'ils ne sont pas démontrés dans le code et les données.
- Les relevés anciens de volumes Supabase et les audits de schéma doivent être datés et revérifiés avant toute décision opérationnelle.


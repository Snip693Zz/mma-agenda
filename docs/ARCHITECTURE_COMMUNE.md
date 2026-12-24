# Architecture commune des sources et de la publication

Document créé le 24 décembre 2026 par une PR documentaire. Il consigne un audit en lecture seule, la décision du propriétaire du 24 décembre 2026 et une proposition de plan de construction. **Il ne décrit pas un système déjà développé.**

## 0. Statut et portée de ce document

- Ce document **ne remplace et ne supprime aucune décision historique**. Les règles durables restent dans [AI_CONTEXT.md](AI_CONTEXT.md), l'état courant dans [PROJECT_STATUS.md](PROJECT_STATUS.md), la feuille de route dans [ROADMAP.md](ROADMAP.md) et l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md).
- Il **précise une évolution** : la décision du propriétaire du 24 décembre 2026 (section 1) remplace, pour l'admissibilité des organisations, la règle du 21 décembre 2026 « uniquement les organisations exclusivement MMA », qui figure encore dans `AI_CONTEXT.md` (section 3.1) et dans `SOURCE_MANAGEMENT.md`. Ces deux documents n'ont **pas encore été mis à jour** (voir section 13). Tant qu'ils ne le sont pas, la décision du 24 décembre, consignée ici, prime sur la règle du 21 décembre pour l'admissibilité des organisations.
- Tout le reste des règles existantes reste en vigueur, notamment la règle prioritaire du 22 décembre 2026 (publication progressive, traitement champ par champ, titre et date obligatoires pour le calendrier public), la règle d'or d'automatisation et les limites d'autorisation.
- Chaque affirmation porte une qualification : **[Décision]** du propriétaire, **[Fait]** vérifié à la date indiquée, **[Déclaré]** rapporté par un compte rendu non revérifié, **[Proposition]** recommandation non validée, **[Hypothèse]** déduction non prouvée, **[Non vérifié]**.

## 1. Décision du propriétaire — 24 décembre 2026

- **[Décision]** Les organisations exclusivement MMA restent admissibles.
- **[Décision]** Les organisations multidisciplinaires deviennent également admissibles.
- **[Décision]** Dans la première phase, seuls leurs événements et combats MMA sont intégrés à la publication.
- **[Décision]** Les combats des autres disciplines pourront être activés ultérieurement.
- **[Décision]** Un combat de kickboxing, de bare-knuckle ou d'une autre discipline n'est jamais classé comme MMA. Une discipline inconnue n'est jamais devinée.
- **[Décision]** Les quatre organisations actuelles (UFC, PFL, ARES, Hexagone MMA) conservent leurs sources officielles et leurs mécanismes de collecte. UFCalendar ne les remplace pas et ne dégrade jamais leurs données officielles.
- **[Décision]** Le système doit résoudre automatiquement les anomalies et les changements ordinaires (remplacement d'adversaire, annulation, rétablissement, fusion d'identité) sans exiger une correction manuelle du propriétaire.

Cette décision ne donne **aucune autorisation** de modifier le code, les workflows, Supabase, les secrets ou les publications. Chaque étape de construction exige une autorisation distincte (section 10).

### Rôle d’UFCalendar

- **[Décision]** UFC, PFL, ARES et Hexagone MMA conservent leurs collectes et sources officielles actuelles. UFCalendar ne les remplace pas : il sert uniquement de contrôle secondaire et de signalement des divergences. Il ne complète ni ne modifie leurs données officielles et ne déclenche aucune publication concurrente.
- **[Décision]** La priorité du pilote est d’intégrer des organisations supplémentaires en tant que source secondaire, non officielle. Pour ces organisations supplémentaires, UFCalendar peut fournir les données secondaires nécessaires à leur intégration et à leur publication, selon les règles de provenance et de fiabilité. Tout signal de divergence concernant une organisation historique conserve sa provenance secondaire.

## 2. Organisation, événement, combat, discipline

Quatre notions distinctes, qui ne doivent pas être confondues.

- **Organisation** : la promotion (UFC, PFL, OKTAGON, BKFC, etc.). Elle peut être exclusivement MMA ou multidisciplinaire. Son admissibilité est décidée par le propriétaire.
- **Événement** : une soirée, avec un titre, une date et éventuellement un lieu. Il peut contenir des combats de plusieurs disciplines.
- **Combat** : une rencontre entre deux combattants au sein d'une carte.
- **Discipline** : le sport pratiqué (par exemple `mma`, `bare-knuckle-boxing`). Elle se porte à trois niveaux indépendants : organisation, événement et combat.

Principes proposés (**[Proposition]**, non validés) :

- Conserver, pour chaque niveau, la **valeur d'origine** fournie par la source (texte non transformé), sa provenance et sa date, sans liste fermée de disciplines : toute nouvelle valeur doit être acceptée sans refonte.
- Distinguer la valeur d'origine d'une éventuelle **valeur normalisée** (par exemple correspondance explicite `mma`). Une correspondance n'est établie que lorsque la signification est certaine ; sinon la discipline reste « inconnue ».
- **[Proposition — décision à confirmer]** Un événement multidisciplinaire peut être affiché s’il comporte au moins un combat identifié comme MMA et respecte les critères généraux de publication, notamment un titre et une date exploitables.
- En première phase, seuls les combats explicitement identifiés comme MMA sont publiés. Les autres disciplines et les disciplines inconnues restent dans le suivi technique et ne sont pas publiées comme MMA.
- MMA Agenda ne devine jamais la discipline d’un combat à partir de celle de l’organisation ou de l’événement. UFCalendar documente un héritage de la discipline de l’organisation lorsqu’aucune discipline propre au combat n’est renseignée (voir section 3.4). Cet héritage documenté n’est pas une déduction de MMA Agenda : son éventuel usage doit être examiné, tracé, testé et validé au préalable, en distinguant la discipline propre au combat de la valeur héritée. Il n’est pas activé à ce stade. Sans règle validée, une discipline inconnue n’est pas publiée comme MMA.

## 3. État vérifié au 24 décembre 2026

### 3.1 GitHub

- **[Fait]** `main` était au commit `2a297a41dc51811a30e79b94287ef0bc80f39c0b` (PR #140, « rendre le workflow UFCalendar déclenchable manuellement »), précédé de `dae3a01d` (documentation du 23 décembre).
- **[Fait]** Une seule PR était ouverte avant cette PR documentaire : la PR #139 (pilote UFCalendar en rapport seul), tête `f8622843e22e1d55b10adc3333ca4918a12f27e4`, non fusionnée, en retard d'un commit sur `main`. Ses contrôles `tests`, `browser` (deux) et `report` étaient en succès sur ce commit. Un contrôle réussi ne prouve pas un déploiement public.
- **[Fait]** La PR #140 a ajouté `.github/workflows/ufcalendar-report.yml` sur `main`, fichier que la PR #139 ajoute aussi. Un conflit à la fusion n'a **pas** été vérifié. Ce workflow lance des tests situés dans `sources/ufcalendar/`, dossier présent seulement dans la PR #139.
- **[Fait]** Des corrections locales du pilote existaient dans l'environnement de travail de l'IA (70 tests locaux réussis). Elles **ne sont pas sur GitHub** et ne sont donc pas intégrées.
- **[Déclaré]** Le premier lancement réel du workflow de rapport (4 appels sur 4) a montré 29 événements dans le flux, 10 événements UFC retenus, 14 changements regroupés sur 4 événements, 2 cartes récupérées et une divergence réelle sur la carte d'UFC 337 (même combattante, adversaires différents). Le rapport JSON n'a pas été relu par l'auteur de ce document.

### 3.2 Collecteur commun et pilote

- **[Fait]** `collector/v2.py` limite les titres retenus à l'expression `\b(UFC|PFL|ARES|HEXAGONE)\b` (`PROMOTIONS`). `refine()` produit un rapport en mode `dry_run` avec `database_writes: False`. Le rapprochement par numéro d'événement (`matches()`) ne prévoit que UFC, ARES et Hexagone.
- **[Fait]** Le pilote UFCalendar (PR #139) n'accepte que `ufc` et `pfl`, exclut `bkfc` et `rizin`, laisse `oktagon` et `ksw` en attente, et préfixe le titre avec le nom de l'organisation pour passer le filtre ci-dessus.
- **[Fait]** Les structures réelles des statuts de combat, des champs `before`/`after` et des fusions de combattants ne sont pas établies sur des données réelles conservées dans le dépôt. Les parseurs du pilote conservent les valeurs brutes et signalent ce qu'ils ne comprennent pas.

### 3.3 Supabase (lecture seule, projet de production `mma-agenda`)

- **[Fait]** `events` : identifiant texte (`id`), organisation (`org`), titre, date, lieu, `official` (booléen), URL, `extra` (JSON libre). Aucune colonne de discipline ni d'identifiant fournisseur. Relevé : 19 événements.
- **[Fait]** `event_cards` : clé `(event_id, position)`, avec `level` (`official`, `confirmed` ou `secondary`), `source`, `extra` (JSON) et `is_active`. Relevé : 36 cartes.
- **[Fait]** `fights` : clé `(event_id, card_position, position)` avec seulement `fighter_a` et `fighter_b` (texte). Aucun identifiant fournisseur, aucune discipline, aucun statut. Relevé : 188 combats.
- **[Fait]** `fighters` : clé primaire = nom du combattant (texte) ; fiches de palmarès, pas la liste de tous les participants.
- **[Fait]** `proposals` : `source_kind` accepte `official` ou `secondary`, mais les 389 propositions relevées sont toutes `official`. Types : `create_event`, `add_fight`, `update_event`, `review_discrepancy`, `watch_only`, `card_update`. Statuts : `pending`, `auto_publishable`, `published`, `rejected`, `blocked`.
- **[Fait]** Les fonctions de publication sont propres à une organisation (`publish_ufc_*`, `publish_pfl_*`) ; les politiques `create_event_policy` et `publication_policy` ne contiennent chacune qu'une ligne (PFL). Les quatre politiques UFC (`add_fights_v1`, `create_event_v1`, `card_update_v1`, `update_event_v1`) étaient activées ; la politique PFL de rafraîchissement de cartes était désactivée. Ces valeurs décrivent la base à la date du relevé et ne prouvent pas qu'une publication a eu lieu.
- **[Fait]** Il n'existe **aucune voie générique de publication secondaire** : elle est à construire.
- **[Fait]** Dans `events`, 9 événements UFC sont à `official = false`, ainsi que les événements ARES et Hexagone. La cause n'a pas été examinée. **[Non vérifié]**
- **[Non vérifié]** Les droits d'exécution effectifs de toutes les fonctions, l'historique complet des migrations et l'état réel de la publication sur le site public n'ont pas été revérifiés dans cet audit.

### 3.4 API UFCalendar (documentation consultée le 24 décembre 2026, sans appel à l'API)

- **[Fait]** L'OpenAPI servie à `https://api.ufcalendar.com/openapi.json` porte `info.version = "1.0.0"`. Elle documente `/v1/orgs`, `/v1/orgs/{slug}`, `/v1/events`, `/v1/events/{idOrSlug}`, `/v1/events/{idOrSlug}/changes`, `/v1/fights/{id}`, les combattants, classements, diffusion, recherche, flux ICS, webhooks, `/v1/bulk/{kind}` et `/v1/usage`.
- **[Fait]** Cette OpenAPI documente `sport` sur l'organisation (`mma`, `bare-knuckle-boxing`), sur chaque événement et sur chaque entrée de carte, et précise que la discipline d'un combat est celle du combat, à défaut celle de l'organisation. Les organisations « lancées » listées dans le paramètre `org` sont `ufc`, `pfl`, `oktagon` et `bkfc`. ONE, KSW, RIZIN et ACA y sont décrites comme « staged » (disponibles lorsqu'elles atteignent le seuil de fiabilité).
- **[Fait]** Pagination par curseur (limite de 1 à 100, 25 par défaut), identifiants numériques et slugs, redirections 308 depuis les anciens slugs, statuts d'événement `announced`, `scheduled`, `live`, `completed`, `cancelled`, en-têtes `X-RateLimit-Limit/-Remaining/-Reset` et `Retry-After`, et `/v1/usage` (appel comptabilisé).
- **[Non vérifié]** Aucun ETag n'est documenté ; le champ `updated_at` d'un événement ne figure pas dans l'exemple de la documentation. Sa présence doit être établie sur une réponse réelle avant de s'en servir pour départager des sources.
- **[Fait]** La page publique `https://www.ufcalendar.com/developers` annonce un plan gratuit de **100 requêtes par mois, 10 par minute**, sans carte, sans expiration, une clé. Elle annonce aussi la couverture UFC, PFL, OKTAGON, BKFC, RIZIN et KSW dans un tableau comparatif, tout en précisant que ONE, KSW, Cage Warriors et ACA sont « suivies » et rejoignent l'API lorsqu'elles atteignent le seuil de fiabilité. Ces affirmations se contredisent partiellement pour RIZIN et KSW. **[Non vérifié]** : l'état réel de leur disponibilité dans l'API.
- **[Fait]** Les webhooks sont réservés aux plans Pro et supérieurs ; ils ne sont pas disponibles sur le plan gratuit.

### 3.5 Vérification de `/v1/changes` — contradiction et état des preuves

Deux constats semblaient s'opposer : l'audit du 24 décembre indiquait que `/v1/changes` n'est pas présente dans l'OpenAPI, tandis qu'une vérification indépendante antérieure l'avait retrouvée dans une version 1.8.1.

Preuves réunies le 24 décembre 2026 :

- **[Fait]** Le document OpenAPI servi à l'adresse indiquée ci-dessus (`info.version = "1.0.0"`) ne contient ni `/v1/changes` ni `/v1/coverage`. Il ne contient que `/v1/events/{idOrSlug}/changes`.
- **[Fait]** La page publique `https://www.ufcalendar.com/developers` documente `GET /v1/changes` (« chaque changement de carte, tous événements confondus, dans un seul flux, du plus récent au plus ancien ») et `GET /v1/plans` (sans clé).
- **[Déclaré]** Le pilote a reçu des changements réels lors de son premier lancement (14 changements), ce qui est cohérent avec l'existence d'une ressource globale.
- **[Non vérifié]** Aucune copie d'une OpenAPI en version 1.8.1 n'a pu être consultée. La version `1.0.0` du document servi peut être un document ancien, un document limité à une partie de l'API, ou une copie différente de celle de la vérification indépendante.

Conclusion prudente : `/v1/changes` est **documentée par la page développeurs officielle** et son existence est cohérente avec l'exécution réelle du pilote, mais elle est **absente de l'OpenAPI actuellement servie**. Cette contradiction entre deux supports de documentation d'un même fournisseur n'est pas résolue. Pour la trancher complètement, il faudrait soit l'adresse ou l'empreinte de l'OpenAPI 1.8.1, soit un appel réel autorisé. Les structures de réponse (`kind`, `before`, `after`, `observed_at`) restent à valider sur des réponses réelles. `/v1/coverage` n'a été retrouvée dans aucun des deux supports consultés.

## 4. Architecture cible (proposition, non développée)

**[Proposition]** Chaîne unique, commune à toutes les sources :

1. **Sources** : sources officielles (UFC, PFL, ARES, Hexagone) et sources secondaires (UFCalendar en premier).
2. **Connecteurs** : un connecteur par source, qui ne fait que lire et produire des observations brutes. Les collecteurs officiels existants restent inchangés.
3. **Normalisation et identification** : format commun d'observation (organisation, événement, combat, combattants, disciplines d'origine, identifiants externes, dates, provenance) et identification de l'entité locale correspondante.
4. **Observations et provenance** : conservation de chaque valeur observée avec sa source, sa nature (officielle ou secondaire), son niveau de fiabilité, la date de mise à jour de la source lorsqu'elle existe, la date de collecte et l'historique.
5. **Résolution automatique** : choix de la valeur retenue champ par champ selon les règles de priorité d'`AI_CONTEXT.md` (officiel prioritaire ; pour UFCalendar, complément des champs manquants réservé aux organisations supplémentaires, contrôle seul pour les quatre historiques), traitement automatique des changements ordinaires et conservation des divergences.
6. **Règles de publication** : prérequis titre exploitable et date exploitable, discipline autorisée (MMA en première phase), niveau de fiabilité affiché, aucune requalification d'un champ par un autre.
7. **Supabase** : écriture par des fonctions contrôlées, avec journal.
8. **Site** : affichage de la provenance et du niveau de fiabilité ; JSON de secours cohérent.

Contraintes : préserver les collectes officielles, ne pas créer de chaîne isolée propre à UFCalendar, éviter les développements spécifiques à une organisation, rester gratuit et maintenable par un propriétaire non développeur. Aucune étape de cette architecture n'est réalisée à ce jour, à l'exception du pilote en rapport seul.

## 5. Identité et stabilité des identifiants

- **[Fait]** Les identifiants locaux actuels sont : événements = texte libre (`events.id`), cartes = `(event_id, position)`, combats = `(event_id, card_position, position)`, combattants = nom (clé primaire de `fighters`), organisations = texte (`org`).
- **[Hypothèse]** Une clé de combat fondée sur la position est fragile : un changement d'ordre, un ajout, un retrait ou un remplacement d'adversaire peut décaler ou dupliquer des combats. Une clé de combattant fondée sur le nom est fragile face aux variantes d'écriture, aux homonymes et aux fusions d'identité.
- **[Fait]** UFCalendar fournit des identifiants numériques d'événement, de combat (`/v1/fights/{id}`) et de combattant, ainsi que des slugs susceptibles de changer (redirections 308).
- **[Proposition]** Les identifiants externes stables du fournisseur servent de **clés de correspondance** vers les entités locales, **sans modifier les identifiants locaux existants**. Le slug n'est jamais une clé durable.
- **[Proposition]** Un changement de position ne doit pas créer un nouveau combat lorsque l'identifiant externe du combat est le même ; un remplacement d'adversaire est une modification du combat et non un nouveau combat lorsque les sources l'indiquent ainsi.
- **[Proposition]** Une fusion d'identités de combattants constatée par la source est traitée comme une **observation** qui rattache deux identifiants externes. Elle ne fusionne aucune fiche locale sans règle explicite et sans historique de retour arrière. Une correspondance établie uniquement par le nom n'est jamais considérée comme suffisante.
- **[Non vérifié]** La structure réelle des changements de fusion de combattants n'est pas établie sur des données réelles : elle doit l'être avant toute règle automatique.

## 6. Provenance, fiabilité et résolution

- **[Décision]** (règles du 22 décembre 2026, rappelées) Chaque champ est traité indépendamment, avec sa valeur, sa source, sa nature officielle ou secondaire, son niveau de fiabilité, ses dates et son historique ; l'officiel prime sur le secondaire pour le champ qu'il documente ; une donnée secondaire n'est jamais présentée comme officielle. Pour UFCalendar, le complément de champs manquants est réservé aux organisations supplémentaires intégrées par cette source, sans dégrader une valeur officielle. Pour UFC, PFL, ARES et Hexagone MMA, UFCalendar sert uniquement au contrôle secondaire et au signalement des divergences : aucun complément, aucune modification des données officielles, aucune publication concurrente.
- **[Décision]** Pour départager plusieurs données secondaires, utiliser la date réelle de mise à jour de la source lorsqu'elle est disponible, et non uniquement la date de récupération.
- **[Fait]** Le schéma actuel conserve un niveau de fiabilité par carte (`event_cards.level`) et une provenance libre dans les champs JSON `extra`, mais pas de provenance structurée par champ ni d'historique par champ dans les tables métier. Le journal de publication (`publication_log`) enregistre les opérations publiées.
- **[Proposition]** Résoudre automatiquement : ajout et retrait de combat, remplacement d'adversaire, annulation et rétablissement, déplacement d'ordre, changement de date ou de lieu et changement de slug. Pour un changement incomplet ou ambigu, déclencher les récupérations complémentaires pertinentes (carte complète) dans la limite du quota.
- **[Proposition]** En cas d'ambiguïté persistante, ne pas inventer de résolution : conserver l'incertitude dans le suivi technique, continuer à traiter les autres données et réessayer à la collecte suivante. Une anomalie sur un combat ou un champ ne doit pas empêcher la publication des autres données fiables.

## 7. Publication

- **[Décision]** Un événement peut être publié dès qu'il a un titre exploitable et une date exploitable ; les autres champs sont enrichis indépendamment.
- **[Fait]** Aujourd'hui, la publication est assurée par des fonctions et politiques spécifiques à UFC et PFL. Aucune proposition secondaire n'existe dans la base.
- **[Proposition]** Intégrer les données secondaires dans le **mécanisme de publication commun** (propositions → contrôles → fonction de publication → journal), avec `source_kind = secondary`, sans chaîne propre à UFCalendar. La voie secondaire est désactivée par défaut et activée organisation par organisation, uniquement après autorisation.
- **[Proposition]** UFCalendar peut fournir les données secondaires nécessaires à l’intégration et à la publication des organisations supplémentaires, selon les règles de provenance et de fiabilité, sans remplacer de champ officiel existant. Pour UFC, PFL, ARES et Hexagone MMA, ses données servent uniquement au contrôle secondaire et au signalement des divergences : elles ne complètent ni ne modifient les données officielles et ne déclenchent aucune publication concurrente. Les cartes officielles existantes ne sont ni remplacées ni désactivées par une source secondaire.
- **[Hypothèse]** Risques de régression pour UFC, PFL, ARES et Hexagone : modification de `PROMOTIONS` ou de `refine()`, d'un rapprochement par titre, ou d'une fonction de publication existante ; création d'un événement en doublon d'un événement officiel ; écrasement d'une carte officielle. Des tests de non-régression sur les quatre organisations sont une condition préalable.
- **[Non vérifié]** Le code du site et l'export de secours n'ont pas été examinés pour savoir comment ils traiteraient une organisation ou une discipline nouvelles.

## 8. Supabase : existant, réutilisable, manquant

Aucune migration n'est proposée à exécuter par ce document.

- **Réutilisable** **[Fait]** : `proposals.source_kind = secondary`, `event_cards.level = secondary`, les colonnes JSON `extra`, le journal de publication, le principe des politiques désactivées par défaut.
- **Manquant** **[Fait]** : discipline à chaque niveau, identifiants fournisseur (événement, combat, combattant), historique des slugs, provenance structurée par champ, statut de combat, voie générique de publication secondaire.
- **Options à étudier** **[Proposition], non validées** : (a) tables annexes de correspondance (par exemple pour les sources d'événements et les attributs de combats) ; (b) colonnes supplémentaires dans les tables existantes ; (c) usage des colonnes JSON existantes. Les noms de tables `event_sources` et `fight_attributes` évoqués précédemment sont des hypothèses de travail, pas une architecture validée.
- **Risques** **[Hypothèse]** : migration touchant des tables en production, perte de correspondances si les clés de combats changent, incohérence entre le JSON de secours et la base, complexité d'un retour arrière.

## 9. Collecte et quota

- **[Fait]** Plan gratuit annoncé : 100 requêtes par mois, 10 par minute. L'OpenAPI mentionne aussi un essai gratuit d'un jour de 100 requêtes : la différence n'est pas expliquée.
- **[Déclaré]** Le pilote plafonne chaque exécution à 4 appels ; ce plafond est local et ne limite pas le quota mensuel.
- **[Hypothèse]** Une collecte hebdomadaire de quatre organisations avec détail de cartes pourrait consommer de l'ordre de 60 à 100 appels par mois : à la limite du quota. Une ressource globale de changements, si elle est confirmée, pourrait réduire le nombre d'appels. Aucun de ces chiffres n'est mesuré.
- **[Proposition]** Prévoir une collecte hebdomadaire, des détails de cartes limités aux événements modifiés ou nouveaux, la lecture de `/v1/usage` pour connaître le quota restant, et aucun nouvel appel réel sans annonce préalable du nombre d'appels, de leur utilité et du quota restant connu.
- **[Déclaré]** D’après les conditions UFCalendar précédemment examinées, celles-ci autorisent notamment l’affichage de faits sur son propre site ou application, ainsi que le stockage, la normalisation et la combinaison des données avec d’autres sources. Elles interdisent notamment une API publique donnant accès aux données UFCalendar, la distribution de jeux de données ou de dumps téléchargeables et un flux ou produit dont la valeur principale serait l’accès à ces données.
- **[Non vérifié]** Aucune nouvelle vérification juridique n’a été effectuée. Revérifier les conditions applicables avant toute évolution importante de l’usage, notamment avant d’étendre un export ou une diffusion.

## 10. Plan de construction progressif (proposition)

Chaque étape est courte, vérifiable et réversible, et exige une autorisation distincte. Aucune n'est engagée.

1. **Consigner les décisions** : cette PR documentaire, puis la mise à jour des documents existants concernés (section 13).
2. **Consolider le pilote UFCalendar** : examiner les corrections locales, les transmettre à la PR #139 sur autorisation, traiter le conflit éventuel de workflow avec `main`, puis décider de la fusion.
3. **Obtenir des fixtures réelles** (carte avec statuts de combat, changement de combat, fusion de combattants, changement d'horaire) avec un nombre d'appels annoncé à l'avance.
4. **Définir le format commun d'observation** et le valider en lecture seule sur les données UFC et PFL actuelles, sans toucher aux collecteurs officiels.
5. **Fiabiliser l'identité et la résolution** : correspondances par identifiant externe, traitement automatique des changements ordinaires, tests dédiés.
6. **Déterminer les adaptations Supabase** minimales, avec plan de retour arrière et tests sur une base temporaire ; migration seulement après autorisation.
7. **Construire la voie de publication secondaire commune**, désactivée par défaut ; l'activer d'abord pour le MMA d'une organisation unique ; valider la publication de bout en bout, y compris le rendu public.
8. **Étendre aux organisations multidisciplinaires** en ne publiant que le MMA ; préparer l'activation des autres disciplines.

## 11. Stratégie de validation

Distinguer clairement : tests unitaires ; tests d'intégration ; tests sur fixtures réelles ; validation API réelle ; validation de la publication sur le site. Un test synthétique réussi n'est jamais présenté comme une validation sur données réelles. Cas à couvrir au minimum : organisation exclusivement MMA et multidisciplinaire ; événement multi-disciplines ; combat dont la discipline diffère de celle de l'organisation ; ajout, annulation et rétablissement d'un combat ; remplacement d'un combattant ; fusion d'identités ; changement de date, de lieu et de slug ; événement déjà présent ; secondaire complétant l'officiel ; secondaires contradictoires ; carte incomplète ; erreur isolée sans blocage des autres données ; dépassement du plafond de cartes ; non-régression des quatre organisations officielles.

## 12. Risques, dépendances et décisions ouvertes

Risques, par priorité (**[Hypothèse]** sauf mention contraire) :

1. Régression des collectes ou publications officielles lors de toute évolution du collecteur commun ou des fonctions de publication.
2. Doublons ou écrasement de données officielles par une source secondaire.
3. Clés de combats fondées sur la position et clés de combattants fondées sur le nom, fragiles face aux changements de cartes et aux fusions d'identités.
4. Discipline mal attribuée (un combat non MMA publié comme MMA).
5. Quota gratuit insuffisant pour une collecte étendue.
6. Conformité d’un nouvel usage aux conditions applicables à revérifier (section 9) **[Non vérifié]**.
7. Contradictions de documentation chez le fournisseur (`/v1/changes`, couverture RIZIN et KSW) **[Fait]**.

Dépendances : fixtures réelles, autorisations distinctes (GitHub, Supabase, workflows, appels réels), tests de non-régression, décision sur le stockage des disciplines.

Décisions encore ouvertes (à trancher par le propriétaire) :

- Confirmer la règle proposée en section 2 pour l’affichage des événements multidisciplinaires. Une discipline inconnue n’est pas présumée MMA.
- Quelles organisations supplémentaires sont admises en premier (OKTAGON, BKFC, RIZIN, KSW), et dans quel ordre ?
- Choix du stockage des disciplines et des identifiants externes (section 8).
- Traitement de la PR #139 (mise à jour, conflit de workflow, fusion).

## 13. Mises à jour à faire dans les documents existants

Cette PR n'ajoute que le présent document. **Aucun lien ni aucune modification n'a été ajouté dans les documents existants**, car l'outil d'écriture exige de réécrire un fichier entier et leur contenu complet n'a pas pu être lu (lecture tronquée). Restent à faire, par une méthode permettant une modification ciblée et sur autorisation :

- `AI_CONTEXT.md` : remplacer l'admissibilité de la section 3.1 par la décision du 24 décembre 2026, ajouter la distinction organisation, événement, combat, discipline et un lien vers ce document.
- `SOURCE_MANAGEMENT.md` : mettre à jour les règles d'admissibilité des organisations et ajouter la gestion des disciplines.
- `PROJECT_STATUS.md` : consigner la décision du 24 décembre, l'état réel du pilote, l'état de la PR #139 et le point de reprise.
- `ROADMAP.md` : ajouter les étapes de la section 10.
- `CHANTIER_SOURCES_SECONDAIRES.md` : mentionner l'évolution des organisations admissibles et la vérification de `/v1/changes`.

## 14. Limites de l'audit du 24 décembre 2026

`ROADMAP.md` n'a pas été lu ; `SOURCE_MANAGEMENT.md` n'a été vu que par extraits ; `AI_CONTEXT.md` et `PROJECT_STATUS.md` ont été lus partiellement (lecture tronquée). Le code des collecteurs ARES et Hexagone, les workflows quotidiens, le code du site et l'export de secours n'ont pas été examinés en détail. Aucun appel à l'API UFCalendar n'a été effectué. La publication effective sur le site public n'a pas été vérifiée. Ce document doit être revu à chaque étape de construction.

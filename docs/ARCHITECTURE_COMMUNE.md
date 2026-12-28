# Architecture commune des sources et de la publication

Document créé le 24 décembre 2026 par une PR documentaire. Il consigne un audit en lecture seule, la décision du propriétaire du 24 décembre 2026 et une proposition de plan de construction. **Il distingue la conception cible des fonctions effectivement intégrées ; l'état implémenté est daté dans la section 10 et dans `PROJECT_STATUS.md`.**

## 0. Statut et portée de ce document

- Ce document **ne remplace et ne supprime aucune décision historique**. Les règles durables restent dans [AI_CONTEXT.md](AI_CONTEXT.md), l'état courant dans [PROJECT_STATUS.md](PROJECT_STATUS.md), la feuille de route dans [ROADMAP.md](ROADMAP.md) et l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md).
- La règle historique du 21 décembre 2026 limitant le projet aux organisations exclusivement MMA a été remplacée par les décisions du 24 et du 26 décembre, désormais consolidées dans `AI_CONTEXT.md`, `PROJECT_STATUS.md`, `ROADMAP.md` et `SOURCE_MANAGEMENT.md`. Les organisations multidisciplinaires sont admissibles ; la discipline de l'organisation, de l'événement et de chaque combat doit être distinguée.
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

- **[Décision]** UFC, PFL, ARES et Hexagone MMA conservent leurs collectes officielles historiques. L'ajout de sources secondaires ne doit ni remplacer ni dégrader ces pipelines.
- **[Décision complémentaire du 26 décembre]** Cette protection ne constitue pas une interdiction générale d'enrichissement secondaire des quatre organisations historiques. Une source secondaire admissible peut compléter un champ absent ou inexploitable, y compris pour ces organisations, avec sa provenance et son niveau de fiabilité visibles ; une valeur officielle pertinente et actuelle reste prioritaire sur le même champ.
- **[Décision]** UFCalendar est actuellement livré uniquement en mode rapport pour UFC/PFL. Ce périmètre technique limité ne définit pas la couverture cible du projet. Les autres organisations peuvent être évaluées et ajoutées progressivement après qualification ; toute alimentation persistée et toute publication nécessitent une voie commune testée et une autorisation distincte.

## 2. Organisation, événement, combat, discipline

Quatre notions distinctes, qui ne doivent pas être confondues.

- **Organisation** : la promotion (UFC, PFL, OKTAGON, BKFC, etc.). Elle peut être exclusivement MMA ou multidisciplinaire. Son admissibilité est décidée par le propriétaire.
- **Événement** : une soirée, avec un titre, une date et éventuellement un lieu. Il peut contenir des combats de plusieurs disciplines.
- **Combat** : une rencontre entre deux combattants au sein d'une carte.
- **Discipline** : le sport pratiqué (par exemple `mma`, `bare-knuckle-boxing`). Elle se porte à trois niveaux indépendants : organisation, événement et combat.

Principes proposés (**[Proposition]**, non validés) :

- Conserver, pour chaque niveau, la **valeur d'origine** fournie par la source (texte non transformé), sa provenance et sa date, sans liste fermée de disciplines : toute nouvelle valeur doit être acceptée sans refonte.
- Distinguer la valeur d'origine d'une éventuelle **valeur normalisée** (par exemple correspondance explicite `mma`). Une correspondance n'est établie que lorsque la signification est certaine ; sinon la discipline reste « inconnue ».
- **[Décision du propriétaire — 26 décembre 2026]** Pour l’affichage d’un événement dans le calendrier public, seuls un titre exploitable et une date exploitable sont obligatoires. La présence d’un combat MMA identifié n’est pas un prérequis : un événement mixte ou dont la carte est inconnue peut être affiché. La discipline est qualifiée séparément pour chaque combat ; seuls les combats qualifiés MMA sont présentés comme tels. Cette décision remplace toute formulation antérieure contraire.
- En première phase, seuls les combats qualifiés MMA selon les règles validées pour leur source sont inclus comme combats MMA. Cette qualification ne nécessite pas toujours un champ explicitement propre au combat : pour UFCalendar, la discipline effective documentée peut être utilisée comme information secondaire, en conservant séparément l'origine explicite, héritée ou indéterminée (section 16.3). Une discipline inconnue n'est jamais assimilée au MMA.
- MMA Agenda ne déduit jamais la discipline d’un combat de la seule discipline de l’organisation ou de l’événement. La règle particulière déjà décidée pour UFCalendar est décrite en section 16.3 : la discipline effective documentée peut qualifier le combat comme information secondaire, tout en conservant séparément l’origine explicite, héritée ou indéterminée. Une discipline inconnue n’est jamais publiée comme MMA.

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
5. **Résolution automatique** : choix de la valeur retenue champ par champ selon les règles de priorité d'`AI_CONTEXT.md` : l'officiel est prioritaire pour le champ qu'il documente ; une source secondaire admissible peut compléter un champ absent, y compris pour les quatre organisations historiques, sans écraser une valeur officielle actuelle. Traiter les changements ordinaires et conserver les divergences.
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

- **[Décision]** Chaque champ est traité indépendamment, avec sa valeur, sa source, sa nature officielle ou secondaire, son niveau de fiabilité, ses dates et son historique. L'officiel prime sur le secondaire pour le champ qu'il documente ; une source secondaire admissible peut compléter un champ absent, y compris pour UFC, PFL, ARES et Hexagone MMA, sans remplacer une valeur officielle pertinente et actuelle. Une donnée secondaire n'est jamais présentée comme officielle. Le pilote UFCalendar actuel reste toutefois limité au rapport seul et ne réalise aucun complément persistant.
- **[Décision]** Pour départager plusieurs données secondaires, utiliser la date réelle de mise à jour de la source lorsqu'elle est disponible, et non uniquement la date de récupération.
- **[Fait]** Le schéma actuel conserve un niveau de fiabilité par carte (`event_cards.level`) et une provenance libre dans les champs JSON `extra`, mais pas de provenance structurée par champ ni d'historique par champ dans les tables métier. Le journal de publication (`publication_log`) enregistre les opérations publiées.
- **[Proposition]** Résoudre automatiquement : ajout et retrait de combat, remplacement d'adversaire, annulation et rétablissement, déplacement d'ordre, changement de date ou de lieu et changement de slug. Pour un changement incomplet ou ambigu, déclencher les récupérations complémentaires pertinentes (carte complète) dans la limite du quota.
- **[Proposition]** En cas d'ambiguïté persistante, ne pas inventer de résolution : conserver l'incertitude dans le suivi technique, continuer à traiter les autres données et réessayer à la collecte suivante. Une anomalie sur un combat ou un champ ne doit pas empêcher la publication des autres données fiables.

## 7. Publication

- **[Décision]** Un événement peut être publié dès qu'il a un titre exploitable et une date exploitable ; les autres champs sont enrichis indépendamment.
- **[Fait]** Aujourd'hui, la publication est assurée par des fonctions et politiques spécifiques à UFC et PFL. Aucune proposition secondaire n'existe dans la base.
- **[Proposition]** Intégrer les données secondaires dans le **mécanisme de publication commun** (propositions → contrôles → fonction de publication → journal), avec `source_kind = secondary`, sans chaîne propre à UFCalendar. La voie secondaire est désactivée par défaut et activée organisation par organisation, uniquement après autorisation.
- **[Proposition]** Les sources secondaires retenues, dont UFCalendar lorsque son intégration sera étendue au-delà du rapport actuel, peuvent alimenter la voie commune pour toute organisation couverte. Elles peuvent compléter les champs absents, y compris pour UFC, PFL, ARES et Hexagone MMA, sans remplacer les champs officiels actuels. Les cartes et données officielles existantes ne sont ni remplacées ni désactivées par une source secondaire.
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

## 10. Plan de construction progressif — état après intégration du pilote UFCalendar (27 décembre 2026)

Chaque étape est courte, vérifiable et réversible. Une validation documentaire ne vaut jamais autorisation technique.

1. **Audit transversal en lecture seule — terminé.** Voir `PROJECT_STATUS.md`, section 43.
2. **Contrat commun d'observation — intégré.** PR #148, section 17, statut `1.0-draft`, onze fixtures synthétiques et quinze tests hors ligne. Cela valide les structures testées, pas les fournisseurs réels.
3. **Conception du résolveur multi-sources — validée.** Spécification fonctionnelle en section 18, validée par le propriétaire le 27 décembre 2026.
4. **Implémentation hors ligne du résolveur — intégrée.** PR #151 et #154 : moteur Python isolé, simulation explicable, tests synthétiques et garde-fous d'identité. Le moteur n'effectue aucune entrée/sortie, connexion réseau, écriture de base ou publication.
5. **Validation sur échantillons réels — intégrée.** PR #156 et #158 : fixtures UFCalendar réelles minimisées, jusqu'à 13 combats et 107 observations de champs, traitées hors ligne. PR #159 : émission directe des observations `entity_relation` par l'adaptateur UFCalendar.
6. **Raccordement des relations au rapport pilote — PR #160 ouverte, CI réussie, non fusionnée.** Le rapport transmet les seules observations `entity_relation` au résolveur commun en mode `simulation_only`, expose les statuts de redirection/cycle/conflit et conserve les preuves brutes. Aucun champ métier ni connecteur supplémentaire n'est encore raccordé.
7. **Persistance et évolution Supabase — chantier séparé.** Définir les identifiants locaux durables, le registre d'observations, les correspondances externes, l'historique et le retour arrière. Toute migration nécessite une revue et une autorisation spécifiques.
8. **Publication secondaire commune — chantier distinct.** Réutiliser les contrôles existants, tester en environnement isolé et garder toute écriture/publication désactivée jusqu'à autorisation.
9. **Extension des sources et organisations — progressive.** Qualifier couverture, fiabilité, discipline, coût nul et indépendance avant chaque activation.
10. **Simplification des collectes officielles — sans régression.** Comparer les alternatives, tests de non-régression et retour arrière avant toute substitution.

Le pilote UFCalendar reste en mode rapport seul. La présente architecture n'autorise pas en elle-même un nouvel appel authentifié, une écriture Supabase, une migration, une fusion d'identité locale ou une publication ; chacune de ces opérations exige une autorisation distincte.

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
- **Point historique clos :** le traitement de la PR #139 (mise à jour, conflit de workflow, fusion) était ouvert lors de l'audit du 24 décembre ; la PR a depuis été fusionnée le 26 décembre, comme indiqué en section 15.2 et dans `PROJECT_STATUS.md`.

## 13. Suivi des mises à jour documentaires

Les mises à jour documentaires initialement listées ci-dessous ont été réalisées ou consolidées dans la branche documentaire de décembre 2026 : `AI_CONTEXT.md`, `PROJECT_STATUS.md`, `ROADMAP.md`, `SOURCE_MANAGEMENT.md` et `CHANTIER_SOURCES_SECONDAIRES.md`. La présente mise à jour complète l'architecture avec la décision du 26 décembre sur l'enrichissement secondaire champ par champ et actualise le statut du pilote. Le contenu historique des sections 3 à 14 reste daté de l'audit du 24 décembre et ne doit pas être interprété comme un audit actuel du schéma ou du code.

## 14. Limites de l'audit du 24 décembre 2026

`ROADMAP.md` n'a pas été lu ; `SOURCE_MANAGEMENT.md` n'a été vu que par extraits ; `AI_CONTEXT.md` et `PROJECT_STATUS.md` ont été lus partiellement (lecture tronquée). Le code des collecteurs ARES et Hexagone, les workflows quotidiens, le code du site et l'export de secours n'ont pas été examinés en détail. Aucun appel à l'API UFCalendar n'a été effectué. La publication effective sur le site public n'a pas été vérifiée. Ce document doit être revu à chaque étape de construction.

## 15. Actualisation — stratégie multi-organisations et multi-sources (26 décembre 2026)

Cette section complète les décisions et propositions formulées le 24 décembre. Elle ne transforme pas l'architecture cible en fonctionnalité livrée.

### 15.1 Portée produit

- **[Décision du propriétaire]** Maximiser progressivement la couverture des organisations MMA et les informations fiables publiables. Les quatre organisations historiques UFC, PFL, ARES et Hexagone MMA sont le socle à préserver, pas une limite.
- **[Décision du propriétaire]** Exploiter les sources officielles et secondaires sérieuses de manière complémentaire, en privilégiant les solutions gratuites. Ne pas exclure une organisation parce qu'elle est multidisciplinaire ou parce qu'elle ne dispose pas d'une API officielle exploitable.
- **[Décision du propriétaire]** Une source secondaire admissible peut compléter un champ absent pour toute organisation, y compris les quatre organisations historiques. La valeur officielle pertinente et actuelle reste prioritaire pour le champ qu'elle documente ; les sources secondaires ne doivent jamais l'écraser ni dégrader les pipelines officiels.
- **[Décision du propriétaire]** Les niveaux de fiabilité doivent être visibles et fidèles : officiel ; confirmé par au moins deux sources indépendantes ; non officiel / à confirmer. La publication d'une information secondaire crédible ne doit pas attendre inutilement une confirmation officielle lorsque la voie commune aura été développée, testée et autorisée.
- **[Décision du propriétaire]** Préparer une structure multidisciplinaire. Dans la première phase, ne publier comme MMA que les événements et combats dont la discipline est identifiée comme MMA ; les autres disciplines pourront être activées progressivement après validation. La discipline de l'organisation, de l'événement et du combat reste distincte.

### 15.2 État technique constaté après fusion de la PR #139

- **[Fait vérifié]** La PR #139 est fusionnée sur `main` (commit de fusion `d39f094da7fbe917768b511844948490bbe03288`). Le workflow post-fusion `51901955014` a terminé avec succès, job `browser` inclus.
- **[Fait vérifié]** Le pilote UFCalendar reste un rapport seul, limité dans son exécution actuelle à UFC/PFL. Il n'écrit pas dans Supabase et ne publie pas.
- **[Fait vérifié]** Le premier examen du code sur `main` montre que le filtre `PROMOTIONS` de `collector/v2.py` ne comprend que UFC, PFL, ARES et HEXAGONE. Le raccordement d'une nouvelle organisation dans un adaptateur ne suffit donc pas à la faire traverser automatiquement le collecteur commun.
- **[Fait vérifié]** `collector/update_reconciliation.py` oriente actuellement les nouveaux combats provenant de sources non officielles vers `watch_only`. Une voie générique complète d'ingestion et de publication secondaire n'est donc pas démontrée.
- **[Non vérifié dans cet audit]** Le schéma, les politiques et les fonctions Supabase n'ont pas été réexaminés le 26 décembre. Les descriptions de la section 8 restent celles de l'audit antérieur et doivent être revérifiées avant toute proposition de migration.

### 15.3 Architecture cible actualisée

1. Connecteurs simples, un par source, qui produisent des observations normalisées sans décider seuls de la publication.
2. Registre des organisations et disciplines extensible, avec discipline conservée séparément au niveau organisation, événement et combat.
3. Identifiants externes stables et correspondances locales historisées pour événements, combats et combattants.
4. Moteur commun de résolution champ par champ, tenant compte de la pertinence de la source, du caractère officiel/secondaire, de la fiabilité, de l'indépendance et de la fraîcheur.
5. Conservation des valeurs concurrentes, des contradictions, des preuves et de la provenance, sans effacement silencieux.
6. Publication secondaire commune, avec niveaux de fiabilité affichés, contrôles automatiques et journalisation ; aucune voie nouvelle ne sera activée sans tests et autorisation distincte.
7. Non-régression obligatoire des pipelines officiels historiques et cohérence entre Supabase, site public et export de secours.

### 15.4 Point de reprise actualisé

L'audit transversal en lecture seule a depuis été terminé et consigné dans `PROJECT_STATUS.md`, section 43. Une proposition v1 du contrat commun d'observation est maintenant formalisée en section 17 ; elle reste à relire et à valider par le propriétaire. Le prochain travail, après cette validation, sera de vérifier le contrat sur des fixtures existantes ou des exemples documentés, avant de concevoir le résolveur multi-sources. Cette actualisation n'autorise aucun appel UFCalendar authentifié, aucune écriture Supabase, aucune migration, aucune modification de code ou de workflow.

## 16. Décisions complémentaires — classification et provenance de discipline (26 décembre 2026)

Cette section actualise les propositions antérieures des sections 2, 3.4, 6 et 7. En cas de contradiction, les décisions ci-dessous et `AI_CONTEXT.md` prévalent.

### 16.1 Classification des quatre organisations historiques

- **[Décision]** UFC, PFL, ARES et Hexagone MMA sont classées exclusivement MMA par le propriétaire, pour leurs données issues de sources officielles uniquement. Dans ce périmètre précis, cette classification suffit à qualifier leurs événements et combats officiels comme MMA.
- **[Décision]** Cette exception ne s'étend pas aux données secondaires ni aux autres organisations.
- **[Décision]** Une indication explicite de discipline non-MMA pour un combat officiel doit être conservée comme contradiction et signalée ; elle ne doit pas être silencieusement remplacée par la classification générale de l'organisation.
- **[Décision]** Les organisations multidisciplinaires restent admissibles. La discipline doit être qualifiée au niveau pertinent pour les combats avant de les inclure comme MMA.

### 16.2 Règle de visibilité des événements

- **[Décision]** Pour le calendrier public, un événement doit disposer d'un titre exploitable et d'une date exploitable. Aucun prérequis général supplémentaire n'impose qu'un combat MMA soit déjà identifié.
- **[Décision]** Un événement mixte ou dont la carte est inconnue peut être affiché dès lors que le titre et la date sont exploitables.
- **[Décision]** La qualification de discipline s'applique séparément aux combats : seuls les combats qualifiés MMA sont inclus comme combats MMA.
- La proposition antérieure de la section 2 demandant au moins un combat MMA identifié pour afficher un événement multidisciplinaire est **rejetée et remplacée** par la règle titre + date.

### 16.3 UFCalendar : discipline effective et origine

**[Fait rapporté par l'investigation documentaire du 26 décembre, non revérifié par appel API dans cette mission]** La documentation consultée pour `GET /v1/fights/{id}` décrit le champ effectif `sport` comme « bout override, else the org sport ». Le fournisseur renvoie donc une valeur effective : celle du combat lorsqu'un remplacement existe, sinon celle de l'organisation. Le consommateur ne doit pas appliquer une seconde règle de repli vers le sport de l'organisation lorsque le champ effectif est absent ; l'absence du champ effectif signifie `UNKNOWN`. Aucun indicateur d'origine distinct n'a été établi. La spécification actuelle complète et une réponse réelle authentifiée restent non vérifiées.

**[Décision]** UFCalendar peut fournir une discipline effective héritée de l'organisation pour qualifier un combat, avec un statut secondaire/non officiel et une provenance fidèle. La valeur et son origine doivent être stockées séparément.

Modèle cible :
- Valeur : `MMA`, `NON_MMA` ou `UNKNOWN`.
- Origine : `EXPLICIT_FIGHT_SPORT`, `INHERITED_ORGANIZATION_SPORT`, `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED` ou `NONE`.
- Pour UFCalendar, l'égalité entre le sport du combat et celui de l'organisation laisse l'origine indéterminée.
- Une différence peut établir une valeur propre au combat uniquement si les deux sports ont été observés dans le même contexte de collecte. Sans sport d'organisation contemporain et fiable, ne pas conclure à une origine explicite.
- Le champ fournisseur doit être désigné par son emplacement (`bout.sport`) ; ne pas l'étiqueter `fight.sport` comme si son origine explicite était démontrée.
- Conserver valeur brute, valeur normalisée, emplacement fournisseur, sport d'organisation observé, règle documentaire, fiabilité et incertitude.
- Ne jamais émettre `INHERITED_ORGANIZATION_SPORT` pour UFCalendar sans preuve directe. Une valeur effective `MMA` peut être utilisée comme indication « non officielle — à confirmer », pas comme preuve officielle.
- Ne pas extrapoler cette règle au champ `event.sport`, dont la sémantique d'héritage n'a pas été établie.
- Deux champs ou endpoints du même fournisseur ne sont pas des sources indépendantes.

### 16.4 Portée de mise en œuvre

Ces décisions définissent les exigences du contrat commun et du résolveur. Elles ne signifient pas que les deux axes sont déjà implémentés. Le pilote UFCalendar reste en mode rapport uniquement, limité actuellement à UFC/PFL, sans persistance Supabase ni publication. Toute modification du code, du schéma, des workflows ou des permissions nécessite une autorisation distincte.



## 17. Contrat commun d'observation — proposition v1 (26 décembre 2026)

**Statut : contrat conceptuellement validé par le propriétaire le 26 décembre 2026 ; validation technique encore ouverte.** Cette section formalise le format logique visé ; elle ne décrit pas une fonctionnalité livrée, un schéma Supabase validé ou un contrat déjà consommé par les connecteurs. Les onze fixtures synthétiques préparées pour cette v1 sont décrites dans `tests/fixtures/source_observation_contract/` et contrôlées par `tests/test_source_observation_contract.py`. Ces contrôles valident la structure et les invariants des exemples fictifs ; ils ne prouvent pas la forme des réponses fournisseurs réelles. La section précise les propositions générales des sections 4 à 8 et doit être lue avec les décisions des sections 15 et 16, qui prévalent en cas de contradiction.

### 17.1 Principes normatifs

- Un connecteur lit une source et produit des observations conformes au contrat. Il ne choisit pas la valeur finale, ne fusionne pas les identités locales, ne décide pas de publier et n'écrit pas directement dans les tables métier.
- Une collecte et une observation sont deux objets distincts : une collecte décrit ce qui a été demandé et réellement obtenu ; une observation décrit une information précise fournie par la source.
- Une observation enregistrée est immuable. Une nouvelle collecte crée de nouvelles observations ; elle ne réécrit pas silencieusement l'historique.
- Les valeurs brutes, les valeurs normalisées, les identifiants externes, les preuves et les horodatages sont conservés séparément.
- Les champs sont indépendants. Une observation valide sur un champ ne confirme ni ne requalifie les autres champs de la même entité.
- Les termes **DOIT**, **NE DOIT PAS**, **DEVRAIT** et **PEUT** expriment respectivement une exigence, une interdiction, une recommandation forte et une faculté dans cette proposition.

### 17.2 Enveloppe d'une collecte

Chaque exécution de connecteur produit un relevé de collecte comprenant au minimum :

- `contract_version` : version du présent format.
- `collection_id` : identifiant unique de cette exécution.
- `source_id` : identifiant stable du fournisseur ou de la source.
- `source_kind` : `official` ou `secondary`, déterminé pour le périmètre pertinent ; le fait qu'une API soit structurée ne la rend pas officielle.
- `connector_version` : version du connecteur qui a produit le relevé.
- `scope` : organisations, types d'entités, champs demandés, période, filtres et périmètre effectivement demandés.
- `field_coverage` : objet indexé par type d'entité puis chemin canonique ; chaque entrée est un objet contenant obligatoirement `state`, `basis`, `evidence` et `limitation`. `state` vaut `returned`, `not_provided`, `unsupported`, `not_requested`, `unreadable` ou `unknown`. `basis` indique l'origine de la qualification : `response_payload`, `provider_documentation`, `request_scope`, `collection_error`, `synthetic_fixture` ou `unknown`. `evidence` est une référence structurée (`kind`, `reference`, et si possible `content_hash`/localisateur) ou `null` ; `limitation` est une explication textuelle ou `null`. Au moins l'un de `evidence` ou `limitation` DOIT être renseigné. Pour `returned`, une preuve localisable dans la réponse DOIT être fournie en production ; pour `not_provided`, la preuve DOIT localiser l'objet inspecté dans lequel le champ est absent. `unsupported` exige une référence de documentation fournisseur couvrant le périmètre ; `not_requested` exige une référence à la requête/périmètre ; `unreadable` renvoie à une erreur de collecte/lecture. `unknown` n'est jamais assimilé à `not_provided`. Les fixtures synthétiques utilisent `basis=synthetic_fixture`, `evidence=null` et une `limitation` explicite : elles ne constituent pas une preuve fournisseur réelle.
- `started_at` et `finished_at` : horodatages UTC de l'exécution.
- `status` : `success`, `partial` ou `failed`.
- `coverage` : `complete`, `partial` ou `unknown`, avec une explication de ce que la source a réellement couvert.
- Des compteurs séparés : éléments reçus, analysés, retenus et rejetés.
- Les informations de pagination et de continuation : curseur ou page, nombre de pages parcourues, présence d'une suite et limites rencontrées.
- Les erreurs et avertissements, sans secret, clé, jeton ni donnée d'authentification.
- Les métadonnées techniques utiles lorsqu'elles existent : ETag, Last-Modified, code HTTP, en-têtes de quota ou identifiant de requête.

Une réponse vide n'est interprétable comme « aucun élément dans le périmètre » que si la collecte a réussi et que sa couverture est démontrée complète pour le périmètre demandé. Une collecte partielle, échouée ou de couverture inconnue ne prouve jamais l'absence d'une information.

### 17.3 Observation individuelle

Une observation porte sur une entité et un champ canonique précis. Le modèle logique minimal est :

- `observation_id` : identifiant unique de l'observation.
- `observation_kind` : `field_value` ou `entity_relation`, afin de distinguer une valeur de champ d'une relation source explicite.
- `source_record_id` : identifiant du changement ou de l'enregistrement fournisseur lorsque la source en fournit un ; distinct de l'identifiant de l'entité concernée.
- `collection_id` : référence à la collecte qui l'a produite.
- `contract_version` et `source_id`.
- `source_kind` : nature officielle ou secondaire de cette observation pour l'organisation et le champ considérés ; cette qualification peut être plus précise que la valeur par défaut de la collecte.
- `entity_type` : `organization`, `event`, `card`, `fight` ou `fighter`.
- `external_id` : identifiant attribué par la source, s'il existe ; il est associé à son espace de noms et au type d'entité.
- `parent_external_ids` : références externes utiles pour rattacher une carte à un événement ou un combat à une carte/événement.
- `local_entity_id` : correspondance locale éventuelle, nullable et accompagnée de son statut de résolution ; le connecteur ne l'invente pas.
- `field_path` : nom canonique et stable du champ MMA Agenda.
- `source_field_path` : emplacement exact dans la réponse fournisseur, par exemple `bout.sport`.
- `value.raw` : valeur reçue, conservée sans transformation destructive.
- `value.normalized` : valeur normalisée lorsqu'une règle sûre existe ; sinon `null`.
- `value.state` : `value`, `explicit_null` ou `unreadable`. Un champ omis par le fournisseur ne crée pas une observation de valeur ; son état est décrit dans `field_coverage`. Sans couverture connue pour ce champ, l'absence reste `unknown` et ne peut pas être traitée comme une information métier négative.
- `observed_at` : date/heure à laquelle le connecteur a effectivement observé cette valeur.
- `source_updated_at` : date/heure de mise à jour annoncée par la source, nullable si elle n'est pas fournie ou vérifiable.
- `evidence` : URL ou référence de la ressource, localisateur dans la réponse, et empreinte du contenu pertinent si disponible.

Les valeurs normalisées sont accompagnées de la règle ou version de normalisation appliquée. Une valeur non reconnue reste conservée en brut et non normalisée ; elle n'est pas forcée dans une catégorie connue.

Les flux de changements nécessitent aussi des observations de relation, qui ne se réduisent pas toujours à une valeur de champ :

- Une annulation ou un rétablissement est représenté comme une observation du champ canonique `fight.status`, avec la valeur précédente et la nouvelle valeur lorsque la source les fournit.
- Un remplacement d'adversaire est représenté comme une observation du lien entre le combat et ses participants, en conservant les références externes avant/après. Il ne faut pas fabriquer un nouvel identifiant de combat si la source indique qu'il s'agit du même combat.
- Une fusion de combattants est une observation `entity_relation` de type `fighter.identity_redirect`, avec l'identifiant source et l'identifiant cible, la preuve et l'horodatage. Elle ne modifie pas directement l'identité locale.
- Le changement fournisseur lui-même (`source_record_id`) doit être conservé lorsque disponible ; son identifiant ne remplace jamais celui de l'événement, du combat ou du combattant concerné.
- Si un changement ne fournit pas assez d'éléments pour identifier sûrement son sujet ou ses références avant/après, il est conservé comme changement non résolu, sans mutation déduite.

### 17.4 Champs canoniques et types d'entités

Le contrat utilise un vocabulaire canonique indépendant des noms de colonnes ou de propriétés propres à un fournisseur. Le premier registre couvre au minimum :

- Organisation : identité, nom, alias, discipline et URL de référence.
- Événement : identité, organisation, titre, date, fuseau/zone temporelle si fournis, lieu, salle, statut et discipline.
- Carte : identité externe si disponible, événement parent, type/section et ordre observé.
- Combat : identité externe si disponible, événement/carte parent, adversaires, ordre observé, statut, catégorie de poids, règles, nombre de rounds, discipline et résultat.
- Combattant : identité externe si disponible, nom affiché, alias et autres attributs explicitement documentés.

Les chemins canoniques sont versionnés et extensibles. Un connecteur ne doit pas créer un champ canonique ad hoc pour contourner un champ inconnu : il conserve le chemin fournisseur et signale le champ à qualifier. Les positions de carte et de combat sont des attributs observés, jamais des identifiants externes durables.

### 17.5 Nature de la source, fiabilité et indépendance

Le contrat distingue trois notions :

1. **Nature de la source** : `official` ou `secondary`, déterminée pour l'organisation et le champ considérés.
2. **Observation** : ce qu'une source précise affirme, avec sa preuve, ses dates et son statut de collecte.
3. **Niveau de fiabilité du champ résolu** : `OFFICIAL`, `CONFIRMED` ou `NON-OFFICIAL — TO CONFIRM`.

Règles :

- `OFFICIAL` s'applique uniquement lorsqu'une source officielle pertinente documente effectivement ce champ. Le caractère officiel d'un événement ou d'une source ne requalifie pas les autres champs.
- `CONFIRMED` est attribué par le résolveur, jamais par un connecteur isolé : au moins deux sources réellement indépendantes doivent fournir des valeurs concordantes et suffisamment fiables pour le champ.
- `NON-OFFICIAL — TO CONFIRM` désigne une valeur issue d'une source secondaire admissible qui n'atteint pas le niveau confirmé. Une seule source secondaire reconnue peut être suffisante pour une publication lorsque les règles métier et les contrôles applicables sont satisfaits.
- Deux endpoints, deux champs ou deux collectes du même fournisseur ne sont pas deux sources indépendantes. Les sites qui recopient une même annonce ne sont pas indépendants non plus. Le lien de dépendance connu entre publications doit être conservé.
- Pour chaque organisation et champ, la qualification officielle doit pouvoir être vérifiée dans un registre de couverture/autorité des sources. Un fournisseur ne devient pas officiel pour tous les champs et toutes les organisations par défaut.

Le niveau de fiabilité appartient à la valeur résolue du champ et à son historique ; il ne doit pas être copié aveuglément depuis le niveau d'un événement, d'une carte ou d'une collecte.

### 17.5.1 Représentation normative de la lignée entre sources

Le résolveur reçoit, en plus des observations et collectes, un registre de relations entre sources nommé `source_relationships`. Il s'agit d'une métadonnée de lignée au niveau du lot d'observations (et non d'une observation métier ni d'un champ de collecte). Chaque entrée comprend :

- `source_ids` : au moins deux identifiants stables de sources distinctes ;
- `relationship` : `independent`, `same_origin` ou `unknown` ;
- `field_path` ou `field_paths` : obligatoire pour `independent`, avec un ou plusieurs chemins canoniques de champs concernés ; une relation `independent` non ciblée est ignorée ;
- `basis` : justification concise de la qualification ;
- `evidence` : objet comportant `kind`, `reference` et, lorsqu'il est connu, `observed_at` ; il peut être `null` uniquement lorsque la relation est `unknown` ;
- `upstream_source_id` : obligatoire pour `same_origin`, et membre de `source_ids`.

Valeurs admises pour `evidence.kind` : `provider_attribution`, `shared_origin_documentation`, `direct_source_comparison` ou `synthetic_fixture`. La référence doit permettre de retrouver la justification (URL, identifiant de document ou localisateur de preuve), sans secret ni donnée d'authentification. Une preuve `synthetic_fixture` ne vaut que pour un scénario de test et ne qualifie jamais deux fournisseurs réels.

Règles normatives :

- Une relation `independent` exige une preuve positive et vérifiable que les sources produisent leurs informations indépendamment pour le ou les champs explicitement indiqués par `field_path` ou `field_paths`. Des domaines, URL, endpoints, noms commerciaux ou clés d'accès différents ne suffisent pas. Une relation `independent` sans portée de champ est ignorée ; la portée ne doit jamais être déduite des observations présentes dans le lot.
- Une relation `same_origin` indique que les deux publications appartiennent à une même lignée d'information ; `upstream_source_id` désigne la source amont connue. Les chaînes de republication doivent être ramenées à une seule lignée pour le calcul de confirmation. Si elle est non ciblée, cette relation s'applique à tous les champs ; si elle porte un `field_path` ou des `field_paths`, elle ne s'applique qu'à ces champs.
- Une relation `unknown`, une relation absente du registre ou une preuve insuffisante ne peut jamais être comptée comme une indépendance. Une relation `unknown` non ciblée s'applique à tous les champs de la paire de sources ; une relation ciblée ne s'applique qu'aux champs indiqués. Toute relation `same_origin` ou `unknown` applicable à une paire et à un champ invalide une déclaration `independent` concurrente pour cette même paire et ce champ. L'absence de relation signifie donc `unknown`, pas `independent`.
- Des déclarations contradictoires ou non datées qui ne permettent pas de trancher doivent rester `unknown` et être signalées.
- Le niveau `CONFIRMED` exige au moins deux lignées indépendantes et explicitement établies qui concordent sur le même champ. Deux observations, collectes ou endpoints d'une même lignée ne comptent qu'une fois.

Exemple purement synthétique :

```json
{
  "source_relationships": [
    {
      "source_ids": ["secondary_alpha", "secondary_beta"],
      "relationship": "independent",
      "field_path": "fight.weight_class",
      "basis": "Origines éditoriales distinctes établies pour ce scénario.",
      "evidence": {
        "kind": "synthetic_fixture",
        "reference": "fixture:02_source_independence",
        "observed_at": "2026-12-26T14:04:00Z"
      }
    },
    {
      "source_ids": ["secondary_gamma", "secondary_delta"],
      "relationship": "same_origin",
      "upstream_source_id": "secondary_gamma",
      "basis": "La seconde source republie l'annonce de la première.",
      "evidence": {
        "kind": "synthetic_fixture",
        "reference": "fixture:02_source_independence",
        "observed_at": "2026-12-26T14:04:00Z"
      }
    }
  ]
}
```

Cet exemple ne constitue pas une preuve réelle. Dans le contrat de production, la lignée doit être justifiée par une preuve vérifiable ; faute de quoi la relation reste inconnue.

### 17.6 Identité externe et correspondance locale

- L'identité externe est déterminée par le triplet `source_id + entity_type + external_id`, complété par le périmètre d'organisation lorsque l'identifiant fournisseur n'est pas global.
- Les identifiants locaux existants restent inchangés par le contrat. La correspondance externe ↔ locale est une relation séparée, historisée et réversible.
- Un slug, un titre, un nom de combattant ou une position peuvent aider à rechercher une correspondance, mais ne constituent pas seuls une preuve d'identité durable.
- Une correspondance exacte par identifiant externe stable est privilégiée. Les rapprochements sans identifiant stable doivent conserver leur méthode, les éléments comparés et le degré d'incertitude ; une simple égalité de nom ne suffit pas à fusionner deux combattants.
- Une fusion ou redirection d'identifiants signalée par une source est enregistrée comme observation de relation/alias. Elle ne fusionne pas automatiquement deux entités locales sans règle explicite, historique et possibilité de retour arrière.
- Un changement de position ne crée pas un nouveau combat lorsque l'identifiant externe stable confirme qu'il s'agit de la même entité. Un remplacement d'adversaire est une modification du combat si la source l'indique ainsi ; sinon, l'identité reste à résoudre.

### 17.7 Discipline et origine de la valeur

La discipline est représentée séparément au niveau de l'organisation, de l'événement et du combat. Pour chaque niveau, conserver la valeur brute, la valeur normalisée (`MMA`, `NON_MMA` ou `UNKNOWN`), le chemin fournisseur et la provenance.

Pour la discipline d'un combat, conserver également l'origine de la valeur :

- `EXPLICIT_FIGHT_SPORT`
- `INHERITED_ORGANIZATION_SPORT`
- `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED`
- `NONE`

Règles particulières déjà décidées :

- Pour UFCalendar, le champ documenté comme sport effectif du combat peut refléter le sport du combat ou, à défaut, celui de l'organisation. Le consommateur utilise uniquement cette valeur effective fournie : si le champ effectif est absent, la discipline est `UNKNOWN` et aucun repli secondaire vers le sport de l'organisation n'est effectué côté consommateur. Si la source ne permet pas de trancher l'origine d'une valeur présente, conserver `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED`. Ne pas prétendre que le champ est explicitement propre au combat.
- Une différence entre sport du combat et sport de l'organisation ne permet de conclure à une origine explicite que si les deux valeurs sont observées dans le même contexte de collecte et sont comparables.
- Ne pas extrapoler au champ événement une sémantique d'héritage qui n'est pas documentée.
- Pour les données issues des sources officielles des quatre organisations historiques UFC, PFL, ARES et Hexagone MMA, la classification exclusivement MMA décidée par le propriétaire s'applique ; une indication explicite contraire au niveau d'un combat doit toutefois être conservée et signalée comme contradiction.
- Cette classification historique ne s'étend pas automatiquement aux données secondaires ni aux autres organisations. Une discipline inconnue n'est jamais assimilée au MMA.

### 17.8 Horodatages et dates métier

Ne pas confondre :

- la date/heure métier de l'événement ou d'un autre champ ;
- `source_updated_at`, annoncée par le fournisseur ;
- `observed_at`, moment réel de l'observation ;
- `started_at` et `finished_at`, durée de la collecte.

Les dates/heures doivent conserver leur représentation brute, leur précision et leur fuseau lorsqu'ils sont fournis. Une date sans heure reste une date ; une heure sans fuseau ne doit pas être transformée en UTC ou en heure de Paris par supposition. L'affichage à l'heure de Paris relève de la présentation, pas de la réécriture de la valeur source.

### 17.9 Absence, null, annulation et collecte partielle

Les six états de couverture définis au contrat §17.3 sont exactement : `returned`, `not_provided`, `unsupported`, `not_requested`, `unreadable` et `unknown`. Ne pas ajouter `explicit_null` ou `collection_error` à cette liste : `explicit_null` est un état de valeur (`value.state`), tandis qu'une erreur appartient à l'enveloppe de collecte.

- Un champ explicitement nul, un champ omis, un champ illisible et un champ non récupéré sont des états distincts.
- L'absence d'un élément dans une collecte partielle ou de couverture inconnue ne prouve rien sur son état métier.
- Même l'absence dans un relevé complet ne signifie pas automatiquement annulation ou suppression : elle signifie seulement « non observé dans ce périmètre à cette collecte ».
- Une annulation ou un rétablissement doit reposer sur un statut explicite ou un signal source suffisamment documenté, conservé avec sa preuve et son horodatage.
- Aucune observation d'absence ne déclenche à elle seule une suppression, une désactivation ou un effacement d'historique.

### 17.10 Résolution et publication en aval

Le résolveur consomme les observations et produit séparément une valeur candidate/résolue par champ, accompagnée de ses observations sources, de sa fiabilité, de sa justification, de ses divergences et de son historique.

Il applique les décisions existantes avec la règle complémentaire suivante pour les collectes officielles incomplètes :

- une valeur officielle pertinente, actuelle et valide déjà connue reste prioritaire ;
- si aucune valeur officielle valide n'est connue, une valeur secondaire admissible peut être retenue même lorsque la collecte officielle est partielle, échouée ou illisible. Elle doit alors porter un état explicite `INCOMPLETE_OFFICIAL_COVERAGE` / « vérification officielle incomplète » ; il est interdit de prétendre que l'officiel est absent ;
- si la collecte officielle a réussi et que la couverture du champ est complète, `not_provided` peut établir `OFFICIAL_ABSENCE_VERIFIED` pour ce champ et autoriser le complément secondaire avec cette justification ;
- une collecte officielle partielle ou échouée ne prouve jamais l'absence officielle, mais ne bloque pas à elle seule l'utilisation secondaire lorsqu'aucune valeur officielle valide n'est connue. La décision doit rester réversible et être réévaluée à la prochaine collecte officielle réussie ;
- une source officielle pertinente et actuelle prime pour le champ qu'elle documente ;
- à fiabilité égale, la fraîcheur vérifiée de la source départage les valeurs ; `source_updated_at` ne peut être utilisé que s'il est fourni et vérifié. `observed_at`/date de collecte ne remplace pas une date de mise à jour source inconnue ;
- une valeur plus récente de niveau inférieur ne remplace pas à elle seule une valeur de niveau supérieur ;
- une contradiction entre sources est conservée et signalée ; aucune valeur n'est choisie par supposition.

Le connecteur et le contrat ne publient rien. La publication reste un traitement distinct, contrôlé et journalisé. Pour le calendrier public, un événement exige uniquement un titre exploitable et une date exploitable ; une carte absente ou mixte ne bloque pas son affichage. Les combats sont qualifiés séparément avant d'être présentés comme MMA.

### 17.11 Exemple logique minimal

Exemple illustratif, non extrait d'une réponse réelle et non destiné à figer une structure JSON fournisseur :

```json
{
  "contract_version": "1.0-draft",
  "collection_id": "collection-example",
  "source": {
    "source_id": "ufcalendar",
    "source_kind": "secondary",
    "connector_version": "0.1"
  },
  "entity": {
    "entity_type": "fight",
    "external_id": "fight-123",
    "parent_external_ids": {
      "event": "event-456"
    }
  },
  "field": {
    "source_kind": "secondary",
    "field_path": "fight.discipline",
    "source_field_path": "bout.sport",
    "value": {
      "raw": "MMA",
      "normalized": "MMA",
      "state": "value"
    },
    "discipline_origin": "PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED"
  },
  "observed_at": "2026-12-26T12:00:00Z",
  "source_updated_at": null,
  "evidence": {
    "url": "https://example.invalid/event/event-456",
    "locator": "card[0].bouts[2]"
  }
}
```

Les identifiants, URL et valeurs de cet exemple sont fictifs. L'exemple illustre la séparation entre valeur brute, normalisation, origine, date d'observation et date source inconnue.

### 17.12 Critères de validation du contrat avant implémentation

Le contrat ne sera considéré comme prêt pour une mission d'implémentation qu'après validation explicite du propriétaire et vérification, sur fixtures ou exemples documentés, qu'il représente correctement au minimum :

1. un événement officiel et le même événement observé par une source secondaire ;
2. une date secondaire complétant une date officielle absente, sans écraser une date officielle valide ;
3. une source officielle qui ne documente que la date, sans requalifier la carte ou les combats ;
4. un combat dont la position change sans changement d'identité externe ;
5. un remplacement d'adversaire et une fusion d'identifiants de combattant ;
6. une annulation explicite, un rétablissement et une disparition dans une collecte partielle ;
7. une collecte réussie sans résultat, une collecte partielle et une collecte échouée ;
8. deux sources secondaires explicitement indépendantes et concordantes, deux sites de même origine, ainsi qu'une relation inconnue sans preuve ;
9. chaque état de couverture de champ accompagné d'une preuve localisable ou d'une limite explicite, sans présenter une fixture synthétique comme preuve fournisseur ;
10. une organisation multidisciplinaire, un événement mixte, un combat non-MMA et une discipline inconnue ;
11. UFCalendar avec discipline effective égale ou différente de celle de l'organisation, en conservant correctement l'incertitude d'origine ;
12. des dates avec précision et fuseaux différents, sans fabriquer d'heure ;
13. l'absence d'identifiant externe et une correspondance locale ambiguë.

La validation doit également confirmer que le contrat ne change aucun identifiant local existant, ne permet aucune suppression à partir d'une simple absence, ne contient aucune logique de publication dans les connecteurs et ne nécessite pas de modification des collecteurs officiels pour être compris.

Aucune fixture réelle nouvelle, aucun appel UFCalendar, aucune migration, écriture Supabase, modification de code ou activation de publication n'est autorisé par cette proposition documentaire.

## 18. Spécification fonctionnelle du résolveur multi-sources — conception validée le 27 décembre 2026

**Statut :** conception fonctionnelle validée par le propriétaire. Cette section décrit le comportement attendu ; elle ne prétend pas qu'un résolveur, un registre d'identité ou une persistance existent déjà. L'implémentation, les appels fournisseurs, les changements Supabase et la publication exigent des autorisations distinctes.

### 18.1 Objectif et place dans la chaîne
Le résolveur intervient après la collecte et la normalisation des observations, avant toute préparation de publication. Il reçoit des observations conformes au contrat de la section 17 et produit un état résolu explicable, champ par champ. Il ne collecte pas lui-même les données et ne publie jamais directement.

### 18.2 Composants logiques
1. **Registre des observations** : conserve les observations reçues, leur enveloppe de collecte, leur valeur brute et normalisée, leur couverture, leurs preuves, leurs identifiants et leurs horodatages. Une observation historique n'est pas écrasée.
2. **Registre d'identité et de correspondance** : relie les identifiants externes aux entités locales, avec portée fournisseur/type d'entité, preuve, état, dates de validité et historique.
3. **Moteur de résolution** : applique les règles d'admissibilité, de priorité, de fiabilité, d'indépendance, de fraîcheur et de cohérence séparément pour chaque champ.
4. **Journal des décisions** : conserve la décision précédente, la décision nouvelle, les observations examinées, les alternatives, la règle appliquée, les raisons et la version de règle.
5. **Rapport explicable / simulation** : expose le résultat proposé, les éléments retenus et écartés, les conflits, les inconnues, les erreurs de couverture et les raisons de non-résolution. Il ne réalise aucune mutation métier.

### 18.3 Identité des entités
Le registre couvre les cinq types du contrat : organization, event, card, fight et fighter.
- Une clé externe est toujours qualifiée par le fournisseur et le type d'entité : (source, entity_type, external_id). Un slug, un nom, une position ou un texte de section n'est pas un identifiant externe stable.
- Une correspondance automatique devient **vérifiée** uniquement à partir d'un identifiant externe stable déjà lié à l'entité locale ou d'une relation explicite du fournisseur dont la sémantique et la preuve sont établies.
- Les rapprochements par nom, date, adversaires, lieu, ordre de carte ou combinaison d'indices restent des **candidats**. Ils ne deviennent pas des correspondances vérifiées par accumulation de ressemblances.
- Distinguer : personne potentiellement identique, correspondance entre identifiants externes, fusion/redirection d'identité locale. Ces trois opérations ne sont pas équivalentes.
- Un combat identifié seulement par une paire de combattants dans un événement reste candidat : les revanches et les cartes réordonnées rendent cette paire insuffisante comme preuve.
- Un remplacement d'adversaire est considéré comme une évolution du même combat uniquement si le même identifiant externe stable du combat est conservé ou si le fournisseur fournit une relation explicite vérifiée. Sinon, créer un candidat distinct et signaler l'ambiguïté ; ne pas deviner.
- Une redirection/fusion d'identifiants externes conserve l'ancien identifiant et son historique. Vérifier la chaîne, détecter les cycles et contradictions. Elle ne fusionne jamais automatiquement deux fiches locales.
- Toute fusion locale éventuelle est un processus séparé, avec preuve, journal complet, conservation des identifiants précédents et procédure de retour arrière.

### 18.4 Résolution indépendante de chaque champ
Pour chaque champ d'une entité déjà identifiée, le moteur :
1. détermine quelles sources sont admissibles pour ce champ et cette organisation/discipline ;
2. vérifie la couverture de collecte et la validité de chaque observation ;
3. conserve d'abord toute valeur officielle pertinente, valide et actuelle déjà connue ;
4. en l'absence de valeur officielle valide connue, peut retenir une observation secondaire admissible, même si la collecte officielle est incomplète, à condition de signaler INCOMPLETE_OFFICIAL_COVERAGE et de ne pas présenter l'officiel comme absent ;
5. si une collecte officielle réussie couvre complètement le champ et le déclare not_provided, peut qualifier l'absence OFFICIAL_ABSENCE_VERIFIED ;
6. compare ensuite la fiabilité, l'indépendance et la fraîcheur vérifiée selon les règles de priorité ; la date de collecte ne constitue pas une date de mise à jour de la source ;
7. conserve les valeurs contradictoires au lieu de choisir arbitrairement ;
8. réévalue le champ lorsqu'une observation nouvelle arrive, sans altérer les autres champs.
Une collecte officielle en échec, partielle, non demandée, illisible ou hors couverture n'établit pas l'absence de donnée officielle. Elle n'interdit toutefois pas un complément secondaire si aucune valeur officielle valide n'est connue. Le complément reste explicitement provisoire quant à la vérification officielle et doit être réexaminé après une collecte officielle complète.

### 18.5 Lignée et indépendance des sources
- L'indépendance se qualifie par champ et par lignée, pas seulement par nom de site ou fournisseur.
- Deux pages, endpoints ou flux du même fournisseur ne sont pas indépendants par défaut.
- Deux sites qui recopient une même annonce appartiennent à la même lignée. Une chaîne de republication connue reste une seule origine.
- Une relation unknown n'est jamais traitée comme indépendante.
- Le niveau CONFIRMED exige au minimum deux sources distinctes, une indépendance positivement prouvée pour le champ concerné, des valeurs normalisées concordantes, une même entité vérifiée, des preuves suffisantes et aucune contradiction non résolue.
- À défaut de preuve positive d'indépendance, conserver la qualification secondaire à confirmer ou le conflit ; ne pas surclasser.

### 18.6 Fiabilité, fraîcheur et états de résolution
Les niveaux de valeur restent : OFFICIAL, CONFIRMED, NON-OFFICIAL — TO CONFIRM. Les états de résolution sont distincts du niveau de fiabilité : RESOLVED, CONFLICT, AMBIGUOUS, UNKNOWN ou NOT_ELIGIBLE.
- source_updated_at : date de mise à jour par la source, seulement si elle est réellement fournie et vérifiable ;
- observed_at : date à laquelle l'observation a été constatée par le collecteur ;
- date métier : date de l'événement ou du fait décrit.
La fraîcheur est évaluée par champ et par source. Une collecte plus récente ne signifie pas nécessairement que la donnée métier est plus récente.

### 18.7 Changements, absences et discipline
- Une collecte partielle ou échouée ne supprime, ne désactive ni n'annule aucune entité.
- Même une collecte complète sans élément constitue une absence d'observation dans ce périmètre, pas une preuve d'annulation. Les statuts d'annulation/rétablissement exigent un signal explicite suffisamment documenté.
- Un changement d'adversaire, de statut, d'identifiant ou de position est historisé avec les valeurs avant/après, la preuve et les horodatages.
- La discipline est qualifiée séparément au niveau organisation, événement et combat. Une valeur inconnue n'est jamais assimilée au MMA.
- Pour les données officielles UFC, PFL, ARES et Hexagone MMA, la classification historique MMA s'applique, sauf contradiction explicite de discipline fournie par la source officielle ; cette contradiction doit être conservée et signalée.
- Les données secondaires de ces organisations ne bénéficient pas automatiquement de cette classification.
- Pour UFCalendar, le champ bout.sport représente la discipline effective documentée par le fournisseur : si la valeur est présente, la conserver avec origine explicite seulement si cette origine est démontrée ; sinon PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED. Si le champ effectif est absent, discipline UNKNOWN ; ne pas refaire un repli vers le sport de l'organisation côté consommateur.

### 18.8 Rapport explicable et codes de raison
Chaque résultat simulé doit montrer : entité et statut d'identité, champ, valeur retenue, fiabilité, source et lignée, preuve, dates, couverture officielle, observations concurrentes, valeurs écartées et raison, contradictions, ambiguïtés, changements détectés et éventuels blocages.
Codes de raison minimaux : OFFICIAL_VALUE_SELECTED, SECONDARY_VALUE_SELECTED, OFFICIAL_ABSENCE_VERIFIED, INCOMPLETE_OFFICIAL_COVERAGE, OFFICIAL_COLLECTION_FAILED, FIELD_NOT_PROVIDED, SOURCE_NOT_ELIGIBLE, SOURCE_LINEAGE_SHARED, SOURCE_INDEPENDENCE_UNKNOWN, INDEPENDENCE_PROVEN, FRESHNESS_NOT_VERIFIED, SAME_LEVEL_CONFLICT, ENTITY_MATCH_CANDIDATE, ENTITY_IDENTITY_AMBIGUOUS, EXTERNAL_ID_REDIRECT, EXTERNAL_ID_REDIRECT_CYCLE, FIGHT_OPPONENT_REPLACEMENT_UNPROVEN, DISCIPLINE_UNKNOWN, DISCIPLINE_ORIGIN_UNDETERMINED, OFFICIAL_NON_MMA_CONTRADICTION, COLLECTION_PARTIAL, COLLECTION_ERROR, EXPLICIT_NULL.

### 18.9 Critères de sécurité et d'arrêt
Arrêter la résolution automatique du champ ou de l'entité si : identifiant contradictoire, redirection cyclique, homonymie non résolue, remplacement de combat sans relation vérifiée, preuve d'indépendance insuffisante pour CONFIRMED, contradiction de même niveau non départagée, discipline inconnue lorsqu'une qualification MMA est requise, ou incohérence d'intégrité.
Un arrêt sur un champ ne bloque pas les autres champs indépendants ni l'affichage d'un événement qui possède un titre et une date exploitables. Aucun effacement, fusion locale, publication ou écriture de base n'est déclenché par le résolveur.

### 18.10 Scénarios de test obligatoires
Prévoir des tests hors ligne pour : identifiants externes stables ; slug modifié ; noms similaires ; homonymes ; paire de combattants identique dans une revanche ; identifiants externes fusionnés/redirigés ; cycle de redirection ; combat réordonné ; remplacement d'adversaire avec et sans identifiant stable conservé ; ajout, annulation explicite et rétablissement ; collecte complète vide, partielle et échouée ; champ officiel absent avec couverture complète ; valeur officielle connue pendant une panne ; valeur secondaire pendant couverture officielle incomplète ; arrivée ultérieure de l'officiel ; deux sources indépendantes ; sources copiées ; indépendance inconnue ; contradiction de même niveau ; champ explicitement nul ; événement mixte ; combat non-MMA ; discipline inconnue ; UFCalendar sport effectif présent ou absent et origine indéterminée ; carte sans identifiant externe ; événement avec titre/date mais sans carte.

### 18.11 Prérequis techniques constatés et limites
L'audit du 27 décembre montre que le contrat de la section 17 n'est pas encore raccordé à un registre opérationnel. Les identifiants locaux actuels des cartes et combats reposent sur les positions ; la clé de fighters repose sur le nom ; aucun registre générique d'identifiants externes, d'observations ou d'historique de résolution n'a été trouvé. Les rapprochements par paire de combattants et les heuristiques existantes ne suffisent donc pas à établir les identités selon la présente spécification.
Le pilote UFCalendar conserve des identifiants fournisseur dans ses rapports mais ne persiste pas les correspondances locales ; card_section n'est pas un identifiant stable de carte. Le maintien réel d'un identifiant de combat UFCalendar lors d'un remplacement d'adversaire n'est pas vérifié sur un échantillon API réel. Les rapports GitHub Actions retenus sur quatorze jours ne constituent pas un historique durable complet.
Ces limites n'empêchent pas une première implémentation hors ligne du moteur de résolution sur identifiants et observations synthétiques ; elles interdisent de présenter cette simulation comme une intégration réelle ou d'effectuer des rapprochements persistants en production.

### 18.12 Séparation des autorisations
La présente validation couvre la conception documentaire. Elle n'autorise pas l'implémentation du résolveur, une modification de code/workflow/secret/variable, un appel UFCalendar ou à un autre fournisseur, une écriture ou migration Supabase, une fusion d'identités locales, une publication ou une activation de pipeline. Chacune de ces opérations fera l'objet d'une mission délimitée et d'une autorisation explicite.

## 19. Conception proposée de la persistance du résolveur — 27 décembre 2026

**Statut : proposition technique à examiner, non encore approuvée comme schéma définitif et non implémentée.** Cette section prépare une persistance progressive du contrat de la section 17 et du résolveur de la section 18. Elle ne constitue pas une autorisation de migration, de création de schéma, d'écriture Supabase, de modification des permissions ou de publication.

### 19.1 Objectif et principes

La base doit conserver durablement ce que chaque source a effectivement observé, ce que le système en a déduit et pourquoi une décision de résolution a été prise. Ces trois catégories doivent rester distinctes.

1. **Collecte** : une exécution de connecteur et son périmètre réel, y compris les limites, erreurs et couvertures.
2. **Observation** : une valeur ou relation précise fournie par une source, sans écrasement des observations précédentes.
3. **Décision** : une interprétation du résolveur à un instant donné, liée aux observations examinées et à une version de règles.

Principes proposés :

- Append-only pour les collectes, observations, relations de sources et décisions : une correction est un nouvel enregistrement qui référence le précédent, jamais une réécriture silencieuse.
- Aucune donnée d'observation ne doit être écrite directement dans les tables métier `events`, `event_cards`, `fights` ou `fighters`.
- Aucune proposition de publication ne doit être créée par cette première persistance.
- Les identifiants fournisseur sont toujours qualifiés par `source_id`, `entity_type` et, lorsque nécessaire, `organization_scope`.
- Une absence dans une collecte partielle ou inconnue ne devient jamais une absence métier.
- Les noms, slugs, dates, positions, sections et paires de combattants ne sont jamais des identifiants canoniques.
- La provenance, la valeur brute, la valeur normalisée, la preuve et les horodatages restent consultables séparément.
- Les données conservées sont limitées aux observations et preuves utiles ; aucune clé, aucun jeton, aucun en-tête d'authentification ni secret ne doit être stocké.

### 19.2 Constat technique qui conditionne le choix

L'audit Supabase du 27 décembre 2026 confirme que la production est active, mais que les 13 tables métier sont dans `public` et qu'aucun schéma privé ou registre commun n'existe. Les tables actuelles ne fournissent pas de clés locales transversales suffisamment stables : les cartes et combats incluent des positions dans leurs clés primaires, et les combattants utilisent leur nom.

Les tables `ingest_runs` et `proposals` ne conviennent pas comme registre historique : la première est un journal d'exécution ancien et incomplet pour le contrat commun ; la seconde porte des statuts de workflow modifiables et participe au mécanisme de publication. Les tables de décisions et de journal de publication sont liées aux propositions. Leur réutilisation mélangerait collecte, résolution et publication.

Le code actuel accède à Supabase via le client Python et la Data API avec le rôle backend `service_role`. Les collecteurs utilisent des appels de table et des fonctions RPC. Un schéma privé non exposé à la Data API n'est donc pas directement accessible par un simple `client.table(...)`. La proposition retient une fonction RPC publique à permissions strictes, qui écrit dans le schéma privé avec les droits de l'appelant. Ce choix devra être validé par un test d'intégration PostgreSQL avant toute migration hébergée.

### 19.3 Phase 1 — registre minimal des collectes et observations

Créer uniquement deux tables dans un schéma `private` non exposé à la Data API.

**`private.source_collections` — une ligne par exécution de connecteur**

Colonnes proposées :

- `collection_id uuid primary key` : identifiant de l'exécution généré par le connecteur.
- `source_id text not null`, `source_kind text not null` : fournisseur et nature officielle/secondaire pour le périmètre considéré.
- `contract_version text not null`, `connector_version text not null`.
- `started_at timestamptz not null`, `finished_at timestamptz`.
- `status text not null` : `success`, `partial` ou `failed`.
- `coverage text not null` : `complete`, `partial` ou `unknown`.
- `scope jsonb not null`, `field_coverage jsonb not null`, `coverage_note text` nullable.
- `counters jsonb not null`, `pagination jsonb not null`, `errors jsonb not null`, `warnings jsonb not null`.
- `metadata jsonb not null default '{}'` : métadonnées techniques non sensibles.
- `recorded_at timestamptz not null default now()` : date d'enregistrement en base, distincte de `started_at` et `finished_at`.

Les contrôles SQL devront vérifier les types JSON attendus, les états autorisés, la cohérence des horodatages et l'absence de valeur `finished_at` antérieure à `started_at`. Une collecte terminée est insérée avec son état final ; le modèle ne prévoit pas de mettre à jour une ligne `running`.

**`private.source_observations` — une ligne par observation**

Colonnes proposées :

- `observation_id text primary key` : identifiant stable et globalement unique de l'observation.
- `collection_id uuid not null references private.source_collections(collection_id) on delete restrict`.
- `observation_kind text not null` : `field_value` ou `entity_relation`.
- `source_record_id text` : identifiant de l'enregistrement ou du changement fournisseur, s'il existe.
- `contract_version text not null`.
- `source_id text not null`, `source_kind text not null`.
- `entity_type text not null` : `organization`, `event`, `card`, `fight` ou `fighter`.
- `external_id text`, `organization_scope text`, `parent_external_ids jsonb not null`.
- `local_entity_id text` : nullable et conservé uniquement lorsqu'une correspondance vérifiée est réellement fournie ; aucune FK vers les clés métier actuelles.
- `field_path text not null`, `source_field_path text`.
- `raw_value jsonb`, `normalized_value jsonb`, `value_state text not null`.
- `observed_at timestamptz not null`, `source_updated_at timestamptz`.
- `evidence jsonb not null`, `extra jsonb not null default '{}'` pour les éléments contractuels additionnels qui ne justifient pas encore une colonne dédiée.
- `recorded_at timestamptz not null default now()`.

Les valeurs brutes et normalisées sont en JSONB pour conserver les types réels sans forcer toutes les données en texte. Les relations `entity_relation` utilisent le même registre et gardent leur type de relation dans le chemin canonique et la valeur normalisée. Les contrôles conditionnels devront distinguer les observations `field_value` des relations et vérifier les états de valeur autorisés.

La clé étrangère vers la collecte utilise `ON DELETE RESTRICT`, jamais `CASCADE`. Les identifiants d'observation doivent être globalement uniques ; le pilote doit donc inclure l'identifiant de collecte dans les identifiants de relation qui ne le font pas encore.

**Index de départ, à limiter aux usages démontrés :**

- `source_collections(source_id, started_at desc)` et `source_collections(status)`.
- `source_observations(collection_id)`.
- `source_observations(entity_type, source_id, external_id)`.
- `source_observations(field_path, observed_at desc)`.

Pas d'index GIN global sur tous les JSONB au départ. Les index supplémentaires dépendront de requêtes réellement observées et de volumes mesurés.

### 19.4 Phase 2 — identités canoniques et lignées de sources

Cette phase n'est pas nécessaire pour enregistrer les premières observations, mais elle est nécessaire avant tout rapprochement transversal persistant.

**`private.canonical_entities`**

- `id uuid primary key`, `entity_type text not null` (organisation, événement, carte, combat ou combattant) et `created_at timestamptz not null`.
- Aucune identité n'est créée ou fusionnée sur la seule base d'un nom, d'une position, d'une date ou d'une paire de combattants.
- L'identifiant canonique est distinct des clés actuelles des tables métier. Le lien vers une ligne publiée existante sera un chantier séparé, car ces clés sont hétérogènes et parfois instables.

**`private.identity_link_decisions`**

- `decision_id uuid primary key`, `source_id`, `entity_type`, `external_id`, `organization_scope` nullable et `canonical_entity_id uuid not null references private.canonical_entities(id) on delete restrict`.
- Conserver le statut (`candidate`, `verified`, `rejected` ou `redirected`), la base de preuve, la preuve structurée, la version de règle, la date de décision et `supersedes_decision_id` avec FK restrictive vers la décision remplacée.
- Une vue de lecture détermine le dernier état applicable par clé externe. Les décisions antérieures restent disponibles.
- Une redirection fournisseur conserve l'ancien identifiant et la chaîne complète ; elle ne fusionne jamais automatiquement des fiches locales.

**`private.source_lineages`**

- `lineage_decision_id uuid primary key`, `source_a_id`, `source_b_id`, `relationship` (`independent`, `same_origin` ou `unknown`), `field_path` nullable, `upstream_source_id` nullable, `basis`, `evidence`, `decided_at` et `supersedes_decision_id` nullable.
- Une relation historisée est enregistrée par paire de sources et portée par champ ; une contrainte interdit qu'une source soit reliée à elle-même et une clé unique empêche d'enregistrer deux fois la même décision de paire/portée. La décision remplacée est conservée par FK restrictive.
- Une indépendance n'est reconnue que pour les champs couverts par une preuve positive. Une relation inconnue ou une republication ne peut jamais contribuer au niveau `CONFIRMED`.
- Le registre d'admissibilité des sources par organisation et champ peut rester versionné dans le code au début ; il ne faut pas créer une table de configuration générique tant qu'un besoin opérationnel réel n'est pas démontré.

### 19.4.1 Candidat d'implémentation Phase 2 — validé sur PostgreSQL éphémère (PR #165 fusionnée)

Le candidat de phase 2 est préparé dans `tests/postgres/canonical_identity_lineage.sql`. Il s'exécute après le script de phase 1, dans la même base PostgreSQL 17 jetable. Ce fichier est un script de test autonome, pas une migration Supabase.

- `private.canonical_entities` attribue un UUID interne à une entité de type organisation, événement, carte, combat ou combattant. Il n'existe aucune FK vers les clés métier historiques, qui ne sont pas stables de manière homogène.
- `private.identity_link_decisions` historise la relation entre une clé fournisseur qualifiée par source, type d'entité, identifiant externe et portée organisationnelle, et une entité canonique candidate. Les états sont `candidate`, `verified`, `rejected` et `redirected`. Un état `verified` exige une base et une preuve positives compatibles avec le résolveur.
- Une redirection conserve séparément l'ancien identifiant et la cible fournisseur. Elle ne fusionne pas deux entités canoniques et ne modifie aucune fiche locale.
- `private.source_lineages` historise les relations entre deux sources, avec une portée par champ. Une relation `independent` exige un champ et une preuve positive ; `same_origin` exige une source amont et une preuve de provenance ; `unknown` reste explicitement non concluante.
- Les deux tables de décisions disposent d'une clé de remplacement restrictive et d'un contrôle qui interdit de remplacer une décision portant sur une autre clé d'identité ou une autre paire/portée de sources. Les vues `current_identity_links` et `current_source_lineages` exposent la dernière décision sans supprimer l'historique.
- Les index uniques des historiques racines utilisent `NULLS NOT DISTINCT` pour que `organization_scope IS NULL` et `field_path IS NULL` ne permettent pas de créer plusieurs racines concurrentes. Deux tests PostgreSQL tentent ces doublons et exigent leur rejet.
- Les trois tables sont privées, RLS activé, accessibles uniquement au rôle applicatif `service_role` en lecture/insertion ; aucune permission de modification, suppression ou troncature n'est accordée. Les déclencheurs bloquent également ces mutations.
- Le test vérifie les transitions synthétiques, les redirections sans fusion, les preuves insuffisantes, les portées de lignées (y compris les doublons à portée `NULL`) et les privilèges. Il ne valide pas les données réelles ni l'intégration applicative.
- **[Fait vérifié]** La PR #165 a été fusionnée au commit `f1d88b8f940e3f9b7d92624c3ddadf06962c293f`. Les contrôles post-fusion agenda [52180920181](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180920181), collecteur [52180920209](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180920209) et Pages [52180918728](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180918728) ont réussi.
- Aucun rapprochement par nom, slug, date, position ou paire de combattants n'est autorisé. Aucun lien canonique n'est encore créé depuis une observation réelle ou une ligne métier existante.

La phase 2 n'ajoute pas encore de RPC d'écriture applicative ni de connexion au résolveur. Ces intégrations restent distinctes et ne doivent pas être déduites du seul schéma.

### 19.5 Phase 3 — décisions de résolution et vues courantes

**`private.resolution_decisions`**

Chaque décision est une photographie immuable du résultat pour une entité canonique et un champ :

- `decision_id uuid primary key`, `canonical_entity_id uuid not null references private.canonical_entities(id) on delete restrict`, `field_path text not null`.
- `status text not null` : `RESOLVED`, `CONFLICT`, `AMBIGUOUS`, `UNKNOWN` ou `NOT_ELIGIBLE`.
- `reliability text` : `OFFICIAL`, `CONFIRMED` ou `NON_OFFICIAL_TO_CONFIRM`. Cette dernière valeur signifie « secondaire à confirmer » ; elle ne doit pas être confondue avec `CONFIRMED`.
- `resolved_value jsonb` conserve une copie de la valeur au moment de la décision. Les décisions sans valeur retenue gardent `resolved_value IS NULL` et une fiabilité nulle.
- `reason_codes text[]`, `rule_version text not null`, `decided_at timestamptz not null default now()`, `supersedes_decision_id uuid` avec FK restrictive vers `resolution_decisions(decision_id)`.
- Une décision résolue doit référencer au moins une observation sélectionnée. Une décision non résolue ne peut en sélectionner aucune.

**`private.resolution_decision_observations`**

La relation décision/observations est normalisée dans une table de liaison plutôt que stockée dans une seule colonne ou dans un JSON opaque :

- Une décision peut référencer plusieurs observations sélectionnées, notamment lorsqu'une valeur secondaire est confirmée par plusieurs sources indépendantes.
- Les observations alternatives sont également référencées, sans être confondues avec les observations sélectionnées.
- Chaque lien conserve un ordre déterministe. Une observation liée doit porter le même type d'entité et le même champ que la décision.
- Une observation n'est admissible que si son identifiant fournisseur possède une correspondance courante `verified` vers la même entité canonique. Un `local_entity_id` déclaré par un collecteur ne constitue jamais, à lui seul, une preuve d'identité.
- La valeur normalisée de chaque observation sélectionnée doit être identique à la valeur résolue copiée dans la décision.

**Règles de cohérence et vues**

- Une fiabilité `OFFICIAL` ne peut sélectionner que des observations officielles.
- `NON_OFFICIAL_TO_CONFIRM` exige au moins une observation secondaire.
- `CONFIRMED` exige au moins deux sources secondaires distinctes et une lignée explicitement `independent`, prouvée pour le champ concerné, entre chaque paire de sources sélectionnées. `unknown` ou `same_origin` ne suffisent pas.
- Les décisions successives forment une seule chaîne par entité canonique et champ : racine unique, successeur unique, même clé entité/champ et horodatage strictement croissant. Les historiques concurrents sont rejetés.
- Les vues privées `current_resolution_decisions` et `current_resolution_decision_observations` exposent la dernière décision et ses observations sans supprimer ni modifier l'historique.

**Frontière de validation — responsabilité du résolveur et de son adaptateur de persistance**

Le schéma SQL contrôle la cohérence interne des enregistrements et des preuves qui lui sont présentées ; il ne constitue pas, à lui seul, une autorité de qualification des fournisseurs :

- Le SQL vérifie que la collecte et l'observation portent le même source_id et le même source_kind, puis que la décision OFFICIAL ne sélectionne que des observations déclarées official. Il ne peut pas démontrer que le fournisseur est réellement officiel pour l'organisation concernée, ni qu'il est autorisé à documenter le champ concerné.
- Avant toute insertion, le résolveur/adaptateur de confiance doit donc valider source_id, source_kind, l'organisation, le champ et le type d'entité à partir du registre de sources et des règles d'admissibilité (source_registry et eligible_sources). Une classification déclarée par un collecteur ne doit jamais être acceptée comme preuve suffisante.
- Pour CONFIRMED, le SQL vérifie l'existence d'une relation independent enregistrée, courante et limitée au champ exact entre chaque paire de sources sélectionnées. Il ne peut pas vérifier la véracité documentaire de la preuve. Le résolveur doit qualifier cette preuve avant insertion ; une relation absente, ambiguë, non vérifiée ou seulement unknown/same_origin interdit CONFIRMED.
- Le résolveur doit également fournir les observations sélectionnées et alternatives réellement issues de son calcul, conserver la provenance et les codes de raison, et rejeter toute divergence de fiabilité ou de valeur avant l'adaptateur SQL.

Les tests SQL synthétiques couvrent notamment les identités candidates non vérifiées, les observations d'un autre champ ou type d'entité, les observations multiples d'une même source, l'indépendance de chaque paire dans un groupe de trois sources, et les permissions des deux tables et deux vues pour les rôles publics et backend. Les scénarios négatifs vérifient le SQLSTATE attendu : `P0001` pour les rejets métier, `42501` pour les refus de privilèges du rôle `service_role`, et `unique_violation` pour les doublons/fourches. Ils ne doivent pas intercepter une erreur quelconque, car une erreur de syntaxe ou de construction du test pourrait autrement être prise à tort pour un rejet métier réussi. Deux défauts de construction ont été corrigés dans la PR #166 : la colonne `supersedes_decision_id` manquait dans le test négatif à trois sources, et le test du mauvais champ utilisait une entité canonique incompatible avec la décision remplacée, ce qui le faisait échouer avant la validation du champ. La tête code/tests `7d1c6d29ac71eb814255f33cd2801f1ccd447c37` a passé les contrôles collecteur/PostgreSQL 17 éphémère [52200816057](https://github.com/Snip693Zz/mma-agenda/actions/runs/52200816057) et général [52200815245](https://github.com/Snip693Zz/mma-agenda/actions/runs/52200815245). Ces tests démontrent le respect des contraintes structurelles lorsque les enregistrements et preuves attendus sont fournis ; ils ne valident ni la vérité des classifications de sources, ni la qualité des preuves d'indépendance, ni l'intégration de bout en bout. Cette frontière devra être reprise dans les contrats de l'adaptateur avant tout raccordement réel.

Le candidat SQL est testé uniquement sur PostgreSQL 17 éphémère, après les scripts des Phases 1 et 2. Il ne constitue pas une migration Supabase. Il n'ajoute pas encore de RPC d'écriture applicative, de connecteur, ni de raccordement du résolveur Python à une persistance réelle.

### 19.6 Accès, sécurité et immutabilité

- Le schéma `private` ne doit pas être ajouté aux schémas exposés par la Data API. Aucune permission de lecture ou d'écriture n'est accordée à `anon` ou `authenticated`.
- L'accès applicatif passe par des fonctions RPC dans `public` : `record_source_batch_v1(jsonb)` pour l'insertion transactionnelle et `read_source_observations_v1(jsonb)` pour les lectures backend strictement filtrées et paginées. Elles utilisent `SECURITY INVOKER`, `search_path = ''` et des références entièrement qualifiées vers `private.*`.
- Révoquer explicitement `EXECUTE` de `PUBLIC`, `anon` et `authenticated` ; accorder uniquement à `service_role`. Accorder à ce rôle le minimum requis sur le schéma privé et les tables : `INSERT` et `SELECT` seulement, sans `UPDATE`, `DELETE` ni `TRUNCATE`.
- Accorder explicitement `USAGE` sur le schéma `private` à `service_role` seulement, et aucun `USAGE` à `anon` ou `authenticated`. Activer RLS sur les tables privées comme défense supplémentaire, sans compter sur RLS seul : `service_role` contourne RLS. Les permissions SQL et la restriction de la fonction RPC restent déterminantes.
- Ne pas créer de nouvelle fonction `SECURITY DEFINER` pour contourner les permissions. Le modèle à examiner est celui de `record_ufc_report_v1(jsonb)`, déjà constaté comme `SECURITY INVOKER` et réservé à `service_role`.
- Les tables d'historique ne possèdent pas de colonne `updated_at`. Les rôles applicatifs n'obtiennent aucun droit de modification ou suppression. Un déclencheur bloquant `UPDATE`, `DELETE` et `TRUNCATE` peut ajouter une défense en profondeur.
- Les FK utilisent `RESTRICT` ; aucune suppression en cascade ne doit atteindre l'historique.
- L'insertion d'une enveloppe de collecte et de toutes ses observations doit être transactionnelle. Une erreur sur une observation invalide doit annuler tout le lot.
- Une relance avec le même identifiant et un contenu strictement identique peut être idempotente ; le même identifiant accompagné d'un contenu différent doit être rejeté, jamais écrasé.
- Ne conserver ni corps HTTP brut complet par défaut, ni cookies, en-têtes d'authentification, clés API ou secrets. Les valeurs utiles, preuves localisables, références et empreintes suffisantes sont conservées.

### 19.7 Déploiement progressif et stratégie de tests

**Étape A — conformité du contrat avant SQL : terminée.**

- **[Fait vérifié]** La PR #163 a aligné le rapport UFCalendar sur le contrat commun : enveloppe `counters`, `local_entity_id` explicite, identifiants de relation distincts entre collectes et couverture explicite des champs demandés mais non observés.
- **[Fait vérifié]** La PR #163 a été fusionnée le 27 décembre 2026 au commit `027de381b45ded50d2f7f65748fc55b92ec8c8df`. Les contrôles UFCalendar et généraux ont réussi sur sa tête finale.
- Aucun nouvel appel fournisseur n'a été nécessaire pour cette correction.

**Étape B — tests PostgreSQL éphémères : terminée (PR #164 fusionnée).**

- Le candidat est testé dans une base PostgreSQL 17 jetable créée par le service PostgreSQL déjà utilisé dans `.github/workflows/collector-tests.yml`. Le nouveau test crée une base distincte afin d'isoler ses objets des tests PostgreSQL existants.
- Le script `tests/postgres/source_observation_registry.sql` ne crée que les deux tables de phase 1 : `private.source_collections` et `private.source_observations`. Il ne s'agit pas d'une migration Supabase et il n'est pas destiné à être appliqué à une base hébergée.
- Le script teste les contraintes de données, les index ciblés, RLS, la FK `ON DELETE RESTRICT`, l'immutabilité, les droits minimaux, les RPC `record_source_batch_v1(jsonb)` et `read_source_observations_v1(jsonb)`, l'atomicité, l'idempotence et les filtres/paginations.
- Les RPC utilisent `SECURITY INVOKER`, `search_path = ''`, des références qualifiées et des droits d'exécution réservés à `service_role`. Les rôles `anon` et `authenticated` ne reçoivent aucun accès au schéma privé ni aux RPC.
- L'idempotence est vérifiée par comparaison du contenu de la collecte et de toutes ses observations ; un identifiant réutilisé avec un contenu différent est rejeté. Aucun contenu HTTP brut, secret ou jeton n'est ajouté.
- **Limite :** une réussite sur PostgreSQL standard valide le candidat SQL et les droits PostgreSQL simulés ; elle ne prouve pas à elle seule le comportement de la Data API Supabase ni la compatibilité avec une migration hébergée.
- **[Fait vérifié]** La CI de la PR #164 a réussi sur la tête code/test `870f9ddb93b7feae79d535f442db15475163fd6c` : [tests du collecteur 52159798393](https://github.com/Snip693Zz/mma-agenda/actions/runs/52159798393) et [vérification générale 52159798410](https://github.com/Snip693Zz/mma-agenda/actions/runs/52159798410). Après le commit documentaire `501443488e2b4d0a72ce99f913ee05901b187d4e`, les deux workflows ont également réussi sur cette tête : [collecteur 52160059071](https://github.com/Snip693Zz/mma-agenda/actions/runs/52160059071) et [vérification générale 52160059106](https://github.com/Snip693Zz/mma-agenda/actions/runs/52160059106). Le nouveau test du registre PostgreSQL a réussi, de même que les tests PostgreSQL PFL existants, la suite Python et les tests navigateur.
- Trois exécutions intermédiaires ont échoué sur des défauts du script de test (rôle `service_role` sans `BYPASSRLS`, terminateur d'un bloc SQL, puis assertion de privilège inversée) ; les trois causes ont été corrigées et le run final est entièrement réussi.
- La PR #164 a été fusionnée dans `main`. La réussite CI valide le candidat sur PostgreSQL 17 éphémère, pas le comportement de la Data API Supabase. Aucune migration hébergée ni validation de la Data API n'en découle.

**Étape C — migration hébergée éventuelle : non commencée.**

Une migration ne sera proposée qu'après validation du candidat, réussite des tests PostgreSQL, vérification d'un environnement réellement isolé, revue des permissions, vérification de l'historique des migrations et préparation d'un retour arrière. La première migration hébergée ne devra contenir que les objets de la phase 1. Elle ne doit ni modifier les tables métier existantes ni activer la publication secondaire.

### 19.8 Critères d'arrêt

Arrêter avant toute écriture hébergée si : l'environnement de test est inactif ou non isolé ; les permissions effectives ne sont pas démontrées ; l'API REST ne peut pas appeler la RPC avec le rôle attendu ; le contrat réel ne passe pas sa validation ; l'identité d'une observation est ambiguë ; la transaction ne garantit pas l'atomicité ; une suppression en cascade peut atteindre l'historique ; ou la migration ne peut pas être reconstruite et annulée de façon maîtrisée.


### 19.9 Durcissement des contrats de persistance — PR #170 fusionnée

Cette sous-section décrit le candidat préparé dans la PR #170, fusionnée dans `main` au commit `50c3e49822171313df491b5dc6c14655c8d1bf6a`. Elle ne décrit ni une migration hébergée ni un raccordement opérationnel.

- **Phase 1 — rejeu exact :** la RPC `record_source_batch_v1` doit traiter une collecte déjà enregistrée comme un instantané immuable. Le rejeu exige le même ensemble complet d'identifiants d'observation et le même contenu de chaque ligne. Même nombre de lignes ne suffit pas : une observation remplacée, ajoutée, supprimée ou modifiée est rejetée.
- **Sérialisation sans privilège de modification :** la collection est protégée par un verrou consultatif transactionnel dérivé de `collection_id`. Un `SELECT FOR UPDATE` serait incompatible avec l'absence de privilège `UPDATE` accordé au rôle applicatif ; aucun droit de modification n'est ajouté pour obtenir le verrou.
- **Identifiants canoniques :** le connecteur UFCalendar et les fixtures utilisent `ufcalendar_rest`. Les `organization_scope` sont normalisés en minuscules à la frontière de l'adaptateur et dans l'écriture des liens d'identité. Les identifiants de source et les portées doivent avoir la même représentation dans les observations, les liens et les lignées.
- **Phase 2 — `record_identity_batch_v1(jsonb)` :** un lot transactionnel contient les entités canoniques, décisions de lien d'identité et lignées. Un `request_id` stable, une empreinte SHA-256 du contenu (64 caractères hexadécimaux) et un verrou consultatif empêchent qu'une reprise avec un contenu différent soit acceptée. Les identifiants de décision restent fournis explicitement par le lot.
- **Phase 3 — `record_resolution_batch_v1(jsonb)` :** les décisions et leurs liens aux observations sont écrits dans la même transaction. Une décision existante est un instantané : une reprise peut rejouer ses liens identiques, mais ne peut pas lui ajouter de nouvelles observations après coup. Les contrôles différés continuent de vérifier la preuve et l'identité canonique au commit.
- **Cohérence des lignées :** une relation `same_origin` exige que `upstream_source_id` appartienne à la paire `source_a_id`/`source_b_id`. Le contrôle est appliqué par la contrainte SQL et vérifié par un scénario négatif ; il correspond à la règle déjà appliquée par le résolveur.
- **Lecture — `read_resolver_context_v1(jsonb)` :** le filtre `collection_id` est obligatoire ; les observations sont paginées par ordre déterministe (`observed_at`, `observation_id`) avec une limite maximale. La réponse rassemble aussi les liens d'identité courants, les lignées pertinentes et les décisions courantes pour les observations de la page.
- **Permissions :** les trois nouvelles RPC candidates utilisent `SECURITY INVOKER`, `search_path = ''`, des références qualifiées et un `EXECUTE` réservé à `service_role`. Le schéma `private` reste non exposé ; les rôles publics ne reçoivent aucun accès. Les tests vérifient explicitement `prosecdef`, `proconfig` et les droits `EXECUTE` des trois fonctions.
- **Reprises Python :** `build_resolution_records` accepte un `request_id` UUID et dérive les identifiants de décision par UUIDv5 à partir de la clé de requête et de la clé canonique entité/champ. Le même lot préparé avec la même clé reproduit ainsi les mêmes identifiants.

**Validation CI après correction :** les tests UFCalendar hors ligne [52225357271](https://github.com/Snip693Zz/mma-agenda/actions/runs/52225357271), la suite collecteur/PostgreSQL 17 éphémère [52225357218](https://github.com/Snip693Zz/mma-agenda/actions/runs/52225357218) et la vérification générale [52225357231](https://github.com/Snip693Zz/mma-agenda/actions/runs/52225357231) ont réussi sur la tête code/tests `895c5e77fd674f77561d1f013b860875c5580340`. Le job PostgreSQL a exécuté les scripts Phase 1 à 3, les trois RPC candidates, les scénarios d'atomicité et le test concurrent ; ce dernier a attendu 1 991 ms avant de retourner `already_recorded`.

**Limites de validation :** ces RPC et la table de suivi des requêtes restent des objets de test dans `tests/postgres/resolver_persistence_rpcs.sql`. Ils ne sont pas présents dans Supabase hébergé. Les tests PostgreSQL 17 éphémères ne valident pas la couche PostgREST/Data API, le client Python Supabase, ni un flux de persistance de bout en bout. Le client Python de lecture du contexte est préparé séparément dans la PR #171. La migration hébergée, le bootstrap des identités et l'activation d'une écriture réelle restent des étapes séparées et soumises à autorisation.


### Lecture paginée du registre — garde-fous du client

Le lecteur Python candidat de la PR #171 n'accepte que des URL explicitement listées dans `SUPABASE_ALLOWED_URLS`. Les projets Supabase hébergés nécessitent un opt-in séparé (`SUPABASE_ALLOW_HOSTED_PROJECT=true`) ; les tests doivent cibler un environnement local ou jetable, jamais la production. La correction snapshot de cette PR crée une photographie temporaire privée du contexte dans une seule instruction SQL/MVCC, puis lit toutes les pages depuis cette photographie. Le contexte associé est transmis une seule fois sur la première page ; le lecteur vérifie l'identifiant du snapshot, la collecte, la pagination et le nombre total d'observations. La création écrit uniquement dans la table temporaire de snapshots, sans modifier les données métier. Les RPC et la table restent des candidats de test PostgreSQL 17 éphémère, non déployés dans Supabase hébergé.


## 23. Snapshot cohérent du contexte de résolution — PR #171

### Raison d'être

Une RPC par page ne garantit pas que les vues courantes d'identité, de lignée et de décision restent inchangées entre deux appels. Les contrôles de doublons contradictoires ne détectent pas toutes les mutations possibles. Le lecteur ne doit donc pas agréger plusieurs lectures indépendantes des vues courantes.

### Contrat candidat

- `public.create_resolver_context_snapshot_v1` capture la collecte, ses observations et le contexte courant associé dans une seule instruction SQL `INSERT ... SELECT`. Les CTE matérialisées et toutes les lectures de tables/vues sont évaluées sous le même snapshot MVCC de cette instruction.
- Le résultat est conservé dans `private.resolver_context_snapshots`, table temporaire privée contenant le JSONB du contexte, un UUID de snapshot, la collecte, la date de création et la date d'expiration.
- `public.read_resolver_context_snapshot_v1` ne relit aucune vue courante : elle extrait les observations par offset/limite depuis le JSONB capturé. Les identités, lignées, décisions et liens de décisions sont transmis une fois, sur la première page.
- Le client exige le même UUID de snapshot sur chaque page, la même collecte et le nombre total d'observations annoncé à la création. Toute expiration, incohérence ou pagination incomplète entraîne un refus du contexte complet.
- Durée par défaut et maximum : 900 secondes. Les tests peuvent raccourcir cette durée. Une création supprime les snapshots déjà expirés ; aucun cron de nettoyage n'est défini dans cette PR.
- Plafond de 50 000 observations par snapshot. La volumétrie JSONB des vues associées doit être observée avant tout déploiement.

### Sécurité et conséquences

- Les snapshots ne sont pas des données métier ni des données publiques. La table est dans `private`, RLS activée, droits directs retirés à `PUBLIC`, `anon` et `authenticated`. Les deux RPC sont réservées à `service_role`.
- La création est une écriture SQL temporaire. Le client ne modifie jamais les observations, les identités, les lignées, les décisions ni les tables de publication.
- Le lecteur n'est donc plus « lecture seule » au sens strict ; il est sans écriture métier. Cette distinction doit rester explicite dans les noms, la documentation et les autorisations.
- Les collecteurs, quotas des fournisseurs, UFCalendar, workflows métier et site public ne sont pas modifiés par le snapshot. Le futur résolveur devra demander le snapshot avant de lire son contexte.
- Les scripts restent des candidats de test PostgreSQL 17 éphémère ; ils ne sont ni des migrations ni des RPC présentes dans Supabase hébergé. Aucun appel hébergé ni raccordement au résolveur n'est autorisé par cette PR.


## 24. Validation PostgREST locale et préparation du déploiement — PR #180 (28 décembre 2026)

### Validation technique livrée

- La PR [#180](https://github.com/Snip693Zz/mma-agenda/pull/180) a été fusionnée au commit `be5118f278cba54965351002620accb6fe877856`.
- Le lecteur `collector/registry_supabase_reader.py` utilise désormais un transport HTTPX explicite pour appeler les RPC PostgREST. Il contrôle l'URL autorisée, la même origine, le chemin REST hébergé attendu et l'opt-in distinct requis pour un projet Supabase hébergé.
- La CI lance PostgreSQL 17 et PostgREST v16.8 dans un environnement local jetable. Le test vérifie l'appel HTTP réel, le bearer de `service_role`, le refus du rôle anonyme, la pagination et le rejet d'une URL REST sur une autre origine.
- Les cinq workflows post-fusion sur le commit `be5118f` ont réussi : collecteur, agenda, découverte MMA sans écriture, daily-refresh et GitHub Pages (voir [PROJECT_STATUS.md](PROJECT_STATUS.md), section 73).

### Limites persistantes

- Cette validation PostgREST est locale : aucun appel à la Data API Supabase hébergée n'a été effectué.
- Le lecteur crée un snapshot temporaire privé ; il réalise donc une écriture SQL technique limitée, sans écriture des observations, identités, lignées, décisions métier ou publications.
- Le lecteur n'est raccordé à aucun collecteur, résolveur, workflow de production, persistance métier ou publication secondaire.
- Les cinq scripts SQL des Phases 1 à 3, des RPC et des snapshots restent sous `tests/postgres/`. Ils sont conçus pour PostgreSQL 17 jetable et contiennent des fixtures et scénarios de test. Ils ne constituent pas des migrations Supabase.

### Audit de compatibilité hébergée — 28 décembre 2026

- Les 36 migrations enregistrées dans Supabase de production correspondent exactement aux 36 fichiers de `supabase/migrations/` par version et nom.
- Le schéma applicatif `public` contient 13 tables historiques. Le schéma `private` est absent et aucun objet du registre commun n'est déployé.
- Le projet Supabase de test était inactif au dernier contrôle. La production n'est pas un environnement de répétition.
- Avant tout déploiement, extraire des migrations dédiées à partir des scripts candidats, reconstruire une base jetable avec les 36 migrations historiques, appliquer les nouvelles migrations, puis contrôler schéma, ACL, RLS, fonctions, vues et PostgREST local. Vérifier aussi les privilèges par défaut et la configuration Data API hébergée.
- Le déploiement hébergé, le bootstrap des identités vérifiées, le raccordement du lecteur et toute écriture ou publication restent des étapes séparées soumises à autorisation explicite.


## 25. Migrations dédiées du registre — PR #182 fusionnée (28 décembre 2026)

### Lot candidat

La PR [#182](https://github.com/Snip693Zz/mma-agenda/pull/182) a été fusionnée par squash au commit dc084951e0ade3103a40cb9fffeb156dd1d076af. Elle extrait le DDL/RPC des cinq scripts de test dans cinq migrations ordonnées :

1. `20261228120100_create_source_observation_registry.sql` — collectes et observations immuables.
2. `20261228120200_create_canonical_identity_lineage.sql` — entités canoniques, décisions de lien et lignées.
3. `20261228120300_create_resolution_decision_history.sql` — historique des décisions champ par champ et liens aux observations.
4. `20261228120400_create_registry_persistence_rpcs.sql` — idempotence et RPC de persistance/lecture.
5. `20261228120500_create_resolver_context_snapshots.sql` — snapshots cohérents et lecture paginée.

Le lot crée neuf tables privées, quatre vues privées et sept RPC publiques `SECURITY INVOKER`. Les tables activent RLS ; l'accès direct est retiré aux rôles publics ; les RPC sont réservées à `service_role`. Aucun backfill des 13 tables métier historiques n'est inclus. Le registre serait vide après son éventuel déploiement initial.

### Validation CI locale

- La CI [run 52282570376](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570376) rejoue les 36 migrations historiques puis les cinq migrations candidates sur PostgreSQL 17 jetable. Le contrôle final observe neuf tables privées et quatre vues privées.
- Les données synthétiques de la base reconstruite sont ensuite utilisées par PostgREST v16.8 local. Les trois tests d'intégration passent : appels RPC, rôle de service, refus anonyme, pagination et lecture du snapshot.
- Les contrôles généraux [run 52282570365](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570365) réussissent également. Aucun appel à la Data API Supabase hébergée n'est effectué.

### Exceptions et limite de reproductibilité historique

- La migration PFL `20261118013511` contient un bloc de test de rollback dépendant d'une collecte réelle précise. Le rejeu local conserve le DDL/RPC et omet uniquement ce bloc de test, absent d'une base vierge.
- La migration UFC `20261205033218` suppose que `record_ufc_report_v1` accepte déjà `update_event_proposal`. La fonction de production le prend actuellement en charge, mais aucune migration antérieure enregistrée ne contient cet ajout.
- **[Faits vérifiés]** Le code `collector/ufc_proposals.py` commence à émettre `update_event_proposal` dans le commit `fce53f37e0329e7dda73681372dbadf8cdd73dbe` du 14 novembre 2026. La migration initiale `20261112134208` ne contient pas cette branche, `20261117212142` ne l'ajoute pas, et `20261205033218` suppose qu'elle existe déjà. La fonction de production lue actuellement contient `update_event_proposal` et `card_update_proposal`.
- Aucune proposition ni aucun rapport conservé consulté ne montre une utilisation effective de `update_event_proposal` ; le run UFC du 14 novembre examiné contient `create_event_proposal`. Les journaux PostgreSQL accessibles pour cette date ne fournissent aucune trace exploitable permettant d'identifier l'opération.
- L'écart de versionnement est confirmé ; l'hypothèse d'une modification SQL directe hors migration reste plausible, mais l'auteur, le mécanisme et la date exacte ne sont pas établis.
- Un shim de test reconstruit cette précondition uniquement dans PostgreSQL jetable afin de pouvoir exécuter la migration du 5 décembre. Ce shim n'est pas un élément du lot de production et ne doit pas être déployé.
- La concordance des 36 versions/noms ne suffit donc pas à établir une reconstruction SQL exacte. Avant tout déploiement reproductible, définir une stratégie de référence/reconstruction qui explicite cette précondition sans réécrire les migrations déjà appliquées. Le shim demeure exclusivement test-only.

### Limites opérationnelles

- La PR #182 est fusionnée, mais aucune migration n'a été appliquée à Supabase hébergé ; le schéma `private` et le registre restent absents de la production. La PR #183 renforce les tests sur les objets réellement migrés, sans modifier les cinq migrations de production.
- Le lecteur n'est raccordé à aucun workflow de production ; aucune observation réelle, identité, décision, publication ou donnée métier n'est écrite.
- Le déploiement hébergé, la résolution de l'écart historique, le bootstrap d'identités vérifiées et le raccordement des collecteurs sont des étapes séparées, chacune soumise à autorisation explicite.

### Revalidation des preuves des décisions courantes — correctif PR #182

La vue `private.current_resolution_decisions` ne doit pas assimiler « dernière décision enregistrée » et « résolution encore valide ». Elle expose `evidence_is_current`, recalculé à partir des historiques courants :

- Pour une décision `RESOLVED`, chaque observation sélectionnée doit encore être liée par une identité courante `verified` à la même entité canonique.
- Pour une décision `CONFIRMED`, chaque paire de sources sélectionnées doit conserver une lineage `independent` spécifique au champ. Toute lineage courante `same_origin` ou `unknown`, globale ou spécifique au champ, invalide la confirmation.
- Les décisions invalidées restent append-only et consultables dans les vues privées avec `evidence_is_current=false`. La vue des observations expose `identity_is_current` par observation.
- Le lecteur `read_resolver_context_v1` et le créateur de snapshots excluent explicitement toute décision dont `evidence_is_current` n'est pas vrai, ainsi que les liens d'observation associés. Le filtrage ne dépend donc pas de la vigilance de chaque consommateur : aucune décision périmée n'est transmise comme résolution utilisable.
- Un snapshot déjà créé conserve le contexte valide capturé à l'époque. Un nouveau snapshot n'inclut pas une décision `CONFIRMED` dès qu'une seule identité sélectionnée est rejetée, même si une autre identité sélectionnée reste vérifiée. Le test PostgreSQL dédié couvre ce scénario de bout en bout pour le lecteur RPC et les snapshots ; il a réussi sur PostgreSQL 17 dans le run CI #565.
- Tests de régression réussis sur PostgreSQL 17 jetable dans [run #563](https://github.com/Snip693Zz/mma-agenda/actions/runs/52317458242), avec tests d'identité rejetée, de lineage devenue `unknown`, de lecteur RPC et de snapshots avant/après mutation.

Ce correctif est dans la PR #182, toujours non fusionnée. Il n'est pas déployé dans Supabase hébergé. La revue finale, la fusion et le déploiement restent des étapes séparées.

## 26. Première couche commune de registre des sources — PR #184 (28 décembre 2026)

### État livré

La PR [#184](https://github.com/Snip693Zz/mma-agenda/pull/184) a été fusionnée par squash au commit `ab923b350d8532c93b94f33b90bbbb4ba36b5c75`. Elle ajoute une couche de contrat et de validation indépendante des fournisseurs dans `sources/common/` :

- `SourceDefinition` déclare un identifiant stable de source, sa nature et les champs autorisés par organisation. Les dérogations de nature au niveau du champ permettent de représenter les cas où un fournisseur documente certains champs comme source officielle et d'autres comme source secondaire.
- `SourceRegistry` valide les métadonnées de collecte, la portée organisationnelle, le type d'entité, le champ canonique et la nature de source. Les déclarations sont explicites ; les observations ne peuvent pas s'attribuer elles-mêmes une autorité.
- Le catalogue `CANONICAL_FIELD_CATALOG_VERSION = "1.0-draft"` limite les champs à une liste connue. Cette liste est un contrat provisoire à confronter aux connecteurs et au modèle métier avant stabilisation.
- `validate_source_relationships` exige un registre contenant les deux sources, un périmètre de champ pour toute déclaration d'indépendance et une preuve compatible. La preuve `shared_origin_documentation` ne peut pas soutenir `independent`. Une relation `unknown` reste explicitement non indépendante.
- `qualify_discipline` distingue les entités organisation, événement et combat. L'exception historique des organisations UFC, PFL, ARES et Hexagone s'applique uniquement aux observations officielles d'événements et de combats. Pour une source secondaire, une discipline MMA exige une origine explicite : discipline propre à l'entité, héritage documenté de l'organisation avec preuve `organization_scope_sport` correspondant à la même organisation, ou origine effective du fournisseur déclarée indéterminée.
- Les tests synthétiques du paquet commun sont exécutés par le workflow existant `.github/workflows/collector-tests.yml` ; le workflow inclut aussi les chemins `sources/common/**` dans ses déclencheurs.

### Limites et frontière d'intégration

- Le paquet ne contient aucun client réseau, appel API, accès base de données ou code de publication.
- Aucun adaptateur existant (UFCalendar ou autre) n'est modifié ou raccordé à cette couche.
- Le registre n'est pas chargé depuis une configuration réelle de fournisseurs ; aucune source réelle n'est enregistrée par cette PR.
- Le paquet ne persiste aucune collecte, observation, identité, lignée ou décision. Il ne rend pas les RPC/migrations Supabase opérationnelles et ne déploie rien.
- Les 37 tests unitaires dédiés et les contrôles généraux de la PR ont réussi avant fusion : [collecteur et paquet commun](https://github.com/Snip693Zz/mma-agenda/actions/runs/52348341849), [vérification générale et navigateur](https://github.com/Snip693Zz/mma-agenda/actions/runs/52348341900).

### Étape suivante recommandée

La stabilisation du catalogue, les déclarations techniques des connecteurs et les scénarios synthétiques multi-sources sont traités dans la PR [#187](https://github.com/Snip693Zz/mma-agenda/pull/187), décrite dans la section 27. Cette PR reste distincte de tout raccordement opérationnel. La couche commune est une fondation ; elle ne doit pas être présentée comme une collecte secondaire opérationnelle.



## 27. Stabilisation du contrat commun et projection UFCalendar — PR #187 fusionnée (28 décembre 2026)

### Déclaration technique et autorisation de confiance

La PR [#187](https://github.com/Snip693Zz/mma-agenda/pull/187) a été fusionnée par squash dans `main` au commit `b8c448e1cbb164867920cd28d1e92d2ff712e3a2`. Elle complète la couche commune sans la raccorder à un flux de production.

- `SourceDefinition` reste l'autorisation de confiance : nature officielle/secondaire, organisations et champs admissibles. Une déclaration technique ne peut jamais accorder cette confiance.
- `SourceDeclaration` décrit le connecteur : identifiant stable, nom d'affichage, version, méthode, URL de référence et attribution éventuelle.
- La déclaration technique est facultative source par source. Lorsqu'une source possède une `SourceDeclaration`, sa collecte doit porter la même `connector_version` ; une version absente ou différente est rejetée. Une source qui possède seulement une `SourceDefinition` valide reste admissible sans déclaration technique ni version de connecteur. La confiance reste exclusivement déterminée par `SourceDefinition`.
- Les URL de référence doivent être des URL HTTP(S) correctement formées, avec un hôte valide et un port valide lorsqu'il est précisé, sans espaces ou antislash dans l'autorité, identifiants, paramètres de requête ou fragments. Aucun secret n'est requis ou enregistré.
- Les tests multi-sources vérifient séparément les sources officielles et secondaires, les champs non autorisés, les lignées indépendantes, les republications de même origine et les relations inconnues.

### Projection UFCalendar vers le catalogue canonique

Une fonction pure `canonicalize_field_observations` projette les observations historiques du rapport UFCalendar vers les chemins canoniques. Elle n'est appelée ni par le rapport opérationnel ni par un workflow de collecte.

- `fight.sport` devient `fight.discipline`. La valeur normalisée porte explicitement `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED` : le système ne prétend pas connaître si le sport est propre au combat ou hérité de l'organisation.
- `fight.fighter_a.name` et `fight.fighter_b.name` sont regroupés dans `fight.opponents` uniquement si les métadonnées communes (version du contrat, nature de source, enregistrement source, organisation, parenté, horodatages et identité locale) concordent. Les preuves doivent avoir une URL et un type cohérents ; les doublons ou divergences sont diagnostiqués et la paire n'est pas convertie. Il s'agit de noms d'affichage uniquement ; aucun identifiant de combattant local ni rapprochement d'identité n'est déduit.
- `fight.scheduled_rounds` devient `fight.rounds`.
- `fight.weight_class`, `fight.order` et `fight.status` conservent leurs chemins canoniques.
- `event.sport` reste non mappé tant que sa sémantique d'héritage n'est pas établie. Il n'est pas converti en `event.discipline`.
- `fight.section` reste non mappé. Le pilote observe cette valeur sur une ligne de combat, mais ne fournit pas d'identité de carte permettant de la rattacher sûrement à `card.section`. Aucun identifiant de carte n'est inventé.
- Les chemins non mappés sont conservés dans les diagnostics et la couverture ; la projection ne modifie pas les objets d'entrée ni les chemins historiques du rapport.

L'échantillon archivé utilisé par le test contient un événement et 13 combats. La projection produit 80 observations canoniques et signale les valeurs de discipline d'événement et de section de combat non mappées. Ce résultat valide une transformation hors ligne ; il ne prouve ni une collecte actuelle ni une persistance.

### Confrontation au schéma métier versionné

L'examen en lecture seule de la migration historique `20261112081305_create_mma_agenda_v5_schema.sql` montre notamment :

- `events` porte des colonnes comme `org`, `title`, `event_date` et `place`.
- `event_cards` porte notamment `event_id`, `position`, `name`, `start_at` et `level`.
- `fights` porte notamment `event_id`, `card_position`, `position`, `fighter_a` et `fighter_b`.
- `fighters` porte notamment `name`, `record` et `url`.

Le catalogue canonique est un vocabulaire métier, pas une copie des colonnes SQL. Certains champs ont une correspondance directe ou approchante (titre/date d'événement, nom de section, adversaires, position, nom de combattant). D'autres — discipline, catégorie de poids, nombre de rounds, règles, résultat, statut et fuseau — ne disposent pas tous d'une colonne dédiée dans ce schéma historique. Leur présence dans le catalogue ne signifie donc pas qu'ils sont persistés. Aucune migration, table, colonne, RPC ou écriture Supabase n'est ajoutée par la PR #187. Cette vérification porte sur le fichier de migration versionné ; elle ne constitue pas un nouvel audit du schéma hébergé.

### Vérifications et limites

Les contrôles historiques sur le commit de code correctif `e19b82fcc96ed2b297e1652eb28400a7be4e9764` ont réussi :

- Tests hors ligne UFCalendar, 77 tests : [run 52359834151](https://github.com/Snip693Zz/mma-agenda/actions/runs/52359834151).
- Tests collecteur et registre commun (45 tests), PostgreSQL 17 jetable, rejeu des migrations, PostgREST local, concurrence et tests d'intégration : [run 52359834094](https://github.com/Snip693Zz/mma-agenda/actions/runs/52359834094).
- Vérification générale, syntaxe, actionlint, tests du contrat commun d'observation et navigateur : [run 52359834818](https://github.com/Snip693Zz/mma-agenda/actions/runs/52359834818).

Un premier passage a révélé une erreur dans la fixture du nouveau test de déclaration partielle ; elle a été corrigée avant le commit validé. La revue finale a ensuite renforcé la validation syntaxique des URL de référence et ajouté des cas négatifs pour les hôtes avec espaces, les ports invalides ou nuls et les URL IPv6 mal formées. Les trois workflows sur la tête finale de code `58de9b8` ont réussi : [UFCalendar hors ligne](https://github.com/Snip693Zz/mma-agenda/actions/runs/52371931544), [collecteur/Python](https://github.com/Snip693Zz/mma-agenda/actions/runs/52371931520) et [général/navigateur](https://github.com/Snip693Zz/mma-agenda/actions/runs/52371931508). Les trois workflows de la tête documentaire finale avant fusion ont également réussi : [UFCalendar](https://github.com/Snip693Zz/mma-agenda/actions/runs/52372320081), [général/navigateur](https://github.com/Snip693Zz/mma-agenda/actions/runs/52372320051) et [collecteur/Python](https://github.com/Snip693Zz/mma-agenda/actions/runs/52372320100).

Aucun appel à UFCalendar ou à un autre fournisseur, aucune consommation de quota, aucun lancement manuel de workflow métier, aucune migration hébergée, aucune écriture Supabase et aucune publication n'ont été effectués par cette PR. Après fusion, le workflow collecteur/Python [run 52379888008](https://github.com/Snip693Zz/mma-agenda/actions/runs/52379888008) a réussi sur le commit de fusion. Son rapport recense 1 116 tests réussis, 3 ignorés et 1 293 sous-tests réussis, sans échec ni erreur. Aucun daily-refresh, contrôle général/navigateur ou déploiement Pages post-fusion n'a été retrouvé au contrôle. Ces résultats ne valent ni audit Supabase hébergé ni validation de collecte/publication en production.

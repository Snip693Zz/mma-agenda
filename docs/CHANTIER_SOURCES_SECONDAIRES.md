# Chantier — intégration des sources secondaires

Dernière mise à jour documentaire : 26 décembre 2026.

Cette fiche organise l'évaluation et l'intégration éventuelle des sources secondaires. Elle distingue les annonces des fournisseurs, les recherches documentaires, les tests ponctuels rapportés et les intégrations réellement présentes dans le dépôt. Les quotas, offres et endpoints peuvent évoluer : les revalider avant toute utilisation.

## 1. Objectif et règles métier

Les sources secondaires doivent améliorer la couverture, détecter plus tôt les événements, enrichir les cartes et apporter des données historiques ou statistiques lorsque cela est utile.

Règles impératives :
- Les organisations multidisciplinaires peuvent être admises après vérification de leur identité, de leur couverture et de la fiabilité des données.
- Distinguer la discipline de l'organisation, de l'événement et de chaque combat. Dans la première phase, seuls les événements et combats identifiés comme MMA peuvent alimenter la publication MMA ; préparer toutefois l'architecture pour les autres disciplines UFCalendar, qui seront ajoutées progressivement après validation.
- Une discipline inconnue ne doit jamais être supposée MMA. Conserver la valeur source, la valeur normalisée, la provenance et la fiabilité lorsque disponibles ; l'héritage automatique de discipline n'est pas validé.
- En cas de doute sur l'identité, la discipline ou la provenance, classer l'entrée comme non résolue plutôt que de l'intégrer par approximation.
- Les quatre organisations historiques UFC, PFL, ARES et Hexagone MMA conservent leurs collectes officielles. Cette protection n'interdit pas à une source secondaire admissible de compléter un champ absent, y compris pour ces organisations, lorsque le moteur commun sera prêt ; une valeur officielle pertinente et actuelle ne doit jamais être écrasée.
- UFCalendar est actuellement limité par le code livré à un rapport seul UFC/PFL. Ce périmètre technique ne limite pas la stratégie cible et ne signifie pas que les autres organisations sont exclues.
- Les organisations multidisciplinaires sont admissibles. Qualifier séparément la discipline de l'organisation, de l'événement et de chaque combat ; une discipline inconnue ne vaut jamais MMA. Préparer l'architecture pour les autres disciplines, qui seront activées progressivement après validation spécifique.
- Une API, un flux ICS ou une donnée structurée ne rend jamais une information officielle. La qualification secondaire est conservée champ par champ.
- Le premier pilote UFCalendar reste en mode rapport uniquement : aucune écriture Supabase et aucune publication.

## 2. Stratégie permanente API-first et accès

Pour chaque fournisseur, rechercher et évaluer dans cet ordre :
1. API gratuite adaptée et documentée.
2. Flux structuré gratuit (ICS, JSON, XML ou équivalent).
3. Endpoint public ou interface technique accessible par un parcours normal.
4. Extraction HTML directe.
5. Navigateur automatisé en dernier recours.

Ce classement guide la recherche ; il ne rend pas une API automatiquement préférable. Comparer couverture, qualité, fraîcheur, fiabilité, simplicité, quotas, coût total nul et maintenance.

**Décision du propriétaire du 22 décembre 2026 sur les conditions d'utilisation :** ne pas abandonner automatiquement une source ni interrompre son évaluation uniquement parce que ses conditions d'utilisation sont floues, restrictives ou difficiles à interpréter. Consigner ce que le fournisseur annonce, les incertitudes et les risques éventuels, puis présenter les faits au propriétaire. L'incertitude sur les conditions n'est pas, à elle seule, un motif technique pour écarter une source.

Cette décision ne permet pas de contourner un contrôle technique : ne pas contourner une authentification, un CAPTCHA, une protection anti-automatisation, un quota, une limitation de débit ou un blocage volontaire. Ne pas multiplier les tentatives après un refus ou un blocage. Une accessibilité technique ne prouve pas, à elle seule, une autorisation juridique. Ne jamais présenter une appréciation juridique comme un fait vérifié.

## 3. Fiche d'évaluation obligatoire par fournisseur

Pour chaque fournisseur, tenir à jour :
- existence d'une API gratuite et statut de la documentation ;
- URL de la documentation et endpoint réellement testé ;
- format et version (REST JSON, ICS, XML, HTML, autre) ;
- quotas par mois, jour et minute, limites de pagination et politique de dépassement ;
- clé ou compte nécessaire et modalités normales d'obtention ;
- coût total réel, y compris crédits et dépendances ;
- conditions affichées par le fournisseur, attribution demandée, droits annoncés de stockage, cache, affichage et réutilisation, ainsi que les incertitudes ;
- organisations admissibles couvertes et méthode de filtrage ;
- champs réellement disponibles : événement, date, lieu, carte, combats, sections, résultats, historique, statistiques ;
- fréquence de mise à jour et métadonnées de modification ;
- stabilité, erreurs, limites connues et dépendances ;
- méthode de secours et date de dernière vérification.

Distinguer systématiquement « annoncé par le fournisseur », « rapporté par un tiers », « testé sans clé », « testé avec clé », « intégré dans le dépôt » et « utilisé en production ». Ne pas inscrire « gratuit » comme fait établi lorsque les pages du fournisseur se contredisent.

## 4. Fournisseurs étudiés

### 4.1 UFCalendar — pilote REST en mode rapport seul

**Méthode et documentation technique vérifiées le 26 décembre 2026**
- API REST JSON authentifiée par Bearer ; documentation développeur et OpenAPI consultées.
- OpenAPI consultée : version 1.8.1, spécification OpenAPI 3.1.0. Les réponses REST utilisent l'enveloppe `data` et `meta`.
- Endpoints principaux du pilote : `GET /v1/events`, `GET /v1/events/{idOrSlug}` et `GET /v1/changes`.
- `GET /v1/events` fournit notamment l'identifiant, l'organisation, le titre, `starts_at`, le fuseau `tz`, la discipline `sport` et les informations de pagination.
- La fiche détaillée renvoie la carte dans `data.card`. Chaque combat peut notamment exposer `id`, `ordering`, `card_section`, `status`, `sport`, `is_main`, `weight_class`, `scheduled_rounds`, `fighter_a` et `fighter_b`.
- Le flux global `/v1/changes` renvoie une liste d'entrées avec `id`, `kind`, `before`, `after`, `observed_at` et un objet `event` (identifiant, slug, titre, organisation et date). Le flux des changements rattaché à une fiche événement ne doit pas être confondu avec ce flux global : il ne fournit pas le même objet `event`.
- Les changements de fusion de combattants portent les identifiants dans `after.merged_from_id` et `after.merged_into_id`. Les changements de combat peuvent porter l'identifiant dans `before.fight_id` ou `after.fight_id`. Les changements horaires utilisent notamment `starts_at_utc`, `prelims_utc` et `main_card_utc`.
- Le flux global de changements ne fournit pas nécessairement le fuseau de l'événement. Le pilote le récupère dans les observations de la liste des événements ; si le fuseau ou le rattachement manque, il conserve l'impact local comme non résolu au lieu d'inventer une date locale.
- Les combats annulés peuvent conserver un ancien `ordering` et une ancienne section. Ils doivent être conservés comme observations mais exclus du calcul de l'ordre actif. La déduplication des combats repose sur l'identifiant fournisseur, pas seulement sur la paire de combattants.
- La discipline `sport` est présente au niveau événement et combat. La discipline de l'organisation est fournie séparément par `/v1/orgs` ; le pilote actuel ne doit pas déduire cette valeur depuis la discipline d'un événement ou d'un combat.
- L'API documente pagination par curseur, ETag conditionnel, en-têtes de quota et réponse 429 avec `Retry-After`. Ne pas supposer qu'une réponse 304 est gratuite en quota ; compter prudemment chaque appel.

**Quota et accès**
- Le plan Free du compte du propriétaire a été rapporté comme 100 requêtes/mois et 10 requêtes/minute. Une lecture du compteur via le connecteur ChatGPT le 26 décembre a indiqué 50 requêtes utilisées sur 100 pour le compte interrogé ; il n'est pas établi que ce compteur utilise les mêmes identifiants que le secret éventuellement configuré dans GitHub Actions.
- Les secrets et clés ne doivent jamais être copiés dans les rapports, conversations ou fichiers du dépôt.
- Conformément à la demande du propriétaire du 26 décembre 2026, l'analyse des conditions d'utilisation d'UFCalendar est hors périmètre de ce chantier documentaire et technique.

**État vérifié après fusion au 26 décembre 2026**
- La PR [#139](https://github.com/Snip693Zz/mma-agenda/pull/139) est fusionnée par squash dans `main` au commit `d39f094da7fbe917768b511844948490bbe03288`.
- Le workflow post-fusion [51901955014](https://github.com/Snip693Zz/mma-agenda/actions/runs/51901955014) a terminé avec succès ; le job `browser` est réussi.
- Le pilote comprend un adaptateur REST, le parsing des événements, changements, cartes et disciplines, le filtrage des combats MMA actifs pour la comparaison, la déduplication par identifiant fournisseur et le traitement prudent des fusions d'identité.
- Le pilote reste strictement en rapport seul : pas d'écriture Supabase, pas de proposition persistée, pas de publication. Le workflow est manuel (`workflow_dispatch`) et plafonné à quatre appels API par exécution.
- Une exécution réelle antérieure à la correction finale de fusion a généré un rapport sans erreur après quatre appels API ; une carte UFC existante a été comparée avec 13/13 combats concordants. Cette validation ne couvre pas tous les cas de changement ou de divergence et ne constitue pas une intégration métier.
- Le périmètre du pilote exécuté est UFC/PFL uniquement. La présence d'OKTAGON, BKFC, KSW ou RIZIN dans les données fournisseur ne les rend pas automatiquement intégrées ou qualifiées.

**Suite**
1. Terminer l'audit en lecture seule du raccordement du pilote au collecteur commun et de la couverture multi-organisations.
2. Définir le contrat commun d'observation, les identifiants externes, les disciplines et la provenance champ par champ.
3. Vérifier le schéma Supabase et les fonctions de publication avant toute proposition de modification.
4. Concevoir une voie secondaire commune, capable de compléter les champs absents sans écraser les champs officiels, puis la tester sur une base temporaire.
5. Ne réaliser aucune écriture Supabase, planification ou publication UFCalendar sans autorisation distincte.

Documentation technique : https://www.ufcalendar.com/developers  
OpenAPI : https://api.ufcalendar.com/openapi.json  
Compte / clé : https://www.ufcalendar.com/account/api?trial=1

### 4.2 Next Fight — calendrier ICS

**Méthode identifiée**
- Flux ICS par organisation et calendrier global, annoncés comme gratuits et accessibles sans compte dans les recherches antérieures.
- Exemples déjà identifiés :
  - https://next-fight.com/api/calendar/ufc.ics?lang=fr
  - https://next-fight.com/api/calendar/pfl.ics?lang=fr
  - https://next-fight.com/api/calendar/all.ics?lang=fr
- Aucune API REST JSON gratuite documentée n'a été identifiée ; cela ne prouve pas son inexistence.

**État des preuves et limites**
- Les flux ont été rapportés comme accessibles lors de recherches antérieures.
- Lors de l'audit de Perplexity du 22 décembre, la récupération du flux ICS PFL a échoué avec son outil de lecture. Perplexity n'a pas insisté ; cet échec isolé ne démontre ni une indisponibilité générale ni un blocage volontaire.
- Les descriptions ICS peuvent contenir du texte libre ; parser prudemment et conserver le contenu brut nécessaire au diagnostic.
- Vérifier UID, dates de modification, statuts, annulations, cartes, historique et indépendance vis-à-vis d'UFCalendar.
- Le catalogue peut couvrir des organisations multidisciplinaires : qualifier la discipline de chaque événement et combat. Une discipline inconnue ne doit pas être assimilée à MMA.

**Prochaine étape :** retester les flux par un accès normal, sans insister en cas de refus, puis comparer leur couverture aux autres sources.

### 4.3 BoxeMag — API WordPress

**Méthode identifiée**
- Endpoint rapporté : https://boxemag.ouest-france.fr/wp-json/wp/v2/evenement.
- Des réponses JSON et des champs événementiels ont été rapportés lors d'un test antérieur.
- La récupération directe de l'endpoint n'a pas abouti avec l'outil de lecture utilisé lors de l'audit du 22 décembre.
- La résolution des taxonomies, les relations `event_fights` et le filtre MMA ne sont pas établis.
- Il s'agit d'une route WordPress techniquement exposée, pas nécessairement d'une API développeur formellement proposée.

**État et limites**
- BoxeMag couvre plusieurs disciplines de sports de combat ; qualifier la discipline de chaque événement et combat, sans exclure une organisation au seul motif qu'elle est multidisciplinaire.
- Des conditions du site consultées précédemment indiquaient des restrictions sur la reproduction et la réutilisation des contenus. Conserver cette information et l'incertitude associée ; conformément à la décision du propriétaire du 22 décembre, ne pas abandonner automatiquement l'investigation sur ce seul motif.
- Ne pas contourner une authentification, un blocage ou une protection technique.
- Un complément de date BoxeMag existe dans le chemin de découverte PFL ; cela ne prouve pas une intégration générale de l'API WordPress.

**Prochaine étape :** réexaminer normalement la route REST, les taxonomies et relations, puis comparer les résultats aux pages sources. Aucun nouvel adaptateur n'est établi.

### 4.4 Fight Forensics — historique et statistiques

**Méthode identifiée**
- API JSON en lecture seule sous `/api/v1`, avec clé `X-Api-Key`.
- Documentation consultée le 21 décembre : clé gratuite annoncée sur demande, quota annoncé de 120 requêtes/minute et 5 000/jour, pagination `offset ≤ 1000`, réponse 429 avec `Retry-After`.
- Endpoints annoncés : statistiques, classements, combattants, événements et organisations.
- Catalogue très large ; qualification explicite de la discipline au niveau de l'événement et du combat indispensable.

**Condition d'accès particulière**
- Selon la page de demande de clé, les clés sont réservées aux sites qui affichent un lien visible vers Fight Forensics.
- Le fournisseur demande d'indiquer où ce crédit sera affiché.
- Aucun test avec clé n'est établi ; le test antérieur sans clé ayant renvoyé HTTP 401 est cohérent avec l'authentification documentée.
- Le propriétaire accepte d'afficher le crédit/lien visible demandé par le fournisseur sur le site public en échange de la clé gratuite. La demande de clé pourra être préparée par le parcours normal du fournisseur ; aucune clé n'a encore été demandée ni obtenue. Ne jamais placer la clé dans le dépôt ou une conversation.

Documentation : https://fightforensics.com/docs  
Demande de clé : https://fightforensics.com/api-access

**Priorité :** préparer la demande de clé gratuite par le parcours normal du fournisseur avec le crédit visible accepté par le propriétaire, puis vérifier les endpoints et la couverture admissible. L'intégration éventuelle reste une décision distincte.

### 4.5 Cito API — piste non validée

**Informations annoncées ou rapportées**
- Le site annonce une offre gratuite de 500 appels par mois et 10 par minute.
- La documentation mentionne une clé de démonstration de 50 appels par jour, sans inscription, ainsi qu'une authentification par en-tête `x-api-key`.
- Un module « UFC API » est décrit pour des données UFC (classements, combattants, statistiques de combat).
- L'outil de Perplexity n'a pas établi la couverture PFL ou ARES. Les pages examinées présentent surtout Cito comme une API d'e-sport ; la couverture MMA ne doit donc pas être supposée.
- La limite de 30 jours d'historique détaillé a été rapportée dans une comparaison tierce, mais n'a pas été confirmée par une documentation fournisseur suffisamment claire.
- Les informations relatives au live et aux limites du plan gratuit restent à vérifier.

**État**
- Aucune clé ni aucun compte n'ont été obtenus.
- Aucun test réel de l'API n'est établi dans cet audit.
- Ne pas présenter Cito comme une source PFL/ARES ou comme une source historique validée.

Site : https://www.citoapi.com/  
Documentation : https://docs.citoapi.com/  
Inscription : https://www.citoapi.com/signup/

**Prochaine étape :** vérifier la documentation fournisseur et la couverture réelle, en commençant par UFC. Ne poursuivre vers PFL ou ARES que si les endpoints et données correspondants sont explicitement démontrés.

## 5. Comparaison et sélection de la méthode

Pour chaque fournisseur, comparer les méthodes disponibles sur le même échantillon :
- couverture des organisations admissibles et des événements ;
- champs utiles réellement présents et exactitude ;
- fraîcheur et détection des modifications/annulations ;
- qualité des identifiants stables et possibilité de dédoublonnage ;
- quota, coût total nul et risque de dépassement ;
- conditions affichées, attribution demandée et incertitudes de réutilisation ;
- simplicité d'intégration, dépendances et maintenance ;
- disponibilité d'une méthode de secours.

Ne pas choisir une API uniquement parce qu'elle est structurée. Ne pas additionner des événements sans vérifier que les sources sont indépendantes : deux fournisseurs qui recopient la même annonce ne constituent pas deux confirmations indépendantes.

## 6. Protocole du pilote UFCalendar

1. Utiliser la documentation REST/OpenAPI et les structures de réponse vérifiées comme référence technique du pilote. L'analyse des conditions d'utilisation UFCalendar est hors périmètre selon la demande du propriétaire du 26 décembre 2026.
2. Utiliser uniquement la clé obtenue par le propriétaire via le parcours normal du fournisseur ; ne jamais la transmettre dans une conversation, un rapport ou le dépôt.
3. Comparer API et ICS en lecture seule, sans écriture Supabase ni publication.
4. Utiliser le rapport UFCalendar actuel comme preuve de parsing et comme outil d'observation seulement. À terme, intégrer les sources secondaires admissibles dans le mécanisme commun pour toutes les organisations, y compris les quatre historiques, afin de compléter les champs absents sans écraser les valeurs officielles pertinentes et actuelles. Qualifier séparément les disciplines et tenir compte du quota affiché. Toute persistance/publication nécessite une conception, des tests et une autorisation distincte.
5. Extraire les champs disponibles et conserver les réponses brutes nécessaires au diagnostic, sans y inclure de secret.
6. Mesurer couverture, fraîcheur, doublons, changements, annulations, cartes, combats, champs manquants et divergences.
7. Produire un rapport avec limites, inconnues et recommandation. Toute intégration automatisée, écriture Supabase ou publication nécessite une autorisation distincte.

## 7. Conditions d'arrêt et limites techniques

Ne pas poursuivre une méthode si :
- l'identité de l'organisation, la discipline de l'événement ou du combat, ou la provenance reste incertaine au point de risquer une mauvaise qualification ;
- elle nécessite un paiement, un abonnement ou des crédits supplémentaires ;
- elle exige de contourner une authentification, un CAPTCHA, une protection anti-automatisation, un quota, une limitation de débit ou un blocage volontaire ;
- elle provoque des réponses de refus ou un blocage technique : ne pas insister ni multiplier les tentatives ;
- la couverture est insuffisante sans méthode de secours acceptable ;
- les données ne peuvent pas être rapprochées sans risque de faux doublons ou de fausses confirmations ;
- la provenance ne peut pas être conservée.

Des conditions d'utilisation floues ou restrictives doivent être consignées et présentées au propriétaire ; elles ne conduisent pas automatiquement à abandonner une source. Ne pas transformer une accessibilité technique en affirmation d'autorisation juridique.

## 8. Réévaluation périodique

Rechercher régulièrement l'apparition d'une API gratuite, d'un flux structuré ou d'un accès direct plus simple. Revalider quotas, tarifs, formats et conditions affichées avant chaque changement important. Noter la date de vérification : une ancienne recherche ne prouve pas les conditions actuelles.

## 9. Références de pilotage

- [Contexte permanent](AI_CONTEXT.md) — règles durables et autorisations.
- [Gestion des sources](SOURCE_MANAGEMENT.md) — inventaire, provenance et réconciliation.
- [Feuille de route](ROADMAP.md) — ordre des chantiers.
- [État du projet](PROJECT_STATUS.md) — état vérifié et point de reprise.

## 10. Stratégie de couverture actualisée — décision du propriétaire du 26 décembre 2026

La stratégie ne consiste pas à limiter les sources secondaires aux organisations dépourvues de collecteur officiel. Elle vise à maximiser la couverture de toutes les organisations MMA et des champs publiables, avec une coexistence contrôlée des sources.

- Les quatre organisations historiques gardent leurs collectes officielles. Les sources secondaires sérieuses peuvent compléter les champs que les sources officielles ne fournissent pas, y compris pour ces quatre organisations, à condition de conserver la provenance et le niveau de fiabilité et de ne pas remplacer une valeur officielle pertinente et actuelle.
- Une source secondaire crédible peut contribuer à la publication avec le statut « non officiel / à confirmer » ; la confirmation par deux sources indépendantes permet le niveau « confirmé ». La répétition d'une même annonce par plusieurs sites ne constitue pas une indépendance.
- L'admission technique d'un fournisseur (connecteur, couverture, qualité, identifiants, fraîcheur) et la qualification de chaque observation sont deux contrôles distincts. La qualité moindre d'une source doit être visible, pas automatiquement transformée en veto général.
- Les organisations multidisciplinaires sont admises. La discipline de l'organisation, de l'événement et de chaque combat doit être conservée séparément. Une discipline inconnue ne doit jamais être publiée comme MMA.
- L'architecture cible est un pipeline commun : connecteurs → observations normalisées → déduplication/identification → résolution et provenance champ par champ → propositions/états → publication contrôlée.
- État technique actuel : le pilote UFCalendar est encore report-only et limité à UFC/PFL ; le code commun ne prend pas encore en charge de façon complète l'ingestion/publication secondaire générique. Ne pas présenter la stratégie cible comme déjà opérationnelle.
- Prochaine étape : audit en lecture seule du raccordement commun et du schéma Supabase, puis conception d'une première évolution limitée. Aucun appel UFCalendar authentifié ou aucune écriture n'est autorisé par cette mise à jour documentaire.

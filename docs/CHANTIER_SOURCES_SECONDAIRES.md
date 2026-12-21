# Chantier — intégration des sources secondaires

Dernière mise à jour documentaire : 21 décembre 2026.

Cette fiche organise l'évaluation et l'intégration éventuelle des sources secondaires. Elle distingue les capacités annoncées par les fournisseurs, les recherches documentaires, les tests ponctuels rapportés et les intégrations réellement présentes dans le dépôt.

## 1. Objectif et règles métier

Les sources secondaires doivent améliorer la couverture, détecter plus tôt les événements, enrichir les cartes et apporter des données historiques ou statistiques lorsque cela est utile.

Règles impératives :
- MMA Agenda ne retient que les organisations exclusivement consacrées au MMA.
- Exclure les organisations multisports de combat, même lorsqu'elles organisent des événements MMA (notamment ONE Championship, BKFC et RIZIN).
- Une source secondaire généraliste peut être consultée, mais filtrer les données au niveau de l'organisation avant leur prise en compte.
- En cas de doute sur l'organisation ou son périmètre, classer l'entrée comme non résolue et ne pas l'intégrer.
- Une API, un flux ICS ou une donnée structurée ne rend jamais une information officielle. La qualification secondaire est conservée champ par champ.
- Le premier pilote UFCalendar reste en mode rapport uniquement : aucune écriture Supabase et aucune publication.

## 2. Stratégie permanente API-first

Pour chaque fournisseur, rechercher et évaluer dans cet ordre :
1. API gratuite adaptée et documentée.
2. Flux structuré gratuit (ICS, JSON, XML ou équivalent).
3. Endpoint public ou interface technique utilisable dans le respect des conditions d'accès.
4. Extraction HTML directe, si elle est autorisée et nécessaire.
5. Navigateur automatisé en dernier recours.

Ce classement est une méthode de recherche, pas une règle absolue. Choisir la méthode qui présente le meilleur équilibre entre couverture, qualité, fraîcheur, fiabilité, simplicité, quotas, droits et maintenance. Une API publique techniquement accessible ne constitue pas automatiquement une autorisation de réutilisation.

## 3. Fiche d'évaluation obligatoire par fournisseur

Pour chaque fournisseur, tenir à jour :
- existence d'une API gratuite et statut de la documentation ;
- URL de la documentation et endpoint réellement testé ;
- format et version (REST JSON, ICS, XML, HTML, autre) ;
- quotas par mois, jour et minute, limites de pagination et politique de dépassement ;
- clé ou compte nécessaire, modalités normales d'obtention ;
- coût total réel, y compris crédits et dépendances ;
- conditions d'utilisation, attribution obligatoire, droits de stockage, mise en cache, affichage et réutilisation ;
- organisations admissibles couvertes et méthode de filtrage ;
- champs réellement disponibles : événement, date, lieu, carte, combats, sections, résultats, historique, statistiques ;
- fréquence de mise à jour et métadonnées de modification ;
- stabilité, erreurs, limites connues et dépendances ;
- méthode de secours et date de dernière vérification.

Ne pas inscrire « gratuit » sans vérifier les limites et coûts indirects. Ne pas inscrire « autorisé » sans examiner les conditions applicables à l'usage envisagé.

## 4. Fournisseurs étudiés

### 4.1 UFCalendar — premier pilote

**Méthodes identifiées**
- API REST JSON avec clé.
- Offre gratuite permanente annoncée à 100 requêtes par mois et 10 requêtes par minute, sans carte bancaire ; une clé est nécessaire. Les comptes créés avant le 11 novembre 2026 conserveraient un quota supérieur annoncé de 1 000 requêtes mensuelles. Ces modalités sont susceptibles d'évoluer et doivent être revalidées.
- Des flux ICS UFC/PFL ont également été rapportés comme accessibles. L'ICS reste une solution alternative ou de secours à comparer à l'API, et non une méthode automatiquement inférieure.

**Données et couverture annoncées**
- Événements, cartes, résultats, statistiques par round, carrières et classements selon les fonctions et limites de l'offre.
- Le catalogue mentionne également des organisations multisports ou non admissibles ; filtrer strictement les organisations exclusivement MMA.
- UFCalendar se présente comme fournisseur indépendant, sans affiliation ou licence officielle des promotions : ses données restent secondaires.

**Conditions rapportées**
- Les conditions consultées le 21 décembre 2026 indiquaient la possibilité d'utiliser les données dans son propre site/produit et de les stocker ou mettre en cache, y compris avec l'offre gratuite, tout en interdisant la redistribution brute sous forme d'API, dataset ou feed à des tiers.
- Les images de combattants peuvent être soumises à des exigences distinctes d'attribution/licence. Ne pas intégrer les images sans vérifier leurs conditions propres.
- Relire les conditions complètes au moment de l'intégration et vérifier qu'elles couvrent l'usage réel de MMA Agenda.

**Décision de pilote**
- Comparer API et ICS sur un échantillon UFC/PFL et sur les autres organisations admissibles effectivement couvertes.
- Mesurer la couverture des événements, cartes et combats, la fraîcheur, les changements, les doublons, les champs manquants et les divergences.
- Gérer le quota par cache, synchronisation incrémentale et requêtes parcimonieuses ; ne pas supposer qu'une collecte fréquente est possible avec 100 requêtes mensuelles.
- Produire un rapport local/comparatif uniquement. Aucun write Supabase et aucune publication.

**État de preuve :** documentation fournisseur consultée et résultats de flux ICS rapportés le 21 décembre 2026 ; les résultats complets, la stabilité et la couverture doivent être reproduits indépendamment avant intégration.

### 4.2 Next Fight — deuxième source calendrier

**Méthode identifiée**
- Flux ICS gratuits, par organisation et calendrier global, sans compte selon les informations consultées.
- Exemples de formats observés dans la recherche documentaire : https://next-fight.com/api/calendar/ufc.ics?lang=fr et https://next-fight.com/api/calendar/all.ics.
- Paramètres de langue et de sections rapportés ; vérifier leur comportement réel avant usage.

**API**
- Aucune documentation publique d'API REST JSON gratuite n'a été identifiée dans les recherches du 21 décembre 2026.
- Cela signifie « non identifiée », pas « inexistante ».

**Couverture et limites**
- Le fournisseur annonce plus de quinze organisations, dont des organisations multisports à exclure.
- Les descriptions ICS peuvent contenir du texte libre ; parser prudemment et conserver le contenu brut pour diagnostic.
- Vérifier les UID, dates de modification, statuts, annulations, cartes, historique et indépendance vis-à-vis d'UFCalendar.

**Prochaine étape :** étudier après le pilote UFCalendar, en conservant ICS comme méthode structurée confirmée à comparer.

### 4.3 BoxeMag — API WordPress

**Méthode identifiée**
- Endpoint WordPress REST rapporté : https://boxemag.ouest-france.fr/wp-json/wp/v2/evenement.
- La réponse JSON et des champs événementiels ont été rapportés lors d'un test ponctuel. La résolution des taxonomies, les relations event_fights et le filtre MMA ne sont pas établis.
- Il s'agit d'une API technique WordPress exposée, pas nécessairement d'une API gratuite officiellement destinée aux développeurs.

**Conditions et limites**
- Les conditions du site consultées le 21 décembre 2026 indiquaient que les contenus sont protégés, que leur reproduction totale ou partielle nécessite une autorisation préalable expresse et que l'usage est limité dans les conditions affichées.
- BoxeMag couvre plusieurs disciplines de sports de combat. Le filtre doit retenir uniquement les organisations exclusivement MMA admissibles.
- Clarifier avec le fournisseur l'autorisation d'accès automatisé, de stockage, de réutilisation et d'affichage avant toute intégration générale.

**Usage possible :** source complémentaire de date dans le chemin PFL, où une extraction BoxeMag existe déjà. Toute extension doit être évaluée séparément ; l'existence de ce complément ne prouve pas une intégration générale de l'API.

### 4.4 Fight Forensics — historique et statistiques

**Méthode identifiée**
- API JSON en lecture seule sous /api/v1, avec clé X-Api-Key.
- Documentation consultée le 21 décembre 2026 : clé gratuite annoncée sur demande, quota annoncé de 120 requêtes/minute et 5 000/jour, limite de pagination profonde offset ≤ 1000, réponse 429 avec Retry-After.
- API décrite comme exposant notamment statistiques du dataset, classements Career Elo, combattants, événements, organisations et cartes.
- Le catalogue annoncé est très large (11 466 promotions rapportées) ; filtrage strict des organisations exclusivement MMA indispensable.

**Limites**
- Un test Perplexity sans clé aurait renvoyé HTTP 401, ce qui concorde avec l'exigence de clé documentée. Aucun test authentifié n'est établi.
- Obtenir une clé uniquement par le processus normal du fournisseur. Ne pas contourner l'authentification.
- Vérifier les conditions d'utilisation, l'attribution et le lien visible requis, la couverture réelle, la fraîcheur et les champs réellement accessibles.

**Priorité :** phase ultérieure, principalement pour l'enrichissement historique/statistique, après validation de l'éligibilité et des conditions.

## 5. Comparaison et sélection de la méthode

Pour chaque fournisseur, comparer les méthodes disponibles sur le même échantillon :
- couverture des organisations admissibles et des événements ;
- champs utiles réellement présents et exactitude ;
- fraîcheur et détection des modifications/annulations ;
- qualité des identifiants stables et possibilité de dédoublonnage ;
- quota et coût total nul ;
- autorisation de stockage, cache, affichage et réutilisation ;
- simplicité d'intégration, nombre de dépendances et facilité de maintenance ;
- disponibilité d'une méthode de secours.

Ne pas choisir une API uniquement parce qu'elle est structurée. Ne pas additionner des événements sans vérifier que les sources sont indépendantes : deux fournisseurs qui recopient la même annonce ne constituent pas deux confirmations indépendantes.

## 6. Protocole du pilote UFCalendar

1. Vérifier à nouveau documentation, quota, clé, conditions et droits.
2. Tester API et ICS en lecture seule, sans écriture Supabase ni publication.
3. Constituer un échantillon représentatif d'événements futurs et passés, uniquement pour des organisations admissibles.
4. Extraire les champs disponibles et conserver les réponses brutes nécessaires au diagnostic.
5. Mesurer couverture, fraîcheur, doublons, changements, annulations, cartes, combats, champs manquants et divergences.
6. Comparer les résultats API et ICS ; choisir le canal principal et le secours selon les preuves.
7. Produire un rapport avec limites, inconnues et recommandation. Toute extension du pilote nécessite une autorisation distincte.

## 7. Conditions d'arrêt

Ne pas intégrer une source ou une méthode si :
- l'organisation est multisports ou son admissibilité est incertaine ;
- les conditions d'accès ou les droits de stockage/réutilisation ne couvrent pas clairement l'usage prévu ;
- l'accès nécessite un paiement, un abonnement ou des crédits supplémentaires ;
- l'authentification ne peut pas être obtenue par une voie normale ;
- la couverture est insuffisante ou la fraîcheur trop faible sans méthode de secours ;
- les données ne peuvent pas être rapprochées sans risque de faux doublons ou de fausses confirmations ;
- la source ne permet pas de conserver une provenance exploitable.

## 8. Réévaluation périodique

Rechercher régulièrement l'apparition d'une API gratuite, d'un flux structuré ou d'un accès direct plus simple. Revalider les quotas, tarifs, conditions et formats avant chaque changement important. Noter la date de vérification : une ancienne recherche ne prouve pas les conditions actuelles.

## 9. Références de pilotage

- [Contexte permanent](AI_CONTEXT.md) — règles durables et autorisations.
- [Gestion des sources](SOURCE_MANAGEMENT.md) — inventaire, provenance et réconciliation.
- [Feuille de route](ROADMAP.md) — ordre des chantiers.
- [État du projet](PROJECT_STATUS.md) — état vérifié et point de reprise.

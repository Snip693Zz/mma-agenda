# Feuille de route — moteur commun de sources secondaires
## Phase 1 : UFCalendar, de la collecte à la publication automatique

**Projet :** MMA Agenda  
**Statut :** feuille de route validée par le propriétaire le 28 décembre 2026  
**Priorité :** chantier principal  
**Source secondaire intégrée pendant cette phase :** UFCalendar exclusivement

---

## 1. Objectif final

Terminer le moteur commun de sources secondaires déjà commencé et démontrer son fonctionnement réel avec UFCalendar, de bout en bout :

**UFCalendar → collecte automatique → observations → registre commun → résolution des identités → résolution champ par champ → propositions → contrôles → publication Supabase → affichage sur le site.**

Le moteur doit traiter deux cas :
- découvrir et publier de nouveaux événements admissibles ;
- enrichir les événements déjà publiés dans MMA Agenda en ajoutant les informations manquantes ou en actualisant les champs lorsque les règles le permettent.

La réussite ne se limite ni à une collecte, ni à un rapport, ni à des propositions enregistrées : le résultat final doit être effectivement visible sur le site et vérifié.

## 2. Périmètre et décisions

### 2.1 Source unique de cette phase

UFCalendar est la seule source secondaire à raccorder pendant cette phase. Next Fight, BoxeMag, Fight Forensics et toute autre source sont reportés jusqu'à la validation complète du parcours UFCalendar.

L'architecture commune doit rester extensible, mais cette exigence ne justifie pas d'intégrer ou de développer d'autres connecteurs maintenant.

### 2.2 Règles métier

- Les sources officielles restent prioritaires pour chaque champ lorsqu'une valeur officielle pertinente, valide et actuelle est connue.
- UFCalendar peut compléter un champ officiel absent ou inexploitable, sans écraser une valeur officielle correcte.
- La provenance, la fraîcheur, la fiabilité et l'historique sont conservés champ par champ.
- Les niveaux « officiel », « confirmé par des sources réellement indépendantes » et « secondaire / à confirmer » restent distincts.
- Une seule source secondaire crédible peut être publiée avec le niveau « secondaire / à confirmer » si les contrôles d'identité, de discipline et d'intégrité sont satisfaits et si la voie de publication est explicitement activée.
- Pour afficher un événement dans le calendrier, le titre et la date doivent être exploitables. Les autres champs sont enrichis indépendamment.
- Ne jamais inventer d'événement, de combat, de combattant, de date, d'horaire ou de palmarès.
- Ne jamais fusionner automatiquement des identités ambiguës. Les cas non résolus sont signalés et isolés.
- L'absence d'une donnée dans une collecte ne constitue pas une demande de suppression.
- Une collecte officielle partielle ou en échec ne prouve pas l'absence officielle d'une information.
- La discipline est qualifiée selon les observations disponibles. Une discipline inconnue n'est jamais assimilée au MMA.
- Les quotas et limites du forfait UFCalendar gratuit doivent être respectés. Aucune API payante ou abonnement supplémentaire.

### 2.3 Règles de réalisation

- Réutiliser les composants communs déjà présents dans `main` ; ne pas reconstruire ce qui existe.
- Commencer les investigations en lecture seule.
- Toute écriture GitHub, Supabase, migration, modification de politique, de workflow ou activation d'une voie de publication doit être précisément cadrée et autorisée par le propriétaire avant exécution.
- Procéder par étapes limitées, testables et réversibles, généralement sur une branche dédiée et une PR.
- Ne pas fusionner une PR sans autorisation explicite.
- Distinguer les tests hors ligne, les tests locaux, les écritures de production, les journaux de publication et l'affichage réellement observé sur le site.

## 3. Étapes du chantier

### Étape 0 — Audit de reprise et état réel

**Objectif :** établir ce qui existe réellement sur `main` et dans Supabase avant de proposer des changements.

Travaux :
- vérifier le commit `main`, les PR ouvertes, les branches et les contrôles récents ;
- examiner le contrat commun, le registre, le résolveur, l'adaptateur UFCalendar et le pilote ;
- cartographier les scripts et workflows qui exécutent ou pourraient exécuter UFCalendar ;
- vérifier le schéma, les migrations, les RPC, les droits et les politiques Supabase en lecture seule ;
- vérifier les résultats disponibles du pilote et des automatisations ;
- classer chaque composant : opérationnel, partiel, hors ligne/simulation, absent ou à vérifier.

**Livrable :** état des lieux sourcé, écarts entre code et production, risques, dépendances et ordre précis des travaux restants.

**Validation :** aucune reconstruction inutile ; chaque affirmation est reliée à un fichier, un commit, un résultat de run ou un constat Supabase.

### Étape 1 — Collecte automatique UFCalendar

**Objectif :** obtenir une collecte réelle, fiable et récurrente.

Travaux :
- finaliser la récupération des organisations, événements, cartes, combats et combattants couverts ;
- viser au départ une exécution planifiée hebdomadaire (environ quatre exécutions par mois), et non une collecte quotidienne ; le plafond actuel du pilote est de quatre appels par exécution. Avec le forfait gratuit rapporté à 100 requêtes par mois et 10 par minute, cette cadence théorique représente environ 16 appels mensuels avant éventuelles reprises. Revalider les en-têtes de quota réels et conserver une marge de sécurité avant toute activation ;
- respecter pagination, quotas, limites de débit et cache ;
- exploiter ETag / If-None-Match et les mécanismes de changement lorsqu'ils sont disponibles ;
- conserver les réponses et observations nécessaires à la traçabilité ;
- distinguer collecte complète, partielle, vide, non demandée, illisible et en erreur ;
- gérer les reprises sans doublons ni consommation inutile de quota.

**Validation :** exécutions automatiques traçables, couverture explicite, erreurs visibles et consommation conforme au budget UFCalendar.

### Étape 2 — Registre commun et persistance

**Objectif :** enregistrer durablement les collectes et observations UFCalendar dans le registre commun.

Travaux :
- vérifier et, si nécessaire, finaliser le schéma et les RPC de registre ;
- persister les collectes et observations avec leurs identifiants, preuves, horodatages et couvertures ;
- garantir l'idempotence, l'append-only et l'historique ;
- vérifier les droits minimaux, l'isolation du schéma privé et l'absence d'exposition publique involontaire ;
- raccorder le lecteur de contexte nécessaire au résolveur.

**Validation :** une collecte réelle est persistée dans Supabase de façon vérifiable, sans doublons, perte de provenance ni exposition non voulue.

### Étape 3 — Résolution des identités

**Objectif :** rapprocher les observations UFCalendar des entités MMA Agenda existantes.

Travaux :
- traiter organisations, événements, cartes, combats et combattants ;
- utiliser les identifiants externes stables et relations explicites vérifiées ;
- gérer redirections et fusions de combattants avec historique ;
- prévenir les doublons ;
- isoler les correspondances incertaines sans rapprochement hasardeux.

**Validation :** les identités fiables sont reliées de façon traçable ; les cas ambigus restent bloqués sans créer de doublons.

### Étape 4 — Résolution champ par champ

**Objectif :** sélectionner la meilleure valeur admissible pour chaque champ indépendamment.

Travaux :
- appliquer la priorité officielle ;
- utiliser UFCalendar pour compléter les champs absents ou inexploitable selon les règles de fiabilité ;
- prendre en compte fraîcheur, preuve, couverture officielle et indépendance ;
- préserver alternatives, contradictions et historique ;
- distinguer valeur, provenance, fiabilité et état de résolution ;
- réévaluer les valeurs secondaires à l'arrivée de nouvelles observations officielles.

**Validation :** chaque valeur retenue possède une justification et une provenance ; un champ incertain ne bloque pas les champs indépendants.

### Étape 5 — Propositions et contrôles de publication

**Objectif :** transformer les décisions admissibles en propositions sûres et idempotentes.

Travaux :
- distinguer création d'événement, enrichissement, correction et actualisation ;
- contrôler les identités, disciplines, prérequis, conflits et statuts ;
- éviter les publications répétées ;
- empêcher les propositions ambiguës, périmées ou incohérentes d'atteindre les fonctions d'écriture ;
- conserver un journal permettant de comprendre chaque décision.

**Validation :** les propositions admissibles sont identifiables et les propositions bloquées disposent d'une raison exploitable.

### Étape 6 — Publication automatique effective

**Objectif :** raccorder les propositions UFCalendar aux voies d'écriture Supabase et au site.

Travaux :
- auditer les RPC et politiques existantes avant de les réutiliser ;
- définir les opérations nécessaires pour créer ou enrichir les entités ;
- ajouter uniquement les voies d'écriture nécessaires, avec autorisations minimales ;
- raccorder le traitement à l'automatisation normale, sans dépendance à un lancement manuel ;
- vérifier idempotence, journalisation, erreurs et possibilité de reprise ;
- contrôler l'effet sur les pipelines officiels existants et l'export de secours.

**Validation :** une proposition UFCalendar admissible est publiée par le cycle automatique et son effet est confirmé dans Supabase puis sur le site public.

### Étape 7 — Enrichissement des événements déjà publiés

**Objectif :** corriger les lacunes actuelles du site grâce à UFCalendar.

Travaux :
- repérer les événements déjà publiés qui comportent des champs manquants ;
- rapprocher ces événements de manière fiable avec UFCalendar ;
- proposer et publier les lieux, salles, dates, cartes, combats ou combattants manquants ;
- actualiser un champ seulement si les règles de priorité l'autorisent ;
- ne jamais supprimer une information sur la seule base d'une absence UFCalendar ;
- vérifier les changements réellement visibles sur le site.

**Validation :** au moins un cas réel d'enrichissement est traité de bout en bout. Si aucun cas approprié n'existe, préparer un test contrôlé qui ne détériore pas les données de production.

### Étape 8 — Automatisation et validation finale

**Objectif :** prouver la fiabilité du parcours complet dans les cycles automatiques normaux.

Vérifications :
- collecte UFCalendar récurrente ;
- persistance des observations ;
- résolution des identités et des champs ;
- création des propositions ;
- publication et journalisation ;
- enrichissement d'événements existants ;
- actualisation du site ;
- visibilité claire des erreurs, blocages et collectes partielles ;
- respect des quotas ;
- non-régression des collecteurs et publications officielles.

**Validation finale :**
- plusieurs cycles automatiques consécutifs réussis, avec leurs résultats examinés ;
- nouveaux événements traités de bout en bout ;
- enrichissement d'un événement déjà publié démontré ;
- publications réellement visibles sur le site ;
- aucun passage manuel obligatoire dans le fonctionnement normal ;
- erreurs et ambiguïtés correctement signalées ;
- documentation synchronisée avec le comportement vérifié.

## 4. Définition de « terminé à 100 % »

Le périmètre UFCalendar sera déclaré terminé seulement lorsque la chaîne automatique complète, de la collecte à l'affichage public, aura été démontrée et que l'enrichissement d'événements déjà publiés aura également été vérifié.

Des tests unitaires, une simulation, un rapport, une observation persistée ou une proposition enregistrée ne suffisent pas isolément à déclarer le chantier terminé.

« 100 % » signifie que le périmètre défini dans cette feuille de route est achevé ; cela ne signifie pas que le moteur ne nécessitera plus jamais d'évolution.

## 5. Hors périmètre jusqu'à la validation finale

- Intégration de Next Fight, BoxeMag, Fight Forensics ou toute autre source secondaire.
- Nettoyage général des branches, workflows et scripts.
- Refonte globale non nécessaire au parcours UFCalendar.

Une correction indispensable à la sécurité ou à la fiabilité de la chaîne UFCalendar reste dans le périmètre.

## 6. Après validation

Une fois UFCalendar pleinement opérationnel :
1. conserver cette intégration comme référence de fonctionnement ;
2. intégrer les futures sources une par une au contrat commun ;
3. réutiliser le registre, la résolution, les contrôles et la publication ;
4. vérifier chaque source indépendamment sans créer une chaîne de publication parallèle.

**Décision de pilotage :** terminer UFCalendar de bout en bout avant toute autre intégration secondaire.

**Résultat attendu :** première preuve majeure que MMA Agenda sait collecter, résoudre, publier et afficher automatiquement des données secondaires, y compris pour enrichir les événements déjà présents sur le site.

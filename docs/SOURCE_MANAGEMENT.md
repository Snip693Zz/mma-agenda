# Gestion des sources et réconciliation multi-sources

## RÈGLE MÉTIER PRIORITAIRE — ENRICHISSEMENT ET AFFICHAGE

**Décision du propriétaire du 22 décembre 2026.** Cette règle complète et prévaut sur toute formulation générale ou antérieure incompatible de ce référentiel.

- Tous les champs sont traités indépendamment : événement, titre, date, lieu, salle, horaires, cartes, sections, combats, positions, combattants, palmarès, statistiques, résultats, etc.
- Pour chaque champ, rechercher d'abord la source officielle pertinente ; si la donnée manque ou n'est pas exploitable, utiliser la meilleure source secondaire admissible selon sa fiabilité pour ce champ. Conserver provenance, niveau de fiabilité et historique propres à chaque champ.
- Une donnée secondaire exploitable peut être affichée avec son indication de provenance/fiabilité. Une donnée officielle pertinente et actuelle remplace automatiquement la valeur secondaire du même champ, sans requalifier ni écraser les autres champs.
- **Un événement n'est visible dans le calendrier public que s'il possède un titre exploitable ET une date exploitable.** Ces deux valeurs peuvent être officielles ou provenir de sources secondaires admissibles. Si l'une manque, l'événement reste suivi en interne et n'est pas affiché dans le calendrier.
- Une fois titre et date disponibles, l'absence des autres informations ne bloque pas à elle seule l'affichage. Les contrôles d'identité, de cohérence et d'intégrité restent obligatoires.
- Cette condition titre + date vise l'événement dans le calendrier, pas les critères de visibilité des fiches de combattants ou d'autres entités.

---


Photographie historique de l'inventaire : vérification documentaire du 19 décembre 2026, code audité sur `main` au commit `421951961ee9816f8f4a1d0a90b2ad547a9e9255`. Les décisions et constats plus récents sont consignés dans la section 17. Les lignes d'inventaire ci-dessous ne constituent pas un audit complet des connecteurs au 26 décembre.

Ce document est le référentiel détaillé de la gestion des sources de MMA Agenda. Il complète [AI_CONTEXT.md](AI_CONTEXT.md), qui contient les règles durables du propriétaire, et [PROJECT_STATUS.md](PROJECT_STATUS.md), qui décrit l'état réel et le point de reprise. Il distingue systématiquement les capacités observées dans le code, les usages historiques, les pistes envisagées et l'architecture cible.

> **Règle de lecture :** la présence d'une URL, d'un nom de source ou d'un champ de provenance ne prouve pas qu'un adaptateur fonctionne, qu'une collecte est planifiée ou qu'une publication a lieu. Les statuts ci-dessous sont limités aux preuves relevées dans le dépôt au commit indiqué et, lorsque cela est précisé, aux journaux GitHub Actions consultés le 19 décembre. Les comptages Supabase fournis par Perplexity sont identifiés comme tels lorsqu'ils n'ont pas été revérifiés indépendamment.

## 1. Objectif et principes directeurs

MMA Agenda doit exploiter conjointement les sources officielles et secondaires pour construire, qualifier, enrichir, publier et actualiser les informations. L'objectif est une automatisation de bout en bout, sans validation humaine de routine.

Principes déjà décidés par le propriétaire et consignés dans `AI_CONTEXT.md` :

- Évaluer séparément l'existence et l'identité d'un événement, sa date, son lieu, chaque combat, les sections, les positions, les horaires et les résultats.
- Conserver la provenance au niveau du champ : source(s), URL(s), date de collecte, date de mise à jour, niveau de fiabilité et historique.
- Une information officielle pertinente et actuelle est prioritaire pour le champ qu'elle documente ; elle ne confirme pas automatiquement les autres champs.
- Une source secondaire reconnue peut contribuer à la publication progressive avec une qualification explicite. Elle ne doit jamais être présentée comme officielle.
- Une absence d'information n'est pas une contradiction. Une divergence connue doit être conservée et qualifiée, pas masquée.
- Consulter les autres sources disponibles lorsqu'un champ est ambigu, notamment pour résoudre une date sans année ou un rattachement événement/combat.
- Limiter le doute au champ concerné autant que possible : une erreur de contenu ou une donnée manquante ne doit pas immobiliser les informations indépendantes.
- Préserver l'intégrité technique : pas de doublons, d'écritures incohérentes, de pertes d'historique ou de publication partielle non réparable.
- Une source plus récente de niveau inférieur ne remplace pas automatiquement une valeur existante de niveau supérieur. Toute évolution conserve l'ancienne valeur et sa provenance.
- Les sources qui recopient une même annonce ne sont pas des confirmations indépendantes.

Ce référentiel n'autorise aucune modification du code, des workflows, des politiques ou des données Supabase. Toute mise en œuvre reste soumise aux autorisations habituelles.

## 2. Vocabulaire : statut d'intégration et fiabilité

Ne pas confondre ces deux axes.

### 2.1 Statut technique d'une source

- **Intégrée et observée dans le code** : un collecteur ou adaptateur identifiable appelle ou analyse cette source.
- **Découverte ponctuelle / mode rapport** : le code sait consulter un listing ou une fiche dans un traitement limité ; cela ne prouve pas une chaîne planifiée ou une publication.
- **Référence historique** : des URL ou des données de cette source existent dans les données, mais aucun adaptateur actif n'est établi.
- **Connue, non intégrée** : la source est citée dans la documentation ou les décisions, sans adaptateur identifié sur `main`.
- **À étudier** : source ou capacité envisagée, non vérifiée.

### 2.2 Qualification de l'information

Les trois niveaux métier définis dans `AI_CONTEXT.md` restent applicables :

- **Officiel** : information publiée par l'organisateur ou la promotion concernée.
- **Confirmé** : information concordante entre au moins deux sources indépendantes jugées fiables.
- **Secondaire à confirmer** : information issue d'une source secondaire reconnue, sans confirmation suffisante à ce stade.

La qualification est attachée à l'information concernée, pas globalement au site source ni à l'événement entier. Une date officielle ne rend pas automatiquement officiels les adversaires, les sections ou les horaires.

## 3. Inventaire initial des sources

L'inventaire ci-dessous est une photographie documentaire de `main` au commit `421951961ee9816f8f4a1d0a90b2ad547a9e9255`. Il ne constitue pas un audit de disponibilité réseau, de conditions d'utilisation, de robots.txt, de stabilité HTML ou de qualité réelle des données. Les capacités non démontrées sont explicitement laissées comme inconnues.

| Source | URL de référence observée | Organisation / domaine | Usage et statut vérifiés sur le dépôt | Limites et suites |
|---|---|---|---|---|
| UFC officiel | https://www.ufc.com/events | UFC | Source officielle présente dans le collecteur de découverte `collector/discover.py`. Le projet documente aussi une chaîne UFC de collecte, de journalisation et de publication. | Distinguer les adaptateurs de production des scripts de découverte en lecture seule. Cartographier précisément les champs couverts par chaque module UFC. |
| PFL officiel | https://pflmma.com/events et fiches `https://pflmma.com/event/{slug}` | PFL | Source officielle principale des collecteurs PFL. `pfl_browser_discovery.cjs` extrait les fiches, les dates, les éléments structurés JSON-LD, les combats et les preuves HTML. `pfl_daily_discovery.py` et `pfl_reconciliation.py` traitent les rapports. | La limite de découverte du navigateur est plafonnée à 50 fiches par exécution. La présence d'un rapport ou d'un publieur ne prouve pas une publication de bout en bout. Voir l'état PFL dans `PROJECT_STATUS.md`. |
| ARES officiel | https://www.aresfighting.com/fr/events/ | ARES | Listing déclaré comme officiel dans `collector/discover.py`, avec extraction de données structurées et d'entrées de listing ARES. | Le relevé historique du projet identifie une découverte de listing, sans chaîne quotidienne de publication dédiée établie. Couverture des fiches, combats, résultats et fréquence à vérifier. |
| Hexagone MMA officiel | https://hexagonemma.fr/evenements/ | Hexagone MMA | Listing déclaré comme officiel dans `collector/discover.py`, avec extraction de données structurées et d'entrées de listing Hexagone. | Le relevé historique du projet identifie une découverte de listing, sans chaîne quotidienne de publication dédiée établie. Couverture des fiches, combats, résultats et fréquence à vérifier. |
| BoxeMag / Ouest-France | https://boxemag.ouest-france.fr/evenement/?discipline=mma | Source secondaire MMA | Utilisée comme source secondaire dans `collector/discover.py`. Le collecteur PFL autorise le domaine BoxeMag et comporte une extraction de date complète ainsi que des champs `boxemag_date` et `boxemag_url`. Le rapport de provenance PFL conserve cette information. | Usage observé limité ; ne pas en déduire un adaptateur général ni une couverture exhaustive. Vérifier l'identité de l'événement et l'indépendance de l'information avant corroboration. |
| Sherdog | https://www.sherdog.com/ | Base secondaire MMA | Source citée dans les règles de fiabilité et présente dans certaines URL de fiches de combattants et données de secours. | Aucun adaptateur Sherdog général n'est déclaré dans `collector/v2.py` ; le rapport V2 indique explicitement que les adaptateurs Sherdog et Tapology ne sont pas implémentés. Ne pas présenter ces références historiques comme une collecte automatisée. |
| Tapology | https://www.tapology.com/ | Base secondaire MMA | Source citée dans les règles de fiabilité et comme exemple de source secondaire reconnue. | Aucun adaptateur Tapology n'est déclaré dans `collector/v2.py` ; le rapport V2 indique explicitement que les adaptateurs Sherdog et Tapology ne sont pas implémentés. Intégration à étudier, sans supposer de méthode d'accès ou de couverture. |

### 3.1 Autres données de provenance déjà présentes

- Les fiches de combattants et leurs champs de palmarès peuvent conserver un nom de source et une URL. Cela ne garantit pas que le palmarès a été vérifié récemment.
- `collector/fighter_records.py` vérifie certains palmarès PFL à partir des fiches officielles PFL ; il ne constitue pas un adaptateur Sherdog ou Tapology.
- Le JSON de secours peut contenir des URL de sources historiques. Une URL conservée n'est pas une preuve de fraîcheur.
- Les données et scripts V2 de découverte sont explicitement en mode rapport / lecture seule et déclarent des capacités non implémentées, dont la publication Supabase et les adaptateurs Sherdog/Tapology.

## 4. Matrice de couverture par type d'information

Cette matrice décrit ce qui est établi, non ce qu'une source pourrait théoriquement fournir.

| Source | Événements / identité | Dates | Combats | Sections / positions | Palmarès | Résultats |
|---|---|---|---|---|---|---|
| UFC officiel | Collecte officielle existante ; détails des modules à inventorier | Données officielles collectées ; champs exacts à cartographier | Chaîne UFC existante ; couverture par type à détailler | À cartographier précisément | Non établi dans cet inventaire | Non établi dans cet inventaire |
| PFL officiel | Oui, listing et fiches | Oui ; plusieurs méthodes d'extraction et JSON-LD | Oui, extraction de carte | Extraction de sections et positions dans le rapprochement PFL ; publication à distinguer | Oui, vérification ciblée de fiches PFL | À vérifier |
| ARES officiel | Listing / découverte | Si présent dans les données structurées ou le listing | Non établi | Non établi | Non établi | Non établi |
| Hexagone officiel | Listing / découverte | Si présent dans les données structurées ou le listing | Non établi | Non établi | Non établi | Non établi |
| BoxeMag | Événements secondaires dans le listing MMA | Date complète utilisée dans le cas PFL observé | Non établi comme adaptateur général | Non établi | Non établi | Non établi |
| Sherdog | Références de fiches historiques, pas d'adaptateur de découverte établi | Non établi | Non établi | Non établi | URL / données historiques présentes ; collecte automatisée non établie | Non établi |
| Tapology | Source secondaire reconnue dans la politique, sans adaptateur | Non établi | Non établi | Non établi | Non établi | Non établi |

« Non établi » signifie que le dépôt examiné ne permet pas de confirmer la capacité ; cela ne signifie pas que le site source ne possède pas cette information.

## 5. Rôles complémentaires des sources

Le système doit choisir les sources en fonction du champ à vérifier, et non appliquer un classement universel des sites.

Exemples de rôles possibles, à confirmer par l'audit détaillé des adaptateurs :

- La promotion officielle est la référence naturelle pour ses annonces, les changements officiels, la structure de sa carte et ses résultats publiés.
- Une base secondaire peut compléter une date, un lieu, un nom, un palmarès ou une affiche lorsqu'une page officielle est incomplète.
- Une source secondaire peut déclencher une veille ou une publication qualifiée avant la publication officielle, conformément à la décision de publication progressive.
- Une source ne doit pas être considérée fiable pour toutes les catégories simplement parce qu'elle est utile pour une catégorie donnée.

Le référentiel devra évoluer vers un profil par couple `source × type_de_champ × organisation`, avec des preuves observées et une date de dernière vérification.

## 6. Réconciliation : modèle cible

### 6.1 Collecter des observations, ne pas écraser directement la vérité courante

Chaque collecte produit des observations immuables ou historisées, avec au minimum :

- source et type de source ;
- organisation concernée ;
- URL exacte de la page consultée ;
- date/heure de collecte (UTC) ;
- date de publication ou de mise à jour de la page, si disponible ;
- valeur brute et valeur normalisée ;
- champ concerné ;
- méthode d'extraction et version de l'adaptateur ;
- preuve disponible (extrait, JSON-LD, empreinte du contenu, métadonnées HTTP) ;
- état de validation et raison ;
- lien vers l'événement ou le combattant rapproché, avec niveau de certitude.

Ne pas prétendre que le schéma actuel stocke déjà tous ces attributs : le modèle exact doit être comparé aux tables, vues et fonctions de production avant tout développement.

### 6.2 Résoudre champ par champ

Pour chaque champ :

1. Rassembler les observations pertinentes de toutes les sources disponibles.
2. Vérifier que les observations parlent bien de la même entité et du même champ.
3. Normaliser sans perdre la valeur brute ni la provenance.
4. Évaluer la fiabilité de la source pour ce champ, son actualité et son indépendance.
5. Détecter les concordances, les absences et les contradictions.
6. Appliquer les règles de priorité décidées par le propriétaire.
7. Conserver les observations écartées et les anciennes valeurs dans l'historique.
8. Programmer une nouvelle tentative lorsque la preuve est insuffisante ou temporairement indisponible.

Une absence d'observation n'est pas une valeur nulle confirmée et ne constitue pas une contradiction. Une contradiction ne doit pas être résolue par un simple vote majoritaire si les sources sont dépendantes ou de fiabilité inégale.

### 6.3 Indépendance des sources

Deux URL distinctes ne suffisent pas à établir deux sources indépendantes.

Le moteur cible doit rechercher les dépendances connues : reprise d'un communiqué, syndication, citation explicite, même organisateur en amont, copie d'une même base ou duplication de contenu. Lorsque l'indépendance n'est pas établie, le système conserve les deux observations mais ne les compte pas automatiquement comme deux confirmations indépendantes.

Le graphe de dépendance entre sources reste à construire ; aucun inventaire complet de ces relations n'a été vérifié au 19 décembre.

## 7. Cas de référence : date sans année et bascule d'année

Une date affichée sans année ne doit jamais recevoir automatiquement l'année courante ou suivante uniquement parce que le jour/mois semble plausible.

Règle cible :

1. Extraire la valeur brute (jour, mois, jour de semaine éventuel) et toutes les dates complètes disponibles sur la page officielle : URL, JSON-LD, métadonnées et contenu visible.
2. Rechercher les autres sources connues pour le même événement, en vérifiant d'abord l'identité de l'événement et la pertinence de la page.
3. Comparer les dates complètes et leur provenance. Si une source officielle fournit une date complète concordante, elle peut résoudre l'ambiguïté. Une source secondaire reconnue peut aussi apporter l'année manquante si l'identité est suffisamment établie et si les éléments concordent.
4. Utiliser le jour de la semaine comme contrôle de cohérence supplémentaire, jamais comme preuve unique de l'année.
5. Si une seule date complète cohérente ressort de sources suffisamment fiables et indépendantes, résoudre le champ date en conservant toutes les preuves et la contribution de chaque source.
6. Si plusieurs années restent possibles, si les sources se contredisent ou si l'identité de l'événement est incertaine, conserver une date non résolue et déclencher une nouvelle collecte. Ne pas inventer l'année.
7. Une date résolue par recoupement ne requalifie pas automatiquement l'événement, les combats ou les autres champs.

Ce principe couvre notamment le cas du 19 décembre avec un événement en janvier, et le cas inverse au début janvier avec un événement de fin décembre. Le code actuel de `extractDate` PFL et son bloc de secours sont décrits dans le rapport technique du 19 décembre ; la correction reste à développer et tester séparément.

## 8. Identité des événements, combattants et combats

- Un rapprochement exact par URL canonique est préférable lorsqu'une URL spécifique et fiable existe.
- Le titre, la date, le lieu, l'organisation et les identifiants de promotion peuvent compléter le rapprochement, mais une ressemblance textuelle seule ne doit pas devenir une preuve d'identité.
- Pour les combattants, conserver les noms bruts et utiliser des règles d'identité conservatrices. Une clé de rappel élargie sert à trouver des candidats, pas à affirmer une identité.
- Pour un combat, conserver la paire de combattants, l'événement supposé, la section, la position et les preuves qui soutiennent chaque lien.
- Une incertitude de rattachement à un événement est une incertitude de contenu : consulter les autres sources, conserver le doute et appliquer la décision de publication progressive. Ne pas inventer un rattachement.
- Les doublons, collisions de position et écritures incompatibles sont des problèmes d'intégrité et doivent rester protégés.
- L'absence d'un combat dans une source ne prouve pas son annulation et ne justifie pas sa suppression.

Les règles détaillées d'identité PFL et les limites de normalisation sont documentées dans le code et les tests dédiés ; elles ne sont pas remplacées par ce document.

## 9. Qualification et publication progressive

La fiabilité et l'admissibilité à la publication sont deux décisions distinctes.

**Application opérationnelle de la règle prioritaire ci-dessus :**

- Appliquer le processus de collecte, de résolution, de qualification et de remplacement indépendamment à chaque champ, pour les événements, cartes, sections, combats, combattants, palmarès, statistiques et résultats.
- Interroger d'abord la source officielle pertinente pour le champ. En son absence, retenir la meilleure observation issue d'une source secondaire admissible, en tenant compte de la fiabilité propre à ce champ, de la fraîcheur, de l'indépendance et de la preuve disponible.
- Conserver provenance, niveau de fiabilité et historique au niveau du champ. Une valeur officielle ne requalifie jamais les autres champs par contagion.
- Une valeur secondaire exploitable peut être publiée avec son marqueur explicite. Une valeur officielle ultérieure remplace automatiquement la valeur secondaire correspondante ; elle ne modifie aucun autre champ qu'elle ne documente pas.
- Pour l'affichage d'un événement dans le calendrier public, le titre et la date sont les deux seuls champs de contenu obligatoires. Ils peuvent chacun être officiels ou secondaires admissibles. Si l'un des deux manque, l'événement reste suivi en interne et n'est pas affiché publiquement. Cette condition prévaut sur les formulations générales des sections suivantes.
- Dès que le titre et la date sont exploitables, les autres champs manquants ne bloquent pas à eux seuls l'affichage de l'événement. Ils restent inconnus jusqu'à obtention d'une observation exploitable. Les contrôles d'identité, de cohérence et d'intégrité demeurent obligatoires.
- Cette condition d'affichage concerne les événements du calendrier ; les critères de visibilité des fiches de combattants ou d'autres entités ne sont pas redéfinis ici.


- Une information officielle, confirmée ou secondaire reconnue peut avoir vocation à être publiée avec sa qualification explicite, conformément à `AI_CONTEXT.md` et sous réserve des conditions minimales applicables à l'entité : pour un événement du calendrier, titre et date exploitables.
- Une information manquante (par exemple section inconnue) ne doit pas être inventée. Si le produit et le schéma le permettent, elle peut être publiée avec un état « à confirmer » ou « répartition à confirmer ».
- Une contradiction de contenu doit être conservée et rendue visible dans la qualification appropriée ; elle ne doit pas être maquillée en confirmation.
- Les contrôles d'intégrité (doublon, collision, identité impossible à rapprocher de façon sûre, écriture concurrente non maîtrisée, preuve invalide) restent distincts et peuvent bloquer l'écriture concernée.
- Un rapport enregistré, une proposition créée, une opération journalisée, une ligne effectivement publiée et une donnée servie par le site sont cinq états différents.
- Une publication ne peut être qualifiée d'opérationnelle qu'après contrôle des données servies et du rendu public.
- Une erreur sur un événement ne devrait pas bloquer les informations indépendantes d'un autre événement ; le comportement réel de la chaîne et les transactions doivent être audités avant de modifier cette règle.

Ne pas recopier dans ce référentiel une matrice de publication PFL comme si elle était déjà validée ou implémentée. Les choix propres au PFL, y compris le rôle de `publish_event_additions_v1` et de la PR #109, restent à examiner séparément.

## 10. Actualisation et cycle de vie des observations

La cible doit pouvoir :

- détecter une nouvelle annonce, une modification, un report, une annulation ou un résultat ;
- comparer une observation à la dernière valeur connue du même champ ;
- mettre à jour une proposition encore admissible et non décidée plutôt que créer indéfiniment des propositions équivalentes ;
- ne jamais écraser une décision publiée, rejetée ou bloquée par une simple collecte. Cette protection des décisions et de leur historique n'empêche pas la résolution automatique de la valeur courante d'un champ selon les règles de priorité : une information officielle pertinente et actuelle peut remplacer la valeur secondaire de ce champ, après les contrôles requis. Le remplacement doit conserver l'ancienne valeur, sa provenance et la trace de la décision ; il ne doit pas réécrire ou effacer rétroactivement une décision historique publiée, rejetée ou bloquée ;
- conserver la valeur précédente, la nouvelle valeur, les sources et la raison du changement ;
- éviter les oscillations lorsque deux sources changent à des moments différents ;
- réessayer automatiquement les erreurs temporaires et les données manquantes ;
- isoler les erreurs par source, champ et événement lorsque l'intégrité le permet.

Le schéma de stockage et les droits SQL actuels doivent être audités avant de décider comment implémenter ce cycle. Ce document ne suppose pas qu'une mise à jour des propositions soit actuellement disponible.

## 11. Observabilité et mesure de la couverture

Pour chaque exécution, les rapports devraient permettre de mesurer :

- sources tentées, disponibles, interdites par leurs règles d'accès ou en erreur ;
- pages et fiches consultées, couverture du listing et plafond de pagination ;
- événements et combats observés, rapprochés, nouveaux, modifiés et non résolus ;
- champs enrichis, confirmés, provisoires et contradictoires ;
- dépendances entre sources et nombre réel de confirmations indépendantes ;
- propositions créées, enrichies, ignorées, expirées ou bloquées ;
- publications réelles, refus d'intégrité et raisons ;
- âge de la dernière observation par source et par catégorie.

Ne pas confondre absence de résultat et absence de donnée : distinguer « page consultée, information absente », « page inaccessible », « adaptateur non implémenté » et « collecte non exécutée ».

## 12. Feuille de route documentaire et technique

Ordre proposé, sans présumer d'une autorisation de développement :

1. **Inventaire exhaustif** : retrouver tous les adaptateurs, URL, workflows, champs, sources de secours et usages historiques.
2. **Profils de sources** : évaluer la fiabilité par champ et organisation, les limites d'accès et les dépendances.
3. **Modèle de provenance** : comparer le modèle cible aux tables, vues, journaux et propositions existants.
4. **Réconciliation multi-sources** : définir les règles de normalisation, d'identité, de résolution des divergences et d'actualisation.
5. **Dates** : intégrer la corroboration intersources et les tests de bascule d'année.
6. **Publication** : revoir les garde-fous et la granularité des erreurs pour ne pas bloquer des informations indépendantes.
7. **Extension de couverture** : évaluer l'intégration de Sherdog, Tapology et les compléments nécessaires pour ARES et Hexagone.
8. **Validation** : tests hors ligne, tests PostgreSQL synthétiques, puis environnement de test représentatif avant toute écriture de production.

### Questions restant ouvertes

- Quelles sources sont réellement indépendantes pour chaque organisation et catégorie ?
- Quels adaptateurs UFC existent exactement et quels champs couvrent-ils ?
- Quelle est la couverture réelle des fiches ARES et Hexagone ?
- BoxeMag peut-il être utilisé au-delà du complément de date PFL observé ?
- Quelles données Sherdog sont historiques, importées ou encore actualisées ?
- Quelles méthodes d'accès à Tapology sont permises et soutenables ?
- Quel modèle de provenance existe déjà dans Supabase et quels champs doivent être ajoutés ?
- Comment la réconciliation doit-elle isoler les erreurs sans compromettre l'atomicité et l'intégrité ?

## 13. Références du dépôt examinées

Référence de code : `main` au commit `421951961ee9816f8f4a1d0a90b2ad547a9e9255`.

- `collector/discover.py` : inventaire UFC, PFL, ARES, Hexagone et BoxeMag ; collecte en lecture seule ; limites et couverture partielle.
- `collector/v2.py` : normalisation et rapprochement exploratoire ; déclaration explicite des adaptateurs Sherdog/Tapology et de la publication comme non implémentés.
- `collector/pfl_browser_discovery.cjs` : découverte des fiches PFL, extraction de dates, JSON-LD, HTML de carte et provenance BoxeMag.
- `collector/pfl_daily_discovery.py` et `collector/pfl_reconciliation.py` : rapports et rapprochement PFL.
- `collector/fighter_records.py` : vérification ciblée de palmarès depuis les fiches officielles PFL.
- `collector/test_pfl_identity_provenance.py`, `collector/test_v2.py` et `collector/test_create_event_proposals.py` : tests de provenance et de qualification.
- `docs/AI_CONTEXT.md` : règles durables de fiabilité, de provenance et de publication progressive.
- `docs/ARCHITECTURE.md`, `docs/AUTOMATION.md` et `docs/SUPABASE.md` : architecture, workflows et état documenté de la base.

Au 21 décembre 2026, la PR #109 est intégrée à `main` au commit `c322ac85`. La PR #119 reste ouverte en brouillon et doit être examinée séparément avant de conclure sur le comportement public et les droits SQL de la fonction de rapports.

---

**Statut de ce document :** référentiel initial fondé sur le code et la documentation disponibles au commit indiqué. Ce n'est pas encore l'inventaire exhaustif de toutes les sources ni une spécification technique approuvée pour développement. Toute nouvelle capacité doit être ajoutée avec sa preuve, son statut d'intégration et sa date de vérification.


## 14. Compléments de l'audit indépendant — état au 19 décembre 2026

Cette section complète et, lorsqu'il existe une divergence, précise les sections précédentes. Le code a été relu sur `main` au commit `421951961ee9816f8f4a1d0a90b2ad547a9e9255`. Les journaux cités correspondent aux exécutions GitHub Actions du 19 décembre examinées pendant l'audit. Aucun workflow n'a été lancé manuellement dans cette mission.

### 14.1 Chaîne UFC : collecte, journalisation et publication

La chaîne UFC ne se limite pas au rapport quotidien en lecture seule. Les éléments suivants ont été examinés : `daily_refresh_readonly.py`, `ufc_proposals.py`, `ufc_event_details.py`, `journal_ufc_report.py`, `publisher_control.py`, `publisher_run.py`, ainsi que les workflows `daily-refresh.yml` et `daily-refresh-write.yml`.

- `daily_refresh_readonly.py` lit l'état Supabase et construit des propositions de suivi. Les entrées du rapport sont forcées à `requires_review=true` et `auto_publishable=false` : ce rapport ne publie pas directement les propositions.
- `journal_ufc_report.py` enregistre le rapport de collecte dans le journal prévu à cet effet. Cette journalisation n'est pas une publication dans les tables de l'agenda.
- `publisher_run.py` constitue une étape distincte : il recherche les propositions admissibles et appelle les fonctions RPC de publication correspondantes, proposition par proposition. Le code prévoit donc une voie de publication UFC raccordée.
- Le workflow manuel `daily-refresh-write.yml` appelle lui aussi la chaîne de rapport, de journalisation, de contrôle et de publieur. Son nom ne signifie pas que `daily_refresh.py` est exécuté.
- `collector/daily_refresh.py` contient une ancienne voie d'application directe (`--apply`) qui peut effectuer des écritures, mais aucun appel à ce fichier n'a été retrouvé dans les workflows examinés ni dans la recherche de ses usages. Ne pas le présenter comme le moteur actuel du workflow quotidien.
- `ufc_proposals.py` reçoit dans le chemin quotidien un instantané des événements chargé depuis Supabase, alors que certaines descriptions internes du module évoquent `mma-data.json` comme référence. Cette différence entre commentaire/documentation et paramètre effectivement transmis doit être clarifiée dans un chantier de code distinct.

**Exécution observée le 19 décembre :** le run UFC #192 a terminé avec succès. Son rapport indique six événements inchangés, deux événements en surveillance et aucune erreur. Le rapport a été journalisé. Le contrôle du publieur a retourné `disabled_verified`. Le publieur a ensuite été exécuté et a retourné `no_eligible_proposals` : zéro proposition publiée et zéro échec de publication. Cela prouve que le chemin du publieur a été atteint, mais pas qu'une publication métier a eu lieu. Le statut `disabled_verified` concerne le contrôle ciblé effectué par `publisher_control.py` ; il ne suffit pas à démontrer que toutes les fonctions RPC de publication UFC sont globalement désactivées.

**Conclusion UFC :** la capacité technique de publication existe dans le code et est raccordée à la chaîne ; son activité effective dépend de l'existence de propositions admissibles et des garde-fous SQL. Il faut distinguer rapport, journalisation, contrôle du publieur, tentative de publication et écriture effective.

### 14.2 Déclencheurs et activité des workflows

Les workflows examinés confirment les déclencheurs suivants dans les fichiers de configuration au commit de référence :

- `daily-refresh.yml` : déclenchement planifié et déclenchement sur certains changements poussés sur `main`, notamment sous `collector/**` et sur des fichiers de tests UFC ciblés.
- `ufc-reconciliation.yml` et `pfl-reconciliation.yml` : déclencheurs planifiés distincts.
- `pfl-news-refresh-simulation.yml` : exécution planifiée de la simulation des communiqués PFL.
- `discovery-dry-run.yml` et `fighter-records.yml` : aucun déclencheur cron n'a été relevé dans les fichiers examinés ; ne pas les décrire comme des collectes quotidiennes.

Les exécutions automatiques observées après la fusion de la PR #112 sont temporellement proches de cette fusion. Le lien causal est plausible au regard du déclencheur sur push, mais ne doit pas être présenté comme démontré sans contrôler l'événement et le SHA de chaque run.

### 14.3 Découverte et rapprochement PFL : couverture et limites observées

Les journaux du workflow quotidien PFL du 19 décembre montrent :

- 145 liens d'événements détectés dans la découverte ;
- 50 fiches consultées, correspondant au plafond du collecteur ;
- 95 liens non inspectés pendant cette exécution ;
- 23 candidats avec métadonnées trouvées ;
- 19 nouveaux candidats, cinq événements existants identifiés, 26 candidats à revoir et un événement à venir dans les catégories du rapport.

Ces catégories décrivent les sorties du rapport et ne doivent pas être additionnées comme si elles représentaient nécessairement des ensembles disjoints. Le plafond de 50 fiches implique une couverture incomplète du listing lors de cette exécution.

Le rapprochement PFL peut construire un rapport et journaliser les observations sans publier de combats dans l'agenda. Les étapes de création, de mise à jour et de création de cartes sont conditionnées par des variables de workflow et doivent être décrites séparément de la découverte.

### 14.4 Dates PFL : comportement réellement observé

Le code PFL contient deux traitements qui ne sont pas cohérents entre eux :

- `pfl_browser_discovery.cjs` : `extractDate` peut refuser une date passée sans année comme ambiguë ; un bloc de secours ultérieur peut néanmoins lui attribuer l'année courante via `current_year_for_past_date`.
- `pfl_reconciliation.py` : `extract_event_date` renvoie une date inconnue pour une date passée sans année lorsque l'année ne peut pas être établie par le lien.
- Les journaux de découverte du 19 décembre contiennent effectivement des dates produites avec `current_year_for_past_date`, notamment pour des candidats PFL MENA 12, PFL Dubai et PFL Chicago 2. Cela confirme l'utilisation réelle du mécanisme, sans démontrer à lui seul que chacune des dates obtenues est fausse.

Côté UFC, `ufc_event_details.py`, fonction `instant`, utilise l'année courante lorsque l'horodatage manque, puis l'année suivante si la date reconstruite est passée de plus d'un jour. Cette voie de secours ne réalise pas de corroboration multi-sources.

Dans `create_event_proposals.py`, `weekday_confirms` contrôle la concordance du jour de semaine, du jour et du mois. Pour certaines sources dont l'année est déduite, cette concordance suffit à classer la date comme `official`. Le jour de semaine est donc utilisé comme critère de qualification, et pas seulement comme contrôle secondaire. Ce comportement est contraire à la règle cible de la section 7.

La date BoxeMag extraite est conservée comme observation complémentaire ; l'identité de l'événement et l'année doivent être vérifiées avant de l'utiliser pour résoudre une ambiguïté. La présence d'une date BoxeMag ne démontre pas à elle seule une corroboration indépendante.

### 14.5 Publication PFL et simulation des communiqués

- `pfl_publisher.py` retourne systématiquement `blocked_by_guardrails`, y compris lorsque son option de publication est demandée. Il ne constitue donc pas une voie de publication opérationnelle des combats PFL sur le commit examiné.
- `pfl_news_refresh.py`, appelé par `pfl-news-refresh-simulation.yml`, lit les données nécessaires et produit un plan/rapport local. Le script examiné ne réalise pas d'insertion, de mise à jour ou de suppression Supabase.
- Le workflow de simulation transmet néanmoins `SUPABASE_SERVICE_ROLE_KEY` au processus. Cette clé n'est pas nécessairement utilisée par le script pour écrire, mais son exposition au processus est un écart de moindre privilège à examiner. Il faut étudier un accès de lecture limité compatible avec les politiques et droits SQL actuels. Aucun secret n'a été lu ni modifié pendant cet audit.
- Les propositions de création PFL et le rapprochement doivent rester distingués des écritures de cartes et de la publication des combats. Les rapports et journaux ne sont pas des preuves de publication dans l'agenda.

### 14.6 Erreurs de réconciliation PFL et portée du blocage

Dans `pfl_reconciliation.py`, le traitement construit le rapport à partir des candidats et conserve les erreurs rencontrées. Lorsque l'option `--apply` est demandée, l'enregistrement du rapport est conditionné à l'absence d'erreurs dans le rapport et à une couverture déclarée complète.

Une erreur liée à un événement peut donc empêcher l'enregistrement du rapport global, même si d'autres événements ont été examinés. Cela ne signifie pas nécessairement que le traitement des autres événements s'arrête immédiatement : les résultats peuvent être présents dans le rapport local. Le blocage établi concerne la sauvegarde globale, et non la preuve d'un arrêt immédiat de toute la boucle. Une évolution devra isoler les erreurs par événement tout en préservant l'atomicité et l'intégrité des écritures.

### 14.7 Fichier de secours et comptages de production

La relecture de `mma-data.json` au commit de référence confirme :

- 19 événements ;
- 32 cartes ;
- 30 cartes au niveau `official` et deux au niveau `secondary` ;
- plusieurs sources de cartes sont des URL officielles ou des mentions textuelles de relevés antérieurs ;
- trois cartes conservent une mention de provenance signalant leur absence d'un relevé ou d'une fiche UFC plus récente, tout en restant au niveau `official`.

Ces éléments décrivent le fichier de secours, pas une requête directe sur l'ensemble des tables Supabase.

Perplexity a communiqué un relevé agrégé Supabase du 19 décembre comprenant notamment 373 propositions et 89 combattants, ainsi que des répartitions par source et des compteurs de journaux. Ces nombres ne sont pas revérifiés indépendamment dans cet audit et doivent rester explicitement attribués au relevé de Perplexity, avec sa date et son périmètre. Ils ne doivent pas être présentés comme des comptages calculés à partir de `mma-data.json`.

### 14.8 Sources historiques et statut de provenance

L'audit indépendant confirme que des références Sherdog, CageGrid et LDLC Arena existent dans les données historiques ou de secours, mais qu'elles ne démontrent pas l'existence d'adaptateurs actifs :

- Sherdog apparaît dans des références de combattants et de cartes ; aucun adaptateur actif n'a été identifié.
- CageGrid apparaît comme source « à vérifier » pour un combattant et comme lien de comparaison ; aucun code ne l'interroge.
- Une carte du fichier de secours utilise le site de LDLC Arena comme source avec un niveau `official`. Un site de salle n'est pas, par lui-même, une source officielle de la promotion ; cette qualification doit être réexaminée.
- Tapology reste connue mais non intégrée dans les adaptateurs identifiés.

La présence de ces références doit être documentée comme provenance historique ou à vérifier, et non comme collecte automatisée.

### 14.9 Conséquences et chantiers séparés

Les constats suivants nécessitent des chantiers techniques distincts de cette PR documentaire :

1. Harmoniser la reconstruction des dates UFC et PFL, supprimer les inférences non corroborées et ajouter des tests de bascule d'année avec horloge injectable.
2. Examiner les permissions nécessaires au workflow de simulation PFL News et remplacer, si possible, la clé de service par un accès de lecture limité.
3. Définir une isolation des erreurs de réconciliation PFL par événement sans compromettre l'atomicité.
4. Clarifier la voie UFC ancienne `daily_refresh.py` et la provenance déclarée dans `ufc_proposals.py`.
5. Requalifier les références de provenance historiques Sherdog, CageGrid et LDLC Arena.
6. Vérifier séparément les comptages Supabase agrégés communiqués par Perplexity si leur exactitude est nécessaire à une décision opérationnelle.

Aucune de ces évolutions de code, de workflow, de permissions ou de données n'est réalisée par le présent document.


## 15. Historique — ancienne décision de périmètre du 21 décembre 2026 (remplacée le 24 décembre)

Le 21 décembre 2026, une règle avait limité MMA Agenda aux organisations exclusivement consacrées au MMA et exclu les organisations multidisciplinaires, notamment ONE Championship, BKFC et RIZIN. **Cette règle est historique et ne constitue plus la règle active depuis la décision du propriétaire du 24 décembre 2026.**

La décision du 24 décembre autorise l'admission d'organisations multidisciplinaires. Dans la première phase, seuls les événements et combats identifiés comme MMA sont destinés à la publication MMA. L'organisation, l'événement et le combat ont des disciplines distinctes ; une discipline inconnue ne doit jamais être supposée MMA. L'héritage automatique de discipline n'est pas validé. Voir la section 16.5 et [AI_CONTEXT.md](AI_CONTEXT.md).

## 16. Nouvelles sources et méthodes candidates — état au 22 décembre, actualisé le 23 décembre 2026

Cette section distingue les décisions du propriétaire, les tests rapportés par Perplexity ou effectués manuellement par le propriétaire, et les constats de code examinés. Les tests ponctuels ne prouvent ni la stabilité d'une API, ni la couverture complète, ni l'intégration dans MMA Agenda.

### 16.1 Sources secondaires — état et méthode d'évaluation

Le détail opérationnel est dans [CHANTIER_SOURCES_SECONDAIRES.md](CHANTIER_SOURCES_SECONDAIRES.md). Les informations ci-dessous distinguent les annonces des fournisseurs, les tests manuels rapportés par le propriétaire et l'état réel de l'intégration dans le dépôt. La stratégie est API-first, sans préférence automatique pour une API : examiner les API gratuites adaptées, les flux structurés (ICS/JSON/XML), les interfaces publiques directes et enfin le HTML ou le navigateur si nécessaire. Documenter couverture, champs, fraîcheur, quota, coût, conditions affichées, incertitudes et méthode de secours.

| Source | Piste structurée identifiée | État à distinguer | Priorité / prochaine vérification |
|---|---|---|---|
| UFCalendar | API REST JSON testée manuellement ; ICS API documenté, comparaison à faire | Compte du propriétaire affichant Free, 100/mois et 10/minute ; tests API authentifiés rapportés : `/v1/orgs`, couvertures UFC/PFL, liste UFC à venir (5 résultats) et détail de l'événement 3554, tous HTTP 200. Contradictions page développeurs/OpenAPI/conditions non résolues. Aucun adaptateur dans le dépôt. | Pilote rapport seul ; pour UFC/PFL/ARES/Hexagone, comparaison des divergences uniquement. Pour les organisations supplémentaires, qualifier discipline de l'événement et du combat avant toute alimentation secondaire. |
| Next Fight | Flux ICS par organisation et global | Flux rapportés accessibles lors de recherches antérieures ; récupération du flux PFL échouée avec l'outil Perplexity le 22 décembre, sans insistance. Aucune API REST JSON gratuite documentée identifiée. | Retester normalement ; vérifier UID, cartes, changements, annulations et couverture admissible. |
| BoxeMag | API WordPress REST rapportée (/wp-json/wp/v2/evenement) | Test antérieur rapporté ; endpoint non récupéré par l'outil Perplexity le 22 décembre. Taxonomies et relations non résolues. | Réexaminer normalement le endpoint et les champs ; qualifier la discipline de chaque événement et combat. Le complément de date PFL existant reste possible selon les garde-fous de provenance et de fiabilité. |
| Fight Forensics | API JSON en lecture seule (/api/v1), clé gratuite annoncée sur demande | Aucun test avec clé. Le fournisseur exige un lien visible sur le site ; le propriétaire accepte cette attribution. Aucune clé demandée ou obtenue à ce stade. | Préparer la demande par le parcours normal avec le crédit visible ; vérifier endpoints et couverture avant toute intégration. |
| Cito API | API REST avec clé ; module UFC annoncé | Offre 500/mois et 10/min annoncée ; clé démo 50/jour rapportée. Couverture PFL/ARES non démontrée ; limite historique 30 jours non confirmée par le fournisseur. Aucun test réel. | Piste non validée ; vérifier endpoints, couverture UFC et limites du plan gratuit avant toute extension. |

Les indications commerciales et techniques ci-dessus mêlent annonces fournisseurs et tests manuels UFCalendar rapportés par le propriétaire le 22 décembre 2026. Ces tests ponctuels ne prouvent ni la stabilité future de l'API, ni une couverture exhaustive, ni son intégration dans MMA Agenda. Les contradictions contractuelles UFCalendar et les limites Cito restent ouvertes. Revalider quotas, tarifs, formats et accès avant intégration.

**Pilote UFCalendar :** rapport uniquement, sans écriture Supabase ni publication. Cette limite reste spécifique au pilote et ne modifie pas la politique générale de publication progressive.

### 16.2 Simplification des collectes officielles — pistes et méthode

Le détail opérationnel est dans [CHANTIER_SOURCES_OFFICIELLES.md](CHANTIER_SOURCES_OFFICIELLES.md). La même règle de meilleure méthode s'applique aux sources officielles : API officielle gratuite adaptée en priorité, puis flux structuré, endpoint public autorisé, HTML direct et navigateur en dernier recours. Une méthode candidate n'est pas réputée disponible, stable ou autorisée du seul fait qu'elle répond ponctuellement.

| Organisation | Méthode candidate | État / preuve disponible | Contrôle avant remplacement |
|---|---|---|---|
| UFC | JSON CloudFront /api/v3/event/live/{event_fmid}.json, identifiant lu dans la page officielle | Piste identifiée dans la lecture du code et de la page ; endpoint non documenté officiellement. | Tester présence, couverture, schéma, erreurs et correspondance complète avec le collecteur actuel. |
| PFL | Appel HTTP direct à /ajax/get_fight_card_component avec event_tag et is_mobile | Appel utilisé dans le chemin Playwright ; appel autonome sans navigateur non établi. | Déterminer les paramètres strictement nécessaires et comparer les cartes au résultat Playwright sans contourner de contrôle d'accès. |
| ARES | Pages officielles filtrées par ?competition={id} et parsing HTML direct | Piste d'extraction à tester ; couverture complète non établie. | Comparer listings, fiches, cartes et résultats sur plusieurs compétitions et cas limites. |
| Hexagone MMA | API WordPress officielle | Types de contenu hexagone-mma-event et combattant rapportés comme visibles ; schéma des champs et relations à établir. | Examiner champs, relations, pagination et couverture ; comparer au collecteur existant. |

Aucune méthode candidate ne remplace le collecteur actuel avant comparaison documentée, tests de non-régression, retour arrière possible et autorisation explicite. Voir la fiche officielle pour les critères d'arrêt et le protocole de validation.

### 16.3 Autres observations du rapport Perplexity

- Le listing PFL `pflmma.com/events` aurait répondu HTTP 500 pendant le test du 21 décembre. La cause n'a pas été établie ; ne pas conclure à une panne durable.
- Perplexity indique que son investigation n'a entraîné aucune modification GitHub ou Supabase. Cette déclaration est rapportée, pas vérifiée indépendamment par le présent document.
- Les conditions affichées, les limites d'accès, la stabilité des formats et la couverture réelle restent à documenter pour chaque source et méthode. Les conditions floues ou restrictives ne conduisent pas automatiquement à abandonner une piste ; une réponse HTTP ponctuelle ne vaut pas autorisation générale de réutilisation ou d'automatisation. Ne contourner aucun contrôle technique.
- Ne pas introduire d'API payante, d'abonnement ou de crédits supplémentaires dans ces chantiers sans décision expresse du propriétaire. Les conditions d'utilisation floues ou restrictives sont consignées et présentées au propriétaire, sans abandon automatique de la source pour ce seul motif ; aucun contrôle technique ne doit être contourné.

### 16.4 Règles communes de normalisation et de contrôle

Les adaptateurs candidats devront, si leur format le permet, conserver au minimum : source, identifiant stable de l'observation, URL, organisation, titre, date UTC, lieu, pays, statut, date de modification, combats et sections, résultat, empreinte du contenu et date de collecte.

Le rapprochement doit rester conservateur : organisation admissible, date et identité d'événement, puis identité des combattants. Un rapprochement incertain doit être rapporté comme tel ; il ne doit pas créer artificiellement une confirmation. Les données secondaires restent qualifiées comme secondaires même lorsqu'elles sont structurées ou collectées automatiquement.



### 16.5 Décision du propriétaire du 24 décembre 2026 — disciplines et périmètre UFCalendar (historique, actualisée par la section 17)

> **Archive historique — ne pas appliquer comme règle actuelle.** Les restrictions ci-dessous reflètent la décision en vigueur le 24 décembre 2026. Le propriétaire les a élargies le 26 décembre : les sources secondaires admissibles, UFCalendar compris, peuvent compléter les champs absents de toutes les organisations, y compris UFC, PFL, ARES et Hexagone MMA, sans remplacer une valeur officielle pertinente et actuelle. La section 17 est la règle actuelle ; le texte qui suit est conservé pour retracer l'évolution des décisions et l'état du pilote à cette date.

Les organisations multidisciplinaires peuvent être admises. L'admissibilité de l'organisation ne suffit toutefois pas à qualifier ses événements ou ses combats : distinguer la discipline de l'organisation, celle de l'événement et celle de chaque combat. Dans la première phase, seuls les événements et combats identifiés comme MMA peuvent alimenter la publication MMA. Ne jamais assimiler une discipline inconnue à MMA. Conserver la valeur brute de la source, la valeur normalisée, la provenance et la fiabilité lorsque ces informations sont disponibles. L'héritage de discipline depuis l'organisation ou l'événement vers un combat n'est pas activé et reste une décision ouverte.

La règle générale d'affichage d'un événement dans le calendrier reste « titre exploitable + date exploitable ». Ne pas imposer comme règle générale qu'un événement mixte doit déjà contenir au moins un combat MMA identifié : cette question reste ouverte et ne doit pas bloquer par anticipation les événements dont la carte n'est pas encore connue.

**UFCalendar — séparation obligatoire des rôles :**
- Pour UFC, PFL, ARES et Hexagone MMA, les sources officielles existantes restent prioritaires et inchangées. UFCalendar sert uniquement à observer et signaler les divergences ; ses valeurs ne complètent pas les champs officiels manquants, ne les remplacent pas et ne déclenchent pas de publication concurrente.
- Pour les organisations supplémentaires, UFCalendar peut être évalué comme source secondaire d'alimentation, après validation de la couverture, de la discipline, de la provenance et de la fiabilité, puis autorisation distincte avant intégration ou publication.
- La règle générale d'enrichissement secondaire champ par champ reste applicable aux autres sources admissibles. Cette restriction propre à UFCalendar pour les quatre organisations historiques ne doit pas être étendue à BoxeMag ou aux autres fournisseurs. Le complément de date PFL par BoxeMag demeure possible selon les garde-fous existants.

**État du pilote au 24 décembre 2026 :** la PR #139 est ouverte, non fusionnée, sur la branche `feat/ufcalendar-report-pilot-20261223`, à la tête `f8622843e22e1d55b10adc3333ca4918a12f27e4`. Elle contient deux commits et quatorze fichiers modifiés. Quatre exécutions/checks associés à cette tête ont été rapportés comme réussis, répartis entre trois définitions de workflows distinctes. Le pilote reste en mode rapport uniquement. Le succès des contrôles ne prouve ni le contenu du rapport, ni une intégration dans `main`, ni une écriture Supabase ou une publication publique. L'architecture commune issue de la PR #141 est un document de référence fusionné ; elle ne prouve pas que le système commun est implémenté.

## 17. Actualisation — couverture multi-organisations et résolution commune (26 décembre 2026)

Cette section actualise les décisions de portée et de publication. Les sections d'inventaire et d'audit datées du 19 décembre restent des photographies historiques ; elles ne prouvent pas l'état actuel de chaque connecteur.

### 17.1 Périmètre du produit

- L'objectif est de maximiser progressivement le nombre d'organisations MMA couvertes et les informations fiables publiables. UFC, PFL, ARES et Hexagone MMA sont le socle historique, pas la limite du produit.
- Une organisation n'est pas exclue parce qu'elle est multidisciplinaire ou parce qu'elle ne dispose pas d'une API officielle exploitable. Les sources secondaires sérieuses peuvent être utilisées pour étendre la couverture.
- Distinguer la discipline de l'organisation, de l'événement et de chaque combat. Conserver la valeur brute fournie par la source et la valeur normalisée lorsqu'une correspondance certaine existe. Une discipline inconnue n'est jamais assimilée au MMA.
- La qualification de discipline comme MMA s'applique aux combats avant leur inclusion comme combats MMA ; elle ne constitue pas une condition supplémentaire de visibilité de l'événement dans le calendrier, qui reste soumise uniquement aux critères « titre exploitable + date exploitable » (section 18.1). Pour UFCalendar, la valeur effective `MMA` renvoyée par le champ `bout.sport` peut servir à qualifier un combat même lorsque son origine (valeur propre au combat ou héritée de l'organisation) reste indéterminée ; elle demeure alors une information secondaire à confirmer, jamais officielle. Cette provenance indéterminée doit être conservée conformément à la section 18.3. L'architecture doit permettre d'ajouter progressivement d'autres disciplines après validation ; cela ne vaut pas activation immédiate de leur publication.

### 17.2 Priorité et complémentarité des sources

- Les collectes officielles historiques sont préservées. Pour chaque champ, une source officielle pertinente et actuelle est prioritaire.
- Cette priorité ne signifie pas qu'une source secondaire est interdite sur les organisations historiques. Une source secondaire admissible peut compléter un champ absent ou inexploitable pour UFC, PFL, ARES ou Hexagone MMA, avec provenance et fiabilité visibles, sans écraser une valeur officielle actuelle.
- Cette règle est générale à toutes les sources secondaires retenues, pas seulement à UFCalendar.
- Les trois niveaux d'information sont distincts : officiel ; confirmé par au moins deux sources réellement indépendantes ; non officiel / à confirmer. Une seule source secondaire crédible peut être publiée avec le dernier niveau, si les contrôles d'identité, de discipline et d'intégrité sont satisfaits et si la voie commune est activée.
- Plusieurs sites qui reprennent la même annonce ne constituent pas plusieurs sources indépendantes. La fraîcheur doit être évaluée à partir de la date de mise à jour réellement fournie par la source, lorsqu'elle existe, et non uniquement à partir de la date de collecte.
- La règle de visibilité du calendrier reste inchangée : titre exploitable et date exploitable sont requis ; les autres champs sont enrichis indépendamment.

### 17.3 État technique vérifié sur `main` au 26 décembre 2026

- La PR #139 est fusionnée ; le pilote UFCalendar est en rapport seul, limité dans son exécution actuelle à UFC/PFL, sans écriture Supabase ni publication.
- `collector/v2.py` utilise actuellement un filtre d'organisations limité à UFC, PFL, ARES et HEXAGONE. Un connecteur supplémentaire ne suffit donc pas à garantir le passage dans le traitement commun.
- `collector/update_reconciliation.py` classe les nouveaux combats non officiels en `watch_only`. Une voie générique complète de publication secondaire n'est pas encore démontrée.
- L'architecture commune reste une cible. Le schéma Supabase et les politiques n'ont pas été réaudités le 26 décembre ; les constats historiques des sections précédentes doivent être revérifiés avant toute migration ou décision de stockage.

### 17.4 Pipeline cible à construire

1. Connecteurs distincts par fournisseur, produisant des observations normalisées sans logique de publication spécifique.
2. Registre extensible des organisations, événements, combats, combattants et disciplines, avec identifiants externes stables.
3. Déduplication et résolution d'identité traçables, sans se limiter aux noms ou aux positions.
4. État de chaque champ avec valeur, sources, provenance, fiabilité, indépendance, fraîcheur, dates de collecte/mise à jour et historique.
5. Résolution automatique champ par champ : officiel prioritaire pour le champ documenté ; secondaire crédible pour les champs absents ; contradictions conservées et visibles.
6. Propositions et publication communes, avec statut de fiabilité visible, contrôles automatiques, journal et retour arrière.
7. Non-régression obligatoire des pipelines officiels, du site et de l'export de secours.

Aucune migration, écriture de production, modification de connecteur ou activation de publication n'est réalisée par cette actualisation documentaire. La prochaine étape est un audit en lecture seule du raccordement commun et du schéma Supabase, puis une proposition de première évolution testable et réversible.

## 18. Décisions complémentaires — disciplines et provenance UFCalendar (26 décembre 2026)

Cette section complète la section 17. Elle prévaut sur les formulations historiques incompatibles, notamment les anciennes règles d'héritage non activé de la section 16.5. La section 16.5 reste un historique de la décision antérieure, pas la règle actuelle.

### 18.1 Classification et affichage

- **[Décision du propriétaire]** UFC, PFL, ARES et Hexagone MMA sont classées exclusivement MMA, mais uniquement pour leurs données issues de sources officielles. Cette classification permet de qualifier leurs événements et combats officiels comme MMA.
- **[Décision du propriétaire]** Si une source officielle indique explicitement une autre discipline pour un combat de ces organisations, conserver et signaler la contradiction ; ne pas la masquer par la classification générale.
- **[Décision du propriétaire]** Les données secondaires de ces quatre organisations ne bénéficient pas automatiquement de cette exception. Elles doivent être qualifiées selon leurs propres observations.
- **[Décision du propriétaire]** Les organisations multidisciplinaires restent admissibles. Pour le calendrier public, titre exploitable + date exploitable sont les seuls prérequis de contenu de l'événement. Ne pas exiger en plus qu'un combat MMA soit déjà identifié. La discipline doit en revanche être qualifiée au niveau du combat avant de l'inclure comme MMA.
- **[Décision du propriétaire]** UFCalendar est une source secondaire complémentaire : elle peut renseigner un champ officiel absent ou inexploitable sans remplacer une valeur officielle pertinente et actuelle du même champ.

### 18.2 Garde-fou de complémentarité

Une collecte officielle en échec, partielle, illisible, non demandée ou hors couverture ne prouve jamais l'absence d'une donnée officielle. Si une valeur officielle pertinente et valide est déjà connue, elle reste prioritaire. Si aucune valeur officielle valide n'est connue, une source secondaire admissible peut néanmoins compléter le champ ; la valeur doit être marquée `INCOMPLETE_OFFICIAL_COVERAGE` / « vérification officielle incomplète » et réévaluée après une collecte officielle complète. Seule une collecte officielle réussie avec couverture complète et état `not_provided` permet de qualifier `OFFICIAL_ABSENCE_VERIFIED`. Une panne de collecte ne doit donc ni écraser une valeur officielle connue, ni bloquer automatiquement tout complément secondaire.

### 18.3 Discipline UFCalendar : valeur et origine sur deux axes

**Éléments documentaires rapportés par l'investigation du 26 décembre :**
- Pour `GET /v1/fights/{id}`, la documentation consultée décrit `sport` comme « bout override, else the org sport » : la valeur effective est celle du combat si elle existe, sinon celle de l'organisation.
- Aucun champ distinct indiquant l'origine explicite ou héritée n'a été trouvé dans les extraits consultés.
- L'ancienne spécification OpenAPI consultée était en version 1.0.0 et ne permet pas de conclure sur l'exhaustivité de la spécification actuelle. Aucun appel authentifié ni aucune réponse réelle n'ont été utilisés pour cette investigation.
- Le code de l'adaptateur actuel lit `row.get('sport')` et attribue `fight.sport` comme source de discipline. Cette étiquette peut laisser croire à tort que la valeur est propre au combat.

**Règle cible :**
- Séparer la valeur normalisée (`MMA`, `NON_MMA`, `UNKNOWN`) de l'origine (`EXPLICIT_FIGHT_SPORT`, `INHERITED_ORGANIZATION_SPORT`, `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED`, `NONE`).
- Pour UFCalendar, lorsque le champ de sport effectif est présent et égal à celui de l'organisation, l'origine reste `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED`. Si le champ effectif est absent, la discipline reste `UNKNOWN` : le consommateur ne refait pas un repli vers le sport de l'organisation.
- Une différence entre les deux valeurs peut établir une origine explicite seulement si le sport de l'organisation a été observé au même moment et dans le même contexte. Sans cette comparaison fiable, conserver l'origine indéterminée.
- Désigner le champ par son emplacement fournisseur (`bout.sport`), pas comme preuve d'origine (`fight.sport`).
- Conserver valeur brute, valeur normalisée, emplacement, sport d'organisation observé, provenance, fiabilité, règle documentaire et incertitude.
- Une valeur effective `MMA` peut être utilisée comme indication « secondaire à confirmer ». Elle n'est jamais officielle. Une valeur non-MMA reste non-MMA, qu'elle soit explicite ou héritée.
- Ne pas émettre `INHERITED_ORGANIZATION_SPORT` pour UFCalendar sans preuve directe. Ne pas extrapoler la sémantique du champ combat à `event.sport`.
- Deux endpoints ou deux champs UFCalendar ne constituent pas deux sources indépendantes et ne suffisent pas à obtenir le niveau « confirmé ».

### 18.4 Conséquence pour l'intégration

Le pilote UFCalendar reste en mode rapport seul et limité actuellement à UFC/PFL. La décision de complémentarité et les règles de discipline définissent le comportement cible ; elles ne rendent pas le connecteur générique, la persistance, la publication ou la couverture ARES/Hexagone opérationnels. Les changements de code et de schéma feront l'objet d'une mission distincte avec tests hors ligne et autorisation explicite.


## 19. Conception validée du résolveur multi-sources — 27 décembre 2026

La spécification fonctionnelle validée par le propriétaire est centralisée dans [ARCHITECTURE_COMMUNE.md](ARCHITECTURE_COMMUNE.md), section 18. La présente section rappelle les règles de gestion des sources ; elle ne décrit pas une intégration déjà opérationnelle.
- Les observations doivent être rapprochées des cinq types d'entités du contrat : organisation, événement, carte, combat et combattant.
- L'identité automatique repose sur un identifiant externe stable ou une relation fournisseur explicite vérifiée. Les noms, dates, positions, paires de combattants et textes de section ne sont que des indices de candidature.
- L'admissibilité et la résolution sont propres à chaque champ. Une valeur officielle pertinente, valide et actuelle déjà connue reste prioritaire.
- Si aucune valeur officielle valide n'est connue, une source secondaire admissible peut compléter même si la collecte officielle est incomplète ou échouée ; l'incertitude de couverture doit être visible et la décision réévaluée à la prochaine collecte officielle complète.
- Les six états de couverture du contrat sont `returned`, `not_provided`, `unsupported`, `not_requested`, `unreadable`, `unknown`. `explicit_null` est un état de valeur ; les erreurs sont portées par l'enveloppe de collecte.
- `CONFIRMED` exige une indépendance positivement prouvée pour le champ concerné. Les copies d'une même annonce, deux endpoints d'un même fournisseur ou une lignée inconnue ne sont pas deux confirmations.
- Une absence d'observation, même lors d'une collecte complète, n'annule ni ne supprime automatiquement une entité. Les changements explicites et les redirections sont historisés.
- Les valeurs retenues, les alternatives, les conflits, les preuves, la couverture et les raisons de décision doivent être exposés dans une simulation explicable.
- Les niveaux de fiabilité et les états de résolution sont deux dimensions distinctes. Une ambiguïté sur un champ ne doit pas bloquer les champs indépendants.
- La conception est validée, mais aucun résolveur, registre générique ou pipeline secondaire n'est opérationnel. La première étape technique proposée est un moteur Python hors ligne, sans Supabase ni appel fournisseur, après autorisation distincte.
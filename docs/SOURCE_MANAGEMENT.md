# Gestion des sources et réconciliation multi-sources

Dernière vérification documentaire : 19 décembre 2026. Référence du dépôt : `main` au commit `421951961ee9816f8f4a1d0a90b2ad547a9e9255`.

Ce document est le référentiel détaillé de la gestion des sources de MMA Agenda. Il complète [AI_CONTEXT.md](AI_CONTEXT.md), qui contient les règles durables du propriétaire, et [PROJECT_STATUS.md](PROJECT_STATUS.md), qui décrit l'état réel et le point de reprise. Il distingue systématiquement les capacités observées dans le code, les usages historiques, les pistes envisagées et l'architecture cible.

> **Règle de lecture :** la présence d'une URL, d'un nom de source ou d'un champ de provenance ne prouve pas qu'un adaptateur fonctionne, qu'une collecte est planifiée ou qu'une publication a lieu. Les statuts ci-dessous sont limités aux preuves relevées dans le dépôt au commit indiqué.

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

- Une information officielle, confirmée ou secondaire reconnue peut avoir vocation à être publiée avec sa qualification explicite, conformément à `AI_CONTEXT.md`.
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
- ne jamais écraser une décision publiée, rejetée ou bloquée par une simple collecte ;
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

Les PR #109 et #119 étaient ouvertes et en brouillon au moment de la vérification du 19 décembre. Leurs changements ne font pas partie de `main`. Elles doivent être examinées séparément avant de conclure sur l'architecture de publication ou le comportement public.

---

**Statut de ce document :** référentiel initial fondé sur le code et la documentation disponibles au commit indiqué. Ce n'est pas encore l'inventaire exhaustif de toutes les sources ni une spécification technique approuvée pour développement. Toute nouvelle capacité doit être ajoutée avec sa preuve, son statut d'intégration et sa date de vérification.

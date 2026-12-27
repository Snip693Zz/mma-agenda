# Index documentaire — MMA Agenda

## 1. Objet

Cet index indique quel document consulter selon la mission. Il évite de confondre les règles durables, l’état actuel du projet, les conceptions validées, les propositions d’évolution et les relevés historiques.

**Référence :** toujours vérifier les fichiers présents sur la branche `main` avant de considérer cet index ou un autre document comme à jour.

## 2. Ordre de lecture général

1. `DOCS_INDEX.md` — orientation documentaire.
2. `AI_CONTEXT.md` — règles durables, décisions métier et sécurité.
3. `AI_COLLABORATION.md` — rôles, autorisations, capacités des connecteurs et méthode de travail.
4. `PROJECT_STATUS.md` — état du projet documenté, vérifications récentes et point de reprise ; à revalider dans les sources techniques.
5. `ROADMAP.md` — priorités, étapes terminées et travaux envisagés ou à autoriser.
6. Les documents spécialisés correspondant à la mission.

`PROJECT_HISTORY.md` est prévu pour conserver la chronologie des travaux, décisions et audits. Ce document n’existe pas encore sur `main` : il ne doit donc pas être considéré comme une étape de lecture disponible. Dans l’attente de sa création, consulter l’historique GitHub et les documents datés concernés.

## 3. Rôle de chaque document

- `AI_CONTEXT.md` : règles métier, décisions durables, sécurité, autorisations et contraintes permanentes.
- `AI_COLLABORATION.md` : responsabilités du propriétaire, de ChatGPT et de Perplexity ; preuves attendues et procédure de contrôle.
- `PROJECT_STATUS.md` : commit de référence, PR ouvertes ou fusionnées, vérifications récentes, limites et point de reprise.
- `PROJECT_HISTORY.md` : document prévu pour conserver la chronologie des travaux, décisions et audits antérieurs. Il n’existe pas encore sur `main`.
- `ROADMAP.md` : priorités et travaux envisagés.
- `SOURCE_MANAGEMENT.md` : inventaire, rôles, couverture, provenance et réconciliation des sources.
- `ARCHITECTURE_COMMUNE.md` : contrat commun d'observation (section 17) et conception validée du résolveur (section 18) ; ces documents décrivent le comportement attendu, pas une implémentation opérationnelle.
- `CHANTIER_SOURCES_OFFICIELLES.md` : méthodes et optimisations des collecteurs officiels.
- `CHANTIER_SOURCES_SECONDAIRES.md` : fournisseurs secondaires, formats, couverture et protocole d’évaluation.
- `AUTOMATION.md` : description des workflows et de leurs déclencheurs, avec date de vérification.
- `SUPABASE.md` : schéma, migrations et constats documentés sur la base.
- `ARCHITECTURE.md` : référence historique à consulter seulement si nécessaire ; vérifier les documents plus récents avant de s’y fier.

## 4. Deux questions distinctes : décision et réalité technique

### A. Qu’est-ce qui est décidé ou autorisé ?

Sources à consulter :

1. Instructions explicites et récentes du propriétaire.
2. Règles durables consignées dans `AI_CONTEXT.md`.
3. Décisions métier détaillées dans les documents spécialisés.

Une décision récente du propriétaire peut rendre une formulation documentaire obsolète. Il faut alors proposer sa correction.

**Une décision ou une autorisation ne prouve jamais qu’une modification a été réalisée.** Une autorisation reste limitée à son objet et à son périmètre.

### B. Qu’est-ce qui existe ou a réellement été exécuté ?

Vérifier directement la source technique concernée :

- GitHub : branche, commit, fichiers, diff et état des PR.
- GitHub Actions : exécution, workflow, job, conclusion, journaux et artefacts disponibles.
- Supabase : schéma, migrations, permissions et données, uniquement si la mission le nécessite.
- Site public : données effectivement servies et rendu visible.

Une PR ouverte n’est pas intégrée. Un fichier présent sur `main` ne prouve pas qu’une fonctionnalité est opérationnelle. Un test réussi ne prouve pas une publication en production. La fusion d’un document d’architecture ne prouve pas que cette architecture est développée.

## 5. Qualification obligatoire des informations

Dans les analyses et comptes rendus, distinguer :

- **Décision** : choix explicite du propriétaire.
- **Autorisation** : permission explicite d’effectuer une opération déterminée.
- **Fait vérifié** : constaté directement dans la source pertinente, à une date et sur un périmètre précisés.
- **Déclaré** : rapporté par le propriétaire, Perplexity ou un autre intervenant, sans vérification indépendante.
- **Proposition** : solution envisagée, non approuvée ou non mise en œuvre.
- **Hypothèse** : explication plausible qui reste à démontrer.
- **Non vérifié** : information dont la preuve manque ou n’a pas été contrôlée.

Ne jamais transformer une déclaration en fait vérifié, une proposition en décision ou une décision en preuve d’exécution.

## 6. Parcours de lecture selon la mission

- Audit GitHub : `AI_CONTEXT.md`, `AI_COLLABORATION.md`, `PROJECT_STATUS.md`, puis fichiers et PR concernés.
- Audit Supabase : mêmes documents, puis `SUPABASE.md` et vérification en lecture seule du catalogue concerné.
- Collecte officielle : `SOURCE_MANAGEMENT.md`, `CHANTIER_SOURCES_OFFICIELLES.md`, `AUTOMATION.md`, puis code concerné.
- Source secondaire : `SOURCE_MANAGEMENT.md`, `CHANTIER_SOURCES_SECONDAIRES.md`, `ARCHITECTURE_COMMUNE.md`, puis pilote et preuves disponibles.
- Évolution d’architecture : `AI_CONTEXT.md`, `SOURCE_MANAGEMENT.md`, `ARCHITECTURE_COMMUNE.md`, `ROADMAP.md`.
- Reprise d’un ancien chantier : `PROJECT_STATUS.md`, puis historique des commits et PR GitHub ainsi que les documents datés concernés. `PROJECT_HISTORY.md` pourra être consulté lorsqu’il aura été créé et intégré à `main`.

## 7. Règles de maintenance documentaire

- Une règle durable doit avoir un emplacement de référence unique ; les autres documents peuvent la résumer et renvoyer vers cet emplacement.
- L’état courant doit rester séparé de l’historique.
- Toute information dynamique doit comporter une date et un périmètre de vérification.
- Les documents historiques doivent être explicitement identifiés comme tels.
- Les liens internes doivent être vérifiés après chaque réorganisation.
- Après une mission importante, examiner si les documents de référence doivent être actualisés.
- Une mise à jour documentaire ne vaut jamais autorisation de modifier le code, les workflows, les secrets, la configuration, Supabase ou les publications.

## 8. Périmètre de cet index

Cet index organise la documentation ; il ne valide aucune fonctionnalité, aucun collecteur, aucune automatisation et aucune donnée de production.

L’ajout d’un lien depuis `README.md` constitue une modification distincte. Il n’est pas inclus dans le présent chantier et devra être soumis séparément.

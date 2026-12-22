# Feuille de route

État documentaire actualisé le 22 décembre 2026 ; les repères historiques ci-dessous conservent leur date propre. `main` est la référence pour ce qui est intégré. Une PR ouverte, un test de source ponctuel, une migration enregistrée, un workflow configuré ou des tests CI réussis ne prouvent pas à eux seuls une publication métier de bout en bout.

Le point de reprise détaillé et les preuves datées sont dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'organisation de la collaboration dans [AI_COLLABORATION.md](AI_COLLABORATION.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), les méthodes détaillées dans [CHANTIER_SOURCES_OFFICIELLES.md](CHANTIER_SOURCES_OFFICIELLES.md) et [CHANTIER_SOURCES_SECONDAIRES.md](CHANTIER_SOURCES_SECONDAIRES.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié au 21 décembre 2026

- `main` : commit `c322ac85fef27350529687e82ae2345fee960220`, issu de la fusion de la PR #109.
- La PR #109 est intégrée. Lors du contrôle effectué avant l'ouverture de la présente PR #134, la PR #119 était la seule autre PR ouverte ; elle était en brouillon et non fusionnée.
- La PR #119 retire l'affichage public des rapports PFL obsolètes, mais ne modifie pas les permissions SQL de la fonction de rapport.
- Les nouveaux tests de sources secondaires et les méthodes candidates de simplification officielle sont des pistes documentées ; aucun adaptateur UFCalendar, Next Fight ou Fight Forensics n'a été identifié sur le commit de référence.
- Le rapport Perplexity du 21 décembre décrit des tests ponctuels de calendriers ICS et de l'API BoxeMag. Ces résultats restent attribués à Perplexity tant qu'ils ne sont pas reproduits indépendamment.

## Priorités de travail

**Principe transversal :** vérifier systématiquement la méthode de collecte la plus rapide, simple, fiable et maintenable pour chaque source officielle ou secondaire. Rechercher une API gratuite adaptée, puis les flux structurés et accès directs autorisés avant de recourir à l'extraction HTML ou au navigateur. Comparer couverture, fraîcheur, stabilité, quotas, conditions d'utilisation et coût nul ; ne remplacer aucun collecteur sans tests et autorisation. Voir les fiches [sources officielles](CHANTIER_SOURCES_OFFICIELLES.md) et [sources secondaires](CHANTIER_SOURCES_SECONDAIRES.md).

**Règle métier transversale — décision du 22 décembre 2026 :** toutes les informations sont collectées et enrichies champ par champ (événements, dates, lieux, horaires, cartes, combats, combattants, palmarès, statistiques, résultats, etc.). La source officielle est recherchée en premier ; une source secondaire admissible complète un champ absent, avec provenance et fiabilité propres. Une information officielle ultérieure remplace automatiquement le champ secondaire correspondant. Un événement n'est visible dans le calendrier public que s'il possède un titre et une date exploitables, officiels ou secondaires ; les autres champs manquants ne bloquent pas à eux seuls l'affichage. Cette règle est désormais une exigence de conception, pas une preuve de mise en œuvre dans le code ou Supabase. L'audit technique devra vérifier séparément le modèle de données, les collecteurs, les règles de résolution, la publication et le rendu public.

1. **Piloter l'intégration de sources secondaires, en commençant par le pilote UFCalendar, avec comparaison de l’API gratuite et du flux ICS.** Démarrer en mode rapport uniquement, sans écriture Supabase ni publication. Vérifier la couverture, les formats, la fraîcheur, les doublons, les divergences, les conditions d'accès et le filtre strict des organisations exclusivement MMA. Conserver chaque observation comme secondaire ; ne pas modifier la politique générale de publication progressive.
2. **Étendre ensuite les sources secondaires par étapes.** Évaluer Next Fight ICS après le pilote UFCalendar, puis l'API WordPress BoxeMag (notamment le filtre de discipline, la résolution des taxonomies et l'extraction des combats). Étudier Fight Forensics plus tard pour l'enrichissement historique/statistique, après clarification de ses conditions d'accès et de l'éligibilité du projet.
3. **Simplifier les collectes officielles sans remplacer prématurément les méthodes actuelles.**
   - UFC : étudier le flux JSON CloudFront lié à l'identifiant d'événement présent dans la page officielle.
   - PFL : tester l'appel AJAX de carte directement en HTTP, sans navigateur, avec les paramètres et preuves nécessaires.
   - ARES : analyser les pages officielles filtrées par compétition (`?competition=`) et tester une extraction HTML directe.
   - Hexagone MMA : examiner l'API WordPress officielle et les champs réellement exposés.
   Pour chaque méthode, comparer couverture et données au collecteur existant, ajouter des tests de non-régression et conserver un retour arrière possible avant toute proposition de remplacement.
4. **Reprendre la PR #119.** Revoir son diff et ses contrôles sur le `main` courant. Examiner séparément les droits effectifs de la fonction SQL de rapports PFL : le retrait de l'interface ne retire pas l'accès API direct. Ne pas modifier les permissions sans décision explicite.
5. **Auditer les automatisations de bout en bout.** Vérifier les déclencheurs planifiés, les exécutions réelles, les publications journalisées et les données effectivement servies sur le site. Contrôler les interactions entre workflows, les arrêts après résultats incertains et la fraîcheur de `mma-data.json`.
6. **Améliorer la qualité et la couverture des données.** Auditer événements, cartes, combats, dates, horaires, identités, doublons, palmarès de substitution et propositions expirées. Conserver la provenance et le niveau de fiabilité champ par champ ; ne jamais déduire une information non publiée.
7. **Poursuivre les chantiers d'architecture et de sécurité.** Reprendre le registre canonique des combattants, la provenance par champ, les permissions Supabase, la comparaison du contenu des migrations historiques et les tests de concurrence.

## Garde-fous de pilotage

- Seules les organisations exclusivement consacrées au MMA sont admissibles. Exclure les organisations multisports de combat, même lorsqu'elles organisent des combats MMA.
- Une source secondaire généraliste peut être consultée, mais les événements d'organisations exclues ne doivent pas entrer dans MMA Agenda.
- Le pilote UFCalendar est en mode rapport uniquement. Aucune écriture Supabase ni publication n'est comprise dans ce périmètre.
- La limite du pilote n'annule pas la politique générale de publication progressive des sources secondaires déjà décidée.
- La fusion d'une PR, l'application d'une migration en production et l'activation d'une politique ou d'une variable de publication sont des décisions distinctes.
- Ne pas considérer une migration présente dans l'historique Supabase comme une preuve de publication applicative effective.
- Ne pas déduire l'état d'une variable GitHub Actions de son nom, du code ou du résultat d'un workflow. Vérifier son état sans exposer sa valeur uniquement si cela devient nécessaire et autorisé.
- Commencer les audits en lecture seule. Définir avant chaque mission son objectif, son périmètre, ses risques, ses vérifications attendues et ses critères d'arrêt.
- Préserver les données existantes en cas d'incertitude ; privilégier des changements limités, testables et réversibles.
- N'introduire aucun service payant, abonnement, API payante ou crédit supplémentaire sans décision expresse.

## Repères historiques

- L'interface statique, les collecteurs UFC/PFL, les mécanismes de propositions et les exports de secours sont présents dans le dépôt. Leur présence ne prouve pas que toutes les voies publient effectivement des données.
- Le run #169 avait réussi au niveau du workflow mais n'avait trouvé aucun candidat de création de carte PFL et n'avait effectué aucun appel SQL d'enregistrement de carte. Il ne prouve pas une publication de bout en bout.
- Les relevés du 10 décembre sur les volumes de données et les politiques Supabase sont historiques. Ils doivent être refaits avant toute décision opérationnelle.

# Feuille de route

État documentaire au 20 décembre 2026. `main` est la référence pour ce qui est intégré. Une PR ouverte, une migration enregistrée, un workflow configuré ou des tests CI réussis ne prouvent pas à eux seuls une publication métier de bout en bout.

Le point de reprise détaillé et les preuves datées sont dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'organisation de la collaboration dans [AI_COLLABORATION.md](AI_COLLABORATION.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié au 20 décembre 2026

- `main` : commit `62f0bf855a3076a73e0fd5cedb785629e936ed23`, issu de la fusion de la PR #132.
- Les PR #127, #128, #129, #130, #131 et #132 sont fusionnées.
- La migration PFL `20261219235512_pfl_position_reconciliation_v1.sql`, ajoutée par #128, est présente dans l'historique des migrations du projet Supabase de production.
- Le workflow manuel de réparation de l'historique, run `50580351112`, est terminé avec succès. Les étapes de contrôle, de retrait de l'entrée incorrecte, d'enregistrement de la version réelle et de contrôle final ont réussi.
- La publication PFL n'est pas déclarée activée. La valeur de `PFL_POSITION_PUBLISH` n'a pas été lue ; ne pas conclure à son état.
- Deux PR applicatives restent ouvertes, toutes deux en brouillon : #109 et #119. La PR documentaire #133 porte cette actualisation et reste ouverte en brouillon pour revue.

## Priorités de travail

1. **Reprendre la PR #109 — publisher applicatif PFL.** Faire une revue indépendante du diff complet sur le `main` courant. La branche est divergente, avec 62 commits en avance et 8 en retard, et sa base commune est `1498e253`. Examiner les changements déjà intégrés par #128, les dépendances entre le publisher Python et la migration désormais présente, les tests et les garde-fous. Ne pas synchroniser, fusionner ou activer la publication avant revue et autorisations distinctes.
2. **Reprendre la PR #119 — rapports PFL.** Revoir son diff et ses contrôles sur le `main` courant (branche divergente : 1 commit en avance, 13 en retard). Analyser séparément les droits effectifs de `pfl_reconciliation_reports_v1()` : le retrait de l'interface ne retire pas l'accès API direct. Ne pas modifier les permissions sans décision explicite.
3. **Auditer les automatisations de bout en bout.** Vérifier les déclencheurs planifiés, les exécutions réelles, les publications journalisées et les données effectivement servies sur le site. Contrôler les interactions entre workflows, les arrêts après résultats incertains et la fraîcheur de `mma-data.json`.
4. **Compléter la couverture des organisations.** Établir précisément la chaîne quotidienne de collecte, qualification, publication et export pour UFC, PFL, ARES et Hexagone. Priorité aux voies ARES et Hexagone dont la couverture quotidienne complète reste à démontrer.
5. **Améliorer la qualité des données.** Auditer événements, cartes, combats, dates, horaires, identités, doublons, palmarès de substitution et propositions expirées. Conserver la provenance et le niveau de fiabilité champ par champ ; ne jamais déduire une information non publiée.
6. **Poursuivre les chantiers d'architecture et de sécurité.** Reprendre le registre canonique des combattants, la provenance par champ, les permissions Supabase, la comparaison du contenu des migrations historiques et les tests de concurrence. La concordance des noms et versions des migrations ne prouve pas l'identité de leur contenu.

## Garde-fous de pilotage

- La fusion d'une PR, l'application d'une migration en production et l'activation d'une politique ou d'une variable de publication sont des décisions distinctes.
- Ne pas considérer une migration présente dans l'historique Supabase comme une preuve de publication applicative effective.
- Ne pas déduire l'état d'une variable GitHub Actions de son nom, du code ou du résultat d'un workflow. Vérifier son état sans exposer sa valeur uniquement si cela devient nécessaire et autorisé.
- Commencer les audits en lecture seule. Définir avant chaque mission son objectif, son périmètre, ses risques, ses vérifications attendues et ses critères d'arrêt.
- Préserver les données existantes en cas d'incertitude ; privilégier des changements limités, testables et réversibles.

## Repères historiques

- L'interface statique, les collecteurs UFC/PFL, les mécanismes de propositions et les exports de secours sont présents dans le dépôt. Leur présence ne prouve pas que toutes les voies publient effectivement des données.
- Le run #169 avait réussi au niveau du workflow mais n'avait trouvé aucun candidat de création de carte PFL et n'avait effectué aucun appel SQL d'enregistrement de carte. Il ne prouve pas une publication de bout en bout.
- Les relevés du 10 décembre sur les volumes de données et les politiques Supabase sont historiques. Ils doivent être refaits avant toute décision opérationnelle.

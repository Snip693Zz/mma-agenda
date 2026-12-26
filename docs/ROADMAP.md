# Feuille de route

État documentaire au 26 décembre 2026. `main` est la référence pour ce qui est intégré. Une piste documentée, un compte fournisseur, une clé API, un test ponctuel, une PR ouverte ou un check CI réussi ne prouvent pas à eux seuls une intégration ou une publication métier de bout en bout.

Le point de reprise et les preuves datées sont dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'organisation de la collaboration dans [AI_COLLABORATION.md](AI_COLLABORATION.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), les méthodes détaillées dans [CHANTIER_SOURCES_OFFICIELLES.md](CHANTIER_SOURCES_OFFICIELLES.md) et [CHANTIER_SOURCES_SECONDAIRES.md](CHANTIER_SOURCES_SECONDAIRES.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié au 26 décembre 2026

- `main` : commit `85105c56665cbe121bc83bb9f82ea2b0c26855cf`.
- PR #139 : ouverte et non fusionnée, branche `feat/ufcalendar-report-pilot-20261223`. La révision de code vérifiée est `b505d2960eae3504f157970204dd4a972cd3f9de` ; les mises à jour suivantes sont documentaires. La PR présente 17 fichiers modifiés.
- Les contrôles finaux sur cette tête sont terminés avec succès : 48/48 tests hors ligne UFCalendar ; vérification générale de l'agenda, y compris les contrôles de syntaxe, de workflows, de migration et 8 tests navigateur. Ces résultats valident les contrôles automatisés, pas une exécution réelle du pilote ni une publication.
- Le pilote REST est développé en mode rapport seul. Aucune exécution réelle n'a été lancée dans cette mission ; aucune écriture Supabase et aucune publication ne sont établies.
- Décisions des 24 et 26 décembre : les organisations multidisciplinaires sont admises ; la cible est d'ajouter progressivement les autres disciplines présentes dans les organisations couvertes par UFCalendar. La discipline de l'organisation, de l'événement et de chaque combat est distincte ; une discipline inconnue n'est jamais assimilée au MMA. La première phase de publication reste limitée au MMA identifié.

## État historique au 24 décembre 2026

La photographie du 24 décembre est conservée ci-dessous à titre historique ; elle est remplacée pour l'état courant par le relevé du 26 décembre.

## État historique au 22 décembre 2026

- `main` : commit `ac0863096a5d4fd8b4a7e9c704f53778f446e914`, issu de la fusion squash de la PR #137.
- Les PR #119, #134, #135, #136 et #137 sont fusionnées.
- La liste GitHub des PR ouvertes était vide lors du contrôle précédant la préparation de la présente mise à jour documentaire.
- Aucun adaptateur UFCalendar, Next Fight, Cito ou Fight Forensics n'a été établi sur le commit de référence. BoxeMag est utilisé comme complément de date dans le chemin PFL, ce qui ne prouve pas une intégration générale de son API WordPress.
- Le propriétaire a obtenu un accès UFCalendar par le parcours normal et rapporte des tests API authentifiés réussis le 22 décembre 2026. Le compte affichait Free, 100 requêtes/mois et 10/minute. Les contradictions entre documentation et conditions UFCalendar restent à clarifier. Les clés Fight Forensics et Cito n'ont pas été obtenues ; aucun test authentifié n'est établi pour ces deux sources.
- Les résultats d'audit de Perplexity du 22 décembre sont des déclarations rapportées, sauf lorsqu'ils ont été recoupés séparément. Les contradictions UFCalendar et les couvertures Cito restent ouvertes.

## Priorités de travail

**Principe transversal :** rechercher la méthode de collecte la plus rapide, simple, fiable et maintenable pour chaque source officielle ou secondaire. Examiner les API gratuites, les flux structurés et les accès directs avant HTML ou navigateur. Comparer couverture, fraîcheur, stabilité, quotas, coût total nul, facilité de maintenance et risques d'accès. Pour UFCalendar, l'analyse des conditions d'utilisation est hors périmètre de ce chantier selon la demande du propriétaire du 26 décembre 2026. Aucun contournement d'authentification, CAPTCHA, protection anti-automatisation, quota, limitation de débit ou blocage volontaire.

1. **Terminer la revue de la PR #139.** Les tests hors ligne (48/48) et les contrôles généraux sont réussis sur sa tête actuelle. La PR reste ouverte et non fusionnée ; vérifier le diff et les limites avant toute décision de fusion.
2. **Exécuter et évaluer le rapport UFCalendar réel.** L'exécution réelle n'a pas encore été faite. Lancer manuellement le workflow de rapport seul, examiner l'artefact, les événements non résolus, les disciplines, la couverture et les limites observées. Rester en lecture seule, sans écriture Supabase ni publication.
3. **Comparer API REST et ICS.** Après validation du rapport REST, comparer les deux formats sur un échantillon pertinent, sans multiplier les appels. Pour UFC/PFL, examiner les divergences des événements connus et les candidats secondaires absents de la base ; ces candidats restent non persistés et les données officielles ne sont jamais remplacées automatiquement.
4. **Évaluer Next Fight ICS.** Reprendre les flux par organisation, analyser UID, dates de modification, annulations et cartes ; l'échec ponctuel de récupération PFL par l'outil de Perplexity ne prouve pas une indisponibilité générale.
5. **Évaluer les autres sources secondaires.** BoxeMag WordPress et Cito restent des pistes à tester ; ne pas attribuer à Cito une couverture PFL/ARES non démontrée. Le propriétaire accepte le crédit/lien visible Fight Forensics demandé en échange de la clé gratuite ; préparer la demande par le parcours normal du fournisseur, puis vérifier la couverture avant toute intégration.
6. **Optimiser les collecteurs officiels sans remplacement prématuré.**
   - UFC : tester le JSON CloudFront lié à `event_fmid`.
   - PFL : comparer l'appel AJAX direct aux résultats Playwright, sans contourner de contrôle.
   - ARES : analyser les pages filtrées par `?competition=` et l'extraction HTML directe.
   - Hexagone MMA : vérifier les endpoints WordPress et leur schéma.
   Pour chaque méthode, comparer couverture et exactitude au collecteur actuel, tester les cas limites et prévoir un retour arrière.
7. **Auditer la fiabilité des automatisations et des données.** Reprendre les exécutions PFL, la pagination, les dates, les erreurs isolées, les journaux, les publications effectives et la fraîcheur des données servies. Préserver les garde-fous d'intégrité.
8. **Préparer l'architecture multi-sources et la provenance champ par champ.** Définir les observations, preuves, priorités de sources, conflits, historiques et projections avant toute migration ou modification de code/Supabase.

## Garde-fous de pilotage

- Les organisations multidisciplinaires peuvent être admises après vérification de leur identité et de leur couverture.
- Distinguer discipline de l'organisation, de l'événement et du combat. Ne publier comme MMA que les événements et combats identifiés comme tels ; une discipline inconnue ne vaut jamais MMA. Préparer l'extension progressive aux autres disciplines UFCalendar après qualification.
- L'héritage automatique de discipline n'est pas validé. La question d'un critère de présence préalable d'un combat MMA pour l'affichage d'un événement mixte reste ouverte. Dans le pilote actuel, seules les confrontations entre combats explicitement MMA et la base historique MMA sont comparées.
- En cas de doute sur l'identité, la discipline ou la provenance, conserver l'incertitude et ne pas qualifier par approximation.
- Le pilote UFCalendar reste en mode rapport uniquement : aucune écriture Supabase ni publication.
- Aucun service payant, abonnement, API payante ou crédit supplémentaire sans décision expresse.
- Ne jamais inscrire une clé API, un secret ou un mot de passe dans le dépôt ou une conversation.
- Les sources secondaires restent qualifiées comme secondaires, même lorsqu'elles fournissent une API structurée.
- L'analyse des conditions d'utilisation d'UFCalendar est hors périmètre de ce chantier selon la demande du propriétaire du 26 décembre 2026.
- Ne contourner aucune authentification, CAPTCHA, protection anti-automatisation, quota, limitation de débit ou blocage volontaire. En cas de refus ou de blocage, ne pas insister.
- Une méthode candidate ne remplace pas un collecteur existant avant comparaison documentée, tests de non-régression, retour arrière possible et autorisation explicite.
- La fusion d'une PR, l'application d'une migration en production et l'activation d'une politique ou d'une variable de publication sont des décisions distinctes.
- Commencer les audits en lecture seule. Définir avant chaque mission son objectif, son périmètre, ses risques, ses vérifications attendues et ses critères d'arrêt.
- Préserver les données existantes en cas d'incertitude ; privilégier des changements limités, testables et réversibles.

## Repères historiques

- Décision du 24 décembre 2026 : les organisations multidisciplinaires peuvent être admises ; seuls les événements et combats identifiés comme MMA sont publiables dans la première phase. Voir AI_CONTEXT.md et SOURCE_MANAGEMENT.md.
- La PR #141 a fusionné le document d'architecture commune uniquement. La PR #139 reste ouverte et non fusionnée ; elle prépare le traitement multidisciplinaire mais reste limitée au rapport UFCalendar, sans écriture ni publication.

- L'interface statique, les collecteurs UFC/PFL, les mécanismes de propositions et les exports de secours sont présents dans le dépôt. Leur présence ne prouve pas que toutes les voies publient effectivement des données.
- Le run PFL #199 du 22 décembre a rencontré une couverture incomplète et n'a publié aucun combat ; voir [PROJECT_STATUS.md](PROJECT_STATUS.md) pour le compte rendu détaillé. Ce run ne justifie pas d'assouplir les garde-fous.
- Les relevés anciens sur les volumes de données et les politiques Supabase sont historiques. Ils doivent être refaits avant toute décision opérationnelle.

# Feuille de route

État documentaire au 24 décembre 2026. `main` est la référence pour ce qui est intégré. Une piste documentée, un compte fournisseur, une clé API, un test ponctuel, une PR ouverte ou un check CI réussi ne prouvent pas à eux seuls une intégration ou une publication métier de bout en bout.

Le point de reprise et les preuves datées sont dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'organisation de la collaboration dans [AI_COLLABORATION.md](AI_COLLABORATION.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), les méthodes détaillées dans [CHANTIER_SOURCES_OFFICIELLES.md](CHANTIER_SOURCES_OFFICIELLES.md) et [CHANTIER_SOURCES_SECONDAIRES.md](CHANTIER_SOURCES_SECONDAIRES.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié au 24 décembre 2026

- `main` : commit `7addd19f68a32b9b6d0217850b3fb9d0cd3d6840`, issu de la fusion documentaire de la PR #141. Seul `docs/ARCHITECTURE_COMMUNE.md` a été intégré ; cela ne prouve pas que l'architecture décrite est implémentée.
- PR #139 : ouverte et non fusionnée, branche `feat/ufcalendar-report-pilot-20261223`, tête `f8622843e22e1d55b10adc3333ca4918a12f27e4`, deux commits et quatorze fichiers modifiés. Quatre exécutions/checks associés sont réussis, répartis entre trois définitions de workflows. Le pilote reste un rapport seul ; aucun contenu d'artefact, aucune écriture Supabase ni publication métier ne sont validés par ce seul résultat.
- La décision du propriétaire du 24 décembre autorise les organisations multidisciplinaires. Seuls les événements et combats identifiés comme MMA sont destinés à la publication MMA dans la première phase ; une discipline inconnue n'est jamais assimilée à MMA. La discipline de l'organisation, de l'événement et du combat doit être distinguée.

## État historique au 22 décembre 2026

- `main` : commit `ac0863096a5d4fd8b4a7e9c704f53778f446e914`, issu de la fusion squash de la PR #137.
- Les PR #119, #134, #135, #136 et #137 sont fusionnées.
- La liste GitHub des PR ouvertes était vide lors du contrôle précédant la préparation de la présente mise à jour documentaire.
- Aucun adaptateur UFCalendar, Next Fight, Cito ou Fight Forensics n'a été établi sur le commit de référence. BoxeMag est utilisé comme complément de date dans le chemin PFL, ce qui ne prouve pas une intégration générale de son API WordPress.
- Le propriétaire a obtenu un accès UFCalendar par le parcours normal et rapporte des tests API authentifiés réussis le 22 décembre 2026. Le compte affichait Free, 100 requêtes/mois et 10/minute. Les contradictions entre documentation et conditions UFCalendar restent à clarifier. Les clés Fight Forensics et Cito n'ont pas été obtenues ; aucun test authentifié n'est établi pour ces deux sources.
- Les résultats d'audit de Perplexity du 22 décembre sont des déclarations rapportées, sauf lorsqu'ils ont été recoupés séparément. Les contradictions UFCalendar et les couvertures Cito restent ouvertes.

## Priorités de travail

**Principe transversal :** rechercher la méthode de collecte la plus rapide, simple, fiable et maintenable pour chaque source officielle ou secondaire. Examiner les API gratuites, les flux structurés et les accès directs avant HTML ou navigateur. Comparer couverture, fraîcheur, stabilité, quotas, coût total nul, facilité de maintenance et risques d'accès. Les conditions d'utilisation floues ou restrictives sont consignées et présentées au propriétaire ; elles ne conduisent pas automatiquement à abandonner une piste. Aucun contournement d'authentification, CAPTCHA, protection anti-automatisation, quota, limitation de débit ou blocage volontaire.

1. **Finaliser et maintenir le dossier des accès gratuits.** Conserver les contradictions documentaires UFCalendar comme points à clarifier ; distinguer le plan Free affiché dans le compte, les tests API rapportés par le propriétaire et les conditions contractuelles qui restent à examiner.
2. **Comparer les méthodes UFCalendar déjà accessibles.** Comparer API REST et ICS en lecture seule, avec des requêtes parcimonieuses et sur un échantillon séparant les quatre organisations historiques (contrôle des divergences uniquement) des organisations supplémentaires candidates à une alimentation secondaire. Ne jamais transmettre la clé dans une conversation ou la commiter. Le pilote reste en mode rapport uniquement ; aucune écriture Supabase ni publication.
3. **Préparer le raccordement d'UFCalendar au moteur commun de collecte.** Définir le contrat de l'adaptateur, la normalisation, la conservation de la provenance et le rapport de collecte ; ne pas coder, écrire dans Supabase ni publier sans mission et autorisation distinctes.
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
- Distinguer discipline de l'organisation, de l'événement et du combat. Ne publier comme MMA que les événements et combats identifiés comme tels ; une discipline inconnue ne vaut jamais MMA.
- L'héritage automatique de discipline n'est pas validé. La question d'un critère de présence préalable d'un combat MMA pour l'affichage d'un événement mixte reste ouverte.
- En cas de doute sur l'identité, la discipline ou la provenance, conserver l'incertitude et ne pas qualifier par approximation.
- Le pilote UFCalendar reste en mode rapport uniquement : aucune écriture Supabase ni publication.
- Aucun service payant, abonnement, API payante ou crédit supplémentaire sans décision expresse.
- Ne jamais inscrire une clé API, un secret ou un mot de passe dans le dépôt ou une conversation.
- Les sources secondaires restent qualifiées comme secondaires, même lorsqu'elles fournissent une API structurée.
- Les conditions d'utilisation floues ou restrictives sont consignées et présentées au propriétaire ; elles ne sont pas, à elles seules, un motif automatique d'abandon. L'accès technique ne prouve pas un droit de réutilisation.
- Ne contourner aucune authentification, CAPTCHA, protection anti-automatisation, quota, limitation de débit ou blocage volontaire. En cas de refus ou de blocage, ne pas insister.
- Une méthode candidate ne remplace pas un collecteur existant avant comparaison documentée, tests de non-régression, retour arrière possible et autorisation explicite.
- La fusion d'une PR, l'application d'une migration en production et l'activation d'une politique ou d'une variable de publication sont des décisions distinctes.
- Commencer les audits en lecture seule. Définir avant chaque mission son objectif, son périmètre, ses risques, ses vérifications attendues et ses critères d'arrêt.
- Préserver les données existantes en cas d'incertitude ; privilégier des changements limités, testables et réversibles.

## Repères historiques

- Décision du 24 décembre 2026 : les organisations multidisciplinaires peuvent être admises ; seuls les événements et combats identifiés comme MMA sont publiables dans la première phase. Voir AI_CONTEXT.md et SOURCE_MANAGEMENT.md.
- La PR #141 a fusionné le document d'architecture commune uniquement. La PR #139 reste ouverte, non fusionnée et limitée au rapport UFCalendar.

- L'interface statique, les collecteurs UFC/PFL, les mécanismes de propositions et les exports de secours sont présents dans le dépôt. Leur présence ne prouve pas que toutes les voies publient effectivement des données.
- Le run PFL #199 du 22 décembre a rencontré une couverture incomplète et n'a publié aucun combat ; voir [PROJECT_STATUS.md](PROJECT_STATUS.md) pour le compte rendu détaillé. Ce run ne justifie pas d'assouplir les garde-fous.
- Les relevés anciens sur les volumes de données et les politiques Supabase sont historiques. Ils doivent être refaits avant toute décision opérationnelle.

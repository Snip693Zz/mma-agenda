# Feuille de route

État documentaire au 27 décembre 2026. `main` est la référence pour ce qui est intégré. Une piste documentée, un compte fournisseur, une clé API, un test ponctuel, une PR ou un check CI réussi ne prouvent pas à eux seuls une intégration ou une publication métier de bout en bout.

Le point de reprise et les preuves datées sont dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), l'architecture cible dans [ARCHITECTURE_COMMUNE.md](ARCHITECTURE_COMMUNE.md), les méthodes détaillées dans [CHANTIER_SOURCES_OFFICIELLES.md](CHANTIER_SOURCES_OFFICIELLES.md) et [CHANTIER_SOURCES_SECONDAIRES.md](CHANTIER_SOURCES_SECONDAIRES.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié au 27 décembre 2026

- Référence main vérifiée après fusion de la PR #148 : `2a20712aa769c8f7fb6c91d4d53fabfeae63e143`.
- La PR [#148](https://github.com/Snip693Zz/mma-agenda/pull/148) a intégré par squash le contrat commun d'observation v1.0-draft, onze fixtures synthétiques, quinze tests hors ligne et leur exécution dans la CI.
- Le workflow de validation de PR [#621](https://github.com/Snip693Zz/mma-agenda/actions/runs/52027670858) a réussi sur la tête de PR `f25635f2a7c9976e01832629048205526f1ce1a7` avant la fusion : 15 tests du contrat, 30 tests de contrôle des migrations, vérifications de syntaxe et tests navigateur. Ce n'est pas un contrôle post-fusion.
- Le contrat est intégré, mais aucun registre commun opérationnel, résolveur multi-sources, connecteur générique ou pipeline de publication secondaire n'est encore démontré.
- Le pilote UFCalendar reste en mode rapport seul ; aucune collecte réelle supplémentaire n'a été faite dans le cadre de la PR #148.
- Aucun changement de collecteur de production, de données, schéma ou migration Supabase ni aucune activation de publication n'a été effectué.

## Objectif produit et décisions structurantes

MMA Agenda doit maximiser progressivement le nombre d'organisations MMA couvertes et les informations fiables publiables. Les quatre organisations historiques UFC, PFL, ARES et Hexagone MMA sont un socle à préserver, pas une limite.

- Exploiter les sources officielles et secondaires sérieuses de façon complémentaire, en privilégiant les solutions gratuites.
- Ne pas exclure une organisation parce qu'elle est multidisciplinaire ou dépourvue d'une API officielle exploitable.
- Qualifier séparément la discipline de l'organisation, de l'événement et de chaque combat. Ne jamais assimiler une discipline inconnue ou un sport de combat voisin au MMA.
- Qualifier les combats individuellement avant de les inclure comme combats MMA. Pour l'affichage d'un événement dans le calendrier, le titre exploitable et la date exploitable sont les seuls prérequis de contenu : une carte mixte ou encore inconnue ne bloque pas l'événement. Préparer une structure multidisciplinaire extensible pour activer d'autres disciplines après validation.
- Résoudre les informations champ par champ : officiel prioritaire sur le même champ ; secondaire crédible autorisé à compléter un champ absent, avec provenance et niveau de fiabilité visibles.
- Préserver les pipelines officiels historiques. Une source secondaire ne doit jamais écraser ou dégrader une valeur officielle pertinente et actuelle.
- Les trois niveaux d'information restent distincts : officiel ; confirmé par au moins deux sources réellement indépendantes ; secondaire à confirmer. Une seule source secondaire crédible peut suffire à publier avec ce dernier niveau lorsque les conditions minimales et contrôles sont satisfaits.
- L'affichage d'un événement dans le calendrier exige toujours un titre exploitable et une date exploitable. Les autres champs peuvent être enrichis indépendamment.

## Priorités de travail

### 1. Audit de raccordement commun — TERMINÉ (lecture seule)

- Le diagnostic a confirmé des chemins spécialisés UFC/PFL, une découverte d'événements ARES/Hexagone sans collecte complète de cartes et combats démontrée, et un pilote UFCalendar rapport seul.
- Aucun registre commun d'observations, résolveur générique champ par champ ou pipeline générique de publication secondaire n'est opérationnel.
- Les fonctions de réconciliation génériques présentes dans le dépôt ne sont pas démontrées comme raccordées à un workflow de production.
- L'audit des workflows a relevé le couplage du rafraîchissement quotidien au résultat PFL, des tests non bloquants et un risque de saut du workflow de secours après un échec quotidien.
- Les contrôles Supabase et de l'interface sont détaillés dans [PROJECT_STATUS.md](PROJECT_STATUS.md), section 43. Aucun changement de code, de workflow ou de base n'a été effectué.

### 2. Définir le contrat commun des sources — TERMINÉ (PR #148, contrat v1.0-draft)

- Le contrat est documenté dans `ARCHITECTURE_COMMUNE.md`, section 17 : enveloppes de collecte, observations par entité/champ, identifiants, couverture, provenance, fiabilité, lignées de sources, discipline, horodatages, absences, erreurs et relations fournisseur.
- Onze fixtures synthétiques et quinze tests `unittest` hors ligne couvrent les principaux invariants représentés par le contrat.
- La CI de PR #148 a réussi sur sa tête avant fusion. Les fixtures restent synthétiques : aucune validation fournisseur réelle n'est acquise.
- Cette étape formalise le langage commun ; elle ne livre ni connecteur générique, ni résolveur, ni persistance, ni publication.

### 3. Concevoir le résolveur multi-sources — PROCHAINE ÉTAPE (conception uniquement)

- Définir le modèle de rapprochement des événements, combats et combattants à partir des identifiants externes, relations et éléments de preuve ; ne jamais dédupliquer sur le seul nom ou la seule position.
- Définir la résolution indépendante de chaque champ : priorité officielle sur le champ documenté, recours secondaire admissible, fraîcheur, fiabilité, indépendance et preuve.
- Formaliser les lignées de sources : les republications d'une même origine ne comptent pas comme confirmations indépendantes ; une indépendance non prouvée reste inconnue.
- Définir le traitement des contradictions, valeurs absentes, collectes partielles/échouées, changements de statut, remplacements d'adversaire et redirections d'identité.
- Préserver l'historique et la provenance des valeurs retenues/remplacées ; isoler l'incertitude au champ concerné.
- Prévoir une sortie explicable en mode simulation, avec décisions, preuves, raisons de non-résolution et cas ambigus ; aucune mutation automatique d'identité locale sans preuve suffisante.
- Livrable attendu : conception documentée, exemples de décisions et scénarios de test complémentaires. **Aucun code, appel fournisseur, changement Supabase, écriture de production ou publication dans cette étape.**

### 4. Implémenter et tester le résolveur — après validation de la conception

- Transformer la conception approuvée en composants limités, réversibles et testés hors ligne.
- Commencer par des fixtures synthétiques puis des échantillons fournisseurs réels explicitement autorisés ; comparer les résultats sans écriture de production.
- Mesurer les faux rapprochements, non-rapprochements, conflits et décisions automatiques ; arrêter si les identités ou la provenance ne peuvent pas être établies de façon sûre.

### 5. Préparer la publication secondaire commune

- Réutiliser autant que possible le mécanisme de propositions, contrôles, journalisation et publication existant.
- Permettre à une source secondaire crédible de compléter un champ officiel absent, y compris pour les quatre organisations historiques, sans écraser une valeur officielle actuelle.
- Afficher clairement les niveaux officiel, confirmé et secondaire à confirmer.
- Tester sur une base temporaire et avec des fixtures avant toute écriture de production.
- Garder l'activation de toute nouvelle voie d'écriture ou de publication désactivée jusqu'à autorisation explicite.

### 6. Étendre progressivement la couverture des organisations et sources

- UFCalendar : exploiter le pilote rapport seul comme base technique ; qualifier progressivement les organisations et les données de discipline. Aucun nouvel appel API authentifié sans autorisation distincte.
- Next Fight : évaluer les flux ICS, UID, annulations, changements et indépendance.
- BoxeMag : réexaminer l'API WordPress, ses taxonomies, relations et données de discipline.
- Fight Forensics : poursuivre uniquement par le parcours fournisseur normal et selon les conditions d'accès annoncées ; crédit visible accepté par le propriétaire.
- Cito : piste non validée ; ne pas supposer sa couverture ou ses limites.
- Continuer à rechercher d'autres sources sérieuses, en évaluant leur apport réel, leur coût nul, leur stabilité et leur capacité à fournir des données exploitables.

### 7. Simplifier les collectes officielles sans régression

- UFC : comparer le flux JSON candidat au collecteur existant.
- PFL : comparer l'appel HTTP direct aux résultats Playwright.
- ARES : examiner les pages par compétition et l'extraction HTML.
- Hexagone MMA : vérifier l'API WordPress et les relations.
- Ne remplacer aucune méthode avant comparaison documentée, tests de non-régression, retour arrière possible et autorisation explicite.

## Garde-fous de pilotage

- Commencer les audits en lecture seule.
- Aucun service payant, abonnement, API payante ou crédit supplémentaire sans décision expresse.
- Ne jamais demander ni enregistrer de secrets, clés API ou mots de passe.
- Ne contourner aucune authentification, CAPTCHA, protection anti-automatisation, quota, limitation de débit ou blocage volontaire.
- Une donnée secondaire reste identifiée comme secondaire, même si elle provient d'une API structurée.
- Une donnée secondaire crédible ne doit pas être bloquée uniquement parce que l'officiel ne l'a pas encore publiée ; les contrôles d'identité, de discipline, de cohérence et d'intégrité restent obligatoires.
- Une discipline inconnue n'est jamais présumée MMA. Pour UFCalendar, la discipline effective du combat peut qualifier celui-ci au niveau secondaire même si elle est héritée de l'organisation ; l'origine doit alors rester explicitement indéterminée lorsque l'API ne permet pas de la distinguer. Voir `AI_CONTEXT.md` section 3.2.
- Préserver les données existantes ; aucune suppression ni fusion d'identité locale sans règle traçable et retour arrière.
- La fusion d'une PR, une migration de production, l'activation d'une publication et le lancement d'un workflow d'écriture sont des décisions distinctes.
- Toute première évolution de code doit être limitée, testable, réversible et accompagnée de critères d'arrêt.

## Repères historiques

- La PR #139 a livré le pilote UFCalendar REST en rapport seul ; elle est fusionnée sur `main`. Voir [PROJECT_STATUS.md](PROJECT_STATUS.md), section 40.
- L'audit transversal en lecture seule est clôturé et consigné dans [PROJECT_STATUS.md](PROJECT_STATUS.md), section 43.
- Le contrat commun d'observation v1.0-draft a été intégré par la PR #148 ; son suivi et ses limites sont consignés dans [PROJECT_STATUS.md](PROJECT_STATUS.md), section 49. La prochaine étape est la conception du résolveur, sans implémentation.
- L'architecture commune reste une proposition de conception : les adaptateurs, la résolution et la publication secondaire génériques ne sont pas considérés comme opérationnels tant qu'ils ne sont pas démontrés dans le code et les données.
- Les relevés anciens de volumes Supabase et les audits de schéma doivent être datés et revérifiés avant toute décision opérationnelle.

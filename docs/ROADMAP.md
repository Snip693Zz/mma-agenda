# Feuille de route

État documentaire au 26 décembre 2026. `main` est la référence pour ce qui est intégré. Une piste documentée, un compte fournisseur, une clé API, un test ponctuel, une PR ou un check CI réussi ne prouvent pas à eux seuls une intégration ou une publication métier de bout en bout.

Le point de reprise et les preuves datées sont dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), l'architecture cible dans [ARCHITECTURE_COMMUNE.md](ARCHITECTURE_COMMUNE.md), les méthodes détaillées dans [CHANTIER_SOURCES_OFFICIELLES.md](CHANTIER_SOURCES_OFFICIELLES.md) et [CHANTIER_SOURCES_SECONDAIRES.md](CHANTIER_SOURCES_SECONDAIRES.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié au 26 décembre 2026

- Référence `main` avant la présente mise à jour documentaire : `e78d44953d4f9858e89b99923f011d4444e9c589` (fusion de la PR #146). Aucune PR ouverte n'a été retournée au contrôle préalable.
- La PR #139 a livré le pilote UFCalendar REST en mode rapport seul ; le workflow post-fusion [51901955014](https://github.com/Snip693Zz/mma-agenda/actions/runs/51901955014) s'est terminé avec succès, avec le job `browser` réussi.
- Le pilote UFCalendar ne persiste aucune proposition, n'écrit pas dans Supabase et ne publie pas. Son workflow réel reste manuel, limité à UFC/PFL et plafonné à quatre appels API par exécution.
- L'audit transversal en lecture seule est terminé ; ses constats détaillés, les exécutions observées et les limites sont consignés dans [PROJECT_STATUS.md](PROJECT_STATUS.md), section 43.
- Le système ne dispose pas encore d'un registre commun d'observations, d'un résolveur multi-sources champ par champ ni d'une voie générique de publication secondaire opérationnelle.
- Aucune modification de code, de workflow, de configuration ou de Supabase n'a été effectuée dans le cadre de cet audit.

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

### 2. Définir le contrat commun des sources — PROCHAINE ÉTAPE

- Un connecteur par source, avec une interface commune et sans logique de publication spécifique au fournisseur.
- Normaliser les observations d'événements, de combats, de combattants et de disciplines, en conservant les valeurs brutes.
- Conserver les identifiants externes stables, URLs, dates de mise à jour source lorsqu'elles existent, dates de collecte et historique.
- Mesurer la couverture réelle par organisation, source et champ.
- Éviter les développements redondants propres à chaque promotion.

### 3. Construire la résolution multi-sources et la provenance champ par champ

- Dédupliquer les entités sans s'appuyer uniquement sur les noms ou les positions de combat.
- Distinguer les sources indépendantes des sources qui recopient une même annonce.
- Résoudre les valeurs selon leur pertinence, fiabilité, indépendance et fraîcheur ; officiel prioritaire pour le champ qu'il documente.
- Préserver les contradictions et les valeurs remplacées dans l'historique.
- Résoudre automatiquement les changements ordinaires et limiter l'incertitude au champ concerné.

### 4. Préparer la publication secondaire commune

- Réutiliser autant que possible le mécanisme de propositions, contrôles, journalisation et publication existant.
- Permettre à une source secondaire crédible de compléter un champ officiel absent, y compris pour les quatre organisations historiques, sans écraser une valeur officielle actuelle.
- Afficher clairement les niveaux officiel, confirmé et secondaire à confirmer.
- Tester sur une base temporaire et avec des fixtures avant toute écriture de production.
- Garder l'activation de toute nouvelle voie d'écriture ou de publication désactivée jusqu'à autorisation explicite.

### 5. Étendre progressivement la couverture des organisations et sources

- UFCalendar : exploiter le pilote rapport seul comme base technique ; qualifier progressivement les organisations et les données de discipline. Aucun nouvel appel API authentifié sans autorisation distincte.
- Next Fight : évaluer les flux ICS, UID, annulations, changements et indépendance.
- BoxeMag : réexaminer l'API WordPress, ses taxonomies, relations et données de discipline.
- Fight Forensics : poursuivre uniquement par le parcours fournisseur normal et selon les conditions d'accès annoncées ; crédit visible accepté par le propriétaire.
- Cito : piste non validée ; ne pas supposer sa couverture ou ses limites.
- Continuer à rechercher d'autres sources sérieuses, en évaluant leur apport réel, leur coût nul, leur stabilité et leur capacité à fournir des données exploitables.

### 6. Simplifier les collectes officielles sans régression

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
- L'architecture commune reste une proposition de conception : les adaptateurs, la résolution et la publication secondaire génériques ne sont pas considérés comme opérationnels tant qu'ils ne sont pas démontrés dans le code et les données.
- Les relevés anciens de volumes Supabase et les audits de schéma doivent être datés et revérifiés avant toute décision opérationnelle.

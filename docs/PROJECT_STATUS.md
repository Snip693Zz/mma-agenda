# État du projet MMA Agenda

Dernier état de référence : 10 décembre 2026. `main` a été observée au commit `eed8a15` (fusion de la PR #93). La [PR #94](https://github.com/Snip693Zz/mma-agenda/pull/94), de `docs/ai-memory` vers `main`, est ouverte et non fusionnée lors de cette vérification.

Ce fichier est la référence de l’avancement et du point de reprise. Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md). Les travaux de fond sont détaillés dans la [feuille de route](ROADMAP.md).

## Contrôle périodique

- Compteur initial depuis la mise en place de ce suivi : 0 tâche terminée.
- Le compteur est indicatif si le suivi n’a pas pu être assuré. Une interruption ou un changement de conversation ne remet pas automatiquement ce compteur à zéro.
- Point de départ documentaire : vérifications du 10 décembre 2026. Prévoir le prochain contrôle global après 5 à 10 tâches terminées ; si le compte est incertain, signaler l’écart et vérifier la cohérence plutôt que d’attendre un chiffre exact.

## Implémenté et intégré sur `main`

- Site statique : calendrier, listes, fiches, lecture Supabase et deux niveaux de secours. Le déploiement et le rendu public ne sont pas confirmés par ce seul constat.
- UFC : collecte, journalisation et publication contrôlée implémentées. L’historique Supabase contient des publications UFC ; cela ne confirme pas le succès de chaque type de proposition ni le déclenchement de chaque cron.
- PFL : découverte, création et mise à jour d’événements, rapprochement et voies de publication implémentés. La création de cartes est raccordée aux workflows manuel et quotidien (PR #87 et #88). Le run #169 rapporté n’a trouvé aucun candidat et n’a effectué aucun appel SQL d’enregistrement de cartes ; il ne valide pas cette voie de bout en bout.
- Calendrier ouvert sur le mois courant (PR #92), historique du plus récent au plus ancien (PR #89) et exclusion des soirées UFC passées dans les propositions (PR #90, tests associés PR #91).
- Documentation technique intégrée via la PR #93. Le job `browser` de `verify.yml` a terminé avec succès sur le commit de tête `7987fe6` de cette PR ; ce résultat n’est pas une attestation du site déployé.

## Relevé Supabase daté — 10 décembre 2026

Ces statistiques constituent un relevé daté du 10 décembre 2026. Elles doivent être vérifiées de nouveau avant d’être présentées comme actuelles. Elles décrivent la base, pas les compteurs visibles sur le site ni le contenu de `mma-data.json`.

- 12 tables dans `public` ; 18 événements (11 UFC, 4 PFL, 2 ARES et 1 Hexagone).
- 32 cartes, dont 28 actives ; 172 combats ; 89 fiches de palmarès.
- 318 propositions, dont 188 en attente et 98 bloquées ; 165 propositions en attente avaient dépassé leur date d’expiration.
- 299 journaux de collecte. Sur les 33 migrations enregistrées, 10 avaient un fichier GitHub de même version et de même nom sur le `main` examiné. Le contenu de ces 10 migrations n’a pas été comparé.

## Travaux en cours ou interrompus

- Mémoire technique : les cinq fichiers convenus ont été enregistrés dans le commit initial `cd31fcf` sur la branche `docs/ai-memory`. La PR #94 est ouverte et non fusionnée ; la relecture et la décision de fusion restent à la charge du propriétaire.
- Aucun autre chantier interrompu n’a été identifié dans les sources consultées. Une branche existante ne suffit pas à prouver qu’un chantier est actif.

## Problèmes connus et points à vérifier

- Examiner les droits d’exécution et le cloisonnement des opérations Supabase. Les détails sensibles ne sont pas consignés dans ce dépôt public.
- Vérifier l’historique et le type de déclenchement des runs planifiés. Les journaux réels observés du 7 au 9 décembre ne suffisent pas à confirmer les créneaux déclarés ni à conclure qu’un cron était désactivé.
- Vérifier la fraîcheur de `mma-data.json`. Le commit du bot observé le 9 décembre à 18:13 UTC précède une publication de combats journalisée à 19:19 UTC ; ces horaires ne prouvent pas à eux seuls le contenu de l’export.
- Vérifier les interactions entre le rapprochement PFL planifié et celui du workflow quotidien, ainsi que l’écriture pouvant suivre un push sur `main` touchant le collecteur. Le premier rapprochement utilise `--apply` ; le second dépend de sa configuration.
- Définir le traitement des propositions expirées et distinguer celles qui exigent une décision de celles qui servent à la veille. Le refus UFC du run #169 est compatible avec le contrôle sur la date UTC : la soirée Saudi était déjà passée à la création de la proposition, toujours relevée en attente. La fréquence de répétition de l’avertissement n’est pas établie.
- ARES et Hexagone ont des mécanismes de découverte de listing, sans chaîne quotidienne de publication dédiée identifiée. ARES 46 était sans carte dans le relevé du 10 décembre.
- Revoir le traitement des palmarès non vérifiés et des valeurs `0-0-0`. Le relevé inclut aussi trois événements sans carte, huit cartes actives sans heure et une carte active sans combat. Ces absences ne prouvent pas que la source officielle avait déjà publié les informations.
- Vérifier la couverture des tests sur les écritures SQL et sur la chaîne réelle. Le job de tests du workflow quotidien n’est pas bloquant ; les tests navigateur ne constituent pas une vérification de la production.
- URL publique, configuration GitHub Pages, rendu sur smartphone, valeurs actuelles des variables Actions et historique complet des runs : non vérifiés. Ne jamais demander ni enregistrer les valeurs des secrets.

## Derniers changements et références GitHub

- 10 décembre 2026 : PR #93 fusionnée ; `main` observée à `eed8a15`.
- 9 décembre 2026 : dernier commit du bot sur le secours dans l’historique consulté (`c11d7d0`).
- 6 décembre 2026 : PR #87 à #92 intégrées dans l’historique consulté.
- `docs/update-documentation` existe encore ; la PR correspondante est fusionnée.
- `diagnostics/ufc-details` est une branche de diagnostic distincte, pas une branche de livraison à fusionner dans `main`.
- 10 décembre 2026 : création de la branche `docs/ai-memory`, enregistrement du commit initial `cd31fcf` et ouverture de la PR #94 vers `main`. Le job `browser` de `verify.yml` a réussi sur `cd31fcf` ; ce résultat ne vaut pas pour un commit ultérieur. Aucun nettoyage de branche n’a été décidé.
- Décision récente : proposer les mises à jour de la mémoire dans la même modification que chaque tâche, sous les validations habituelles.

## Prochaines tâches proposées — non engagées

1. Revoir en priorité les permissions Supabase, en lecture seule avant de soumettre toute correction à validation.
2. Vérifier les exécutions planifiées, la fraîcheur du secours et les interactions entre workflows d’écriture.
3. Définir le cycle de vie des propositions en attente, expirées et bloquées.
4. Compléter la couverture des sources et la qualité des données ; préparer l’alignement des migrations et des tests selon [ROADMAP.md](ROADMAP.md).

## Point de reprise

Relire la PR #94 et vérifier les checks du commit de tête au moment de la décision. Le propriétaire décide ensuite s’il souhaite fusionner la PR. Tant que la fusion n’est pas confirmée dans GitHub, la mémoire technique reste proposée dans la PR et n’est pas intégrée à `main`.

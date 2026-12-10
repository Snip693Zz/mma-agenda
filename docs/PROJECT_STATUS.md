# État du projet MMA Agenda

Dernier état de référence : 10 décembre 2026. `main` a été observée au commit `9fee907`, fusion par squash de la PR #94 qui a intégré la mémoire technique. Les autres PR ouvertes n’ont pas été examinées lors de cette mise à jour.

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
- Mémoire technique (`AI_CONTEXT.md`, `PROJECT_STATUS.md` et liens associés) intégrée via la PR #94, au commit `9fee907`.

## Relevé Supabase daté — 10 décembre 2026

Ces statistiques constituent un relevé daté du 10 décembre 2026. Elles doivent être vérifiées de nouveau avant d’être présentées comme actuelles. Elles décrivent la base, pas les compteurs visibles sur le site ni le contenu de `mma-data.json`.

- 12 tables dans `public` ; 18 événements (11 UFC, 4 PFL, 2 ARES et 1 Hexagone).
- 32 cartes, dont 28 actives ; 172 combats ; 89 fiches de palmarès.
- 318 propositions, dont 188 en attente et 98 bloquées ; 165 propositions en attente avaient dépassé leur date d’expiration.
- 299 journaux de collecte. Sur les 33 migrations enregistrées, 10 avaient un fichier GitHub de même version et de même nom sur le `main` examiné. Le contenu de ces 10 migrations n’a pas été comparé.

## Travaux en cours ou interrompus

- Mémoire technique : intégrée à `main` par la PR #94, fusionnée par squash au commit `9fee907`. Contrôle après fusion : l’empreinte Git de `PROJECT_STATUS.md` sur `main` à `9fee907` est identique à celle de la version validée sur `ae02cd8`. Pour les quatre autres fichiers, la concordance est déduite des noms et des nombres de lignes ajoutées ou supprimées affichés par GitHub, ainsi que de la fusion de la tête `ae02cd8` ; leurs contenus n’ont pas été comparés octet par octet. Les commits `cd31fcf` et `ae02cd8` appartenaient à la branche de la PR et ne sont pas des commits de `main` ; ne pas les utiliser comme référence sur `main`.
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

- 10 décembre 2026 : PR #94 fusionnée par squash ; `main` observée à `9fee907`. Le job `browser` de `verify.yml` avait réussi sur le commit de tête `ae02cd8` de la PR ; ce résultat n’est pas une attestation du site déployé.
- 10 décembre 2026 : PR #93 fusionnée ; `main` était alors à `eed8a15`.
- 9 décembre 2026 : dernier commit du bot sur le secours dans l’historique consulté (`c11d7d0`).
- 6 décembre 2026 : PR #87 à #92 intégrées dans l’historique consulté.
- `docs/update-documentation` existe encore ; la PR correspondante est fusionnée.
- `docs/ai-memory` existe encore, à `ae02cd8`, tête de la PR #94 fusionnée. Aucune décision de la conserver ou de la supprimer n’a été prise.
- `diagnostics/ufc-details` est une branche de diagnostic distincte, pas une branche de livraison à fusionner dans `main`.
- Décision récente : proposer les mises à jour de la mémoire dans la même modification que chaque tâche, sous les validations habituelles. Aucun nettoyage de branche n’a été décidé.

## Prochaines tâches proposées — non engagées

1. Revoir en priorité les permissions Supabase, en lecture seule avant de soumettre toute correction à validation.
2. Vérifier les exécutions planifiées, la fraîcheur du secours et les interactions entre workflows d’écriture.
3. Définir le cycle de vie des propositions en attente, expirées et bloquées.
4. Compléter la couverture des sources et la qualité des données ; préparer l’alignement des migrations et des tests selon [ROADMAP.md](ROADMAP.md).

## Point de reprise

La mémoire technique est sur `main` depuis le commit `9fee907`. Dans une nouvelle conversation, appliquer la procédure de reprise d’`AI_CONTEXT.md` : relire `AI_CONTEXT.md` et ce fichier sur `main`, puis vérifier le commit courant de `main`, les PR et les branches avant toute écriture. Les tâches ci-dessus restent proposées et non engagées ; aucune écriture n’est autorisée sans l’accord du propriétaire.

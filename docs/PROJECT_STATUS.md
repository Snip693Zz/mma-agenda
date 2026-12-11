# État du projet MMA Agenda

Ce fichier est la référence de l'avancement et du point de reprise. Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md). Les travaux de fond sont détaillés dans la [feuille de route](ROADMAP.md).

## Comment lire ce fichier

Chaque information appartient à l'une de ces trois catégories.

- **Vérifié** : constaté directement sur GitHub à la date indiquée. Il reste à re-contrôler au début de chaque nouvelle conversation.
- **Historique** : constaté à une date passée. Cela décrit un moment précis, pas l'état actuel.
- **À vérifier** : non établi, ou non revérifié depuis le relevé indiqué. Ne pas le présenter comme acquis.

Ce fichier ne peut pas contenir le commit de sa propre mise à jour. Le commit indiqué ci-dessous est celui de `main` observé avant cette mise à jour. Le commit courant se lit toujours sur GitHub.

## 1. Vérifié — état de GitHub le 10 décembre 2026

Heure de référence : environ 05h00, heure de Paris. Il s'agit d'une estimation : l'heure exacte du relevé n'a pas été enregistrée. Seule l'heure du commit `2dfaa13` (03:31 UTC) est établie par GitHub.

- `main` était au commit `2dfaa13` (PR #95, « docs: actualiser le statut après la fusion de la PR #94 »), créé le 10 décembre à 03:31 UTC.
- Aucune PR ouverte n'a été retournée par GitHub lors de ce contrôle.
- La PR #95 n'a modifié que `docs/PROJECT_STATUS.md`. Son check `browser` (`verify.yml`) a réussi sur la tête de la PR. Ce résultat ne valide ni le commit de fusion ni le site public.
- Le contenu de `docs/AI_CONTEXT.md` et de `docs/PROJECT_STATUS.md` sur `main` à `2dfaa13` est identique à celui des copies importées dans le projet Computer, d'après une lecture directe du texte.
- Branches existantes notables : `docs/ai-memory` (tête `ae02cd8`, celle de la PR #94 fusionnée), `docs/update-documentation` (tête `7987fe6`), `docs/status-after-pr94`, `diagnostics/ufc-details`, ainsi que de nombreuses branches `feat/`, `fix/` et `chore/` créées pour des PR passées. La présence d'une branche ne prouve pas qu'un chantier est actif. Aucun nettoyage n'a été décidé.

## 2. Historique — travaux intégrés sur `main`

Ces éléments ont été constatés dans l'historique GitHub consulté lors de précédentes vérifications.

- Site statique : calendrier, listes, fiches, lecture Supabase et deux niveaux de secours (JSON de secours validé, puis données intégrées). Le déploiement et le rendu public ne sont pas confirmés.
- UFC : collecte, journalisation et publication contrôlée implémentées. L'historique Supabase contient des publications UFC. Cela ne confirme pas le succès de chaque type de proposition ni le déclenchement de chaque cron.
- PFL : découverte, création et mise à jour d'événements, rapprochement et voies de publication implémentés. La création de cartes est raccordée aux workflows manuel et quotidien (PR #87 et #88). Le run #169 rapporté n'a trouvé aucun candidat et n'a effectué aucun appel SQL d'enregistrement de cartes. Il ne valide donc pas cette voie de bout en bout.
- Calendrier ouvert sur le mois courant (PR #92), historique du plus récent au plus ancien (PR #89) et exclusion des soirées UFC passées dans les propositions (PR #90, tests associés PR #91).
- Documentation technique intégrée via la PR #93. Le job `browser` de `verify.yml` a réussi sur son commit de tête `7987fe6`.
- Mémoire technique (`AI_CONTEXT.md`, `PROJECT_STATUS.md` et liens associés) intégrée via la PR #94, fusionnée par squash au commit `9fee907`.
- Mise à jour du statut après la PR #94 intégrée via la PR #95, au commit `2dfaa13`.
- Harmonisation de la mémoire technique via la PR #96 (commit `583c419`, 10 décembre, 04:39 UTC).
- Commit `e4bd2cc` : synchronisation automatique du fichier de secours par le bot GitHub Actions (10 décembre, 20:00 UTC).
- Référentiel `AI_COLLABORATION.md` et nouveau point 1 de la section 8 de `AI_CONTEXT.md` intégrés via la PR #99 (11 décembre, 07:02 UTC).
- Consignation de l'état vérifié de la PR #97 intégrée via la PR #98 (11 décembre, 07:03 UTC).

### Contrôle après fusion de la PR #94 (terminé)

- L'empreinte Git de `PROJECT_STATUS.md` sur `main` à `9fee907` était identique à celle de la version validée sur `ae02cd8`.
- Pour les quatre autres fichiers de la PR, la concordance a été déduite des noms de fichiers, des nombres de lignes modifiées et de la fusion de la tête `ae02cd8`. Leurs contenus n'ont pas été comparés octet par octet.
- Les commits `cd31fcf` et `ae02cd8` appartenaient à la branche de la PR et ne sont pas des commits de `main`. Ne pas les utiliser comme référence sur `main`.

## 3. Historique — relevé Supabase du 10 décembre 2026

Ce relevé date du matin du 10 décembre 2026. Il n'a pas été refait depuis. Il décrit la base, pas les compteurs visibles sur le site ni le contenu de `mma-data.json`.

- 12 tables dans `public` ; 18 événements (11 UFC, 4 PFL, 2 ARES et 1 Hexagone).
- 32 cartes, dont 28 actives ; 172 combats ; 89 fiches de palmarès.
- 318 propositions, dont 188 en attente et 98 bloquées. 165 propositions en attente avaient dépassé leur date d'expiration.
- 299 journaux de collecte.
- 33 migrations enregistrées, dont 10 avec un fichier GitHub de même version et de même nom sur le `main` examiné alors. Le contenu de ces 10 migrations n'a pas été comparé.
- Le projet Supabase `mma-agenda` apparaissait avec le statut `ACTIVE_HEALTHY` lors du diagnostic de connexion du 10 décembre. Aucune donnée n'a été relue à cette occasion.

## 4. À vérifier

Aucun de ces points n'est établi. Ils sont à traiter en lecture seule avant toute proposition d'écriture.

- Droits d'exécution et cloisonnement des opérations Supabase. Les détails sensibles ne sont pas consignés dans ce dépôt public.
- Historique et type de déclenchement des runs planifiés. Les journaux observés du 7 au 9 décembre ne suffisent pas à confirmer les créneaux déclarés, ni à conclure qu'un cron était désactivé.
- Fraîcheur de `mma-data.json`. Le commit du bot observé le 9 décembre à 18:13 UTC (`c11d7d0`) précède une publication de combats journalisée à 19:19 UTC. Ces horaires ne prouvent pas à eux seuls le contenu de l'export.
- Interactions entre le rapprochement PFL planifié et celui du workflow quotidien, et écriture pouvant suivre un push sur `main` touchant le collecteur. Le premier rapprochement utilise `--apply` ; le second dépend de sa configuration.
- Traitement des propositions expirées : distinguer celles qui exigent une décision de celles qui servent à la veille. Le refus UFC du run #169 est compatible avec un contrôle sur la date UTC : la soirée Saudi était déjà passée à la création de la proposition, toujours relevée en attente. La fréquence de répétition de l'avertissement n'est pas établie.
- ARES et Hexagone ont des mécanismes de découverte de listing, sans chaîne quotidienne de publication dédiée identifiée. ARES 46 était sans carte dans le relevé du 10 décembre.
- Palmarès non vérifiés et valeurs `0-0-0`. Le relevé du 10 décembre inclut aussi trois événements sans carte, huit cartes actives sans heure et une carte active sans combat. Ces absences ne prouvent pas que la source officielle avait déjà publié les informations.
- Couverture des tests sur les écritures SQL et sur la chaîne réelle. Le job de tests du workflow quotidien n'est pas bloquant, et les tests navigateur ne vérifient pas la production.
- URL publique, configuration GitHub Pages, rendu sur smartphone, valeurs actuelles des variables Actions et historique complet des runs. Ne jamais demander ni enregistrer les valeurs des secrets.
- Alignement des migrations Supabase et des fichiers GitHub.
- Réglages « Automatic branching » et « Deploy to production » de l'intégration GitHub/Supabase : non vérifiés. Ne pas présumer qu'ils sont désactivés.

## 5. Décisions en vigueur

- À la fin de chaque mission importante, proposer au propriétaire les mises à jour documentaires nécessaires. Elles peuvent être intégrées dans la même PR que le travail concerné ou dans une PR documentaire séparée. N’appliquer aucune modification documentaire sans l’autorisation explicite du propriétaire. Maintenir la cohérence entre `AI_CONTEXT.md` et `PROJECT_STATUS.md`, conformément à la section 9 d’[AI_CONTEXT.md](AI_CONTEXT.md).
- Aucun nettoyage de branche n'a été décidé.
- `diagnostics/ufc-details` est une branche de diagnostic distincte, pas une branche de livraison à fusionner dans `main`.
- `AI_COLLABORATION.md` définit la répartition des rôles entre le propriétaire, ChatGPT, Perplexity, GitHub Actions et Supabase, ainsi que le classement des capacités des connecteurs. Ces capacités sont à revérifier à chaque session.

## 6. Compteur de missions (indicateur facultatif)

- Compteur depuis la mise en place de ce suivi : 0 mission terminée.
- Ce compteur est un indicateur facultatif. Il n'y a aucune obligation de le maintenir. Si son suivi devient incertain, il peut être ignoré sans conséquence.
- Un contrôle global de cohérence reste conseillé après 5 à 10 missions terminées, sans attendre un chiffre exact.

## 7. Prochaines tâches proposées — non engagées

1. Revoir en priorité les permissions Supabase, en lecture seule avant de soumettre toute correction à validation.
2. Vérifier les exécutions planifiées, la fraîcheur du secours et les interactions entre workflows d'écriture.
3. Définir le cycle de vie des propositions en attente, expirées et bloquées.
4. Compléter la couverture des sources et la qualité des données ; préparer l'alignement des migrations et des tests selon [ROADMAP.md](ROADMAP.md).

## 8. Point de reprise

La mémoire technique initiale a été intégrée à `main` via la PR #94, au commit `9fee907`.
Elle a ensuite été harmonisée via la PR #96 (commit `583c419`).
Le référentiel `AI_COLLABORATION.md` a été ajouté par la PR #99
(commit de fusion `9619627`).

La dernière mise à jour du statut intégrée à `main` avant celle-ci est
la PR #98, fusionnée le 11 décembre 2026 à 07:03 UTC (commit de fusion
`0e7ad0a`).

La PR #97 constitue une proposition documentaire de sécurisation
des permissions de publication. Elle reste ouverte, en brouillon
et non fusionnée. L'historique de son état figure en section 9 ;
le dernier relevé figure en section 10.

Dans une nouvelle conversation, appliquer la procédure de reprise
d'AI_CONTEXT.md. Relire `AI_CONTEXT.md`, `PROJECT_STATUS.md` et
`AI_COLLABORATION.md` sur `main`, puis vérifier le commit courant,
les PR et les branches avant toute écriture.

Aucune application SQL ni modification Supabase n'est autorisée
par la PR #97.

## 9. Historique — état de GitHub le 11 décembre 2026 (avant les PR #98 et #99)

Contrôle effectué après la correction documentaire de la PR #97 et avant
les fusions des PR #98 et #99. `main` a changé depuis (voir section 10).

- `main` était au commit `e4bd2cc94d8a68b4e45e8a9dffdeec9d36894a36`.
- La PR #97 est ouverte, en brouillon et non fusionnée.
- Sa branche est `security/s0-restrict-publish-execute`.
- Son dernier commit est `18f7b3dc7bc3a8bb0d1b20f52f98d67d6b8cd434`.
- La PR contient trois commits et ne modifie qu'un seul fichier :
  `docs/proposals/s0_restrict_publish_update_functions.sql`.
- Le dernier commit corrige le commentaire relatif aux limites de l'atomicité transactionnelle.
- Le bloc SQL S0 est strictement identique à sa version précédente.
- Le contrôle automatique `browser` a réussi sur ce dernier commit.
- Ce résultat ne valide ni l'exécution du SQL ni son comportement en production.
- La proposition S0 n'a pas été appliquée à Supabase selon le compte rendu de la mission. Aucune fusion de la PR n'a été effectuée.

La PR reste une proposition de relecture. Toute application sur Supabase nécessitera une autorisation distincte.

## 10. Vérifié — état de GitHub le 11 décembre 2026 après les PR #98 et #99

Relevé vers 08h20, heure de Paris. Le commit indiqué est celui de `main` observé avant cette mise à jour.

- `main` est au commit `0e7ad0a5ad2113e44b3141d3789688f895b5153f` (fusion de la PR #98, 07:03:25 UTC), qui suit le commit de fusion `9619627` de la PR #99 (07:02 UTC).
- Les PR #98 et #99 sont fusionnées. La PR #99 a ajouté `docs/AI_COLLABORATION.md` et modifié uniquement le point 1 de la section 8 de `docs/AI_CONTEXT.md`. Son check `browser` avait réussi avant la fusion.
- `docs/AI_COLLABORATION.md` et le nouveau point 1 de la section 8 de `docs/AI_CONTEXT.md` sont présents sur `main`.
- La PR #97 reste ouverte, en brouillon et non fusionnée. Sa tête est toujours `18f7b3dc7bc3a8bb0d1b20f52f98d67d6b8cd434` et elle ne modifie que `docs/proposals/s0_restrict_publish_update_functions.sql`. C'est la seule PR ouverte.
- Les branches `docs/ai-collaboration-20261211` et `docs/status-s0-pr97` existent encore. Aucun nettoyage n'a été décidé.
- Ce relevé ne valide ni le site public, ni l'état de Supabase, ni l'application de la PR #97, qui n'a pas été appliquée.

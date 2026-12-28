# Pilote UFCalendar (REST) — rapport seul

Pilote exploratoire, **non opérationnel en production**. Il lit l'API REST UFCalendar, convertit les événements vers le format
commun de `collector/v2.py`, rapproche le résultat avec `refine()` (appelé sans modification) et écrit un rapport JSON.
Aucune base de données n'est lue ou écrite, rien n'est publié, toutes les données restent **secondaires**. Les `new_candidate`
sont des propositions calculées et visibles uniquement dans le rapport ; elles ne sont ni enregistrées ni publiées.

## Utilisation

Lancement manuel du workflow `ufcalendar-report.yml` (secret `UFCALENDAR_API_KEY` du dépôt) ou, en local :

    UFCALENDAR_API_KEY=... python -m sources.ufcalendar --output reports/ufcalendar-report.json

Sans clé, le programme s'arrête avant tout appel réseau (code 3).

## Appels et quota

- **4 appels par exécution par défaut, 16 au maximum** (`--max-calls`), nouvelles tentatives et pagination comprises. C'est un plafond local, pas une limite globale de la clé.
- **Réserve de quota : 20** (`--quota-reserve`). Dès que l'en-tête `x-ratelimit-remaining` est inférieur ou égal à la réserve, plus aucun appel n'est fait. Le quota est inconnu avant la première réponse : un appel est donc toujours tenté. `x-ratelimit-limit` et `x-ratelimit-reset` sont consignés dans `ufcalendar.quota`.
- Ordre : première page de `GET /v1/changes` (avec `since`, `limit=100`) et de `GET /v1/events` (`limit=100`), puis les pages suivantes jusqu'au bout (événements d'abord), puis les cartes.
- Cartes : un événement déjà rapproché avec la base et un nouveau candidat d'abord (changement de carte prioritaire), puis les autres changements de carte, puis toutes les autres cartes à venir UFC et PFL, dans la limite du plafond. Un événement n'est téléchargé qu'une fois.
- 429, 401, 403 et redirections : aucun nouvel essai. Erreur serveur : un seul nouvel essai. Les appels sont espacés de 7 s.
- Une réponse 304 signifie « inchangé » : ni erreur, ni liste vide. Le pilote n'envoie pas encore `If-None-Match`.

## État de la collecte

`ufcalendar.collection_status` vaut toujours l'une de ces valeurs, pour le seul périmètre du pilote (à venir, UFC et PFL) :

- `complete` : listes lues jusqu'au bout et toutes les cartes à venir obtenues (les événements passés, terminés ou annulés ne sont pas demandés) ;
- `partial` : quelque chose manque ou est illisible (code de sortie 0, avertissement dans le workflow) ;
- `empty` : listes lues jusqu'au bout et réellement vides ;
- `failed` : aucune des deux listes n'a pu être lue (code de sortie 1).

Le code de sortie vaut aussi 1 après un 401, 403, 429 ou une redirection. Détails :

- `ufcalendar.feeds` : `complete`, `truncated`, `error`, `unreadable`, `not_requested` ou `not_modified` ;
- `ufcalendar.truncated` : `call_budget`, `quota_reserve`, `missing_cursor`, `pagination_unknown`, `repeated_cursor`, `not_modified` ou code d'erreur ;
- `ufcalendar.card_states` : `fetched`, `empty`, `not_requested`, `unreadable`, `error` ou `not_modified` ;
- `ufcalendar.cards_not_fetched` : cartes non demandées faute d'appels, de quota ou après une erreur bloquante.

## Périmètre

- Organisations retenues dans cette première exécution : `ufc` et `pfl`. `bkfc` et `rizin` sont hors périmètre de ce pilote précis ; `oktagon` et `ksw` restent à qualifier. Cette liste n'est pas une exclusion définitive des autres organisations UFCalendar.
- Les événements et combats peuvent porter des disciplines différentes. Le rapport conserve la discipline brute fournie et sa forme normalisée séparément pour l'événement et chaque combat.
- Une discipline absente ou illisible reste `unknown` ; elle n'est jamais supposée MMA. Les combats d'autres disciplines restent dans le rapport mais ne sont pas comparés à la base historique MMA.
- Pour UFC/PFL, un événement absent de la base peut apparaître comme `new_candidate` dans le rapport. Les événements déjà connus produisent un rapprochement ou un signal de divergence ; aucune valeur secondaire ne remplace automatiquement la donnée officielle.
- Le rapport conserve `provider_event_id`, l'identifiant des combats (`provider_fight_id`) et des combattants, sans clé ni URL publique inventée.
- Aucune section prelims/main n'est déduite : elle n'est reportée que si l'API la fournit.

## Limites connues

- Les réponses suivent le schéma OpenAPI : le flux global `/v1/changes` porte un objet `event`, et la carte détaillée est dans `data.card`. Les changements de combat référencent le combat dans `before.fight_id` ou `after.fight_id` ; les fusions utilisent `after.merged_from_id` et `after.merged_into_id`.
- La comparaison avec le flux ICS n'est pas faite dans ce pilote.
- Le rapprochement par titre et par date de `refine()` reste prudent ; un événement déplacé est signalé par `possible_reschedule_of`.
- Le flux global des changements ne fournit pas le fuseau horaire ; le pilote reprend celui de l'événement lorsqu'il est disponible dans la liste des événements, sinon conserve l'impact horaire comme non résolu.

## Tests

    python -m unittest discover -s sources/ufcalendar/tests -t . -v

Les tests sont hors ligne : le réseau est bloqué, toutes les réponses sont simulées et les données sont synthétiques.

# Pilote UFCalendar (REST) — rapport seul

Pilote exploratoire, **non opérationnel en production**. Il lit l'API REST UFCalendar, convertit les événements vers le format
commun de `collector/v2.py`, rapproche le résultat avec `refine()` (appelé sans modification) et écrit un rapport JSON.
Aucune base de données n'est lue ou écrite, rien n'est publié, toutes les données restent **secondaires**. Les `new_candidate`
sont des propositions calculées et visibles uniquement dans le rapport ; elles ne sont ni enregistrées ni publiées.

## Utilisation

Lancement manuel du workflow `ufcalendar-report.yml` (secret `UFCALENDAR_API_KEY` à créer par le propriétaire) ou, en local :

    UFCALENDAR_API_KEY=... python -m sources.ufcalendar --output reports/ufcalendar-report.json

Sans clé, le programme s'arrête avant tout appel réseau (code 3).

## Appels et quota

- Au plus **4 appels par exécution**, nouvelles tentatives et pagination comprises (plafond local, pas une limite globale de la clé).
- Ordre : `GET /v1/changes` (avec `since`, `limit=100`), puis `GET /v1/events` (`limit=100`).
- Si les deux catégories existent, le pilote réserve ensuite un appel de détail à un événement déjà rapproché avec la base et un appel à un
  nouveau candidat. Dans chaque catégorie, un changement affectant la carte est prioritaire ; à défaut, le prochain événement futur admissible
  **sans changement enregistré** est échantillonné. Un événement ayant uniquement un changement d'horaire, de lieu ou un autre changement
  non lié à la carte n'est pas choisi comme échantillon de secours. Les appels restants servent aux autres cartes affectées par un changement,
  puis à la pagination.
- Un événement n'est téléchargé qu'une fois, même s'il comporte plusieurs changements. Le plafond de quatre appels reste absolu :
  une pagination peut donc être reportée et signalée dans `ufcalendar.truncated`.
- 429, 401, 403 et redirections : aucun nouvel essai. Erreur serveur : un seul nouvel essai. Les appels sont espacés de 7 s.
- Ce qui n'a pas été récupéré est listé dans `ufcalendar.cards_not_fetched` et `ufcalendar.truncated`.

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

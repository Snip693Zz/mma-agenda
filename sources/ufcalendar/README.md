# Pilote UFCalendar (REST) — rapport seul

Pilote exploratoire, **non opérationnel en production**. Il lit l'API REST UFCalendar, convertit les événements vers le format
commun de `collector/v2.py`, rapproche le résultat avec `refine()` (appelé sans modification) et écrit un rapport JSON.
Aucune base de données n'est lue ou écrite, rien n'est publié, toutes les données restent **secondaires**.

## Utilisation

Lancement manuel du workflow `ufcalendar-report.yml` (secret `UFCALENDAR_API_KEY` à créer par le propriétaire) ou, en local :

    UFCALENDAR_API_KEY=... python -m sources.ufcalendar --output reports/ufcalendar-report.json

Sans clé, le programme s'arrête avant tout appel réseau (code 3).

## Appels et quota

- Au plus **4 appels par exécution**, nouvelles tentatives et pagination comprises (plafond local, pas une limite globale de la clé).
- Ordre : `GET /v1/changes` (avec `since`, `limit=100`), `GET /v1/events` (`limit=100`), puis `GET /v1/events/{id}` pour les événements
  dont la carte a changé ou qui sont nouveaux (un seul téléchargement par événement, même avec plusieurs changements), puis les pages
  suivantes avec les appels restants.
- 429, 401, 403 et redirections : aucun nouvel essai. Erreur serveur : un seul nouvel essai. Les appels sont espacés de 7 s.
- Ce qui n'a pas été récupéré est listé dans `ufcalendar.cards_not_fetched` et `ufcalendar.truncated`.

## Périmètre

- Organisations retenues : `ufc` et `pfl`. `bkfc` et `rizin` sont exclues ; `oktagon` et `ksw` attendent la vérification MMA-only.
- Le rapport conserve `provider_event_id`, l'identifiant des combats (`provider_fight_id`) et des combattants, sans clé ni URL publique inventée.
- Aucune section prelims/main n'est déduite : elle n'est reportée que si l'API la fournit.

## Limites connues

- Les formes de réponse de `/v1/changes` et de la carte détaillée sont **inférées** (seul `/v1/events` est documenté par l'OpenAPI) :
  à valider sur une première réponse réelle ; les parseurs sont tolérants et signalent ce qu'ils ne comprennent pas.
- La comparaison avec le flux ICS n'est pas faite dans ce pilote.
- Le rapprochement par titre et par date de `refine()` reste prudent ; un événement déplacé est signalé par `possible_reschedule_of`.
- Les conditions d'utilisation UFCalendar présentent des contradictions documentaires, consignées dans `docs/CHANTIER_SOURCES_SECONDAIRES.md`.

## Tests

    python -m unittest discover -s sources/ufcalendar/tests -t . -v

Les tests sont hors ligne : le réseau est bloqué, toutes les réponses sont simulées et les données sont synthétiques.

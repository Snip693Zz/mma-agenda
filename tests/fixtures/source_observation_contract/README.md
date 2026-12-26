# Fixtures synthétiques — contrat d'observation v1

Ces fichiers sont des exemples de données **entièrement fictives**, destinés à préparer la validation du contrat décrit dans `docs/ARCHITECTURE_COMMUNE.md`, section 17.

- Aucun événement, combat, combattant, identifiant, horodatage ou URL ne provient d'une source réelle.
- Les URL utilisent le domaine réservé `example.invalid`.
- Aucun secret, jeton, appel réseau ou accès Supabase n'est requis.
- Le champ `contract_version` reste `1.0-draft` : la structure logique est approuvée pour cette étape, mais son schéma formel et sa validation automatisée ne sont pas encore acquis.
- Les propriétés `expected_resolution`, `source_relationships` et `fixture_notes` sont des annotations propres aux fixtures. Elles décrivent le résultat attendu ou les hypothèses du scénario ; elles ne sont pas des champs normatifs d'une observation.
- Ces fixtures ne constituent ni un résolveur, ni une implémentation du contrat. Aucune suite de tests n'a été exécutée dans le cadre de leur préparation.

## Scénarios

1. `01_multisource_field_priority.json` — même événement vu par une source officielle et une source secondaire ; priorité officielle champ par champ et complément d'un champ non fourni.
2. `02_source_independence.json` — deux sources secondaires indépendantes concordantes, comparées à deux sites qui reprennent la même annonce.
3. `03_stable_fight_identity.json` — changement de position d'un combat sans changement de son identifiant externe.
4. `04_entity_relations.json` — remplacement d'adversaire et redirection d'identité combattant, sans mutation automatique des identités locales.
5. `05_collection_coverage.json` — collecte complète vide, collecte partielle et collecte échouée ; aucune absence ne vaut annulation ou suppression.

La prochaine étape, distincte, sera d'écrire les tests hors ligne qui valident la conformité de ces exemples au contrat et leurs invariants. Ne pas lancer de collecte réelle ni de workflow de production pour cette validation.

## Limites de couverture à ce stade

Ces cinq exemples valident un premier sous-ensemble des critères de la section 17.12. Ils ne suffisent pas à déclarer le contrat techniquement complet. Les cas suivants restent à ajouter avant d'envisager l'implémentation du résolveur :

- date officielle absente/inexploitable complétée par une date secondaire ;
- annulation explicite, rétablissement et disparition d'un combat dans une collecte partielle ;
- organisation multidisciplinaire, événement mixte, combat non-MMA et discipline inconnue ;
- origine de discipline UFCalendar explicite, héritée ou indéterminée ;
- dates avec précision et fuseaux différents, sans heure fabriquée ;
- absence d'identifiant externe et rapprochement local ambigu.

Les tests du module `tests/test_source_observation_contract.py` vérifient uniquement les invariants représentés par les cinq fixtures présentes. Ils ne valident pas encore les cas listés ci-dessus, le résolveur, ni une chaîne de publication.

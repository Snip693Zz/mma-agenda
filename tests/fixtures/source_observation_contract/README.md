# Fixtures synthétiques — contrat d'observation v1

Ces fichiers sont des exemples de données **entièrement fictives**, destinés à vérifier la représentation du contrat décrit dans `docs/ARCHITECTURE_COMMUNE.md`, section 17.

- Aucun événement, combat, combattant, identifiant, horodatage ou URL ne provient d'une source réelle.
- Les URL utilisent le domaine réservé `example.invalid`.
- Aucun secret, jeton, appel réseau ou accès Supabase n'est requis.
- Le champ `contract_version` reste `1.0-draft` : la structure logique est approuvée pour cette étape, mais son schéma formel et sa validation par un résolveur ne sont pas acquis.
- `source_relationships` est la métadonnée de lignée inter-sources définie par la section 17.5.1 du contrat. Dans la fixture 02, ses preuves sont explicitement synthétiques et ne démontrent aucune relation réelle entre fournisseurs.
- `expected_resolution` et `fixture_notes` restent des annotations propres aux fixtures ; elles décrivent le résultat attendu ou les hypothèses du scénario, pas des observations de production.
- Chaque entrée de `field_coverage` contient `state`, `basis`, `evidence` et `limitation`. Les onze fixtures utilisent `basis=synthetic_fixture`, `evidence=null` et une limite explicite : elles testent la structure sans prétendre fournir une preuve fournisseur réelle.
- Les tests vérifient la structure des enveloppes et les invariants représentés. Ils ne constituent ni un résolveur, ni une implémentation du contrat, ni une preuve de publication de données.

## Scénarios couverts

1. `01_multisource_field_priority.json` — même événement vu par une source officielle et une source secondaire ; priorité officielle champ par champ et complément d'un champ non fourni.
2. `02_source_independence.json` — deux sources secondaires indépendantes concordantes, comparées à deux sites qui reprennent la même annonce.
3. `03_stable_fight_identity.json` — changement de position d'un combat sans changement de son identifiant externe.
4. `04_entity_relations.json` — remplacement d'adversaire et redirection d'identité combattant, sans mutation automatique des identités locales.
5. `05_collection_coverage.json` — collecte complète vide, collecte partielle et collecte échouée ; aucune absence ne vaut annulation ou suppression.
6. `06_secondary_date_fallback.json` — date officielle non fournie, complétée par une date secondaire sans la qualifier d'officielle.
7. `07_fight_status_and_partial_disappearance.json` — annulation explicite, rétablissement explicite et disparition dans une collecte partielle, trois situations distinctes.
8. `08_multidiscipline_event_and_fight_qualification.json` — organisation multidisciplinaire, événement mixte, combat MMA, combat non-MMA et discipline inconnue.
9. `09_ufcalendar_discipline_origin.json` — origine UFCalendar explicite, héritée uniquement avec preuve directe, ou indéterminée.
10. `10_date_precision_and_timezone.json` — date seule et date avec heure/fuseau ; aucune heure fabriquée.
11. `11_missing_external_id_ambiguous_local_match.json` — identifiant externe absent et plusieurs candidats locaux ; aucun rapprochement automatique.

## Limites qui restent

- Les fixtures sont synthétiques : elles ne démontrent pas que les fournisseurs réels exposent tous ces champs ou relations.
- Le cas d'origine héritée UFCalendar suppose explicitement, pour les besoins du test, une preuve directe du fournisseur. Il ne prouve pas que l'API réelle fournit actuellement cet indicateur.
- Les tests ne valident pas un résolveur de bout en bout, la persistance Supabase, les collecteurs existants, les workflows de production ni la publication.
- La version reste `1.0-draft` jusqu'à une revue technique du contrat et une décision explicite avant implémentation.
- Les relations absentes du registre de lignée sont considérées `unknown`, jamais `independent` par défaut.

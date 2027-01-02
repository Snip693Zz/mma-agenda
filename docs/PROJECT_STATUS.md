## 101. Audit des préconditions de l’appelant connecté UFCalendar — 2 janvier 2027

### Périmètre et référence

- Audit en lecture seule du dépôt `Snip693Zz/mma-agenda` et du projet Supabase `wxrxjwfktdviiasixupk`.
- Référence GitHub examinée : `main` au commit `1a858d08839353a24e754da2ab0de9e6d53c99fa` (après fusion de la PR #251).
- Aucun fichier de code, workflow, secret, configuration ou schéma n’a été modifié dans cet audit.

### État Supabase observé

- Projet : `ACTIVE_HEALTHY`, PostgreSQL 17.11.
- Historique des migrations consulté : dernière version observée `20261230160000`.
- Versions absentes au contrôle : `20261230180000_restrict_identity_writes_to_rpc` et `20270102065000_create_ufcalendar_identity_qualification_context_rpc`.
- **Écart documentaire à résoudre :** un ancien passage de ce document rapporte que Supabase aurait enregistré le durcissement sous `20261231025543`, tandis que le contrôle actuel retourne `20261230160000` comme dernière version et ne retrouve pas `20261231025543`. Ne pas appliquer, renommer ou réordonner des migrations avant réconciliation explicite de l’historique réel et des fichiers du dépôt.
- Comptages lus dans les tables privées :
  - `source_collections` : 1 ; `source_observations` : 99 ;
  - `canonical_entities` : 0 ; `identity_link_decisions` : 0 ; `source_lineages` : 0 ;
  - `resolution_decisions` : 0 ; `resolution_decision_observations` : 0 ;
  - `registry_write_requests` : 0 ; `resolver_context_snapshots` : 0 ;
  - `event_projections` : 0 ; `fight_projections` : 0.
- RPC : `read_resolver_context_v1(jsonb)` est présente. Les RPC de snapshot, d’écriture d’identité et de résolution recensées par le contrôle sont présentes. La RPC `read_identity_qualification_context_v1(jsonb)` est absente.
- Les RPC présentes contrôlées utilisent `SECURITY INVOKER`, un `search_path` vide et un droit EXECUTE accordé à `service_role`, sans EXECUTE pour `anon` ou `authenticated`.
- Le rôle `mma_agenda_identity_writer`, le déclencheur de restriction des écritures directes et les politiques associées ne sont pas présents. `service_role` dispose encore des droits INSERT directs observés sur `private.canonical_entities`, `private.identity_link_decisions`, `private.source_lineages` et `private.registry_write_requests`. Il s’agit d’un écart avec le durcissement prévu par le dépôt ; ce constat ne démontre pas une exposition publique.

### Blocage fonctionnel de qualification

- L’appelant #250 est une prévisualisation hors ligne. Il reçoit des contextes déjà matérialisés et n’instancie pas le lecteur Supabase réel.
- Le lecteur Supabase réel peut créer un snapshot temporaire dans `private.resolver_context_snapshots`. Son premier appel connecté peut donc écrire en base ; il ne doit pas être présenté comme une simple lecture sans effet de bord.
- Le writer UFCalendar existant prépare et écrit uniquement des liens d’identité au statut candidat ; il transmet `source_lineages: []`.
- La migration de garde `20261230160000` refuse les lots contenant des lignées et refuse la promotion de liens en statut vérifié dans ce writer pilote.
- Le qualificateur attend pourtant des identités officielles vérifiées et des preuves de lignée/indépendance pour produire certains liens vérifiés. Aucun mécanisme applicatif distinct d’amorçage de ces preuves n’a été identifié dans le code examiné.
- En conséquence, déployer seulement la RPC de lecture de qualification ne suffirait pas à rendre le parcours connecté fonctionnel.

### Décision et suite recommandée

**Décision : ne pas raccorder ni exécuter maintenant l’appelant connecté.** Les préconditions de qualification, de disponibilité RPC et de sécurité ne sont pas réunies.

1. Concevoir hors ligne un mécanisme limité d’amorçage des identités officielles et des lignées, en commençant par les identités d’événements UFC.
2. Conserver le cloisonnement : l’autorité UFC officielle examinée dans le dépôt est limitée aux champs d’événement ; elle ne doit pas être étendue aux identités de combats ou de combattants sans preuves et contrat spécifiques.
3. Ajouter des tests PostgreSQL 17 et des tests applicatifs pour les droits, les refus, la provenance et la reprise idempotente.
4. Réconcilier l’historique réel des migrations avec les fichiers locaux avant de proposer un déploiement.
5. Réexaminer séparément le lecteur connecté et son effet de création de snapshot avant toute exécution.

### Effets de bord et autorisations

- Aucun snapshot n’a été créé ; aucune migration n’a été appliquée ; aucune donnée Supabase n’a été modifiée.
- Aucun secret n’a été consulté ou modifié.
- Aucune RPC d’écriture, collecte UFCalendar/UFC en direct, résolution persistée, projection ou publication n’a été exécutée.
- La présente section consigne uniquement les constats et recommandations. Toute modification de code, migration, lecture connectée créant un snapshot, écriture, collecte ou publication exige une autorisation distincte.

---

## 100. Appelant applicatif de prévisualisation UFCalendar hors ligne — PR #250 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#250](https://github.com/Snip693Zz/mma-agenda/pull/250), « feat(ufcalendar): ajouter l’appelant applicatif de prévisualisation hors ligne », est fermée et fusionnée par squash.
- Branche : `feat/ufcalendar-offline-preview-application-20270102`.
- Tête exacte contrôlée avant fusion : `a333363554fb2bf898b430793c3588681d1b2e68`.
- Commit de fusion et tête de `main` au contrôle : `416c2a6cf8b76c74e83c1989675c07d5377903df`.
- Trois fichiers modifiés : `collector/ufcalendar_offline_preview_application.py`, `collector/test_ufcalendar_offline_preview_application.py` et `.github/workflows/ufcalendar-registry-resolution-coordinator.yml`.
- Aucun document n'était inclus dans la PR ; la présente section complète le suivi documentaire après fusion.

### Fonctionnement et garde-fous

- `run_ufcalendar_offline_preview(...)` reçoit deux contextes déjà matérialisés en mémoire (résolution et qualification), ainsi que des corroborations explicites et des identifiants de requête.
- L'appelant réutilise `UFCalendarIdentityQualificationContextReader`, `UFCalendarRegistryResolutionCoordinator` et `qualify_identity_candidates`, avec des adaptateurs strictement en mémoire.
- Les deux contextes doivent viser le même UUID de collecte secondaire `ufcalendar_rest`. Les preuves candidates doivent référencer des observations réellement présentes dans le contexte de résolution et correspondre à leur clé d'identité.
- `ufc_com` ne peut corroborer que l'identité d'un événement UFC. Les identités de combats et de combattants sont hors de ce périmètre.
- L'orchestration exécute deux préparations de résolution : une première pour les candidats, puis une seconde après qualification. Seuls les liens qualifiés et vérifiés sont ajoutés au contexte de la seconde passe. Une correspondance vérifiée contradictoire provoque un arrêt fermé ; une correspondance identique n'est pas dupliquée.
- Le rapport expose des compteurs et des codes de motif, sans valeurs brutes de combattants ou d'événements. Les effets externes annoncés par le contrat sont nuls : zéro appel externe, zéro RPC Supabase, zéro lecture/écriture de base, zéro appel de writer, aucune collecte et aucune publication.

### Vérifications

- **CI de la tête exacte de PR :** les cinq contrôles/workflows associés à `a333363554fb2bf898b430793c3588681d1b2e68` ont réussi. Le workflow dédié a notamment exécuté les tests du nouvel appelant hors ligne, du coordinateur et du contrat de persistance UFCalendar.
- **Post-fusion :**
  - collecteur/Python [run 53325543138](https://github.com/Snip693Zz/mma-agenda/actions/runs/53325543138) : `success` ; job `refresh` : `skipped` ;
  - découverte MMA sans écriture [run 53325543203](https://github.com/Snip693Zz/mma-agenda/actions/runs/53325543203) : `success` ;
  - tests généraux [run 53325543857](https://github.com/Snip693Zz/mma-agenda/actions/runs/53325543857) : `success` ;
  - agenda/navigateur [run 53325543140](https://github.com/Snip693Zz/mma-agenda/actions/runs/53325543140) : `failure` à l'étape de syntaxe Actionlint. Les journaux identifient les références `actions/download-artifact@v6` dans `.github/workflows/ufcalendar-archived-registry-persistence.yml:38` et `actions/download-artifact@v4` dans `.github/workflows/ufcalendar-tests.yml:49`, signalées pour leur runtime Node 20 déprécié. Ces deux fichiers ne font pas partie des trois fichiers modifiés par #250 ; l'échec est donc localisé à des workflows préexistants et n'établit pas une régression de #250.
- **Aucun effet métier post-fusion :** le job `refresh` UFC a été ignoré. La découverte a explicitement réussi en mode sans écriture. Aucun de ces runs ne constitue une preuve de collecte réelle ou de publication.

### Limites et point de reprise

- L'appelant est une composition de prévisualisation hors ligne ; il ne récupère pas lui-même les contextes auprès de Supabase ou d'un fournisseur.
- La migration/RPC de lecture de qualification hébergée n'a pas été vérifiée sur Supabase pendant cette mission. Sa disponibilité et les droits effectifs restent à établir avant tout appel connecté.
- Aucune migration, RPC réelle, lecture/écriture Supabase, modification de secret/configuration, collecte fournisseur, résolution persistée, projection ou publication n'a été exécutée pendant la PR ou sa fusion.
- **Validé :** composition hors ligne qualification → seconde passe de résolution, garde-fous de correspondance et de confiance, tests de PR réussis, fusion confirmée.
- **Non validé :** appelant connecté, lecture de contexte depuis Supabase, écriture de liens/décisions, collecte UFCalendar réelle et publication automatique.
- **Prochaine étape proposée :** audit en lecture seule des préconditions de l'appelant connecté (RPC disponible, schémas de contexte, permissions minimales et traçabilité), puis définition d'une mission distincte avec critères d'arrêt. Ne pas appliquer de migration, invoquer une RPC réelle, écrire en base, collecter ou publier sans autorisation explicite.

---

## 99. Raccordement UFC.com au moteur commun hors ligne — PR #248 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#248](https://github.com/Snip693Zz/mma-agenda/pull/248), « feat(sources): raccorder UFC.com au moteur commun hors ligne », est fermée et fusionnée par squash.
- Branche : `feat/ufc-common-source-pipeline-20270102`.
- Tête exacte contrôlée avant fusion : `c4c54ae2f52b93e8217258818f513209e5bdff34`.
- Commit de fusion : `e64b91493e2df7b438f3b6f885df3acefe86deae`.
- La PR a été fusionnée après autorisation explicite du propriétaire.

### Fonctionnement ajouté

- `sources/registry.py` enregistre `ufc_com` comme source `official` pour l'organisation UFC, avec une autorisation limitée aux champs `event.title`, `event.date` et `event.venue`.
- `sources/ufcalendar/persistence.py::build_source_batch()` est généralisé en sérialiseur commun : il valide la source par le registre applicatif et contrôle les métadonnées de collection, les observations, les identifiants dupliqués, les entités et les valeurs.
- Le test UFC vérifie l'autorisation officielle limitée aux champs d'événement, l'éligibilité de la source pour les champs concernés, la conversion de la prévisualisation de l'adaptateur en lot commun, le contrat d'un faux writer RPC et le rejet d'une source ou d'un champ non autorisé.
- Les tests UFCalendar conservent les comportements historiques des collections vides sans observations ; l'éligibilité de la date inclut maintenant la source officielle UFC et la source secondaire UFCalendar.

### Contrôles

Les sept workflows de la tête exacte de PR ont terminé avec succès (7/7) : modules Python du collecteur, agenda/navigateur, contrat coordinateur/registre UFCalendar, simulation d'identités vérifiées, tests isolés PFL, régressions du sélecteur PFL et tests UFCalendar hors ligne.

Contrôles déclenchés après fusion sur le commit `e64b91493e2df7b438f3b6f885df3acefe86deae` :

- Collecteur/Python : [run 53318531924](https://github.com/Snip693Zz/mma-agenda/actions/runs/53318531924), terminé avec succès.
- Rafraîchissement UFC : [run 53318531733](https://github.com/Snip693Zz/mma-agenda/actions/runs/53318531733), terminé avec succès pour le job `tests` ; le job `refresh` a été ignoré (`skipped`). Aucune collecte ni écriture métier n'a donc été exécutée par ce workflow.
- Découverte MMA sans écriture : [run 53318531773](https://github.com/Snip693Zz/mma-agenda/actions/runs/53318531773), terminée avec succès ; le job `discovery` et toutes ses étapes visibles ont réussi.

### Limites et absence d'effets de bord

- L'intégration validée par #248 reste hors ligne : elle ne lance pas de collecte réseau et n'instancie aucun client Supabase réel.
- Aucun secret n'a été lu ou modifié ; aucune migration, RPC hébergée, lecture/écriture de données Supabase, activation de workflow de production ou publication n'a été exécutée.
- Le test du writer utilise un faux client et vérifie uniquement le contrat d'appel ; il ne constitue pas une preuve d'écriture sur Supabase.
- Cette PR ne raccorde pas encore l'ensemble du parcours à un appelant de production et ne valide ni collecte UFC réelle, ni persistance, ni résolution effective, ni projection, ni publication automatique.

### Conclusion et point de reprise

**Validé :** enregistrement de la source UFC dans le registre commun avec autorisation strictement limitée aux champs d'événement ; sérialisation source-neutre vers le lot commun ; contrats hors ligne et CI PR réussis ; fusion confirmée.

**Non validé :** exécution réelle du pipeline, collecte fournisseur, persistance Supabase, qualification d'identité, résolution persistée, projection et publication.

**Prochaine étape proposée :** terminer la vérification du contrôle de découverte sans écriture, puis auditer les contrats du véritable appelant de production et les préconditions Supabase en lecture seule. Toute migration, RPC, écriture, collecte réelle, activation de workflow ou publication exige une autorisation distincte.

---

## 98. Adaptateur officiel UFC hors ligne — PR #246 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#246](https://github.com/Snip693Zz/mma-agenda/pull/246), « feat(ufc): ajouter un adaptateur officiel hors ligne », est fermée et fusionnée par squash.
- Tête finale contrôlée avant fusion : `28141228a0ff316024881cb96c6cfc114be5418f`.
- Commit de fusion et tête de `main` vérifiés après fusion : `18935878799eb4169986943b45af83f62925dc49` (2 janvier 2027 à 15:17:25 UTC).
- Trois fichiers ajoutés : `sources/ufc/adapter.py`, `sources/ufc/__init__.py` et `collector/test_ufc_source_adapter.py`.
- La PR a été passée de brouillon à prête pour revue puis fusionnée par squash après revue finale et autorisation explicite du propriétaire.

### Fonctionnement ajouté

- Identifiant technique `ufc_com`, nature `official`, organisation UFC uniquement.
- Le registre étroit propre à l'adaptateur n'autorise que `event.title`, `event.date` et `event.venue`.
- `build_preview()` transforme un rapport `details_read_only` au statut `parsed`, sans anomalie, en collection et observations canoniques d'événement. Il contrôle notamment le contrat du rapport, l'URL de fiche UFC, les cartes officielles rattachées à cette fiche, l'empreinte SHA-256 au format attendu, le titre, la date et l'horodatage.
- Le lieu est facultatif. Aucune valeur n'est inventée en son absence.
- Les observations sont de type événement ; les lignes de combats contenues dans le rapport ne sont pas converties en observations de combat ou en identités.
- Les identifiants de collection sont déterministes pour le contenu/horodatage donné ; les identifiants d'observation sont liés à la collection, ce qui évite les collisions entre collectes distinctes.

### Cloisonnement de confiance

- Le registre UFC de l'adaptateur est construit séparément par `get_ufc_source_registry()`.
- `ufc_com` n'est volontairement pas ajouté à `sources/registry.py`, registre global utilisé par le lecteur de qualification des identités.
- Cette séparation évite qu'une autorité officielle limitée aux champs d'événement soit interprétée comme une autorité générale sur les identités de combats ou de combattants.
- Ce choix est intentionnel et doit être conservé jusqu'à ce que le contrat de confiance du lecteur global distingue correctement les entités et les champs.

### Vérifications

Les quatre workflows de la tête exacte de PR ont terminé `completed / success` :

- Modules Python du collecteur : [run 53265727796](https://github.com/Snip693Zz/mma-agenda/actions/runs/53265727796). Le job `tests` et les étapes de la suite Python, du registre commun et des tests hors ligne sont réussis.
- Tests PFL isolés sans secrets : [run 53265727778](https://github.com/Snip693Zz/mma-agenda/actions/runs/53265727778).
- Régressions du sélecteur PFL : [run 53265727787](https://github.com/Snip693Zz/mma-agenda/actions/runs/53265727787).
- Vérification de l'agenda : [run 53265727786](https://github.com/Snip693Zz/mma-agenda/actions/runs/53265727786).

Après fusion, trois workflows ont été déclenchés sur le commit `18935878799eb4169986943b45af83f62925dc49` :

- Collecteur/Python : [run 53316307062](https://github.com/Snip693Zz/mma-agenda/actions/runs/53316307062).
- Découverte MMA sans écriture : [run 53316307050](https://github.com/Snip693Zz/mma-agenda/actions/runs/53316307050).
- Rafraîchissement des cartes UFC : [run 53316306991](https://github.com/Snip693Zz/mma-agenda/actions/runs/53316306991).

Le workflow UFC [53316306991](https://github.com/Snip693Zz/mma-agenda/actions/runs/53316306991) est désormais terminé avec `success` : le job `tests` a réussi et le job `refresh` a été `skipped`, donc aucune collecte/écriture métier n'a été exécutée par ce workflow. Les workflows collecteur/Python [53316307062](https://github.com/Snip693Zz/mma-agenda/actions/runs/53316307062) et découverte sans écriture [53316307050](https://github.com/Snip693Zz/mma-agenda/actions/runs/53316307050) étaient encore en cours au dernier relevé ; leurs conclusions restent à vérifier.

### Limites et absence d'effets de bord

- L'adaptateur est hors ligne : aucun appel réseau, aucune collecte UFC en direct, aucune lecture/écriture Supabase, aucune migration, RPC ou publication.
- La sortie indique explicitement `offline_preview`, `database_writes=false` et `automatic_publication=false`.
- L'adaptateur n'est pas encore raccordé à la persistance commune ni à un workflow de production. La fusion ne constitue donc pas une collecte UFC automatisée ni une publication réelle.
- Le contrôle du SHA-256 porte sur le format de la valeur fournie et sa conservation dans la preuve ; l'adaptateur ne re-télécharge pas le contenu source pour recalculer l'empreinte.
- Aucune migration Supabase, invocation RPC, écriture de données, modification de secret/configuration, collecte fournisseur ou publication métier n'a été effectuée dans le cadre de la PR #246 ou de sa fusion.

### Conclusion et point de reprise

**Validé :** adaptateur officiel UFC isolé, limité aux champs d'événement, validé par son registre étroit et ses tests ; séparation du registre global d'identité préservée ; quatre contrôles CI de PR réussis ; fusion par squash confirmée.

**Non validé :** raccordement au moteur commun, collecte UFC réelle par cet adaptateur, persistance Supabase, résolution, projection, enrichissement des événements déjà publiés et publication automatique.

**Prochaine étape proposée :** attendre et vérifier les contrôles post-fusion, puis préparer hors ligne le raccordement de l'adaptateur UFC au moteur commun de collecte et de persistance. Conserver les champs autorisés et le cloisonnement du registre. Toute collecte réelle, écriture Supabase, migration, RPC ou publication doit rester soumise à une autorisation distincte.

---

## 97. Registre applicatif commun raccordé au rapport UFCalendar — PR #243 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#243](https://github.com/Snip693Zz/mma-agenda/pull/243), « feat(ufcalendar): utiliser le registre applicatif pour la résolution canonique », est fermée et fusionnée par squash dans `main`.
- Branche : `feat/ufcalendar-application-source-registry-20270102`.
- Tête finale corrigée avant fusion : `0ff0a1cdbd7898f15265267f21b29f9706053b7d`.
- Commit de fusion et tête de `main` vérifiés après fusion : `97a341047df0a299cfd6f840c83dc09566425499` (2 janvier 2027 à 07:09:11 UTC).
- Cinq fichiers modifiés : `sources/registry.py`, `sources/ufcalendar/persistence.py`, `sources/ufcalendar/report.py`, `sources/ufcalendar/tests/test_persistence_contract.py` et `sources/ufcalendar/tests/test_report_field_resolution.py`.

### Fonctionnement ajouté

- `sources/registry.py` expose `get_source_registry()`, qui construit le registre applicatif à partir des définitions et déclarations du connecteur UFCalendar réellement présent dans le code.
- UFCalendar est déclaré `secondary`, sur les périmètres UFC/PFL, avec les champs canoniques effectivement produits et sa déclaration technique. Aucune source officielle n'est ajoutée sans identifiant et contrat applicatif vérifiables.
- `sources/ufcalendar/persistence.py::resolver_policy()` dérive maintenant la politique du registre applicatif commun au lieu de maintenir une seconde politique de confiance indépendante.
- Le rapport UFCalendar valide la projection canonique avec le registre avant de la transmettre au résolveur. La résolution de champs porte sur les observations canoniques non relationnelles ; les observations brutes et les diagnostics de champs non convertibles restent conservés dans le rapport.
- Les relations d'identité restent séparées de la résolution des champs. Le rapport reste une simulation : aucune écriture Supabase et aucune publication automatique.

### Correction de validation des projections vides

- La revue a identifié que la validation du registre était conditionnée à la présence d'observations canoniques. Une projection vide pouvait donc conserver à tort l'état de validation positif par défaut, même si le périmètre de collecte ne déclarait aucune organisation.
- La validation s'exécute désormais dès lors que la projection/collection existe, même avec zéro observation canonique. Le rapport conserve le diagnostic d'une collection invalide ; les projections non vides invalides restent rejetées.
- Le test `test_empty_canonical_projection_still_validates_registry_scope` vérifie le rejet logique du périmètre vide, le code d'issue `COLLECTION_ORGANIZATION_SCOPE_INVALID`, le compteur d'observations à zéro et l'absence d'écriture ou de publication automatique.
- Le test du rapport nominal vérifie également que la validation du registre est positive pour une projection valide.

### Contrat des sources officielles

- L'inventaire du code n'a pas établi d'identifiants de sources officielles applicatifs fiables.
- `ufc_official` et `pfl_official` apparaissent dans des fixtures/tests, mais les tests confirment qu'ils ne sont pas enregistrés dans le registre applicatif.
- Ne pas promouvoir ces identifiants synthétiques en sources officielles. Le raccordement du lecteur de qualification #238 attendra les véritables contrats des connecteurs officiels.

### Contrôles CI de la tête corrigée exacte

Les cinq workflows déclenchés pour le commit `0ff0a1cdbd7898f15265267f21b29f9706053b7d` ont terminé `completed / success` :

- Contrat coordinateur/registre hors ligne : [run 53263794822](https://github.com/Snip693Zz/mma-agenda/actions/runs/53263794822).
- Simulation identités vérifiées et décisions hors ligne : [run 53263794769](https://github.com/Snip693Zz/mma-agenda/actions/runs/53263794769).
- Tests hors ligne du pilote UFCalendar : [run 53263794804](https://github.com/Snip693Zz/mma-agenda/actions/runs/53263794804).
- Agenda/navigateur : [run 53263794756](https://github.com/Snip693Zz/mma-agenda/actions/runs/53263794756).
- Modules Python du collecteur : [run 53263794860](https://github.com/Snip693Zz/mma-agenda/actions/runs/53263794860).

Le job `archived-report-preview` du workflow UFCalendar a été ignoré (`skipped`) conformément à ses conditions ; cela ne constitue pas un échec. Les cinq workflows principaux sont réussis. Ces contrôles valident le code et les scénarios isolés ; ils ne prouvent pas une qualification réelle, une lecture hébergée, une persistance, une projection ou une publication.

### Limites et absence d'effets de bord

- **Intégration incomplète :** le registre est raccordé au rapport UFCalendar et au résolveur canonique, mais le lecteur #238 n'est pas encore instancié ni appelé par un appelant de production. Il n'existe donc pas encore de parcours applicatif complet registre → RPC hébergée → lecteur → qualificateur.
- La migration `20270102065000_create_ufcalendar_identity_qualification_context_rpc.sql` est présente dans GitHub depuis #240, mais son application sur Supabase hébergé n'est pas confirmée. Ne pas supposer que la RPC est disponible à distance.
- Aucune migration, invocation RPC, écriture Supabase, modification de secret/configuration, collecte API UFCalendar, qualification réelle, décision persistée, projection ou publication n'a été effectuée pendant la correction et la fusion #243.
- La PR #243 est fusionnée ; commit de fusion : `97a341047df0a299cfd6f840c83dc09566425499`.

### Point de reprise

1. Établir les identifiants et contrats réels des connecteurs officiels à partir de leur code applicatif avant de construire une allowlist officielle.
2. Préparer l'intégration contrôlée du lecteur #238 au registre et à un appelant applicatif, en commençant par une conception et des tests hors ligne.
3. Auditer Supabase hébergé en lecture seule avant de proposer l'application de migration. Toute application de migration nécessite une autorisation distincte.
4. Garder séparées les autorisations de fusion GitHub, application de migration, lecture/écriture des données, collecte UFCalendar et publication.
5. Le critère final reste une publication automatique réelle UFCalendar, avec provenance et fiabilité par champ, vérifiée dans les données servies et le rendu public.

Dernière révision : 2 janvier 2027 (PR #243 fusionnée ; cinq workflows CI réussis sur sa tête corrigée ; aucune opération Supabase ni publication).

---

## 96. RPC de lecture du contexte de qualification des identités UFCalendar — PR #240 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#240](https://github.com/Snip693Zz/mma-agenda/pull/240), « feat(supabase): add read-only UFCalendar identity qualification context RPC », est fermée et fusionnée par squash.
- Tête finale contrôlée avant fusion : `c9f50eca475c7ebf58f8d9e29642155e562d6f31`.
- Commit de fusion et tête de `main` vérifiée après fusion : `6a7dd65838e10f7bf4b1a5143170798c4d6aeade`.
- La migration ajoutée est `supabase/migrations/20270102065000_create_ufcalendar_identity_qualification_context_rpc.sql`. La PR ajoute également le test PostgreSQL `tests/postgres/identity_qualification_context_rpc.sql` et adapte le contrôle du nombre de migrations.
- La fusion a été explicitement autorisée par le propriétaire. Elle n'autorise pas l'application de la migration sur Supabase hébergé.

### Contrat de la RPC

- La migration définit `public.read_identity_qualification_context_v1(jsonb)`, fonction de lecture `SECURITY INVOKER`, avec `search_path` vide et droit EXECUTE réservé à `service_role`.
- Le filtre accepte uniquement `collection_id` et une allowlist `official_source_ids` normalisée, non vide, sans doublons et excluant explicitement `ufcalendar_rest`.
- La fonction vérifie que la collecte ciblée provient de `ufcalendar_rest`, est de nature `secondary` et porte un périmètre UFC et/ou PFL. Elle renvoie les observations de cette collecte, les candidates d'identité UFCalendar liées à ces observations, les liens officiels vérifiés dans le périmètre, les entités canoniques pertinentes et les lignées de sources correspondantes.
- Les sections sont plafonnées à 5 000 lignes chacune. Le résultat signale toute troncature/incomplétude ; le lecteur Python rejette un contexte incomplet.
- La fonction ne crée pas de snapshot et ne réalise aucune écriture métier. Les tests PostgreSQL vérifient notamment le périmètre UFC d'une collecte, l'exclusion des liens/lignées PFL hors périmètre, les filtres invalides et l'absence de création de snapshot.

### Contrôles CI de la tête exacte de PR

Les quatre workflows déclenchés pour la tête finale `c9f50eca475c7ebf58f8d9e29642155e562d6f31` ont conclu `success` :

- Tests PFL isolés sans secrets : [run 53257414708](https://github.com/Snip693Zz/mma-agenda/actions/runs/53257414708).
- Régressions du sélecteur PFL : [run 53257414711](https://github.com/Snip693Zz/mma-agenda/actions/runs/53257414711).
- Agenda/navigateur : [run 53257414698](https://github.com/Snip693Zz/mma-agenda/actions/runs/53257414698).
- Modules Python du collecteur, incluant le rejeu PostgreSQL 17 et les tests SQL de la RPC : [run 53257414755](https://github.com/Snip693Zz/mma-agenda/actions/runs/53257414755).

### Contrôles post-fusion

- **[Fait vérifié — GitHub Actions]** Après la fusion, le contrôle du collecteur [run 53258016635](https://github.com/Snip693Zz/mma-agenda/actions/runs/53258016635) et la découverte MMA sans écriture [run 53258016584](https://github.com/Snip693Zz/mma-agenda/actions/runs/53258016584) ont conclu `success`.
- Le workflow de rafraîchissement UFC [run 53258016671](https://github.com/Snip693Zz/mma-agenda/actions/runs/53258016671) a conclu `success` pour ses tests ; son job `refresh` a été `skipped`.
- Le déploiement GitHub Pages [run 53258015590](https://github.com/Snip693Zz/mma-agenda/actions/runs/53258015590) a conclu `success`.
- La synchronisation du fichier de secours [run 53258104313](https://github.com/Snip693Zz/mma-agenda/actions/runs/53258104313) a conclu `success`. Son export a lu 19 événements, 89 combattants, 33 cartes actives et 173 combats actifs ; `changed=false`, donc aucun commit n'a été poussé sur `main`.
- **[Échec distinct à traiter]** Le workflow général agenda/navigateur post-fusion [run 53258016612](https://github.com/Snip693Zz/mma-agenda/actions/runs/53258016612) a échoué à l'étape actionlint. Le journal signale des actions `actions/download-artifact@v6` et `@v4` utilisant encore le runtime Node.js 20, ainsi que des avertissements ShellCheck. Cet échec de maintenance des workflows ne démontre pas un défaut de la RPC ; il reste à corriger séparément.

### État Supabase et limites de preuve

- **[Fait vérifié — GitHub]** La migration et son test sont versionnés dans `main`, et le rejeu PostgreSQL 17 isolé ainsi que le test SQL ont réussi dans la CI.
- **[Non vérifié sur l'hébergé après #240]** Aucun audit read-only du schéma hébergé n'a été réalisé dans cette mission. Le dernier audit antérieur indiquait que la RPC n'existait pas encore ; la migration #240 n'a pas été appliquée à Supabase hébergé pendant cette mission. Il faut donc vérifier l'état distant avant toute utilisation réelle.
- L'allowlist officielle est fournie par l'appelant. Le lecteur #238 sait la dériver d'une politique `SourceRegistry` de confiance, mais le raccordement de cette politique à un appelant de production n'est pas démontré. Une liste fournie par un appelant non fiable ne devient pas officielle par le seul fait que la RPC l'accepte.
- Les tests CI et le rejeu local ne prouvent ni un appel depuis l'application contre Supabase hébergé, ni une qualification réelle, ni une identité vérifiée, ni une décision persistée, ni une projection ou une publication.

### Point de reprise

1. Raccorder le véritable `SourceRegistry` de confiance au lecteur #238 et à un appelant contrôlé, sans allowlist officielle construite à partir de données non fiables.
2. Ajouter des tests ciblés sur la construction et la transmission de cette politique, notamment UFC/PFL, sources hors périmètre et source UFCalendar exclue de l'allowlist officielle.
3. Auditer Supabase hébergé en lecture seule avant de proposer l'application de `20270102065000`. Toute application de migration nécessite une autorisation distincte.
4. Garder séparées les autorisations de fusion GitHub, application de migration, lecture/écriture des données, collecte UFCalendar et publication.
5. Le critère final reste une publication automatique réelle UFCalendar, avec provenance et fiabilité par champ, vérifiée dans les données servies et le rendu public.

Aucune migration Supabase, écriture de données, modification de secret/configuration, collecte API UFCalendar, qualification réelle ou publication n'a été effectuée pendant la PR #240 ou cette mise à jour documentaire.

---

## 95. Lecteur du contexte de qualification des identités UFCalendar — PR #238 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#238](https://github.com/Snip693Zz/mma-agenda/pull/238), « feat(ufcalendar): préparer le lecteur du contexte de qualification des identités », est fermée et fusionnée par squash.
- Tête de PR contrôlée avant fusion : `de3d852bea002d5ecab8455b6af8e494f1a025ff`.
- Commit de fusion et tête de `main` vérifiée après fusion : `1794344e6d658e8ba2e0f067834c4bd387fc046e`.
- Deux fichiers ajoutés : `collector/ufcalendar_identity_qualification_context.py` et `collector/test_ufcalendar_identity_qualification_context.py`.
- La PR était initialement en brouillon. Après vérification de tous les contrôles, elle a été passée en « prête pour revue », puis fusionnée par squash avec l'autorisation explicite du propriétaire.

### Fonctionnement ajouté

- `UFCalendarIdentityQualificationContextReader` reçoit son client RPC par injection ; il ne crée pas de client Supabase, ne lit pas les variables d'environnement ou les secrets, ne crée pas de snapshot et n'effectue aucune écriture.
- Il dérive les sources officielles admissibles d'une politique `SourceRegistry` de confiance, en tenant compte des périmètres UFC/PFL et en ignorant les sources hors périmètre.
- Il prépare un appel au contrat RPC `read_identity_qualification_context_v1`, avec `collection_id` et liste autorisée de sources officielles.
- Il contrôle notamment la version et la complétude du contrat, l'absence de troncature, l'identité de la collecte UFCalendar, les observations liées à la collecte, les candidates, les liens officiels `verified`, les UUID canoniques, les types/périmètres et les lignées de sources.
- Le contexte retourné est structuré pour être transmis au qualificateur existant `qualify_identity_candidates()`. Les tests incluent un parcours synthétique de bout en bout lecteur simulé → qualification.
- Les tests utilisent un faux client RPC ; ils ne constituent pas une connexion au projet Supabase hébergé.

### Contrôles CI

Sur le head exact `de3d852bea002d5ecab8455b6af8e494f1a025ff`, les quatre workflows ont terminé avec succès :

- Collecteur : [run 53254987752](https://github.com/Snip693Zz/mma-agenda/actions/runs/53254987752).
- Tests PFL isolés : [run 53254987789](https://github.com/Snip693Zz/mma-agenda/actions/runs/53254987789).
- Régressions du sélecteur PFL : [run 53254987724](https://github.com/Snip693Zz/mma-agenda/actions/runs/53254987724).
- Agenda/navigateur : [run 53254987764](https://github.com/Snip693Zz/mma-agenda/actions/runs/53254987764).

Le collecteur a notamment réussi les tests Python, les tests du registre commun, les tests UFCalendar hors ligne, le rejeu des migrations sur PostgreSQL 17 isolé, les tests de concurrence RPC et l'intégration PostgREST locale.

### Limites et état Supabase

- **Limite majeure :** la RPC `public.read_identity_qualification_context_v1` était absente lors de la vérification read-only effectuée pendant la préparation de la PR #238 ; aucune migration de `main` ne la définissait alors. Ce point n'a pas été réaudité après la fusion documentaire/technique.
- En conséquence, le lecteur est intégré dans `main`, mais il ne peut pas encore charger le contexte depuis Supabase hébergé. La PR #238 ne crée ni la RPC, ni sa migration.
- Le dernier audit Supabase connu indiquait également que la migration `20261230180000_restrict_identity_writes_to_rpc.sql` n'était pas appliquée ; réauditer les préconditions avant toute opération qui en dépend.
- Aucun changement Supabase, aucune migration, aucune écriture, aucun secret/configuration, aucune collecte UFCalendar ni publication n'ont été effectués pendant la PR #238 ou sa fusion.
- Les succès CI valident les contrôles isolés sur le commit de la PR ; ils ne prouvent ni lecture réelle hébergée, ni qualification d'identité réelle, ni persistance, ni projection, ni publication.

### Point de reprise

1. Reprendre par un audit read-only du schéma et des contrats Supabase nécessaires à `read_identity_qualification_context_v1`, en vérifiant les objets réellement présents et les autorisations effectives.
2. Concevoir la RPC et sa migration comme une mission distincte, avec revue de sécurité, tests PostgreSQL isolés et critères de vérification ; aucune création ou application de migration n'est autorisée par la fusion de #238.
3. Après autorisation spécifique, tester le lecteur contre le projet hébergé en lecture seule et vérifier la qualité des données renvoyées avant de raccorder la qualification.
4. Garder distinctes les autorisations de fusion GitHub, migration Supabase, lecture/écriture des données, collecte UFCalendar et publication.
5. Le critère de fin reste une publication automatique réelle UFCalendar, avec provenance et fiabilité par champ, vérifiée dans les données servies et le rendu public.

Aucune opération Supabase, collecte API ou publication n'a été effectuée pendant cette mise à jour documentaire.

---

## 94. Qualification stricte des identités vérifiées UFCalendar — PR #236 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#236](https://github.com/Snip693Zz/mma-agenda/pull/236), « feat(ufcalendar): préparer la qualification stricte des identités vérifiées », est fermée et fusionnée par squash.
- Tête corrigée contrôlée avant fusion : `577d96d977a110309dc927de9383c80fcf932845`.
- Commit de fusion et tête de `main` vérifiée après fusion : `77cb0465bbeeaff7a7bbb2154dc122332403cbc4`.
- Deux fichiers intégrés : `sources/ufcalendar/identity_qualification.py` et `sources/ufcalendar/tests/test_identity_qualification.py`.

### Règles de qualification intégrées

- Le module prépare uniquement des décisions hors ligne pour des candidates UFCalendar existantes, dans les périmètres autorisés UFC/PFL et pour les types organisation, événement, carte et combat ; les combattants restent exclus.
- La corroboration doit documenter une comparaison directe de sources, être structurée et horodatée, et référencer une entité canonique déjà présente dans le registre.
- La source officielle doit déjà disposer d'un lien d'identité au statut `verified`, correspondant exactement à la source, au type d'entité, au périmètre et à l'identifiant externe attendus.
- La lignée entre UFCalendar et la source officielle doit être indépendante et porter précisément sur le champ d'identité de l'entité : `event.identity` pour un événement ou `fight.identity` pour un combat. Une lignée indépendante portant sur `event.title`, `event.date` ou un autre champ ne peut pas justifier une qualification d'identité.
- La qualification prépare un remplacement explicite de la candidate ; elle ne rapproche pas les entités sur les noms, l'ordre des combats ou les titres. La preuve conserve le champ de relation indépendant utilisé.

### Contrôles et limites

- Sur la tête corrigée exacte, les workflows UFCalendar hors ligne [run 53252819600](https://github.com/Snip693Zz/mma-agenda/actions/runs/53252819600), agenda/navigateur [run 53252819589](https://github.com/Snip693Zz/mma-agenda/actions/runs/53252819589) et collecteur [run 53252819588](https://github.com/Snip693Zz/mma-agenda/actions/runs/53252819588) ont conclu `success`.
- Le contrôle `archived-report-preview` a été `skipped`, comme prévu ; il ne s'agit pas d'un échec.
- **Limite de preuve :** ces contrôles CI valident le code et les tests associés, pas une qualification réelle dans Supabase. Le module ne lit pas la base, ne crée pas d'entité canonique, ne vérifie pas lui-même la véracité d'une attestation, ne construit pas de client, n'appelle aucune RPC et n'effectue aucune écriture.
- Aucune migration, écriture Supabase, collecte/API UFCalendar, modification de secret/configuration, projection, proposition ou publication n'a été effectuée pendant cette PR ou sa fusion.

### Point de reprise

1. Reprendre par une revue en lecture seule du contrat de lecture des identités vérifiées, des entités canoniques et des lignées réellement disponibles dans le registre.
2. Déterminer comment fournir ces éléments de registre au qualificateur sans lui faire confiance sur des attestations non vérifiées et sans créer d'écriture implicite.
3. Raccorder ensuite, dans des étapes distinctes et contrôlées, qualification, décisions de résolution, projections, propositions et publication ; ne pas activer d'écriture Supabase ni de workflow métier sans autorisation spécifique.
4. Le critère de fin reste une publication automatique réelle UFCalendar, avec provenance et fiabilité par champ, vérifiée dans les données servies et le rendu public.

Aucune opération Supabase, collecte API ou publication n'a été effectuée pendant cette mise à jour documentaire.

---

## 93. Qualification des identités vérifiées et writer explicite des décisions UFCalendar — PR #233 et #234 fusionnées — 2 janvier 2027

### PR #233 — qualification des identités vérifiées

- **[Fait vérifié — GitHub]** La PR [#233](https://github.com/Snip693Zz/mma-agenda/pull/233) a été fusionnée par squash dans `main`. Elle ajoute une simulation et des tests hors ligne pour qualifier les identités vérifiées et les décisions de résolution.
- Le contexte du résolveur n'accepte que des liens d'identité au statut `verified`, avec UUID canonique, source, type d'entité, identifiant externe, base de décision et preuve structurée admissible.
- La résolution s'appuie sur les identifiants externes exacts, leurs périmètres et les types d'entités. Les candidats, mauvais identifiants, mauvais périmètres, preuves non admissibles et UUID locaux injectés sont refusés.
- Les décisions de résolution exigent un UUID canonique vérifié. Les observations et leur fiabilité restent conservées.
- Les six checks CI associés à la tête finale de la PR ont conclu `success`. La couverture est synthétique et hors ligne : elle ne prouve aucune identité réelle vérifiée dans Supabase ni aucune décision métier persistée.
- Aucun changement Supabase, appel API UFCalendar, collecte, écriture ou publication n'a été effectué pendant cette PR ou sa fusion.

### PR #234 — writer explicite des décisions de résolution

- **[Fait vérifié — GitHub]** La PR [#234](https://github.com/Snip693Zz/mma-agenda/pull/234) est fermée et fusionnée par squash. Tête de PR : `91e43cc5b9cfa137dc06487dcdb5df7c273f094f`. Commit de fusion et tête de `main` vérifiée : `80084c51f31ea3375227655cb1893572c25ee6c0`, parent : `7a17ad57749bc80f188975a76ba937d8e2ecb3bf`.
- Quatre fichiers modifiés : `sources/ufcalendar/resolution_writer.py`, ses tests, le coordinateur `collector/ufcalendar_registry_resolution_coordinator.py` et ses tests.
- `build_resolution_rpc_batch(records, request_id)` construit l'enveloppe attendue par la RPC existante `record_resolution_batch_v1` et refuse notamment les lots vides.
- `SupabaseResolutionRegistryWriter` utilise un client Supabase/PostgREST injecté. Il ne crée pas de client automatiquement et ne lit aucune variable d'environnement ni aucun secret.
- Le coordinateur peut recevoir un writer facultatif. `prepare()` prépare éventuellement le lot de décisions mais ne l'écrit jamais. La méthode distincte `persist_resolution_decisions(plan)` exige un plan préparé par la même instance, un lot intact et non vide ; chaque plan ne peut être écrit qu'une seule fois.
- Les validations locales couvrent notamment UUID, clés, statuts, fiabilités, valeurs, horodatages RFC 3339, codes de raison, liens d'observations et cohérence de l'accusé de réception. Les contraintes métier en base restent imposées par PostgreSQL.
- Les six checks exécutés sur le head exact ont conclu `success`. Le check `archived-report-preview` a été `skipped` comme prévu ; il ne s'agit pas d'un échec.
- **Limite de preuve :** ces tests hors ligne et la fusion du code ne démontrent ni un appel réel à la RPC hébergée, ni une décision réellement persistée, ni une projection, ni une publication.

### État opérationnel et limites

- La tête de `main` a été vérifiée sur le commit de fusion #234. Les PR #233 et #234 sont fusionnées.
- La PR [#230](https://github.com/Snip693Zz/mma-agenda/pull/230) de simulation offline reste ouverte et en brouillon selon le dernier état connu ; la PR [#213](https://github.com/Snip693Zz/mma-agenda/pull/213) reste obsolète et ne doit pas être fusionnée indépendamment.
- Le dernier audit Supabase connu en lecture seule le 2 janvier indiquait que la migration `20261230180000_restrict_identity_writes_to_rpc.sql` n'était pas appliquée et que le rôle dédié d'écriture d'identité était absent. Cet état n'a pas été réaudité pendant cette mission documentaire.
- Le writer de décisions #234 cible la RPC existante `record_resolution_batch_v1`, mais aucun workflow de production ne l'appelle. Aucune écriture Supabase, migration, collecte UFCalendar, modification de secret/configuration ou publication n'a été effectuée pendant les PR #233/#234 ou cette mise à jour documentaire.

### Point de reprise

1. Revoir indépendamment le contrat de persistance des décisions et ses préconditions Supabase en lecture seule avant toute utilisation réelle du writer.
2. Construire et tester le chemin contrôlé entre contexte du registre, identités vérifiées, décisions de résolution et projections, sans activer d'écriture de production par défaut.
3. Garder distinctes les autorisations de fusion GitHub, migration Supabase, écriture des données, collecte UFCalendar et publication.
4. Le critère de fin reste une publication automatique réelle, avec provenance et fiabilité par champ, vérifiée dans les données servies et le rendu public.

Aucune écriture Supabase, migration, collecte API ou publication n'a été effectuée pendant cette mise à jour documentaire.

---

## 92. Coordinateur de résolution UFCalendar — PR #231 fusionnée — 2 janvier 2027

### Fusion GitHub

- **[Fait vérifié — GitHub]** La PR [#231](https://github.com/Snip693Zz/mma-agenda/pull/231), « feat(ufcalendar): raccorder le registre au résolveur sans activation production », est fermée et fusionnée par squash.
- Tête finale de la PR : `a9eeaaef362ad793b895c0fc9bf66a7384613085`.
- Commit de fusion et tête de `main` vérifiée : `617578873dfa0de24487dbe0f59ad4ff95b6a6d6`, parent : `12d3b6d93255c0c1442e8b0dd76c8c0411b53df4`. GitHub indique que la signature du commit est vérifiée.
- Trois fichiers ajoutés, 364 lignes : `collector/ufcalendar_registry_resolution_coordinator.py`, `collector/test_ufcalendar_registry_resolution_coordinator.py` et `.github/workflows/ufcalendar-registry-resolution-coordinator.yml`.

### Fonctionnement intégré

- Le coordinateur reçoit un lecteur et, facultativement, un writer d'identités par injection. Il ne crée pas de client Supabase et ne lit pas les variables d'environnement.
- `prepare()` lit le contexte du registre, prépare les entrées du résolveur, exécute la résolution locale, prépare les identités candidates et construit les décisions de résolution. Cette préparation ne déclenche pas de writer et retourne les indicateurs `write_performed=false` et `publication_performed=false`.
- Les liens d'identité produits restent au statut `candidate`. Les identités de combattants restent exclues. Les décisions sans `local_entity_id` vérifié sont écartées ; aucune décision de résolution n'est persistée par ce coordinateur.
- L'appel d'écriture d'identités est séparé et explicite : `persist_identity_candidates(plan)`, avec writer injecté. Le coordinateur vérifie que le plan a été préparé par la même instance, que le lot est inchangé depuis sa préparation, qu'il est non vide et que tous les liens sont `candidate`. Il refuse les lots modifiés et les envois répétés.
- Le workflow ajouté ne fait que des tests hors ligne sur pull request, avec permissions `contents: read`. Il n'utilise aucun secret, client Supabase, appel API UFCalendar, RPC ou publication.
- **Limite importante :** le lecteur Supabase réel peut créer un snapshot privé temporaire. Les tests ajoutés utilisent un lecteur simulé ; ils ne démontrent donc pas une lecture connectée au projet hébergé. Le coordinateur n'est branché à aucun workflow de production et aucun writer de résolution n'est raccordé.

### Contrôles CI de la tête finale

Les six contrôles associés au commit de PR `a9eeaaef362ad793b895c0fc9bf66a7384613085` ont tous terminé avec la conclusion `success` :

- Coordinateur UFCalendar hors ligne : [53243159985](https://github.com/Snip693Zz/mma-agenda/actions/runs/53243159985).
- Vérification des modules Python du collecteur : [53243159993](https://github.com/Snip693Zz/mma-agenda/actions/runs/53243159993).
- Vérification de l'agenda et navigateur : [53243160043](https://github.com/Snip693Zz/mma-agenda/actions/runs/53243160043).
- Découverte MMA sans écriture : [53243154890](https://github.com/Snip693Zz/mma-agenda/actions/runs/53243154890).
- Régressions du sélecteur PFL : [53243159979](https://github.com/Snip693Zz/mma-agenda/actions/runs/53243159979).
- Tests PFL isolés : [53243160036](https://github.com/Snip693Zz/mma-agenda/actions/runs/53243160036).

Ces succès valident les contrôles CI exécutés sur le commit de la PR. Ils ne prouvent ni l'utilisation du lecteur contre Supabase hébergé, ni une écriture d'identité réelle, ni la persistance des décisions, ni une publication publique. Une étape d'upload d'artifact du job navigateur a été ignorée ; les autres étapes du job ont réussi.

### Effets de bord et état restant

- Aucun changement Supabase, aucune migration, aucun appel RPC, aucune modification de secret/configuration, aucune collecte UFCalendar et aucune publication n'ont été effectués pendant cette mission et la fusion.
- Le dernier état Supabase connu par audit en lecture seule le 2 janvier indiquait que `20261230180000` était absente/non appliquée et que le rôle `mma_agenda_identity_writer` était absent. Cet état n'a pas été réaudité pendant la mission documentaire ; le revérifier avant toute opération qui en dépend.
- La PR [#230](https://github.com/Snip693Zz/mma-agenda/pull/230), simulation hors ligne, reste ouverte et en brouillon, non fusionnée (tête `42715f9de5e4aa9b3e9a7e4d398112f4c7d0b9cc`).
- La PR [#213](https://github.com/Snip693Zz/mma-agenda/pull/213) reste ouverte et en brouillon, dépassée par #214 ; ne pas la fusionner indépendamment.

### Point de reprise

1. Reprendre par une revue indépendante du chemin de persistance des décisions de résolution et de la construction des projections, sans les raccorder à une écriture de production.
2. Vérifier les préconditions Supabase en lecture seule avant de proposer une opération qui invoquerait le writer d'identités ; la migration `20261230180000` n'est pas considérée comme déployée.
3. Maintenir séparées les autorisations de fusion GitHub, de migration Supabase, d'écriture des données, de collecte UFCalendar et de publication.
4. Le critère de fin du chantier reste la publication automatique réelle, visible sur le site, avec provenance et fiabilité par champ. Le coordinateur #231 ne réalise pas cette publication.

Aucune écriture Supabase, migration, collecte API ou publication n'a été effectuée pendant cette mission documentaire.

---

## 91. Fusion des PR #227 et #228 et contrôle post-fusion — 2 janvier 2027

### Fusions GitHub

- **[Fait vérifié — GitHub]** La PR [#227](https://github.com/Snip693Zz/mma-agenda/pull/227), « docs: actualiser l'état après fusion de la PR #226 », est fermée et fusionnée par squash. Commit : `2d9f2fe7d122d04b518b7bf28872999a44a06218`. Elle met à jour `docs/AI_CONTEXT.md` et `docs/PROJECT_STATUS.md`.
- **[Fait vérifié — GitHub]** La PR [#228](https://github.com/Snip693Zz/mma-agenda/pull/228), « fix(ufcalendar): améliorer la priorité des cartes et les compteurs du rapport », est fermée et fusionnée par squash. Commit : `15a9cbf707b8d91c9659c451d05cbe1d3b733308`.
- Les changements #228 rendent globale la priorité des changements affectant les cartes, reconnaissent `opponent-swapped`, clarifient les compteurs propres au pilote UFCalendar et préservent les identifiants externes des combattants dans les métadonnées source. Ils ne créent aucun rattachement ni lien d'identité local.

### Contrôle post-fusion #746

- **[Fait vérifié — GitHub Actions]** Le run [53236742000](https://github.com/Snip693Zz/mma-agenda/actions/runs/53236742000), déclenché par le push post-fusion, est terminé avec la conclusion `success`.
- Le job `tests` est terminé avec succès. Toutes les étapes exécutables ont conclu `success`, y compris : tests Python sans secrets de production, compilation et tests du registre commun, tests UFCalendar hors ligne, tests PFL hors ligne, tests PostgreSQL sur bases jetables, rejeu complet des migrations sur PostgreSQL 17 isolé, comparaison de la RPC d'identité, concurrence des trois RPC, intégration PostgREST locale, contention des verrous et tests du publisher PFL contre la migration versionnée.
- Le nettoyage de la base jetable, l'arrêt du serveur PostgreSQL isolé et les étapes de post-nettoyage sont également réussis.
- **Limite de preuve :** il s'agit d'une validation CI sur des environnements temporaires. Elle ne démontre pas que la migration `20261230180000` est appliquée au projet Supabase hébergé, ni qu'une persistance UFCalendar, une résolution métier ou une publication publique ont été exécutées.

### État Supabase et UFCalendar

- Aucun changement Supabase, aucune migration, aucun secret/configuration, aucun appel API UFCalendar et aucune publication n'ont été effectués pendant les fusions #227/#228 ou le contrôle #746.
- Le dernier audit Supabase connu en lecture seule (2 janvier) reste `correct_only` : `20261230160000` enregistrée comme appliquée, `20261231025543` absente et `20261230180000` absente/non appliquée ; rôle `mma_agenda_identity_writer` et trigger de garde absents lors de ce contrôle.
- Le workflow UFCalendar dynamique reste manuel, sans planification, et la persistance est désactivée par défaut. La collecte réelle #1 est partielle (10 événements recensés, 2 cartes récupérées, 8 non récupérées, 25 combats détaillés) et n'a rien écrit dans Supabase.
- La PR #213 reste ouverte et en brouillon, mais est dépassée par la version de migration et les tests intégrés via #214 ; ne pas la fusionner indépendamment.

### Point de reprise

1. Reprendre le raccordement du moteur UFCalendar commun au-delà de la collecte et de la persistance des observations : identité, résolution champ par champ, projections, propositions et publication.
2. Après autorisation distincte, effectuer une nouvelle collecte sans persistance pour mesurer les compteurs ajoutés par #228.
3. Ne pas activer `persist=true`, planifier le workflow ni appliquer la migration `20261230180000` sans autorisation spécifique.
4. La publication automatique visible sur le site reste le critère de fin du chantier UFCalendar ; elle n'est pas démontrée à ce stade.

Aucune écriture Supabase, migration, modification de secret/configuration, collecte API ou publication n'a été effectuée pendant cette mission documentaire.

---

## 90. Première collecte UFCalendar dynamique réelle et correctifs du rapport — 2 janvier 2027

### Exécution réelle en lecture seule

- **[Fait vérifié — GitHub Actions]** Le workflow « UFCalendar - collecte dynamique et registre commun (manuel, persistance optionnelle) » a été lancé manuellement sur main, commit 553af61c776970c20d2b7d7d8a9eeb6928514b5f.
- Run [#1 / 53230964476](https://github.com/Snip693Zz/mma-agenda/actions/runs/53230964476), terminé avec la conclusion success. Le job collect a réussi ; le job persist est skipped.
- L’artefact [ufcalendar-dynamic-report](https://github.com/Snip693Zz/mma-agenda/actions/runs/53230964476/artifacts/18438136699) a été récupéré et son JSON inspecté. Il est daté du 2 janvier 2027 à 01:42 UTC. Le run a utilisé since=2026-12-26, un plafond de quatre appels et une réserve de quota de 20.
- Quatre appels API ont été effectués et ont répondu HTTP 200 : /v1/changes, /v1/events, puis les fiches événements 3554 et 3541. Le rapport indique 96 appels restants sur 100 après la collecte, avec une réserve configurée de 20.
- Les deux flux de liste (changes et events) sont complets sur une page chacun. La collecte globale reste **partial** : 10 événements ont été recensés, mais seules 2 fiches de carte sur 10 ont été récupérées ; 8 fiches sont restées not_requested en raison du budget d'appels.
- Les deux cartes récupérées contiennent 13 et 12 combats, soit **25 combats détaillés**. Le rapport contient 230 observations de champs (30 événement et 200 combat) et un lot de prévisualisation prêt, mais cela ne signifie pas que ces observations ont été écrites dans Supabase.
- Le résumé historique du rapport indique 3 new_candidates, 7 existing_groups, zéro conflit et zéro élément de revue. Ces candidats restent des propositions de rapport : aucune modification automatique n'a été appliquée.
- Les étapes de résolution présentes dans le rapport sont en mode simulation, sans effet de bord. Le résumé du résolveur de champs présente 230 champs traités/résolus, zéro conflit, zéro identité ambiguë, zéro candidat d'identité et 10 événements satisfaisant le contrôle titre + date dans cette prévisualisation. Aucun de ces résultats ne constitue une résolution persistée.
- La canonicalisation du rapport est prepared, avec 170 observations canoniques et 37 observations non converties : 11 event.sport (origine de la qualification non établie) et 26 fight.section (pas de correspondance canonique définie). Ces compteurs décrivent des étapes distinctes du rapport et ne doivent pas être additionnés comme s'ils formaient un total unique.
- Le compteur historique summary.bout_observations=0 ne signifie pas que la collecte n'a trouvé aucun combat : les 25 combats détaillés sont bien présents dans les deux cartes. Cette différence de sémantique est précisément l'un des points clarifiés par la PR #228.
- Le rapport porte mode=dry_run, database_writes=false et automatic_publication=false. Le job persist ayant été ignoré, **aucune écriture Supabase et aucune publication n'ont eu lieu**.

### Correctifs du rapport — PR #228

- **[Fait vérifié — GitHub]** La PR [#228](https://github.com/Snip693Zz/mma-agenda/pull/228), « fix(ufcalendar): améliorer la priorité des cartes et les compteurs du rapport », est toujours ouverte et en brouillon. Tête vérifiée après correctifs : `f5765e0952372a5f4f7039bc32d77b217c34e544`. Elle modifie cinq fichiers.
- La sélection des cartes traite désormais globalement les changements qui affectent une carte, sans privilégier artificiellement les événements déjà rapprochés ou les nouveaux candidats. Ordre : ajout de combat/changement d'adversaire en premier, combat rétabli ensuite, annulation ensuite ; à priorité égale, le changement le plus récent passe en premier. L'échantillonnage équilibré d'un événement existant puis d'un nouveau candidat est conservé après ces changements prioritaires.
- Les deux variantes `opponent-changed` et `opponent-swapped` sont reconnues comme des changements qui affectent la carte. Un test dédié vérifie que `opponent-swapped` est reconnu même lorsqu'il apparaît seul.
- La PR ajoute des compteurs UFCalendar explicites pour distinguer événements, cartes récupérées/non récupérées, combats détaillés, observations brutes/canoniques/non converties et identifiants externes de combattants conservés. Le compteur historique V2 `summary.bout_observations` conserve son sens propre.
- Elle conserve les identifiants externes des deux combattants dans les métadonnées source de l'observation `fight.opponents`, sans créer de `local_entity_id`, de lien d'identité ni de fusion locale. `event.sport` et `fight.section` restent non convertis tant que leur qualification/mapping n'est pas suffisamment établi.
- Les contrôles CI sur la tête exacte `f5765e0952372a5f4f7039bc32d77b217c34e544` ont réussi : 159 tests UFCalendar hors ligne ; 45 tests du registre commun ; 38 contrôles de migration ; 15 tests du contrat commun ; 8 tests navigateur ; tests PostgreSQL sur bases jetables, rejeu complet PostgreSQL 17, vérifications de concurrence et intégration PostgREST (3 tests). Les trois workflows CI ont conclu `success` : [agenda #1379 / 53235477531](https://github.com/Snip693Zz/mma-agenda/actions/runs/53235477531), [UFCalendar #163 / 53235477556](https://github.com/Snip693Zz/mma-agenda/actions/runs/53235477556) et [collecteur #745 / 53235477543](https://github.com/Snip693Zz/mma-agenda/actions/runs/53235477543). `archived-report-preview` a été ignoré comme prévu.
- Aucun appel API UFCalendar, aucune écriture Supabase, aucune migration, aucun changement de secret/configuration et aucune publication n'ont été effectués pendant les correctifs ou leur revue. Les tests PostgreSQL ont utilisé des bases jetables CI.
- **Important :** le run réel #1 précède la PR #228 et a utilisé le code de `main` au commit `553af61c`. Les nouveaux compteurs de la PR #228 ne sont donc pas présents dans son artefact.

### Documentation et contrôles

- La mise à jour est réalisée dans la branche docs/update-status-after-pr226-20270102, à l'intérieur de la PR [#227](https://github.com/Snip693Zz/mma-agenda/pull/227), et non directement sur main.
- Avant cette mise à jour, la PR #227 était toujours ouverte et en brouillon. Son run de vérification [53229492172](https://github.com/Snip693Zz/mma-agenda/actions/runs/53229492172) avait terminé avec succès, y compris les tests navigateur. Les contrôles devront être revérifiés sur le nouveau commit documentaire.
- La PR #227 reste non fusionnée. La PR #228 reste ouverte et en brouillon ; les corrections et contrôles sont terminés, mais aucune décision de fusion n'a été prise.
- **[Dernier audit Supabase connu — lecture seule, 2 janvier]** L'état reste correct_only : 20261230160000 enregistrée comme appliquée, 20261231025543 absente et 20261230180000 absente/non appliquée ; rôle mma_agenda_identity_writer et trigger de garde absents lors du dernier contrôle. La collecte #1 n'a pas modifié cet état.
- La PR #213 reste ouverte et en brouillon, mais son contenu est dépassé par #214 ; ne pas la fusionner indépendamment.

### Point de reprise

1. Contrôler les nouveaux checks de la PR #227 après la mise à jour documentaire.
2. La revue indépendante de la PR #228 a identifié puis corrigé `opponent-swapped` et la priorité globale entre événements existants et nouveaux. Les contrôles CI sont maintenant tous réussis ; la PR reste ouverte et en brouillon, en attente d'une décision distincte de fusion.
3. Après intégration des correctifs du rapport et nouvelle autorisation, répéter une collecte sans persistance pour disposer de compteurs explicites et comparer la couverture. Ne pas augmenter le budget d'appels ni activer persist=true sans décision distincte.
4. Le parcours UFCalendar reste incomplet : collecte partielle, persistance réelle non démontrée, rôle/migration de writer d'identité non déployé, résolution/projections/publication non raccordées en production. La cible prioritaire reste le parcours automatique complet jusqu'à la publication visible sur le site.

Aucune écriture Supabase, migration, modification de secret/configuration ou publication n'a été effectuée pendant cette mission documentaire.

---

## 89. Raccordement du flux dynamique UFCalendar au registre commun — PR #226 fusionnée — 2 janvier 2027

### Fusion et référence GitHub

- **[Fait vérifié — GitHub]** La PR [#226](https://github.com/Snip693Zz/mma-agenda/pull/226), « feat(ufcalendar): raccorder la collecte dynamique au registre commun », est fermée et fusionnée par squash.
- Commit de fusion et nouvelle tête de `main` vérifiée : `553af61c776970c20d2b7d7d8a9eeb6928514b5f` (parent : `f72c49d0513566619f6e5bbae55ba36e8a786319`).
- Tête finale de la PR avant fusion : `4415a1b7056039f69916916578d2cb21600d922e`. Le diff comprend six fichiers : le nouveau workflow dynamique, son adaptateur de persistance et ses tests, ainsi que le correctif et les tests de stabilité temporelle des propositions UFC.
- La description GitHub de la PR a été actualisée avant la fusion pour décrire le dernier commit, l'épinglage commun sur `github.sha`, les contrôles CI et les limites de validation.

### Fonctionnement désormais intégré

- Le workflow `.github/workflows/ufcalendar-dynamic-registry.yml` est déclenché **manuellement uniquement** (`workflow_dispatch`) ; aucun déclencheur planifié n'a été ajouté.
- Les jobs de collecte et de persistance utilisent le même commit déclencheur (`github.sha`). La persistance est désactivée par défaut (`persist=false`) et n'est proposée que pour une exécution lancée depuis `main` avec sélection explicite de l'option.
- La collecte est bornée à quatre appels API et conserve une réserve de quota de 20. Le rapport du job de collecte est transmis au job de persistance dans le même run ; aucun identifiant d'exécution historique figé n'est utilisé.
- L'adaptateur valide le rapport courant, le lot canonique, les métadonnées et identifiants source, le périmètre UFC/PFL, l'absence de rattachement local et le nombre d'observations (1 à 500). Une collecte partielle reste marquée partielle ; les rapports en échec, vides ou incohérents sont refusés.
- Si la persistance est explicitement activée, ce chemin écrit les observations et la collecte dans le registre privé via `record_source_batch_v1`, puis contrôle leur relecture. Il ne déclenche pas `record_identity_batch_v1`, la résolution d'identités, les projections, les propositions ni la publication.

### Contrôles et limites de preuve

- Sur le commit final de PR `4415a1b7056039f69916916578d2cb21600d922e`, les cinq contrôles `pull_request` ont réussi : tests UFCalendar hors ligne, tests PFL isolés, vérification générale de l'agenda, régressions collecteur/PFL et tests collecteur. Le job `archived-report-preview` a été ignoré (`skipped`) comme prévu.
- Le workflow de découverte MMA sans écriture déclenché par le push de la branche a également réussi. Il ne valide pas la persistance UFCalendar.
- Un contrôle distinct déclenché par le push de la branche a échoué à l'étape ShellCheck/Reviewdog : avertissements préexistants dans `collector-tests.yml` et `ufc-details-probe.yml`, puis limite d'annotations Reviewdog. Le contrôle correspondant de l'événement `pull_request` a réussi. Cette anomalie ne démontre pas un défaut de syntaxe du workflow UFCalendar ; elle reste distincte des cinq contrôles PR réussis.
- **Ces résultats sont des preuves CI hors ligne.** Ils ne démontrent ni une collecte UFCalendar réelle, ni une écriture Supabase, ni une résolution d'identité, ni une publication visible sur le site.

### État d'exécution et Supabase

- **[Fait vérifié — périmètre de cette mission]** Le workflow UFCalendar dynamique n'a pas été lancé ; aucun appel à l'API UFCalendar ni aucune consommation de quota n'ont été effectués pendant la préparation, la revue ou la fusion.
- Aucune écriture Supabase, migration, modification de secret ou de configuration n'a été effectuée. La fusion GitHub n'a pas activé la persistance.
- **[Dernier audit Supabase connu — lecture seule, 2 janvier]** L'état de l'historique reste `correct_only` : `20261230160000` est enregistrée comme appliquée, `20261231025543` est absente et `20261230180000` reste absente/non appliquée. Le rôle `mma_agenda_identity_writer` et le trigger de garde correspondant étaient absents lors de ce contrôle. Cet état n'a pas été modifié par la PR #226.
- La PR [#213](https://github.com/Snip693Zz/mma-agenda/pull/213) reste ouverte et en brouillon. Son contenu est dépassé par la migration et les tests plus complets intégrés via #214 ; ne pas la fusionner indépendamment. Aucun nettoyage de PR ou de branche n'a été effectué.

### Point de reprise et prochaines étapes

1. Effectuer, après autorisation distincte, une première exécution manuelle du workflow avec `persist=false` afin de vérifier une collecte réelle sans écriture Supabase et d'examiner le rapport, la couverture et le quota consommé.
2. Ne demander une exécution avec `persist=true` qu'après revue du rapport réel, vérification des préconditions Supabase et autorisation explicite distincte. Cette persistance ne couvrirait que les observations et collectes ; elle ne prouverait pas la résolution ni la publication.
3. Poursuivre ensuite le raccordement du lecteur, de la résolution d'identités et des champs, des propositions et de la publication, en respectant les étapes de `ROADMAP_SECONDARY_SOURCES_UFCALENDAR.md`.
4. Ne pas ajouter de cron, ne pas appliquer la migration `20261230180000` et ne pas activer de nouvelle voie d'écriture sans décision et autorisation séparées.

Aucune donnée métier Supabase n'a été modifiée pendant cette mission documentaire.

---
## 88. Fusion de la PR #214 et état de reprise — 1er janvier 2027

### État GitHub vérifié après fusion

- **[Fait vérifié — GitHub]** La PR [#214](https://github.com/Snip693Zz/mma-agenda/pull/214), « test(supabase): refuser tout accès EXECUTE non prévu à la RPC d'identités (complète #213) », est fermée et fusionnée.
- Commit de squash et tête de `main` vérifiée : `d861ed13bf13b1ad6a3b5ef9ea31be4047749618`.
- La tête de la branche #214 avant fusion était `b33e6820d5d84fc7405798bd7a9a58907adebf88`. Elle avait été resynchronisée avec `main` avant les contrôles finaux ; le diff direct ne contenait que les quatre fichiers prévus.
- Les contrôles CI sur cette tête exacte ont réussi :
  - [Vérifier l'agenda — run #1363 / 53210460921](https://github.com/Snip693Zz/mma-agenda/actions/runs/53210460921) : `success`.
  - [Vérifier les modules Python du collecteur — run #735 / 53210460904](https://github.com/Snip693Zz/mma-agenda/actions/runs/53210460904) : `success`.
- La revue indépendante du diff final n'a pas identifié de défaut bloquant dans les quatre fichiers examinés. Cette conclusion est limitée au code et aux tests revus ; elle ne constitue ni une validation de production ni une preuve de publication métier.
- La PR [#213](https://github.com/Snip693Zz/mma-agenda/pull/213) reste ouverte, en brouillon et non fusionnée. Sa tête vérifiée est `d6d3dc8c3278d53e42420d85e7dc21492b5117ff`. Son historique et son périmètre recoupent partiellement les travaux de #214 : ne pas la fusionner indépendamment sans réexaminer son diff actuel, sa base et les éventuels changements déjà intégrés par #214.

### Portée technique et limite de preuve PostgreSQL

- La migration candidate `20261230180000_restrict_identity_writes_to_rpc.sql` réserve l'écriture privilégiée à `public.record_identity_batch_v1(jsonb)`, en mode `SECURITY DEFINER`, détenue par le rôle dédié `mma_agenda_identity_writer`. La migration configure la fonction et ses ACL avant le transfert final de propriété, puis contrôle l'état final.
- Les contrôles couvrent notamment EXECUTE, PUBLIC, les rôles applicatifs, ADMIN OPTION sur `service_role`, les chaînes d'appartenance, `SET ROLE`, le rôle propriétaire dédié et les droits directs/RLS.
- Le test de privilèges effectue de véritables tentatives `GRANT` et `SET ROLE` avec des rôles sondes non-superutilisateurs ; les tentatives sont contenues dans des sous-transactions annulées.
- Le rejeu PostgreSQL 17 exécute le fichier complet de migration 1800 avec `current_user = postgres` sous un rôle non-superutilisateur disposant de `CREATEROLE`. Le cluster est amorcé par un compte superutilisateur distinct ; le script passe par `SET ROLE postgres` et vérifie que `current_user` n'est pas superutilisateur et diffère de `session_user`.
- **Limite de preuve à conserver :** la migration complète est exécutée avec les privilèges effectifs du rôle non-superutilisateur, mais la connexion de session reste authentifiée par le superutilisateur d'amorçage. Une connexion directement authentifiée comme `postgres` non-superutilisateur n'a pas été testée. Ce rejeu ne reproduit pas intégralement Supabase hébergé.

### Supabase hébergé — dernier état vérifié en lecture seule

- L'historique des migrations est dans l'état `correct_only` :
  - `20261230160000` : enregistrée comme appliquée ;
  - `20261231025543` : absente ;
  - `20261230180000` : absente et non appliquée.
- Le contrôle post-fusion a également confirmé que le rôle dédié `mma_agenda_identity_writer` est absent et que le trigger de garde `registry_write_requests_identity_writer_only` est absent.
- **Aucune migration de #214 n'a été appliquée sur Supabase hébergé.** La fusion GitHub n'a pas modifié la base ni les données métier. L'application éventuelle de la migration 1800 reste une opération distincte qui exige une autorisation explicite.
- Aucun élément de cette vérification ne prouve encore une persistance d'identité réelle en production ni une publication métier de bout en bout.

### Point de reprise et prochaines étapes

1. Ne pas appliquer la migration `20261230180000` sans autorisation distincte et sans préparation d'un plan d'exécution/retour vérifiable.
2. Réexaminer la PR #213 à partir de son diff actuel par rapport à `main`, en identifiant précisément les changements déjà apportés par #214. Ne pas fusionner #213 sur la seule base de son ancien statut.
3. Revenir ensuite à la priorité produit : terminer le moteur commun des sources secondaires de bout en bout, UFCalendar en premier, jusqu'à une publication automatique réellement visible. Ne pas détourner la suite vers un nouveau chantier PFL.
4. Avant toute opération d'écriture Supabase, commencer par un diagnostic en lecture seule et définir précisément le périmètre, les risques, les vérifications et les critères d'arrêt.

Aucune modification Supabase, donnée métier, configuration ou secret n'a été effectuée pendant cette mission documentaire.

---

## 87. Réparation vérifiée de l'historique des migrations Supabase — 31 décembre 2026

### Préparation et PR documentaires/techniques

- **[Fait vérifié — GitHub]** Les PR [#217](https://github.com/Snip693Zz/mma-agenda/pull/217), [#218](https://github.com/Snip693Zz/mma-agenda/pull/218), [#219](https://github.com/Snip693Zz/mma-agenda/pull/219), [#220](https://github.com/Snip693Zz/mma-agenda/pull/220) et [#221](https://github.com/Snip693Zz/mma-agenda/pull/221) sont fermées et fusionnées dans `main`.
- La PR #217 a ajouté le workflow manuel de réparation ciblée de l'historique ; commit de fusion : `a8b0d112c5d4cd31d77b3404854086a2151300a6`.
- La PR #218 a ajouté le diagnostic initial en lecture seule de `supabase migration list` ; commit : `d81dc674250055d57f19d140ee168c462906e0ee`.
- La PR #219 a amélioré l'extraction des erreurs de la CLI et leur restitution sans divulguer de secrets ; commit : `9014a5483daa159e0acee1c79d7a0fcf67d5b313`.
- La PR #220 a permis la connexion via le pooler de session IPv4, au moyen du secret GitHub `SUPABASE_DB_URL` ; commit : `bd6d83515a1e2d03ebfa84fb79f4a57ba4f1ad69`. Le secret a été configuré par le propriétaire ; sa valeur ne doit jamais être affichée ou copiée dans la documentation.
- La PR #221 a détaillé le diagnostic des trois versions ciblées et ajouté les classifications bloquantes ; commit : `6b72fd03b15ec4602216bc076c22a52fe2632c7b`.
- La tête de `main` vérifiée pour cette séquence et pour le run de réparation est `6b72fd03b15ec4602216bc076c22a52fe2632c7b`.

### Diagnostic préalable en lecture seule

- Le diagnostic de connexion et de liste des migrations [run 52916703265](https://github.com/Snip693Zz/mma-agenda/actions/runs/52916703265) a réussi. Il a validé la connexion avec `SUPABASE_DB_URL` et obtenu une liste distante de 46 migrations.
- Le diagnostic détaillé [run 52917508556](https://github.com/Snip693Zz/mma-agenda/actions/runs/52917508556) a réussi et a établi l'état initial `incorrect_only` :
  - `20261230160000` : fichier local présent, entrée distante absente ;
  - `20261231025543` : fichier local absent, entrée distante présente ;
  - `20261230180000` : fichier local présent, entrée distante absente.
- Ces diagnostics étaient en lecture seule ; ils n'ont pas modifié l'historique ni les données Supabase.

### Réparation exécutée et résultat vérifié

- **[Fait vérifié — GitHub Actions]** Le workflow manuel « Réparer l’historique des migrations Supabase », run [52917985382](https://github.com/Snip693Zz/mma-agenda/actions/runs/52917985382), a été lancé par le propriétaire sur `main`, commit `6b72fd03b15ec4602216bc076c22a52fe2632c7b`. Il est terminé avec la conclusion `success`.
- Le précontrôle a retrouvé l'état attendu `incorrect_only`. Le workflow a ensuite retiré de l'historique l'entrée erronée `20261231025543`, vérifié l'état intermédiaire `neither`, puis enregistré `20261230160000` comme appliquée.
- La classification finale est `correct_only`. L'état distant vérifié est :
  - `20261230160000` : enregistrée comme appliquée ;
  - `20261231025543` : absente de l'historique ;
  - `20261230180000` : toujours absente de l'historique et non appliquée.
- Cette intervention a corrigé les métadonnées de l'historique. Elle n'a pas réexécuté le SQL de `20261230160000`, déjà installé, et n'a pas appliqué le SQL de `20261230180000`. Aucun changement des données métier n'a été effectué par cette réparation.
- Ne pas utiliser `apply_migration`, `db push`, `migration up` ou une modification SQL directe de `supabase_migrations.schema_migrations` pour contourner ce processus.

### PR #214 indépendante et point de reprise

- Cette section résume l'état de la réparation de l'historique Supabase au moment de la mission précédente. Les informations plus récentes sur la PR #214 (branche réconciliée, quatre fichiers effectifs, tests PostgreSQL renforcés et checks) sont consignées en section 88.
- L'état distant de l'historique reste `correct_only` : `20261230160000` enregistrée, `20261231025543` absente et `20261230180000` non appliquée.
- **Point de reprise :** maintenir séparées la décision de fusion de #214 et celle d'application de sa migration sur Supabase.

---

## 86. Vérifié — PR #210 fusionnée et PR #211 réconciliée avec les protections d'écriture d'identité (31 décembre 2026)

### Références GitHub et état des PR

- **[Fait vérifié — GitHub]** La PR [#210](https://github.com/Snip693Zz/mma-agenda/pull/210), « fix(ufcalendar): durcir le RPC de persistance des identités candidates », est fermée et fusionnée par squash.
- Commit de fusion de #210 et tête de `main` vérifiée au contrôle : `e6964ec68cc8fdb6be5807ba9e0f368c1be99851`.
- La PR [#211](https://github.com/Snip693Zz/mma-agenda/pull/211), « fix(supabase): isoler les écritures du RPC d’identités », reste **ouverte, en brouillon et non fusionnée**.
- La branche de #211, `fix/registry-identity-writer-role-20261230`, a été réconciliée avec le commit de #210. Sa tête actuelle au contrôle est `5271366eb2745bd01eacb33dd857f0c01b8975ef`. La comparaison GitHub indique `ahead`, 38 commits en avance et 0 en retard sur `main` ; le commit de #210 est le point de base commun.
- La description de #211 a été actualisée pour retirer les droits temporaires sur `source_lineages`, documenter la réconciliation et distinguer les tests de branche d'une validation en production.

### Réconciliation technique de #211

- Les changements de #210 et les tests de #211 ont été réunis dans un commit de réconciliation à deux parents : le commit de #210 et l'ancienne tête de #211.
- La migration candidate `20261230180000_restrict_identity_writes_to_rpc.sql` ne donne plus de droits ni de politiques dédiés sur `source_lineages`, car le RPC pilote de #210 refuse les lignées non vides.
- Le modèle proposé retire à `service_role` l'INSERT direct sur `canonical_entities` et `identity_link_decisions`, et réserve l'exécution privilégiée de `record_identity_batch_v1(jsonb)` au rôle technique dédié `mma_agenda_identity_writer`.
- Les contrats et scripts de rejeu attendent désormais **45 migrations**. Les tests ajoutés contrôlent notamment le rôle dédié, le propriétaire et le mode de sécurité du RPC, les refus d'INSERT directs et les droits sur `source_lineages`.
- Ces éléments décrivent la branche candidate de #211. Tant que la PR n'est pas fusionnée et que sa migration n'est pas appliquée séparément avec autorisation, ils ne doivent pas être présentés comme des protections déployées sur Supabase hébergé.

### Vérifications GitHub sur la tête réconciliée

- Le workflow [Découverte MMA – test sans écriture, run 52861873162](https://github.com/Snip693Zz/mma-agenda/actions/runs/52861873162) a terminé avec `success`.
- Le workflow [Vérifier l'agenda, run 52861873204](https://github.com/Snip693Zz/mma-agenda/actions/runs/52861873204) a terminé avec `success`, y compris les contrôles de migration et les tests navigateur.
- Ces deux exécutions ont été déclenchées par un push sur la branche. Elles ne sont pas des checks déclenchés par l'événement `pull_request`. Elles ne prouvent ni l'application de la migration sur Supabase hébergé, ni une écriture réelle d'identité, ni une publication métier.

### Sécurité, limites et point de reprise

- Aucune migration de #211 n'a été appliquée sur Supabase hébergé.
- Aucun appel UFCalendar, aucune consommation de quota, aucune écriture de données de production, aucun raccordement à un workflow de production et aucune publication n'ont été effectués dans cette séquence.
- Ne pas fusionner #211 ni appliquer sa migration sans autorisation explicite distincte. La PR reste en brouillon.
- **Point de reprise :** poursuivre la revue indépendante de la PR #211 et de ses tests sur la tête `5271366`. Avant toute demande de fusion, vérifier les checks applicables, le diff final et les éventuels commentaires de revue. Toute application de migration sur Supabase reste une opération séparée, soumise à autorisation explicite.

---

## 84. Préparation hors ligne des candidats d'identité UFCalendar — PR #203 (30 décembre 2026)

### Fusion et référence de code

- **[Fait vérifié — GitHub]** La PR [#203](https://github.com/Snip693Zz/mma-agenda/pull/203), « feat(ufcalendar): préparer les identités candidates par identifiant source », a été fusionnée par squash le 30 décembre 2026.
- Commit de fusion et tête de `main` vérifiée après fusion : `20fb6cde6f46b62f62e6d0c48f464b90da64121b`. La PR est fermée avec `merged=true`.
- Tête finale de la PR avant fusion : `0db11bb7028a19c6102699b622ae88b459640f6c`.
- Le diff final contient exactement deux fichiers : `sources/ufcalendar/persistence.py` et `sources/ufcalendar/tests/test_persistence_contract.py`.

### Fonctionnement intégré

- Ajout de la fonction pure `build_identity_records()`, qui prépare des entités canoniques candidates et leurs liens de source à partir des identifiants stables UFCalendar.
- La clé préparée comprend le type d'entité, la source, la portée organisationnelle et l'identifiant externe. Les UUID canoniques sont déterministes ; les identifiants de décision dépendent du `request_id`.
- Les liens produits ont exclusivement le statut `candidate`, la base `provider_stable_identifier_candidate` et une preuve de type `source_record_observation`. Cette preuve n'est pas une validation d'identité locale.
- Le constructeur accepte uniquement la source `ufcalendar_rest`, de type `secondary`, et les portées UFC/PFL (sans distinction de casse). Les portées manquantes, inconnues, BKFC et RIZIN sont écartées avec un motif explicite.
- Les observations relationnelles, notamment les redirections de combattants, restent séparées de l'identité. Le constructeur ne se fie pas à `local_entity_id`, n'invente pas de correspondance locale, ne crée pas de lignée et ignore les clés déjà présentes dans les identités existantes.

### Vérifications avant fusion

- Les trois workflows de la tête finale de PR ont réussi : UFCalendar hors ligne [run 52658314765](https://github.com/Snip693Zz/mma-agenda/actions/runs/52658314765), agenda/navigateur [run 52658314648](https://github.com/Snip693Zz/mma-agenda/actions/runs/52658314648) et collecteur/PostgreSQL [run 52658314628](https://github.com/Snip693Zz/mma-agenda/actions/runs/52658314628).
- Le contrôle d'aperçu d'archive a été ignoré (skipped), et non déclaré en échec.
- La revue du diff a confirmé que cette étape prépare des candidats uniquement. Elle ne fournit pas encore l'enveloppe exacte d'appel RPC et n'intègre aucun appel à `record_identity_batch_v1`.

### Limites, risques et point de reprise

- **Aucune persistance Supabase :** aucun appel RPC, aucune écriture d'identité, décision, lignée ou projection n'a été effectué. Aucun appel API UFCalendar, aucune migration, aucun workflow métier manuel, aucune proposition ou publication n'a été déclenché par cette PR ou sa fusion.
- Le dernier audit Supabase indépendant connu recensait 1 collecte et 99 observations, sans identité canonique, lien d'identité, lignée, décision, projection ou snapshot. Cet état n'a pas été réaudité pendant la PR #203 ; il doit être revérifié en lecture seule avant une opération ultérieure.
- Deux durcissements locaux sont recommandés avant raccordement : validation stricte du format de `decided_at` (la fonction vérifie actuellement seulement une chaîne non vide) et rejet explicite des booléens dans `external_id` (car `bool` est un sous-type de `int` en Python).
- La portée des identifiants externes UFCalendar doit être clarifiée avant persistance, particulièrement pour les combattants : le constructeur inclut actuellement la portée organisationnelle dans la clé. Cette précaution évite une fusion inter-organisation non prouvée, mais peut créer des candidats distincts si l'identifiant fournisseur est global.
- **Prochaine étape proposée :** préparer une PR technique étroite pour traiter les deux validations locales, hors ligne uniquement, puis clarifier la portée des identifiants fournisseur avant tout raccordement de persistance. Ne pas raccorder la RPC, appeler UFCalendar, modifier Supabase, exécuter un workflow métier ou publier sans autorisation distincte.

---

## 82. Correction de la politique du résolveur UFCalendar — PR #201 (30 décembre 2026)

### Fusion et référence de code

- **[Fait vérifié]** La PR [#201](https://github.com/Snip693Zz/mma-agenda/pull/201), « fix(ufcalendar): align resolver policy with canonical registry fields », a été fusionnée par squash le 30 décembre 2026.
- Commit de fusion et tête actuelle de `main` au contrôle : `78d5561db5c4159fd16b6961432d94ae0d51ea77`. La PR est fermée avec `merged=true`.
- Le diff final de la PR contient exactement deux fichiers : `sources/ufcalendar/persistence.py` et `sources/ufcalendar/tests/test_persistence_contract.py` (+91/-1).
- La politique du résolveur accepte désormais les chemins canoniques réellement persistés `fight.discipline`, `fight.opponents` et `fight.rounds`, tout en conservant les chemins historiques nécessaires au rapport UFCalendar avant canonicalisation.
- La correction ne modifie ni migration SQL, ni workflow, secret, variable, configuration, publieur ou règle de publication.

### Vérifications avant fusion

- Sur la tête finale de PR `bef2a63995173b80deb44ce6fd63073749bb87f6`, les trois contrôles automatiques ont terminé avec succès : tests UFCalendar [run 52649406138](https://github.com/Snip693Zz/mma-agenda/actions/runs/52649406138), vérification agenda/navigateur [run 52649406169](https://github.com/Snip693Zz/mma-agenda/actions/runs/52649406169) et modules du collecteur [run 52649406142](https://github.com/Snip693Zz/mma-agenda/actions/runs/52649406142). Les tests UFCalendar ont exécuté 115 tests.
- **Validation sur données réelles persistées, en CI isolée :** un export en lecture seule des 99 observations du lot `d3587564-4bb5-4c00-a2b5-537c39b0d7dd` a été utilisé temporairement comme fixture. Le véritable résolveur a traité 99 observations (98 champs et une relation), résolu les 98 champs, reconnu les 10 événements selon le contrôle interne titre/date et conservé les 13 qualifications de discipline avec origine indéterminée. Aucun candidat de lien d’identité, aucun `local_entity_id` et aucun effet de bord n’ont été produits. Cette exécution a été validée par les tests UFCalendar [run 52648716122](https://github.com/Snip693Zz/mma-agenda/actions/runs/52648716122).
- La fixture et le test spécifiques à ces données réelles ont été retirés de la branche avant fusion, avec l’accord du propriétaire. Ils ne font donc pas partie du diff final ni de l’arbre actuel de `main`. Leur contenu demeure accessible dans l’historique Git de la branche fusionnée ; aucune réécriture d’historique n’a été faite.

### Contrôles post-fusion et limites

- **[Succès post-fusion]** Le workflow collecteur/Python [run 52651560266](https://github.com/Snip693Zz/mma-agenda/actions/runs/52651560266) a terminé avec la conclusion GitHub `success` sur le commit de fusion. Le déploiement Pages [run 52651557775](https://github.com/Snip693Zz/mma-agenda/actions/runs/52651557775) a également terminé avec succès.
- Aucun workflow UFCalendar de test n’a été déclenché sur le push de fusion : son déclencheur de test est limité aux PR et aux lancements manuels. Les tests UFCalendar réussis cités plus haut sont ceux de la tête finale de PR.
- Aucun appel API UFCalendar, aucune migration, aucune écriture Supabase, aucun lien d’identité, aucune décision de résolution, projection, proposition ou publication n’a été exécuté par la fusion ou ses contrôles post-fusion.
- Le test sur les 99 observations prouve que le résolveur hors ligne sait traiter ce lot avec la correction. Il ne prouve pas encore une résolution persistée, un rapprochement d’identité local, l’enrichissement des événements déjà publiés ni une publication secondaire en production.

### Point de reprise

- La correction des chemins canoniques est intégrée dans `main`.
- Le registre Supabase conserve l’état décrit en section 81 : 99 observations, sans identités canoniques, décisions, lignées ou projections. La validation du résolveur reste une validation hors ligne sur export de données réelles.
- Continuer le chantier UFCalendar de bout en bout avec une étape distincte et explicitement autorisée pour chaque nouvelle opération pouvant écrire : identité, décision, projection, proposition et publication. Ne pas commencer l’intégration d’une autre source secondaire avant la validation complète d’UFCalendar.
- La politique UFC `card_update_v1` reste désactivée ; ne pas la réactiver sans autorisation explicite.

---

## 81. Déploiement en production des sept migrations du registre commun et des protections UFC/PFL — 29 décembre 2026

### Autorisation et périmètre

- Le propriétaire a explicitement autorisé l'application des sept migrations sur le projet Supabase de production malgré l'absence de sauvegarde préalable (plan Free).
- Projet contrôlé : `mma-agenda`, identifiant `wxrxjwfktdviiasixupk`, PostgreSQL 17.11.
- Opération limitée aux sept migrations listées ci-dessous et aux contrôles de lecture après application. Aucun workflow métier, collecteur, appel UFCalendar, publisher, publication ou backfill d'identité canonique n'a été lancé.
- La politique UFC `card_update_v1` avait été désactivée séparément avec l'autorisation du propriétaire avant le déploiement ; elle est restée désactivée pendant et après l'opération.

### Migrations appliquées

Les sept migrations ont été appliquées dans l'ordre chronologique à partir de leur contenu lu sur `main`, puis l'historique Supabase a été aligné sur leurs versions exactes :

1. `20261228120100_create_source_observation_registry.sql`
2. `20261228120200_create_canonical_identity_lineage.sql`
3. `20261228120300_create_resolution_decision_history.sql`
4. `20261228120400_create_registry_persistence_rpcs.sql`
5. `20261228120500_create_resolver_context_snapshots.sql`
6. `20261228234912_add_permanent_fight_id.sql`
7. `20261229120000_preserve_fight_identity_in_publishers.sql`

- Historique contrôlé après opération : 43 migrations enregistrées ; les sept versions attendues sont présentes avec les horodatages exacts du dépôt. Les versions temporaires générées par l'outil d'application ont été réalignées sur les versions versionnées correspondantes.
- La migration `20261228234912` a ajouté `public.fights.fight_id`, UUID avec défaut `gen_random_uuid()`, non nul, unique et protégé contre la modification par un déclencheur. La clé primaire historique `(event_id, card_position, position)` reste inchangée.
- Les cinq premières migrations ont créé le registre commun, les identités canoniques, l'historique des décisions, les RPC de persistance et les snapshots du résolveur.
- La migration `20261229120000` a installé les protections SQL des publieurs UFC/PFL, notamment le refus des chemins de mise à jour de combats qui ne peuvent pas prouver une identité source stable.

### Contrôles de production après application

- Volumes lus après opération : 19 événements, 36 cartes, 188 combats et 419 propositions.
- Les 188 combats ont un `fight_id` non nul et distinct (unicité vérifiée). La clé primaire historique est conservée.
- Les tables `private.event_projections` et `private.fight_projections` existent et contiennent zéro ligne chacune, comme attendu à ce stade. Aucun mapping n'a été déduit ou créé.
- Onze tables du schéma `private` ont RLS activée. Les rôles `anon` et `authenticated` n'ont pas de privilège d'accès direct aux tables privées contrôlées. Les privilèges de tables contrôlés pour `service_role` correspondent au modèle prévu : lecture/insertion, sans mise à jour ; suppression uniquement pour les snapshots temporaires.
- Les RPC du registre contrôlées sont exécutables par `service_role` uniquement ; aucun droit d'exécution n'a été constaté pour `anon` ou `authenticated`.
- Les marqueurs de protection sont présents dans les définitions de `publish_ufc_card_update_v1(uuid)`, `publish_pfl_position_reconciliation_v1(uuid,text,boolean)` et `publish_pfl_card_refresh_v1(uuid)`.
- La politique UFC `card_update_v1` est toujours désactivée ; les autres politiques UFC sont restées activées. Les politiques PFL n'ont pas été modifiées.
- Les requêtes de contrôle n'ont révélé aucune diminution des volumes d'événements, cartes ou combats. Aucun DML métier n'a été exécuté volontairement.

### Avertissements, limites et point de reprise

- **Aucune sauvegarde préalable** : le plan Free ne fournit pas de sauvegarde automatique/PITR. Le propriétaire a accepté explicitement ce risque. Aucun mécanisme de restauration n'a été testé.
- Supabase signale un avertissement préexistant sur `public.pfl_reconciliation_reports_v1()`, fonction `SECURITY DEFINER` exécutable par `anon` et `authenticated`. Ce point n'a pas été modifié pendant cette opération ; il doit être revu séparément.
- Les projections canoniques sont vides : aucune identité d'événement ou de combat n'est encore reliée aux lignes publiques. Le déploiement du schéma ne valide pas à lui seul la résolution ni la publication secondaire.
- Aucun test d'écriture sur les RPC hébergées, aucune collecte UFCalendar réelle et aucune publication n'ont été effectués. Les tests CI sur PostgreSQL jetable ne doivent pas être confondus avec une validation fonctionnelle de bout en bout en production.
- **Action encore interdite sans autorisation distincte :** réactiver `card_update_v1`. La laisser désactivée jusqu'à une revue dédiée des gardes UFC après migration.
- Prochaine étape recommandée : audit en lecture seule du contrat de persistance UFCalendar hébergé, puis test contrôlé de bout en bout seulement après définition du périmètre, du coût en quota, des données touchées et obtention des autorisations nécessaires.

---

## 80. Fusion de l'identité permanente des combats — PR #193 (29 décembre 2026)

### Fusion et référence de code

- **[Fait vérifié]** La PR [#193](https://github.com/Snip693Zz/mma-agenda/pull/193), « PR1 — Ajouter un identifiant permanent aux combats », a été fusionnée par squash le 29 décembre 2026.
- Commit de fusion : `bd48229eb53ae95bbca0bd12e6eedcca48af8b2f`. Après fusion, la branche `main` a été relue et pointe sur ce commit.
- La PR est fermée et fusionnée. Sa branche de travail était `feat/ufcalendar-permanent-fight-id-20261229`, avec la tête finale `1fa8ef06e012c40ca51d4b308f3313d0dc66784d`.
- La PR a été passée de brouillon à prête pour revue immédiatement avant sa fusion, après contrôle de son état et des vérifications disponibles.

### Changements intégrés

- Ajout de `public.fights.fight_id`, identifiant UUID permanent, non nul, unique et immuable, généré pour les combats existants et les nouvelles lignes.
- Conservation de la clé primaire historique `(event_id, card_position, position)` pour compatibilité.
- Création des tables privées append-only `private.event_projections` et `private.fight_projections`. La projection d'un combat référence `public.fights.fight_id`, jamais sa position de carte.
- Les projections exigent une identité canonique du bon type et un lien de source au statut `verified`. Les clés étrangères `ON DELETE RESTRICT` protègent les lignes publiques projetées contre une suppression qui ferait perdre leur correspondance.
- Ajout de contrats PostgreSQL couvrant notamment le backfill des combats existants, l'unicité, le réordonnancement, l'immuabilité, les types d'entité, les identités vérifiées, les suppressions et les permissions.
- Ajustement du script de rejeu des migrations et du contrôle CI associé.

### Vérifications et limites

- **[Succès avant fusion]** Les contrôles GitHub Actions de la tête finale de PR ont réussi : vérification générale/navigateur [run 52412294748](https://github.com/Snip693Zz/mma-agenda/actions/runs/52412294748) et collecteur/Python [run 52412294765](https://github.com/Snip693Zz/mma-agenda/actions/runs/52412294765). Le workflow collecteur comprend le rejeu des migrations et les contrats PostgreSQL sur PostgreSQL 17 jetable.
- Ces résultats valident les tests CI sur une base PostgreSQL jetable ; ils ne constituent pas une validation de la migration sur Supabase hébergé.
- **[Non effectué]** Aucune migration n'a été appliquée à Supabase hébergé. Aucune donnée de production, identité, projection ou publication n'a été écrite. Aucun appel UFCalendar ni lancement manuel de workflow métier n'a été effectué.
- La migration est désormais versionnée dans `main`, mais l'état du schéma de production n'a pas été modifié par cette fusion.

### Risque de compatibilité et point de reprise

- Les publieurs officiels UFC et PFL comportent des chemins qui suppriment puis recréent des lignes de combat. Une fois qu'une ligne est projetée, la contrainte `ON DELETE RESTRICT` empêchera sa suppression. Il faut donc adapter ces actualisations avant de créer des projections réelles.
- **Étape suivante recommandée : PR2**, limitée à la préservation des `fight_id` par les publieurs officiels, à la séparation des périmètres officiels/secondaires et aux tests de régression correspondants.
- La PR2 devra démontrer qu'une actualisation ou un réordonnancement conserve l'identité d'un combat, que les ajouts/retraits sont traités sans perte de projection et que les données officielles peuvent remplacer les valeurs secondaires sans réutiliser le publieur officiel pour des propositions secondaires.
- La PR #193 ne raccorde pas UFCalendar, ne route aucune proposition et n'active aucune publication secondaire. La migration Supabase hébergée et toute activation de voie d'écriture restent des décisions séparées soumises à autorisation explicite.
- La présente synchronisation documentaire est préparée séparément ; elle ne vaut pas autorisation de fusionner la PR documentaire ni d'appliquer la migration en production.

---

## 79. Contrôle post-fusion et synchronisation documentaire de la PR #187 (28 décembre 2026)

### Fusion et référence de code

- **[Fait vérifié]** La PR [#187](https://github.com/Snip693Zz/mma-agenda/pull/187), « feat: stabiliser le contrat commun des sources », a été fusionnée par squash le 28 décembre 2026.
- Le commit de fusion est `b8c448e1cbb164867920cd28d1e92d2ff712e3a2`. La branche `main` a été relue et pointe sur ce commit.
- La PR est fermée et fusionnée. La section 78 conserve les constats et contrôles historiques réalisés avant fusion ; ses anciennes formulations de statut ne décrivent plus l'état courant.

### Contrôles CI avant et après fusion

- **[Succès avant fusion]** Sur la dernière tête documentaire de la PR, les trois workflows ont réussi : UFCalendar hors ligne [run 52372320081](https://github.com/Snip693Zz/mma-agenda/actions/runs/52372320081), général/navigateur [run 52372320051](https://github.com/Snip693Zz/mma-agenda/actions/runs/52372320051) et collecteur/Python [run 52372320100](https://github.com/Snip693Zz/mma-agenda/actions/runs/52372320100).
- **[Succès post-fusion]** Le workflow collecteur/Python [run 52379888008](https://github.com/Snip693Zz/mma-agenda/actions/runs/52379888008), déclenché sur le commit de fusion, a terminé avec la conclusion GitHub `success`. Le job `tests` et toutes ses étapes ont réussi : tests Python sans secrets de production, compilation, registre commun, UFCalendar hors ligne, extraction PFL, PostgreSQL jetable, rejeu des migrations sur PostgreSQL 17, concurrence, PostgREST local et tests du publisher PFL.
- L'artefact de rapport de tests associé recense **1 116 tests réussis, 3 ignorés et 1 293 sous-tests réussis**, sans échec ni erreur dans ce rapport.
- **[Non observé au contrôle]** Aucun autre workflow post-fusion associé au commit n'a été retrouvé : pas de daily-refresh, de vérification générale/navigateur ni de déploiement GitHub Pages. Il ne faut donc pas présenter ces contrôles comme exécutés après fusion. Les trois workflows CI de la tête de PR restent des contrôles pré-fusion.

### Périmètre et limites de l'étape

- Le contrôle post-fusion était en lecture seule ; aucun workflow métier n'a été lancé manuellement.
- Aucune migration n'a été appliquée à Supabase hébergé ; aucune donnée, identité, décision ou publication n'a été écrite.
- Aucun appel réel à UFCalendar ou à un autre fournisseur et aucune consommation de quota n'ont eu lieu.
- Le résultat confirme la présence de la PR #187 sur `main` et la réussite du workflow post-fusion observé. Il ne constitue pas un audit du schéma Supabase hébergé ni une validation de collecte ou de publication en production.

### Point de reprise

- La stabilisation du contrat commun et la projection pure UFCalendar sont intégrées dans `main`.
- La projection reste hors du rapport opérationnel ; aucun raccordement de connecteur réel, aucune persistance métier et aucune publication secondaire ne sont ajoutés par la PR #187.
- La synchronisation documentaire corrective est préparée séparément dans une PR documentaire ; sa fusion devra faire l'objet d'une décision distincte du propriétaire.

## 78. Stabilisation du contrat commun des sources — PR #187 (état avant fusion, 28 décembre 2026)

### Référence et état de la PR

- **[État historique avant fusion]** Au moment de la rédaction de cette section, la PR #187 était ouverte sur `feat/common-source-contract-stabilization-20261228`, avec `main` au commit `7709c98769f13da5427b25cd370b4ef2b4185dd4`.
- **[Tête code/tests finale avant synchronisation documentaire]** `58de9b8e0830d11b15375a57a2f4740afb6d752e` après la correction finale de validation des URL de référence. Les quatre documents de suivi étaient synchronisés sur la branche de PR.
- **[Mise à jour de statut]** La PR #187 a depuis été fusionnée ; voir la section 79 ci-dessus. Les lignes ci-dessous décrivent les vérifications et limites établies avant cette fusion.

### Corrections apportées après les deux revues indépendantes et la revue finale

1. **Déclarations techniques partielles :** une déclaration `SourceDeclaration` est facultative source par source. Une source qui en possède une doit fournir exactement la `connector_version` déclarée. Une source disposant d'une `SourceDefinition` valide mais sans déclaration technique reste admissible sans cette version. `SourceDefinition` demeure seule responsable de la confiance et des autorisations.
2. **Regroupement des adversaires UFCalendar :** les observations destinées à former `fight.opponents` sont regroupées par collection, source, type d'entité et identifiant externe du combat. Les métadonnées communes et la cohérence des preuves sont contrôlées avant toute conversion. Les divergences et doublons sont diagnostiqués ; aucune paire incohérente n'est fusionnée.
3. **Paire complète obligatoire :** la seconde revue a révélé qu'une paire partielle pouvait perdre l'identité du côté A/B et qu'un chemin de diagnostic pouvait provoquer une erreur d'index. Désormais, `fight.opponents` n'est produit que si les deux observations attendues existent et contiennent chacune un nom exploitable. Si un côté manque, est inconnu ou vide, aucun tableau partiel n'est créé ; un diagnostic `OPPONENT_DISPLAY_NAMES_UNAVAILABLE` précise les champs indisponibles.
4. **Tests de régression :** couverture des déclarations partielles, de huit familles de métadonnées divergentes, des types de preuve divergents, des doublons et des cinq cas de paire incomplète (A absent, B absent, A inconnu, B vide, deux noms inconnus). Aucun rapprochement d'identité de combattant n'est ajouté.
5. **Validation des URL :** la revue finale a identifié que `urlsplit` et le contrôle de `netloc` ne suffisaient pas à rejeter certains hôtes avec espaces, ports invalides ou IPv6 mal formé. La déclaration contrôle maintenant l'hôte, les espaces et antislashs dans l'autorité, les ports invalides ou nuls et convertit les erreurs d'analyse en `ValueError`. Neuf cas négatifs sont couverts au total.

### Vérifications CI historiques et correction finale

- **[Succès]** Tests UFCalendar hors ligne : **78 tests réussis**, [run 52368814803](https://github.com/Snip693Zz/mma-agenda/actions/runs/52368814803).
- **[Succès]** Workflow collecteur/PostgreSQL : [run 52368814733](https://github.com/Snip693Zz/mma-agenda/actions/runs/52368814733). Les journaux confirment les 45 tests du registre commun ainsi que les contrôles PostgreSQL 17 jetable, rejeu des migrations, PostgREST local, concurrence et intégration. Le workflow a conclu avec succès ; un artefact de diagnostic distinct était étiqueté « non validé », ce qui ne permet pas d'affirmer que chaque sous-suite diagnostique a réussi.
- **[Succès]** Vérification générale et navigateur : [run 52368814724](https://github.com/Snip693Zz/mma-agenda/actions/runs/52368814724).
- Les trois workflows sur la tête `58de9b8e0830d11b15375a57a2f4740afb6d752e` ont tous terminé avec succès : UFCalendar hors ligne [run 52371931544], collecteur/Python [run 52371931520] et général/navigateur [run 52371931508]. Le workflow confirme également le passage des tests du registre commun ; l'ajout d'un test de validation URL porte leur total à 46.

### Périmètre et limites

- La projection UFCalendar reste une fonction pure, hors du rapport opérationnel et hors des workflows métier.
- Aucun collecteur officiel, résolveur opérationnel, persistance métier ou publication n'est modifié.
- Le catalogue canonique reste un vocabulaire métier ; les champs sans colonne dans le schéma historique ne sont pas déclarés persistés.
- La confrontation au schéma versionné reste limitée à la migration historique `20261112081305_create_mma_agenda_v5_schema.sql`. Elle ne remplace pas un audit de Supabase hébergé.
- Aucun appel API réel, aucune collecte réseau et aucune consommation de quota UFCalendar.
- Aucun lancement manuel de workflow métier et aucun `daily-refresh` déclenché par cette passe.
- Aucune migration appliquée à Supabase hébergé, aucune écriture de données, identité, décision ou publication.
- **Résultat de cette étape avant fusion :** la revue finale du contenu et les trois workflows CI sur la tête `58de9b8` étaient favorables. La fusion a ensuite été autorisée par le propriétaire et réalisée par squash ; le résultat post-fusion est consigné en section 79.


---

## 77. Fusion de la première couche commune du registre des sources — PR #184 (28 décembre 2026)

### Fusion et périmètre

- **[Fait vérifié]** La PR [#184](https://github.com/Snip693Zz/mma-agenda/pull/184), « feat: poser le registre commun des sources secondaires », a été fusionnée par squash le 28 décembre 2026 au commit `ab923b350d8532c93b94f33b90bbbb4ba36b5c75`. La tête de `main` a été relue sur ce commit.
- Elle ajoute une première couche indépendante des fournisseurs sous `sources/common/` : `SourceDefinition`, `SourceRegistry`, un catalogue de champs canoniques v1.0-draft, la validation des collectes/observations et la validation des relations de lignée entre sources.
- Les autorisations sont déclarées par source, organisation et champ. La nature officielle/secondaire peut être précisée au niveau du champ ; le registre refuse les sources non enregistrées, les portées non autorisées, les chemins de champ inconnus et les entrées mal formées.
- Les relations de lignée exigent deux sources enregistrées et des preuves compatibles avec la relation déclarée. Une preuve de documentation d'origine commune ne peut pas justifier une relation indépendante. Une relation `unknown` reste non indépendante.
- `qualify_discipline` distingue organisation, événement et combat. L'exception historique UFC/PFL/ARES/Hexagone ne s'applique qu'aux observations officielles d'événements et de combats. Une valeur MMA secondaire exige une origine explicitement qualifiée ; l'origine effective indéterminée du fournisseur reste marquée. L'héritage d'une discipline d'organisation exige une preuve `organization_scope_sport` rattachée à la même organisation.
- Le catalogue canonique est provisoire (`1.0-draft`) et devra être confronté aux contrats réels des connecteurs avant son adoption définitive.

### Vérifications CI

- **[Succès]** Tests collecteur, compilation Python et tests du nouveau paquet : [run 52348341849](https://github.com/Snip693Zz/mma-agenda/actions/runs/52348341849). Le journal confirme 37 tests du paquet commun réussis ; la suite existante du collecteur a également été exécutée.
- **[Succès]** Vérification générale et navigateur : [run 52348341900](https://github.com/Snip693Zz/mma-agenda/actions/runs/52348341900).
- Ces contrôles ont réussi sur la tête de PR `57d1aad7c83f179db9b5d1092cfe5c6805e4e35e` avant la fusion.
- **[Succès post-fusion]** Collecteur et tests Python [run 52349743660](https://github.com/Snip693Zz/mma-agenda/actions/runs/52349743660), vérification générale/navigateur [run 52349743677](https://github.com/Snip693Zz/mma-agenda/actions/runs/52349743677) et GitHub Pages [run 52349747266](https://github.com/Snip693Zz/mma-agenda/actions/runs/52349747266) ont tous conclu `success` sur le commit de fusion. Aucun run `daily-refresh` n'a été déclenché par ces chemins modifiés.
- La PR ne modifie aucun collecteur/adaptateur existant, ne contacte aucun fournisseur, ne raccorde pas le registre au résolveur de production et n'ajoute aucune persistance métier ni publication.
- **[Non effectué]** Aucune migration n'a été appliquée, aucun objet du registre n'a été déployé dans Supabase hébergé et aucune donnée métier, identité, décision ou publication n'a été écrite.

### État et point de reprise

- La PR #184 est fusionnée ; la PR documentaire [#185](https://github.com/Snip693Zz/mma-agenda/pull/185) a ensuite synchronisé les quatre documents de référence et a été fusionnée au commit `55f913fdb70555498ec500419f6c1a295d0527ef`. Son contrôle général/navigateur a réussi : [run 52350011723](https://github.com/Snip693Zz/mma-agenda/actions/runs/52350011723).
- Après cette synchronisation, `main` est au commit `55f913fdb70555498ec500419f6c1a295d0527ef` et aucune PR ouverte n'était recensée au contrôle final.
- Le paquet commun est une fondation testée, pas encore un système secondaire opérationnel. Les connecteurs UFCalendar, Next Fight, BoxeMag, Fight Forensics et les collecteurs officiels ne sont pas raccordés à ce registre par cette PR.
- Prochaine étape recommandée : définir le contrat commun de déclaration des fournisseurs et construire des fixtures multi-fournisseurs neutres, puis préparer un premier raccordement isolé sans appel réel ni écriture. Ne pas repartir sur un chantier PFL spécifique.
- L'état Supabase reste celui du dernier audit du 28 décembre consigné en section 76 : 36 migrations enregistrées, 13 tables applicatives dans `public`, schéma `private` absent et aucun objet du registre commun déployé. La PR #184 n'ayant touché ni migrations ni Supabase, aucun changement de base n'est attendu ; revérifier avant tout futur déploiement.

---

## 76. Audit final et renforcement des tests des migrations réelles — PR #183 (28 décembre 2026)

### État du registre après la PR #182

- **[Fait vérifié]** La PR [#182](https://github.com/Snip693Zz/mma-agenda/pull/182) a été fusionnée par squash le 28 décembre 2026 dans main, au commit dc084951e0ade3103a40cb9fffeb156dd1d076af.
- Les cinq migrations dédiées du registre sont versionnées sur main. Elles ne sont pas déployées sur Supabase hébergé. Le dernier audit de production a relevé 36 migrations enregistrées, l'absence du schéma private et l'absence des objets du registre commun.
- Les contrôles post-fusion de la PR #182 ont réussi : collecteur/PostgreSQL 17 [run #568](https://github.com/Snip693Zz/mma-agenda/actions/runs/52327860907), vérification générale [run #1024](https://github.com/Snip693Zz/mma-agenda/actions/runs/52327860884) et GitHub Pages [run #340](https://github.com/Snip693Zz/mma-agenda/actions/runs/52327858668).
- Les mentions de PR #182 « ouverte » dans les sections historiques 74 et 75 ci-dessous décrivent l'état au moment de leur rédaction ; elles sont remplacées par le présent relevé.

### Audit final et PR #183

- **[Fait vérifié]** La PR [#183](https://github.com/Snip693Zz/mma-agenda/pull/183) est ouverte sur la branche test/registry-real-migration-contracts-20261228. Le dernier commit de code/tests est cdd9f3136d768f8780bd95b6404bd2ba8651e941 ; les commits ultérieurs de la PR ne modifient que la documentation. Elle contient uniquement des tests, scripts de test, workflow CI et documentation ; les cinq migrations de production ne sont pas modifiées.
- Le rejeu PostgreSQL 17 exécute les 36 migrations historiques puis les cinq migrations du registre. Les nouveaux tests contrôlent directement les neuf tables privées, les quatre vues, les sept RPC, les ACL/RLS, SECURITY INVOKER, le search_path, les déclencheurs d'immutabilité, les erreurs, les chaînes d'identité/résolution et l'absence d'écriture partielle.
- La concurrence des trois RPC de collecte, d'identité et de résolution est testée sur le schéma de test et sur les objets issus des migrations réellement rejouées.
- PostgREST v16.8 local vérifie désormais le refus d'un véritable JWT portant le rôle anon, ainsi que le parcours service_role. Les snapshots sont testés pour l'expiration, le mauvais rattachement à une collecte, les limites de pagination et le nettoyage.
- **[Succès]** Collecteur, tests Python, PostgreSQL 17, rejeu des migrations, concurrence, PostgREST local et publisher PFL : [run #573](https://github.com/Snip693Zz/mma-agenda/actions/runs/52335199941).
- **[Succès]** Vérification générale et navigateur : [run #1034](https://github.com/Snip693Zz/mma-agenda/actions/runs/52335199764). Les tests PFL isolés [run #385](https://github.com/Snip693Zz/mma-agenda/actions/runs/52335199697) et les régressions du sélecteur PFL [run #303](https://github.com/Snip693Zz/mma-agenda/actions/runs/52335199812) ont également réussi.
- Une première exécution a révélé un double lancement du scénario de concurrence dans le workflow. L'appel redondant a été supprimé ; les contrôles ci-dessus ont réussi sur la tête finale cdd9f3136d768f8780bd95b6404bd2ba8651e941.
- **[Non effectué]** Aucun déploiement, appel RPC ou changement de données, rôle, permission ou configuration sur Supabase hébergé. Aucun workflow métier daily-refresh n'a été lancé par cette mission.

### Point de reprise

La PR #183 est prête pour une revue finale indépendante, mais reste ouverte et non fusionnée. La fusion nécessite une décision distincte du propriétaire. Le déploiement des cinq migrations sur Supabase hébergé, la stratégie de bootstrap du registre et le raccordement des collecteurs demeurent des chantiers séparés soumis à autorisation explicite.

---

## 75. Correctif de validité courante des décisions du registre — PR #182 (28 décembre 2026)

### Correctif préparé et périmètre

- **[Fait vérifié]** La PR [#182](https://github.com/Snip693Zz/mma-agenda/pull/182) reste ouverte et non fusionnée. Le correctif initial est au commit `69d28d42c2241c823a5abfafaa99ff4fe2dd4c80` ; le complément qui exclut les décisions périmées des contextes RPC/snapshots et son test PostgreSQL end-to-end sont validés sur le commit `f9d3598efeaab1e2aa39df69be53267e1166c92b` de la branche `feat/registry-dedicated-migrations-20261228`.
- La vue `private.current_resolution_decisions` conserve la dernière décision de chaque champ et ajoute `evidence_is_current`. Pour une décision `RESOLVED`, la valeur est recalculée à partir des liens d'identité courants de **toutes** les observations sélectionnées. Chaque lien doit rester `verified` vers la même entité canonique.
- Pour une décision `CONFIRMED`, chaque paire de sources sélectionnées doit aussi conserver une relation `independent` propre au champ. Une relation courante `same_origin` ou `unknown`, au niveau global ou du champ, invalide la confirmation.
- Une décision dont les preuves ne sont plus valides n'est ni supprimée ni réécrite : elle reste dans l'historique et la vue courante avec `evidence_is_current=false`. La vue des observations expose aussi `identity_is_current` pour chaque observation.
- Le lecteur `read_resolver_context_v1` et le créateur de snapshots excluent toute décision dont `evidence_is_current` n'est pas explicitement vrai, ainsi que les liens d'observation associés. Les décisions périmées restent append-only et consultables dans les vues privées pour diagnostic, mais ne sont jamais transmises comme résolutions utilisables.
- Un snapshot déjà créé reste immuable et conserve le contexte valide capturé à l'époque ; les nouveaux contextes RPC et snapshots n'exposent pas une décision confirmée dès qu'une seule des identités sélectionnées est rejetée, même si l'autre reste vérifiée.
- Un test PostgreSQL dédié couvre le scénario à deux sources : révocation d'une seule identité, maintien de l'autre identité vérifiée, exclusion de la décision et de ses liens par le lecteur RPC et un nouveau snapshot, et conservation du snapshot antérieur.

### Vérifications CI sur le commit de code

- **[Succès]** Collecteur, tests Python et PostgreSQL 17 jetable : [run 52317458242](https://github.com/Snip693Zz/mma-agenda/actions/runs/52317458242), run #563. Résultat Python : 1 116 tests réussis, 3 ignorés, 1 293 sous-tests réussis. Les tests PostgreSQL du registre, le rejeu des migrations historiques et candidates, PostgREST local, la contention et le publisher PFL ont réussi.
- **[Succès]** Vérification générale et navigateur : [run 52317458152](https://github.com/Snip693Zz/mma-agenda/actions/runs/52317458152), run #1017.
- **[Succès — complément de la revue]** Le scénario end-to-end à deux sources a été ajouté dans `tests/postgres/resolution_evidence_consumers.sql`, appelé par le rejeu des migrations. Sur la tête de code/tests `f9d3598efeaab1e2aa39df69be53267e1166c92b`, la suite collecteur/PostgreSQL 17 a réussi ([run 52324949059](https://github.com/Snip693Zz/mma-agenda/actions/runs/52324949059), run #565) et la vérification générale/navigateur a réussi ([run 52324949167](https://github.com/Snip693Zz/mma-agenda/actions/runs/52324949167), run #1021).
- Le premier passage CI avait révélé deux oublis de tests : le script PostgreSQL autonome contenait sa propre copie des vues, et le snapshot de test excluait correctement une décision dont l'identité était rejetée. Ces deux cas ont été alignés avec le comportement réel puis les contrôles ont réussi sur la tête finale de code.
- **[Non effectué]** Aucune migration n'a été appliquée à Supabase hébergé ; aucune donnée, identité, permission ou publication de production n'a été modifiée.

### Décision restant à prendre

La correction est préparée et ses contrôles locaux/CI sont réussis. Une revue finale indépendante reste nécessaire avant de décider de fusionner la PR #182. La fusion, le déploiement Supabase et le raccordement des collecteurs sont des étapes distinctes ; aucune n'est autorisée par ce correctif.

---

## 74. PR #181 fusionnée et PR #182 — migrations candidates du registre, répétition locale et écart historique (28 décembre 2026)

### Fusion documentaire #181

- **[Fait vérifié]** La PR [#181](https://github.com/Snip693Zz/mma-agenda/pull/181), « Actualiser l'audit de préparation du registre commun », a été fusionnée par squash au commit `4d7362ff74461b5ebbcf7df41f28ac63239ffc5d`.
- Son contrôle CI [run 52280729277](https://github.com/Snip693Zz/mma-agenda/actions/runs/52280729277) a conclu `success`. La PR est documentaire ; aucun changement Supabase hébergé n'a été effectué.

### PR #182 — migrations candidates et validations

- **[Fait vérifié au 28 décembre, PR ouverte et non fusionnée]** La PR [#182](https://github.com/Snip693Zz/mma-agenda/pull/182), branche `feat/registry-dedicated-migrations-20261228`, tête contrôlée `52f7c3fa01e2d0b2631f3c586405e789aa1ad2dd`, extrait les objets de production des cinq scripts PostgreSQL de test vers cinq migrations candidates ordonnées.
- Les migrations couvrent le registre des observations, les identités canoniques et lignées, les décisions de résolution, les RPC de persistance et les snapshots. Elles créent neuf tables privées, quatre vues privées et sept RPC publiques `SECURITY INVOKER`.
- Le script `tests/postgres/test_registry_migration_replay.sh` reconstruit une base PostgreSQL 17 jetable en rejouant les 36 fichiers historiques puis les cinq migrations candidates. Il vérifie RLS, ACL, fonctions, tables historiques et absence de lignes métier de test.
- Un jeu synthétique séparé prépare les appels PostgREST sur cette base. La CI teste désormais les migrations réelles, pas seulement les anciens scripts de test.

### Contrôles CI vérifiés sur la tête de PR #182

- **[Succès]** Collecteur et PostgreSQL 17 éphémère : [run 52282570376](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570376), run #553. Tous les tests Python, UFCalendar hors ligne, PFL, registre, contention et publisher PFL ont réussi.
- **[Succès]** Le rejeu affiche neuf tables privées et quatre vues privées. Les 36 DDL historiques et les cinq migrations candidates ont été exécutés dans la base jetable.
- **[Succès]** PostgREST local : trois tests d'intégration ont réussi contre la base reconstruite, avec les données synthétiques dédiées. Le rôle anonyme est refusé ; le lecteur et la pagination fonctionnent.
- **[Succès]** Vérification générale et navigateur : [run 52282570365](https://github.com/Snip693Zz/mma-agenda/actions/runs/52282570365), run #1002.
- Ces résultats ne valident ni la Data API Supabase hébergée ni un déploiement. La PR #182 reste ouverte ; aucune fusion n'est annoncée.

### Écarts historiques découverts pendant le rejeu

- La migration PFL `20261118013511` contient un bloc de test de rollback qui exige une ancienne collecte réelle précise (24 propositions, 9 `add_fight`, 14 bloquées). Cette donnée n'est pas présente dans une base vierge. Le rejeu CI conserve le DDL/RPC de la migration et omet uniquement ce bloc de test dépendant de données.
- La migration UFC `20261205033218` suppose que `public.record_ufc_report_v1(jsonb)` accepte déjà `update_event_proposal`. Or cette branche n'apparaît dans aucune migration antérieure enregistrée ; la recherche en lecture seule de l'historique Supabase confirme cette absence.
- La définition actuelle de la fonction en production contient bien `update_event_proposal` et `card_update_proposal`.
- **[Faits vérifiés]** Le code `collector/ufc_proposals.py` commence à émettre `update_event_proposal` dans le commit `fce53f37e0329e7dda73681372dbadf8cdd73dbe` du 14 novembre 2026. La migration `20261112134208` crée `record_ufc_report_v1(jsonb)` sans cette branche ; la migration `20261117212142` ne l'ajoute pas ; la migration `20261205033218` suppose au contraire qu'elle existe déjà. Aucune migration antérieure au 5 décembre ne versionne donc l'ajout SQL. La fonction actuellement lue en production accepte `update_event_proposal` et `card_update_proposal`.
- Les recherches en lecture seule dans les propositions et les rapports conservés dans `ingest_runs` n'ont retrouvé aucun enregistrement démontrant que le type `update_event_proposal` a effectivement été utilisé dans un rapport ou une proposition persistée. Le run UFC du 14 novembre consulté contenait une proposition `create_event_proposal`, pas `update_event_proposal`.
- La recherche des journaux PostgreSQL disponibles pour le 14 novembre n'a fourni aucun enregistrement exploitable permettant de dater ou d'attribuer le changement. Cette absence de trace accessible ne prouve pas qu'aucune opération n'a eu lieu.
- **Conclusion circonscrite :** l'écart de versionnement est confirmé : la fonction SQL de production possède une capacité absente de l'historique des migrations versionnées. Une modification SQL directe hors migration est une explication plausible, mais le mécanisme, l'auteur et la date exacte ne sont pas établis. Ne pas présenter cette hypothèse comme un fait.
- Pour tester la suite historique sans réécrire les migrations appliquées, le rejeu utilise un shim de test explicite, limité à la base jetable, qui reconstruit cette précondition avant `20261205033218`. Ce shim n'est pas une migration et ne doit jamais être appliqué à Supabase.
- **Conclusion :** les 36 versions et noms de migration correspondent entre Git et Supabase, mais les fichiers versionnés ne suffisent pas à reproduire exactement l'état intermédiaire de cette fonction. Le shim UFC est strictement une fixture de rejeu sur base jetable ; il ne doit jamais être appliqué à Supabase et ne constitue pas une réparation de l'historique de production.

### Sécurité et point de reprise

- Aucune migration n'a été appliquée à Supabase hébergé. Aucune table, donnée métier, identité, publication, permission ou configuration de production n'a été modifiée.
- Le schéma `private` reste absent de la production et le registre hébergé reste inexistant. Les cinq nouvelles migrations sont seulement candidates dans la PR #182.
- **Audit de provenance terminé le 28 décembre :** le besoin côté application est attesté le 14 novembre ; la migration du 5 décembre le présuppose ; aucune migration antérieure, proposition/rapport conservé ni trace de journal exploitable ne permet d'établir l'introduction effective, son auteur ou son mécanisme. Ne pas poursuivre une recherche d'attribution sans nouvelle source probante.
- **Étape suivante :** décider d'une stratégie de référence/reconstruction pour les environnements neufs qui rende cette précondition explicite, sans réécrire les migrations déjà appliquées ni injecter le shim dans le lot de production. La PR #182 doit ensuite faire l'objet d'une revue finale distincte. Aucune fusion ni application hébergée n'est incluse dans cette préparation.
- Le déploiement hébergé, l'initialisation des identités, le raccordement des collecteurs et toute écriture/publication restent des décisions séparées soumises à autorisation explicite.

---

## 73. PR #179 et #180 fusionnées — validation PostgREST locale et audit de préparation du registre (28 décembre 2026)

### Fusions et contrôles GitHub vérifiés

- **[Fait vérifié]** La PR [#179](https://github.com/Snip693Zz/mma-agenda/pull/179), documentaire, a été fusionnée par squash au commit `cc8f0ed80582f65bf2fef3706df997a770210b48`. Elle ne modifie que `docs/PROJECT_STATUS.md`, `docs/AI_CONTEXT.md` et `docs/ROADMAP.md` (50 ajouts, 5 suppressions). Le contrôle CI final #955 a réussi. Aucun code, workflow, SQL, migration, configuration ou donnée Supabase n'a été modifié.
- **[Fait vérifié]** La PR [#180](https://github.com/Snip693Zz/mma-agenda/pull/180), « test: valider le lecteur du registre via PostgREST local », a été fusionnée par squash au commit `be5118f278cba54965351002620accb6fe877856`, parent `cc8f0ed80582f65bf2fef3706df997a770210b48`. La tête de `main` a été relue sur ce commit.
- La PR #180 ajoute un transport HTTPX explicite pour les RPC PostgREST, vérifie le bearer de `service_role`, impose une URL REST de même origine et un chemin REST hébergé attendu, refuse les connexions hébergées sans opt-in explicite et diffère l'import HTTPX jusqu'à l'initialisation du lecteur.
- Le test d'intégration utilise PostgreSQL 17 jetable et PostgREST v16.8 local. Il couvre notamment l'appel RPC réel via HTTP, la pagination, le refus du rôle anonyme, le bearer de service et le rejet d'une origine REST différente. Il ne contacte pas Supabase hébergé.
- Les cinq contrôles post-fusion sur `be5118f` ont conclu `success` : collecteur [52276264967](https://github.com/Snip693Zz/mma-agenda/actions/runs/52276264967), agenda [52276265150](https://github.com/Snip693Zz/mma-agenda/actions/runs/52276265150), découverte MMA sans écriture [52276264899](https://github.com/Snip693Zz/mma-agenda/actions/runs/52276264899), rafraîchissement quotidien [52276265015](https://github.com/Snip693Zz/mma-agenda/actions/runs/52276265015) et GitHub Pages [52276263342](https://github.com/Snip693Zz/mma-agenda/actions/runs/52276263342). Aucun workflow n'a été lancé manuellement dans cette mission.

### Résultats opérationnels post-fusion à ne pas surinterpréter

- Le rapport UFC du run quotidien est en mode `read_only` pour l'agenda : six entrées inchangées, deux `watch_only`, aucune publication et aucune écriture de l'agenda. Le reçu de journalisation confirme toutefois l'enregistrement de deux propositions dans le journal Supabase (`proposals_recorded=2`). Il serait donc inexact de dire que le workflow n'a effectué aucune écriture Supabase.
- Le contrôle du publieur indique `disabled_verified` et le résultat de publication `no_eligible_proposals`. Aucune publication UFC n'est confirmée.
- Le rapport PFL reste incomplet : 50 fiches examinées sur 145 liens, 95 non examinées, aucune métadonnée complète détectée et quatre erreurs de rapprochement. La réconciliation bloque la sauvegarde avec `collecte_incomplete_or_source_validation_failed`. La conclusion GitHub globale `success` ne signifie pas que la réconciliation PFL a réussi.
- Le rapport de découverte MMA est un `dry_run` partiel : 29 groupes, 87 observations de combats et 21 nouveaux candidats. Ces candidats ne sont pas 21 événements confirmés, distincts, persistés ou prêts à publier.

### Audit Supabase de préparation au déploiement — lecture seule

- Projet de production contrôlé : `wxrxjwfktdviiasixupk`. Le catalogue expose 13 tables applicatives dans `public`. Les volumes relus comprennent 19 événements, 36 cartes, 188 combats, 89 combattants et 415 propositions.
- L'historique de production contient 36 migrations ; `main` contient 36 fichiers dans `supabase/migrations/`. Les 36 paires version/nom correspondent exactement, dans le même ordre. Cela ne démontre pas à lui seul qu'une reconstruction complète de zéro est valide.
- Le schéma `private` est absent du catalogue de production (et pas simplement vide). Aucune table, vue ou RPC du registre commun n'est déployée. Les tables et fonctions candidates restent absentes de la base hébergée.
- Les scripts candidats sont `tests/postgres/source_observation_registry.sql`, `canonical_identity_lineage.sql`, `resolution_decision_history.sql`, `resolver_persistence_rpcs.sql` et `resolver_context_snapshots.sql`. Ils sont exécutés dans cet ordre sur une base PostgreSQL 17 jetable. Ils contiennent du DDL, des fixtures synthétiques, des changements de rôle, des tests de permissions et des tentatives de mutation destinées à vérifier les refus. Ils ne sont pas des migrations et ne doivent pas être appliqués tels quels à Supabase hébergé.
- Le script de Phase 1 crée le schéma `private` et contient notamment une instruction de configuration du rôle `service_role` ; ces éléments doivent être réexaminés lors de l'extraction de migrations, pas recopiés aveuglément. Les RPC candidates sont déclarées `SECURITY INVOKER`, avec `search_path = ''` et exécution réservée à `service_role`. Les tables privées activent RLS et les rôles publics n'obtiennent pas d'accès direct dans les scripts de test.
- La création d'un snapshot réalise une écriture SQL temporaire et supprime les snapshots expirés ; elle ne doit pas être décrite comme une lecture strictement sans écriture. Elle ne modifie pas les observations, identités, lignées, décisions métier ou publications.
- Le test PostgREST de la PR #180 valide uniquement un serveur local isolé. L'exposition effective des RPC par la Data API Supabase hébergée, les paramètres de schémas exposés et les droits effectifs sur les futures migrations n'ont pas été vérifiés par un appel hébergé.
- Le projet Supabase de test était signalé inactif lors du dernier contrôle du 27 décembre 2026. Il n'a pas été réactivé et aucune branche Supabase n'a été créée.

### Conclusion et point de reprise

- **Aucune migration n'a été créée ou appliquée.** Aucune écriture de schéma, de données métier, d'identité ou de publication n'a été effectuée sur Supabase hébergé pendant cet audit.
- Ne pas exécuter directement les cinq scripts de test sur la production. La prochaine étape est de préparer des migrations dédiées en extrayant uniquement le DDL et les RPC nécessaires, en excluant les fixtures et les scénarios de test.
- Avant tout déploiement, effectuer une répétition sur un environnement jetable : reconstruire d'abord le schéma historique à partir des 36 migrations, puis appliquer le lot candidat, vérifier les objets, contraintes, index, triggers, RLS, ACL, fonctions, vues et RPC via PostgREST local. La concordance des versions/noms de migrations ne remplace pas cette reconstruction.
- Vérifier explicitement les privilèges par défaut et la configuration Data API du projet avant de choisir les grants définitifs. Prévoir sauvegarde, ordre de migration, stratégie de retour arrière et critères d'arrêt. Ne pas utiliser la production comme environnement de répétition.
- Le déploiement hébergé, l'initialisation des identités, le raccordement du lecteur, la persistance réelle des observations et toute publication restent des décisions séparées, chacune soumise à autorisation explicite.
- Après cette revue, reprendre séparément le diagnostic PFL ; il n'est pas corrigé par la PR #180 ni par l'audit du registre.

---

## 72. PR #176 à #178 fusionnées — prévisualisation secondaire et tests d'intégration hors ligne (28 décembre 2026)

### Fusions vérifiées

- **[Fait vérifié]** La PR [#176](https://github.com/Snip693Zz/mma-agenda/pull/176), « feat: prévisualiseur secondaire commun des événements (hors ligne) », a été fusionnée par squash au commit `0aee4897e7d1f2726fb7af4c66b569da54d04e9e`.
- **[Fait vérifié]** La PR [#177](https://github.com/Snip693Zz/mma-agenda/pull/177), « feat: raccorder les identités vérifiées à l’aperçu secondaire », a été fusionnée par squash au commit `c71829406f0de93476a5292b8496afc1c200f423`.
- **[Fait vérifié]** La PR [#178](https://github.com/Snip693Zz/mma-agenda/pull/178), « test: couvrir le parcours registre vers aperçu secondaire hors ligne », a été fusionnée par squash le 28 décembre 2026 à 09:14:09 UTC. Commit de fusion : `cc1bcf256f5c8f7bd257e6549fd06094b314fa6e`. La tête de `main` a été confirmée sur ce commit lors de la revue documentaire.
- La PR #178 n'ajoute qu'un fichier de tests : `collector/test_registry_secondary_preview_integration.py` (293 lignes ajoutées, aucune suppression). Elle ne modifie aucun code applicatif, workflow, SQL, migration, configuration ou donnée Supabase.

### Fonctionnalités et garanties effectivement livrées

- La PR #176 ajoute `collector/secondary_event_preview.py`, un prévisualiseur secondaire commun hors ligne pour les champs `event.title` et `event.date`. Il utilise le résolveur multi-sources en simulation et ne persiste ni ne publie de donnée.
- La PR #177 ajoute `collector/secondary_event_identity.py` et ses tests. L'adaptateur ne transmet au prévisualiseur que des liens historiques d'identité explicitement vérifiés, concernant une entité `event`, avec UUID canonique valide, base admise et preuve recevable. Le namespace fournisseur doit être explicite. Les rapprochements par titre, date, lieu, slug ou nom restent interdits ; les conflits sont bloqués. Les preuves synthétiques sont refusées par défaut.
- La PR #178 teste hors ligne la chaîne réelle : lecteur de snapshot (RPC simulées en mémoire), conversion par `resolver_inputs_from_registry`, résolution par `resolve_observations`, puis prévisualisation par `build_secondary_event_preview_from_registry`.
- Les scénarios testés couvrent le parcours nominal titre/date, l'absence de lien historique, le filtrage d'un lien non vérifié, les liens contradictoires, le refus par défaut des preuves synthétiques et le maintien de `safe_to_apply=false`.
- Les tests utilisent uniquement des données synthétiques et des RPC simulées. Ils valident le contrat technique du parcours hors ligne ; ils ne démontrent ni l'existence de mappings réels dans Supabase de production, ni une collecte UFCalendar, ni une persistance ou publication opérationnelle.

### Contrôles et limites post-fusion

- Les quatre contrôles CI de la PR #178 ont réussi avant fusion.
- Après fusion, le contrôle des modules Python du collecteur [run 52263903061](https://github.com/Snip693Zz/mma-agenda/actions/runs/52263903061) a conclu `success`.
- Au contrôle initial du commit de fusion, la découverte MMA sans écriture [run 52263902833](https://github.com/Snip693Zz/mma-agenda/actions/runs/52263902833) et le rafraîchissement quotidien [run 52263902772](https://github.com/Snip693Zz/mma-agenda/actions/runs/52263902772) étaient encore `in_progress`. Leur résultat final n'est pas affirmé ici. Aucun run GitHub Pages n'apparaissait dans la liste des exécutions `push` associées au commit lors de cette vérification.
- Le lecteur de snapshots et les RPC candidates restent non déployés dans Supabase hébergé. Le prévisualiseur secondaire reste hors ligne, sans raccordement à un workflow de production, sans persistance métier et sans publication.

### Anomalie PFL indépendante à conserver au suivi

- Le daily-refresh post-fusion de la PR #177 [run 52260981986](https://github.com/Snip693Zz/mma-agenda/actions/runs/52260981986) a une conclusion globale GitHub réussie, mais son rapport interne indique `pfl_reconciliation=failure`.
- La réconciliation a examiné quatre événements, produit zéro proposition et quatre erreurs ; `coverage_complete=false` et la sauvegarde a été bloquée avec `collecte_incomplete_or_source_validation_failed`. Les étapes PFL suivantes ont été ignorées. Aucune sauvegarde de réconciliation ni publication PFL n'est confirmée par ce rapport.
- La cause détaillée de ces quatre erreurs n'est pas établie dans cette mission. Une investigation distincte, en lecture seule, reste nécessaire avant toute correction ou relance manuelle.

### Point de reprise

- Le prévisualiseur secondaire titre/date, son adaptateur d'identités vérifiées et leur parcours d'intégration hors ligne sont désormais présents dans `main`.
- Prochaine vérification utile : confirmer les résultats finaux des workflows post-fusion #178, puis auditer en lecture seule si des mappings d'identité d'événement réellement vérifiés existent dans les données accessibles. Ne pas déduire de correspondance depuis les noms ou métadonnées.
- Avant toute persistance ou publication secondaire, vérifier l'existence d'un environnement réellement isolé ; le projet Supabase de test était inactif lors du dernier contrôle. Toute migration, RPC hébergée, écriture métier ou activation d'une voie de publication reste une mission distincte soumise à autorisation explicite.
- Investiguer séparément les quatre erreurs de réconciliation PFL du run 52260981986. Ne pas confondre le statut global GitHub avec la réussite métier de la réconciliation.

---

## 71. PR #174 fusionnée — synchronisation documentaire et point de reprise (28 décembre 2026)

### Fusion vérifiée

- **[Fait vérifié]** La PR [#174](https://github.com/Snip693Zz/mma-agenda/pull/174), « docs: synchronize roadmap and current project status », a été fusionnée par squash le 28 décembre 2026.
- Commit de fusion sur `main` : `09adc11f6d613dfe258518c6ff56d2e8a33d494e`, parent direct : `c7f531ada943711818a23f1144e4009a919e726b`.
- La PR a modifié uniquement `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md` et `docs/AI_CONTEXT.md` (73 ajouts, 23 suppressions dans la PR). Aucun code, workflow, SQL, migration, configuration, secret ou donnée Supabase n'a été modifié.
- La CI finale [run #944](https://github.com/Snip693Zz/mma-agenda/actions/runs/52252516814) a réussi sur le commit de tête de PR `dda8526b6617831d414134e6adde44db30d929f0`. Le job navigateur, les contrôles de syntaxe, de migrations, du contrat d'observation et les tests associés ont réussi. L'étape d'upload d'artefact a été ignorée.
- La fusion a été vérifiée via l'état GitHub de la PR et le commit de fusion. Aucun workflow post-fusion n'était présent dans la liste des exécutions associées au commit de fusion lors du contrôle ; ne pas en déduire qu'un déploiement Pages ou un rafraîchissement métier a été exécuté.
- Aucun appel fournisseur, aucune écriture Supabase et aucun lancement manuel de workflow n'ont été effectués dans cette correction.

### État documentaire après fusion

- `main` est à jour au commit `09adc11f6d613dfe258518c6ff56d2e8a33d494e`.
- Les trois documents principaux consignent désormais la fusion #174. La section 70 ci-dessous documente la fusion antérieure de la PR #172 ; le bloc d'archive qui suit conserve l'état de la PR #174 avant sa fusion.
- `AUTOMATION.md`, `SOURCE_MANAGEMENT.md` et `CHANTIER_SOURCES_SECONDAIRES.md` restent hors périmètre et nécessitent une revue distincte avant toute actualisation.

### Point de reprise

- Concevoir un prévisualiseur secondaire commun strictement hors ligne, limité d'abord aux champs titre/date d'événement.
- Produire des candidats explicables sans persistance, sans appel fournisseur, sans écriture Supabase et sans publication.
- Définir et tester les règles de liaison entre identités canoniques et entités métier historiques avant d'envisager un raccordement.
- Ne pas créer de migration, RPC hébergée, workflow d'écriture ou voie de publication secondaire sans audit distinct et autorisation explicite.

---

### Archive historique — PR #174 : synchronisation documentaire avant fusion (28 décembre 2026)

### Branche et périmètre

- **[Fait vérifié]** La PR [#174](https://github.com/Snip693Zz/mma-agenda/pull/174), « docs: synchronize roadmap and current project status », a été créée le 28 décembre 2026 à 07:54:53 UTC.
- Branche dédiée : `docs/sync-main-status-20261228`, basée sur `main` au commit `c7f531ada943711818a23f1144e4009a919e726b`.
- Trois fichiers documentaires sont concernés : `docs/PROJECT_STATUS.md`, `docs/ROADMAP.md` et `docs/AI_CONTEXT.md`.
- La PR corrige les références de fusion #170 à #173, les états des Phases 1 à 3, le point de reprise et la synchronisation après la PR #172. Elle conserve les limites vérifiées : registre non déployé dans Supabase hébergé, lecteur à snapshots non raccordé et absence de voie de publication secondaire générique.
- **État GitHub au moment de la création :** PR ouverte et non fusionnée ; trois fichiers modifiés. Le statut `mergeable: false` retourné immédiatement par l'API n'est pas interprété comme un conflit confirmé ; il devra être revérifié après calcul des contrôles GitHub.
- Aucun code, workflow, SQL, migration, configuration, secret ou donnée Supabase n'a été modifié. Aucun workflow n'a été lancé manuellement et aucun appel fournisseur n'a été effectué.

### Revue et point de reprise

- Vérifier le diff final et les contrôles CI de la PR avant toute décision.
- Les documents `AUTOMATION.md`, `SOURCE_MANAGEMENT.md` et `CHANTIER_SOURCES_SECONDAIRES.md` restent hors périmètre ; leur actualisation doit faire l'objet d'un audit distinct.
- La PR doit rester ouverte et non fusionnée jusqu'à revue et autorisation explicite du propriétaire.

---

## 70. PR #172 fusionnée — synchronisation documentaire et contrôles post-fusion (28 décembre 2026)

### Fusion vérifiée

- **[Fait vérifié]** La PR [#172](https://github.com/Snip693Zz/mma-agenda/pull/172), consacrée à la mise à jour documentaire après la fusion de la PR #171, a été fusionnée par squash le 28 décembre 2026.
- Commit de fusion : `c7f531ada943711818a23f1144e4009a919e726b`. La branche `main` a été confirmée sur ce commit.
- Périmètre livré : `docs/PROJECT_STATUS.md` et `docs/AI_CONTEXT.md` uniquement. Aucun code, workflow, SQL, migration, configuration ou donnée Supabase n'a été modifié.
- Contrôles post-fusion GitHub Pages : workflow [run 52250338156](https://github.com/Snip693Zz/mma-agenda/actions/runs/52250338156), jobs `build`, `report-build-status` et `deploy` terminés avec succès le 28 décembre 2026 à 07:45:03 UTC.

### État documentaire constaté ensuite

- **[Fait vérifié — lecture de `main`]** `AI_CONTEXT.md` intègre les PR #171 et #173, mais ne mentionne pas la fusion documentaire #172.
- **[Fait vérifié — lecture de `main`]** `PROJECT_STATUS.md` documente les PR #173 et #171, mais ne comporte pas encore de section dédiée à la PR #172. Deux blocs d'archives de la PR #171, conservés plus bas dans le fichier, décrivent des états intermédiaires antérieurs à la fusion ; ils doivent être distingués des sections courantes.
- **[Fait vérifié — lecture de `main`]** `ROADMAP.md` est obsolète sur plusieurs points structurants : elle indique encore que la PR #171 est ouverte, référence l'ancien commit `50c3e49822171313df491b5dc6c14655c8d1bf6a` comme tête de `main`, présente la Phase 1 comme en cours et indique à tort que la PR #170 n'est pas fusionnée.
- `AUTOMATION.md` porte un inventaire daté du 10 décembre 2026 et doit faire l'objet d'un audit séparé avant actualisation. `SOURCE_MANAGEMENT.md` et `CHANTIER_SOURCES_SECONDAIRES.md` ne sont pas modifiés dans cette synchronisation : leur actualisation nécessite une revue ciblée de leur contenu.
- Les documents importés dans la conversation ne sont pas la référence actuelle : ils sont datés du 10 décembre 2026. Les fichiers de `main` ont été utilisés pour cette revue.

### Point de reprise

- Synchroniser les trois documents principaux sans modifier le code : `PROJECT_STATUS.md`, `ROADMAP.md` et `AI_CONTEXT.md`.
- Corriger les références de fusion, les états des phases et le point de reprise ; conserver les faits historiques en les distinguant de l'état courant.
- Après cette synchronisation, reprendre par la conception d'un prévisualiseur secondaire commun strictement hors ligne, limité initialement au titre et à la date des événements. Aucun appel fournisseur, enregistrement Supabase, migration, workflow d'écriture ou publication n'est inclus dans cette étape.
- Le registre commun et ses RPC restent absents de Supabase hébergé ; le lecteur à snapshots n'est pas raccordé à un workflow de production. Le projet Supabase de test est inactif. Aucune expérimentation ne doit être réalisée sur la production par défaut.

---

## 67. PR #173 fusionnée — diagnostic comparatif HTTP PFL et contrôles post-fusion (28 décembre 2026)

### Fusion vérifiée et périmètre livré

- **[Fait vérifié]** La PR [#173](https://github.com/Snip693Zz/mma-agenda/pull/173), « diagnostics: compare PFL AJAX response with direct HTTP replay », a été fusionnée par squash le 28 décembre 2026 à 07:17:58 UTC.
- Tête finale avant fusion : `e527712d3ddb3cdf132d300d4b7c2099d35f057c`. Commit de fusion : `17b4af117e7ea64b016312ac9c89a4cde33d2675`, parent `e0a25f21cb96749fe862fa8cc2271dd3e8daf62c`. La branche `main` a été relue et son HEAD confirmé sur le commit de fusion.
- Fichiers livrés : `.github/workflows/pfl-http-compare.yml`, `collector/pfl_http_compare_probe.cjs`, ses tests hors ligne et deux lignes ajoutées au workflow de tests collecteur. Aucun collecteur PFL de production, workflow quotidien, migration ou configuration Supabase n'a été modifié.
- Le workflow `pfl-http-compare.yml` est déclenché manuellement (`workflow_dispatch`) et demande l'URL exacte d'une fiche événement PFL. Il vérifie le script et ses tests hors ligne, installe Chromium, puis exécute le diagnostic ; le rapport `pfl-http-compare` est conservé comme artefact pendant 7 jours.
- Le diagnostic utilise Chromium pour observer la requête AJAX POST réellement émise par la page, puis rejoue cette requête par `fetch` HTTP direct en réutilisant en mémoire les cookies et en-têtes de session observés. Il compare statut HTTP, type de contenu, taille et empreinte SHA-256 des réponses. Il ne s'agit donc pas encore d'une collecte HTTP autonome sans navigateur : le navigateur fournit le contexte de session nécessaire au rejeu.
- Le rapport ne conserve ni cookies, ni jetons, ni corps de réponse ou en-têtes sensibles ; ces valeurs restent en mémoire. Le code limite les hôtes et paramètres autorisés, borne la taille des réponses et interdit les requêtes GET vers la route AJAX PFL, y compris avec query string, slash final ou hôte `www`. Les tests couvrent ces variantes et vérifient qu'un GET CDN ordinaire reste autorisé.

### Vérifications CI et exécutions après fusion

Sur la tête finale de PR `e527712d`, les cinq contrôles CI étaient réussis : tests du collecteur, régressions, tests PFL isolés, vérification navigateur et découverte MMA. Après fusion sur `17b4af117e7ea64b016312ac9c89a4cde33d2675`, les cinq workflows automatiques suivants ont été vérifiés terminés avec la conclusion GitHub `success` :

- Tests des modules Python du collecteur : [run 52246589150](https://github.com/Snip693Zz/mma-agenda/actions/runs/52246589150).
- Vérification générale et navigateur de l'agenda : [run 52246589175](https://github.com/Snip693Zz/mma-agenda/actions/runs/52246589175).
- Découverte MMA sans écriture : [run 52246589264](https://github.com/Snip693Zz/mma-agenda/actions/runs/52246589264).
- Rafraîchissement quotidien UFC/PFL : [run 52246589155](https://github.com/Snip693Zz/mma-agenda/actions/runs/52246589155).
- Build et déploiement GitHub Pages : [run 52246587351](https://github.com/Snip693Zz/mma-agenda/actions/runs/52246587351).

Le `daily-refresh` s'est déclenché automatiquement à la suite de la fusion ; il n'a pas été lancé manuellement dans le cadre de cette mission. Son artefact `rafraichissement-ufc` (ID `18031346263`) a été téléchargé et examiné en lecture seule. Le rapport UFC indique `mode: read_only`, aucune écriture de l'agenda, aucune publication et deux propositions consignées dans le journal. Le rapport PFL reste en échec métier : 145 liens détectés, 50 pages inspectées, 95 non inspectées, 0 métadonnée complète, 0 événement à venir exploitable ; cinq mises à jour écartées pour `date_manquante`, quatre erreurs de rapprochement et sauvegarde bloquée. La conclusion globale GitHub `success` ne signifie donc pas que la réconciliation PFL est réparée.

### Limites et point de reprise

- **[Fait vérifié]** Le workflow comparatif manuel est présent sur `main`, mais il n'a pas été déclenché. Aucun diagnostic réseau réel PFL ni résultat de comparaison Chromium/HTTP n'est donc disponible à ce stade. Les contrôles CI prouvent les tests automatisés et les garde-fous, pas la réussite d'une requête PFL réelle.
- Le diagnostic ne modifie ni Supabase, ni l'agenda, ni les publications. Il ne change pas les collecteurs PFL de production et ne corrige pas la limite de découverte à 50 pages ni l'extraction des dates sans année.
- **Point de reprise recommandé :** examiner séparément le rapport d'un lancement manuel autorisé du workflow comparatif, puis décider si le rejeu HTTP peut être rendu autonome et si une méthode de collecte de production mérite un chantier distinct. Ne pas retirer les garde-fous de réconciliation PFL ni modifier la collecte de production sur la seule base de ce diagnostic.

---

## 66. PR #171 — lecteur Python du registre avec snapshots cohérents fusionné (28 décembre 2026)

### Fusion vérifiée

- **[Fait vérifié]** La PR [#171](https://github.com/Snip693Zz/mma-agenda/pull/171), « feat: add snapshot-backed source registry reader », a été fusionnée par squash le 28 décembre 2026.
- Commit de fusion : `e0a25f21cb96749fe862fa8cc2271dd3e8daf62c`. La branche `main` a été relue sur ce commit après la fusion.
- Tête finale de la PR avant fusion : `4822a4e17194bbac2771be8f710c1bcb5523ad29`. La PR comprenait huit fichiers modifiés.
- La fusion a été réalisée après revue indépendante favorable et autorisation explicite du propriétaire.

### Contrôles post-fusion

- **[Fait vérifié — succès]** Collecteur et PostgreSQL 17 éphémère : [run 52237796804](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796804), job `tests` terminé avec succès.
- **[Fait vérifié — succès]** Vérification générale et navigateur : [run 52237796919](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796919), job `browser` terminé avec succès ; syntaxe, actionlint, contrôles des migrations, contrat commun et tests navigateur réussis.
- **[Fait vérifié — succès]** Découverte MMA sans écriture : [run 52237796809](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796809), job `discovery` terminé avec succès. L'artefact `rapport-decouverte-mma-v2` a été produit.
- **[Fait vérifié — conclusion GitHub `success`, avec échec PFL interne]** Le workflow quotidien [run 52237796870](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796870), run #209 sur le commit `e0a25f21cb96749fe862fa8cc2271dd3e8daf62c`, s'est terminé le 28 décembre 2026 à 06:30:47 UTC ; les jobs `tests` et `refresh` sont déclarés réussis par l'API GitHub. Le rapport UFC indique un mode `read_only`, une base de référence de 19 événements, 36 cartes et 188 combats, six entrées `unchanged`, deux `watch_only` et aucune erreur. Le rapport a été enregistré dans le journal par `record_ufc_report_v1` avec `proposals_recorded: 2` ; cela constitue une écriture du journal de propositions, mais le reçu confirme `agenda_writes: false`. Le contrôle du publieur est `disabled_verified`, le publieur retourne `no_eligible_proposals` (0 publiée, 0 échec) et aucune écriture dans l'agenda ni dans les secours n'est rapportée. **Aucune publication UFC n'est donc confirmée par ce run.** Pour PFL, la découverte a trouvé 145 liens, mais n'a inspecté que 50 pages (limite atteinte ; 95 non inspectées, rapport tronqué), sans erreur HTTP ; 0 métadonnée complète, 0 nouvel événement candidat, 5 événements existants, 45 nécessitant une revue et 0 événement à venir exploitable. Les 50 candidats soumis aux garde-fous sont tous `review_required` et aucun n'est auto-publiable. La création PFL produit 0 proposition ; la mise à jour en écarte 5 pour `date_manquante` ; le rapport de création de cartes donne 0 candidat. Malgré `PFL_APPLY=true`, la réconciliation échoue avec 4 erreurs sur 4 événements en base, 0 événement/combats observés et `save_blocked: collecte_incomplete_or_source_validation_failed` : aucune sauvegarde de réconciliation n'a été effectuée. Le journal de fin PFL marque `pfl_reconciliation=failure`, alors que GitHub classe le job et le workflow `success` ; cette différence de statut doit être conservée explicitement et mérite une investigation dédiée avant de considérer le chantier PFL comme sain. L'artefact `rafraichissement-ufc` (ID `18028305876`) contient les rapports détaillés et expire le 11 janvier 2027.

### Comportement livré

- Le lecteur Python `collector/registry_supabase_reader.py` crée un snapshot temporaire puis lit toutes les pages depuis cette photographie immuable.
- La RPC de création capture la collecte, ses observations et le contexte courant (identités, lignées, décisions et liens décision-observation) dans une seule instruction SQL `INSERT ... SELECT`, sous un même snapshot MVCC.
- Les pages suivantes lisent le même JSONB immuable, identifié par `snapshot_id` et `collection_id`. Le contexte associé est fourni uniquement sur la première page.
- Le lecteur valide les identifiants, les métadonnées, le curseur de pagination et le nombre total d'observations ; il refuse les réponses incohérentes.
- Durée par défaut et maximum : 900 secondes. Plafond : 50 000 observations par snapshot. Le nettoyage des snapshots expirés est opportuniste lors d'une nouvelle création ; aucun cron de nettoyage n'est défini.
- La création du snapshot est une écriture SQL technique temporaire dans `private.resolver_context_snapshots`. Elle ne modifie aucune observation, identité, lignée, décision métier ou donnée de publication.

### Sécurité, limites et portée réelle

- Les scripts SQL des RPC et de la table privée restent des candidats de test dans `tests/postgres/resolver_context_snapshots.sql`, validés sur PostgreSQL 17 éphémère. Ils ne sont pas des migrations et ne sont pas déployés dans Supabase hébergé.
- Aucun test PostgREST/Data API réel n'a été exécuté. Les tests éphémères ne prouvent pas la compatibilité effective avec Supabase hébergé ni les permissions effectives en production.
- Le lecteur n'est raccordé à aucun collecteur ou workflow de production, au résolveur, à une persistance réelle ou à la publication.
- Aucun déploiement de migration Supabase, appel RPC hébergé ou test contre le projet Supabase de production n'a été réalisé par cette PR.
- La taille du JSONB, le temps de capture et le stockage temporaire doivent être mesurés avant toute généralisation. Les lignes expirées peuvent rester présentes jusqu'à une nouvelle création de snapshot.

### Point de reprise

- La PR #171 est fusionnée et son code est intégré à `main`, mais le lecteur reste une brique non raccordée et non déployée.
- La prochaine validation technique éventuelle est un test PostgREST/Data API sur un environnement local ou jetable dont l'isolation et le coût auront été vérifiés. Ne pas utiliser le projet Supabase de production par défaut.
- Toute migration hébergée, connexion RPC réelle, intégration au résolveur ou activation d'une écriture métier reste une mission distincte soumise à revue et autorisation explicite.
- Le suivi du workflow quotidien post-fusion [52237796870](https://github.com/Snip693Zz/mma-agenda/actions/runs/52237796870) est documenté ci-dessus : aucune publication UFC n'est confirmée ; la découverte et la réconciliation PFL restent incomplètes, avec un échec interne de réconciliation masqué par la conclusion GitHub `success`.

---

## 65. PR #170 — durcissement du candidat de persistance fusionné (28 décembre 2026)

### Fusion vérifiée

- **[Fait vérifié]** La PR [#170](https://github.com/Snip693Zz/mma-agenda/pull/170), « fix: harden source registry persistence contracts », a été fusionnée par squash le 28 décembre 2026.
- Commit de fusion : `50c3e49822171313df491b5dc6c14655c8d1bf6a`. `main` a été vérifiée sur ce commit.
- La PR a durci l'idempotence de la Phase 1, l'atomicité et l'idempotence des lots Phases 2/3, la contrainte `same_origin`, les permissions des RPC candidates et le test de concurrence.
- Les tests UFCalendar hors ligne, la suite collecteur/PostgreSQL 17 éphémère et la vérification générale ont réussi sur la tête finale de PR ; les contrôles post-fusion agenda, collecteur et GitHub Pages ont également réussi.

### Portée réelle et limites

- Les scripts SQL des Phases 1 à 3 restent des candidats de test dans `tests/postgres/`. Aucun fichier de migration Supabase hébergée n'a été ajouté ou exécuté.
- Aucun appel RPC hébergé, aucune écriture Supabase, aucune collecte UFCalendar réelle et aucune publication n'ont été réalisés par cette PR.
- Les RPC candidates ne sont pas présentes dans Supabase hébergé ; les tests PostgreSQL 17 éphémères ne prouvent pas le comportement de la Data API.
- Le raccordement client Python reste un chantier distinct, engagé dans la PR #171.

---

## 64. PR #168 fusionnée — adaptateur UFCalendar et préparation du raccordement hors ligne (28 décembre 2026)

### Référence et fusion vérifiées

- **[Fait vérifié]** La PR [#168](https://github.com/Snip693Zz/mma-agenda/pull/168), « feat: prepare UFCalendar persistence and resolver adapters », a été fusionnée par squash le 28 décembre 2026.
- Base de la PR : `main` au commit `d55b66c8bbfe97407a2145855f2c6680f237f982`.
- Tête finale validée : `e18522d5ebce462a952201f9bbcf6d7ee4461cdd`.
- Commit de fusion : `dd7919bc5054789d5f145ccbb92530842b0277e8`. La branche `main` a été relue sur ce commit après fusion.
- La fusion a été effectuée à la demande explicite du propriétaire après revue finale. Aucun commentaire de revue ni fil de correction n'était en attente.

### Revue finale et correction intégrée

- La revue a détecté une comparaison sensible à la casse de `organization_scope` dans le résolveur : les observations UFCalendar utilisent `UFC`/`PFL`, alors que les exemples du registre d'identité utilisent `ufc`/`pfl`.
- Sans normalisation, une identité pourtant vérifiée pouvait ne pas être reconnue et la décision correspondante être ignorée faute d'identifiant canonique.
- La PR normalise maintenant la portée organisationnelle avec `casefold()` des deux côtés de la frontière du résolveur : observations transmises par le rapport et liens d'identité reconstruits depuis le registre. Une régression dédiée couvre le mélange de casse.
- Cette correction reste limitée au traitement en mémoire ; elle ne modifie ni les données SQL ni les tables hébergées.

### Périmètre livré

- Nouveau module `sources/ufcalendar/persistence.py`, adaptateur pur qui prépare les lots de collecte et d'observations selon le contrat SQL Phase 1, reconstruit les entrées du résolveur depuis les vues d'identités/lignées et convertit les résultats en lignes candidates Phase 3.
- Le rapport UFCalendar conserve dans une même enveloppe les observations de champs et les relations d'identité, y compris lorsqu'une collecte ne contient que des relations.
- La politique de source reste explicite et limitée à UFC/PFL et aux champs déclarés dans le code ; elle n'est pas déduite des seules observations reçues.
- Les identifiants de collecte générés par le pilote sont des UUID compatibles avec le contrat SQL.
- Le test SQL Phase 3 vérifie qu'une relation globale ou ciblée `unknown`/`same_origin` empêche de déclarer `CONFIRMED` sur la seule base d'une indépendance champ par champ contradictoire.

### Vérifications CI

Sur la tête finale de PR :

- Tests hors ligne UFCalendar : [run 52216854290](https://github.com/Snip693Zz/mma-agenda/actions/runs/52216854290) — succès, **71 tests**.
- Collecteur / PostgreSQL 17 éphémère : [run 52216854279](https://github.com/Snip693Zz/mma-agenda/actions/runs/52216854279) — succès, y compris les scripts SQL Phases 1 à 3, les tests de contention et le publisher PFL sur base jetable.
- Vérification générale : [run 52216854286](https://github.com/Snip693Zz/mma-agenda/actions/runs/52216854286) — succès.

Après fusion sur `dd7919bc5054789d5f145ccbb92530842b0277e8` :

- Collecteur / PostgreSQL 17 éphémère : [run 52217002570](https://github.com/Snip693Zz/mma-agenda/actions/runs/52217002570) — succès.
- Vérification générale : [run 52217002563](https://github.com/Snip693Zz/mma-agenda/actions/runs/52217002563) — succès.

### Limites et point de reprise

- L'adaptateur prépare des structures de données : il n'appelle aucune RPC, ne se connecte pas à Supabase et ne réalise aucune écriture.
- Aucune migration Supabase hébergée n'a été créée ou exécutée. Aucun accès aux données hébergées, aucune modification de permissions/configuration, aucune mutation métier, aucune collecte UFCalendar réelle et aucune publication n'ont eu lieu.
- Le résolveur reste utilisé dans le rapport UFCalendar en mode simulation uniquement ; le raccordement à une persistance réelle et aux tables métier n'est pas réalisé.
- Les validations PostgreSQL portent sur une base 17 éphémère ; elles ne valident pas la Data API ni le comportement Supabase hébergé.
- **Point de reprise :** concevoir puis auditer le futur appel RPC et son contrat d'authentification, d'idempotence, de reprise et de permissions. Cette étape doit commencer en lecture seule. Toute migration, connexion RPC réelle ou écriture Supabase nécessitera une autorisation distincte.

---

## 63. PR #166 fusionnée — Phase 3 intégrée et contrôles post-fusion réussis (28 décembre 2026)

### Fusion vérifiée

- **[Fait vérifié]** La PR [#166](https://github.com/Snip693Zz/mma-agenda/pull/166), « test: add phase 3 resolution decision history », a été fusionnée par squash le 28 décembre 2026 à 01:21:40 UTC.
- Commit de fusion : `b3e9b876edcf5f59cd4466d44eba54642ae5cdd9`, parent : `f1d88b8f940e3f9b7d92624c3ddadf06962c293f`. La branche `main` a été vérifiée sur ce commit après la fusion.
- Tête finale de la PR avant fusion : `a5ba7515151df64ec788815e5a3430b328c4ec69`. Le code et les tests de la Phase 3 avaient été validés sur `7d1c6d29ac71eb814255f33cd2801f1ccd447c37`; les commits suivants de la PR étaient documentaires.
- La fusion a été autorisée explicitement par le propriétaire.

### Contrôles post-fusion

Tous les contrôles post-fusion vérifiés sur le commit `b3e9b876edcf5f59cd4466d44eba54642ae5cdd9` sont terminés avec succès :

- Tests : [run 52201660363](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201660363).
- Vérification navigateur de l'agenda : [run 52201660304](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201660304).
- Build, déploiement GitHub Pages et rapport de statut du build : [run 52201658513](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201658513). Les jobs `build`, `deploy` et `report-build-status` sont réussis.
- Les contrôles pré-fusion sur la tête code/tests avaient également réussi : collecteur / PostgreSQL 17 éphémère [run 52201033452](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201033452) et vérification générale [run 52201033469](https://github.com/Snip693Zz/mma-agenda/actions/runs/52201033469).

### Portée réelle et limites

- La Phase 3 est intégrée à `main`. Elle ajoute le candidat de modèle SQL d'historique append-only des décisions de résolution par entité canonique et champ, sa table de liaison vers les observations sélectionnées ou alternatives, ainsi que les vues privées de l'état courant.
- Les scripts PostgreSQL des Phases 1, 2 et 3 sont exécutés dans les tests CI sur PostgreSQL 17 éphémère. Les données utilisées sont synthétiques.
- **Aucune migration Supabase hébergée n'a été créée ou exécutée.** Aucune donnée, permission, politique, fonction ou configuration Supabase hébergée n'a été modifiée.
- Le résolveur Python n'est pas encore raccordé à une persistance réelle. Aucun connecteur, collecte réelle, nouvel appel UFCalendar, rapprochement d'identité métier ou publication n'a été effectué par la Phase 3.
- Les succès CI démontrent les contrôles exécutés sur le commit fusionné ; ils ne prouvent ni le comportement de la Data API Supabase, ni une intégration applicative de bout en bout, ni une publication métier.

### Point de reprise

- La PR #166 est fermée et fusionnée ; aucun travail n'y reste à intégrer.
- Les Phases 1 à 3 constituent des modèles candidats validés sur PostgreSQL 17 éphémère, pas une persistance de production.
- La prochaine étape éventuelle est de définir et auditer séparément le raccordement du résolveur et de son adaptateur à une persistance, en commençant en lecture seule et sans migration hébergée tant qu'une autorisation spécifique n'a pas été donnée.
- Aucune nouvelle mission technique, migration ou écriture Supabase n'est engagée par cette mise à jour documentaire.

---

## 62. Phase 3 — historique des décisions de résolution (28 décembre 2026)

### Autorisation et référence

- **[Décision du propriétaire]** Le passage à la Phase 3 est autorisé le 28 décembre 2026 : préparer l'historique des décisions de résolution champ par champ, les vues courantes privées et les tests PostgreSQL éphémères.
- Base de travail : `main` après fusion de la PR #165 au commit `f1d88b8f940e3f9b7d92624c3ddadf06962c293f`.
- Branche dédiée : `feat/resolution-decision-history-phase3-20261228`.
- **[État historique au moment de la rédaction initiale de cette section]** La PR [#166](https://github.com/Snip693Zz/mma-agenda/pull/166) était alors ouverte et non fusionnée ; la tête contrôlée à cette étape était `6f2c2449399101dddf0bf6d8688093ca75d64714`. La suite de son évolution, sa fusion et les contrôles post-fusion sont consignés dans la section 63 ci-dessus.
- Candidat SQL : `tests/postgres/resolution_decision_history.sql`, exécuté après les scripts des Phases 1 et 2 dans une base PostgreSQL 17 jetable.

### Périmètre du candidat

- `private.resolution_decisions` conserve une photographie append-only par entité canonique et champ : état, fiabilité, valeur résolue, codes de raison, version des règles, horodatage et décision remplacée.
- `private.resolution_decision_observations` relie une décision à plusieurs observations sélectionnées ou alternatives, avec un ordre déterministe. Ce modèle relationnel évite de limiter une décision à un seul identifiant d'observation ou à une liste JSON opaque.
- Une observation liée doit correspondre au même type d'entité et au même champ, et son identifiant fournisseur doit avoir une correspondance courante `verified` vers l'entité canonique. Le `local_entity_id` fourni par un collecteur n'est pas accepté comme preuve autonome.
- La valeur normalisée de chaque observation sélectionnée doit correspondre à la valeur copiée dans la décision. Les sources officielles et secondaires sont séparées par niveau de fiabilité.
- `CONFIRMED` exige au moins deux sources secondaires distinctes et une lignée `independent` prouvée pour le champ entre chaque paire de sources sélectionnées.
- Les chaînes de décisions doivent rester linéaires, sans racine concurrente ni successeur multiple.
- Les vues privées `current_resolution_decisions` et `current_resolution_decision_observations` exposent l'état courant sans modifier l'historique.

### Vérifications et limites

- **[Fait vérifié — succès CI]** Sur la tête `6f2c2449399101dddf0bf6d8688093ca75d64714`, le workflow collecteur [52196124640](https://github.com/Snip693Zz/mma-agenda/actions/runs/52196124640) et la vérification générale [52196124676](https://github.com/Snip693Zz/mma-agenda/actions/runs/52196124676) ont réussi. Le job PostgreSQL a exécuté successivement les scripts des Phases 1, 2 et 3 sur PostgreSQL 17 éphémère ; la sortie confirme explicitement « Phase 3 resolution decision history tests passed ». Les contrôles de contention et le publisher PFL ont également réussi.
- Les données du candidat sont exclusivement synthétiques ; aucun appel fournisseur ni aucune donnée métier réelle ne sont utilisés.
- Deux itérations CI intermédiaires ont révélé puis permis de corriger des erreurs dans les assertions d'accès privés et les délimiteurs de blocs SQL. La tête finale mentionnée ci-dessus est celle dont les contrôles sont tous réussis.
- Aucun fichier de migration Supabase n'est ajouté. Aucune écriture, lecture opérationnelle ou modification de configuration Supabase hébergée n'est réalisée.
- Le résolveur Python n'est pas encore raccordé à une persistance. Le candidat ne démontre ni intégration applicative de bout en bout ni publication.

### Critères d'arrêt

- Arrêter si une observation peut être rattachée à une entité canonique sans lien fournisseur courant vérifié.
- Arrêter si une décision sélectionne une observation incompatible avec sa valeur, son champ, son type d'entité ou sa fiabilité.
- Arrêter si `CONFIRMED` peut être obtenu sans indépendance prouvée et limitée au champ pour chaque paire de sources.
- Arrêter si une chaîne de décisions peut être modifiée, supprimée, tronquée ou bifurquer.
- Arrêter si les rôles publics accèdent au schéma privé ou si les droits de `service_role` dépassent lecture/insertion.
- Une réussite sur PostgreSQL éphémère ne vaut ni validation Data API Supabase ni autorisation de migration hébergée.

---

## 61. Phase 2 — identités canoniques et lignées de sources (27 décembre 2026)

### Autorisation et périmètre

- **[Décision du propriétaire]** Le passage à la Phase 2 a été autorisé le 27 décembre 2026 : préparer les identifiants canoniques, l'historique des correspondances externes et les lignées de sources, avec validation sur PostgreSQL éphémère.
- Base de travail : `main` après fusion de la PR #164 au commit `c5e4f0608ee2e84e4c1256958fa8549c808b2b76`.
- Branche dédiée : `feat/canonical-identities-source-lineages-phase2-20261227`.
- Candidat SQL : `tests/postgres/canonical_identity_lineage.sql`, exécuté après le script de phase 1 dans la même base PostgreSQL 17 jetable.
- Objets : `private.canonical_entities`, `private.identity_link_decisions`, `private.source_lineages`, et vues `private.current_identity_links` et `private.current_source_lineages`.
- Les décisions de correspondance et les lignées sont append-only ; une nouvelle décision référence celle qu'elle remplace. Une redirection fournisseur conserve l'identifiant source et sa cible sans fusionner automatiquement des identités canoniques.
- Les identités `verified` exigent une preuve positive. Une indépendance de sources doit être démontrée par champ ; `unknown` et `same_origin` ne valent jamais indépendance.
- Tests synthétiques exécutés : transitions candidate → verified, redirection fournisseur distincte, évolution de lignée unknown → independent, rejet des chaînes incohérentes, preuves insuffisantes, permissions et immutabilité. Deux tests couvrent les doublons racines avec `organization_scope` ou `field_path` à `NULL`.
- **[Fait vérifié]** La PR [#165](https://github.com/Snip693Zz/mma-agenda/pull/165) a été fusionnée le 27 décembre 2026 au commit `f1d88b8f940e3f9b7d92624c3ddadf06962c293f`.
- **[Fait vérifié]** Les contrôles post-fusion GitHub Actions ont réussi : agenda run [52180920181](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180920181), collecteur run [52180920209](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180920209), et déploiement Pages run [52180918728](https://github.com/Snip693Zz/mma-agenda/actions/runs/52180918728).
- Aucune collecte réelle, aucun nouvel appel UFCalendar, aucune fusion d'identité métier, aucune écriture Supabase hébergée, aucune migration et aucune publication n'ont été effectués par cette phase.

### Critères d'arrêt

- Arrêter si une identité peut être rapprochée par nom, slug, date, position ou paire de combattants sans preuve vérifiée.
- Arrêter si une redirection fournisseur entraîne une fusion locale automatique.
- Arrêter si une lignée `independent` n'est pas limitée à un champ et soutenue par une preuve explicite.
- Arrêter si une décision peut être modifiée/supprimée ou si les rôles publics accèdent au schéma privé.
- La réussite PostgreSQL éphémère ne vaut ni validation Data API Supabase ni autorisation de migration hébergée.

---

## 60. Phase 1 — validation du registre de collecte et d'observations (27 décembre 2026)

### Référence et autorisation

- **[Fait vérifié]** `main` est au commit `c5e4f0608ee2e84e4c1256958fa8549c808b2b76`, qui intègre la PR #164 (et donc la PR #163).
- **[Décision du propriétaire]** Le passage à la Phase 1 est autorisé le 27 décembre 2026 : tester le schéma minimal `source_collections` + `source_observations` sur PostgreSQL éphémère en CI.
- Cette autorisation ne couvre ni une migration Supabase hébergée, ni une écriture dans les projets Supabase, ni l'activation du projet de test, ni une publication.

### Périmètre préparé sur une branche dédiée

- Branche : `test/source-observation-registry-phase1-20261227`, créée depuis le commit `027de381b45ded50d2f7f65748fc55b92ec8c8df`.
- Le script candidat `tests/postgres/source_observation_registry.sql` crée uniquement les deux tables de phase 1 dans un schéma privé `private`, leurs index, les protections RLS/append-only et deux RPC contrôlées.
- La RPC d'écriture insère une collecte et ses observations dans une même transaction ; les répétitions identiques sont idempotentes et une réutilisation d'identifiant avec un contenu différent doit être rejetée.
- La RPC de lecture impose un filtre et une pagination bornée. Les RPC sont prévues en `SECURITY INVOKER`, avec `search_path` vide et exécution réservée à `service_role`.
- Le workflow `.github/workflows/collector-tests.yml` est étendu pour exécuter ce script dans une base PostgreSQL 17 jetable distincte de la base utilisée par les tests existants.
- **[Fait vérifié]** Tête code/test validée : `870f9ddb93b7feae79d535f442db15475163fd6c`. Le suivi documentaire a ensuite été ajouté au commit `501443488e2b4d0a72ce99f913ee05901b187d4e`. La PR [#164](https://github.com/Snip693Zz/mma-agenda/pull/164) a été fusionnée le 27 décembre 2026 ; commit de fusion `c5e4f0608ee2e84e4c1256958fa8549c808b2b76`.
- **[Fait vérifié]** Le workflow collecteur [52159798393](https://github.com/Snip693Zz/mma-agenda/actions/runs/52159798393) et la vérification générale [52159798410](https://github.com/Snip693Zz/mma-agenda/actions/runs/52159798410) sont terminés avec succès sur la tête code/test. Ils ont été rejoués avec succès après le suivi documentaire : [collecteur 52160059071](https://github.com/Snip693Zz/mma-agenda/actions/runs/52160059071) et [vérification générale 52160059106](https://github.com/Snip693Zz/mma-agenda/actions/runs/52160059106). Le nouveau test PostgreSQL du registre, les tests PostgreSQL PFL existants, la suite Python et les tests navigateur ont réussi.
- Trois runs intermédiaires ont échoué sur des défauts du script de test : configuration RLS du rôle de test, terminateur SQL, puis assertion de privilège inversée. Les trois corrections sont intégrées à la tête code/test validée.
- Les objets SQL et leurs tests sont intégrés à `main` et validés sur PostgreSQL 17 éphémère pour ce périmètre. Ils ne sont pas appliqués à Supabase hébergé.

### Vérifications attendues et limites

- Création des deux tables, contraintes JSON/types/états, index et FK restrictive.
- Insertion transactionnelle, rollback complet si une observation est invalide, idempotence stricte et rejet des identifiants réutilisés avec un contenu différent.
- Absence d'accès direct ou d'exécution RPC pour `anon` et `authenticated` ; privilèges minimaux pour `service_role`.
- Impossibilité de modifier, supprimer ou tronquer l'historique ; lecture filtrée et paginée.
- Aucun secret, aucune clé API, aucun appel UFCalendar, aucune connexion Supabase et aucune donnée de production dans ces tests.
- La réussite sur PostgreSQL éphémère ne vaut pas validation de la Data API Supabase ni autorisation de migration hébergée.

### Point de reprise

1. Phase 1 intégrée à `main` par la PR #164.
2. La Phase 2 poursuit la conception sur PostgreSQL éphémère, sans migration hébergée.

---

## 59. État de la PR #163 avant fusion — Phase 0 (27 décembre 2026)

### Référence et périmètre

- **Photographie historique avant fusion :** `main` était au commit `ccc0d3f48ce89006f53625e5125f346f1597c531`, après fusion de la PR #162.
- La PR [#163](https://github.com/Snip693Zz/mma-agenda/pull/163) est ouverte depuis la branche `fix/ufcalendar-contract-phase0-20261227`.
- Tête de PR vérifiée : `0ba371edd7e814d01e30c63c3c1e22d191b82552`, un commit au-dessus de `main`.
- Le changement applicatif porte sur cinq fichiers : l'adaptateur et le rapport UFCalendar, ainsi que trois modules de tests hors ligne. `docs/PROJECT_STATUS.md` et `docs/ROADMAP.md` sont également actualisés dans la PR.

### Corrections proposées dans la PR

1. L'enveloppe de collecte utilise désormais `counters` avec les compteurs `received`, `parsed`, `retained` et `rejected` ; le compteur complémentaire `field_observations` est conservé.
2. Les observations `field_value` et `entity_relation` exposent explicitement `local_entity_id: null` lorsqu'aucune identité locale vérifiée n'est fournie.
3. Les identifiants des relations `fighter-merged` incluent désormais le `collection_id`, afin de différencier deux exécutions du même changement fournisseur.
4. Tous les champs demandés figurent dans `field_coverage`. Sans valeur exploitable observée, leur état est `unknown`, avec une limite explicite et sans conclusion `not_provided`.

### Tests et CI

- La fixture réelle déjà archivée pour l'événement UFC 3554 et ses 13 combats est réutilisée hors ligne ; aucune nouvelle requête UFCalendar n'est effectuée.
- Les tests vérifient les compteurs, les clés nullable, les champs demandés sans observation et l'unicité des identifiants entre deux collectes.
- Tests UFCalendar hors ligne : [run 52157239408](https://github.com/Snip693Zz/mma-agenda/actions/runs/52157239408), terminé avec succès.
- Vérification générale : [run 52157239445](https://github.com/Snip693Zz/mma-agenda/actions/runs/52157239445), terminée avec succès : syntaxe, actionlint, 30 tests de contrôle des migrations, 15 tests du contrat commun et tests navigateur.
- Aucun fichier `collector/**` n'a été modifié ; le workflow de découverte avec requêtes HTTP n'a pas été déclenché.

### Sécurité et point de reprise

- Aucun nouvel appel UFCalendar, aucune écriture Supabase, aucune migration, aucun changement de secret/variable, aucune modification de donnée métier et aucune publication.
- La correction est validée par la CI sur la tête de PR, mais elle n'est pas encore intégrée à `main`.
- La PR #163 reste ouverte et non fusionnée. Toute fusion attend une autorisation distincte du propriétaire.
- Après intégration, la Phase 0 sera terminée ; la suite sera la validation d'un schéma candidat sur PostgreSQL éphémère, sans toucher à Supabase hébergé.

---

## 58. PR #161 fusionnée et conception de la persistance du résolveur — audit en lecture seule (27 décembre 2026)

### Fusion de la PR #161

- La PR [#161](https://github.com/Snip693Zz/mma-agenda/pull/161), « feat: raccorder les observations de champs UFCalendar au résolveur », a été fusionnée par squash le 27 décembre 2026 à 18:32:39 UTC.
- Commit de fusion : `27d849f90de4195f21171af8cc47029a10f3d4c4`. La tête testée avant fusion était `4944540e2124e9ddc28bc9459d9960aeb6e492e5`; la base était `63df441d4816d2085ab174f29be4f1ff36c2aa1e`.
- GitHub confirme la PR fermée et fusionnée et la branche `main` positionnée sur le commit de fusion.
- Contrôles sur la tête finale avant fusion : [tests UFCalendar 52151624538](https://github.com/Snip693Zz/mma-agenda/actions/runs/52151624538) et [vérification générale 52151624516](https://github.com/Snip693Zz/mma-agenda/actions/runs/52151624516) réussis. La branche finale ne comportait plus que des changements documentaires après la tête ayant validé 60 tests UFCalendar hors ligne.
- Le déploiement GitHub Pages post-fusion [52153031476](https://github.com/Snip693Zz/mma-agenda/actions/runs/52153031476) avait démarré sur le commit de fusion ; son état était encore `in_progress` au dernier contrôle effectué dans cette mission. Ne pas le déclarer réussi sans vérification ultérieure.

### Audit Supabase en lecture seule

- Projet de production `mma-agenda` : `ACTIVE_HEALTHY`, PostgreSQL 17.11.0.018, région `eu-central-1`.
- Projet `mma-agenda-test` : `INACTIVE`, PostgreSQL 17.12.0.002. Il ne constitue pas un environnement de test actif utilisable à cette date.
- L'historique de production contient **36 migrations**.
- Le schéma `public` contient **13 tables**, toutes avec RLS activé : `events` (19 lignes), `event_cards` (36), `fights` (188), `fighters` (89), `ingest_runs` (345), `proposals` (403), `proposal_decisions` (141), `publication_log` (109) et cinq tables de politiques.
- Aucun schéma métier `private` ou `internal`, aucune table de collections, d'observations, d'identités canoniques, de lignées ou de décisions du résolveur n'a été trouvé.
- Les clés actuelles des tables métier ne permettent pas un rapprochement transversal sûr : `event_cards` utilise `(event_id, position)`, `fights` utilise `(event_id, card_position, position)`, et `fighters` utilise le nom comme clé primaire.
- `ingest_runs` ne représente pas une enveloppe complète de collecte conforme au contrat commun. `proposals` est un mécanisme de workflow mutable et lié à la publication ; les tables de décisions et de journal de publication dépendent des propositions. **Ne pas réutiliser ces tables comme registre immuable d'observations.**
- Le code actuel accède à Supabase via le client Python et l'API REST avec le rôle backend `service_role`. Un schéma privé non exposé à la Data API ne sera donc pas directement accessible par les appels de table actuels ; la conception proposée prévoit une fonction RPC publique très restreinte comme porte d'entrée, sans exposer les tables privées.
- Contrôle des fonctions : `public.record_ufc_report_v1(jsonb)` suit le modèle `SECURITY INVOKER` et est exécutable par `service_role` uniquement. À l'inverse, `public.pfl_reconciliation_reports_v1()` est `SECURITY DEFINER` et exécutable par `anon` et `authenticated` ; son comportement observé dans l'audit précédent est en lecture seule. Ce constat ne suffit pas à qualifier une faille.
- `public.record_update_event_report_v1(jsonb)` est `SECURITY INVOKER`, mais son droit `EXECUTE` est accordé par défaut à `PUBLIC` (donc également à `anon` et `authenticated`). Son corps lit `create_event_policy` puis écrit dans `ingest_runs` et `proposals`. Les contrôles de privilèges confirment qu'`anon` et `authenticated` n'ont actuellement ni le droit `SELECT` sur cette table de politique, ni les droits `INSERT` sur `ingest_runs` et `proposals` ; aucun appel réussi sous ces rôles n'a été démontré. Il s'agit d'un droit d'exécution trop large à réexaminer séparément, pas d'une faille confirmée. Aucune permission n'a été modifiée pendant cet audit.
- Pour le nouveau registre, ne pas reprendre les ACL publiques par défaut : chaque RPC devra avoir ses droits `EXECUTE` explicitement révoqués à `PUBLIC`, `anon` et `authenticated`, puis accordés uniquement à `service_role`.
- Aucune donnée, permission, configuration, migration ou politique n'a été modifiée. Aucun projet n'a été activé ou créé.

### Écarts du contrat à résoudre avant toute persistance

Une revue ciblée du code fusionné sur `main` a relevé des différences entre la sortie du pilote UFCalendar et les attentes du contrat commun :

1. L'enveloppe du rapport UFCalendar utilise la clé `counts`, tandis que les fixtures de validation du contrat commun exigent `counters`.
2. Les observations produites par l'adaptateur ne matérialisent pas explicitement `local_entity_id: null`, alors que le contrat et ses tests exigent la présence de cette clé, même lorsqu'aucune identité locale n'est connue.
3. Les identifiants des observations de relation `fighter-merged` ne comprennent pas actuellement l'identifiant de collecte ; leur unicité entre plusieurs exécutions doit être garantie avant stockage global.
4. Le rapport déclare une liste de champs demandés, mais son objet `field_coverage` est construit à partir des seuls champs observés. Les champs demandés sans valeur observée doivent rester explicitement inconnus ou limités, sans être assimilés à `not_provided`.

Ces écarts ne signifient pas que les tests de la PR #161 ont échoué : ils indiquent que les tests de flux du pilote et les fixtures du contrat commun ne vérifient pas encore intégralement le même objet de collecte. La première sous-étape devra harmoniser ce contrat et ajouter une validation directe du rapport UFCalendar.

### Conception de persistance proposée

La proposition détaillée figure dans `ARCHITECTURE_COMMUNE.md`, section 19. Elle n'est pas encore une autorisation de migration ou d'écriture.

- Phase 0 : aligner le pilote et les fixtures sur le contrat versionné, puis ajouter une validation stricte de chaque enveloppe et observation.
- Phase 1 : créer dans un schéma privé deux registres append-only : `source_collections` et `source_observations`. Conserver les enveloppes et observations brutes/normalisées sans les mélanger aux propositions de publication.
- Phase 2 : ajouter les identifiants canoniques, les décisions de correspondance des identifiants externes et les relations de lignée entre sources. Aucune correspondance par nom, position ou paire de combattants.
- Phase 3 : enregistrer les décisions de résolution champ par champ et exposer l'état courant par des vues de lecture, sans écraser l'historique.
- Le chemin d'écriture envisagé est une fonction RPC `SECURITY INVOKER` exposée dans `public`, exécutable par `service_role` seulement, qui insère de façon transactionnelle dans les tables privées. Aucun accès direct Data API aux tables privées n'est prévu.
- Le projet Supabase de test étant inactif, les premières validations SQL devront utiliser une base PostgreSQL éphémère en CI ou un environnement de test gratuit, actif et isolé dont l'existence aura été vérifiée. Aucune branche Supabase payante ou activation n'est présumée.

### Périmètre et point de reprise

- La fusion #161 raccorde les observations de champs au résolveur dans le rapport UFCalendar, en simulation. Elle ne livre aucune persistance, aucune mutation locale, aucune migration, aucune écriture Supabase et aucune publication secondaire.
- Aucun nouvel appel UFCalendar n'a été effectué pendant cette mission.
- La prochaine tâche technique est la correction du contrat de sortie UFCalendar et ses tests hors ligne, puis la validation d'un schéma SQL candidat sur PostgreSQL éphémère. La production Supabase reste hors périmètre.
- La proposition de section 19 doit être revue avant toute implémentation ; chaque migration et chaque écriture hébergée nécessitera une autorisation explicite distincte.

---

## 57. Raccordement des observations de valeurs de champs UFCalendar au résolveur — état avant fusion (27 décembre 2026)

### Référence et objectif

- Base de travail : `main` au commit `63df441d4816d2085ab174f29be4f1ff36c2aa1e`, après fusion de la PR #160.
- PR [#161](https://github.com/Snip693Zz/mma-agenda/pull/161), branche `feat/ufcalendar-field-resolver-20261227`, créée depuis ce commit. Elle reste ouverte et non fusionnée.
- Objectif : produire, à partir des événements et cartes déjà collectés par le pilote UFCalendar, les observations communes de valeurs de champs, puis exécuter le résolveur en mode `simulation_only`.

### Périmètre de l'implémentation proposée

- `sources/ufcalendar/adapter.py` construit des observations secondaires pour le titre, la date et la discipline de l'événement, puis pour la discipline, les deux noms de combattants, la catégorie, le nombre de rounds, l'ordre, la section et le statut de chaque combat.
- Seules les valeurs présentes et normalisées sont émises. Les champs absents ou non normalisables ne sont pas convertis en `explicit_null` et ne sont pas soumis comme valeurs résolues.
- `sources/ufcalendar/report.py` construit une enveloppe de collecte commune par exécution, avec horodatages, compteurs, pagination, erreurs, couverture partielle et preuves localisables par champ. Les observations partagent l'identifiant unique de cette exécution ; leurs identifiants propres sont uniques. Le rapport expose `ufcalendar.field_collections`, `ufcalendar.field_observations`, `ufcalendar.field_resolution` et les résultats par groupe d'événement. Les chemins de champs pointent vers les clés réelles lues par l'adaptateur ; les tests sur fixture conservent les localisateurs du rapport archivé.
- `sources/ufcalendar/run.py` réutilise le même horodatage UTC pour la génération du rapport et `observed_at` des observations.
- Les relations d'identité conservent leur résolution distincte dans `entity_relation_resolution`. Aucune correspondance locale n'est ajoutée.

### Tests et validations

- Un test hors ligne construit le rapport depuis la fixture existante issue de l'artifact UFCalendar réel du 26 décembre : 1 événement, 13 combats et 107 champs. Il vérifie leur passage dans le constructeur du rapport et le résolveur.
- Le test de flux du pilote vérifie également que le rapport produit bien des observations de champs et une résolution sans effet de bord.
- Une revue sémantique a corrigé la conformité à la section 17 du contrat commun : une seule enveloppe par exécution, identifiant de collecte réellement partagé, identifiants d'observation uniques, horodatages, compteurs cohérents, couverture explicitement partielle, limitations et preuves localisables. Les chemins source sont conservés à partir des champs lus par l'adaptateur ; la fixture historique conserve ses propres localisateurs d'artifact.
- CI finale sur la tête `e4dadfafc91ca5d41a8863399d8aca7b91d4dbaf` : [run tests 52151056390](https://github.com/Snip693Zz/mma-agenda/actions/runs/52151056390) réussi avec **60 tests UFCalendar hors ligne** ; [run général 52151056414](https://github.com/Snip693Zz/mma-agenda/actions/runs/52151056414) réussi avec syntaxe, actionlint, 30 tests de contrôle des migrations Supabase, 15 tests du contrat commun et 8 tests navigateur.
- Aucun nouvel appel UFCalendar, aucune écriture Supabase, migration, publication métier, fusion d'identité locale ou modification de `collector/**`.
- `AI_CONTEXT.md` n'est pas modifié : cette étape ne crée pas de règle durable nouvelle.

### Point de reprise

- La PR [#161](https://github.com/Snip693Zz/mma-agenda/pull/161) reste ouverte et non fusionnée ; les contrôles CI finaux sur sa tête actuelle sont réussis.
- Ne pas fusionner la PR sans autorisation explicite distincte.
- L'inventaire des fixtures UFCalendar ne contient pas de second échantillon complet événement/carte : l'autre fixture réelle couvre une fusion d'identité de combattant, pas une deuxième carte. Aucun nouvel appel fournisseur n'est prévu pour compenser cette limite. Après revue et fusion autorisée de la PR #161, la prochaine mission sera la conception de la persistance, sans présumer que Supabase de test est actif.

---
## 56. Raccordement du résolveur commun aux relations UFCalendar dans le rapport pilote — PR #160 fusionnée (27 décembre 2026)

### Référence GitHub et objectif

- `main` avant la PR #160 : `c275d2d5eb7c07af74f40700eedc1b4926e1eaf4`. Après fusion de la PR #160, `main` est au commit `63df441d4816d2085ab174f29be4f1ff36c2aa1e`.
- La PR [#159](https://github.com/Snip693Zz/mma-agenda/pull/159) a été fusionnée par squash le 27 décembre 2026 à 15:20:14 UTC. Le commit de fusion est `c275d2d5eb7c07af74f40700eedc1b4926e1eaf4`.
- Le déploiement GitHub Pages post-fusion [52129227858](https://github.com/Snip693Zz/mma-agenda/actions/runs/52129227858) s'est terminé avec succès (build Jekyll et publication Pages).
- Objectif de la PR [#160](https://github.com/Snip693Zz/mma-agenda/pull/160) : faire exécuter au rapport UFCalendar le résolveur commun sur les seules observations `entity_relation`, puis exposer les résultats de manière lisible, sans persistance. La PR a été fusionnée par squash le 27 décembre 2026 ; son commit est `63df441d4816d2085ab174f29be4f1ff36c2aa1e`.

### Implémentation préparée

- Branche : `feat/ufcalendar-resolver-report-20261227`, créée depuis `c275d2d`.
- Commit de code initial : `2812995149be23b099a655db3cfc90e0c53b592c`.
- `sources/ufcalendar/report.py` appelle `resolve_observations([], entity_relation_observations)` pendant la construction du rapport. Le résolveur traite donc les relations réelles produites par l'adaptateur ; les observations de valeurs de champs ne sont volontairement pas encore raccordées à ce passage.
- Le rapport global expose le résultat complet dans `ufcalendar.entity_relation_resolution` ; chaque relation rattachée à un groupe d'événement comporte également son résultat de résolution.
- Les observations brutes restent conservées séparément, avec leur provenance, preuve, identifiants fournisseur et horodatage.
- Les statuts du résolveur (redirection enregistrée, cycle ambigu, conflit ambigu) sont exposés. Aucune identité locale n'est fusionnée et aucune mutation automatique n'est exécutée.

### Tests ajoutés ou étendus

- Le test de flux du pilote vérifie le passage automatique de la relation jusqu'au rapport et son statut `redirect_recorded`.
- Le test sur la projection réelle UFCalendar `314521 → 33100` vérifie maintenant le résultat intégré par le constructeur réel du rapport, pas seulement un appel isolé au résolveur.
- Un nouveau test hors ligne vérifie l'exposition d'une redirection simple, d'un cycle et de cibles contradictoires.
- Validations CI finales sur la tête `7b1dfdd6c0771b683c5a8e0be34f1f5effc5a46e` : le workflow [52129941593](https://github.com/Snip693Zz/mma-agenda/actions/runs/52129941593) a réussi avec **59 tests UFCalendar hors ligne** ; le workflow [52129941563](https://github.com/Snip693Zz/mma-agenda/actions/runs/52129941563) a réussi avec syntaxe, actionlint, 30 tests de contrôle des migrations Supabase, 15 tests du contrat commun et 8 tests navigateur.

### Périmètre et garde-fous

- Seuls `sources/ufcalendar/report.py` et les tests UFCalendar sont modifiés côté code ; aucun fichier `collector/**`, collecteur officiel, workflow ou configuration n'est touché.
- Aucun nouvel appel UFCalendar : les tests réutilisent la fixture minimisée existante et des cas synthétiques.
- Aucun accès ou changement Supabase, aucune migration, aucune publication, aucune écriture de données et aucune fusion locale.
- Le rapport reste manuel et en lecture seule. La résolution des relations est un diagnostic explicable, pas un registre d'identité persistant.
- Déploiement GitHub Pages post-fusion [52146104947](https://github.com/Snip693Zz/mma-agenda/actions/runs/52146104947) terminé avec succès le 27 décembre 2026.
- `AI_CONTEXT.md` n'est pas modifié : aucune nouvelle règle durable n'est introduite par cette étape.

---

## 55. Émission opérationnelle des relations d'identité UFCalendar dans le rapport pilote — PR #159 (27 décembre 2026)

### Source réelle disponible et limites de la preuve

- Le rapport UFCalendar existant, artifact `rapport-ufcalendar` du run [51900263247](https://github.com/Snip693Zz/mma-agenda/actions/runs/51900263247), contient une fusion réelle pour l'événement UFC « UFC Fight Night: Salkilld vs Saint Denis », identifiant fournisseur événement `3541`.
- L'entrée est située dans le rapport à `$.events[3].ufcalendar_changes[0].entries[0]`. Elle indique `kind=fighter-merged`, `change_id=2422`, `observed_at=2026-12-22T18:40:06.854Z`, `fight_id=95694`, et la redirection combattant `314521` → `33100` (slugs `preston-la-grange` → `preston-lagrange`).
- **Limite importante :** l'artifact conserve une projection compacte du changement dans le rapport, pas la réponse HTTP brute intégrale. La fixture de test doit donc être explicitement qualifiée de projection issue du rapport ; elle ne doit pas être présentée comme une capture brute de l'API.
- Le champ `before` ne contient que `fight_id=95694`. L'identifiant source `314521` et la cible `33100` sont présents dans `after`. Aucun identifiant local de combattant n'est fourni.

### Adaptateur, collecteur et rapport — implémentation sur la tête de PR #159

- `sources/ufcalendar/adapter.py::summarize_changes` sait analyser une entrée fournisseur `fighter-merged`, vérifier l'admissibilité de l'organisation et produire une table de redirections fournisseur (`fighter_merges`). Il conserve également l'identifiant de changement, l'horodatage et les éléments compacts `before/after` dans le résumé d'événement.
- **Implémentation sur la tête de PR #159 :** `adapter.build_relation_observations()` transforme maintenant les entrées `fighter-merged` admissibles en observations communes `entity_relation` (`fighter.identity_redirect`). Le collecteur `run.py` appelle directement cette fonction et `report.py` expose les observations dans `ufcalendar.entity_relation_observations` ainsi que dans chaque groupe d'événement concerné (`ufcalendar_entity_relations`). Il n'existe plus de pont de conversion réservé au test.
- Le contrat commun et le résolveur acceptent déjà ce type d'observation et savent la signaler sans fusionner automatiquement des identités locales.

### PR #159 et validations CI

- PR [#159](https://github.com/Snip693Zz/mma-agenda/pull/159), fusionnée par squash le 27 décembre 2026 à 15:20:14 UTC au commit `c275d2d5eb7c07af74f40700eedc1b4926e1eaf4`. La tête finale testée avant fusion était `03010d9c0d381e018c2189e5cc00ccdbbeefec64`.
- Périmètre initial étendu après autorisation du propriétaire : fixture réduite issue du rapport existant, émission `entity_relation` par l'adaptateur réel, propagation par le collecteur et le rapport, puis exécution du vrai résolveur hors ligne.
- Vérifications réussies sur la tête finale `dc0624b8` : conservation de l'identifiant de changement `2422`, de l'événement `3541`, du combat `95694`, des identifiants source/cible `314521` et `33100`, de l'horodatage et de la preuve ; émission directe par l'adaptateur ; propagation dans le rapport ; résultat `redirect_recorded` ; aucune fusion ou mutation locale automatique.
- Un test de garde supplémentaire vérifie le rejet des événements absents, organisations non admissibles, identifiants de changement invalides, redirections identiques, horodatages invalides et entrées malformées.
- Le workflow final [52128513347](https://github.com/Snip693Zz/mma-agenda/actions/runs/52128513347), « Tests hors ligne du pilote UFCalendar », a réussi : **56 tests exécutés, aucun échec**.
- Le workflow final [52128513296](https://github.com/Snip693Zz/mma-agenda/actions/runs/52128513296), « Vérifier l'agenda », a réussi : syntaxe, actionlint, 30 tests de contrôle des migrations Supabase, 15 tests du contrat commun et **8 tests navigateur** réussis. Après fusion, le déploiement Pages [52129227858](https://github.com/Snip693Zz/mma-agenda/actions/runs/52129227858) a également réussi.
- Les workflows déclenchés par la PR sont `ufcalendar-tests.yml` (tests du dossier `sources/ufcalendar/**`) et `verify.yml` (contrôles généraux sur PR). Aucun fichier `collector/**` ni workflow n'est modifié ; `discovery-dry-run.yml` n'a pas été déclenché par cette branche.

### Sécurité et limites

- Aucun nouvel appel UFCalendar : réutilisation exclusive de l'artifact existant.
- Aucun accès ou changement Supabase, aucune migration, aucune publication, aucun secret ou paramètre de production modifié.
- Le code modifié est limité à l'adaptateur UFCalendar et au collecteur/rapport du pilote UFCalendar ; aucun autre collecteur officiel ni workflow n'est modifié.
- Le pilote reste en rapport seul : aucune écriture Supabase, persistance métier, migration, publication ou fusion locale n'est réalisée. La production de l'observation est désormais réelle dans le rapport. Le raccordement au résolveur dans le rapport pilote est préparé séparément par la PR #160 ; la résolution persistante reste un chantier distinct.

---

## 54. Vérifié — extension du test réel UFCalendar aux 13 combats (PR #158, 27 décembre 2026)

### Référence GitHub et périmètre
- `main` avant fusion : `cbedf37916e407924a00e7f31c7b2496e3adca83` ; `main` après fusion : `666820761a0a6cfd9d496689db1bba1836dd0831`.
- La PR [#158](https://github.com/Snip693Zz/mma-agenda/pull/158), « test: étendre le résolveur UFCalendar aux 13 combats réels », a été fusionnée par squash le 27 décembre 2026 à 14:55:45 UTC. Elle n'est donc plus une PR ouverte.
- Branche : `test/ufcalendar-13-bout-resolver-20261227`. Tête vérifiée après correction du test : `7d72930c00a880c0c32be9703c25cf66151c63cf`.
- Deux fichiers de test sont modifiés : la fixture réelle et `sources/ufcalendar/tests/test_real_resolver_fixture.py`. Aucun code de production ni workflow n'est modifié.

### Échantillon et validations
- La fixture est dérivée de l'artefact UFCalendar `rapport-ufcalendar`, run [51900263247](https://github.com/Snip693Zz/mma-agenda/actions/runs/51900263247), pour l'événement UFC `3554` (Rodriguez vs Garcia).
- Elle couvre les **13 identifiants de combats distincts**, les 26 identifiants de combattants et **107 observations de champs** : trois champs événement et huit champs par combat (discipline, deux noms de combattants, catégorie de poids, rounds prévus, ordre, section et statut).
- Le test exécute directement `collector/multisource_resolver.py` en simulation hors ligne. Il vérifie l'unicité des observations, la résolution de tous les champs, la fiabilité secondaire/non officielle, la qualification MMA de chaque combat, l'absence de correspondance avec une identité locale non prouvée et la visibilité événement fondée sur le titre et la date.
- Le premier lancement CI a révélé une erreur dans le test lui-même : le rapport de résolution n'expose pas directement `external_id` à la racine des résultats de champ. Le test a été corrigé pour regrouper les résultats à partir du `source_record_id` des observations sélectionnées ; aucun changement du résolveur n'a été nécessaire.

### Contrôles CI avant fusion
- Le workflow [52120840714](https://github.com/Snip693Zz/mma-agenda/actions/runs/52120840714), « Tests hors ligne du pilote UFCalendar », est terminé avec succès : **53 tests exécutés, aucun échec**, dont le nouveau test couvrant les 13 combats.
- Le workflow [52120840816](https://github.com/Snip693Zz/mma-agenda/actions/runs/52120840816), « Vérifier l'agenda », est terminé avec succès : actionlint, syntaxe, 30 tests de contrôle des migrations Supabase, 15 tests du contrat commun et **8 tests navigateur** réussis.
- Ces contrôles valident la tête de PR `7d72930c00a880c0c32be9703c25cf66151c63cf` avant fusion. Après fusion, le workflow GitHub Pages [52126172318](https://github.com/Snip693Zz/mma-agenda/actions/runs/52126172318) a réussi (build Jekyll, publication Pages et rapport). Ce succès Pages ne constitue pas une nouvelle validation du code applicatif.

### Portée, sécurité et limites
- Aucun nouvel appel UFCalendar n'a été effectué ; l'artefact déjà téléchargé a été réutilisé. La CI bloque le réseau dans les tests UFCalendar.
- Aucun accès ou écriture Supabase, aucune migration, aucune publication, aucun secret ou paramètre de production modifié.
- Le résolveur reste expérimental et non raccordé aux collecteurs de production, à un registre persistant, à Supabase ou à la publication.
- Cette validation couvre les 13 combats et les huit champs retenus de l'événement 3554, à partir du rapport daté du 26 décembre. Elle ne prouve pas l'exhaustivité de la carte au-delà de cet échantillon, le traitement des changements historiques, les fusions/remplacements réels de combattants, ni un fonctionnement de bout en bout en production.

### Point de reprise
1. Le test réel réduit d'un combat de la PR #156 a été étendu aux 13 combats par la PR #158, fusionnée sur `main` au commit `666820761a0a6cfd9d496689db1bba1836dd0831`.
2. La fusion #158 est intégrée à `main` ; conserver la distinction entre validation hors ligne et raccordement opérationnel.
3. Prochaine validation utile : traiter d'autres cas déjà documentés (changements, remplacements/fusions d'identités et discipline inconnue ou contradictoire) avec des fixtures réelles minimisées, sans nouvel appel fournisseur si les données disponibles suffisent.
4. Le raccordement des collecteurs, la persistance, toute migration, écriture Supabase ou publication restent des chantiers distincts nécessitant conception, tests et autorisation explicite.

---

## 53. Vérifié — validation du résolveur sur un échantillon réel UFCalendar et fusion de la PR #156 (27 décembre 2026)

### Référence GitHub et fusion
- **Référence `main` après fusion de la PR #156 :** `12631de4d3fd1c7d005272d6c0eb24688862fb10`.
- La PR [#156](https://github.com/Snip693Zz/mma-agenda/pull/156), « test: exécuter le résolveur sur un échantillon UFCalendar réel », a été fusionnée par squash le 27 décembre 2026 à 13:56:49 UTC.
- **Commit de fusion :** `12631de4d3fd1c7d005272d6c0eb24688862fb10`. GitHub confirme que la PR est fermée et fusionnée et que `main` pointe sur ce commit.
- La PR ajoute deux fichiers de test : `sources/ufcalendar/tests/fixtures/ufcalendar_real_resolver_sample.json` et `sources/ufcalendar/tests/test_real_resolver_fixture.py`. Aucun fichier de production n'a été modifié.

### Ce que valide le test réel
- La fixture est dérivée du rapport UFCalendar réel `rapport-ufcalendar` du workflow [51900263247](https://github.com/Snip693Zz/mma-agenda/actions/runs/51900263247), relatif à l'événement UFC `3554` (Rodriguez vs Garcia).
- Le test importe et exécute directement `collector/multisource_resolver.py` avec une observation réelle réduite (un événement et un combat), une configuration explicite d'éligibilité des sources et un registre de confiance. Il ne contourne pas le moteur par une résolution synthétique simplifiée.
- Le test vérifie notamment la simulation sans effet de bord, la résolution des champs représentés, la qualification secondaire/non officielle, la discipline MMA, l'exploitabilité du titre et de la date, ainsi que l'absence de rapprochement automatique avec une identité locale non établie.
- Le rapport réel antérieur portait sur une carte de 13 combats. **Le test du résolveur intégré dans #156 n'exécute toutefois qu'un échantillon réduit d'un combat** ; il ne valide pas les 13 combats individuellement dans le moteur.

### Vérifications CI avant fusion
- Le workflow [52116601928](https://github.com/Snip693Zz/mma-agenda/actions/runs/52116601928), « Tests hors ligne du pilote UFCalendar », s'est terminé avec succès : **53 tests exécutés, aucun échec**, dont le nouveau test sur l'échantillon réel.
- Le workflow [52116601829](https://github.com/Snip693Zz/mma-agenda/actions/runs/52116601829), « Vérifier l'agenda », s'est terminé avec succès. Les contrôles de syntaxe, actionlint, migrations Supabase, contrat commun des observations et tests navigateur ont réussi ; l'étape de téléversement d'artifact a été ignorée et n'était pas bloquante.
- Ces deux workflows ont validé la tête de PR avant sa fusion. Aucun contrôle post-fusion distinct n'est affirmé ici.

### Périmètre et limites
- La PR #156 est strictement un ajout de fixture et de test hors ligne. Aucun appel UFCalendar supplémentaire, aucune lecture ou écriture Supabase, aucune migration, aucune publication et aucun changement de workflow ou de configuration n'ont été effectués.
- Le résolveur reste **expérimental et non raccordé** aux collecteurs de production, à un registre persistant, à Supabase ou à la publication.
- Cette validation prouve que le moteur peut traiter cet échantillon réel réduit dans le cadre du test ; elle ne prouve ni la compatibilité avec toutes les organisations/champs UFCalendar, ni une résolution complète de cartes, ni le fonctionnement opérationnel de bout en bout.

### Point de reprise
1. **Étape 5 — correction et renforcement hors ligne : terminée par la PR #154.**
2. **Première validation du moteur sur un échantillon fournisseur réel : terminée par la PR #156**, sur un événement et un combat réduits, sans réseau ni effet de bord pendant la CI.
3. **Prochaine étape proposée :** étendre prudemment la validation hors ligne à d'autres cas réels représentatifs (plusieurs combats, changements, identités et disciplines), à partir d'échantillons autorisés et minimisés. Respecter le quota UFCalendar ; ne pas multiplier les appels fournisseur sans nécessité.
4. Le raccordement des collecteurs, la persistance, toute migration, écriture Supabase ou publication restent des chantiers distincts nécessitant conception, tests et autorisation explicite.

---

## 52. Vérifié — sécurisation hors ligne du résolveur et fusion de la PR #154 (27 décembre 2026)

### Référence GitHub et fusion
- **Référence `main` après fusion :** `2e0e1bce3da629f001e2c0a11121ef5a575c265a`.
- La PR [#154](https://github.com/Snip693Zz/mma-agenda/pull/154), « sécuriser le résolveur multi-source hors ligne », a été fusionnée par squash le 27 décembre 2026.
- **Commit de fusion :** `2e0e1bce3da629f001e2c0a11121ef5a575c265a`. La PR est fermée et marquée comme fusionnée.
- Deux fichiers de code ont été modifiés : `collector/multisource_resolver.py` et `collector/test_multisource_resolver.py`. Le fichier de tests contient désormais 72 fonctions de test, contre 61 avant cette correction.

### Corrections intégrées
- Exiger une portée explicite par organisation et champ pour l'admissibilité des sources et la couverture officielle.
- Vérifier le type officiel d'une collecte avec le registre de confiance, ainsi que l'organisation et les champs autorisés.
- Exiger une preuve de réponse localisable pour déclarer un champ officiellement absent.
- Empêcher qu'une observation de repli non sélectionnée transforme une discipline conflictuelle ou inconnue en MMA.
- Bloquer les champs affectés par des redirections d'identité contradictoires ou cycliques, y compris les chaînes qui aboutissent à un cycle.
- Isoler et signaler les entrées malformées, détecter les identifiants d'observation dupliqués et renforcer le déterminisme, notamment par permutation de l'ordre des observations.
- Accepter une preuve d'indépendance sans horodatage lorsque celui-ci est inconnu, tout en validant un horodatage lorsqu'il est fourni.

### Vérifications CI
- Les quatre contrôles CI de la tête finale de PR #154 ont réussi : modules Python du collecteur, régressions du sélecteur PFL, tests PFL isolés et vérification de l'agenda.
- La suite Python du collecteur a donc validé le résolveur sur la tête de PR ; les 72 tests du fichier dédié sont inclus dans cette suite.
- Ces contrôles CI ne constituent pas une validation sur des données fournisseur réelles et ne prouvent pas le raccordement opérationnel du résolveur.

### Incident de déclenchement automatique — clôturé
- Les commits de la branche ont déclenché automatiquement le workflow `discovery-dry-run.yml`, qui a effectué des requêtes HTTP GET de lecture vers les sources UFC, PFL, ARES et Hexagone MMA. Ce déclenchement n'avait pas été anticipé dans le périmètre initial.
- Le contrôle final a confirmé 22 exécutions terminées : 12 succès, 10 échecs et aucune exécution encore active.
- Les échecs concernaient ces inspections de découverte, pas les quatre contrôles CI de la PR. Le workflow inspecté indique `database_writes=False` et n'appelle pas Supabase. Aucun changement de données Supabase lié à ces exécutions n'a été constaté.
- L'incident est clos. Aucun nouveau commit n'a été poussé sur la branche après sa découverte. Pour les prochaines branches, vérifier les déclencheurs et filtres de chemins avant toute écriture GitHub.

### Périmètre et limites
- La PR #154 n'a modifié que le moteur expérimental et son fichier de tests. Aucun collecteur de production, workflow, secret, variable, schéma, migration, permission ou donnée Supabase n'a été modifié.
- Aucun appel UFCalendar, aucun échantillon réel fournisseur, aucune connexion/écriture Supabase et aucune publication n'ont été effectués dans cette mission.
- Le résolveur reste **expérimental et hors ligne**. Il n'est raccordé ni aux collecteurs, ni à un registre persistant, ni à Supabase, ni à la publication. La correction des défauts de la première version ne constitue pas une preuve de fonctionnement de bout en bout.
- La vérification des exécutions de type `push` pour le commit de fusion n'a retourné aucun run. Cela ne remplace pas un contrôle exhaustif de tous les déclencheurs possibles.

### Point de reprise
1. **Étape 1 — audit transversal : terminée.**
2. **Étape 2 — contrat commun d'observation : intégré**, statut `1.0-draft`, fixtures et tests synthétiques.
3. **Étape 3 — conception du résolveur : validée**, documentée dans `ARCHITECTURE_COMMUNE.md`, section 18.
4. **Étape 4 — audit de la première implémentation : terminé**, constats consignés dans l'audit préalable.
5. **Étape 5 — correction et renforcement hors ligne : terminée par la PR #154.**
6. **Prochaine étape proposée : validation contrôlée sur un petit échantillon réel**, après définition précise du fournisseur, des champs et du quota/coût éventuel, puis autorisation distincte. Le pilote UFCalendar doit rester en mode rapport seul. Aucune intégration, persistance, migration, écriture ou publication n'est autorisée par la fusion de #154.
7. Avant tout raccordement, définir séparément la configuration de confiance réelle (organisation × champ × source) et vérifier que les contrats de données fournisseur correspondent aux hypothèses des tests.

---

## 51. Vérifié — fusion du résolveur expérimental et stabilisation du rafraîchissement quotidien (27 décembre 2026)

### Référence GitHub
- **Référence vérifiée :** `main` au commit `499e43faf4a7c20ad6c634d0051725db3c4ac715`, après fusion de la PR [#152](https://github.com/Snip693Zz/mma-agenda/pull/152).
- La PR [#151](https://github.com/Snip693Zz/mma-agenda/pull/151) a intégré le premier moteur de résolution multi-sources hors ligne. Commit de fusion : `a4ed7247988ccee63d44706a8fc37495efb129fe`.
- La PR [#152](https://github.com/Snip693Zz/mma-agenda/pull/152) a isolé les erreurs PFL du statut global du rafraîchissement quotidien. Commit de fusion : `499e43faf4a7c20ad6c634d0051725db3c4ac715`.
- Aucune PR ouverte n'a été retournée par la recherche GitHub lors de cette actualisation.

### PR #151 — première implémentation expérimentale du résolveur
**Faits vérifiés dans la PR et son commit de fusion :**
- Fichiers livrés : `collector/multisource_resolver.py`, `collector/test_multisource_resolver.py`, une fixture du contrat d'observation et `.github/workflows/discovery-dry-run.yml`.
- Le moteur est une brique Python de calcul hors ligne : pas de réseau, pas de connexion Supabase, pas de persistance générique et pas de publication.
- Le code traite notamment les observations par champ, les preuves, l'éligibilité des sources, l'identité externe, la discipline, les contradictions, les valeurs explicitement nulles et les raisons de décision.
- Les preuves synthétiques sont refusées par défaut et doivent être activées explicitement dans le harnais de test.
- Les rapprochements automatiques inter-sources reposent sur des identifiants externes stables ou des relations fournisseur vérifiées ; les noms, positions et paires de combattants ne suffisent pas.
- Les cinq contrôles CI indiqués dans la PR ont réussi sur son dernier commit : discovery dry-run #52056635038, tests collecteur #52056639923, navigateur #52056639907, tests PFL isolés #52056639908 et régressions selector PFL #52056639905. La lecture des sources publiques était ignorée sur la branche de cette PR.
- Après fusion, le run quotidien #52058146374 a échoué sur le parcours PFL ; les contrôles agenda #52058146385, collecteur #52058146481 et découverte #52058146365 ont réussi. Ce run a montré que l'intégration de code déclenchait les automatisations configurées sur `main`, mais que le couplage PFL pouvait encore faire échouer le statut global.

**Limites explicitement reconnues dans la PR #151 — à traiter avant tout usage opérationnel :**
- Une collecte sans `scope.organizations` explicite peut encore être interprétée trop largement ; le cloisonnement par organisation doit être rendu strict.
- Le `source_kind` déclaré par une collecte n'est pas encore systématiquement validé contre un registre de sources de confiance.
- La qualification de discipline peut encore utiliser une observation de repli dans certains cas de conflit ou d'inéligibilité.
- Certaines clés de repli d'observation ne sont pas systématiquement scopées par source.
- Certaines entrées malformées peuvent interrompre le calcul au lieu d'être isolées et signalées.
- Les motifs de rejet, les alternatives et les divergences ne sont pas tous expliqués avec une granularité suffisante.
- Le déterminisme du rapport n'est pas complet pour tous les ordres d'entrée.
- Aucun registre persistant d'identités/observations ni historique durable des décisions n'existe dans cette brique.
- Les conflits de redirection ne bloquent pas encore nécessairement toutes les résolutions concernées.
- Les tests reposent sur des données synthétiques ; aucune validation sur des données fournisseur réelles n'est acquise.
- La configuration de confiance des sources et de l'éligibilité des champs reste à construire indépendamment des observations reçues.
- La PR interdit explicitement de considérer cette version comme un résolveur opérationnel ou de la raccorder à la publication en l'état.

### PR #152 — isolation des erreurs PFL
- La PR ajoute `continue-on-error: true` à l'étape « Contrôler les étapes PFL ». Le script continue de produire ses annotations et son code de retour d'échec ; GitHub ne laisse simplement plus cette étape faire échouer à elle seule le workflow quotidien.
- L'étape qui conserve l'échec de la collecte UFC reste bloquante.
- Le déclencheur du workflow de secours reste conditionné au succès du workflow quotidien.
- Les trois tests ajoutés couvrent le signalement non bloquant d'une erreur PFL, le maintien du caractère bloquant d'une erreur UFC et la condition de déclenchement du secours.
- Les quatre contrôles CI de la PR ont réussi : selector PFL #52061476136, tests PFL isolés #52061476055, agenda #52061476060 et modules Python du collecteur #52061476066.

### Validation après fusion de la PR #152
- Le run quotidien [#52062015297](https://github.com/Snip693Zz/mma-agenda/actions/runs/52062015297) s'est terminé avec succès ; les jobs `tests` et `refresh` sont réussis.
- Le parcours PFL a néanmoins conservé des erreurs dans ses annotations. Le rapprochement PFL a rapporté quatre événements en erreur, une couverture incomplète et un blocage de l'enregistrement/publication. L'étape de contrôle final a signalé l'échec PFL, mais sa conclusion visible est `success` du fait de `continue-on-error`. Il ne faut donc pas interpréter le succès global comme une résolution du problème PFL.
- L'étape « Conserver le statut d'échec de la collecte » a été ignorée : la collecte UFC n'a pas déclenché la condition d'échec bloquante.
- Le workflow de secours [#52063762205](https://github.com/Snip693Zz/mma-agenda/actions/runs/52063762205), déclenché après le succès du quotidien, s'est terminé avec succès. Les étapes de test/synchronisation, export Supabase vers le fichier de secours et conservation du rapport ont réussi.
- Cette exécution constitue une preuve réelle que l'échec PFL peut rester signalé sans bloquer le rafraîchissement général ni le workflow de secours. Elle ne prouve pas que le rapprochement PFL est réparé, ni que toutes les données métier ont été publiées.

### Périmètre et sécurité de la présente actualisation
- Cette mise à jour est documentaire : elle ne modifie aucun code, workflow, secret, variable, paramètre, migration, schéma, fonction, permission ou donnée Supabase.
- Aucun nouvel appel UFCalendar n'est effectué.
- Les exécutions de production citées ci-dessus sont celles déclenchées par les fusions antérieures des PR #151 et #152 ; aucun workflow de production n'est lancé par la présente mise à jour documentaire.

### Point de reprise
1. **Prochaine étape : audit de compatibilité en lecture seule** de `collector/multisource_resolver.py`, de ses tests et des fixtures, à la lumière du contrat de `ARCHITECTURE_COMMUNE.md` et des limites listées dans la PR #151.
2. Vérifier chaque limite sur le code actuel, distinguer les défauts confirmés des risques théoriques et établir une liste priorisée de corrections hors ligne.
3. Ne pas raccorder le résolveur aux collecteurs, à UFCalendar, à Supabase ou à la publication avant cet audit, les corrections nécessaires et une autorisation distincte.
4. Préserver la correction #152 : les erreurs PFL doivent rester visibles et ne pas bloquer le rafraîchissement général ; ne pas engager de chantier PFL spécifique non nécessaire à la stabilité générale.
5. Après l'audit, proposer une première mission de correction du résolveur limitée, testable et réversible. Les données réelles, appels fournisseurs, migrations, écritures Supabase et publications resteront des étapes distinctes soumises à autorisation.

---

## 43. Vérifié — clôture de l'audit transversal en lecture seule et point de reprise (26 décembre 2026)

### Référence GitHub et périmètre

- **Référence vérifiée :** `main` au commit `e78d44953d4f9858e89b99923f011d4444e9c589`, issu de la fusion de la PR documentaire #146.
- **PR ouvertes :** aucune PR ouverte n'a été retournée lors du contrôle préalable.
- **Périmètre :** audit en lecture seule du code, des workflows, des exécutions et artefacts GitHub Actions, ainsi que du schéma, des permissions et des compteurs Supabase par consultations de catalogue et requêtes `SELECT`.
- Aucun workflow n'a été lancé pour cet audit. Aucun code, workflow, paramètre GitHub, secret, variable, schéma, migration, fonction, permission ou donnée Supabase n'a été modifié. Aucun nouvel appel authentifié UFCalendar n'a été effectué.

### Architecture réellement constatée

- `collector/discover.py` et `collector/v2.py` fournissent des chemins de découverte/dry-run pour UFC, PFL, ARES et Hexagone.
- **Limite importante :** ARES et Hexagone disposent de points d'entrée de découverte d'événements, mais aucun collecteur complet de cartes et de combats n'a été identifié pour ces deux organisations. La collecte détaillée des cartes et combats reste principalement spécialisée UFC et PFL.
- `collector/v2.py` constitue un chemin partiel de rapport/dry-run : il ne fournit pas un pipeline complet de publication, de palmarès, de validation/allocation ni des adaptateurs génériques de sources.
- Le répertoire `sources/` ne contient que le connecteur UFCalendar. Celui-ci est un pilote rapport seul ; il ne constitue pas un système générique d'adaptateurs.
- `collector/update_reconciliation.py` et une RPC SQL de réconciliation générique existent dans le dépôt, mais aucun chemin de workflow de production actif les utilisant n'a été démontré. Ils doivent être considérés comme dormants ou non prouvés opérationnellement, pas comme un résolveur commun en service.
- Aucun connecteur opérationnel Next Fight, BoxeMag ou Fight Forensics n'a été identifié.
- Aucun registre commun d'observations normalisées, catalogue générique d'organisations, résolveur multi-sources champ par champ ou mécanisme générique de publication secondaire n'est actuellement opérationnel.
- Les propositions présentes en production lors du contrôle conservent toutes `source_kind='official'` ; aucune proposition secondaire persistée n'a été constatée.

### Workflows et exécutions examinés

- 31 workflows sont activés dans GitHub Actions. Cinq comportent une planification : `daily-refresh.yml`, `fallback-refresh.yml`, `ufc-reconciliation.yml`, `pfl-reconciliation.yml` et `pfl-news-refresh-simulation.yml`. Les autres workflows activés ne sont pas tous des automatisations quotidiennes : plusieurs sont manuels, de test ou déclenchés par push.
- `daily-refresh.yml` est planifié quotidiennement et contient des étapes UFC et PFL. Il peut écrire des journaux/propositions et publier selon ses garde-fous. Le job de rafraîchissement ne dépend pas du job de tests ; ce dernier utilise `continue-on-error: true` et n'est pas une barrière bloquante au rafraîchissement.
- Run quotidien [#51943483777](https://github.com/Snip693Zz/mma-agenda/actions/runs/51943483777), exécuté le 26 décembre sur le commit `6ddd290` :
  - UFC : six entrées inchangées et deux propositions `watch_only`. La journalisation a effectivement écrit un run d'ingestion et enregistré deux propositions (`status=recorded`, `agenda_writes=false`, `proposals_recorded=2`).
  - Le contrôle `publisher_control` avec résultat `disabled_verified` confirme uniquement le blocage de son test de sécurité à identifiant nul ; il ne démontre pas une désactivation globale du publisher.
  - `publisher_run` a retourné `no_eligible_proposals`, avec zéro publication et zéro échec. Aucune écriture de l'agenda n'a eu lieu pendant cette étape.
  - PFL : `PFL_APPLY` était actif et les indicateurs d'enregistrement/publication PFL étaient actifs. La création n'a produit aucun candidat ; la mise à jour a ignoré cinq fiches faute de dates. Le rapprochement a échoué sur quatre événements (zéro rapprochement, quatre manquants/invalides) et a bloqué l'enregistrement/publication. Les étapes PFL de positions et de publication ont ensuite été ignorées.
  - Le workflow global a échoué à l'étape PFL après le chemin UFC. Il y a donc eu des écritures de journal/propositions UFC, mais aucune publication métier UFC/PFL pendant ce run.
- Run de rapprochement PFL [#51941351736](https://github.com/Snip693Zz/mma-agenda/actions/runs/51941351736) : échec avant la collecte, lors de l'installation de Playwright. La version 1.56.1 ne prend pas en charge l'image Ubuntu 26.04 fournie par `ubuntu-latest`. Aucune opération métier Supabase n'a été effectuée par ce run.
- Run de secours [#51939478608](https://github.com/Snip693Zz/mma-agenda/actions/runs/51939478608) : réussi ; export de 19 événements, 89 combattants, 32 cartes actives et 171 combats actifs. Le rapport indique `changed=false`, sans commit. Le déclencheur `workflow_run` du secours après le quotidien a été ignoré parce que le workflow quotidien avait échoué.
- Risque d'orchestration : si UFC publie pendant le chemin quotidien puis que PFL fait échouer le workflow global, le workflow de secours déclenché uniquement après succès du quotidien peut ne pas effectuer son commit. Le run observé n'a entraîné aucun effet de ce type, car aucune publication UFC n'a eu lieu.
- `daily-refresh-write.yml` est une voie UFC manuelle capable d'enregistrer des propositions et d'appeler le publisher ; aucun run récent correspondant n'a été identifié dans les 30 derniers runs examinés. Les workflows manuels de palmarès et de rapport PFL conservent leurs propres garde-fous. Ne pas les lancer sans autorisation distincte.

### Supabase — relevé en lecture seule

Compteurs constatés au moment de l'audit :

- 19 événements.
- 36 cartes au total, dont 32 actives.
- 188 combats au total, dont 171 sur des cartes actives.
- 89 combattants.
- 395 propositions, toutes de source officielle.
- 141 décisions de propositions.
- 109 entrées de journal de publication.
- 341 exécutions d'ingestion.

### Permissions et sécurité — constats et limites

- RLS est activé sur toutes les tables métier du schéma `public`.
- Les rôles `anon` et `authenticated` ne disposent pas des privilèges INSERT/UPDATE sur les principales tables métier contrôlées (événements, cartes, combats, combattants, propositions et journaux).
- Les fonctions sensibles de publication UFC/PFL sont `SECURITY DEFINER` et leur exécution est limitée à `service_role` dans le périmètre examiné. Les fonctions d'enregistrement contrôlées sont également limitées à ce rôle.
- Une fonction historique, `record_update_event_report_v1`, conserve un droit EXECUTE plus large pour les rôles publics, mais elle est `SECURITY INVOKER`. Les rôles publics ne disposent pas des droits sous-jacents requis sur les tables contrôlées. Aucun scénario d'exploitation ou d'écriture réussie n'a été démontré ; il s'agit d'une surface API historique à réexaminer, pas d'une vulnérabilité confirmée.
- La fonction de consultation des rapports PFL et les autres éléments historiques doivent être interprétés selon les contrôles ciblés déjà documentés ; le présent audit ne démontre pas une vulnérabilité exploitable.
- La branche `main` est indiquée comme non protégée (`protected=false`) et aucun ruleset n'a été retourné. Les protections serveur de branche et les checks obligatoires ne sont donc pas établis par les contrôles disponibles ; la gouvernance repose largement sur la procédure et la revue.

### Site et provenance affichée

- Le site lit directement Supabase via `supabase-sync.js` ; en cas d'indisponibilité, il utilise `mma-data.json`.
- `fallback-refresh.yml` exporte les données Supabase vers le JSON de secours et peut le commiter sur `main` lorsque le contenu change.
- `app.js` affiche actuellement un booléen événementiel `official`, une source/un niveau au niveau carte, ainsi qu'une source/note au niveau combattant.
- Aucune provenance individuelle de combat ni aucun champ de discipline au niveau du combat n'est actuellement consommé/affiché. La provenance complète champ par champ n'est pas disponible dans l'interface actuelle.

### Conclusion et risques prioritaires

L'audit confirme une architecture encore fragmentée : chemins spécialisés UFC/PFL, découverte partielle ARES/Hexagone et pilote UFCalendar rapport seul. Le moteur commun multi-sources et la publication secondaire générique restent à concevoir et à construire.

Les risques opérationnels prioritaires sont :

1. Le chantier PFL est stratégiquement en pause, mais les automatisations PFL du workflow quotidien et leurs indicateurs d'exécution restent actifs. Aucune désactivation n'a été effectuée ni autorisée par le présent audit.
2. Le workflow quotidien couple le résultat global au succès PFL ; un échec PFL peut empêcher le déclenchement du workflow de secours après succès, même si le chemin UFC a déjà travaillé.
3. Les tests ne constituent pas une barrière bloquante au rafraîchissement quotidien.
4. La collecte de cartes et combats ARES/Hexagone n'est pas démontrée comme complète.
5. La provenance et la discipline au niveau combat ne sont pas représentées de bout en bout dans le site.
6. La branche `main` ne bénéficie pas de protection serveur vérifiée.

### Point de reprise au moment de l'audit

- **Étape 1 — audit transversal : terminée.** Le diagnostic ci-dessus est le livrable de la phase de lecture seule.
- Le point de reprise actualisé après la conception du contrat figure désormais en section 44. Cette section 43 conserve le relevé historique de l'audit et ne doit pas être utilisée seule pour déterminer la prochaine tâche.
- Les développements spécifiques PFL restent en pause tant que le devenir de l'organisation n'est pas clarifié. Le constat de workflows PFL encore actifs est un risque opérationnel distinct ; toute décision de suspension ou de modification doit être prise et autorisée séparément.
- Toute mission de mise en œuvre doit définir son objectif, son périmètre, ses risques, ses vérifications attendues et ses critères d'arrêt. Aucune modification de code, workflow, paramètre GitHub ou Supabase n'a été incluse dans l'audit.

---

## 42. Vérifié — actualisation après fusion de la PR #145 (26 décembre 2026)

**Référence GitHub vérifiée :** branche `main` au commit `06db178271bb97ca306805fc26cad79975d230fa`. La PR [#145](https://github.com/Snip693Zz/mma-agenda/pull/145) est fusionnée par squash. La branche de cette mise à jour documentaire part de ce commit ; cette PR de suivi ne modifie pas `main` directement.

### Fusion et contrôles de la PR #145

- Objet : préciser la classification de discipline et la provenance UFCalendar dans les documents du projet.
- Fichiers intégrés par la PR #145 : `docs/AI_CONTEXT.md`, `docs/ARCHITECTURE_COMMUNE.md`, `docs/PROJECT_STATUS.md` et `docs/SOURCE_MANAGEMENT.md`.
- Commit de fusion sur `main` : `06db178271bb97ca306805fc26cad79975d230fa`.
- La PR a été fusionnée par squash après autorisation explicite du propriétaire.
- Le workflow de validation de PR [#541](https://github.com/Snip693Zz/mma-agenda/actions/runs/52008889418) s'est terminé avec la conclusion `success` sur le commit de tête de PR `fd44dd3f9a5d36c9f1d17e003d122bb961616d5d`. Les contrôles de fichiers/syntaxe, de syntaxe des workflows, de migrations Supabase et les tests navigateur ont réussi.
- Le workflow #541 a été exécuté avant la fusion sur la tête de PR. Aucun workflow distinct exécuté sur le commit de fusion n'a été confirmé dans cette vérification ; ne pas présenter le run #541 comme un contrôle post-fusion.

### Portée et sécurité

- Cette PR #145 était documentaire uniquement.
- Aucun code applicatif, workflow GitHub Actions, secret, variable, schéma, migration, permission, politique ou donnée Supabase n'a été modifié.
- Aucun appel API UFCalendar authentifié ni aucune opération sur les données Supabase n'a été effectué dans le cadre de cette fusion.
- La fusion documentaire ne change pas le statut technique du pilote UFCalendar : il reste en mode rapport uniquement, manuel, sans persistance de propositions ni publication.

### État documentaire après fusion

Les règles durables et décisions du propriétaire sont désormais consignées dans `AI_CONTEXT.md` et les documents d'architecture/source concernés. La section 41 ci-dessous reste un compte rendu historique de la consolidation antérieure ; ses références à la PR #144 encore ouverte décrivent l'état au moment de ce relevé et ne doivent pas être interprétées comme l'état actuel.

### Point de reprise

1. Préserver les collectes officielles existantes et éviter toute dégradation de leur fonctionnement.
2. Poursuivre l'analyse de fiabilité de la collecte et du raccordement au moteur commun, en lecture seule au départ.
3. Définir un contrat commun d'observation, d'identifiants externes, de provenance, de fiabilité et de discipline avant d'étendre les connecteurs.
4. Distinguer les capacités déjà opérationnelles des éléments encore conceptuels : le pilote UFCalendar n'est pas une voie générique d'alimentation ou de publication secondaire.
5. Maintenir en pause les travaux spécifiques au PFL tant que le devenir de l'organisation n'est pas clarifié ; ne traiter que les risques de stabilité générale qui le justifient.
6. Toute évolution de code, workflow, Supabase, collecte planifiée ou publication doit faire l'objet d'une mission délimitée, de contrôles adaptés et d'une autorisation distincte.

---

## 41. Vérifié — consolidation de la stratégie multi-organisations et audit documentaire (26 décembre 2026)

**Référence GitHub vérifiée avant cette mise à jour documentaire :** `main` au commit `3fb11676cc404e5f15d62803184126cd12a42185`. La liste GitHub des PR ouvertes était vide au moment du contrôle. La PR #139 est fusionnée ; les anciennes mentions de PR ouverte dans les sections historiques ci-dessous décrivent des états passés et ne doivent pas être utilisées comme état courant.

### Vérifications post-fusion de la PR #139

- Le workflow post-fusion [51901955014](https://github.com/Snip693Zz/mma-agenda/actions/runs/51901955014) est terminé avec la conclusion `success`.
- Le job `browser` est terminé avec succès.
- La PR #139 a livré un pilote UFCalendar REST en rapport seul. Les tests hors ligne et le workflow de validation de PR consignés en section 40 restent distincts de cette vérification post-fusion.
- Aucun résultat de ce workflow ne prouve à lui seul une collecte quotidienne, une écriture Supabase, une publication secondaire ou un rendu public complet.

### Décisions de portée confirmées par le propriétaire le 26 décembre

- L'objectif est de maximiser progressivement le nombre d'organisations MMA couvertes et la quantité d'informations fiables publiables. UFC, PFL, ARES et Hexagone MMA sont le socle historique, pas la limite du produit.
- Les sources officielles et secondaires sérieuses doivent être exploitées de façon complémentaire. Les solutions gratuites sont privilégiées ; aucun service payant ne doit être introduit sans décision expresse.
- Une organisation multidisciplinaire n'est pas exclue du seul fait de son caractère multidisciplinaire. Il faut distinguer la discipline de l'organisation, de l'événement et de chaque combat. La discipline inconnue ne vaut jamais MMA.
- La première phase de publication reste centrée sur les événements et combats identifiés comme MMA. L'architecture doit pouvoir accueillir progressivement d'autres disciplines après validation spécifique ; cela ne vaut pas activation immédiate de leur publication.
- La provenance, la fiabilité et le statut officiel/secondaire sont conservés champ par champ. Une donnée secondaire crédible peut compléter un champ absent, y compris pour UFC/PFL/ARES/Hexagone, sans écraser une valeur officielle pertinente et actuelle. Le niveau « secondaire à confirmer » doit rester visible et ne doit pas être présenté comme officiel.
- Les niveaux de confirmation ne doivent pas être confondus : officiel ; confirmé par au moins deux sources indépendantes ; secondaire à confirmer. Deux sites qui recopient la même annonce ne sont pas indépendants.

### Audit de code préliminaire, lecture seule

Les fichiers suivants ont été relus sur `main` au commit indiqué ci-dessus :

- `sources/ufcalendar/run.py` : le pilote construit un rapport à partir des observations UFCalendar et de la référence locale ; son appel à `refine()` ne constitue pas une voie de persistance ou de publication.
- `collector/v2.py` : le filtre d'organisations `PROMOTIONS` est actuellement limité à UFC, PFL, ARES et HEXAGONE. L'ajout d'une organisation dans un adaptateur secondaire ne suffit donc pas à garantir qu'elle traversera le traitement commun.
- `collector/update_reconciliation.py` : les nouveaux combats provenant d'une source non officielle sont actuellement orientés vers `watch_only` plutôt que vers une voie générique de publication secondaire.
- En conséquence, l'architecture commune décrite dans `ARCHITECTURE_COMMUNE.md` est une cible de conception, pas une fonctionnalité déjà opérationnelle. Le chemin générique complet — connecteurs, observations normalisées, identifiants externes, résolution champ par champ, gestion des disciplines et publication secondaire — reste à construire et à valider.

### Limites de cet audit

- Cet examen est un premier audit de raccordement du code, pas encore un audit exhaustif de tous les collecteurs, workflows, écrans et exports.
- Le schéma et les politiques Supabase n'ont pas été relus dans cette mission. Les constats de schéma consignés dans les documents d'architecture proviennent d'un audit antérieur daté et doivent être revalidés avant toute proposition de migration.
- Aucun appel UFCalendar authentifié, aucune lecture/écriture Supabase, aucune migration, aucun changement de code, de workflow, de secret ou de variable n'a été effectué pendant cette mission documentaire.
- La mise à jour documentaire est proposée dans la PR [#144](https://github.com/Snip693Zz/mma-agenda/pull/144), branche `docs/coverage-strategy-sync-20261226`. La PR est ouverte et non fusionnée ; consulter la PR pour sa tête courante. `main` n'a pas été modifié par cette mission.

### Point de reprise recommandé

1. Terminer l'audit en lecture seule du moteur commun et du schéma Supabase, sans appel API UFCalendar.
2. Établir précisément ce qui existe déjà et ce qui manque pour raccorder plusieurs sources et plusieurs organisations sans créer un collecteur spécifique par promotion.
3. Définir un contrat commun d'observation et de provenance, avec identifiants externes et disciplines à chaque niveau.
4. Définir les règles de résolution automatique et de publication secondaire champ par champ, sans modifier les pipelines officiels existants.
5. Préparer ensuite une première évolution de code/test limitée, réversible et mesurable. Toute écriture Supabase, activation de publication ou modification des workflows fera l'objet d'une autorisation distincte.

---
## 40. Vérifié — fusion du pilote UFCalendar en mode rapport uniquement (26 décembre 2026)

**État vérifié après fusion sur `main`.** Cette section remplace, pour l'état courant, les mentions « PR ouverte / non fusionnée » des sections historiques précédentes, notamment la section 39.

- PR [#139](https://github.com/Snip693Zz/mma-agenda/pull/139) fusionnée par squash le 26 décembre 2026.
- Commit de fusion sur `main` : `d39f094da7fbe917768b511844948490bbe03288`.
- Tête de la PR fusionnée : `f5804127b598063fcd67422933c6cb6347de8235`.
- Le code livré comprend le premier adaptateur UFCalendar REST en mode rapport seul, la lecture des événements et changements, le parsing des cartes et disciplines, le filtrage des combats MMA actifs pour la comparaison, la déduplication par identifiant fournisseur et la gestion des fusions d'identité.
- Après une fusion de combattants, si le nom du profil diffère et que la référence historique ne possède pas d'identifiants source, le comparateur classe prudemment les combats concernés comme identités non résolues plutôt que comme divergences certaines. Les combats historiques non rapprochés sont également signalés comme non résolus dans ce cas. Cela évite les faux positifs, mais peut élargir l'incertitude à d'autres combats de la carte ; une résolution certaine nécessitera des identifiants historiques fiables.

### Vérifications effectuées

- Tests hors ligne du pilote : workflow [51901558629](https://github.com/Snip693Zz/mma-agenda/actions/runs/51901558629), **52 tests réussis**.
- Vérification générale sur la tête de PR : workflow [51901558642](https://github.com/Snip693Zz/mma-agenda/actions/runs/51901558642), terminé avec succès ; syntaxe, lint GitHub Actions, contrôles de migrations Supabase et tests navigateur réussis.
- Validation réelle UFCalendar antérieure à la correction finale de fusion : workflow [51900263247](https://github.com/Snip693Zz/mma-agenda/actions/runs/51900263247), quatre appels API, rapport généré sans erreur. Une carte UFC existante a été comparée avec **13/13 combats concordants**.
- Cette validation réelle ne couvre pas l'application de la nouvelle règle d'incertitude après fusion à une carte réelle : aucun nouvel appel API n'a été effectué après cette correction. Le parsing des identifiants de fusion avait toutefois été observé dans le rapport réel précédent.
- Le run automatique déclenché par le push de fusion sur `main` est le workflow [51901955014](https://github.com/Snip693Zz/mma-agenda/actions/runs/51901955014). Il a depuis été vérifié : conclusion `success`, job `browser` terminé avec succès. Ce run valide le contrôle exécuté sur le commit de fusion, pas le fonctionnement complet de toutes les collectes ni la publication publique.

### Périmètre et sécurité

- Le pilote reste strictement en **rapport seul** : aucun accès Supabase, aucune écriture de données, aucune proposition persistée et aucune publication automatique.
- Le workflow UFCalendar réel reste manuel (`workflow_dispatch`), sans planification. Le plafond de quatre appels API par exécution est conservé.
- Le périmètre d'organisation exécuté reste UFC/PFL ; les autres organisations UFCalendar ne sont pas automatiquement admises par cette fusion. Aucune nouvelle organisation ni discipline n'est activée.
- Aucun changement de secret, variable, schéma, migration, permission ou politique Supabase n'a été effectué.

### Point de reprise

Le pilote est intégré à `main`, mais il n'est pas encore une voie d'alimentation ni de publication. La suite consiste à auditer le raccordement au moteur commun, la couverture multi-organisations et la qualification des disciplines. Toute écriture ou publication issue d'UFCalendar nécessitera une conception, des tests et une autorisation distincts.

---

## 39. Vérifié — corrections de fiabilisation du pilote UFCalendar (26 décembre 2026)

**Point de reprise vérifié sur la branche de la PR #139.** Ces corrections restent isolées de `main`.

- Référence `main` utilisée pour la comparaison : `85105c56665cbe121bc83bb9f82ea2b0c26855cf`.
- Les corrections de code ont été apportées sur `feat/ufcalendar-report-pilot-20261223`, jusqu'au commit `d08b7ceb67ee14bc015aff0b9fbbaafb590e67f3`.
- La documentation du pilote a ensuite été clarifiée dans `sources/ufcalendar/README.md`, commit `e24b0d4f5888e8bae2ab8e44c8d4ce2bb9cdee04`.
- La comparaison GitHub entre ce dernier commit et `main` indique 27 commits d'avance et aucun retard. Aucun commit n'a été ajouté à `main`.

### Corrections apportées

1. **Comparaison des cartes :** les combats dont le statut est `cancelled` ou dont le parseur indique explicitement `active=false` restent conservés dans le rapport, mais sont exclus de la comparaison avec la carte historique active.
2. **Changements de combat :** une réintégration (`fight-reinstated`) sans statut explicite dans `after.status` conserve désormais un statut après changement inconnu (`null`). Le code ne fabrique plus la valeur `announced`. Pour `fight-cancelled`, le type de changement explicite continue d'indiquer l'annulation lorsque `after` est nul.
3. **Sélection des cartes :** les événements ayant déjà un changement non lié à la carte (horaire, lieu ou autre) ne sont plus choisis comme échantillons de secours. La file prioritaire ne retient que les événements dont le changement est réellement marqué comme affectant la carte.

### Vérifications

- Une première exécution de la suite a échoué sur le nouveau test de sélection : elle a révélé que les changements non liés à la carte pouvaient encore entrer dans la file prioritaire. Le filtre de cette file a été corrigé dans le commit `d08b7ce`.
- La nouvelle exécution des tests hors ligne, workflow [51897908655](https://github.com/Snip693Zz/mma-agenda/actions/runs/51897908655), a réussi : **51 tests exécutés, aucun échec**.
- La vérification générale [51897908659](https://github.com/Snip693Zz/mma-agenda/actions/runs/51897908659) a également réussi, y compris les contrôles de syntaxe, les contrôles de migration Supabase et les tests navigateur. Elle a été exécutée sur le commit de code `d08b7ce`, avant le commit documentaire README `e24b0d4`.
- Les tests sont hors ligne et utilisent des réponses synthétiques ; ils ne constituent pas une nouvelle validation en direct de l'API UFCalendar.

### Périmètre et point de reprise

Aucun appel API UFCalendar authentifié n'a été effectué pendant cette correction. Aucune lecture ou écriture Supabase, migration, publication, modification de secret ou de variable n'a été effectuée. La PR #139 n'a pas été fusionnée.

`AI_CONTEXT.md` n'est pas modifié : aucune nouvelle règle durable du propriétaire n'a été introduite. La prochaine étape est une revue finale du diff complet et des garanties de sécurité de la PR #139, avant toute décision distincte de fusion.

---

## 38. Vérifié — seconde validation réelle du pilote UFCalendar (26 décembre 2026)

**Point de reprise vérifié sur GitHub le 26 décembre 2026.** Cette validation concerne exclusivement la branche de la PR #139 ; elle ne décrit pas une intégration dans `main`.

- `main` : `85105c56665cbe121bc83bb9f82ea2b0c26855cf`.
- PR [#139](https://github.com/Snip693Zz/mma-agenda/pull/139) : ouverte et non fusionnée au moment du contrôle ; branche `feat/ufcalendar-report-pilot-20261223`.
- Tête de branche avant cette mise à jour documentaire : `3534f4a315b9a59b58602a18b42533d42678e1ba`.
- Rapport réel : workflow [51896812048](https://github.com/Snip693Zz/mma-agenda/actions/runs/51896812048), artefact `rapport-ufcalendar`, généré le 26 décembre 2026 à 04:29 UTC.
- Le rapport est en `dry_run`, `database_writes=false`, `automatic_publication=false`, avec une couverture déclarée partielle. Aucun rejet d'événement, doublon supprimé, conflit ou erreur API n'a été signalé.
- Résumé : **10 événements UFC** regroupés, dont **7 événements existants** et **3 nouveaux candidats**. Aucun événement PFL n'était présent dans le listing reçu.
- Les contrôles sur la tête de branche précédant cette mise à jour sont tous réussis : workflow de rapport [51896812048](https://github.com/Snip693Zz/mma-agenda/actions/runs/51896812048), tests hors ligne [51896240319](https://github.com/Snip693Zz/mma-agenda/actions/runs/51896240319) et vérification navigateur [51896240293](https://github.com/Snip693Zz/mma-agenda/actions/runs/51896240293). La suite UFCalendar compte **49 tests**.
- Aucune écriture Supabase, migration, publication ou modification de `main` n'a été effectuée.

### Validation réelle d'une carte existante

L'événement UFC Fight Night Rodriguez vs Garcia du 16 janvier, identifiant UFCalendar `3554`, a été sélectionné comme échantillon d'événement existant.

- La carte UFCalendar contient 13 combats, tous explicitement identifiés comme MMA et actifs.
- La référence locale contient également 13 combats.
- La comparaison est déclarée comparable : **13 combats communs sur 13**, aucun combat présent uniquement chez UFCalendar, aucun combat présent uniquement dans la référence locale et aucun combat fournisseur sans nom exploitable.
- Aucun combattant non résolu, doublon ou discipline inconnue n'a été relevé sur cet échantillon.

Ce résultat valide sur une donnée réelle la récupération du détail de carte, le parsing des combats et combattants, l'identification de la discipline et la comparaison avec une carte historique pour ce cas précis. Il ne prouve pas encore le comportement sur une divergence réelle ou un remplacement de combattant.

### Validation réelle d'un nouvel événement candidat

L'événement UFC Fight Night Salkilld vs Saint Denis, identifiant UFCalendar `3541`, a été sélectionné comme nouvel événement candidat.

- 12 combats retournés : 8 actifs et 4 annulés.
- Les 12 combats portent explicitement la discipline MMA.
- Aucun combattant non résolu, doublon ou discipline inconnue n'a été relevé.
- La comparaison est normalement non comparable (`baseline_without_card`) puisqu'aucune carte locale de référence n'existe pour ce nouvel événement.

Le statut `new_candidate` reste calculé dans le rapport uniquement : il n'est pas persisté dans Supabase et ne déclenche aucune publication.

### Limites de couverture et quota

- Le plafond de quatre appels API a été respecté. Les quatre requêtes ont concerné le flux global des changements, le listing des événements, puis les détails des événements `3554` et `3541`.
- Huit autres cartes n'ont pas été téléchargées en raison du budget d'appels : événements existants `3605`, `3553`, `3604`, `3608`, `3812`, `3811`, et nouveaux candidats `3825`, `3824`. Il s'agit d'une limite d'échantillonnage attendue, pas d'une erreur API.
- Le rapport contient zéro observation de combat et zéro élément de revue. Pour la carte existante échantillonnée, cela s'explique par l'identité exacte des 13 combats avec la référence locale ; aucune divergence n'était à signaler.
- Le dernier en-tête de quota de cette exécution indiquait 42 requêtes restantes pour la clé utilisée par le workflow. Cette mesure est propre à cette exécution et ne doit pas être assimilée au quota d'une autre clé ou connexion.
- Les organisations observées dans le listing incluaient également OKTAGON, BKFC, KSW et RIZIN, mais elles restent hors périmètre du pilote UFC/PFL actuel. Leur présence dans le listing ne constitue pas une qualification de leurs événements ou disciplines.
- Les validations réelles de changements de combattants/fusions, de divergences de cartes, de cartes non-MMA et de données PFL restent à effectuer. Le rapport actuel ne permet pas de conclure sur ces cas.

### Conclusion et suite

La PR #139 dispose maintenant d'une validation réelle suffisante pour considérer que son objectif actuel — **collecte UFCalendar REST en lecture seule et génération d'un rapport manuel, limité à quatre appels** — fonctionne sur les deux échantillons examinés, dont une comparaison complète de carte existante sans divergence.

Cette validation ne justifie pas l'activation d'une alimentation Supabase, d'une publication automatique ou d'une collecte planifiée. Ces évolutions nécessiteraient une conception, des tests et une autorisation distincts.

Prochaine étape recommandée : terminer une revue ciblée du diff de la PR #139 et de ses garanties de sécurité, puis décider séparément de sa fusion en conservant strictement le mode rapport seul. Avant toute extension fonctionnelle, définir les validations supplémentaires nécessaires pour les changements de combattants, les divergences et les disciplines autres que MMA. Aucun nouvel appel UFCalendar n'est autorisé par cette mise à jour documentaire.

`AI_CONTEXT.md` n'est pas modifié : cette validation ajoute un résultat d'exécution et un point de reprise, sans introduire de nouvelle règle métier durable.

---

## 37. Vérifié — correction de l'échantillonnage des cartes et premier rapport réel (26 décembre 2026)

**Point de reprise vérifié sur GitHub le 26 décembre 2026.** Les changements de code et de documentation restent sur la branche de la PR #139 ; rien n'a été fusionné dans `main`.

- `main` : `85105c56665cbe121bc83bb9f82ea2b0c26855cf`.
- PR [#139](https://github.com/Snip693Zz/mma-agenda/pull/139) : ouverte, non fusionnée ; branche `feat/ufcalendar-report-pilot-20261223`.
- Correction de sélection du détail des cartes : commit de code `9ec0d277836740381b6fba640c373c1c163e4d2f`, complété par le test `6a6755b711e8c7fd5d23cc7de133e1849dd30823`.
- Tests hors ligne UFCalendar : workflow `51896103655`, succès. La suite comprend désormais **49 tests** (48 précédents + un test de sélection équilibrée).
- Vérification générale : workflow `51896103682`, succès ; contrôles de fichiers/syntaxe, workflows, contrôles de migration Supabase et tests navigateur réussis.
- Le code reste un pilote en rapport seul : aucun accès Supabase, aucune écriture, aucune migration et aucune publication.

### Résultat du premier rapport réel

Le workflow manuel `51895014785` a produit un rapport le 26 décembre à 04:12 UTC. **Cette exécution précède la correction d'échantillonnage décrite ci-dessous** ; elle sert à caractériser le défaut de couverture qui a motivé la correction.

- 10 événements UFC observés : 7 rapprochés avec la base locale et 3 `new_candidate` ; aucun conflit, aucune erreur API et aucune observation de combat exploitable dans le rapport.
- Deux détails de cartes ont été demandés, uniquement pour des candidats nouveaux : événement UFCalendar `3541` (12 combats, dont 8 actifs et 4 annulés, tous explicitement MMA, mais sans carte historique de comparaison) et `3825` (aucun combat retourné).
- Aucun événement déjà connu n'a eu sa carte détaillée comparée. C'est pourquoi le rapport n'a produit ni observation de combat ni élément de revue ; cela ne démontre pas que le parseur de cartes échoue.
- L'événement `3824` n'a pas eu sa carte téléchargée, faute d'appel disponible dans le plafond.
- Aucun événement PFL n'était présent dans le listing reçu. Le listing signalait aussi des événements d'OKTAGON, BKFC, KSW et RIZIN ; ces organisations restent hors périmètre de cette exécution UFC/PFL.
- Le rapport indique quatre appels API et un en-tête final de quota à 46 requêtes restantes pour la clé utilisée par ce run. Cette valeur est le constat du run, pas une mesure du quota actuel.

### Correction appliquée

La sélection des cartes réserve maintenant, lorsque les deux catégories existent, un appel à un événement déjà rapproché avec la base locale et un appel à un nouveau candidat. Dans chaque catégorie, un événement avec changement affectant la carte reste prioritaire ; à défaut, le prochain événement futur admissible est échantillonné. Les autres changements de carte utilisent les appels restants. Le plafond de quatre appels par exécution n'a pas été augmenté.

Un nouveau test hors ligne vérifie le cas sans changement déclaré : une carte existante et une nouvelle candidate sont toutes deux téléchargées, et la carte existante est comparée à sa référence locale. Le test de pagination vérifie toujours le plafond d'appels.

### Suite

1. Lancer manuellement une nouvelle exécution du workflow `ufcalendar-report.yml` sur la tête corrigée de la PR #139, avec le plafond inchangé de quatre appels.
2. Vérifier dans le nouvel artefact qu'une carte d'événement existant est bien comparée à sa carte de référence et qu'un candidat nouveau reçoit également son détail.
3. Vérifier les observations de combats, les divergences, les disciplines et les éventuelles erreurs avant de décider de la suite.
4. Ne pas fusionner la PR #139 sans décision distincte du propriétaire.

Aucun nouvel appel UFCalendar n'a été effectué pendant cette correction. `AI_CONTEXT.md` n'a pas été modifié : aucune règle métier durable n'a changé ; la correction porte sur la stratégie d'échantillonnage du pilote.

## 36. Vérifié — corrections multidisciplinaires du pilote UFCalendar (26 décembre 2026)

**Point de reprise vérifié sur GitHub le 26 décembre 2026.** Les modifications décrites ci-dessous sont sur la branche de la PR #139, pas dans `main`.

- `main` : `85105c56665cbe121bc83bb9f82ea2b0c26855cf`.
- PR [#139](https://github.com/Snip693Zz/mma-agenda/pull/139) : ouverte et non fusionnée ; branche `feat/ufcalendar-report-pilot-20261223`. La révision de code testée est `b505d2960eae3504f157970204dd4a972cd3f9de` ; les commits documentaires qui suivent ne modifient pas le code.
- Au contrôle de cette révision de code, la branche était en avance de 12 commits sur `main`, sans retard ; la PR présentait 17 fichiers modifiés.
- Tests hors ligne UFCalendar : workflow `51894318154`, **48 tests exécutés, 48 réussis**.
- Vérification générale : workflow `51894318086`, succès. Vérification des fichiers/syntaxe, syntaxe des workflows, contrôles de migration Supabase et tests navigateur réussis (**8 tests navigateur**).
- Un premier passage des tests UFCalendar avait révélé une assertion devenue obsolète après l'ajout des compteurs de discipline ; l'assertion a été corrigée et la suite complète finale est passée à 48/48.
- Les tests sont synthétiques et hors ligne. Ils ne constituent pas une validation des données réelles UFCalendar.

### Corrections apportées

- La discipline de l'événement et celle de chaque combat sont conservées séparément.
- Pour chaque niveau, la valeur source `sport`, sa forme normalisée et sa provenance sont conservées.
- Une discipline absente ou illisible reste inconnue ; elle n'est jamais assimilée au MMA.
- Les combats d'autres disciplines restent dans le rapport. La comparaison avec la base historique MMA ne porte que sur les combats explicitement identifiés comme MMA.
- Pour UFC/PFL, un événement absent de la base peut produire un `new_candidate` dans le rapport. Il s'agit d'un candidat secondaire non persisté : aucune donnée officielle n'est écrasée, aucune écriture Supabase et aucune publication ne sont effectuées.
- Le périmètre d'organisations de cette première exécution reste UFC/PFL. L'architecture de discipline est générique ; les autres organisations et disciplines UFCalendar seront ajoutées progressivement après qualification.

### Limites et suite

- Aucune exécution réelle du rapport UFCalendar n'a été lancée ; aucune requête API UFCalendar n'a été effectuée dans cette mission de correction.
- Aucune écriture Supabase, migration, modification de secret ou publication n'a eu lieu.
- Le workflow réel reste manuel (`workflow_dispatch`). Il faudra lancer le rapport seul depuis GitHub Actions et examiner son artefact avant toute décision d'élargissement.
- La PR #139 reste ouverte et non fusionnée. Toute fusion demeure une décision distincte du propriétaire.

## 35. Vérifié — finalisation technique du pilote UFCalendar et contrôles CI (26 décembre 2026)

**Point de reprise vérifié sur GitHub le 26 décembre 2026.** Cette section décrit l'état de la PR #139 sur sa branche ; elle ne décrit pas une intégration dans `main`.

- `main` au moment de la vérification : `85105c56665cbe121bc83bb9f82ea2b0c26855cf`.
- PR [#139](https://github.com/Snip693Zz/mma-agenda/pull/139) : ouverte et non fusionnée ; branche `feat/ufcalendar-report-pilot-20261223`, tête `2671a4f5a83ac74518e037acb0dc169fe26d8ae6`.
- La branche est synchronisée avec `main` : comparaison GitHub `ahead_by=7`, `behind_by=0`. La PR présente 13 fichiers modifiés.
- Sur cette tête précise, les deux workflows de PR sont terminés avec succès :
  - `Tests hors ligne du pilote UFCalendar` : succès, **45 tests exécutés, 45 réussis**.
  - `Vérifier l'agenda` : succès ; les étapes de vérification des fichiers/syntaxe, des workflows GitHub Actions, des contrôles de migration Supabase et les tests navigateur sont réussies.
- Les erreurs des exécutions intermédiaires précédentes ont été corrigées. Les conclusions ci-dessus concernent uniquement la tête finale `2671a4f`.
- Le code du pilote reste limité à la collecte REST en lecture seule et à la production d'un rapport. Les tests sont hors ligne avec réponses simulées ; ils ne prouvent pas la qualité des données d'une exécution réelle.
- **Aucune exécution réelle du pilote n'a été lancée dans cette mission**, aucune nouvelle requête UFCalendar n'a été effectuée pour valider la branche, aucune écriture Supabase et aucune publication n'ont eu lieu.
- Aucune modification n'a été faite sur `main`. La PR #139 reste à relire et à fusionner séparément, sur décision du propriétaire.

### Corrections techniques couvertes par la PR

- Lecture de la carte détaillée dans `data.card`, avec le champ `ordering` et les attributs de combat documentés.
- Lecture du flux global `/v1/changes` avec son objet `event`, et extraction des identifiants de combat dans `before.fight_id` / `after.fight_id`.
- Lecture des fusions de combattants dans `after.merged_from_id` et `after.merged_into_id`, avec résolution transitive protégée contre les cycles.
- Conservation des combats annulés sans les laisser définir l'ordre actif ; déduplication par identifiant fournisseur, et non par simple paire de combattants.
- Interprétation des changements horaires en UTC ; conversion en date locale uniquement si le fuseau de l'événement est disponible.
- BKFC et RIZIN sont hors périmètre de ce pilote précis, pas exclus globalement du projet. OKTAGON et KSW restent en attente de qualification.

### Suite recommandée

1. Terminer la revue de la PR #139 ; ne pas la fusionner sans décision distincte.
2. Après accord spécifique du propriétaire, lancer une première exécution réelle du rapport seul, en maîtrisant le quota, puis examiner l'artefact produit et les événements non résolus.
3. Comparer ensuite les résultats API REST avec le flux ICS si cette comparaison reste utile.
4. Maintenir l'interdiction d'écriture Supabase et de publication pour ce pilote tant qu'une autorisation et une conception distinctes ne les couvrent pas.

# État du projet MMA Agenda

## 34. Vérifié — harmonisation des règles de périmètre et état GitHub (24 décembre 2026)

**Point de reprise actuel — état documentaire vérifié sur `main` au commit de départ ; PR documentaire #142 ouverte pour harmonisation.**

- La présente harmonisation est proposée dans la [PR #142](https://github.com/Snip693Zz/mma-agenda/pull/142), branche `docs/harmonisation-disciplines-sources-20261224`. Elle modifie six documents uniquement et reste ouverte, non fusionnée, en attente de relecture.

- `main` pointait sur `7addd19f68a32b9b6d0217850b3fb9d0cd3d6840`, commit de fusion de la PR #141.
- PR #141 est fusionnée. Elle a intégré uniquement `docs/ARCHITECTURE_COMMUNE.md`. Le document constitue une référence d'architecture cible ; sa fusion ne prouve pas l'implémentation de cette architecture.
- PR #139 est ouverte et non fusionnée. Branche : `feat/ufcalendar-report-pilot-20261223`. Tête : `f8622843e22e1d55b10adc3333ca4918a12f27e4`. Deux commits et quatorze fichiers modifiés.
- Quatre exécutions/checks liés à cette tête ont été constatés comme réussis : tests hors ligne (pull_request), vérification agenda (pull_request), vérification agenda (push) et rapport pilote (workflow_dispatch). Ils correspondent à trois définitions de workflows distinctes. Ces succès ne valident pas le contenu du rapport, une intégration sur `main`, une écriture Supabase ou une publication publique.
- Le pilote UFCalendar reste en mode rapport uniquement. Aucune alimentation Supabase ni publication secondaire issue de ce pilote n'est établie.
- Pour UFC, PFL, ARES et Hexagone MMA, UFCalendar est limité au contrôle secondaire des divergences. Il ne remplace pas les sources officielles, ne complète pas leurs champs manquants et ne déclenche pas de publication concurrente.
- Pour les organisations supplémentaires, UFCalendar peut être évalué comme source secondaire d'alimentation, après qualification de la discipline, de la provenance et de la fiabilité et sous réserve d'une autorisation distincte avant intégration/publication.
- La décision du propriétaire du 24 décembre autorise les organisations multidisciplinaires. Distinguer discipline de l'organisation, de l'événement et de chaque combat. Dans la première phase, seuls les événements et combats identifiés comme MMA peuvent alimenter la publication MMA. Une discipline inconnue n'est jamais supposée MMA. L'héritage automatique de discipline n'est pas validé.
- Le prérequis général d'affichage d'un événement au calendrier reste un titre exploitable et une date exploitable. Le critère additionnel éventuel pour les événements mixtes reste une question ouverte.

### Suite documentaire et technique

1. Faire relire et fusionner la présente PR documentaire après contrôle du diff.
2. Maintenir PR #139 séparée et ne pas la fusionner sans décision distincte.
3. Vérifier le contenu de l'artefact du rapport UFCalendar avant de tirer des conclusions sur la qualité du pilote ; aucune nouvelle exécution ou requête API n'est autorisée par la présente mise à jour.
4. Poursuivre la validation du pilote en lecture seule, en distinguant contrôle des quatre organisations historiques et évaluation d'organisations supplémentaires.
5. Conserver les collectes officielles UFC/PFL/ARES/Hexagone sans remplacement ni dégradation.
6. Revoir séparément l'organisation des documents pour permettre leur lecture intégrale par les assistants ; cette optimisation n'est pas réalisée dans cette PR.


## Décision métier prioritaire — publication progressive (22 décembre 2026)

Pour le calendrier public, **un événement doit obligatoirement avoir un titre exploitable ET une date exploitable**. Chacun peut provenir de la source officielle ou, si elle manque, de la meilleure source secondaire admissible. Si l'un des deux manque, l'événement reste suivi en interne et n'est pas affiché. Tous les autres champs (lieu, horaires, salle, cartes, combats, combattants, palmarès, statistiques, résultats, etc.) sont enrichis indépendamment et ne bloquent pas à eux seuls l'affichage. Chaque champ conserve sa provenance, son niveau de fiabilité et son historique ; une information officielle ultérieure remplace uniquement le champ secondaire correspondant. Les contrôles d'identité, de cohérence et d'intégrité restent obligatoires.

Cette décision a été formalisée dans la PR documentaire #137 du 22 décembre 2026 ; l'état de son intégration à `main` est établi par l'historique GitHub et le commit de fusion. Voir [AI_CONTEXT.md](AI_CONTEXT.md) pour la règle durable complète et [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md) pour son application opérationnelle.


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

1. Vérifier périodiquement les droits effectifs des fonctions sensibles et poursuivre l’inventaire des migrations historiques manquantes ou non comparées. La migration S0 a été appliquée en production et son fichier est maintenant versionné sur `main` depuis la fusion de la PR #102 (voir sections 12 et 13).
2. Vérifier les exécutions planifiées, la fraîcheur du secours et les interactions entre workflows d'écriture.
3. Définir le cycle de vie des propositions en attente, expirées et bloquées.
4. Compléter la couverture des sources et la qualité des données ; préparer l'alignement des migrations et des tests selon [ROADMAP.md](ROADMAP.md).

## 12. Vérifié — application de la migration S0 et versionnement GitHub intégré par la PR #102 (11 décembre 2026)

La migration S0 a été appliquée au projet Supabase de production `mma-agenda`, après autorisation explicite du propriétaire. Le résultat de l’outil d’application était `success=true`.

### Supabase

- Migration enregistrée : version `20261211155934`, nom `s0_restrict_publish_update_functions`.
- Le bloc appliqué porte uniquement sur `public.publish_ufc_update_event_v1(uuid)` et `public.publish_update_event_v1(uuid)`.
- Pour les deux fonctions, `anon`, `authenticated` et `PUBLIC` n’ont plus le droit `EXECUTE`; `service_role` conserve ce droit.
- Les ACL relues sont `{postgres=X/postgres,service_role=X/postgres}`.
- Le propriétaire reste `postgres`, le marqueur `SECURITY DEFINER` reste actif et les empreintes MD5 des corps sont identiques aux relevés faits juste avant l’application : `d04050995ab13828c9901c839e00e76b` pour la fonction UFC et `e77b2fd0729bb4adcc499bd1de9e4b53` pour la fonction PFL.
- Le texte enregistré dans `supabase_migrations.schema_migrations` a été relu. Il correspond au bloc SQL appliqué.
- Aucune fonction métier n’a été appelée pendant cette intervention ; aucune donnée d’événement, de combat ou de journal métier n’a été volontairement modifiée.

### GitHub — versionnement intégré sur `main` par la PR #102

- Le fichier `supabase/migrations/20261211155934_s0_restrict_publish_update_functions.sql` est présent sur `main` depuis la fusion squash de la PR #102.
- La PR #102 a été fusionnée le 11 décembre 2026 à 16:10:44 UTC. Son commit de fusion est `331d4ffdafdb25141d12d652cb02c1e538143d78`.
- Une comparaison directe du fichier versionné avec le texte enregistré dans `supabase_migrations.schema_migrations` a confirmé leur identité exacte.
- La restriction S0 ne couvre pas `record_update_event_report_v1(jsonb)`, qui reste un sujet distinct à analyser séparément.

## 8. Point de reprise

La mémoire technique initiale a été intégrée à `main` via la PR #94, au commit `9fee907`.
Elle a ensuite été harmonisée via la PR #96 (commit `583c419`).
Le référentiel `AI_COLLABORATION.md` a été ajouté par la PR #99
(commit de fusion `9619627`).

La dernière mise à jour du statut intégrée à `main` avant la présente actualisation reste la PR #104, fusionnée en squash le 11 décembre 2026 (commit `6c095a1db11ed60e57cfde50e72c87a1bd1f2584`). La PR #109 est un travail distinct, toujours ouvert sur sa branche dédiée ; la présente mise à jour documentaire consigne son état au commit 4 sans valider sa fusion ni sa mise en production.

La PR #97 a été fusionnée le 11 décembre 2026 au commit
`c4024838fb8f259664d930e4c122dc84a2b16b6b`. Elle ajoutait uniquement
la proposition SQL `docs/proposals/s0_restrict_publish_update_functions.sql`.
Cette PR n’a pas exécuté la proposition sur Supabase. L’application a été
effectuée séparément, après autorisation explicite du propriétaire ; voir
la section 12 pour la migration et les vérifications en production.

Dans une nouvelle conversation, appliquer la procédure de reprise
d'AI_CONTEXT.md. Relire `AI_CONTEXT.md`, `PROJECT_STATUS.md` et
`AI_COLLABORATION.md` sur `main`, puis vérifier le commit courant,
les PR et les branches avant toute écriture.

La PR #97 était documentaire : elle n'a ni autorisé ni exécuté l'application SQL. L'application S0 a été réalisée séparément, après autorisation explicite, puis versionnée sur `main` par la PR #102.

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

## 11. Historique — état de GitHub, Supabase et des automatisations le 11 décembre 2026 avant l'application de S0

Relevé effectué après la fusion de la PR #97, mais avant l'application de la migration S0 en production et avant la PR #102. Le commit de référence de `main` était `c4024838fb8f259664d930e4c122dc84a2b16b6b` (15:41:55 UTC). Les constats Supabase ci-dessous décrivent cet état antérieur ; ils ne représentent plus les permissions actuelles des deux fonctions de publication visées par S0.

### GitHub

- `main` pointe sur le commit `c4024838fb8f259664d930e4c122dc84a2b16b6b`, qui correspond à la fusion squash de la PR #97.
- La PR #97 est fermée et fusionnée. Elle ne modifie que `docs/proposals/s0_restrict_publish_update_functions.sql` ; le fichier contient une proposition de restriction des droits `EXECUTE` aux fonctions de publication.
- La proposition SQL est présente sur `main`, mais sa fusion dans GitHub ne signifie pas qu’elle a été appliquée à Supabase.
- Aucun workflow n’a été relancé pendant cette mission. Aucun résultat de check `verify.yml` n’est revendiqué pour le commit de fusion de la PR #97.

### Supabase — vérification en lecture seule

- Le projet `mma-agenda` apparaît avec le statut `ACTIVE_HEALTHY`.
- Le catalogue indique 33 migrations enregistrées. Aucune migration S0 correspondant à la proposition de la PR #97 n’est enregistrée.
- Les fonctions `public.publish_ufc_update_event_v1(uuid)` et `public.publish_update_event_v1(uuid)` existent toujours, appartiennent à `postgres`, sont déclarées `SECURITY DEFINER` et ont `proacl = NULL`.
- Les rôles `anon` et `authenticated` disposent toujours du droit `EXECUTE` sur ces deux fonctions, tout comme `service_role`. La restriction proposée n’est donc pas en vigueur en production.
- Ces contrôles confirment l’état des permissions au moment du relevé ; ils ne constituent pas une preuve d’exploitation effective. Aucune fonction n’a été appelée et aucun SQL n’a été exécuté pendant cette vérification.

### Automatisations — runs examinés

- Le run quotidien #48648144351 (`daily-refresh.yml`), exécuté le 10 décembre vers 21:09 UTC, s’est terminé avec succès. Son artefact montre un mode de lecture pour les données métier de l’agenda : aucune écriture d’événement ou de combat, aucune publication UFC et aucune publication ou synchronisation de secours PFL n’ont été effectuées.
- Ce run a néanmoins enregistré des écritures de journal et de propositions dans Supabase : le reçu indique `status=recorded`, `proposals_recorded=3` et `agenda_writes=false`. Le rapprochement PFL a également enregistré une proposition. Il ne faut donc pas décrire ce run comme dépourvu de toute écriture Supabase.
- La publication PFL et la synchronisation de secours demandées dans ce run ont été bloquées par les garde-fous : `blocked_by_guardrails`, avec zéro publication et zéro synchronisation. Le contrôle du publisher UFC indiquait `disabled_verified`.
- Le run de rapprochement PFL #48642673757, exécuté le 10 décembre vers 20:40 UTC, a échoué au contrôle final. Le rapport a été produit et enregistré, sans écriture métier de l’agenda. Pour trois événements (`pfl-lyon`, `pfl-auto-2c8e47fa0818` et `pfl-auto-a432f4a152c8`), des combats étaient présents en base mais aucun combat n’a été retourné par la source observée lors de ce contrôle.
- Cette divergence indique un problème de récupération de source ou de rapprochement à examiner. Elle ne prouve ni perte ni suppression de combats en base.
- Les runs examinés ne justifient pas de relancer les workflows d’écriture pour la mission S0. Aucun nouveau workflow n’a été déclenché pendant cette mission.

### Conséquence pour la reprise

À la date de ce relevé, l'application S0 restait à préparer. Elle a depuis été réalisée séparément, après autorisation explicite, puis vérifiée et versionnée par la PR #102 (voir sections 12 et 13). La fonction `record_update_event_report_v1(jsonb)` constitue un sujet séparé, non couvert par S0.

## 13. Vérifié — état après application de S0 et fusion de la PR #102 (11 décembre 2026)

Ce relevé complète les sections historiques précédentes. Les contrôles Supabase ont été refaits en lecture seule pendant la préparation de la présente mise à jour documentaire.

### GitHub

- `main` était au commit `331d4ffdafdb25141d12d652cb02c1e538143d78` au début de cette mission.
- La PR #102 est fusionnée en squash ; le fichier de migration S0 est présent sur `main`.
- Le contenu du fichier de migration a été comparé au texte enregistré dans `supabase_migrations.schema_migrations` pour la version `20261211155934` : les contenus correspondent exactement.

### Supabase — contrôle ciblé en lecture seule

- Le projet `mma-agenda` est `ACTIVE_HEALTHY` ; PostgreSQL est en version 17.11.
- L'historique contient 34 migrations, dont `20261211155934_s0_restrict_publish_update_functions`.
- Pour `public.publish_ufc_update_event_v1(uuid)` et `public.publish_update_event_v1(uuid)`, le propriétaire est `postgres` et `SECURITY DEFINER` reste actif.
- Pour les deux fonctions, les ACL relues sont `{postgres=X/postgres,service_role=X/postgres}` : `PUBLIC`, `anon` et `authenticated` n'ont pas le droit `EXECUTE`, tandis que `service_role` le conserve.
- Ce contrôle confirme les permissions ciblées par S0. Il ne constitue pas un nouvel audit exhaustif de Supabase.
- Aucune fonction métier n'a été appelée et aucun workflow d'écriture n'a été déclenché pendant cette vérification. Aucun test applicatif de bout en bout n'est revendiqué.

### Point de reprise

- S0 est appliqué en production, vérifié sur les permissions effectives et versionné dans GitHub.
- `record_update_event_report_v1(jsonb)` reste un sujet de sécurité distinct, non couvert par S0 et non réexaminé pendant ce contrôle ciblé.
- Les autres écarts historiques de l'inventaire des migrations et les sujets de la feuille de route restent à traiter séparément, en lecture seule avant toute proposition d'écriture.


## 14. Mission PFL-01 — intégrée et contrôlée après la première exécution (11 décembre 2026)

La mission PFL-01 est intégrée à `main`. Cette section consigne la fusion et le premier run opérationnel déclenché automatiquement par le push sur `main`. Elle distingue les contrôles réussis, l'échec contrôlé du rapprochement PFL et les écritures de journal effectivement réalisées.

### GitHub — PR #104

- PR : #104, « fix(pfl): unifier découverte et garde-fous du pipeline ».
- Branche : `fix/pfl-01-pipeline-coherence-20261211`.
- Fusion squash le 11 décembre 2026 ; commit de fusion : `6c095a1db11ed60e57cfde50e72c87a1bd1f2584`.
- `main` a été vérifié sur ce commit avant la présente mise à jour documentaire.
- La PR modifiait 15 fichiers (251 ajouts, 79 suppressions), dans le périmètre PFL-01 convenu.
- Les quatre contrôles de la PR (`browser`, `tests`, `regressions`, `discovery`) ont réussi avant la fusion.
- La fusion a déclenché automatiquement trois workflows :
  - run #48846908677 — vérification des modules Python : réussi ;
  - run #48846908762 — découverte MMA sans écriture : réussi ;
  - run #48846908994 — rafraîchissement UFC/PFL : échec final contrôlé à l'étape `pfl_reconciliation`. Les autres étapes du job se sont terminées ; le résumé final a marqué le workflow en échec à cause de cette étape PFL.

### Premier run après fusion — découverte PFL

L'artefact `rafraichissement-ufc` du run #48846908994 a été téléchargé et examiné.

- Listing officiel : 145 liens d'événements détectés.
- Fiches effectivement récupérées : 50.
- Fiches non inspectées : 95.
- Erreurs de récupération : 0.
- Métadonnées trouvées : 23.
- Le rapport indique explicitement `truncated=true` : le plafond configuré de 50 fiches a été atteint. La collecte est donc techniquement réussie sur les fiches traitées, mais ne couvre pas tout le listing.
- Le rapport de découverte quotidien compte 19 nouveaux candidats, 5 événements existants, 26 candidats à revoir et 3 événements à venir. La baseline lue en base contient 4 événements PFL.
- Le garde-fou de publication classe 50 candidats en `review_required`, 0 en `create_event` et 0 comme publiables automatiquement.

### Rapprochement PFL — échec de validation qui bloque l'enregistrement

- 4 événements en base ont été rapprochés ; 48 combats ont été observés.
- La couverture des événements en base est complète : 4 sur 4, aucun événement manquant et aucun événement ignoré faute de carte active.
- 5 propositions ont été calculées : 2 divergences nécessitant une revue et 3 propositions bloquées ; aucune n'est publiable automatiquement.
- Une erreur de validation concerne PFL Africa: Kigali : `event_identity_unverified`. L'identité de la source n'a pas été suffisamment confirmée.
- Le rapport indique `saved=null` et `save_blocked=collecte_incomplete_or_source_validation_failed`. Le rapprochement n'a donc pas enregistré son rapport dans Supabase.
- Les divergences Lyon et Dubaï sont des éléments à examiner humainement, pas des changements appliqués. À Dubaï, le rapport signale notamment un changement d'adversaire et deux combats existants absents du relevé observé ; aucune suppression n'a été exécutée.

L'échec du workflow est donc un refus de validation attendu par les nouveaux garde-fous, et non un échec des tests Python ni la preuve d'une modification incorrecte de l'agenda.

### Autres opérations PFL observées

- Création d'événements : 0 proposition, 19 candidats écartés car leur date était passée ; `recorded=false`, 0 publication.
- Mise à jour d'événements : 0 proposition, 1 candidat ignoré pour date manquante ; `recorded=false`, 0 publication.
- Création de cartes : 0 événement sans carte, 0 candidat, 0 blocage ; aucun appel d'enregistrement.
- Publieur PFL : publication demandée par la configuration, mais résultat `blocked_by_guardrails`, `database_writes=false`, 0 publication et approbation manuelle requise.
- Synchronisation de secours PFL : demande également bloquée, `database_writes=false`, 0 synchronisation et validation explicite requise.
- Les variables de création et de publication de cartes étaient configurées à `true`, mais aucun candidat de carte n'a déclenché d'enregistrement. Les variables de création d'événements étaient également à `true`, sans proposition éligible. Ces valeurs ne doivent pas être interprétées comme la preuve qu'une publication a eu lieu.

### UFC et écritures réellement constatées

- Le reçu de journalisation UFC indique `status=recorded`, `proposals_recorded=3` et `agenda_writes=false`.
- Le publieur UFC indique `disabled_verified`, puis `not_published`, avec 0 publication.
- Il y a donc bien eu une écriture de journal/propositions dans Supabase pendant ce run. En revanche, les reçus et résultats examinés indiquent aucune écriture des événements ou combats de l'agenda UFC.
- Aucun rapport de rapprochement PFL n'a été enregistré ; les étapes de création/mise à jour PFL n'ont rien enregistré ; la création de cartes n'a appelé aucun enregistrement ; le publieur et le secours PFL ont explicitement bloqué leurs opérations.
- Cette conclusion porte sur les opérations et reçus présents dans l'artefact de ce run. Elle ne signifie pas que le workflow n'a effectué aucune écriture Supabase : la journalisation UFC a bien été enregistrée.

### Bilan et suites distinctes

- Le périmètre de développement PFL-01 est livré sur `main` : découverte navigateur partagée, baseline réelle, identité annuelle cohérente, garde-fous raccordés et refus d'enregistrer un rapprochement incomplet ou non validé.
- Le premier run confirme que le refus d'enregistrement en cas d'identité incertaine fonctionne. Le cas Kigali reste à examiner avant de pouvoir rapprocher cet événement.
- La couverture de découverte reste limitée à 50 fiches sur 145 liens. Le plafond est explicite et signalé par le rapport ; décider ultérieurement s'il faut paginer ou relever la limite constitue un chantier séparé.
- Les divergences Lyon et Dubaï nécessitent une revue métier séparée. Aucune correction de ces données n'est incluse dans PFL-01.
- Aucune migration ni modification de schéma, fonction ou permission Supabase n'a été réalisée dans le cadre de PFL-01. Aucun nouveau mécanisme de publication automatique PFL n'a été activé.
- PFL-01 peut être considérée comme terminée sur le plan du code et de son intégration. Les sujets Kigali, couverture du listing et validation humaine des divergences restent des suites ouvertes, à traiter dans des missions distinctes et après vérification en lecture seule.
- `AI_CONTEXT.md` n'a pas été modifié : cette mission n'introduit pas de nouvelle règle durable de collaboration ou de reprise.


## 15. Vérifié — fusion de la PR #106 et lancement des workflows (11 décembre 2026)

### GitHub

- La PR #106, « fix(pfl): normalize punctuation in event identity », a été fusionnée en squash le 11 décembre 2026 à 20:47:17 UTC.
- Commit de fusion sur `main` : `8d4a699e2d4650b75cdf6d734f2aec4113889519` ; parent : `76cc02b76ce02b8924249e7934f8b1c6dd1d803b`.
- Deux fichiers modifiés : `collector/pfl_primary_identity.py` et `collector/test_pfl_primary_identity.py`. La normalisation de ponctuation corrige le faux négatif d’identité PFL Africa: Kigali. Aucun workflow, fichier de migration ou code Supabase n’a été modifié par cette PR.

### Workflows déclenchés par le push sur `main`

Contrôle de l’API GitHub effectué après la fusion ; les états ci-dessous sont ceux observés à 20:49 UTC environ.

- Run `48872455298` — tests des modules Python : terminé avec succès.
- Run `48872454315` — GitHub Pages build and deployment : terminé avec succès. Ce résultat ne remplace pas un contrôle visuel du site public.
- Run `48872455396` — découverte MMA sans écriture : encore en cours au dernier contrôle.
- Run `48872455362` — rafraîchissement quotidien UFC/PFL : encore en cours au dernier contrôle. Aucun résultat final ni bilan complet des écritures de ce run n’est encore établi.

Liens : [run quotidien](https://github.com/Snip693Zz/mma-agenda/actions/runs/48872455362), [découverte sans écriture](https://github.com/Snip693Zz/mma-agenda/actions/runs/48872455396), [tests Python](https://github.com/Snip693Zz/mma-agenda/actions/runs/48872455298), [déploiement Pages](https://github.com/Snip693Zz/mma-agenda/actions/runs/48872454315).

### Portée réelle de la correction

- La PR #106 corrige la reconnaissance de l’identité Kigali ; elle ne transforme pas, à elle seule, les voies de création, de rapprochement ou de publication PFL en chaîne entièrement automatique.
- Le run quotidien précédent #48846908994 avait bloqué la réconciliation sur `event_identity_unverified` pour Kigali. Le run déclenché après la fusion doit être contrôlé avant de conclure que ce cas est résolu en exécution.
- Les mécanismes de création d’événements et de cartes PFL, ainsi que leurs conditions de publication, restent à évaluer séparément. La présence d’un workflow ou d’une variable active ne prouve pas une publication réelle.
- Aucune vérification du site public ni de la publication effective de nouvelles données n’est revendiquée dans cette mise à jour.

### Décision durable

La règle d’or d’automatisation totale et la politique de publication des trois niveaux de fiabilité sont désormais formalisées dans `AI_CONTEXT.md`. Cette section ne prétend pas que la cible est déjà atteinte : les écarts de couverture et les voies encore bloquées ou manuelles restent à inventorier et à traiter dans les prochaines missions.


## 16. Vérifié — évolution de la PR #109 jusqu'au commit 4 (12 décembre 2026)

### GitHub

Contrôle effectué directement sur GitHub.

- `main` est au commit `dc33e225c684ffaa2c80f1ba1b75e6a624f696d1`, utilisé comme base de la PR.
- La PR #109, « feat(pfl): publish complete card positions atomically », est ouverte, en brouillon et non fusionnée.
- Branche : `feat/pfl-atomic-position-publisher-20261211`.
- Dernier commit contrôlé : `e8cf553f8784a0e8f2bb958743d5e3e12627e0c5`.
- La branche comporte 38 commits d'avance sur `main`, sans commit de retard.
- Le diff de la PR porte sur 17 fichiers.
- La description de la PR a été actualisée séparément pour refléter le périmètre et les vérifications disponibles.

### Dernier commit — contrôle des preuves avant publication

Le commit 4, `e8cf553f8784a0e8f2bb958743d5e3e12627e0c5`, modifie exactement cinq fichiers :

- `collector/pfl_position_publisher.py`
- `collector/test_pfl_position_publisher.py`
- `collector/test_pfl_position_sql_contract.py`
- `docs/proposals/pfl_position_reconciliation_v1.sql`
- `tests/postgres/pfl_position_publisher.sql`

Il renforce les contrôles à la frontière de publication :

- Le mode `--publish` refuse les événements dont la preuve de collecte n'est pas vérifiée.
- La fonction SQL proposée vérifie le statut, l'algorithme, le statut HTTP et la fraîcheur de la date de collecte.
- Les cas de refus sont couverts par des tests qui vérifient l'absence d'écriture.
- Le mode prévisualisation conserve son fonctionnement sans bloquer sur ces preuves.

### Vérifications GitHub Actions

Sept exécutions associées au commit ont été retrouvées : quatre déclenchées par `pull_request` et trois par `push`. Toutes sont terminées avec succès.

Résultats détaillés contrôlés :

- 596 tests et 447 sous-tests réussis sur une exécution Python.
- 530 tests réussis sur l'exécution de découverte sans écriture.
- 32 tests de régression réussis.
- Tests d'intégration PostgreSQL 17 réussis.
- 8 tests Playwright réussis sur chacune des deux exécutions navigateur.

Ces tests ont été exécutés dans les environnements CI prévus. PostgreSQL est un environnement jetable et synthétique ; il ne constitue pas une copie complète de Supabase de production. Les tests Playwright ne vérifient pas la collecte réelle sur le site PFL.

### Limites et état de production

- La proposition SQL est présente dans la branche de la PR, mais son application sur Supabase n'est pas établie par les vérifications de cette actualisation.
- Aucune migration Supabase ni activation de la politique de publication n'est revendiquée dans le cadre de cette PR.
- Aucune publication de positions de combats PFL en production n'est établie par les tests CI.
- La valeur actuelle de la variable `PFL_POSITION_PUBLISH` n'a pas été vérifiée lors de ce contrôle.
- La normalisation d'identité utilisée par le module Python dédié et celle de la proposition SQL ne sont pas totalement unifiées.
- Le plafond de découverte de 50 fiches observé lors du précédent run reste un sujet distinct.

### Point de reprise

La PR #109 reste ouverte et en brouillon sur sa branche dédiée. Aucun merge n'a été effectué.

Prochaines étapes proposées :

1. Poursuivre la revue des limites techniques du publieur PFL et de son contrat SQL.
2. Maintenir séparées la revue du code, l'application éventuelle de la proposition SQL et toute activation de publication en production.

`AI_CONTEXT.md` et `AI_COLLABORATION.md` ne nécessitent pas de modification à ce stade : aucune nouvelle règle durable de collaboration ou de sécurité n'est introduite par cette actualisation.

## 17. Vérifié — validation PostgreSQL 17 du correctif PFL pour les cartes inactives (13 décembre 2026)

### GitHub — branche temporaire de validation

- Branche : `tmp/pfl-bpr-pg-validation-20261212`.
- Commit de validation : `367f24237fe0ccb53fa908b54e1d0bc44456aa21`.
- Parent : `f6a1acdc1e3c3456a2e0830dd9a33d1ee8cc8305`.
- Le commit modifie exclusivement :
  - `docs/proposals/pfl_position_reconciliation_v1.sql`
  - `tests/postgres/pfl_position_publisher.sql`
- Les empreintes Git des deux fichiers correspondent aux versions préparées et contrôlées avant le commit.

### GitHub Actions — exécution PostgreSQL 17

- Exécution manuelle `workflow_dispatch` : [run #49048749860](https://github.com/Snip693Zz/mma-agenda/actions/runs/49048749860).
- Commit exécuté : `367f24237fe0ccb53fa908b54e1d0bc44456aa21`.
- Environnement : PostgreSQL 17.12, base temporaire de test.
- Workflow terminé avec succès.
- Suite Python : 704 tests et 727 sous-tests annoncés dans les journaux ; rapport JUnit : 1 431 cas, sans échec, erreur ni test ignoré.
- Script d'intégration PostgreSQL terminé avec le message `PFL PostgreSQL integration tests passed`.
- Les scénarios A à F et le test de rollback sont présents dans le script exécuté. Leurs assertions ont été franchies, le script utilisant `ON_ERROR_STOP=1`.

### Portée et limites

- Le correctif traite la différence entre le filtrage Python des cartes actives et les contrôles SQL sur les combats existants.
- Les combats présents uniquement sur des cartes inactives ne doivent plus provoquer de faux doublons ni être repositionnés.
- Les doublons présents sur des cartes actives restent refusés.
- Cette validation démontre le comportement dans l'environnement de test PostgreSQL 17. Elle ne constitue pas une validation de production sur Supabase.
- Aucune migration, fonction ou donnée Supabase n'a été modifiée par cette mission.

### État des branches et point de reprise

- `main` reste au commit `6f91b451dbf0e9b51de417a7d637270e0e25c1c7` au moment du contrôle préalable à cette mise à jour documentaire.
- La PR #109 reste ouverte, en brouillon et non fusionnée.
- La branche temporaire conserve le commit de validation.
- Aucune intégration du correctif dans `main` ni activation en production n'est établie.

### Suite proposée

1. Poursuivre la revue indépendante de l'intégration B+P+R avec la PR #109.
2. Examiner les éventuels écarts restants entre Python et SQL.
3. Décider séparément de l'intégration dans une PR et de toute évolution éventuelle de Supabase.

## 18. Décision métier — publication progressive des événements (15 décembre 2026)

Le propriétaire a validé le 15 décembre 2026 la publication progressive comme règle métier prioritaire : un événement suffisamment crédible peut être publié sans confirmation officielle préalable, et la confiance dans son existence est distincte de la fiabilité de ses champs. **Précision prioritaire du 22 décembre 2026 : pour être affiché dans le calendrier public, l'événement doit aussi avoir un titre et une date exploitables, officiels ou secondaires admissibles.** Les autres champs restent enrichissables indépendamment. Voir la règle prioritaire placée en tête de ce document et dans [AI_CONTEXT.md](AI_CONTEXT.md).

Une étude préparatoire en lecture seule a examiné le rapprochement multi-sources. Elle ne constitue ni une architecture technique validée ni une mise en œuvre. Aucune modification du code, des workflows ou de Supabase n'a été effectuée dans le cadre de cette étude.

Travaux techniques à concevoir : auditer la chaîne actuelle au regard de la décision, étudier les capacités et les limites des sources secondaires, puis définir les critères de crédibilité et le modèle de fiabilité, de provenance et d'historique par champ. La cible reste l'automatisation de bout en bout, sans revue humaine de routine.

### Relevé GitHub du 15 décembre 2026

`main` a été relevée à `bd76a07c92ee3102a1b367e74eb09fe62fdc4828` avant cette mise à jour documentaire.

- PR #109 : ouverte, en brouillon, non fusionnée. Base historique `dc33e225c684ffaa2c80f1ba1b75e6a624f696d1` ; tête `b2547f7800db13d1ba7faae88e5d4fd803e3145c`. Le 15 décembre, l'historique de `main` confirme que trois commits séparent cette base du `main` relevé, sans divergence entre ces deux références. Ce constat ne mesure pas l'écart de la branche de la PR avec `main`.
- PR #112 : ouverte, en brouillon, non fusionnée. Base `bd76a07c92ee3102a1b367e74eb09fe62fdc4828` ; tête `93744e4199c2ff6263e17668d448ee6aa26feb03`.
- PR #113 : ouverte, en brouillon, non fusionnée. Base `bd76a07c92ee3102a1b367e74eb09fe62fdc4828` ; tête `df1f6f3b44db72beace8a3a3ee4867fbabc83c89`.

Les checks consultés sur ces têtes le 15 décembre sont réussis (9 pour la PR #109, 5 pour la #112 et 5 pour la #113). Ils ne prouvent ni le fonctionnement en production ni l'application de la décision métier. Les listes de fichiers des PR #112 et #113 ont été récupérées, mais tous les diffs n'ont pas été examinés ; leur alignement complet avec la décision du 15 décembre reste non vérifié.

## 19. Point de reprise — état GitHub et Supabase (16 décembre 2026)

Cette section résume l'état constaté le 16 décembre 2026 au matin, heure de Paris. Elle ne modifie pas les relevés historiques précédents. Les trois niveaux restent distincts : vérifié ce jour, repris d'un audit précédent, à vérifier.

### GitHub — vérifié le 16 décembre

- `main` est au commit `f8bd6343b1df26d4f88dc72694c3297be93e6dad`, créé le 16 décembre à 02:41:03 (heure de Paris, 01:41:03 UTC) par le bot de synchronisation. Il ne modifie que le fichier de secours `mma-data.json`.
- Le commit précédent est `76032f00764541a91f96a01d09afe295f4509d70` : PR #114, fusionnée le 15 décembre. Sa documentation sur la publication progressive des événements décrit un objectif métier. Elle n'active aucune voie technique de publication.
- Trois PR sont ouvertes, en brouillon et non fusionnées. Leurs changements ne font pas partie de `main` et ne sont pas validés en production.

**PR #109** — tête `b2547f7800db13d1ba7faae88e5d4fd803e3145c` ; publication transactionnelle des positions de combats PFL. Une revue indépendante a confirmé qu'elle modifie 20 fichiers : `.github/workflows/collector-tests.yml` et `.github/workflows/daily-refresh.yml`, plusieurs modules de collecte et de rapprochement PFL, le publieur des positions, une proposition SQL, des tests Python et des tests PostgreSQL. Cette PR n'est donc pas limitée aux tests et au publieur : elle touche un workflow de production. Une éventuelle intégration exigerait une revue spécifique des conséquences sur le workflow quotidien. La description de la PR cite des contrôles réussis sur le commit `e8cf553f`, qui n'est pas la tête actuelle ; ces résultats ne sont pas rattachés à la tête actuelle. La liste complète de ses fichiers n'a pas été relue dans cette mission.

**PR #112** — tête `93744e4199c2ff6263e17668d448ee6aa26feb03` ; validation stricte des réponses d'enregistrement et de publication des mises à jour d'événements PFL. Elle contient deux commits : `440768b9a0d579a3079f670255f8aa5806262b4c` et `93744e4199c2ff6263e17668d448ee6aa26feb03`. Le second ajoute un point de reprise écrit avant chaque appel d'écriture. Le diff relu porte sur le script de mise à jour et quatre fichiers de tests, sans workflow. Les tests annoncés par la description portent sur une révision antérieure et ne sont pas rattachés à la tête actuelle.

**PR #113** — tête `df1f6f3b44db72beace8a3a3ee4867fbabc83c89` ; mêmes principes pour les créations d'événements et de cartes PFL. Sa description annonce trois commits ; seul le diff du script de cartes a été relu dans cette mission.

Les trois PR reposent sur des bases plus anciennes que `main`. Leur fusion peut modifier `collector/**` et déclencher la chaîne quotidienne : décision à prendre séparément.

### Variables Actions — rapportées, non revérifiées

Les valeurs suivantes figurent dans la consigne de la mission du 16 décembre 2026, qui les attribue à une consultation directe par le propriétaire. Elles sont rapportées, non revérifiées dans cette mission : aucun outil disponible ne permet de les relire. L'enregistrement est actif pour la création d'événements, les mises à jour et les cartes. La publication directe est active pour la création d'événements et les cartes, mais la variable correspondante pour les mises à jour est absente. Le rapprochement, le publieur PFL et le secours PFL sont actifs. Ces valeurs ne prouvent aucun appel effectif ni aucune publication. L'absence de la variable de publication des mises à jour n'est documentée ni comme voulue, ni comme une erreur.

### Défaut de permission PFL

- Source : relevé Supabase du 16 décembre. Les trois fonctions d'enregistrement PFL lisent une table de configuration avec les droits de l'appelant. Le rôle utilisé par le collecteur n'a pas le droit de lecture correspondant.
- DÉDUCTION : un appel de ces fonctions par ce rôle qui atteindrait cette lecture devrait échouer avant l'enregistrement.
- Aucun refus de ce type n'a été observé dans les journaux disponibles. Les exécutions comptabilisées de ces fonctions étaient sous un rôle d'administration. Cette absence ne prouve pas l'absence de tentative, car les journaux et statistiques sont partiels.
- Le catalogue de production n'a pas été réinterrogé dans cette mission : ce défaut n'a pas été revérifié aujourd'hui.
- Aucun résultat de publication PFL n'est établi par cette section.

### Risque de séquencement

Rétablir le droit de lecture pourrait permettre aux chaînes déjà configurées d'enregistrer et de publier dès qu'une proposition admissible se présente, avant l'intégration des contrôles des PR #112 et #113. Une fusion qui touche `collector/**` peut déclencher le workflow quotidien. L'ordre des fusions et la correction de permission doivent être décidés séparément, avec autorisation explicite.

### À vérifier avant toute activation ou modification

- Traces du prochain run planifié (sans le relancer) : appels, refus, journaux et propositions.
- Intention de l'absence de la variable de publication des mises à jour.
- Contenu complet des fichiers de la PR #109 et effet sur le workflow quotidien.
- Environnement de test représentatif de la production.

### Prochaines étapes recommandées

1. Relire les journaux Supabase et GitHub après le prochain run, en lecture seule.
2. Décider de l'ordre des PR et de la correction de permission.
3. Préparer des tests dans un environnement représentatif, puis demander une autorisation distincte pour toute écriture.

Voir [Supabase](SUPABASE.md) pour l'inventaire de la base et ses limites.

## 20. Décision du propriétaire — tolérance aux erreurs temporaires (16 décembre 2026)

Le propriétaire accepte que le site public MMA Agenda présente temporairement des informations incorrectes ou incomplètes pendant la mise en place et l'amélioration progressive de l'automatisation. Une erreur temporaire de contenu (événement, date, lieu, combat ou carte) ne doit donc pas, à elle seule, bloquer l'avancement du projet.

Cette tolérance ne concerne pas l'intégrité technique : les protections contre les doublons, les corruptions, les pertes de données, les écritures incohérentes et les publications partielles difficiles à réparer restent obligatoires.

La priorité est de construire une automatisation fonctionnelle, observable, réparable et progressivement améliorée, sans sacrifier la sécurité de la base ni la traçabilité des opérations.

Cette décision ne vaut pas autorisation de fusionner une PR, d'appliquer une migration ou de modifier la production. Les autorisations explicites habituelles restent nécessaires.

## 21. Point de reprise — état vérifié et décision de publication (18 décembre 2026)

Cette section actualise les relevés historiques précédents. En cas de divergence avec les sections plus anciennes, retenir le présent état pour les éléments revérifiés le 18 décembre. Les règles durables correspondantes figurent dans [AI_CONTEXT.md](AI_CONTEXT.md), section 4.

### GitHub — état vérifié

- `main` est au commit `8fc37fc810d601c8d0d75ac918e5dd4be9ccb5c3`, issu de la fusion squash de la PR #113 le 18 décembre.
- PR #113 : fusionnée. Elle apporte le contrat commun de validation, de relecture, de publication et de traçabilité pour les créations PFL.
- PR #117 : fusionnée le 16 décembre. Elle consigne la tolérance aux erreurs temporaires de contenu.
- PR #112 : ouverte, en brouillon et non fusionnée. Tête contrôlée `f5f529f5` ; cinq fichiers du collecteur et de tests. Les corrections relatives à l'interprétation des résultats de publication et à la relecture des propositions avant publication ont été relues indépendamment. Perplexity rapporte 136 tests locaux réussis et les contrôles CI sur la tête finale sont réussis. Ces résultats ne constituent pas une validation de production. La fusion n'est pas autorisée par la présente mise à jour documentaire.
- PR #116 : ouverte, en brouillon et non fusionnée. Elle ajoute uniquement une migration accordant `SELECT` à `service_role` sur `public.create_event_policy`. GitHub indiquait `mergeable=true` lors du dernier contrôle ; sa base historique est plus ancienne que `main`. La migration n'a pas été appliquée à Supabase.
- PR #109 : toujours ouverte au dernier relevé GitHub. Son périmètre touche notamment les workflows de production et doit faire l'objet d'une revue distincte.

### Supabase — état vérifié en lecture seule le 18 décembre

- Le catalogue de production retourne 33 migrations enregistrées ; la dernière est `20261211155934`. La migration proposée par la PR #116 n'y figure pas.
- `service_role` ne possède toujours pas le droit `SELECT` sur `public.create_event_policy`. Les fonctions d'enregistrement PFL concernées sont `SECURITY INVOKER` et lisent cette table ; leur enregistrement peut donc échouer avant les insertions lorsque cet appel est effectué avec ce rôle.
- Les politiques métier UFC consultées sont activées pour les quatre catégories vérifiées. Le statut `disabled_verified` de la sonde de contrôle ne démontre pas que ces politiques sont désactivées : cette sonde vérifie une réponse à un appel nul, pas l'état des politiques.
- Aucune migration ni donnée Supabase n'a été modifiée dans cette mission.

### Workflows déclenchés après la fusion de #113

Trois workflows GitHub Actions déclenchés automatiquement par la fusion ont été contrôlés et terminés avec succès :
- [Rafraîchissement UFC et PFL — run 50303151278](https://github.com/Snip693Zz/mma-agenda/actions/runs/50303151278)
- [Tests des modules Python — run 50303151412](https://github.com/Snip693Zz/mma-agenda/actions/runs/50303151412)
- [Découverte MMA sans écriture — run 50303151446](https://github.com/Snip693Zz/mma-agenda/actions/runs/50303151446)

Le succès des workflows ne signifie pas que des événements ou combats ont été publiés. L'examen de l'artefact du rafraîchissement a établi :
- UFC : trois propositions de suivi enregistrées, aucune écriture à l'agenda et aucune publication.
- PFL création/mise à jour : aucune proposition admissible et aucun appel d'enregistrement ou de publication pour ces étapes.
- PFL rapprochement : trace de collecte enregistrée, 13 éléments ignorés, aucune proposition créée et aucune écriture à l'agenda.
- PFL publieur et synchronisation de secours : bloqués par leurs garde-fous, aucune écriture ni publication.

Aucune publication PFL de bout en bout n'est donc démontrée par ces exécutions.

### Variables GitHub Actions — déclarations du propriétaire, non relues par ChatGPT

Le propriétaire a indiqué que `PFL_UPDATE_PUBLISH=true` a été ajouté le 18 décembre. Il avait également indiqué que `PFL_UPDATE_RECORD=true` était actif. Ces valeurs n'ont pas pu être relues directement par ChatGPT. Dans le workflow quotidien, l'option `--publish` des mises à jour PFL n'est transmise que si l'enregistrement est également activé. La variable de publication seule ne suffit donc pas. Les autres variables doivent être revérifiées dans GitHub avant de déduire le comportement effectif.

### Décision métier précisée par le propriétaire le 18 décembre

Pendant la phase de test, le propriétaire privilégie la publication et l'actualisation des informations plutôt que le blocage en attente d'une certitude parfaite. Les erreurs temporaires de contenu — événements, dates, lieux, cartes, combats et rattachements combat/événement — sont acceptées si elles peuvent être repérées et corrigées progressivement.

Lorsqu'un doute existe sur le rattachement d'un combat à un événement, le système doit consulter les autres sources disponibles. Si une autre source inscrit le combat à cet événement, le rapprochement est accepté. Si les sources ne permettent pas de trancher ou se contredisent, le doute doit rester visible dans la provenance et le niveau de fiabilité ; il ne bloque pas à lui seul la publication du champ pendant cette phase de test, **sous réserve que l'événement satisfasse les prérequis titre + date pour son affichage dans le calendrier public**. Une information éventuellement erronée pourra être corrigée à la collecte suivante.

Cette tolérance ne concerne pas l'intégrité technique : corruption, perte de données, écritures incohérentes, doublons techniques non maîtrisés, perte d'historique ou opérations partielles difficiles à réparer restent des risques à prévenir. Elle ne constitue pas non plus une autorisation de fusionner une PR, d'appliquer une migration, de modifier les workflows, les variables, les permissions ou les données de production.

### Point de reprise

1. Décider séparément de l'application de la migration #116, après contrôle des conséquences de l'intégration GitHub/Supabase.
2. Avant toute fusion de #112, revérifier les déclencheurs et les effets du workflow quotidien avec les variables réellement configurées ; aucune fusion n'est autorisée par cette section.
3. Auditer séparément les voies PFL de création, de cartes, de rapprochement et de publication pour distinguer les traces enregistrées des écritures effectives.
4. Après chaque évolution importante, vérifier les données réellement servies par le site et corriger les erreurs de contenu observées.

## 22. Vérifié — point de reprise après PR #116, audit de sécurité et contrôle PFL (19 décembre 2026)

Relevé effectué le 19 décembre 2026 vers 14 h 39, heure de Paris. Le commit de référence est celui de `main` observé avant la présente mise à jour documentaire. Les constats ci-dessous remplacent les états antérieurs lorsqu'ils portent sur le même sujet. Les vérifications Supabase ont été effectuées en lecture seule après l'application de la migration #116.

### GitHub — état vérifié

- `main` pointe sur le commit `e029a705ff72de34c1b2246ae5a3e676d41c6434`, issu de la fusion squash de la PR #116.
- PR #116 est fusionnée. Elle ajoute la migration `supabase/migrations/20261216221000_grant_service_role_select_create_event_policy.sql`, qui accorde uniquement `SELECT` à `service_role` sur `public.create_event_policy`.
- PR #109 est toujours ouverte et en brouillon. Son périmètre comprend notamment le workflow quotidien et la publication atomique des positions PFL ; elle exige une revue distincte.
- PR #112 est toujours ouverte et en brouillon, tête `f96887c7431b676306a632346e418ee4755e6679`, neuf commits et cinq fichiers. Son diff porte sur le contrat d'enregistrement et de publication des mises à jour d'événements PFL et leurs tests. Les cinq contrôles GitHub associés à cette tête sont terminés avec succès. Ces contrôles CI ne valident pas une exécution en production.
- La branche de la PR #112 est en retard de deux commits par rapport à `main` et diverge depuis le commit `8fc37fc810d601c8d0d75ac918e5dd4be9ccb5c3`. Avant une décision de fusion, elle doit être resynchronisée et ses contrôles relancés. La description actuelle de la PR contient encore l'ancien constat selon lequel `service_role` ne possède pas le droit SELECT ; ce constat est désormais dépassé par la migration #116 appliquée.
- PR #119 est toujours ouverte et en brouillon, tête `fd0d5dac35020f6181aa0784c6b89f542f0b15dc`. Elle retire du site public l'affichage des rapports PFL et son appel RPC côté navigateur, sans modifier la fonction SQL ni ses permissions. Les deux contrôles navigateur associés à sa tête sont terminés avec succès. La branche est en retard d'un commit par rapport à `main` ; elle doit être resynchronisée avant fusion.
- Aucune fusion des PR #109, #112 ou #119 n'est autorisée par le présent relevé.

### Supabase — migration #116 appliquée et vérifiée

Projet de production : `wxrxjwfktdviiasixupk`.

- La migration `20261216221000`, nommée `grant_service_role_select_create_event_policy`, figure dans `supabase_migrations.schema_migrations`.
- L'ancienne version `20261219133515` ne figure plus dans le registre. La liste Supabase retourne 35 migrations.
- Le contrôle des privilèges confirme : `service_role` possède SELECT sur `public.create_event_policy`, mais pas INSERT, UPDATE ni DELETE.
- `anon` et `authenticated` ne possèdent pas SELECT sur cette table.
- Le SQL de la migration ne modifie que le droit SELECT indiqué. Aucun autre changement de schéma ou de donnée métier n'est attribué à cette intervention.
- Le décalage entre le numéro du fichier GitHub et celui précédemment inscrit dans le registre a été corrigé dans le registre des migrations. Le droit SQL n'a pas été réexécuté pendant cette correction.

### Audit de sécurité — constats et limites

Les contrôles en lecture seule ont relevé des permissions atypiques sur certaines tables internes ainsi qu'une fonction de consultation de rapports accessible aux rôles publics. Ces observations justifient une revue de sécurité complémentaire, mais ne démontrent pas à elles seules qu'une exploitation par l'API publique est possible.

- Les droits de consultation des données principales ont été contrôlés séparément. Aucun droit public d'écriture sur ces données n'a été constaté lors du contrôle décrit dans le relevé.
- Des permissions inhabituelles ont été observées sur des objets internes de la base. Leur portée réelle via les interfaces exposées, leur origine et leur exploitabilité restent à établir. Il ne faut pas présenter ce constat comme une vulnérabilité exploitable confirmée.
- Une fonction de consultation de rapports PFL présente une exposition aux rôles publics qui nécessite une analyse complémentaire. Le contenu effectivement renvoyé et son éventuelle sensibilité n'ont pas été qualifiés de manière exhaustive. Le retrait de l'affichage dans l'interface publique prévu par la PR #119 ne modifie pas, à lui seul, les accès côté base.
- Une fonction d'enregistrement contrôlée reste accessible en exécution aux rôles publics. Les vérifications effectuées n'ont pas démontré de réussite d'écriture par ces rôles. Les droits effectifs et les protections doivent être réexaminés avant toute conclusion.
- L'inventaire réalisé est ciblé et non exhaustif. Les permissions atypiques, l'exposition de la fonction de consultation et l'inventaire complet des fonctions accessibles publiquement restent des sujets distincts. Aucune correction SQL supplémentaire n'est autorisée par ce relevé.

### Automatisation PFL — dernier run examiné

- Le workflow quotidien exact est le run GitHub Actions `50478729617` (`Rafraîchir les cartes UFC - rapport et journal`), déclenché par `schedule` le 19 décembre à 10 h 55 min 06 s UTC, sur le commit `6a0cd7a784674b7e17b8980259dc1036a1c1f653`, avant la fusion de la PR #116. Le run `50493529115` cité dans la version précédente est un déploiement GitHub Pages (`dynamic/pages/pages-build-deployment`) sur `main` après la fusion ; il ne s'agit pas du workflow quotidien PFL.
- Les journaux du workflow quotidien montrent quatre événements traités et 13 propositions de rapprochement. Le rapport enregistré indique `proposals_created: 0`, `proposals_skipped: 13`, `blocked: 0`, `agenda_writes: false` et `automatic_publication: false`. Les journaux consultés ne fournissent aucune mesure de combats observés.
- Les variables de garde suivantes étaient à `true` dans les étapes PFL de ce run : `PFL_CREATE_RECORD`, `PFL_CREATE_PUBLISH`, `PFL_UPDATE_RECORD`, `PFL_UPDATE_PUBLISH`, `PFL_CARD_RECORD`, `PFL_CARD_PUBLISH`, `PFL_APPLY`, `PFL_PUBLISH` et `PFL_FALLBACK`. Les journaux indiquent que les runners de création et de mise à jour n'ont enregistré ni publié de proposition ; la création de cartes a trouvé zéro candidat (`cartes_candidates=0`) et n'a effectué aucun appel d'enregistrement.
- Le rapport de rapprochement a été enregistré dans le journal d'ingestion, mais sans écriture dans l'agenda. Les 13 propositions ont été ignorées ; le rapport n'indique aucun élément bloqué. Les journaux examinés ne permettent pas d'affirmer qu'une anomalie PFL Lyon a été spécifiquement bloquée.
- Le script de publication PFL a été appelé avec son option de publication, mais le rapport indique `automatic_publication: false` et aucune proposition créée ; aucune publication PFL effective n'est établie par ce run.
- Le workflow distinct `pfl-reconciliation.yml`, run `50476560884`, a échoué pendant l'installation des dépendances : Playwright 1.56.1 indique ne pas prendre en charge Chromium sur `ubuntu26.04-x64`. Le workflow quotidien utilise Ubuntu 24.04 et a réussi lors du run examiné. Cet échec secondaire ne démontre pas une panne générale de la collecte PFL et doit être traité séparément.
- Ces résultats datent d'avant la fusion de #116. Le comportement des appels PFL après application du nouveau droit doit être observé dans un prochain run planifié, sans déclencher manuellement de workflow d'écriture.

### Point de reprise

1. Observer en lecture seule le prochain run quotidien après #116 : appels d'enregistrement, propositions, résultats de publication et éventuels refus. Ne pas provoquer de run d'écriture pour ce contrôle.
2. Resynchroniser la PR #112 avec `main`, mettre à jour sa description devenue partiellement obsolète, puis refaire une revue de son diff et de ses contrôles avant toute décision distincte de fusion.
3. Resynchroniser et contrôler la PR #119 avant de décider de sa fusion. Tant qu'elle n'est pas fusionnée et déployée, l'ancienne interface publique peut encore être présente.
4. Traiter séparément les permissions atypiques sur des objets internes, l'exposition de la fonction de consultation des rapports PFL et l'échec du workflow secondaire.
5. Mettre à jour ce fichier à la fin de la présente mission documentaire. Aucune modification d'`AI_CONTEXT.md` n'est requise par les constats de ce relevé : aucune règle durable nouvelle n'a été décidée.



## 23. Référentiel des sources — première consolidation documentaire (19 décembre 2026)

### Référence GitHub vérifiée

- `main` était au commit `421951961ee9816f8f4a1d0a90b2ad547a9e9255`, fusion de la PR #112, datée du 19 décembre 2026 à 14:31:37 UTC.
- Au relevé initial de cette section, les PR ouvertes identifiées étaient #109 et #119 ; toutes deux étaient en brouillon et non fusionnées. La PR documentaire #121 a été ouverte ensuite sur la branche dédiée et reste elle aussi en brouillon. Les changements de ces PR ne font pas partie de `main`.
- La PR #109 concerne notamment la publication atomique des positions PFL et modifie des modules de collecte, un workflow, des tests et une proposition SQL. Son périmètre et ses conséquences doivent être examinés séparément.
- La PR #119 concerne le retrait de l'affichage public des rapports PFL. Elle est documentaire / interface et reste non fusionnée au relevé.
- Cette consolidation documentaire ne valide ni la fusion de ces PR ni une publication PFL en production.

### Sources retrouvées dans le code

- `collector/discover.py` déclare les listings UFC, PFL, ARES et Hexagone comme sources officielles, et BoxeMag comme source secondaire. Ce script produit un rapport local en lecture seule, avec une couverture explicitement partielle ; il ne constitue pas à lui seul une chaîne de publication.
- Les collecteurs PFL utilisent les fiches officielles PFL et conservent une provenance BoxeMag pour certains compléments de date. Le code de découverte PFL autorise le domaine BoxeMag, extrait une date complète et conserve `boxemag_date` et `boxemag_url`.
- `collector/v2.py` déclare les adaptateurs Sherdog et Tapology, ainsi que plusieurs fonctions de publication, comme non implémentés dans le rapport exploratoire.
- Sherdog apparaît dans des références de fiches et de palmarès historiques ; cela ne prouve pas l'existence d'un adaptateur actif.
- ARES et Hexagone disposent d'une découverte de listing dans le script exploratoire ; une chaîne quotidienne complète de publication n'est pas établie par ce constat.

### Documentation ajoutée

Le nouveau [référentiel de gestion des sources](SOURCE_MANAGEMENT.md) rassemble l'inventaire initial, la couverture observée, les distinctions entre intégration et fiabilité, les règles de réconciliation par champ, l'indépendance des sources, la résolution des dates sans année, la publication progressive, l'actualisation et les investigations restantes.

Ce document est un référentiel initial fondé sur les preuves disponibles dans le dépôt. Il ne prétend pas constituer un inventaire exhaustif ni une architecture technique déjà implémentée. Les capacités inconnues sont marquées comme telles.

### Périmètre et limites de la mission

- Mise à jour documentaire uniquement : aucun code applicatif, workflow, migration, fonction SQL, variable ou donnée Supabase modifié.
- Aucun workflow GitHub Actions déclenché volontairement et aucun test applicatif lancé dans le cadre de cette consolidation.
- Aucune source externe n'a été interrogée pour évaluer sa disponibilité ou ses conditions d'accès.
- La définition détaillée des adaptateurs UFC, la couverture réelle ARES/Hexagone, les dépendances entre sources et le modèle de provenance en production restent à auditer.

### Point de reprise proposé

1. Compléter l'inventaire à partir de tous les adaptateurs et workflows réellement actifs, en séparant les scripts exploratoires des chaînes planifiées.
2. Construire les profils de fiabilité par champ, organisation et source, ainsi que le graphe de dépendance entre sources.
3. Auditer le modèle de provenance existant dans Supabase et le cycle de vie des propositions.
4. Définir puis tester la réconciliation multi-sources, en commençant par les dates sans année.
5. Revoir ensuite les règles de publication PFL, en tenant compte des PR #109 et #119 sans présumer de leur intégration.


## 24. Audit indépendant des sources, collecteurs et workflows — 19 décembre 2026

### Référence et périmètre

- Code audité : `main` au commit `421951961ee9816f8f4a1d0a90b2ad547a9e9255`.
- PR #121 : ouverte et en brouillon, branche `docs/source-management-reference-20261219`, tête documentaire actualisée après cet audit ; aucune fusion.
- Référentiel détaillé : [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), section 14.
- Audit en lecture seule des fichiers UFC/PFL, des workflows et de journaux GitHub Actions. Aucun code, test, workflow, secret, permission, migration ou donnée Supabase n'a été modifié.
- Le relevé agrégé Supabase communiqué par Perplexity (dont 373 propositions et 89 combattants) n'a pas été intégralement revérifié indépendamment ; ces chiffres restent attribués à ce relevé.

### UFC — état corrigé

La chaîne UFC comporte une collecte quotidienne en lecture seule, une journalisation distincte, un contrôle du publieur et un exécuteur de publication `publisher_run.py`. La capacité de publication est donc raccordée dans le code, mais son activité dépend des propositions admissibles et des garde-fous SQL.

Le run UFC #192 du 19 décembre a réussi : six événements inchangés, deux en surveillance, zéro erreur ; rapport journalisé ; contrôle du publieur `disabled_verified` ; exécuteur appelé mais résultat `no_eligible_proposals`, zéro publication. Ce run ne démontre aucune publication métier.

Le fichier `collector/daily_refresh.py` contient une ancienne voie d'application directe avec `--apply`, mais aucun appel n'a été retrouvé dans les workflows examinés. Le workflow manuel `daily-refresh-write.yml` utilise la chaîne de rapport/journalisation/contrôle/publieur ; il ne lance pas ce fichier ancien.

### PFL — découverte, rapprochement et publication

Le run de découverte du 19 décembre a détecté 145 liens d'événements, consulté 50 fiches et laissé 95 liens non inspectés. Le rapport mentionne 23 candidats avec métadonnées, 19 nouveaux candidats, cinq événements existants identifiés, 26 candidats à revoir et un événement à venir. Les catégories du rapport ne doivent pas être supposées disjointes.

Le code de découverte peut attribuer l'année courante à des dates PFL passées sans année via `current_year_for_past_date`. Cette méthode apparaît dans les journaux du 19 décembre. Le rapprochement PFL est plus prudent et peut laisser la date inconnue. Le publieur PFL reste bloqué par ses garde-fous et ne publie pas les combats.

Une erreur événementielle dans le rapport de réconciliation peut empêcher la sauvegarde globale lorsque `--apply` est utilisé et que le rapport contient des erreurs ou une couverture incomplète. Les résultats des autres événements peuvent néanmoins avoir été construits localement.

### PFL News — moindre privilège

Le script `pfl_news_refresh.py` est une simulation en lecture seule dans le code examiné. Son workflow lui transmet cependant `SUPABASE_SERVICE_ROLE_KEY`. C'est un sujet de moindre privilège à traiter séparément ; aucune clé n'a été consultée et aucune permission n'a été modifiée.

### Fichier de secours et provenance

La relecture de `mma-data.json` confirme 19 événements et 32 cartes, dont 30 au niveau `official` et deux au niveau `secondary`. Trois cartes portent une mention textuelle d'absence d'un relevé ou d'une fiche UFC plus récente tout en conservant le niveau officiel.

Les comptages Supabase annoncés par Perplexity — notamment 373 propositions et 89 combattants — restent des chiffres rapportés, non recalculés indépendamment dans cette mission.

### Point de reprise

1. Relire le diff documentaire complet de la PR #121 et ses contrôles automatiques.
2. Traiter les corrections de dates UFC/PFL dans une PR technique distincte, avec tests de bascule d'année.
3. Examiner les droits minimaux du workflow PFL News sans exposer ni modifier de secret pendant l'audit.
4. Concevoir une isolation des erreurs PFL par événement compatible avec l'intégrité transactionnelle.
5. Cartographier séparément les fonctions SQL et les PR #109 et #119 avant toute décision concernant la publication PFL ou l'interface publique.
6. Ne pas fusionner la PR #121 automatiquement : la revue finale du diff et des contrôles reste nécessaire.

## 25. Vérifié — revue finale de la PR #109 et contrôle Supabase ciblé (20 décembre 2026)

### Référence GitHub et état des PR

- `main` est au commit `1498e253acb67475d7f687687c920ef27c263e3e`, issu de la PR #122 (fiabilité des dates UFC/PFL).
- La PR #109, « feat(pfl): publish complete card positions atomically », est ouverte, en brouillon et non fusionnée. Sa tête est `987d8b89b4707a98cdce04d1cbf1fa53ce5f227c` ; sa base est le commit courant de `main`. GitHub la signale comme fusionnable. Elle contient 62 commits et 20 fichiers modifiés (5 890 ajouts, 26 suppressions).
- Aucune revue soumise ni aucun fil de revue en ligne n'a été retourné par GitHub lors du contrôle.
- Les quatre contrôles PR associés à la tête `987d8b89` ont réussi : tests PFL isolés, régressions PFL, vérification navigateur de l'agenda et tests du collecteur.
- Les journaux contrôlés indiquent 982 tests et 1 285 sous-tests réussis dans les suites Python concernées, l'intégration PostgreSQL 17 réussie sur PostgreSQL 17.12 et 8 tests Playwright réussis. Ces résultats portent sur les environnements CI, pas sur Supabase de production.
- Le workflow indépendant « Découverte MMA - test sans écriture », run `50554598937`, était encore en cours lors du dernier contrôle. Il ne fait pas partie des quatre vérifications PR ci-dessus.
- La PR #119 reste ouverte et en brouillon. La PR #121 a été fusionnée le 19 décembre ; la PR temporaire #123 a été fermée sans fusion.

La description de la PR #109 est en retard sur son code : elle cite encore l'ancien commit `e8cf553f8784a0e8f2bb958743d5e3e12627e0c5` et les résultats de tests correspondants. La tête actuelle est `987d8b89`. La description n'a pas été modifiée pendant cette mission.

### Revue technique de la PR #109

- La découverte navigateur calcule des empreintes SHA-256 du HTML après expurgation des éléments sensibles. Le rapprochement Python recalcule les empreintes, contrôle les métadonnées et ne qualifie les preuves de `verified` qu'en cas de concordance.
- Le plan de positions est construit sans écriture. Les identités ambiguës, les collisions ou les cas où l'ancienne clé ASCII ne représente pas fidèlement les noms bloquent le plan. Les tests couvrent notamment les variantes accentuées et les collisions de clés.
- Le SQL proposé revérifie le rapport enregistré, son empreinte et sa fraîcheur, la source officielle, le snapshot des cartes et des combats, les doublons et les positions finales. Il applique les ajouts et déplacements dans une transaction PostgreSQL, avec journalisation et idempotence.
- La fonction proposée est `SECURITY DEFINER`, fixe `search_path` à une valeur vide, fixe le fuseau à UTC et limite l'attente de verrou à trois secondes. La politique de publication est créée désactivée par défaut ; l'exécution de la fonction est accordée à `service_role` seulement dans le SQL proposé.
- Le SQL utilise encore la normalisation ASCII historique. Le planificateur Python bloque les cas où cette clé n'est pas une représentation fidèle et bijective des identités de l'événement. Cette protection est testée, mais l'unification complète des règles Python/SQL reste un chantier distinct.
- La fonction prend des verrous de table `SHARE ROW EXCLUSIVE` sur six tables. Cela protège la séquence transactionnelle mais peut bloquer temporairement d'autres écritures sur ces tables, y compris pour d'autres organisations. Les tests actuels ne constituent pas un test de charge ou de concurrence en production.
- En cas de résultat RPC incertain, le publieur Python arrête les appels de publication suivants de cette même exécution, les marque non tentés et ne relance pas aveuglément. Les deux étapes PFL suivantes du workflow (`pfl_publisher.py` et `pfl_fallback_sync.py`) sont actuellement neutralisées dans le code examiné ; elles ne publient ni ne synchronisent de données.

Aucun défaut bloquant n'a été démontré dans les éléments examinés. Cette conclusion ne vaut ni validation de production ni autorisation de fusion ou d'activation.

### Supabase de production — vérification en lecture seule du 20 décembre

- Une requête de catalogue exécutée en lecture seule sur le projet `mma-agenda` (PostgreSQL 17.11) n'a trouvé ni la table `public.pfl_position_publication_policy` ni la fonction `public.publish_pfl_position_reconciliation_v1(uuid,text,boolean)`.
- En conséquence, aucun propriétaire ni droit d'exécution effectif ne peut être vérifié pour cette fonction : elle n'existe pas dans le catalogue au moment du contrôle.
- Le fichier SQL reste une proposition dans la branche de la PR #109. Aucune migration, table, fonction, politique, variable, donnée ou publication de production n'a été modifiée pendant cette mission.
- La valeur de la variable GitHub Actions `PFL_POSITION_PUBLISH` n'a pas pu être vérifiée. Ne pas l'activer : si elle vaut `true` alors que la fonction reste absente, l'appel RPC du workflow échouera. Le mode prévisualisation est sélectionné lorsque la variable n'est pas exactement `true`.

### Conclusion et point de reprise

1. Conserver la PR #109 ouverte et en brouillon. Les contrôles CI sont verts, mais la dépendance SQL de production est absente.
2. Avant toute fusion, vérifier dans GitHub que `PFL_POSITION_PUBLISH` est absente ou désactivée ; cette vérification reste à faire.
3. Traiter séparément la migration SQL : comparaison au schéma réel, vérification du propriétaire et des droits effectifs, revue du verrouillage global et autorisation explicite avant toute application.
4. Mettre à jour la description de la PR #109 pour qu'elle cite la tête `987d8b89` et les résultats actuels.
5. Reprendre ensuite la revue de la PR #119 et les autres chantiers de la feuille de route. Ne pas confondre l'intégration de #121 et #122 avec la fusion de #109 ou #119.


## 26. Vérifié — état après fusion de la PR #126 et reprise du chantier PFL (20 décembre 2026)

### Référence GitHub et restauration des migrations

- `main` pointe sur le commit `d6fbd78c0cdcb03a4d25fc061e2a96e066aa6b78`, issu de la fusion de la PR #126 (« db: restaurer les 23 migrations historiques manquantes »).
- La PR #126 a restauré 23 fichiers SQL historiques et actualisé `docs/SUPABASE.md`. Elle est fusionnée ; cette section consigne son état après contrôle.
- Contrôle croisé en lecture seule : 35 fichiers `supabase/migrations/*.sql` sur `main` et 35 migrations enregistrées en production. Versions et noms correspondent exactement (35/35).
- Les migrations historiques restaurées étaient déjà enregistrées en production. Aucune migration n'a été réappliquée pendant cette mission ; aucun `db push`, `migration repair`, `apply_migration` ou SQL d'écriture n'a été exécuté. Le schéma, les données, les permissions et la configuration Supabase n'ont pas été modifiés.
- Cette concordance vérifie l'inventaire des versions et des noms, pas la réexécution des 23 scripts ni leur comportement sur une base vierge.
- Le commit de fusion #126 n'a pas donné lieu à un run GitHub Actions `push` post-fusion identifié lors du contrôle. Les checks PR antérieurs ne doivent pas être présentés comme des tests post-fusion.

### PR ouvertes — état contrôlé après #126

- **PR #109**, publication atomique des positions PFL : ouverte et en brouillon, tête `987d8b89b4707a98cdce04d1cbf1fa53ce5f227c`. Comparaison à `main` : branche divergente, 62 commits en avance et 2 en retard ; base commune `1498e253acb67475d7f687687c920ef27c263e3e`. Elle porte des changements de collecte, d'identité, de rapprochement, de publication, de workflow et de tests. La proposition SQL est dans `docs/proposals/`, pas dans les migrations de `main`. La fonction SQL de publication et sa table de politique n'existent pas dans le catalogue Supabase de production lors du contrôle en lecture seule du 20 décembre décrit à la section 25. La valeur de `PFL_POSITION_PUBLISH` reste non vérifiée. Ne pas fusionner, appliquer le SQL ou activer la publication sans revues et autorisations distinctes.
- **PR #125**, migration dédiée de publication atomique PFL : ouverte et en brouillon, tête `e64904ae37a51dfd6b80b676b5001ad532838229`, base enregistrée `bb681522ea2bb28f6b96debae43c7f2ebf47de3a`. Comparaison à `main` : branche divergente, 2 commits en avance et 1 en retard. Elle ajoute `supabase/migrations/20261219235512_pfl_position_reconciliation_v1.sql` et une mise à jour documentaire de 33 lignes. Le SQL est identique au corps de la proposition de la PR #109 après les trois lignes d'en-tête propres à la migration. La migration `20261219235512` n'est pas enregistrée en production et n'a pas été exécutée. Le contrôle retrouvé sur la tête de cette branche est le workflow « Vérifier l'agenda », job `browser` réussi ; aucun test d'exécution de cette migration PostgreSQL n'est établi. La description et le statut documentaire de la branche doivent être actualisés après #126 avant toute décision.
- **Risque SQL commun aux PR #109 et #125** : la fonction proposée prend des verrous de table `SHARE ROW EXCLUSIVE` sur six tables partagées (`events`, `event_cards`, `fights`, `proposals`, `proposal_decisions`, `publication_log`). Ces verrous peuvent bloquer temporairement des écritures concurrentes d'autres organisations, dont UFC. Le délai de trois secondes borne l'attente d'acquisition, pas la durée de détention des verrous. Le risque doit être évalué avant toute application en production.
- **PR #119**, retrait de l'interface publique des rapports PFL : ouverte et en brouillon, tête `fd0d5dac35020f6181aa0784c6b89f542f0b15dc`. Comparaison à `main` : branche divergente, 1 commit en avance et 7 en retard. Elle retire l'affichage et l'appel navigateur, mais ne modifie pas les droits SQL. Le contrôle Supabase en lecture seule antérieur a trouvé la fonction `public.pfl_reconciliation_reports_v1()` exécutable par `anon` et `authenticated`. Le retrait de l'interface ne supprime donc pas l'accès API direct. La portée et la sensibilité de ce retour restent à traiter séparément ; aucune vulnérabilité exploitable n'est affirmée sur ce seul constat.
- Les PR #109, #119 et #125 ne sont pas fusionnées. Les comparaisons ci-dessus sont des constats ponctuels sur le `main` au commit `d6fbd78` ; elles doivent être refaites avant toute décision.

### Périmètre des vérifications et limites

- Contrôles effectués en lecture seule sur GitHub et Supabase pour la référence de `main`, les PR, les comparaisons de branches, l'inventaire des migrations et le catalogue SQL.
- La comparaison du SQL #125 avec la proposition #109 confirme l'identité du corps du texte, pas sa validité d'exécution PostgreSQL ni sa sûreté en concurrence.
- Aucun code applicatif, workflow, migration, fonction SQL, variable, secret, permission, donnée Supabase ou publication métier n'a été modifié.
- La variable `PFL_POSITION_PUBLISH` n'a pas été lue. Ne jamais demander ni consigner sa valeur secrète ou tout autre secret ; son état peut être contrôlé sans révéler de valeur dans un rapport.
- Aucune conclusion de déploiement public ou de publication PFL effective ne découle de ces vérifications.

### Point de reprise actualisé

1. Reprendre la PR #125 en lecture seule sur la base de `main` au commit `d6fbd78` : examiner les conflits potentiels, le diff documentaire, le SQL et le risque des verrous globaux. Ne pas synchroniser la branche ni modifier son contenu sans autorisation distincte.
2. Déterminer si la stratégie de verrouillage de la publication PFL doit être limitée aux lignes ou événements concernés, ou si un autre mécanisme transactionnel est préférable. Toute proposition doit être justifiée par des tests de concurrence représentatifs avant application.
3. Reprendre la PR #109 après clarification de sa dépendance SQL et de son grand écart avec `main`. Ne pas confondre l'intégration du code Python avec l'installation de la fonction SQL en production.
4. Resynchroniser et revoir la PR #119 ; traiter séparément les droits de la fonction de consultation PFL.
5. Contrôler avec Perplexity qu'il utilise les versions actuelles de `AI_CONTEXT.md` et `PROJECT_STATUS.md` depuis `main`, et lui demander un état de reprise qui cite les commits, PR et preuves consultés. La lecture correcte des documents doit être démontrée dans sa réponse ; elle ne peut pas être déduite de leur seule présence dans son espace de travail.
6. Aucune mise à jour d'`AI_CONTEXT.md` n'est requise par cette mission : aucune règle durable nouvelle n'a été décidée. Réexaminer ce besoin uniquement si le contrôle de collaboration révèle une lacune de règle ou de procédure.
7. La prochaine modification documentaire ne doit être intégrée à `main` qu'après revue de cette PR dédiée et autorisation explicite de fusion.

## 27. Corrections SQL, tests PostgreSQL et remplacement de la PR #125 par #128 — 20 décembre 2026

### Références GitHub

- `main` est au commit `21b68234cb2608a3fb22f4f60bc622f73c7bfbdf`, après fusion de #127.
- La PR #125 a été fermée sans fusion après constat d'un diff GitHub incohérent : son objet conservait une base SHA historique `bb681522ea2bb28f6b96debae43c7f2ebf47de3a` et affichait 29 fichiers, alors que la comparaison avec le `main` courant en montrait cinq.
- Pour éliminer cette ambiguïté, la branche propre `feat/pfl-position-reconciliation-clean-20261220` a été créée directement depuis `main` au commit `21b68234`. Son commit initial est `e04870fb4a5ae6666208c77801b1e4eb82bd1dc8`.
- La PR #128, « db(pfl): ajouter la migration de publication atomique des positions », remplace #125. Elle est ouverte et en brouillon, ciblée sur `main`, avec une base SHA égale à `21b68234`.
- Contrôle croisé de la PR #128 : l'objet GitHub annonce cinq fichiers modifiés ; la liste de fichiers de la PR et la comparaison explicite `main...branche` concordent exactement. Aucun commit de retard ; la branche propre contient un commit au-dessus de `main`.
- Les cinq fichiers sont : `.github/workflows/collector-tests.yml`, `collector/test_pfl_position_migration_contract.py`, `docs/PROJECT_STATUS.md`, `supabase/migrations/20261219235512_pfl_position_reconciliation_v1.sql` et `tests/postgres/pfl_position_migration.sql`.
- Les 23 migrations historiques restaurées dans #126 ne figurent pas dans le diff de #128.

### Corrections de la migration

- Ajout de `pfl_position_is_int32_v1(jsonb)`, qui n'accepte que les nombres JSON entiers exacts, non négatifs et compris entre 0 et 2147483647.
- Le validateur est appliqué aux positions des snapshots de cartes actives, aux positions cibles et aux positions courantes des combats avant toute conversion en `integer`.
- Les verrous globaux `SHARE ROW EXCLUSIVE` sur six tables ne sont désormais pris qu'en mode `p_apply = true`. Une prévisualisation SQL ne les acquiert pas.
- En mode publication, les verrous restent détenus jusqu'à la fin de la transaction pour protéger le déplacement temporaire des positions et les écritures atomiques. Le test de concurrence confirme qu'ils bloquent effectivement une écriture concurrente sur `fights`.

### Tests et résultats

- Le fixture `tests/postgres/pfl_position_migration.sql` importe directement la migration versionnée, et non la copie de proposition historique.
- Il reprend les tests d'intégration PFL existants et ajoute les refus de positions fractionnaires, négatives, hors plage et de types JSON incorrects sur les snapshots de cartes, positions cibles et snapshots courants.
- Il vérifie qu'une prévisualisation n'acquiert aucun des six verrous et qu'une publication en mode apply les conserve pendant la transaction.
- Le workflow `.github/workflows/collector-tests.yml` démarre PostgreSQL 17 jetable, sans secret de production ni connexion Supabase. Un second processus `psql` vérifie la contention réelle entre deux sessions indépendantes.
- Sur le commit de code/workflow `c154d17955282a512b93876f9663c21fa440cf1f`, les quatre workflows CI ont réussi : vérification de l'agenda, tests Python du collecteur, tests PFL isolés sans secrets et régressions du sélecteur. Les nouveaux checks propres à la PR #128 doivent être examinés avant toute fusion.
- Le fixture PostgreSQL 17 a réussi ; le journal CI confirme que l'écriture concurrente a été annulée par `lock_timeout`.
- Ces tests portent exclusivement sur une base CI jetable. Ils ne constituent pas une application ou un test sur la base de production Supabase.

### Garde-fous et point de reprise

- Aucune migration n'a été appliquée sur Supabase ; aucune donnée, permission, variable ou secret n'a été modifié. Aucune publication métier n'a été déclenchée.
- Aucune valeur de `PFL_POSITION_PUBLISH` n'a été lue ou exposée.
- La PR #109 reste distincte et non fusionnée.
- La PR #125 est fermée sans fusion ; la PR #128 est la PR de remplacement, ouverte en brouillon et soumise à revue.
- La fusion GitHub, l'application de la migration en production et l'activation de la publication restent trois décisions distinctes nécessitant des autorisations explicites.

## 27.1. Corrections après revue des verrous de la PR #128 — 20 décembre 2026

### Prévisualisation réellement non bloquante

- En mode `p_apply = false`, la fonction ne prend plus de verrou de ligne sur la politique de publication, `events`, `ingest_runs` ou les combats actifs de `fights`.
- En mode `p_apply = true`, les verrous de lignes nécessaires sont pris explicitement avant la comparaison et la modification des combats.
- La prévisualisation ne prend ni les verrous de ligne sur la politique et les données métier, ni les six verrous globaux de publication, ni le verrou de table de `ingest_runs`.
- Le workflow CI ajoute un test multi-session : pendant qu'une prévisualisation conserve sa transaction ouverte, des écritures concurrentes sur `events`, `fights`, `ingest_runs` et la politique de publication doivent réussir sous un `lock_timeout` court.

### Protection contre l'arrivée d'un rapport plus récent

- En mode publication uniquement, la fonction prend `LOCK TABLE public.ingest_runs IN SHARE MODE` avant les verrous des tables de l'agenda et avant la lecture du rapport.
- Ce verrou empêche une insertion concurrente dans `ingest_runs` entre la vérification du rapport le plus récent et la fin de la transaction de publication. Il ferme la fenêtre de concurrence identifiée lors de la revue.
- Le verrou est global à la table : il peut retarder temporairement l'enregistrement de rapports de collecte, même pour d'autres organisations. Il ne bloque pas les lectures ordinaires. La transaction de publication doit donc rester courte.
- L'ordre de verrouillage commence par `ingest_runs`, puis les tables de l'agenda, conformément au chemin des fonctions d'enregistrement des rapports qui créent leur ligne `ingest_runs` avant de traiter les propositions.
- Le workflow CI ajoute un test multi-session qui vérifie que l'insertion concurrente d'un nouveau rapport est effectivement bloquée par `lock_timeout`, tandis que les écritures concurrentes sur l'agenda restent protégées par les six verrous existants.

### État de validation

- Les tests du fixture PostgreSQL vérifient l'absence des verrous de table de publication en prévisualisation et la présence du verrou `SHARE` sur `ingest_runs` en publication, en plus des six verrous de l'agenda.
- Sur la tête de code `ca677c1f1dfc21ba1df2437f9cf4d7be6aef74cd`, les quatre workflows GitHub Actions ont réussi : « Vérifier l'agenda » (run `50567724986`), « PFL selector regressions » (`50567724992`), « Tests PFL isolés sans secrets » (`50567724993`) et « Vérifier les modules Python du collecteur » (`50567724731`).
- Le fixture complet a réussi sur PostgreSQL 17.12. Le test multi-session confirme que les écritures concurrentes sur la politique, `events`, `fights` et `ingest_runs` passent pendant une prévisualisation ouverte ; en mode publication, l'écriture sur `fights` et l'insertion d'un nouveau rapport sont bloquées par `lock_timeout`.
- Aucun SQL n'a été exécuté sur Supabase de production. Aucune migration n'a été appliquée, aucune variable/permission/donnée n'a été modifiée et aucune publication PFL n'a été activée.
- La PR #128 reste ouverte en brouillon. La fusion GitHub, l'application de la migration et l'activation de la publication restent trois décisions distinctes.


## 28. Vérifié — reprise documentaire après les PR #127 à #132 (20 décembre 2026)

### Référence GitHub

- Le commit de référence de `main` est `62f0bf855a3076a73e0fd5cedb785629e936ed23`, issu de la fusion squash de la PR #132.
- Les PR #127 à #132 sont fusionnées :
  - #127 — actualisation documentaire après la restauration des migrations ; commit de fusion `21b68234cb2608a3fb22f4f60bc622f73c7bfbdf`.
  - #128 — migration de publication atomique des positions PFL ; commit `a1b0ca46e451199a848b9621b3805cb175907fce`.
  - #129 — workflow de réparation manuelle de l'historique des migrations ; commit `da50e76d75c46df137f798eb51eb2f4ab15d9ed0`.
  - #130 — compatibilité avec l'en-tête LOCAL DB de Supabase CLI v3 ; commit `ab0908d9c124bdbd8f10a2dab44a565e8d285c79`.
  - #131 — lecture de l'historique Supabase au format JSON ; commit `d3717aadde32a9847cf20818c5ea2689fb29001a`.
  - #132 — renforcement des garde-fous de réparation ; commit `62f0bf855a3076a73e0fd5cedb785629e936ed23`.
- Les deux PR applicatives ouvertes retournées par le contrôle GitHub sont #109 et #119. Elles sont toutes deux en brouillon et non fusionnées. La PR documentaire #133 est également ouverte en brouillon pour revue de cette actualisation.

### Migration PFL — présence en production

- Le projet Supabase `mma-agenda` (`wxrxjwfktdviiasixupk`) est `ACTIVE_HEALTHY`, PostgreSQL 17.11, lors du contrôle du 20 décembre.
- La liste des migrations de production contient la version `20261219235512`, nommée `pfl_position_reconciliation_v1`. Cette version correspond à la migration ajoutée par la PR #128, fusionnée le 20 décembre.
- Ce constat confirme la présence de l'entrée de migration dans l'historique Supabase. Il ne constitue pas, à lui seul, un test fonctionnel de publication PFL ni une preuve que le publisher applicatif de la PR #109 est intégré.
- La publication PFL n'est pas déclarée activée. La valeur de `PFL_POSITION_PUBLISH` n'a pas été lue et ne doit pas être déduite de la présence de la migration.

### Réparation de l'historique des migrations

- Le workflow manuel `Réparer l’historique des migrations Supabase`, run `50580351112`, a été déclenché sur `main` au commit `62f0bf8` le 20 décembre ; conclusion GitHub : `success`.
- Son job unique `repair` est terminé avec succès. Les étapes de contrôle avant réparation, de retrait de l'entrée incorrecte, d'enregistrement de la version réelle et de vérification de l'alignement final ont réussi.
- L'étape conditionnelle signalant une reprise nécessaire si l'historique est incomplet a été ignorée (`skipped`). Ce statut est cohérent avec le chemin normal de réparation et ne constitue pas un échec.
- La lecture ultérieure de la liste des migrations Supabase confirme la présence de la version `20261219235512`. Aucun secret ni contenu de variable n'a été lu ou consigné dans ce contrôle.

### PR encore ouvertes — état comparé au `main` courant

- **PR #109**, publisher applicatif PFL atomique : ouverte, en brouillon, non fusionnée. Sa branche `feat/pfl-atomic-position-publisher-20261211` est divergente du `main` courant : 62 commits en avance et 8 en retard ; base commune `1498e253acb67475d7f687687c920ef27c263e3e`. Elle contient le code applicatif, les tests et une ancienne proposition SQL. La migration de production a depuis été versionnée séparément par #128. La fusion de #109 ne doit pas être considérée comme prête : son écart avec `main`, ses dépendances et le recouvrement avec la migration déjà intégrée nécessitent une nouvelle revue.
- **PR #119**, retrait de l'interface des anciens rapports PFL : ouverte, en brouillon, non fusionnée. Sa branche est divergente du `main` courant : 1 commit en avance et 13 en retard ; base commune `6a0cd7a784674b7e17b8980259dc1036a1c1f653`. Elle retire l'affichage et l'appel navigateur, mais ne modifie pas les permissions SQL de `pfl_reconciliation_reports_v1()`. Le contrôle antérieur des permissions reste à reprendre sur l'état actuel de production avant toute décision.

### Limites et précautions

- Les métadonnées GitHub et la liste des migrations Supabase ont été relues directement. Les rapports d'exécution ne doivent pas être confondus avec un test fonctionnel de la chaîne de publication.
- Aucun test de publication PFL réelle, aucune lecture de la valeur de `PFL_POSITION_PUBLISH` et aucune conclusion sur son activation ne sont établis ici.
- Aucune nouvelle écriture Supabase n'a été effectuée pendant cette actualisation documentaire.
- Les anciennes sections datées de ce fichier restent des relevés historiques ; les informations de la présente section les remplacent lorsqu'elles décrivent le même état à une date ultérieure.

### Point de reprise

1. Reprendre #109 en lecture seule : analyser le diff complet sur sa base commune, les 8 commits de retard, les changements déjà intégrés par #128 et les dépendances du publisher. Ne pas synchroniser la branche ni fusionner sans autorisation distincte.
2. Reprendre #119 en lecture seule et réexaminer séparément l'exposition API de `pfl_reconciliation_reports_v1()` et ses droits effectifs.
3. Auditer ensuite les exécutions quotidiennes, les publications et les exports de secours, puis la couverture ARES/Hexagone et la qualité des données.
4. Poursuivre les chantiers d'architecture : registre canonique des combattants, provenance par champ, permissions et comparaison du contenu des migrations historiques.
5. Conserver `AI_CONTEXT.md` sans modification : aucune nouvelle règle durable n'a été décidée pendant cette mission.


## 29. Décisions et nouveaux chantiers prioritaires — état au 21 décembre 2026

### Référence GitHub vérifiée

- `main` a été relu directement au commit `c322ac85fef27350529687e82ae2345fee960220`, issu de la fusion de la PR #109 le 21 décembre 2026 à 02:34 UTC.
- La PR #109 — publisher applicatif PFL et publication atomique des positions — est intégrée à `main`. Les anciennes sections qui la décrivent comme ouverte sont des relevés historiques.
- Au moment du contrôle précédant la création de la présente PR #134, la **PR #119** était la seule autre PR ouverte ; elle était en brouillon et non fusionnée. Elle concerne le retrait de l'affichage public des anciens rapports PFL et ne modifie pas les permissions SQL de la fonction de rapport.
- La présente actualisation documentaire est préparée sur une branche dédiée à partir de ce commit ; elle reste soumise à revue dans sa PR et n'est pas fusionnée.

### Décisions durables du propriétaire

- [RÈGLE HISTORIQUE — remplacée le 24 décembre 2026] Le projet ne retenait alors que les organisations exclusivement consacrées au MMA. Cette exclusion des organisations multidisciplinaires n'est plus la règle active.
- Deux chantiers deviennent prioritaires :
  1. **Nouvelles sources secondaires** : UFCalendar ICS en premier pilote, Next Fight ICS ensuite, API WordPress BoxeMag après vérification, puis Fight Forensics pour un enrichissement historique/statistique.
  2. **Simplification des collectes officielles** : UFC JSON CloudFront, appel AJAX PFL sans navigateur, pages ARES par compétition, API WordPress Hexagone MMA.
- Le pilote UFCalendar commence en mode rapport uniquement : aucune écriture Supabase ni publication. Cette limite est propre au pilote et ne modifie pas la politique générale de publication progressive des sources secondaires définie dans `AI_CONTEXT.md`.
- Une méthode officielle candidate ne remplace pas le collecteur existant avant comparaison, tests et autorisation distincte. Aucune nouvelle source ne doit être présentée comme intégrée tant qu'un adaptateur n'est pas réellement présent sur `main`.
- [RÈGLE HISTORIQUE — remplacée le 24 décembre 2026] Les organisations multidisciplinaires étaient exclues au niveau de l'organisation. Cette règle est remplacée par une qualification distincte des disciplines de l'organisation, de l'événement et du combat.

### État des sources — éléments rapportés par Perplexity, non revérifiés indépendamment ici

Le rapport Perplexity du 21 décembre (tests annoncés entre 06h30 et 06h40, heure de Paris) rapporte les observations suivantes. Elles sont consignées comme pistes de travail et non comme preuves d'intégration ou de disponibilité durable :

- **UFCalendar** : deux calendriers ICS auraient répondu, avec 17 événements UFC et 4 PFL dans l'échantillon. Le rapport décrit des UID, dates de modification, statuts, lieux, cartes et résultats dans les descriptions. La couverture complète, la stabilité et les conditions d'utilisation restent à contrôler.
- **Next Fight** : les calendriers ICS UFC et PFL auraient répondu ; 12 événements UFC auraient été présents dans l'échantillon. Les descriptions contiennent du texte libre et nécessitent une extraction prudente. La couverture d'autres organisations n'est pas établie.
- **BoxeMag** : l'API WordPress `/wp-json/wp/v2/evenement` aurait renvoyé du JSON avec des champs de date, d'organisation, de pays, de combats, d'annulation et de mise à jour. Les identifiants de taxonomie ne sont pas résolus, le contenu de `event_fights` n'a pas été analysé et le filtre de discipline MMA n'est pas démontré.
- **Fight Forensics** : `/api/v1/events` aurait répondu 401 sans clé. Les conditions d'obtention d'une clé et l'éligibilité du projet ne sont pas établies ; la source est envisagée plus tard pour l'historique et les statistiques.
- **PFL** : `pflmma.com/events` aurait renvoyé HTTP 500 pendant le test rapporté. Le rapport ne contient pas d'analyse de journaux permettant d'en établir la cause.
- Perplexity indique n'avoir effectué aucune modification GitHub ou Supabase pendant ces tests. Cette déclaration n'a pas fait l'objet d'un contrôle indépendant des opérations de son environnement.

### État des intégrations établi par la lecture du dépôt

- Au commit de référence, BoxeMag est utilisé dans le code comme complément de date dans le chemin de découverte PFL ; cela ne prouve pas l'intégration générale de son API WordPress.
- Aucun adaptateur UFCalendar, Next Fight ou Fight Forensics n'a été identifié dans le code examiné.
- Les méthodes UFC JSON CloudFront, PFL AJAX direct, ARES par page de compétition et API WordPress Hexagone restent des pistes d'optimisation, pas des remplacements livrés.
- Aucun nouveau schéma Supabase, aucune migration, aucune table et aucune voie de publication ne sont autorisés ou réalisés par ces décisions documentaires.

### Point de reprise

1. Définir et réaliser le pilote UFCalendar en mode rapport uniquement, après vérification de la couverture, des formats, de l'admissibilité des organisations et des règles d'accès.
2. Évaluer ensuite Next Fight ICS, puis BoxeMag WordPress API ; garder Fight Forensics en phase ultérieure et sous réserve de ses conditions d'accès.
3. Pour chaque source secondaire, mesurer les événements couverts, les champs réellement exploitables, les doublons, les divergences et l'indépendance vis-à-vis des autres sources. Conserver la provenance et le statut secondaire.
4. Étudier séparément les quatre optimisations officielles (UFC, PFL, ARES, Hexagone), comparer leurs sorties au collecteur actuel et tester les erreurs, les changements de format et la couverture avant toute décision de remplacement.
5. Reprendre la PR #119 en lecture seule : vérifier son diff et ses contrôles, puis examiner séparément l'exposition API et les permissions effectives de la fonction SQL concernée.
6. Ne lancer aucune écriture Supabase, publication ou activation d'une nouvelle automatisation dans le cadre des pilotes sans autorisation explicite distincte.


## 30. Mise à jour documentaire — méthode optimale de collecte et fiches dédiées (21 décembre 2026)

### Décision durable précisée par le propriétaire

Le propriétaire confirme que la recherche de la méthode de collecte la plus rapide, simple, fiable et maintenable doit être un réflexe permanent pour toutes les sources, officielles comme secondaires. Rechercher périodiquement les API gratuites adaptées, puis les flux structurés et accès directs autorisés, avant de recourir à l'extraction HTML ou au navigateur. Comparer systématiquement couverture, fraîcheur, qualité, stabilité, quotas, coût total, conditions d'utilisation, droits de stockage/réutilisation et facilité de maintenance. Une API n'est pas automatiquement préférable si elle est moins complète, moins fiable ou juridiquement inadaptée.

Aucun collecteur existant ne doit être remplacé sans comparaison documentée, tests de non-régression, retour arrière possible et autorisation explicite. Cette règle ne permet aucun contournement de protections ou de conditions d'accès.

### Documents ajoutés dans la présente PR

- docs/CHANTIER_SOURCES_OFFICIELLES.md : méthode d'évaluation et pistes UFC, PFL, ARES et Hexagone MMA.
- docs/CHANTIER_SOURCES_SECONDAIRES.md : stratégie API-first, UFCalendar, Next Fight, BoxeMag et Fight Forensics, quotas/conditions rapportés et pilote UFCalendar en mode rapport uniquement.

Les résultats commerciaux, quotas et conditions de fournisseurs sont datés du 21 décembre 2026 et doivent être revalidés avant intégration. Ils ne constituent pas une preuve de test authentifié complet ou de disponibilité durable.

### Portée de la mission

Mise à jour documentaire uniquement : aucun code, workflow, secret, paramètre GitHub, schéma, migration, fonction, permission ou donnée Supabase n'est modifié. La PR est laissée ouverte et non fusionnée pour revue.


## 31. Vérifié — fusion de la PR #119 et actualisation du point de reprise (22 décembre 2026)

### Référence GitHub

- Avant la présente mise à jour documentaire, `main` était au commit `279e997a43b810ca1031ade5f4302c8dfcfaa00a`, issu de la fusion squash de la PR #119.
- La PR #119, « chore(site): retirer l'affichage public des rapports PFL obsolètes », a été fusionnée le 22 décembre 2026 à 04:36:03 UTC. Son commit de fusion est `279e997a43b810ca1031ade5f4302c8dfcfaa00a` ; GitHub confirme que ce commit est signé et vérifié.
- La tête fusionnée était `36c42449db1d060708af59e32c7c4f8d176cc4bf`. La PR comportait quatre fichiers modifiés : `index.html`, `supabase-sync.js`, `tests/agenda.spec.cjs` et `docs/ARCHITECTURE.md`.
- Les PR documentaires #134 et #135 sont également fusionnées : #134 au commit `d6c2559653de0afb5aaeadab6113fb8ade4534f5`, puis #135 au commit `384de72ac42ee6e739e0b37703e9b84ccb9297ce`. Elles ont respectivement modifié quatre et six fichiers Markdown.
- La lecture de la liste GitHub des PR ouvertes a retourné une liste vide au moment du contrôle du 22 décembre 2026.

### Retrait des anciens rapports PFL de l'interface

- `index.html` ne contient plus la section « Rapports PFL » ni sa fenêtre d'historique.
- `supabase-sync.js` ne contient plus l'appel navigateur POST à `pfl_reconciliation_reports_v1`, ni les fonctions de chargement et d'affichage des rapports.
- Le test navigateur vérifie l'absence de `#pflReports` et exige que les requêtes REST observées soient des GET.
- Le paramètre de version du script est passé de `?v=4e6bc75` à `?v=fd0d5dac` afin d'invalider le cache du navigateur après la modification de `supabase-sync.js`.
- La documentation d'architecture précise que le navigateur n'interroge plus le rapport PFL et que la fonction RPC reste distincte de l'interface.

### Vérification CI

- Le workflow « Vérifier l'agenda », run #478 (ID `50973196812`), a terminé avec `status=completed` et `conclusion=success` sur la tête `36c42449db1d060708af59e32c7c4f8d176cc4bf`.
- Les contrôles de syntaxe/fichiers, de syntaxe des workflows, des migrations Supabase et les tests navigateur ont réussi. L'étape de dépôt d'artefact a été ignorée (`skipped`), sans empêcher le succès du workflow.
- Ce résultat valide les contrôles CI exécutés sur la tête de PR ; il ne constitue pas un test de production ou un contrôle des permissions Supabase.

### Limites Supabase et sécurité

- Aucune migration, requête d'écriture, modification de fonction, de permission, de variable ou de donnée Supabase n'a été effectuée dans le cadre de la PR #119.
- La fonction SQL `public.pfl_reconciliation_reports_v1()` reste présente : la PR retire uniquement son utilisation dans l'interface navigateur. Elle ne rend pas la fonction privée et ne change pas ses droits d'exécution.
- Un relevé antérieur en lecture seule avait constaté que les rôles `anon` et `authenticated` disposaient du droit `EXECUTE` sur cette fonction. Ce constat est historique et n'a pas été revérifié pendant la fusion de #119 ; ne pas le présenter comme un relevé actuel.
- Le retrait de l'appel navigateur ne constitue donc pas une correction des permissions SQL. L'exposition directe de cette RPC reste un sujet distinct à réexaminer en lecture seule avant toute proposition de restriction.

### État documentaire et point de reprise

- `docs/PROJECT_STATUS.md` est le seul document à actualiser pour consigner cette fusion et le nouvel état de reprise.
- `docs/AI_CONTEXT.md` reste inchangé : aucune nouvelle règle durable ni décision de fonctionnement n'a été introduite par la PR #119.
- Aucune modification de code ou de données n'est autorisée par la présente actualisation documentaire.
- Prochain contrôle pertinent : reprendre en lecture seule les droits effectifs de `pfl_reconciliation_reports_v1()`, distinguer son exposition API de son ancien affichage dans le site, puis présenter les options et leurs conséquences avant toute modification.
- La fusion de la PR #109 a intégré le publisher applicatif PFL, mais ne prouve toujours pas que la publication PFL est activée en production. Ne pas déduire l'état de `PFL_POSITION_PUBLISH` de la présence du code ou de la migration.
- Les chantiers prioritaires sur les sources secondaires et la simplification des collecteurs officiels restent ceux décrits dans les sections 29 et 30 et dans les fiches dédiées.


## 32. Décision métier — enrichissement universel champ par champ et conditions d'affichage (22 décembre 2026)

### Décision du propriétaire

La publication progressive est explicitement étendue à toutes les catégories d'informations de MMA Agenda : événements, dates, lieux, salles, horaires, cartes, sections, combats, positions, combattants, palmarès, statistiques, résultats et autres champs pertinents.

- Chaque champ est recherché d'abord auprès de la source officielle pertinente. Si la donnée officielle manque ou n'est pas exploitable, les sources secondaires admissibles sont consultées et la meilleure observation disponible est retenue selon sa fiabilité pour ce champ, sa fraîcheur, son indépendance et la qualité de sa preuve.
- Chaque champ conserve sa propre provenance, son niveau de fiabilité et son historique. La confirmation ou le caractère officiel d'un champ ne se propage pas aux autres.
- Une donnée secondaire exploitable peut être publiée avec une indication claire de sa provenance et de sa fiabilité. Une donnée officielle ultérieure remplace automatiquement la valeur secondaire du même champ, sans écraser les autres champs non documentés.
- **Un événement n'est visible dans le calendrier public que s'il possède un titre exploitable et une date exploitable.** Ces deux champs peuvent provenir d'une source officielle ou, à défaut, d'une source secondaire admissible.
- Si le titre ou la date manque dans toutes les sources, l'événement reste conservé dans le suivi interne et n'est pas affiché dans le calendrier public.
- Une fois le titre et la date exploitables, les autres champs manquants (lieu, horaires, salle, carte, combats, combattants, palmarès, statistiques, résultats, etc.) ne bloquent pas à eux seuls l'affichage. Ils restent inconnus jusqu'à leur enrichissement. Les contrôles d'identité, de cohérence et d'intégrité restent obligatoires.
- Cette condition titre + date concerne l'événement dans le calendrier public ; elle ne définit pas les critères de visibilité des fiches combattants ou d'autres entités.

### Portée et état de mise en œuvre

Cette décision est intégrée à la documentation de référence dans la présente PR. Elle définit le comportement cible et les exigences pour les prochaines évolutions ; elle ne prouve pas que le code, le schéma Supabase, les collecteurs ou l'interface appliquent déjà toutes ces règles.

Mission documentaire uniquement : aucun code, workflow, secret, paramètre GitHub, schéma, migration, fonction, permission ou donnée Supabase n'est modifié. Le commit de départ vérifié sur main était b18eef31a4063e8e9446720f9798bf635fd3e0e6, après la fusion de la PR #136. Au moment de la rédaction initiale de cette section, le 22 décembre 2026, la PR documentaire #137 était ouverte pour revue et non fusionnée.


## 33. Historique — stratégie des accès gratuits et état des sources (22 décembre 2026)

Actualisation documentaire effectuée le 23 décembre 2026 : les tests manuels UFCalendar rapportés par le propriétaire ont été ajoutés au point de reprise, sans modifier le statut d'intégration dans le code.

### Référence GitHub au début de la mission documentaire

- `main` a été relu directement sur GitHub au commit `ac0863096a5d4fd8b4a7e9c704f53778f446e914`, issu de la fusion de la PR #137.
- La liste des PR ouvertes était vide lors de ce contrôle.
- Les documents de référence ont été récupérés intégralement depuis `main`, notamment `AI_CONTEXT.md`, `PROJECT_STATUS.md`, `ROADMAP.md`, `SOURCE_MANAGEMENT.md` et les deux fiches de chantier des sources.
- Cette section consigne l'investigation documentaire et les tests API manuels rapportés par le propriétaire. Ces tests ne prouvent pas une intégration dans le dépôt, une automatisation, une alimentation Supabase ou une publication.

### Décision du propriétaire sur les conditions d'utilisation et les accès

Le propriétaire a demandé de ne pas écarter automatiquement une source parce que ses conditions d'utilisation sont floues, restrictives ou difficiles à interpréter. Les conditions affichées, les incertitudes et les risques doivent être consignés et présentés, sans abandon automatique de la piste pour ce seul motif.

Cette préférence ne permet pas de contourner une authentification, un CAPTCHA, une protection anti-automatisation, un quota, une limitation de débit ou un blocage technique volontaire. En cas de refus ou de blocage, ne pas insister. L'accessibilité technique ne prouve pas, à elle seule, une autorisation juridique.

### État des sources secondaires — annonces et limites

- **UFCalendar** : le propriétaire indique que son compte affichait le plan « Free », avec 100 requêtes/mois et 10/minute, et qu'il a obtenu sa clé par le parcours normal du fournisseur. Tests API manuels rapportés le 22 décembre : `/v1/orgs` (HTTP 200), `/v1/coverage?org=ufc` et `/v1/coverage?org=pfl` (HTTP 200), `/v1/events?org=ufc&status=upcoming&limit=5` (HTTP 200, cinq événements et pagination), et `/v1/events/3554?include=eta` (HTTP 200, lieu et informations de carte retournés). La requête PFL `status=upcoming` a renvoyé une liste vide ; le propriétaire indique qu'il n'y a pas d'événement PFL futur actuellement et ne souhaite pas de test supplémentaire de fiche PFL. Ces résultats sont rapportés par le propriétaire, pas vérifiés indépendamment par ChatGPT. Les contradictions entre page développeurs, OpenAPI et versions des conditions restent ouvertes ; le compte Free et les tests établissent l'accès technique observé, pas une conclusion juridique. UFCalendar reste une source secondaire. Aucun adaptateur, automatisme, écriture Supabase ni publication n'est établi ; le pilote reste en mode rapport uniquement.
- **Next Fight** : flux ICS par organisation et global précédemment identifiés. La récupération du flux PFL a échoué avec l'outil Perplexity le 22 décembre ; l'investigation a été arrêtée sans insister. Cet échec isolé ne prouve pas une indisponibilité générale.
- **BoxeMag** : endpoint WordPress `/wp-json/wp/v2/evenement` rapporté lors d'un test antérieur. L'outil Perplexity n'a pas pu le récupérer le 22 décembre. Taxonomies et relations des combats non résolues. Un complément de date existe déjà dans le chemin PFL ; aucune intégration générale de l'API n'est démontrée.
- **Fight Forensics** : API lecture seule avec clé gratuite annoncée sur demande. Le fournisseur exige un lien visible vers Fight Forensics sur le site pour accorder la clé. Le propriétaire accepte cette attribution visible. La clé n'a pas encore été demandée ni obtenue ; aucun test authentifié n'est établi.
- **Cito API** : offre gratuite annoncée de 500 appels/mois et 10/minute ; clé de démonstration de 50 appels/jour rapportée dans la documentation. Module UFC annoncé, mais couverture PFL/ARES non démontrée. La limite historique de 30 jours n'est pas confirmée par une source fournisseur suffisamment claire. Aucun compte, clé ou test réel.
- **Organisations** : BKFC et RIZIN restent exclues. OKTAGON et KSW ne doivent pas être intégrées avant vérification de leur admissibilité au regard du périmètre MMA-only.

### Accès officiels et pistes techniques

- UFC : piste JSON CloudFront liée à `event_fmid`, non documentée comme API développeur officielle.
- PFL : appel AJAX interne de carte à comparer en accès HTTP normal ; récupération autonome sans navigateur non démontrée.
- ARES : pages officielles filtrées par `?competition=`, couverture à établir.
- Hexagone MMA : piste WordPress officielle ; l'endpoint n'a pas pu être récupéré par l'outil Perplexity lors de cette passe.
- Ces pistes restent des investigations, pas des collecteurs remplacés ou des intégrations nouvelles.

### Démarches et prochaines étapes

1. Comparer l'API UFCalendar et le flux ICS en lecture seule sur les organisations admissibles, en s'appuyant sur les premiers tests manuels déjà réalisés. Définir ensuite l'adaptateur et son raccordement au moteur commun en mode rapport uniquement, sans écriture Supabase ni publication.
2. Retester normalement les flux Next Fight et l'endpoint BoxeMag, sans insister après un refus.
3. Préparer la demande de clé gratuite Fight Forensics par le parcours normal du fournisseur avec le crédit/lien visible accepté par le propriétaire ; vérifier les endpoints et la couverture avant toute intégration.
4. Vérifier la couverture réelle de Cito, en commençant par UFC ; ne pas supposer PFL/ARES.
5. Vérifier l'admissibilité d'OKTAGON et KSW avant toute collecte retenue.
6. Poursuivre les comparaisons des méthodes officielles UFC, PFL, ARES et Hexagone sans remplacer les collecteurs actuels.
7. Garder toute nouvelle source secondaire en mode rapport tant qu'une autorisation distincte n'a pas été donnée pour une intégration ou une écriture.

- La mise à jour documentaire est proposée dans la [PR #138](https://github.com/Snip693Zz/mma-agenda/pull/138), branche `docs/free-source-access-policy-20261222`. La PR était initialement à la tête `56013de878775dacd1d39ce20c4d3b4684386895` avant les corrections UFCalendar décrites dans la présente actualisation ; vérifier la tête courante directement sur GitHub.

### Portée de la présente mise à jour

Mise à jour documentaire uniquement. Aucun code, workflow, configuration, secret, variable, schéma, migration, fonction, permission ou donnée Supabase n'est modifié. Les annonces des fournisseurs, les constats de code et les tests manuels rapportés par le propriétaire sont distingués. Cette mise à jour documentaire n'a créé ni demandé aucune clé ; l'accès UFCalendar avait été obtenu séparément par le propriétaire.

## 34. Décisions complémentaires — classification MMA et provenance de discipline UFCalendar (26 décembre 2026)

### Référence GitHub et périmètre de la mise à jour

- **[Fait vérifié]** La branche `main` a été relue directement sur GitHub au commit `6ddd290edd1571dfaab849a8138e56d0055aa867`, issu de la fusion de la PR documentaire #144.
- **[Fait vérifié]** Aucune PR ouverte n'a été retournée lors du contrôle préalable à cette mise à jour.
- **[Décision]** La présente actualisation est documentaire uniquement. Elle ne modifie ni le code, ni les workflows, ni les secrets/variables, ni Supabase, ses migrations, ses permissions ou ses données.

### Décisions du propriétaire consolidées

1. **Classification des quatre organisations historiques :** UFC, PFL, ARES et Hexagone MMA sont classées exclusivement MMA pour leurs données issues de sources officielles uniquement. Cette classification suffit à qualifier leurs événements et combats officiels comme MMA. Une indication explicite non-MMA au niveau d'un combat doit toutefois être conservée et signalée comme contradiction. L'exception ne s'étend pas à leurs données secondaires ni aux autres organisations.
2. **UFCalendar :** rôle secondaire complémentaire. Il peut renseigner les champs officiels absents ou inutilisables, sans remplacer une valeur officielle pertinente et actuelle du même champ. Une collecte officielle en échec, partielle ou hors couverture ne prouve pas l'absence d'une donnée officielle.
3. **Visibilité d'un événement :** titre exploitable + date exploitable restent les seuls prérequis de contenu du calendrier public. Aucun critère universel supplémentaire n'exige qu'un combat MMA soit déjà identifié. Un événement mixte ou à carte inconnue peut être affiché ; les combats doivent être qualifiés séparément avant inclusion comme MMA.
4. **Discipline UFCalendar :** la discipline effective du combat peut être utilisée même si elle est héritée de l'organisation, avec une fiabilité secondaire/non officielle et une provenance qui conserve l'incertitude sur son origine.

### Résultat de l'investigation UFCalendar en lecture seule

**Éléments rapportés par Perplexity à partir de la documentation et du code consultés :**
- La documentation de `GET /v1/fights/{id}` décrit le champ `sport` comme « bout override, else the org sport » : la valeur du combat est utilisée lorsqu'elle existe, sinon celle de l'organisation.
- Aucun champ ou indicateur d'origine explicite/héritée n'a été trouvé dans les extraits examinés.
- Lorsque le sport du combat diffère du sport de l'organisation, cela peut indiquer une valeur propre au combat seulement si les deux valeurs sont observées dans le même contexte de collecte. Si elles sont identiques, l'origine ne peut pas être déterminée.
- Le dépôt ne contenait pas de réponse API réelle pour démontrer ce comportement. Les tests de l'adaptateur sont synthétiques.
- L'OpenAPI consulté était une ancienne version 1.0.0 ; les schémas complets de la spécification actuelle n'ont pas été examinés. L'absence absolue d'un champ d'origine n'est donc pas prouvée.
- Aucun appel authentifié, aucune consommation de quota, aucune clé et aucune modification n'ont été utilisés pendant cette mission.
- Dans `sources/ufcalendar/adapter.py`, le champ `row.get('sport')` est actuellement étiqueté `fight.sport` comme origine. Cette étiquette ne démontre pas que la valeur est propre au combat ; c'est un point de correction identifié, pas une correction effectuée.

### Modèle cible à conserver

Séparer la valeur de discipline et l'origine de cette valeur.

- Valeur : `MMA`, `NON_MMA`, `UNKNOWN`.
- Origine : `EXPLICIT_FIGHT_SPORT`, `INHERITED_ORGANIZATION_SPORT`, `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED`, `NONE`.
- Pour UFCalendar, une valeur identique au sport d'organisation reste d'origine indéterminée.
- Une différence ne permet de qualifier la valeur d'explicite que si le sport de l'organisation a été observé simultanément et de manière fiable.
- Le champ doit être décrit par son emplacement fournisseur (`bout.sport`) plutôt que comme preuve d'une origine explicite (`fight.sport`).
- Conserver les valeurs brutes et normalisées, l'emplacement, le sport d'organisation observé, la provenance, la fiabilité et l'incertitude.
- Une valeur effective MMA peut contribuer à qualifier le combat au niveau « secondaire à confirmer » ; elle ne devient pas officielle. Ne pas extrapoler la sémantique du champ combat au champ événement `event.sport`.
- Deux champs ou endpoints UFCalendar ne sont pas deux sources indépendantes.

### État et point de reprise

- Les décisions sont désormais consignées dans `AI_CONTEXT.md`, `ARCHITECTURE_COMMUNE.md` et `SOURCE_MANAGEMENT.md`.
- Le code et le schéma ne sont pas encore adaptés au modèle à deux axes. Le pilote UFCalendar reste rapport seul, manuel, limité à UFC/PFL, sans persistance Supabase ni publication.
- Prochaine étape technique, après revue et autorisation distincte : définir le contrat commun valeur/origine, corriger l'étiquette de provenance UFCalendar, ajouter des tests synthétiques explicites/hérités/indéterminés/non-MMA, puis vérifier l'équivalence du rapport existant. Ne pas commencer cette mise en œuvre dans le cadre de la présente PR documentaire.
- La feuille de route `ROADMAP.md` n'est pas modifiée dans cette PR ; son en-tête et sa référence de commit antérieurs doivent être actualisés lors d'une prochaine synchronisation documentaire.

### Portée de la présente mise à jour

Mise à jour documentaire uniquement. Aucune clé ou requête UFCalendar authentifiée n'a été utilisée ; aucun quota n'a été consommé. Aucun code, workflow, paramètre GitHub, schéma, migration, fonction, permission ou donnée Supabase n'a été modifié. Les constats tirés du rapport Perplexity sont identifiés comme tels et les limites de vérification sont conservées.

## 44. Vérifié — proposition documentaire du contrat commun d'observation (26 décembre 2026)

### Référence et périmètre

- Référence de départ vérifiée : `main` au commit `81ca69d98dbd906046da064b5d859eb2c1f65310`, après fusion de la PR documentaire #147.
- Aucun PR ouvert n'a été retourné au contrôle préalable.
- Cette mission porte uniquement sur la conception et la documentation du contrat commun d'observation.
- Fichiers concernés par la PR documentaire : `docs/ARCHITECTURE_COMMUNE.md` et `docs/PROJECT_STATUS.md`.
- Aucun code, workflow, secret, variable, paramètre GitHub, schéma, migration, fonction, permission ou donnée Supabase n'est modifié. Aucun workflow ni appel UFCalendar authentifié n'est lancé.

### Livrable de conception

- La section 17 de `ARCHITECTURE_COMMUNE.md` formalise une proposition v1 du contrat commun.
- Le modèle distingue l'enveloppe de collecte et les observations individuelles par entité et par champ.
- Il définit les métadonnées de source/connecteur, le périmètre et la couverture réelle au niveau de la collecte et des champs, les statuts de collecte, les identifiants externes et locaux, les valeurs brutes/normalisées, les preuves et les horodatages.
- Il distingue la nature officielle/secondaire d'une source du niveau de fiabilité d'un champ résolu. Le niveau `CONFIRMED` relève du résolveur et exige des sources réellement indépendantes.
- Il formalise les états de valeur et les limites d'interprétation d'une collecte vide, partielle ou échouée. Une absence n'entraîne jamais automatiquement annulation, suppression ou désactivation.
- Il conserve la discipline séparément pour organisation, événement et combat, avec l'origine de la discipline effective UFCalendar et les états d'incertitude déjà décidés.
- Il sépare strictement connecteurs, observations, résolveur et publication.
- Il ajoute un exemple logique fictif et douze groupes de cas de validation préalables à une implémentation.
- Les anciennes formulations contradictoires sur l'obligation d'avoir au moins un combat MMA pour afficher un événement sont remplacées par la règle validée : titre exploitable + date exploitable uniquement.

### Statut et limites

- **Statut : proposition de conception, non encore validée par le propriétaire.** La section 17 ne constitue ni une implémentation, ni un schéma Supabase, ni une autorisation de migration.
- Au moment de la première rédaction de cette section, aucune suite n'avait été exécutée. La revue documentaire ultérieure des fixtures existantes, sans exécution de tests, est consignée en section 45.
- Aucun appel API UFCalendar, aucune lecture/écriture Supabase et aucun workflow n'ont été effectués dans cette mission.
- `AI_CONTEXT.md` n'est pas modifié : aucune nouvelle décision durable du propriétaire n'est introduite. La proposition reste à valider.
- `ROADMAP.md` n'est pas modifié : l'étape 2 reste ouverte jusqu'à la revue et la validation du contrat.

### Point de reprise

1. Faire relire et valider ou corriger la proposition v1 de la section 17 par le propriétaire.
2. Après validation, préparer une mission distincte de validation sur fixtures existantes/documentées, avec périmètre, cas, risques et critères d'arrêt.
3. Concevoir ensuite le résolveur multi-sources champ par champ, sans implémentation avant autorisation.
4. Ne pas modifier le code, les workflows ou Supabase et ne pas effectuer de nouvel appel UFCalendar sans autorisation explicite distincte.
5. Maintenir en pause les travaux spécifiques PFL tant que le devenir de l'organisation n'est pas clarifié.

## 45. Revue documentaire du contrat sur les fixtures existantes (26 décembre 2026)

### Méthode et limites

- Revue en lecture seule de fichiers de `main` : adaptateur et tests UFCalendar, tests de rapprochement UFC, tests d'identité PFL, captures de source et fixtures d'identité.
- Les fichiers de tests ont été lus, mais **aucune suite de tests n'a été exécutée** dans cette mission. Les constats ci-dessous décrivent donc une couverture de tests existante inspectée, pas un résultat d'exécution.
- Les fixtures UFCalendar sont explicitement synthétiques et hors ligne (`sources/ufcalendar/tests/support.py`). Aucune fixture réelle conservée dans le dépôt n'a été identifiée pour les changements UFCalendar examinés.
- Aucune nouvelle collecte, aucun appel UFCalendar, aucune action GitHub de workflow, aucune écriture Supabase et aucune modification du code n'ont été effectués.

### Cas déjà représentés par des tests ou fixtures existants

- **Événement et identifiant fournisseur :** les tests UFCalendar couvrent l'identifiant externe d'événement, les doublons par identifiant, les titres/dates invalides, le fuseau horaire et la conservation de la discipline événementielle brute. Données synthétiques.
- **Combat et identifiant fournisseur :** les tests UFCalendar construisent des combats avec identifiant, ordre, statut, discipline, catégorie de poids, rounds et identifiants de combattants. Ils vérifient aussi les formes incomplètes et les disciplines MMA, non-MMA et inconnues. Données synthétiques.
- **Annulation/rétablissement :** les tests UFCalendar couvrent les changements `fight-cancelled` et `fight-reinstated`, avec identifiant de combat et historique de statut, distincts du statut de l'événement. Données synthétiques.
- **Fusion d'identité :** les tests UFCalendar couvrent une relation d'identifiant combattant source → cible et le maintien de l'incertitude lorsque la base historique ne possède que les noms. Données synthétiques.
- **Changement d'adversaire :** le parseur UFCalendar regroupe un type de changement `opponent-swapped` ; le rapprochement PFL traite un adversaire modifié comme une divergence à examiner, sans publication automatique. Ces tests ne démontrent pas un traitement générique par identifiant externe de combat.
- **Carte absente ou incomplète :** les tests UFCalendar conservent une carte absente comme non résolue ; les tests UFC ne traitent pas une ligne manquante comme une annulation. Les tests PFL bloquent les identités ambiguës et empêchent les suppressions automatiques.
- **Dates et horaires :** les tests UFCalendar couvrent les fuseaux, les changements d'heure et les changements de date locale ; les valeurs insuffisantes restent non résolues.
- **Identité combattant sans identifiant fournisseur :** les vecteurs PFL couvrent de nombreuses variations de noms, collisions et refus de rapprochements incertains. Ils ne constituent pas des identifiants externes stables.

### Lacunes constatées par rapport aux critères de la section 17.12

1. **Aucune fixture commune multi-sources** ne représente un même événement et ses champs observés par une source officielle et une source secondaire.
2. **Aucun test identifié** ne vérifie la priorité officielle champ par champ, le complément secondaire d'un champ absent, ou la conservation d'une valeur officielle valide face à une valeur secondaire plus récente.
3. **Pas de registre d'indépendance des sources** ni de test différenciant deux sources secondaires indépendantes de deux sites qui recopient la même annonce.
4. **Pas de modèle de collecte commun** testé avec statut, couverture globale, couverture par champ, pagination, compteurs et erreurs. Les tests client UFCalendar couvrent certains aspects de pagination/quota, mais pas l'enveloppe proposée en section 17.2.
5. **Pas de test de stabilité d'identité de combat lors d'un changement de position** fondé sur un identifiant externe stable. Les tests UFC/PFL actuels utilisent notamment les paires de noms et les positions.
6. **Les changements de relation** (remplacement d'adversaire, fusion de combattants, redirection d'identifiants) sont couverts par des tests spécifiques UFCalendar/PFL, mais pas encore sous une représentation commune d'observations de relation. La section 17 a été précisée pour représenter ces relations et conserver l'identifiant propre au changement fournisseur lorsqu'il existe.
7. **La provenance exacte du champ fournisseur** n'est pas toujours conservée par l'adaptateur actuel sous forme de chemin brut exploitable. Par exemple, le parseur expose une provenance sémantique `fight.sport`; le contrat cible doit préserver le chemin exact de réponse, documenté pour UFCalendar comme `bout.sport`, sans confondre ce chemin fournisseur avec le chemin canonique MMA Agenda.
8. **Les horodatages source** ne sont pas démontrés comme présents dans les fixtures UFCalendar ; un champ `updated_at` synthétique est ignoré par le test événementiel. Le contrat doit donc conserver `source_updated_at = null` lorsqu'il n'est pas fourni ou vérifiable.
9. **Les fixtures de discipline UFCalendar** testent le sport explicite de l'événement et du combat, mais ne démontrent pas un cas réel où la discipline effective est héritée de l'organisation. L'origine doit rester indéterminée tant que la réponse réelle ne permet pas de la trancher.
10. **Les cas officiels/secondaires concordants et contradictoires** ne sont pas testés de bout en bout dans un résolveur commun, puisque celui-ci n'existe pas encore.

### Ajustement documentaire et verdict

- La proposition de contrat v1 en section 17 est complétée par `observation_kind`, `source_record_id` et une représentation explicite des observations de relation pour les annulations/rétablissements, remplacements d'adversaire et fusions d'identifiants.
- La validation documentaire montre que plusieurs cas sont représentés par des tests spécifiques existants, mais que les fixtures sont essentiellement synthétiques et cloisonnées par collecteur.
- **Verdict : contrat partiellement représentable par les exemples existants ; validation complète non acquise.** Les lacunes listées doivent être couvertes par des fixtures contractuelles communes avant de considérer la v1 prête pour implémentation.
- Aucune modification du code ou des tests n'est incluse dans cette PR. La création de fixtures contractuelles et leur exécution devront faire l'objet d'une mission distincte, après validation du propriétaire et avec autorisation explicite.

### Point de reprise

1. Faire relire la proposition v1 et les lacunes de cette section 45.
2. Après validation, définir un petit jeu de fixtures contractuelles synthétiques, sans réseau ni secrets, couvrant d'abord les cas multi-sources, les priorités champ par champ, les identifiants stables et les relations de changement.
3. Exécuter ces tests hors ligne dans une mission distincte ; ne pas lancer de workflow GitHub ni de collecte réelle sans autorisation.
4. Concevoir le résolveur multi-sources uniquement après validation du contrat et de ses fixtures.

## 46. Validation conceptuelle et préparation des fixtures du contrat d'observation (26 décembre 2026)

### Décision et périmètre

- **[Décision du propriétaire]** Le propriétaire a validé la proposition conceptuelle v1 de la section 17 de `docs/ARCHITECTURE_COMMUNE.md` et autorisé la préparation d'un petit jeu de fixtures contractuelles synthétiques.
- Cette validation porte sur le modèle logique proposé ; elle ne signifie pas que le contrat est techniquement validé, implémenté ou prêt à être consommé par un connecteur.
- Le travail a été réalisé sur la branche `docs/source-observation-contract-20261226` et ajouté à la PR #148, initialement documentaire.

### Fixtures préparées

Le répertoire `tests/fixtures/source_observation_contract/` contient un README et cinq exemples JSON entièrement synthétiques :

1. `01_multisource_field_priority.json` : priorité officielle champ par champ et complément secondaire d'un champ non fourni.
2. `02_source_independence.json` : deux sources secondaires indépendantes concordantes, comparées à deux sites dépendant d'une même annonce.
3. `03_stable_fight_identity.json` : changement de position d'un combat sans changement d'identifiant externe.
4. `04_entity_relations.json` : remplacement d'adversaire et redirection d'identité combattant, sans fusion locale automatique.
5. `05_collection_coverage.json` : collecte complète vide, partielle et échouée, sans inférence d'annulation ou de suppression.

Les URL sont sous `example.invalid` ; aucun événement, combat, combattant ou identifiant réel n'est utilisé. La version reste `1.0-draft` : le contrat logique est validé, mais sa forme technique définitive ne l'est pas.

### Vérifications et limites

- Les cinq fichiers JSON ont été relus depuis la branche et leur syntaxe JSON a été vérifiée par analyse ; ce contrôle ne constitue pas une suite de tests.
- **Aucun test spécifique aux fixtures n'a été écrit ou exécuté dans cette mission.** GitHub a automatiquement déclenché `verify.yml` sur le commit antérieur `2bb64b65f929b949a7177b4b0042f2bb0dcc7eab` ; au dernier contrôle, ses vérifications de fichiers/syntaxe, de workflows et de migrations étaient réussies, tandis que les tests navigateur étaient encore en cours. Le commit documentaire ultérieur `b9507fe09ffc32857d77f8baea23025f2af91731` n'avait pas de résultat de workflow associé retourné au contrôle. Ce workflow automatique n'a pas été lancé manuellement et ne valide pas les fixtures elles-mêmes. Aucune collecte réseau, aucun appel UFCalendar, aucune écriture Supabase et aucune modification du code applicatif n'ont été effectués.
- Aucun schéma JSON formel, résolveur, adaptateur ou mécanisme de publication n'est ajouté.
- La PR #148 reste ouverte et non fusionnée. Sa fusion n'est pas autorisée par la présente décision.

### Point de reprise

1. Écrire dans une mission distincte les tests hors ligne qui vérifient la conformité des fixtures au contrat et les invariants de priorité, d'indépendance, d'identité et de relations.
2. Exécuter uniquement ces tests locaux/hors ligne après autorisation distincte ; ne pas lancer de workflow GitHub ni de collecte réelle.
3. Corriger les fixtures si les tests révèlent une ambiguïté du contrat, puis faire une revue avant toute implémentation du résolveur.
4. Maintenir `AI_CONTEXT.md` et `ROADMAP.md` inchangés à ce stade ; proposer leur synchronisation après validation technique des fixtures.

## 47. Complément des six scénarios contractuels manquants (27 décembre 2026)

### Périmètre réalisé

- **[Décision du propriétaire]** Le propriétaire a autorisé la complétion des six catégories de scénarios identifiées dans le README des fixtures et la section 17.12 de `docs/ARCHITECTURE_COMMUNE.md`.
- Travail réalisé sur la branche `docs/source-observation-contract-20261226`, dans la PR #148. Aucun changement sur `main`.
- Ajout des six fixtures synthétiques `06` à `11` :
  1. date officielle non fournie et repli sur une date secondaire, sans niveau officiel ;
  2. annulation et rétablissement explicites, distincts d'une disparition dans une collecte partielle ;
  3. organisation multidisciplinaire, événement mixte, combat MMA, combat non-MMA et discipline inconnue ;
  4. origine de discipline UFCalendar explicite, héritée uniquement avec preuve directe, ou indéterminée ;
  5. date sans heure comparée à une date/heure avec précision et fuseau conservés ;
  6. identifiant externe absent avec plusieurs candidats locaux, sans rapprochement automatique.
- Le README des fixtures a été actualisé : les onze scénarios sont maintenant inventoriés et les limites restantes sont explicites.
- Le module `tests/test_source_observation_contract.py` contient désormais **13 tests** : les sept tests initiaux et six nouveaux tests couvrant ces scénarios.
- La version reste `1.0-draft`. Ces fixtures ne prouvent pas la forme réelle des réponses fournisseurs et ne constituent pas un résolveur.

### Vérifications CI

- Première exécution après ajout des scénarios : échec du module de contrat, avec deux défauts détectés par les tests (heure absente représentée par omission plutôt que par une valeur nulle explicite ; deux observations du scénario sans identifiant conservaient encore un identifiant fictif). Ces défauts ont été corrigés dans les fixtures.
- Sur le commit `bea016cac29e4d21809d886cf71b84fbee7ffb38`, l'exécution GitHub Actions `#588` (`52025557652`) est terminée avec la conclusion globale **success**.
- Les journaux du job `browser` ont été consultés : le module de contrat a exécuté **13 tests en 0,001 s, tous réussis (`OK`)**. Les 30 tests de contrôle des migrations Supabase, la syntaxe des fichiers, la syntaxe des workflows et les tests navigateur ont également réussi.
- Une exécution de contrôle de la PR sur le commit documentaire suivant (`#590`, `52025658337`) était en cours au dernier relevé ; elle doit être contrôlée sur la tête finale de la PR avant la revue finale.

### Limites et sécurité

- Toutes les nouvelles données sont fictives et utilisent `example.invalid`. Aucun appel réseau, aucun nouvel appel UFCalendar, aucun secret et aucune donnée réelle n'ont été utilisés.
- Aucun résolveur, collecteur applicatif, publication, schéma, migration, fonction, permission ou donnée Supabase n'a été modifié.
- Le seul workflow modifié reste `.github/workflows/verify.yml`, par l'ajout autorisé précédemment de l'exécution du module `unittest`. Aucun workflow n'a été déclenché manuellement.
- `AI_CONTEXT.md` et `ROADMAP.md` restent inchangés : aucune nouvelle règle durable ni décision de feuille de route n'est introduite par les fixtures.

### Point de reprise

1. Vérifier les contrôles CI associés au dernier commit de la PR #148.
2. Effectuer une revue finale du contrat, des onze fixtures, des treize tests et du diff complet avant toute décision de fusion.
3. Ne pas implémenter le résolveur ni modifier Supabase dans cette PR.



## 48. Corrections issues de la revue finale de la PR #148 (27 décembre 2026)

### Corrections apportées sur la branche de la PR

- **[Autorisation du propriétaire]** Corrections limitées à la branche `docs/source-observation-contract-20261226` ; aucune modification de `main` et aucune fusion.
- Formalisation de `source_relationships` dans la section 17.5.1 de `ARCHITECTURE_COMMUNE.md` : relations `independent`, `same_origin`, `unknown`, justification, preuve référencée et source amont pour les republications.
- Règle explicite : une relation absente ou insuffisamment prouvée reste `unknown` ; elle ne peut pas contribuer au niveau `CONFIRMED`. Les domaines ou URL distincts ne démontrent pas l'indépendance.
- Formalisation de chaque entrée `field_coverage` avec `state`, `basis`, `evidence` et `limitation`. Les états `returned`, `not_provided`, `unsupported`, `not_requested`, `unreadable` et `unknown` restent distincts.
- Les onze fixtures ont été adaptées à cette structure. Elles indiquent explicitement `basis=synthetic_fixture`, sans preuve fournisseur réelle, avec une limite déclarée.
- Les tests vérifient la structure des preuves/limites, la correspondance entre observations et couverture déclarée, les relations de lignée et le traitement prudent des relations inconnues.
- Le module passe de 13 à 15 tests `unittest` hors ligne.
- Le README des fixtures, la section 17 de `ARCHITECTURE_COMMUNE.md` et la présente section de suivi ont été actualisés.

### Limites maintenues

- Les relations entre sources de la fixture 02 restent des hypothèses synthétiques, pas une qualification des fournisseurs réels.
- Les onze fixtures ne valident toujours ni un résolveur, ni les collecteurs réels, ni la persistance Supabase, ni les workflows de production, ni la publication.
- Le contrat reste `1.0-draft`. Aucune migration, écriture Supabase, modification de collecteur ou activation de publication n'est comprise dans cette correction.

### Critère de clôture

Les contrôles CI doivent être terminés avec succès sur la tête finale de la PR #148. La revue finale et toute décision de fusion restent séparées de ces corrections.

---

## 49. Vérifié — fusion de la PR #148 et clôture du contrat commun d'observation (27 décembre 2026)

### Référence GitHub et fusion

- **Référence main après fusion :** `2a20712aa769c8f7fb6c91d4d53fabfeae63e143`.
- **PR [#148](https://github.com/Snip693Zz/mma-agenda/pull/148) :** fusionnée par squash le 27 décembre 2026.
- **Commit de fusion :** `2a20712aa769c8f7fb6c91d4d53fabfeae63e143`.
- La PR a intégré le contrat commun d'observation v1 dans `docs/ARCHITECTURE_COMMUNE.md`, les sections de suivi 44 à 48 de ce fichier, onze fixtures synthétiques, quinze tests hors ligne et l'ajout de leur exécution dans `.github/workflows/verify.yml`.

### Contrôles CI de la tête fusionnée

- Le workflow de validation de PR **#621** (run ID `52027670858`) est terminé avec la conclusion **success** sur la tête de PR `f25635f2a7c9976e01832629048205526f1ce1a7`.
- Le job `browser` et ses étapes se sont terminés avec succès : vérification des fichiers et de la syntaxe, syntaxe des workflows GitHub Actions, **30 tests** de contrôle des migrations Supabase, **15 tests** du contrat commun et tests navigateur.
- Le contrôle #621 a été exécuté sur la tête de PR avant la fusion. Il ne doit pas être décrit comme un workflow post-fusion exécuté sur le commit `2a20712`. Aucun contrôle post-fusion distinct n'est établi par ce relevé.

### Portée réelle et limites

- Le contrat commun d'observation est désormais intégré à main, avec le statut **`1.0-draft`**.
- Les onze fixtures sont synthétiques. Elles vérifient la représentation des cas prévus par le contrat, pas le comportement réel des fournisseurs.
- Les tests ne démontrent ni l'existence de connecteurs génériques, ni le fonctionnement d'un résolveur multi-sources, ni la persistance Supabase, ni une publication secondaire.
- Aucun collecteur de production, donnée Supabase, schéma, migration, secret ou variable n'a été modifié dans la PR #148. L'unique changement de workflow concerne la CI de vérification ; aucune automatisation de collecte ou de publication de production n'a été activée.
- Aucun nouvel appel UFCalendar ni aucune collecte fournisseur réelle n'a été effectué pour cette validation.

### Point de reprise

- **Étape 1 — audit transversal en lecture seule : terminée.**
- **Étape 2 — définition du contrat commun d'observation : terminée sur le plan documentaire et couverte par les tests synthétiques.** Le contrat reste un brouillon de conception tant qu'il n'a pas été confronté à des réponses réelles de fournisseurs et intégré à un système opérationnel.
- **Étape 3 — concevoir le résolveur multi-sources : prochaine étape.** Cette phase doit rester une conception sans implémentation : règles de rapprochement des entités, résolution champ par champ, gestion des lignées de sources, contradictions, historique et cas ambigus.
- Ne pas commencer l'implémentation, modifier Supabase, lancer une collecte réelle ou activer une publication dans le cadre de cette prochaine étape sans autorisation distincte.



---

## 50. Vérifié — conception du résolveur et audit de compatibilité technique (27 décembre 2026)

### Référence et périmètre

- `main` au début de la mission : `2055f7bffe3ec89a5fd92897abba8ee3a72649b5` (fusion de la PR #149).
- Lecture directe de huit documents de référence sur `main`, du code concerné, des migrations et du projet Supabase de production. Vérifications en lecture seule.
- La conception fonctionnelle du résolveur (architecture §18) a été validée par le propriétaire le 27 décembre ; cette PR en intègre la version documentaire et les corrections de cohérence.
- Aucun appel API UFCalendar, aucune exécution manuelle de workflow de collecte/production, aucune écriture Supabase, aucun changement de code ou de configuration n'a été réalisé dans cette mission. La CI de validation de la PR documentaire s'est ensuite déclenchée automatiquement et a réussi (run #624).

### Conception et corrections intégrées

- Modèle logique en cinq composants : observations, identité/correspondances, moteur de résolution, journal des décisions et rapport explicable.
- Identité couverte pour organisation, événement, carte, combat et combattant. Identifiants externes stables et relations explicites vérifiées requis pour une correspondance automatique ; les rapprochements par nom, date, paire de combattants ou position restent candidats.
- Résolution champ par champ, avec conservation des valeurs officielles valides, provenance, fiabilité, fraîcheur vérifiée, contradictions et historique.
- Si aucune valeur officielle valide n'est connue, une valeur secondaire admissible peut être retenue même lorsque la collecte officielle est partielle ou échouée, mais elle doit être marquée `INCOMPLETE_OFFICIAL_COVERAGE`. Une collecte incomplète ne prouve jamais l'absence officielle. Une absence officielle n'est dite vérifiée que si la collecte a réussi et couvert complètement le champ.
- Les six états de couverture du contrat §17 sont conservés ; `explicit_null` reste un état de valeur et les erreurs de collecte restent dans l'enveloppe.
- Pour UFCalendar, le champ documenté est une discipline effective. Si le champ effectif est absent, la discipline est inconnue ; l'origine explicite/héritée reste indéterminée sauf preuve suffisante. Aucune valeur n'est reconstruite par un second repli côté consommateur.
- Ajout des codes de raison, des garde-fous, des critères d'arrêt et des scénarios de tests hors ligne.

### Audit technique — faits vérifiés

**GitHub**
- `main` était au commit `2055f7bffe3ec89a5fd92897abba8ee3a72649b5` ; aucune PR ouverte n'a été retournée au contrôle préalable.
- Les documents de référence consultés présentaient des écarts : étape 3 encore annoncée comme à concevoir, collaboration IA encore décrite avec Perplexity comme opérateur principal, et relevé Supabase ancien.

**Supabase de production — lecture seule**
- Projet `mma-agenda` actif ; le projet `mma-agenda-test` est signalé inactif lors du contrôle. Il n'a pas été réactivé.
- Les 36 migrations enregistrées en production correspondent exactement, par version et nom, aux 36 fichiers présents sur `main`. Cette comparaison ne constitue pas un test de reconstruction complète.
- Le schéma applicatif `public` comporte 13 tables. Les tables métier sont protégées par RLS ; les rôles `anon` et `authenticated` disposent de droits de lecture sur les tables publiques d'événements/cartes/combats/combattants contrôlées, mais pas des droits d'insertion/mise à jour vérifiés sur les tables métier.
- Volumes relevés : 19 événements, 36 cartes (34 officielles, 2 secondaires), 188 combats, 89 combattants, 395 propositions, 141 décisions, 109 entrées de journal de publication et 341 exécutions d'ingestion.
- Les deux cartes secondaires recensées proviennent de Sherdog (ARES 45 et Hexagone MMA 49). Les 395 propositions ont `source_kind=official`. Il existe donc quelques données secondaires en base, mais pas de résolveur générique champ par champ.
- Aucune table générique de registre d'observations, de correspondances d'identifiants externes ou d'historique de résolution n'a été trouvée dans les schémas applicatifs inspectés.

**Code et automatisations**
- Les clés locales de carte et de combat reposent sur les positions ; la clé primaire des combattants repose sur le nom. Aucun registre générique d'identité externe n'est présent.
- `collector/update_reconciliation.py` utilise notamment des paires de noms de combattants et une heuristique de remplacement ; il n'est pas un résolveur générique validé et ne doit pas être réutilisé comme preuve d'identité.
- L'adaptateur UFCalendar conserve des identifiants fournisseur dans les rapports, mais ne persiste pas les correspondances vers les identifiants locaux. `card_section` est textuel et ne constitue pas un identifiant stable de carte.
- L'adaptateur rejette actuellement un événement sans fuseau horaire exploitable même si un horodatage UTC brut est disponible. La conservation UTC et l'absence d'inférence de date locale sont à traiter dans un chantier ultérieur.
- Le maintien d'un identifiant UFCalendar de combat après remplacement d'adversaire n'est pas confirmé par un échantillon réel. Les rapports d'exécution disponibles sur quatorze jours ne remplacent pas un historique durable.
- `.github/workflows/collector-tests.yml` fournit un parcours de tests hors ligne pour une future première implémentation Python dans `collector/`. Cette observation n'autorise pas son lancement ni une modification.

### Risques et limites

- Pas de rapprochement persistant sûr possible sans évolution du modèle d'identité et des clés locales ; ne pas confondre simulation hors ligne et intégration de production.
- Ne pas considérer une paire de combattants, un nom, une date ou une position comme preuve suffisante d'identité.
- L'inactivité du projet Supabase de test interdit de le considérer comme environnement immédiatement disponible.
- La présente mission ne vérifie pas la totalité des droits, paramètres de connexion, secrets, variables Actions ou comportement de publication en production.
- Aucun défaut de sécurité nouveau n'est déclaré confirmé par cette mission.

### Point de reprise

- Étape 1 — audit transversal : terminée.
- Étape 2 — contrat commun d'observation : intégrée par PR #148, version `1.0-draft`.
- Étape 3 — conception du résolveur : validée par le propriétaire et documentée dans `ARCHITECTURE_COMMUNE.md`, section 18.
- **Étape 4 — implémentation hors ligne du résolveur : prochaine étape**, après définition du périmètre et autorisation explicite. Recommandation : commencer par un moteur Python isolé, fixtures synthétiques et tests dans `collector/`, sans Supabase, sans appel fournisseur et sans publication.
- La conception validée ne constitue aucune autorisation de code, de workflow, d'API, de migration, de modification Supabase ou de publication.


---

## 51. Vérifié — renforcement des garde-fous de la Phase 3 (28 décembre 2026)

### Référence GitHub et périmètre

- La PR #166 reste ouverte et non fusionnée : https://github.com/Snip693Zz/mma-agenda/pull/166.
- Base : `main` au commit `f1d88b8f940e3f9b7d92624c3ddadf06962c293f`.
- Tête après corrections : `98c88cb2def6074a26189e62d9b12eccb1003f65`.
- La passe corrective est limitée au script de test SQL et aux documents d'architecture/statut/feuille de route. Aucun collecteur, connecteur, workflow métier ou schéma Supabase hébergé n'a été modifié.

### Renforcement des tests PostgreSQL

- Un lien fournisseur au statut `candidate`, sans lien courant `verified`, ne peut pas justifier une décision.
- Une observation dont le champ ou le type d'entité diffère de la décision est rejetée.
- Plusieurs observations issues du même fournisseur ne comptent que comme une seule source pour `CONFIRMED`.
- Avec trois sources sélectionnées, l'indépendance doit être prouvée pour chaque paire, pas seulement pour une paire quelconque.
- Les permissions sont contrôlées sur les deux tables et les deux vues : aucun accès de lecture/écriture aux rôles `anon` et `authenticated`; `service_role` dispose de SELECT/INSERT sur les deux tables et SELECT sur les deux vues, sans UPDATE/DELETE/TRUNCATE.

### Frontière de responsabilité explicitée

- Le SQL vérifie la cohérence structurelle des valeurs, des identités vérifiées et des relations de lignée enregistrées.
- Il ne prouve pas qu'une source est réellement officielle ou admissible pour une organisation et un champ donnés, ni que les documents justifiant l'indépendance sont vrais.
- Ces qualifications restent obligatoirement à la charge du résolveur et de son futur adaptateur de persistance, qui devront appliquer le registre de sources et les règles d'admissibilité avant toute insertion. Les tests synthétiques ne démontrent pas une intégration réelle de bout en bout.

### Vérifications CI finales

- Collecteur / PostgreSQL 17 éphémère : [run 52198716474](https://github.com/Snip693Zz/mma-agenda/actions/runs/52198716474) — succès. Le journal contient explicitement `Phase 3 resolution decision history tests passed.`; les tests PFL, contention des verrous et publisher PFL ont également réussi.
- Vérification générale : [run 52198716396](https://github.com/Snip693Zz/mma-agenda/actions/runs/52198716396) — succès (syntaxe, workflows, contrôles de migrations, contrat commun et tests navigateur).
- Un premier run correctif a échoué sur un délimiteur dollar mal formé dans le bloc de test `service_role` (run 52198584367). Le délimiteur a été corrigé ; les deux runs finaux ci-dessus valident la tête actuelle.

### Limites et point de reprise

- Aucun fichier de migration n'a été ajouté et aucune migration, écriture ou lecture de données métier sur Supabase hébergé n'a été effectuée dans cette passe.
- Aucune collecte réelle, aucun appel UFCalendar, aucune publication ni mutation d'identité n'a eu lieu.
- La persistance n'est pas raccordée au résolveur Python. La Phase 3 reste un candidat de modèle SQL validé sur PostgreSQL 17 éphémère.
- La PR #166 reste ouverte pour revue et décision du propriétaire. Aucune fusion n'est autorisée ou effectuée par cette mission.
- `AI_CONTEXT.md` n'a pas été modifié : aucune nouvelle règle permanente du propriétaire n'a été introduite.


---

## 52. Vérifié — correction des tests de la Phase 3 et nouvelle validation CI (28 décembre 2026)

### Référence et état de la PR

- La PR [#166](https://github.com/Snip693Zz/mma-agenda/pull/166) reste ouverte et non fusionnée.
- Base : `main` au commit `f1d88b8f940e3f9b7d92624c3ddadf06962c293f`.
- Tête code/tests validée : `7d1c6d29ac71eb814255f33cd2801f1ccd447c37`. Les changements documentaires ultérieurs ne modifient pas le SQL testé.
- Le périmètre reste limité aux cinq fichiers de la PR : test PostgreSQL, workflow de tests, architecture, statut et feuille de route.

### Défauts de test corrigés

- Le scénario négatif à trois sources omettait `supersedes_decision_id` dans sa liste de colonnes tout en fournissant la valeur correspondante. PostgreSQL rejetait donc l'instruction avant le contrôle d'indépendance ; le gestionnaire `WHEN OTHERS` masquait cette erreur. La colonne manquante a été ajoutée.
- Le scénario de mauvais champ utilisait une entité canonique différente de celle de la décision remplacée. Il pouvait donc être rejeté par le contrôle de chaîne avant d'atteindre la vérification du champ. L'entité a été corrigée pour isoler réellement le contrôle du champ.
- Les interceptions générales `WHEN OTHERS` ont été supprimées des tests négatifs concernés. Les rejets métier attendent maintenant le SQLSTATE `P0001`, les refus de droits du rôle `service_role` attendent `42501`, et les tests d'unicité conservent l'attente spécifique `unique_violation`. Une erreur SQL inattendue fait désormais échouer le script au lieu de valider artificiellement le test.

### Vérifications CI finales sur le commit code/tests

- Collecteur / PostgreSQL 17 éphémère : [run 52200816057](https://github.com/Snip693Zz/mma-agenda/actions/runs/52200816057) — succès. Le journal confirme explicitement `Phase 3 resolution decision history tests passed.`.
- Vérification générale : [run 52200815245](https://github.com/Snip693Zz/mma-agenda/actions/runs/52200815245) — succès : syntaxe, workflows, contrôles de migrations, contrat commun et tests navigateur.
- Les étapes PostgreSQL existantes, les tests du registre commun Phases 1 à 3, les contrôles de contention et les tests du publisher PFL ont également réussi dans le run collecteur.

### Limites inchangées

- Aucun fichier de migration Supabase hébergée n'a été ajouté ou exécuté.
- Aucune lecture/écriture métier sur Supabase, aucun appel UFCalendar, aucune collecte réelle, aucune publication ni mutation d'identité.
- La persistance n'est toujours pas raccordée au résolveur Python. Les tests valident le candidat SQL sur PostgreSQL 17 éphémère, pas une intégration réelle de bout en bout ni la Data API Supabase.
- La PR #166 reste en attente de revue et de décision du propriétaire. Aucune fusion n'a été effectuée.
- `AI_CONTEXT.md` ne change pas : aucune nouvelle règle permanente n'a été introduite.


---

### Archive historique — PR #171 : corrections après revue indépendante (28 décembre 2026)

#### Périmètre correctif préparé

- La PR #171 reste la seule branche de travail ; les corrections sont préparées sur `feat/registry-supabase-reader-20261228`, sans modification de `main`.
- La fabrique du lecteur n'accepte plus une URL de production codée en dur. Elle exige une liste d'URL explicitement autorisées (`SUPABASE_ALLOWED_URLS`) ; les URL hébergées `*.supabase.co` exigent en plus un opt-in distinct (`SUPABASE_ALLOW_HOSTED_PROJECT=true`). Les tests locaux/jetables n'ont besoin d'aucune autorisation de projet hébergé.
- La pagination contrôle désormais les clés logiques des vues courantes : identité fournisseur, paire de sources/champ pour les lignées, entité/champ pour les décisions, et clé primaire SQL pour les liens décision-observation. Deux contenus différents pour une même clé logique entraînent un refus du contexte au lieu d'un mélange silencieux.
- Le dédoublonnage des liens décision-observation utilise la clé primaire SQL `(decision_id, observation_id)`, et compare le contenu complet, dont `relation` et `position`.

#### Limites de cohérence

- La RPC réalisait alors une requête par page et ne fournissait pas de jeton de snapshot transactionnel partagé. Les contrôles ajoutés détectaient les versions contradictoires observées sous une même clé logique, sans prouver qu'aucune vue courante n'avait changé entre deux pages lorsqu'aucune clé commune ne permettait de le constater.
- **Évolution historique ultérieure :** cette limite a été levée par l'ajout du mécanisme de snapshot décrit dans l'archive historique suivante. La pagination finale lit une photographie serveur unique ; pour l'état livré, voir la section 66.
- Aucun test n'utilise le projet Supabase de production. Aucune migration, RPC hébergée, lecture/écriture Supabase, collecte UFCalendar, publication ou fusion n'est incluse dans cette correction.
- **Tête code/tests contrôlée :** `453c536e6bea370843077fb5e7eeef673efa8182`. Les quatre workflows associés ont réussi : vérification générale [52229924459](https://github.com/Snip693Zz/mma-agenda/actions/runs/52229924459), collecteur/PostgreSQL 17 éphémère [52229924504](https://github.com/Snip693Zz/mma-agenda/actions/runs/52229924504), tests PFL isolés [52229924485](https://github.com/Snip693Zz/mma-agenda/actions/runs/52229924485) et régressions du sélecteur PFL [52229924457](https://github.com/Snip693Zz/mma-agenda/actions/runs/52229924457). Le job collecteur confirme notamment le succès de la suite Python sans secrets, des tests UFCalendar hors ligne et des scénarios PostgreSQL jetables.


---

### Archive historique — PR #171 : snapshots cohérents du contexte de résolution (état avant fusion ; état final en section 66)

#### Objectif et périmètre

- La mission a été autorisée par le propriétaire le 28 décembre 2026 et est réalisée uniquement sur la branche `feat/registry-supabase-reader-20261228`. `main` reste inchangée.
- Le lecteur ne doit plus agréger des pages obtenues depuis des états différents des vues courantes d'identité, de lignée et de décision.
- La création du snapshot matérialise temporairement, dans une table privée, le contexte complet d'une collecte ; la capture des observations et des vues courantes est effectuée dans une seule instruction SQL, donc sous un même snapshot MVCC de PostgreSQL.
- Les pages suivantes lisent exclusivement cette photographie immuable. Le contexte associé est transmis une seule fois, sur la première page, pour éviter de répéter les mêmes données à chaque appel.
- Durée par défaut : 15 minutes ; plafond serveur : 15 minutes ; nettoyage opportuniste des snapshots expirés lors d'une nouvelle création. Un appel de test peut demander une durée plus courte, jamais plus longue.
- Limite de sécurité/volume : 50 000 observations par snapshot ; taille réelle des autres éléments de contexte et charge SQL restent à mesurer avant tout déploiement.

#### Changements préparés

- Nouveau script candidat `tests/postgres/resolver_context_snapshots.sql` : table privée temporaire, RPC de création, RPC de lecture paginée, ACLs minimales, refus d'accès public, vérification de l'expiration.
- Le script est exécuté après les scripts candidats Phases 1 à 3 et les RPC de persistance, uniquement dans PostgreSQL 17 éphémère. Ce n'est pas une migration Supabase.
- `collector/registry_supabase_reader.py` crée un snapshot puis lit toutes ses pages. Il vérifie l'identifiant du snapshot, la collecte, les métadonnées, la complétude du nombre d'observations et refuse tout résultat partiel.
- La création écrit uniquement une ligne temporaire dans `private.resolver_context_snapshots`. Elle ne modifie aucune observation, identité, lignée, décision métier ou donnée de publication. Le lecteur n'est donc plus strictement sans écriture SQL, mais reste sans écriture métier.
- Tests hors ligne du lecteur et test PostgreSQL simulant des changements d'identité et de décision après la capture, tout en vérifiant que le snapshot conserve les observations initiales.

#### Impacts et limites

- Aucun changement direct des collecteurs UFC/PFL/ARES/Hexagone/UFCalendar, des quotas fournisseurs, du site public ou des workflows métier.
- Le futur appelant du résolveur devra créer un snapshot avant la lecture paginée. Le lecteur n'est pas raccordé à un workflow de production dans cette PR.
- Les snapshots consomment temporairement du stockage Supabase et ajoutent un appel RPC de création. Le nettoyage est opportuniste ; aucun cron ou nettoyage planifié n'est ajouté dans cette mission.
- La table et les RPC restent candidates tant qu'aucune migration hébergée distincte n'a été autorisée et revue.
- Aucune migration, aucun appel réseau Supabase, aucune lecture/écriture Supabase hébergée, aucun appel UFCalendar, aucune collecte réelle, aucune publication et aucune fusion ne sont inclus.
- **Tête code/tests validée :** `46ba011d1c1946c700ab224c11df7a5e08e658b4`. Les commits documentaires ultérieurs ne changent pas ce code.
- **Contrôles sur la tête PR actuelle avant cette correction documentaire :** collecteur / PostgreSQL 17 éphémère [run 52234475292](https://github.com/Snip693Zz/mma-agenda/actions/runs/52234475292), vérification générale [run 52234475281](https://github.com/Snip693Zz/mma-agenda/actions/runs/52234475281), tests PFL isolés [run 52234475286](https://github.com/Snip693Zz/mma-agenda/actions/runs/52234475286) et régressions du sélecteur PFL [run 52234475287](https://github.com/Snip693Zz/mma-agenda/actions/runs/52234475287) : tous réussis.
- Les runs antérieurs de validation snapshot et leurs scénarios de mutation après capture sont conservés dans l'historique de cette section ; les quatre contrôles ci-dessus constituent les checks les plus récents observés lors de la revue.
- Les tests snapshot démontrent qu'après création, une nouvelle décision et une nouvelle décision d'identité dans le registre courant ne changent pas les pages déjà matérialisées ; le snapshot conserve les valeurs initiales. L'expiration et les permissions sont également testées.
- Les validations restent exclusivement hors ligne / PostgreSQL 17 éphémère : elles ne valident pas PostgREST/Data API hébergé. Aucune migration, lecture/écriture Supabase hébergée, collecte réelle, publication ou fusion.

---

## 80. Vérifié — lancement du chantier UFCalendar de bout en bout (28 décembre 2026)

### Décision et référence de pilotage

- La PR [#189](https://github.com/Snip693Zz/mma-agenda/pull/189) a été fusionnée par squash le 28 décembre 2026 au commit `f6c55caf55b2a1bda677edb045391ec73fdd2315`.
- Elle ajoute `docs/ROADMAP_SECONDARY_SOURCES_UFCALENDAR.md`, feuille de route dédiée et validée par le propriétaire.
- **Périmètre décidé : UFCalendar exclusivement** jusqu'à validation complète de la chaîne automatique, de la collecte à l'affichage public, y compris l'enrichissement d'événements déjà publiés. Next Fight, BoxeMag, Fight Forensics et toute autre source secondaire sont reportés.
- Le nettoyage général du projet reste reporté jusqu'à ce que la publication automatique soit fiable.
- La feuille de route générale doit être lue avec la feuille de route dédiée UFCalendar ; cette dernière prévaut pour l'ordre et le périmètre de ce chantier.

### Audit de reprise — constats vérifiés

- Le contrat commun, le registre déclaratif et le catalogue canonique sont présents dans le code.
- Le résolveur multi-sources et l'adaptateur UFCalendar sont raccordés au rapport pilote en simulation ; ils ne constituent pas une chaîne de production.
- Le workflow `.github/workflows/ufcalendar-report.yml` est exclusivement déclenché par `workflow_dispatch`. Il exécute les tests hors ligne, lance `python -m sources.ufcalendar`, puis dépose un rapport JSON comme artefact. Aucun déclencheur planifié ou automatique UFCalendar n'a été identifié dans ce workflow.
- Le client `sources/ufcalendar/client.py` est limité à quatre appels GET par exécution et impose un intervalle minimal de sept secondes. `run.py` lit `/v1/changes` et `/v1/events`, puis au plus deux fiches événement. Il peut signaler une pagination tronquée ; il ne collecte pas actuellement les endpoints `/v1/orgs` et `/v1/coverage`. Aucun mécanisme ETag / If-None-Match n'est implémenté dans ce client.
- L'adaptateur `sources/ufcalendar/adapter.py` n'admet actuellement que UFC et PFL. BKFC et RIZIN sont classés hors pilote ; OKTAGON et KSW sont en attente ; les organisations inconnues sont écartées. `sources/ufcalendar/persistence.py` répète cette restriction UFC/PFL. Cette portée doit être réexaminée par rapport à la couverture UFCalendar et aux règles de discipline du projet avant de considérer le connecteur complet.
- Les observations de champs actuellement construites couvrent le titre, la date et la discipline de l'événement, ainsi que la discipline, les noms des deux combattants, la catégorie de poids, les rounds prévus, l'ordre, la section et le statut du combat. Bien que le parseur expose le lieu de l'événement, celui-ci n'est pas encore transformé en observation commune ; les champs événement lieu/salle/fuseau/statut et les entités de carte ne sont pas couverts par ce lot d'observations.
- `sources/ufcalendar/report.py` déclare explicitement `database_writes: false` et `automatic_publication: false`. Le code Python UFCalendar prépare des lots et des décisions candidates, mais aucun appel à `record_source_batch_v1`, `record_identity_batch_v1` ou `record_resolution_batch_v1` n'est raccordé au pilote. Aucune persistance métier ni publication n'est effectuée.
- Les cinq migrations dédiées du registre sont versionnées sous `supabase/migrations/202612281*.sql`. Elles créent le schéma privé, les tables, vues et RPC du registre, mais elles ne sont pas appliquées à Supabase hébergé. Les tests CI les rejouent sur PostgreSQL 17 jetable après les 36 migrations historiques.
- Le rejeu complet de l'historique utilise une fixture de test pour reconstruire une précondition UFC non versionnée avant la migration du 5 décembre et omet un bloc de test PFL dépendant d'une collecte réelle. Cette procédure ne doit pas être confondue avec une reconstruction parfaitement autonome de la production ; la stratégie de référence doit être clarifiée avant tout déploiement hébergé.
- Le projet Supabase de test étant indisponible/inactif au dernier contrôle documentaire, il ne doit pas être présumé utilisable comme environnement isolé. La production ne doit pas servir de banc d'essai.
- Aucun appel UFCalendar supplémentaire n'a été effectué pendant cet audit. Le quota mensuel réel et les en-têtes de quota devront être contrôlés lors d'un test fournisseur autorisé distinct.


### Supabase — relevé en lecture seule

- Projet connecté : `mma-agenda`, état `ACTIVE_HEALTHY`.
- 36 migrations enregistrées ; 13 tables applicatives dans `public`.
- Schéma `private` absent et aucun objet du registre commun déployé.
- `proposals` contient 419 lignes, dont 40 au statut `published` ; toutes les lignes relevées ont `source_kind='official'`. Aucune proposition secondaire n'est actuellement enregistrée.
- Relevé des données : 19 événements ; 3 sans carte active ; 32 cartes actives ; 2 cartes actives sans combat ; 10 cartes actives sans nom ou heure renseigné. Les 19 événements ont une date et un lieu renseignés.
- Ces compteurs identifient des pistes d'enrichissement, mais ne prouvent pas que les données manquantes sont couvertes par UFCalendar ni qu'elles sont absentes du rendu public.
- Aucune migration, écriture métier, modification de politique ou de configuration Supabase n'a été effectuée.

### Écarts prioritaires révélés par l'audit

1. **Collecte et couverture :** passer du rapport échantillonné à une collecte planifiée qui couvre explicitement les organisations et les pages admissibles, tout en respectant le quota gratuit et en distinguant collecte complète/partielle.
2. **Contrat de données :** compléter les observations pour les champs événement et carte manquants, notamment lieu/salle et autres champs disponibles réellement fournis par UFCalendar. Ne pas créer de champs ou de valeurs absents de l'API.
3. **Portée organisationnelle :** revoir la liste UFC/PFL codée en dur et qualifier chaque organisation UFCalendar selon sa discipline réelle. Une discipline inconnue ne devient jamais MMA ; les organisations multidisciplinaires ne sont admissibles que si la discipline de l'événement et du combat est conservée.
4. **Déploiement du registre :** résoudre et documenter la précondition historique UFC non versionnée et les exceptions du rejeu avant de proposer un déploiement Supabase. Les scripts de test PostgreSQL ne doivent jamais être appliqués tels quels.
5. **Écriture métier et publication :** concevoir le raccordement des RPC de persistance, puis des identités et décisions, avant de générer des propositions et de réutiliser les mécanismes de publication. Les permissions, l'idempotence et les effets sur les pipelines officiels doivent être testés séparément.

### Limites de vérification

- Le commit de fusion de la PR #189 a été confirmé par GitHub. Aucun check de statut n'était associé au commit de fusion au moment du contrôle ; ne pas présenter cette absence comme un succès CI.
- L'audit de reprise est initial : il reste à établir la cartographie détaillée des modules, workflows, dépendances SQL, migrations candidates et preuves de fonctionnement. Les prochaines interventions restent conditionnées à cette analyse.
- Aucun workflow métier n'a été déclenché, aucun appel fournisseur n'a été effectué et aucun résultat de publication sur le site n'a été revendiqué.

### Point de reprise

**Étape 0 — audit de reprise : en cours.** Compléter la cartographie du chemin UFCalendar, du contrat commun, de la persistance candidate, des migrations, des identités et des mécanismes de publication existants. Produire une liste précise des écarts et des critères d'arrêt avant de proposer la première modification technique. Ne pas appliquer les scripts SQL de test à Supabase hébergé et ne pas activer de publication secondaire pendant l'audit.

---

## 81. Vérifié — fusion de l'étape 1A de fiabilisation de la collecte UFCalendar (28 décembre 2026)

### Fusion et périmètre livré

- La PR [#191](https://github.com/Snip693Zz/mma-agenda/pull/191), « UFCalendar 1A : collecte fiable en rapport seul », a été fusionnée par squash le 28 décembre 2026.
- Commit de fusion : `8f8b13c90aaf57fe83afeced4eadb4f9609828c2`. La PR était basée sur `main` au commit `8fac064d5f0376456855f5e1eb1d71a4c918bcab` et sa tête validée était `4f8738f145e45b33d0202dd603440732cd4a4181`.
- Sept fichiers ont été modifiés : `sources/ufcalendar/README.md`, `client.py`, `report.py`, `run.py` et les tests `test_client.py`, `test_collection_reliability.py`, `test_run.py`. Aucun fichier `.github/workflows/**`, `collector/**` ou `supabase/**` ne figure dans le diff final.
- La collecte en mode rapport distingue quatre états : `complete`, `partial`, `empty` et `failed`. La pagination continue tant que le budget le permet et que les curseurs permettent de poursuivre ; les interruptions et troncatures sont qualifiées, notamment `call_budget`, `quota_reserve`, `missing_cursor`, `pagination_unknown` et `repeated_cursor`.
- Le budget par défaut reste de quatre appels par exécution ; le code accepte un plafond configurable jusqu'à 16. Une réserve de quota de 20 appels est appliquée par défaut lorsque `x-ratelimit-remaining` est disponible. Les cartes distinguent les états `fetched`, `empty`, `not_requested`, `unreadable`, `error` et `not_modified`. Une réponse HTTP 304 n'est pas classée comme erreur ni comme liste vide.
- La PR annonce 97 tests UFCalendar et 45 tests communs réussis hors ligne. Les trois workflows de la tête de PR ont conclu `success` : vérification générale [run 52400335726](https://github.com/Snip693Zz/mma-agenda/actions/runs/52400335726), modules Python du collecteur [run 52400335600](https://github.com/Snip693Zz/mma-agenda/actions/runs/52400335600) et tests hors ligne UFCalendar [run 52400335539](https://github.com/Snip693Zz/mma-agenda/actions/runs/52400335539).

### Limites et précautions

- Aucun appel réel à l'API UFCalendar n'a été effectué ; la pagination réelle, les en-têtes de quota et les réponses 304 restent à valider avec une autorisation distincte.
- La reconnaissance d'une réponse 304 est implémentée, mais aucun cache ETag / mécanisme opérationnel `If-None-Match` n'est encore démontré.
- Un rapport `partial` peut conserver un code de sortie nul. Une future automatisation ne devra donc jamais interpréter le seul code de sortie comme preuve d'une collecte complète ; elle devra lire et contrôler l'état explicite du rapport.
- Le plafond configurable à 16 n'augmente pas le budget mensuel UFCalendar et ne doit pas être utilisé sans stratégie de quota validée. Le budget par défaut reste quatre appels et la réserve de 20 doit être préservée.
- Aucun changement de déclencheur ou de planification, aucune écriture Supabase, aucune migration, aucune modification de politique ou de configuration, aucune persistance métier et aucune publication n'ont été effectués. Le collecteur reste un rapport pilote, pas une chaîne de production.
- **Contrôle post-fusion :** le workflow « Vérifier les modules Python du collecteur » [run 52401130143](https://github.com/Snip693Zz/mma-agenda/actions/runs/52401130143) s'est terminé avec la conclusion `success` sur le commit de fusion `8f8b13c90aaf57fe83afeced4eadb4f9609828c2`.

### Point de reprise — préparation de l'étape 1B

Préparer une mission distincte, d'abord en lecture seule et sans appel fournisseur, pour définir les validations nécessaires avant toute collecte réelle : capacité mensuelle et quota restant, nombre de requêtes par scénario, stratégie de cache ETag / `If-None-Match`, couverture et pagination réelles, politique de reprise, et critères d'arrêt. L'étape 1B devra rester séparée de toute écriture Supabase, migration, planification automatique ou publication tant que ces opérations n'auront pas reçu une autorisation spécifique. Ne pas commencer l'intégration d'autres sources secondaires avant validation complète du parcours UFCalendar en production, y compris l'enrichissement d'événements déjà publiés.


---

## 82. Vérifié — fusion de la préparation de persistance du rapport UFCalendar archivé (29 décembre 2026)

> **Note de mise à jour du 30 décembre 2026 :** cette section décrit l'état au moment de la PR #198, avant la première persistance réelle. Ses constats « aucune persistance » et « registre vide » sont historiques et sont complétés par la section 83 ci-dessous.

### Fusion et référence GitHub

- La PR [#198](https://github.com/Snip693Zz/mma-agenda/pull/198), « feat: préparer la persistance contrôlée du rapport UFCalendar archivé », a été fusionnée par squash le 29 décembre 2026.
- Commit de fusion et nouveau `main` vérifié après fusion : `89e2ad5d8040ad42dd9fac4ec407674f633ff451`.
- Tête de PR avant fusion : `880c53ec20f88d4366b64ff98335cacf2ea7c1e3`. Base avant fusion : `e6ef88123572a534797bcbb7efdf75772c55e81e`.
- La PR était initialement en brouillon. Après autorisation du propriétaire, elle a été marquée « prête pour examen », puis fusionnée. GitHub confirme la PR fermée et fusionnée.
- Les six contrôles GitHub visibles sur le commit de tête avant fusion étaient terminés avec la conclusion `success` : trois contrôles nommés `tests`, `archived-report-preview`, `browser` et `regressions`. Il s'agit des checks de la PR avant fusion ; aucun contrôle post-fusion n'est revendiqué dans cette section.
- Cinq fichiers ont été intégrés, avec 946 additions et aucune suppression :
  - `sources/ufcalendar/persist_archived_report.py`
  - `.github/workflows/ufcalendar-archived-registry-persistence.yml`
  - `collector/ufcalendar_archived_registry_persist.py`
  - `sources/ufcalendar/tests/test_archived_persistence.py`
  - `.github/workflows/ufcalendar-tests.yml`

### Objectif et fonctionnement livré

- Préparer la persistance contrôlée dans le registre commun du rapport UFCalendar archivé du 28 décembre 2026, sans effectuer de nouvel appel à l'API UFCalendar.
- L'archive source est identifiée par le run GitHub `52402906746`, l'artifact `18094117725` et le SHA-256 du JSON `4dcd1320ebe167d9bbf5635823dd3c683483084c6cbcdf2515e9b860a58ce4b7`.
- Le convertisseur vérifie l'archive et reconstruit un lot canonique à partir des observations du rapport. Le workflow permet un aperçu hors ligne par défaut et réserve le mode d'écriture à un déclenchement manuel sur `main`, avec `persist=false` par défaut.
- Le mode d'écriture prévu appelle une seule fois `record_source_batch_v1`, puis utilise `read_resolver_context_v1` pour contrôler les métadonnées et l'intégralité des observations enregistrées. Aucun mécanisme de relance automatique n'est prévu.
- Le client Supabase Python est épinglé à `supabase==2.27.0` et son installation/import est vérifié dans la CI hors ligne.
- Le rapport de persistance distingue notamment une écriture non tentée, une tentative, un résultat incertain et une vérification terminée. Si le processus s'interrompt après le marquage de la tentative, le résultat ne prétend pas que l'écriture a échoué : il demande un contrôle manuel et conserve un statut d'effet indéterminé. Aucun nouvel essai automatique ne doit être lancé dans ce cas.

### Validation hors ligne sur le rapport réel archivé

- Le workflow de validation a exécuté le job `archived-report-preview` avec succès sur le véritable artifact archivé : run [52620165889](https://github.com/Snip693Zz/mma-agenda/actions/runs/52620165889).
- L'artifact de sortie `ufcalendar-archived-registry-preview` porte l'ID `18184559486`.
- Le rapport source contenait 135 observations brutes : 134 valeurs de champs et une relation d'entité.
- Le convertisseur a produit 99 observations canoniques : 98 valeurs de champs et une relation, réparties entre 20 observations d'événement, 78 de combat et une observation de combattant.
- Les 25 éléments non mappés ont été classés dans les deux diagnostics attendus : 11 `EVENT_SPORT_ORIGIN_UNVERIFIED` pour `event.sport`, et 14 `NO_CANONICAL_FIELD_MAPPING` pour `fight.section`.
- La relation explicite `fighter.identity_redirect` reste une observation de relation. Elle n'est pas transformée en lien d'identité ni en décision de fusion.
- Le rapport confirme : zéro appel API externe, zéro lien d'identité écrit, zéro décision de résolution écrite, zéro modification de table publique, zéro publication et aucune persistance du lot (`persistence.status = not_requested`).
- Les tests couvrent notamment les erreurs d'initialisation, d'appel RPC, de reçu, de relecture, les divergences de relecture et l'interruption après le marquage de tentative. Les cinq workflows/contrôles pertinents ont réussi à la tête finale de PR ; le relevé final du commit de tête a montré six check-runs réussis.

### Limites, risques et autorisations

- **La persistance réelle dans Supabase n'a pas été exécutée.** La fusion intègre le mécanisme, mais ne déclenche pas son workflow et ne vaut pas autorisation d'écriture.
- Aucun nouvel appel UFCalendar n'a été effectué pendant la préparation, les tests ou la fusion.
- Aucun enregistrement de collecte ou d'observation n'a été ajouté au registre hébergé ; aucune identité, lignée, décision, projection, proposition, donnée publique ou publication n'a été modifiée par cette PR.
- Le workflow est manuel, sans planification automatique. Le mode aperçu est la valeur par défaut ; le mode `persist=true` doit faire l'objet d'une autorisation explicite et distincte du propriétaire avant toute exécution.
- Le lecteur `collector/registry_supabase_reader.py` n'est pas un lecteur strictement sans écriture : la création de son snapshot écrit dans `private.resolver_context_snapshots` et nettoie les snapshots expirés. Ne pas le lancer sous une autorisation de simple lecture.
- La comparaison post-écriture dépend de l'accès RPC hébergé. Les permissions et fonctions ont été inspectées, mais la couche HTTP PostgREST hébergée n'a pas encore été validée par une requête réelle.
- Ne pas considérer le test hors ligne du convertisseur comme une validation de la persistance réelle, du résolveur, des projections, du pipeline de propositions ou de la publication.

### Point de reprise

**Prochaine étape proposée :** préparer un essai de persistance strictement borné à l'archive déjà validée, après autorisation explicite. Avant l'exécution, revérifier en lecture seule le commit `main`, le workflow, l'artifact et son empreinte, les permissions RPC, le projet Supabase ciblé et le quota UFCalendar (sans appel fournisseur). Exécuter uniquement le mode persistance de ce rapport archivé, jamais un collecteur UFCalendar ; contrôler le reçu et la relecture exacte ; arrêter et demander une intervention manuelle à la moindre incertitude. Cette étape ne doit pas inclure de résolution d'identité, de décision métier, de projection ou de publication sans autorisations et validations ultérieures distinctes.

La documentation de référence `docs/AI_CONTEXT.md` a également été synchronisée : commit `main`, fusion PR #198, validation hors ligne, limites de persistance et point de reprise sont reflétés dans son état technique courant.

---

## 83. Vérifié — première persistance réelle et audit en lecture seule du registre UFCalendar (29–30 décembre 2026)

### Références GitHub et Supabase

- Au contrôle du 30 décembre, `main` était au commit `fe00822cb37461a26b4833ba1a85ce8681576262`, après fusion de la PR [#199](https://github.com/Snip693Zz/mma-agenda/pull/199). Son contrôle général [run 52629212026](https://github.com/Snip693Zz/mma-agenda/actions/runs/52629212026) a conclu `success`. Aucune PR n'était ouverte avant la création de la présente PR documentaire.
- Le projet Supabase `mma-agenda` (`wxrxjwfktdviiasixupk`) était `ACTIVE_HEALTHY`, PostgreSQL 17.11.
- La persistance a utilisé exclusivement l'artifact archivé du run UFCalendar `52402906746` / artifact `18094117725`, SHA-256 `4dcd1320ebe167d9bbf5635823dd3c683483084c6cbcdf2515e9b860a58ce4b7`. Aucun nouvel appel API UFCalendar n'a été effectué.

### Première persistance réelle — run 52635545241

- Workflow : [UFCalendar - persistance du rapport archive (manuel, isolé)](https://github.com/Snip693Zz/mma-agenda/actions/runs/52635545241), déclenché manuellement sur `main` après autorisation explicite du propriétaire.
- Conclusion GitHub : `completed / success`. Le job `archived-persistence` a terminé avec succès.
- Artifact résultat : `ufcalendar-registry-persistence-result`, ID `18193655619`, expiration le 12 janvier 2027.
- Le rapport confirme : 135 observations brutes converties en 99 observations canoniques (98 champs + 1 relation), reçu RPC `recorded`, 99 observations relues et statut de vérification `verified`.
- Effets déclarés par le rapport : 0 appel API externe pendant ce run ; lot de registre écrit ; aucun lien d'identité, aucune décision de résolution, aucune modification de table publique et aucune publication.

### Contrôle indépendant Supabase — 30 décembre, lecture seule

- La base hébergée contient exactement 1 ligne dans `private.source_collections` et 99 lignes dans `private.source_observations`.
- Répartition des 99 observations :
  - événements : 10 `event.title` et 10 `event.date` (10 événements, chacun avec exactement un titre et une date exploitables) ;
  - combats : 13 observations pour chacun des six champs `fight.discipline`, `fight.opponents`, `fight.order`, `fight.rounds`, `fight.status` et `fight.weight_class` (13 combats, six champs par combat) ;
  - combattants : une observation relationnelle `fighter.identity_redirect`.
- Contrôles d'intégrité : 99 identifiants distincts, aucun doublon, aucune observation rattachée à une entité locale, aucune preuve vide, aucun écart de `source_id`, `source_kind` ou `collection_id`, aucun état de valeur inattendu.
- L'appel SQL en lecture seule à `public.read_resolver_context_v1` a renvoyé la collecte attendue et les 99 observations en une page (`has_more=false`). Il a renvoyé zéro lien d'identité, zéro lignée, zéro décision de résolution et zéro lien décision-observation.
- Les autres tables contrôlées restent vides : `canonical_entities`, `identity_link_decisions`, `source_lineages`, `resolution_decisions`, `resolution_decision_observations`, `event_projections`, `fight_projections` et `resolver_context_snapshots`. Aucun snapshot n'a donc été créé pendant cet audit.

### Limites et interprétation

- Les 25 diagnostics non mappés du rapport d'origine restent hors des 99 observations canoniques : 11 `EVENT_SPORT_ORIGIN_UNVERIFIED` sur `event.sport`, et 14 `NO_CANONICAL_FIELD_MAPPING` sur `fight.section`.
- La discipline de combat est observée comme `mma`, mais l'origine effective est qualifiée `PROVIDER_EFFECTIVE_ORIGIN_UNDETERMINED`. Ne pas considérer cette valeur comme une preuve autonome de qualification de l'organisation.
- La relation UFCalendar `fighter.identity_redirect` décrit l'identifiant source 314521 redirigé vers 33100, dans le contexte de l'événement 3541 et du combat 95694. Elle reste une observation de source ; elle n'autorise ni fusion de fiches ni création de lien d'identité local.
- Le contrôle a utilisé `public.read_resolver_context_v1`, qui ne crée pas de snapshot. Le module `collector/registry_supabase_reader.py` crée au contraire un snapshot temporaire via `create_resolver_context_snapshot_v1` et nettoie les snapshots expirés : son exécution constitue une écriture technique et reste interdite sous une simple autorisation de lecture.
- Aucun appel UFCalendar, résolveur, lien d'identité, décision, projection, proposition, publisher, workflow métier, publication, migration ou modification de configuration n'a été effectué pendant cette mission. Aucune donnée publique n'a été modifiée.

### Conclusion et point de reprise

**Validé :** persistance réelle et relecture exacte du lot UFCalendar archivé ; cohérence structurelle des 99 observations et absence d'effets métier en aval.

**Non validé :** lecture par le lecteur à snapshots, résolution des identités, résolution champ par champ, génération de propositions, enrichissement d'événements déjà publiés et publication secondaire automatique.

**Prochaine étape proposée :** examiner hors ligne le comportement du résolveur et des adaptateurs sur les 99 observations déjà contrôlées, en simulation seulement. Toute opération qui crée un snapshot, écrit un lien d'identité, une décision, une projection, une proposition ou une publication devra faire l'objet d'une autorisation distincte. Ne pas appeler UFCalendar à nouveau sans autorisation spécifique.



---

## 84. Vérifié — préparation du writer d'identités candidates UFCalendar (30 décembre 2026)

### Références GitHub et fusion

- La PR [#205](https://github.com/Snip693Zz/mma-agenda/pull/205), « fix(ufcalendar): valider les horodatages et identifiants externes candidats », a été fusionnée avant la PR #206. Elle ajoute la validation stricte des horodatages RFC3339 et le rejet explicite des booléens utilisés comme identifiants externes.
- La PR [#206](https://github.com/Snip693Zz/mma-agenda/pull/206), « feat(ufcalendar): préparer l'adaptateur RPC des identités candidates », a été fusionnée par squash le 30 décembre 2026.
- Commit de fusion et nouveau `main` vérifié : `5ce1bfb70c2c0beec3acd8383fa01f1bbbc0fc43`.
- La PR #206 a modifié exactement quatre fichiers : `sources/ufcalendar/persistence.py`, `sources/ufcalendar/registry_writer.py`, `sources/ufcalendar/tests/test_persistence_contract.py` et `sources/ufcalendar/tests/test_registry_writer.py`.

### Fonctionnalités et garde-fous livrés

- `build_identity_rpc_batch()` convertit la sortie de `build_identity_records()` vers le format strict attendu par la RPC Supabase `record_identity_batch_v1`. Le lot contient uniquement `request_id`, `entities`, `identity_links` et `source_lineages` ; le diagnostic `skipped` reste local et n'est pas envoyé.
- `SupabaseIdentityRegistryWriter` fournit un adaptateur explicite. Il ne construit pas de client, ne lit pas de secret et ne déclenche aucune action lors de l'import ou de l'initialisation. La RPC n'est appelée que par invocation explicite de `record_identity_batch()`.
- Le writer refuse les lots hors du pilote secondaire UFCalendar UFC/PFL, les types d'entités non autorisés, les preuves incomplètes ou incohérentes, les lignées, les redirections et les décisions de remplacement. Il n'accepte que des candidats non vérifiés fondés sur des identifiants source déterministes.
- Les identités de combattants restent bloquées tant que la portée globale et la stabilité des identifiants UFCalendar ne sont pas explicitement garanties. Les documents fournisseur montrent des profils multi-organisations et des événements de fusion d'IDs, sans établir à eux seuls cette garantie.
- Les accusés de réception, compteurs, identifiants de requête et réponses idempotentes `already_recorded` sont contrôlés. Une reprise doit conserver exactement le payload et le `request_id` de la tentative initiale.
- Aucun workflow n'appelle le writer. Aucun candidat n'a été transmis à la RPC et aucune identité n'a été persistée par la PR #206.

### Vérifications

- Sur la tête finale de PR #206, les trois workflows ont conclu `success` : tests UFCalendar hors ligne [run 52664578831](https://github.com/Snip693Zz/mma-agenda/actions/runs/52664578831), vérification navigateur/agenda [run 52664578867](https://github.com/Snip693Zz/mma-agenda/actions/runs/52664578867) et tests collecteur/PostgreSQL [run 52664578859](https://github.com/Snip693Zz/mma-agenda/actions/runs/52664578859).
- Après la fusion, le déploiement GitHub Pages [run 52665157457](https://github.com/Snip693Zz/mma-agenda/actions/runs/52665157457) a conclu `success`. Le site expose les fichiers `sources/` ; le code source modifié par la PR #206 a donc été inclus dans le déploiement public.
- Le workflow post-fusion collecteur [run 52665158681](https://github.com/Snip693Zz/mma-agenda/actions/runs/52665158681) est terminé avec la conclusion `success` sur le commit de fusion #206.

### Contrôle Supabase et simulation hors ligne

- Le dernier audit indépendant Supabase, réalisé avant la fusion #206, avait relevé une collecte et 99 observations UFCalendar ; aucune entité canonique, aucun lien d'identité, aucune décision, lignée, projection ou snapshot n'était présent dans les tables contrôlées. Cet audit n'a pas été répété après la fusion.
- Une simulation hors ligne de la logique actuelle sur le rapport archivé a produit 23 candidats : 10 événements et 13 combats. Une observation relationnelle a été écartée avec le diagnostic `RELATION_REMAINS_SEPARATE_FROM_IDENTITY`.
- Cette simulation ne constitue ni une exécution directe du module en production, ni un appel RPC, ni une écriture ou une relecture Supabase. Elle ne prouve pas que le writer fonctionne contre la base hébergée.

### Limites et risques

- Le writer n'est pas raccordé à un workflow et aucune persistance d'identité réelle n'a été exécutée.
- La collecte UFCalendar, la résolution d'identités vérifiées, la résolution champ par champ, les projections, les propositions, l'enrichissement d'événements déjà publiés et la publication secondaire automatique restent à valider.
- La fusion d'une PR sur `main` peut déclencher GitHub Pages et publier les fichiers `sources/`. Les futures PR touchant ces chemins doivent mentionner explicitement cet effet avant fusion.
- Aucune migration, modification de droits ou de politique Supabase, activation de publication, exécution de workflow métier ou consommation de quota UFCalendar n'a été effectuée dans cette étape.

### Point de reprise

**Prochaine étape proposée :** revue indépendante en lecture seule du contrat de la RPC, des préconditions de sécurité et du chemin d'appel du writer, puis préparation d'un essai borné sur le lot candidat déjà connu. Ne pas exécuter la RPC, ne pas déclencher de workflow d'écriture et ne pas appeler UFCalendar sans autorisation distincte. Les identités combattants restent exclues jusqu'à confirmation de la portée des IDs fournisseur. Ne pas commencer l'intégration d'autres sources secondaires avant validation complète du parcours UFCalendar, de la collecte à l'affichage public, y compris l'enrichissement d'événements déjà publiés.

---

## 85. Vérifié — fusion de la protection contre les lots d'identités vides UFCalendar (30 décembre 2026)

### Références GitHub et fusion

- La PR [#208](https://github.com/Snip693Zz/mma-agenda/pull/208), « fix(ufcalendar): refuser les lots d’identités vides », a été fusionnée par squash le 30 décembre 2026.
- Commit de fusion et référence `main` vérifiée : `1e6953bbce29600ae515bafec49966d87c86c8d8`.
- Tête de PR : `7d8ef35ee9b567ea00648d0f5e5ef17b1cae3677`. La PR est fermée et `merged=true`.
- Deux fichiers modifiés, 14 insertions et aucune suppression :
  - `sources/ufcalendar/registry_writer.py`
  - `sources/ufcalendar/tests/test_registry_writer.py`

### Correctif et portée

- La validation `_validate_batch()` refuse désormais un lot si `entities` est vide OU si `identity_links` est vide. Le refus intervient avant tout appel à la RPC Supabase.
- Le test `test_identity_writer_rejects_empty_candidate_batch_before_rpc` vérifie le cas où les deux listes sont vides : une `ValueError` est attendue et le faux client RPC doit confirmer qu'aucun appel n'a été effectué.
- Le code protège séparément chacun des deux cas de liste vide, même si le test ajouté couvre explicitement le cas où les deux listes sont simultanément vides.
- Ce correctif est une protection du writer ; il ne raccorde pas celui-ci à un workflow et ne déclenche aucune persistance.

### Vérifications GitHub

- Sur la tête de PR, les quatre check-runs observés sont terminés : tests UFCalendar hors ligne `success`, tests du collecteur `success`, validation navigateur/agenda `success`, et aperçu du rapport archivé `skipped` (non applicable à cette PR).
  - Tests UFCalendar hors ligne : [run 52668743090](https://github.com/Snip693Zz/mma-agenda/actions/runs/52668743090).
  - Tests du collecteur : [run 52668743050](https://github.com/Snip693Zz/mma-agenda/actions/runs/52668743050).
  - Validation navigateur/agenda : [run 52668743051](https://github.com/Snip693Zz/mma-agenda/actions/runs/52668743051).
- Après fusion, le déploiement GitHub Pages [run 52669832101](https://github.com/Snip693Zz/mma-agenda/actions/runs/52669832101) est terminé avec la conclusion `success`. Les jobs `build`, `report-build-status` et `deploy` ont réussi.
- Après fusion, le contrôle du collecteur [run 52669833880](https://github.com/Snip693Zz/mma-agenda/actions/runs/52669833880) est terminé avec la conclusion `success` ; son job `tests` a réussi.

### Limites et effets de bord

- Aucun appel à `record_identity_batch_v1`, aucune écriture Supabase et aucune modification de données n'ont été effectués par cette PR.
- Aucun appel à l'API UFCalendar, aucune consommation de quota, aucune migration, aucun lancement de workflow métier, aucune création d'identité réelle, aucune résolution, projection, proposition ou publication métier n'ont été effectués.
- Le déploiement GitHub Pages après fusion est confirmé par GitHub. Aucun contrôle visuel du site public n'est revendiqué.
- Le writer reste non raccordé à un workflow de production. Les contrôles hors ligne et le test avec faux client RPC ne valident pas une écriture contre Supabase hébergé.

### Conclusion et point de reprise

**Validé :** le writer rejette les lots dont la liste des entités ou celle des liens d'identité est vide, avant tout appel RPC ; les contrôles CI de la PR et les contrôles post-fusion documentés ci-dessus ont réussi.

**Non validé :** appel réel de la RPC d'identité, persistance d'identités candidates, lecture par le writer à snapshots, résolution, projections, propositions, enrichissement d'événements déjà publiés et publication secondaire automatique.

**Prochaine étape proposée :** poursuivre la revue indépendante en lecture seule du contrat de la RPC, du chemin d'appel et des préconditions de sécurité du writer, puis définir un essai strictement borné avant toute écriture. Toute invocation réelle de la RPC, tout appel UFCalendar, tout raccordement de workflow et toute opération métier en aval nécessitent des autorisations distinctes. Ne pas commencer l'intégration d'autres sources secondaires avant validation complète du parcours UFCalendar, de la collecte à l'affichage public, y compris l'enrichissement d'événements déjà publiés.


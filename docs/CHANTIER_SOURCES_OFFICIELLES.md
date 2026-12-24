# Chantier — optimisation des collectes officielles

Dernière mise à jour documentaire : 24 décembre 2026.

Cette fiche décrit le chantier d'investigation et d'amélioration des collectes officielles UFC, PFL, ARES et Hexagone MMA. Elle ne prouve pas qu'une méthode candidate est intégrée ou opérationnelle. L'état livré reste celui du code sur main et des exécutions réellement vérifiées.

## 1. Objectif

Obtenir les données officielles nécessaires avec la méthode de collecte la plus rapide, simple, fiable et maintenable, sans perte de couverture, de fraîcheur, de provenance ou d'intégrité.

La règle vaut pour toutes les sources, officielles comme secondaires : ne pas conserver une méthode complexe par habitude si une méthode directe, gratuite, autorisée et suffisamment complète permet d'obtenir le même résultat.

## 2. Ordre permanent d'investigation

Pour chaque organisation et chaque type de donnée (événements, dates, cartes, combats, sections, horaires, résultats, changements) :

1. API officielle gratuite, documentée et adaptée au besoin.
2. Flux structuré fourni par la source (JSON, ICS, XML ou format équivalent).
3. Endpoint public ou interface technique accessible par un parcours normal ; consigner les conditions affichées et les incertitudes sans écarter automatiquement la piste pour ce seul motif.
4. Extraction HTML directe par requête HTTP.
5. Navigateur automatisé (Playwright ou équivalent), uniquement si les étapes précédentes ne permettent pas une collecte suffisante.

Cet ordre est une priorité de recherche, pas une préférence aveugle. Une API incomplète, instable ou payante peut être moins pertinente qu'une méthode plus directe. Les conditions affichées et les incertitudes doivent être consignées et présentées au propriétaire, sans abandon automatique de la piste pour ce seul motif. Une méthode candidate ne doit jamais être considérée comme juridiquement autorisée uniquement parce qu'elle est techniquement accessible.

## 3. Grille obligatoire de comparaison

Pour chaque méthode actuelle et candidate, conserver une comparaison datée :

- **Couverture** : événements passés/futurs, cartes complètes, combats, sections, horaires, résultats et annulations.
- **Exactitude** : correspondance avec les pages officielles et les données attendues.
- **Fraîcheur** : délai de mise à jour, fréquence de publication et détection des changements.
- **Fiabilité** : disponibilité, erreurs HTTP, réponses vides, pagination, stabilité du schéma et gestion des cas incomplets.
- **Simplicité** : nombre de requêtes, dépendances, navigateur, cookies, authentification, complexité de parsing.
- **Performance** : durée moyenne, volume de requêtes et charge induite.
- **Coût** : coût total nul ; aucun abonnement, crédit ou API payante sans décision expresse.
- **Droits et accès** : documentation, conditions d'utilisation, limites, authentification et autorisation d'automatisation/stockage.
- **Maintenance** : facilité de diagnostic, tests, versionnement et détection d'une évolution de format.
- **Secours** : comportement en cas d'indisponibilité, de changement de schéma ou de couverture partielle.

Documenter les inconnues plutôt que les transformer en conclusions.

## 4. Méthodes candidates par organisation

### UFC

- Piste identifiée : la page officielle expose un identifiant event_fmid dans drupalSettings.eventLiveStats.
- Endpoint JSON candidat : https://d29dxerjsp82wz.cloudfront.net/api/v3/event/live/{event_fmid}.json.
- Statut : piste technique issue de la lecture du code/page ; endpoint non documenté officiellement dans les éléments examinés. Ne pas le présenter comme une API publique garantie.
- Vérifications : présence pour tous les événements pertinents, contenu des combats et résultats, champs absents, erreurs HTTP, évolution du schéma, fréquence d'actualisation et conditions d'utilisation.
- Comparaison : exécuter en parallèle du collecteur actuel en lecture seule sur un échantillon couvrant événements futurs, passés, cartes incomplètes et événements sans flux JSON.

### PFL

- Piste identifiée : appel /ajax/get_fight_card_component, avec paramètres observés event_tag et is_mobile.
- Statut : l'appel est utilisé depuis le chemin Playwright ; un appel HTTP autonome sans navigateur n'est pas encore démontré.
- Vérifications : méthode HTTP, paramètres, en-têtes et cookies strictement nécessaires, contenu renvoyé, pagination/sections, stabilité et conditions d'accès.
- Comparaison : confronter les réponses directes au HTML obtenu par Playwright et aux fiches officielles. Ne pas simuler ni contourner une authentification ou une protection.

### ARES

- Piste identifiée : pages officielles de compétition avec paramètre ?competition={id}.
- Statut : extraction HTML directe envisagée ; couverture et structure complète non établies.
- Vérifications : découverte des compétitions, pagination, cartes, combats, résultats, événements incomplets, changements de page et liens de détail.
- Comparaison : contrôler plusieurs compétitions et plusieurs états d'événement face au collecteur actuel.

### Hexagone MMA

- Piste identifiée : API WordPress officielle ; les types hexagone-mma-event et combattant ont été rapportés comme exposés.
- Statut : champs, relations, pagination et couverture réelles non établis.
- Vérifications : endpoints accessibles publiquement, schéma, relations événement/combattants, dates, statuts, résultats, pagination et conditions d'utilisation.
- Comparaison : confronter les données à l'extraction HTML existante et aux pages officielles.

## 5. Protocole de test sans risque

1. Relever le comportement du collecteur existant sur un échantillon représentatif.
2. Tester la méthode candidate en lecture seule, sans écriture Supabase, publication ni modification du workflow.
3. Normaliser les deux résultats avec les mêmes règles et comparer les événements et les champs.
4. Mesurer couverture, exactitude, fraîcheur, durée, erreurs, dépendances et volume de requêtes.
5. Tester les cas limites : événement absent, carte partielle, date modifiée, combat ajouté/retiré, réponse vide, erreur HTTP, pagination et schéma inattendu.
6. Ajouter des tests de non-régression avant toute proposition de changement.
7. Prévoir un retour arrière vers le collecteur actuel.
8. Présenter les résultats et les limites au propriétaire avant toute modification du code ou des workflows.

## 6. Critères d'arrêt

Arrêter l'investigation ou ne pas retenir la méthode si :
- l'identité de l'organisation, la discipline ou la provenance reste incertaine au point de risquer une mauvaise qualification ;
- la méthode nécessite un paiement, un abonnement ou des crédits supplémentaires ;
- elle exige de contourner une authentification, un CAPTCHA, une protection anti-automatisation, un quota, une limitation de débit ou un blocage technique volontaire ;
- elle provoque un refus ou un blocage technique : ne pas insister ni multiplier les tentatives ;
- sa couverture est inférieure sans solution de secours acceptable ;
- les résultats divergent sans explication ou la provenance ne peut pas être conservée ;
- les erreurs ou changements de format ne peuvent pas être détectés de façon fiable ;
- la comparaison ou les tests de non-régression ne sont pas concluants.

Des conditions d'utilisation floues ou restrictives doivent être consignées et présentées au propriétaire ; elles ne constituent pas, à elles seules, un motif automatique d'abandon. L'accès technique ne prouve pas un droit de réutilisation. Les contrôles techniques ne doivent jamais être contournés.

Une erreur temporaire de contenu n'est pas automatiquement un défaut d'intégrité. En revanche, tout risque de doublon, d'écriture incohérente, de perte d'historique ou de publication partielle non réparable impose l'arrêt.

## 7. Réévaluation périodique

À chaque évolution importante d'un fournisseur, puis lors des audits périodiques du projet, vérifier si une méthode plus directe est apparue : API gratuite, flux structuré, nouvel endpoint documenté ou simplification du parcours actuel. Consigner la date de vérification et les preuves. Une méthode non disponible aujourd'hui peut le devenir ultérieurement.

## 8. Périmètre et autorisations

- Les organisations multidisciplinaires peuvent être admises. Distinguer la discipline de l'organisation, de l'événement et de chaque combat ; une discipline inconnue ne doit jamais être supposée MMA.
- Dans la première phase, seuls les événements et combats identifiés comme MMA alimentent la publication MMA. L'héritage automatique de discipline depuis l'organisation ou l'événement vers un combat n'est pas validé.
- Cette fiche autorise l'investigation documentaire et la comparaison en lecture seule ; elle n'autorise pas une modification du code, des workflows, des secrets, des permissions ou de Supabase.
- Aucun collecteur existant ne doit être remplacé sans autorisation explicite du propriétaire.
- Toute activation d'une nouvelle voie d'écriture ou publication relève d'une autorisation distincte.

## 9. Références de pilotage

- [Contexte permanent](AI_CONTEXT.md) — règles durables et autorisations.
- [Gestion des sources](SOURCE_MANAGEMENT.md) — inventaire, provenance et réconciliation.
- [Feuille de route](ROADMAP.md) — ordre des chantiers.
- [État du projet](PROJECT_STATUS.md) — état vérifié et point de reprise.

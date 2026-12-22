# Collaboration IA — MMA Agenda

Dernière vérification documentaire : 20 décembre 2026. Capacités Perplexity : dernier relevé indépendant du 11 décembre 2026.

Ce document définit l’organisation durable du travail entre le propriétaire, ChatGPT, Perplexity, GitHub Actions et Supabase. Il complète [AI_CONTEXT.md](AI_CONTEXT.md), qui contient les règles générales du projet, et [PROJECT_STATUS.md](PROJECT_STATUS.md), qui décrit son état courant. En cas de conflit, les règles de `AI_CONTEXT.md` restent prioritaires.

## 1. Objectif

Construire une collaboration dans laquelle les capacités des différentes IA sont complémentaires, afin de réduire les erreurs, les oublis, les modifications non autorisées et la dépendance à une seule conversation.

Aucune IA ne doit supposer que l’autre a vérifié un élément. Les résultats importants doivent pouvoir être contrôlés à partir des sources réelles : GitHub, Supabase, journaux d’exécution et rapports de tests.

## 2. Répartition des rôles

- **Propriétaire** : définit les objectifs, valide les changements, autorise les écritures, décide des fusions et des déploiements, et conserve la maîtrise des accès et des paramètres sensibles. Les explications et les manipulations doivent rester réalisables depuis un smartphone Android.
- **Perplexity** : opérateur technique principal pour les opérations GitHub et Supabase autorisées. Il lit et analyse le dépôt, prépare et effectue les modifications expressément autorisées, ouvre les PR et produit les rapports nécessaires au contrôle indépendant.
- **ChatGPT** : conseiller technique indépendant. Il analyse l’architecture et la stratégie, prépare les missions, contrôle de façon croisée les résultats, détecte les incohérences et les risques, et prépare les propositions de mise à jour documentaire.
- **GitHub Actions** : environnement d’exécution des contrôles automatisés du dépôt.
- **Supabase** : référence de l’état réel de la base.

Aucune IA ne doit supposer que l’autre a vérifié un élément. Un compte rendu d’une IA n’est jamais, à lui seul, une preuve indépendante de ce qu’elle affirme.

## 3. Capacités des connecteurs

Les capacités sont classées ainsi :

- **vérifiée en pratique** : utilisée avec succès dans la session indiquée ;
- **disponible mais non testée** : un outil existe, mais il n’a pas été utilisé ;
- **déclarée** : annoncée par un outil, une IA ou le propriétaire sans vérification propre ;
- **indisponible** : aucun outil correspondant dans la session ;
- **à vérifier** : non établie.

L’existence d’un outil ne prouve pas qu’une capacité fonctionne. Les capacités doivent être revérifiées dans chaque session.

### ChatGPT (relevé du 11 décembre 2026)

ChatGPT a consulté des fichiers, des PR, des exécutions (runs), des jobs, des étapes, des journaux et des artefacts GitHub. Il a téléchargé et lu un artefact PFL. Ces constats sont rapportés à partir de sa session ; Perplexity ne les a pas reproduits.


### ChatGPT — vérification complémentaire du 20 décembre 2026

- Vérifié en pratique dans cette session : lecture du commit et des fichiers de `main`, lecture des métadonnées et descriptions de PR, comparaison de branches avec décompte des commits en avance/en retard, lecture des métadonnées d'un run et de ses jobs GitHub Actions, lecture de l'état du projet Supabase et de la liste des migrations.
- Ces vérifications ont notamment permis de confirmer le commit `62f0bf8`, les fusions #127 à #132, le run `50580351112` et la présence de la migration PFL `20261219235512` dans l'historique Supabase.
- Non testé dans cette session : écriture GitHub, fusion de PR, application de migration, modification de données ou de permissions, lancement ou relance d'un workflow.
- Non vérifié dans cette session : capacités actuelles de Perplexity, valeur des variables/secrets GitHub, accès aux journaux détaillés du run et comportement réel de publication PFL.
- Ce relevé décrit uniquement les capacités observées côté ChatGPT dans cette session ; il ne remplace pas un test des connecteurs de Perplexity.

### Perplexity (relevé du 11 décembre 2026)

- Vérifié en pratique : lecture des fichiers, commits, branches et PR ; lecture des workflows ; lecture des résultats finaux des checks d’une PR (nom, état, conclusion, heures et lien, sans les étapes ni les journaux) ; lecture du projet, des tables, des migrations et des journaux Supabase ; requêtes `SELECT` de catalogue, avec un comportement irrégulier du connecteur.
- Indisponible lors de l’audit : liste des exécutions, journaux détaillés des jobs, liste et téléchargement des artefacts, déclenchement manuel d’un workflow, relance d’un job échoué.
- Disponible mais non testé lors de l’audit : création de branches, de fichiers, de commits et de PR ; écritures et migrations Supabase. Les capacités d’écriture ne sont pas considérées comme testées du seul fait que les outils existent.

## 4. GitHub Actions

- Distinguer les checks visibles sur une PR, les exécutions (runs), les jobs, les étapes et les journaux. Un check visible ne donne pas accès aux étapes ni aux journaux.
- Un workflow configuré n’est pas la preuve qu’il a été exécuté. Un check réussi ne prouve ni que tous les comportements sont corrects, ni que le déploiement public ou la production fonctionnent.
- Certains workflows peuvent écrire dans Supabase ou sur `main`. Voir [Automatisations](AUTOMATION.md).
- Aucun workflow d’écriture ne doit être lancé sans autorisation explicite du propriétaire. Aucun redémarrage de job n’est effectué sans autorisation.
- Ne jamais supposer qu’un artefact existe parce qu’un workflow en prévoit un.

## 5. Supabase

- Distinguer la lecture, la requête SQL, la migration et l’écriture.
- `execute_sql` n’est pas intrinsèquement une opération en lecture seule.
- Les outils d’exécution SQL et d’application de migrations de Perplexity visent le projet connecté. Ne pas supposer qu’il s’agit d’une base de test.
- Vérifier l’existence d’une branche de développement ou d’un environnement isolé avant de le considérer comme isolé.
- Distinguer les migrations enregistrées dans Supabase des fichiers présents dans `supabase/migrations/`. Voir [Supabase](SUPABASE.md).
- Les paramètres « Automatic branching » et « Deploy to production » de l’intégration GitHub/Supabase restent non vérifiés. Ne pas présumer qu’ils sont désactivés.

## 6. Méthode de collaboration

1. Commencer par des contrôles en lecture seule.
2. Définir l’objectif, le périmètre, les risques et les critères de réussite.
3. Faire effectuer uniquement les opérations autorisées.
4. Exiger des preuves précises pour les opérations annoncées.
5. Faire contrôler les résultats indépendamment lorsque les outils le permettent.
6. Distinguer les faits vérifiés, les déclarations, les hypothèses et les points non vérifiés.
7. Signaler les divergences avant toute étape supplémentaire.

## 7. Sécurité et autorisations

- Aucune écriture sans autorisation explicite.
- Aucune fusion automatique de PR.
- Aucun secret, mot de passe ou jeton dans la documentation, les conversations ou les journaux.
- Préférer les changements limités, réversibles et testables.
- Une mission documentaire n’autorise aucune modification du code, des workflows ou de Supabase.
- Une autorisation est limitée à la mission et aux opérations qu’elle décrit.
- Ne pas contourner une permission manquante en changeant de méthode ou en élargissant le périmètre.

## 8. Preuves attendues pour chaque livraison

- Branche et commit de départ.
- Fichiers modifiés.
- Diff complet.
- SHA du commit produit.
- Numéro et URL de la PR.
- Résultats des checks et, lorsqu’ils sont disponibles, identifiants des exécutions.
- Limites et vérifications non effectuées.

## 9. Procédure de reprise

1. Relire les documents de référence sur `main`.
2. Vérifier les PR, les branches et les commits.
3. Revérifier les capacités des connecteurs nécessaires à la mission.
4. Ne pas se fier uniquement à la mémoire ni aux anciens rapports.

## Annexe — Inventaires d’outils observés le 11 décembre 2026

- ChatGPT : 89 outils GitHub et 37 outils Supabase.
- Perplexity : 46 outils GitHub et 37 outils Supabase.

Ces nombres sont des relevés ponctuels, pas des garanties de capacité. Le dépôt est public d’après l’audit GitHub du 11 décembre 2026 ; ne pas le supposer privé. Les réglages « Automatic branching » et « Deploy to production » de l’intégration Supabase restent non vérifiés.

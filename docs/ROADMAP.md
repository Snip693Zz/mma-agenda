# Feuille de route

État documentaire au 10 décembre 2026. Le code décrit ce qui est implémenté ; les politiques et les déclencheurs décrivent ce qui est configuré. Ni l’un ni l’autre ne suffit à confirmer le résultat en production.

Le suivi de l’état courant et le point de reprise sont dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Cette feuille de route décrit les travaux à valider ou à développer.

## Implémenté dans le dépôt

- Interface statique : calendrier, listes à venir et historique, fiches, états de chargement, intégration Supabase et deux niveaux de secours.
- Collecte et publication contrôlée UFC et PFL ; export du fichier de secours et tests Python/Playwright. Voir [Automatisations](AUTOMATION.md) pour les déclencheurs et effets d’écriture.
- Création de nouvelles cartes PFL distincte du rafraîchissement des cartes existantes. La règle du projet est de préserver les cartes existantes lors de la création.

## Configuration et exécution : preuves disponibles

- Le relevé Supabase montre quatre politiques UFC actives, les deux politiques PFL de publication et de création d’événements actives, et `card_refresh_v1` désactivée. Les chiffres et l’historique des migrations sont dans [Supabase](SUPABASE.md).
- Selon le résumé rapporté du run #169, le workflow quotidien lancé manuellement a réussi. Le volet cartes PFL avait les deux drapeaux actifs, mais aucun candidat et aucun appel SQL d’enregistrement. Cela ne confirme pas une publication de nouvelle carte de bout en bout.
- Le run #169 signalait un refus UFC `Soiree non admissible` (`P0001`). La fonction de publication contrôle notamment que la date de la soirée n’est pas passée en UTC. La proposition visait la soirée Saudi du 5 décembre 2026, déjà passée lors de sa création le 6 décembre ; le refus est donc cohérent avec ce contrôle. La proposition était toujours en attente lors du relevé. La fréquence de répétition de cet avertissement n’a pas été vérifiée.
- L’URL publique, la configuration GitHub Pages et les valeurs actuelles des variables Actions restent non vérifiées. Le job `browser` de `verify.yml` a terminé avec succès sur le commit `7987fe6` de la PR #93 le 10 décembre 2026. Ce résultat valide le check de la PR, pas le déploiement public.

## À valider ou à développer

- Confirmer la chaîne PFL de création de cartes sur un candidat réel jusqu’à l’affichage public, et traiter séparément la décision d’activer ou non le rafraîchissement des cartes existantes.
- Examiner le refus UFC et distinguer les propositions en attente de traitement de celles destinées uniquement à la veille.
- Rapprocher et versionner l’historique SQL manquant après comparaison des contenus, sans réappliquer des migrations déjà enregistrées.
- Évaluer une collecte dédiée ARES et Hexagone : les organisations sont présentes en base, mais aucun workflow dédié n’a été trouvé.
- Évaluer l’extension de la vérification des palmarès au-delà du workflow manuel PFL, le regroupement des diagnostics historiques et des tests navigateur indépendants de l’horloge réelle.

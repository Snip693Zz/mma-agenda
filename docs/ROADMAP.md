# Feuille de route

État documentaire au 20 décembre 2026. `main` est la référence pour ce qui est intégré. Une PR ouverte, un workflow configuré ou des tests CI réussis ne prouvent pas une publication en production.

Le point de reprise détaillé est dans [PROJECT_STATUS.md](PROJECT_STATUS.md). Les règles durables sont dans [AI_CONTEXT.md](AI_CONTEXT.md), l'inventaire des sources dans [SOURCE_MANAGEMENT.md](SOURCE_MANAGEMENT.md), les déclencheurs dans [AUTOMATION.md](AUTOMATION.md) et les constats de base dans [SUPABASE.md](SUPABASE.md).

## État vérifié

- `main` : commit `1498e253acb67475d7f687687c920ef27c263e3e`, intégrant notamment la PR #121 (référentiel des sources) et la PR #122 (fiabilité des dates UFC/PFL).
- PR #109 : ouverte, en brouillon, à jour sur `main`, quatre contrôles CI réussis. Le code du publisher transactionnel PFL est donc testé en CI, mais la PR n'est pas intégrée.
- La proposition SQL de #109 n'est pas appliquée à Supabase : le contrôle de production du 20 décembre confirme l'absence de la table de politique et de la fonction RPC attendues.
- PR #119 : ouverte et en brouillon ; retrait de l'affichage public des anciens rapports PFL proposé, sans modification des permissions SQL.

## Priorités

1. **Terminer la préparation de la PR #109 sans précipiter sa fusion.** Vérifier que `PFL_POSITION_PUBLISH` est absente ou désactivée, actualiser la description de la PR et terminer la revue des dépendances de production.
2. **Traiter séparément le déploiement SQL du publisher PFL.** Comparer la proposition au schéma réel, vérifier le propriétaire et les droits effectifs, évaluer les verrous de table et demander une autorisation spécifique avant toute migration ou activation.
3. **Reprendre la PR #119.** Vérifier son diff et ses contrôles, puis examiner séparément l'exposition SQL de la fonction de consultation des rapports PFL : le retrait de l'interface ne modifie pas les permissions de la base.
4. **Poursuivre la fiabilité des données UFC/PFL.** Contrôler les effets réels de la politique des dates explicites intégrée par #122, puis traiter les propositions et les erreurs par événement.
5. **Poursuivre les chantiers transversaux.** Permissions et migrations Supabase, registre d'identité canonique, provenance par champ, fraîcheur du fichier de secours et couverture quotidienne ARES/Hexagone.

## Repères historiques

- L'interface statique, les collecteurs UFC/PFL, les mécanismes de propositions et les exports de secours sont présents dans le dépôt. Leur présence ne prouve pas que toutes les voies publient effectivement des données.
- Le relevé du 10 décembre signalait quatre politiques UFC actives, les politiques PFL de publication et de création d'événements actives, et `card_refresh_v1` désactivée. Ces valeurs sont historiques et doivent être revérifiées avant toute décision.
- Le run #169 avait réussi au niveau du workflow mais n'avait trouvé aucun candidat de création de carte PFL et n'avait effectué aucun appel SQL d'enregistrement de carte. Il ne prouve pas une publication de bout en bout.
- Les écarts historiques entre l'historique des migrations Supabase et les fichiers versionnés dans Git restent à inventorier et à comparer par contenu avant toute tentative de reconstruction.

# MMA Agenda

Agenda MMA personnel issu de la V4.7. L’interface statique propose un calendrier, une liste et des fiches de soirées et de combats pour l’UFC, le PFL, ARES et Hexagone.

## État du projet

- L’intégration Supabase est implémentée dans `supabase-sync.js`. En cas de lecture indisponible ou incohérente, l’interface garde `mma-data.json` s’il a été validé, sinon les données intégrées à `app.js`.
- GitHub Actions définit des collectes planifiées pour l’UFC et le PFL. Collecte, journalisation et publication sont des étapes distinctes. Certains traitements PFL dépendent des variables Actions et des politiques SQL. Aucun workflow dédié à ARES ou Hexagone n’a été trouvé.
- `fallback-refresh.yml` est planifié quotidiennement et ne crée un commit sur `main` que si l’export a changé.
- Relevé du 10 décembre 2026 : 12 tables dans le schéma `public`. La base comptait 18 événements, 32 cartes (28 actives), 172 combats, 89 fiches de palmarès et 318 propositions. Ces volumes ne décrivent ni le fichier de secours ni les compteurs affichés.
- L’URL publique et la configuration GitHub Pages n’ont pas été vérifiées.

## Validation et contribution

1. Vérifier le mois courant et la navigation entre les mois.
2. Vérifier sur smartphone via HTTPS le bouton Liste, les filtres et les fiches. `verify.yml` prévoit des tests Playwright sur les PR vers `main`, même si elles ne modifient que la documentation. La présence des tests ne prouve pas leur réussite ni le fonctionnement du site public.
3. Vérifier les compteurs sur les données effectivement chargées, pas sur le HTML statique.
4. Vérifier qu’un JSON absent ou invalide ne supprime pas les données intégrées.
5. Tester la découverte et la mise à jour sur des sources réelles avant de déclarer une chaîne opérationnelle.
6. Ne jamais commiter de secret ni de mot de passe. Le navigateur utilise une clé publiable ; la clé de service est réservée aux automatisations autorisées.
7. Conserver les noms sans fiche, ne jamais inventer de palmarès et préserver les cartes PFL existantes lors de la création de nouvelles cartes.

## Documentation technique

- [Architecture](docs/ARCHITECTURE.md)
- [Supabase](docs/SUPABASE.md)
- [Automatisations et 28 workflows](docs/AUTOMATION.md)
- [Feuille de route](docs/ROADMAP.md)
- [Contexte et règles permanentes pour l’IA](docs/AI_CONTEXT.md)
- [État du projet et point de reprise](docs/PROJECT_STATUS.md)

# MMA Agenda

Agenda MMA personnel issu de la V4.7. L’interface statique propose un calendrier, une liste et des fiches de soirées et de combats pour l’UFC, le PFL, ARES et Hexagone.

## État du projet

- L’intégration Supabase est en place : `supabase-sync.js` charge les données de l’agenda depuis Supabase. Si la lecture échoue ou si les données sont incohérentes, l’interface conserve `mma-data.json` s’il est valide, ou les données intégrées à `app.js` dans le cas contraire.
- GitHub Actions définit des collectes planifiées pour l’UFC et le PFL. Collecte, journalisation et publication sont des étapes distinctes : une proposition n’est pas nécessairement publiée. Certains traitements PFL dépendent des variables Actions et des politiques SQL. Aucun workflow dédié à ARES ou Hexagone n’a été trouvé.
- Le workflow `fallback-refresh.yml` est planifié quotidiennement et ne crée un commit sur `main` que si l’export `mma-data.json` a changé.
- Au 10 décembre 2026, le schéma `public` de Supabase comptait 12 tables, dont 18 événements, 32 cartes (28 actives), 172 combats, 89 fiches de palmarès et 318 propositions. Ces chiffres décrivent la base à cette date, pas les données de secours ni les compteurs affichés.
- L’URL publique et la configuration GitHub Pages n’ont pas été vérifiées.

## Validation et règles de contribution

1. Vérifier que le calendrier s’ouvre sur le mois en cours et que les événements restent accessibles en naviguant entre les mois.
2. Vérifier sur smartphone via HTTPS le bouton Liste, les filtres et les fiches. Le dépôt fournit des tests Playwright et des tests Python du collecteur ; leur présence ne remplace pas une validation en conditions réelles.
3. Vérifier les compteurs à partir des données effectivement chargées, pas du HTML statique.
4. Vérifier qu’un JSON absent ou invalide ne supprime pas les données intégrées.
5. Avant de déclarer une nouvelle chaîne de collecte opérationnelle, tester la découverte et la mise à jour sur des sources réelles.
6. Ne jamais commiter de secret ni de mot de passe. Le navigateur utilise une clé Supabase publiable ; la clé de service est réservée aux automatisations autorisées.
7. Conserver les noms des participants même sans fiche et ne jamais inventer un palmarès. La création automatisée de cartes PFL doit préserver les cartes existantes.

## Documentation technique

- [Architecture](docs/ARCHITECTURE.md) : interface et flux de données.
- [Supabase](docs/SUPABASE.md) : tables, relations, politiques et distinction entre migrations versionnées et migrations enregistrées dans Supabase.
- [Automatisations](docs/AUTOMATION.md) : collecte, publication, synchronisation et inventaire des 28 workflows.
- [Feuille de route](docs/ROADMAP.md) : fonctionnalités disponibles, points à valider et travaux restants.

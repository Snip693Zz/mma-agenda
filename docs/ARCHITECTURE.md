# Architecture

Vérifié le 10 décembre 2026 sur `main`.

## Vue d'ensemble

```
sources officielles (ufc.com, pflmma.com, ...)
        |  GitHub Actions + collecteur Python/Node (collector/)
        v
Supabase (Postgres) : propositions -> décisions -> publication -> tables publiques
        |  lecture REST (clé publique)           |  export quotidien
        v                                        v
site statique (supabase-sync.js)          mma-data.json (secours, commité sur main)
```

## Dépôt GitHub

| Chemin | Rôle |
|---|---|
| `index.html`, `app.js`, `month-nav.js`, `list-tabs.js`, `supabase-sync.js` | Interface du site |
| `mma-data.json` | Données de secours, régénérées depuis Supabase |
| `collector/` | Collecte, comparaison, publication et tests Python/Node |
| `supabase/migrations/` | 10 migrations SQL (voir docs/SUPABASE.md) |
| `maintenance/` | Scripts ponctuels (repli UFC, heures nulles, Saudi) |
| `tests/` | Tests Playwright (`agenda.spec.cjs`, `timing-null.spec.cjs`) et tests Python PFL/UFC |
| `.github/workflows/` | 28 workflows (voir docs/AUTOMATION.md) |

## Interface

Site statique sans compilation. Le chargement se fait en deux temps :

1. Données de secours : données intégrées à `app.js`, puis `mma-data.json` si valide. Un JSON absent ou invalide ne supprime pas les données intégrées.
2. `supabase-sync.js` lit les tables `events`, `event_cards`, `fights` et `fighters` par pages de 500 lignes, avec une limite de 12 secondes. Il refuse les données incohérentes (doublons, base vide, carte ou combat orphelin, lien non http/https). Si tout est valide, il remplace les données et affiche « Données synchronisées » ; sinon « Affichage des données de secours ».

Les cartes avec `is_active = false` ne sont pas affichées. L'interface lit aussi le dernier rapport PFL via la fonction `pfl_reconciliation_reports_v1`.

Le site utilise uniquement une clé publique Supabase en lecture ; aucune clé secrète n'est dans le dépôt.

Le calendrier s'ouvre sur le mois en cours ; les tests de `tests/agenda.spec.cjs` suivent ce comportement.

## Données de secours

`fallback-refresh.yml` exporte Supabase vers `mma-data.json` chaque jour et commite sur `main` si le fichier change. Les données intégrées à `app.js` sont une seconde couche de secours : les tests attendent 8 événements, 61 combats et 59 fiches (valeurs de `tests/agenda.spec.cjs`, non recomptées dans `app.js`).

## Non vérifié

- Adresse publique et configuration GitHub Pages.
- Valeurs des variables GitHub Actions et existence des secrets.

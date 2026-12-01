# CLAUDE.md — Congress Tracker

## Contexte

Outil personnel de Vincent : repérer les membres du Congrès américain dont les trades d'actions battent le S&P 500
**et restent copiables** malgré le délai légal de déclaration (jusqu'à 45 jours), puis être alerté de leurs nouveaux
trades. Consultable sur téléphone via GitHub Pages ; mis à jour chaque jour par GitHub Actions.

Vincent apprend Claude Code en construisant ce projet : expliquer brièvement les bonnes pratiques quand elles servent.

## Règles

- **Pas de conseil d'investissement**, pas d'exécution d'ordre : l'outil informe, Vincent décide et passe ses ordres.
- Tous les montants sont des **estimations** (milieu des fourchettes déclarées) : le dire partout où on les affiche.
- **Attribution Tracefour obligatoire** (CC BY 4.0) sur la page.
- Dépôt **public** : aucun secret ni donnée personnelle dans le code. Clés en secrets GitHub (`TRACEFOUR_API_KEY`,
  `NTFY_TOPIC`), jamais commitées.
- Les critères vivent dans `config/criteria.yaml` ; la correspondance commission → secteurs dans
  `config/committee_sectors.yaml`. Les modifier là, pas dans le code.

## Architecture

| Chemin | Rôle |
|---|---|
| `src/tracker/sources/tracefour.py` | Trades par élu (1 appel/élu, 60 req/h sans clé, 600 avec). Plafond 500 trades/élu : le cache **fusionne** pour allonger l'historique |
| `src/tracker/sources/prices.py` | Cours ajustés (Yahoo, non officiel : à remplacer ici seulement si besoin) |
| `src/tracker/sources/committees.py` | Commissions (unitedstates/congress-legislators) + rapprochement élu ↔ bioguide |
| `src/tracker/sources/sectors.py` | Ticker → SIC (SEC) → grands secteurs |
| `src/tracker/metrics.py` | Simulation réel / délai-ajusté / miroir SPY et critères |
| `src/tracker/pipeline.py` | Chaîne complète → `site/data.json` → alertes |
| `src/tracker/alerts.py` | Notifications ntfy.sh pour les élus retenus |
| `site/` | Page statique (HTML/CSS/JS sans framework) |
| `data/` | Caches commités (données publiques) |

## Commandes (Windows, depuis la racine)

- `.venv/Scripts/python -m pytest -q` : tests
- `.venv/Scripts/python -m ruff check src tests` : lint
- `.venv/Scripts/python -m tracker run --members nancy-pelosi,ro-khanna` : essai sur quelques élus
- `.venv/Scripts/python -m tracker run --offline` : recalcul sans réseau (caches seulement)
- `.venv/Scripts/python -m tracker test-alert` : notification de test (avec `NTFY_TOPIC`)
- `.venv/Scripts/python -m http.server 8765 --directory site` : voir la page en local

## Limites connues

- Historique tronqué pour les gros traders (plafond Tracefour de 500 trades) : signalé par `truncated` sur la page.
- Options exclues en V1. Titres radiés ou renommés (ex. SQ → XYZ) : trades ignorés faute de cours.
- Portefeuille estimé = positions connues depuis 2018 uniquement (sous-estimé).

## Git

Conventional Commits. Le workflow commite lui-même `data/` et `site/data.json` chaque jour (`data: daily update`).

## Feuille de route

V2 : portefeuilles de l'administration (filers OGE via Tracefour `/v1/trackers`), étiquettes « sponsors » ;
plus tard : historique complet via les PDF du House Clerk, mentions par Trump.

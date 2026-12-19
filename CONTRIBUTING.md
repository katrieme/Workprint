# Contribuer à Workprint

Merci de votre intérêt ! Les contributions sont bienvenues : catalogue de logiciels, analyses,
dashboard, documentation, corrections.

## Environnement de développement

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format .
```

Dashboard sur des données fictives :

```powershell
$env:WORKPRINT_DATA = "$PWD\data"; $env:PYTHONPATH = "server"
.\.venv\Scripts\python -m workprint_server init --org "PME Démo" --password "demo-password-123"
.\.venv\Scripts\python -m workprint_server demo
.\.venv\Scripts\python -m workprint_server run
```

Puis http://localhost:8765/ (identifiant `admin`). Le dossier `data/` est ignoré par git.

L'agent ne fonctionne que sous Windows : `python -m workprint_agent --status` depuis `agent/`,
ou `.\deploy\build-agent.ps1` pour construire l'exécutable.

## Règles du projet

- **Vie privée d'abord.** Toute nouvelle donnée collectée doit être minimisée sur le poste,
  décrite dans l'écran d'accord (`agent/workprint_agent/consent.py`) et dans `docs/RGPD.md`,
  et désactivable si elle n'est pas indispensable. Pas de frappes clavier, de contenu du
  presse-papiers, de contenu de champs ni de captures d'écran.
- **Tests.** Ajoutez un test pour chaque comportement nouveau, en particulier pour la
  minimisation (`tests/test_workprint.py`).
- **Style.** `ruff check` et `ruff format` doivent passer (la CI les vérifie).
- **Dépendances.** Le serveur reste léger (FastAPI, uvicorn, SQLite) ; le dashboard n'utilise
  aucune bibliothèque externe ni CDN.
- **Langue.** L'interface, les messages et la documentation sont en français.

## Catalogue de logiciels

`server/workprint_server/catalog.json` reconnaît les logiciels et SaaS courants en PME. Pour en
ajouter : exécutable (en minuscules) ou domaine, nom lisible et catégorie existante. Les
propositions pour d'autres pays ou secteurs sont bienvenues.

## Pull requests

1. Une PR par sujet, avec une description du *pourquoi*.
2. CI verte (lint + tests sous Windows).
3. Pour une évolution de la collecte, mettez à jour l'écran d'accord et `docs/RGPD.md`.

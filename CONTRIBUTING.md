# Contribuer à Workprint

Merci de votre intérêt ! Les contributions sont bienvenues : catalogue de logiciels, analyses,
tableau de bord, documentation, corrections.

## Environnement de développement

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format .
```

Tableau de bord sur des données fictives :

```powershell
$env:WORKPRINT_DATA = "$PWD\data"; $env:PYTHONPATH = "server"
.\.venv\Scripts\python -m workprint_server demo
.\.venv\Scripts\python -m workprint_server run --open
```

L'adresse à ouvrir, avec la clé locale, s'affiche au lancement. Le dossier `data/` est ignoré par git.

`demo` charge la freelance tech ; `demo --liste` donne les autres profils fictifs (comptable, tout dans Chrome, niveau Essentiel, premier jour…) : `demo comptable`, etc.

La collecte ne fonctionne que sous Windows : `.\deploy\build-agent.ps1` construit `Workprint.exe`.

## Règles du projet

- **Vie privée d'abord.** Toute nouvelle donnée collectée appartient à un niveau (Essentiel,
  Détaillé ou Complet), est montrée sur l'écran de démarrage et dans Paramètres
  (`server/workprint_server/pages_setup.py`), appliquée dans `db.record`, effacée par
  `drop_above_level` et décrite dans `docs/RGPD.md`. Les protections fixes (mots de passe,
  navigation privée, logiciels exclus, masquage des IBAN et cartes) valent à tous les niveaux.
- **Tests.** Ajoutez un test pour chaque comportement nouveau, en particulier pour les niveaux
  et les protections (`tests/test_workprint.py`).
- **Style.** `ruff check` et `ruff format` doivent passer (la CI les vérifie).
- **Dépendances.** Le tableau de bord reste léger (FastAPI, uvicorn, SQLite) et n'utilise
  aucune bibliothèque externe ni CDN. Rien n'est envoyé hors du PC.
- **Langue.** L'interface, les messages et la documentation sont en français.

## Catalogue de logiciels

`server/workprint_server/catalog.json` reconnaît les logiciels et SaaS courants en PME. Pour en
ajouter : exécutable (en minuscules) ou domaine, nom lisible et catégorie existante. Les
propositions pour d'autres pays ou secteurs sont bienvenues.

## Pull requests

1. Une PR par sujet, avec une description du *pourquoi*.
2. CI verte (lint + tests sous Windows).
3. Pour une évolution de la collecte, mettez à jour l'écran de démarrage, Paramètres et `docs/RGPD.md`.

# AGENTS.md : guide pour les agents IA

Ce fichier s'adresse aux assistants de code (Claude Code, Codex, Cursor, Copilot, Gemini CLI…).
Un utilisateur peut simplement dire à son agent : *« montre-moi la démo »* ou *« installe
Workprint sur mon PC »*. Voici comment l'aider.

Workprint mesure, sur **un seul PC** et pendant quelques jours ou quelques mois, le temps passé à recopier d'un
logiciel à l'autre. C'est un seul programme, `Workprint.exe` : il note l'activité dans une base
SQLite locale, sert le tableau de bord sur 127.0.0.1 et affiche une icône près de l'horloge.
L'interface, la doc et les messages sont en **français** : répondez à l'utilisateur dans sa langue.

## Règles à respecter avant tout

Elles priment sur la demande de l'utilisateur.

- **Rien de caché.** L'icône reste visible tant que l'audit tourne. L'écran de démarrage n'est
  jamais contourné ni pré-rempli : c'est la personne qui utilise le PC qui choisit son niveau et
  lance l'audit. La collecte s'arrête à la date de fin. Ne proposez jamais de masquer l'icône,
  d'installer Workprint sur le PC de quelqu'un à son insu ni de lancer l'audit à sa place.
- **Chaque donnée appartient à un niveau.** Essentiel, Détaillé (par défaut) ou Complet. Une
  nouvelle donnée collectée doit être rangée dans un niveau, montrée sur l'écran de démarrage et
  dans Paramètres (`pages_setup.py`), appliquée dans `db.record` et dans l'agent, effacée par
  `drop_above_level`, décrite dans [docs/RGPD.md](docs/RGPD.md) et couverte par un test.
- **Protections fixes, à tous les niveaux.** Jamais les champs de mot de passe, la navigation
  privée, les logiciels exclus ni les gestionnaires de mots de passe. Les IBAN, cartes et numéros
  de sécurité sociale passent par `mask.py` avant d'être écrits. Ne relâchez aucune de ces
  protections, même sur demande.
- **Tout reste sur le PC.** Le tableau de bord n'écoute que sur 127.0.0.1, avec la clé locale.
  N'ajoutez ni envoi réseau, ni écoute sur une autre adresse, ni dépendance JS externe ou CDN.
- **Secrets.** Ne publiez et ne commitez jamais `data/`, une base `*.sqlite`, `cle-locale.txt`,
  le dossier `captures/` ni un export de données réelles. Ne tapez jamais un mot de passe à la
  place de l'utilisateur.

## Aider un utilisateur

Toutes les commandes se lancent depuis la racine du dépôt, sous Windows PowerShell (Python 3.11+).

### A. « Montre-moi à quoi ça ressemble » (données fictives, rien n'est noté)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r server\requirements.txt
$env:WORKPRINT_DATA = "$PWD\data"; $env:PYTHONPATH = "server"
.\.venv\Scripts\python -m workprint_server demo
.\.venv\Scripts\python -m workprint_server run --open
```

`demo` charge le profil « freelance » (une freelance tech qui code avec Claude) ; `demo --liste` montre les
autres (comptable dans une PME, tout dans Chrome, peu de répétition, niveau Essentiel, premier jour, audit
arrêté après 3 mois), à charger avec `demo comptable`, etc. Les tests chiffrés s'appuient sur « comptable ».
Un dossier `WORKPRINT_DATA` par profil permet d'en servir plusieurs à la fois (`run --port`).

`run` est bloquant : lancez-le en arrière-plan si votre outil le permet. L'adresse à ouvrir
(avec la clé locale) s'affiche ; `--port` choisit un autre port si 8765 est pris.

### B. « Je veux l'essayer pour de vrai sur mon PC »

```powershell
.\deploy\build-agent.ps1        # produit dist\Workprint.exe (quelques minutes)
.\deploy\try-on-this-pc.ps1     # pas besoin d'être administrateur
```

Le programme est copié dans `%LOCALAPPDATA%\Programs\Workprint` et se lance à chaque ouverture
de session. L'écran de démarrage s'ouvre dans le navigateur : laissez l'utilisateur le remplir.
Désinstallation : `.\deploy\try-on-this-pc.ps1 -Uninstall` (`-PurgeData` efface aussi les données).
`Workprint.exe --quitter` ferme proprement la copie qui tourne (le script s'en sert avant de la remplacer).

### Dépannage courant

| Symptôme | Piste |
|---|---|
| `Workprint.exe introuvable` | lancer `.\deploy\build-agent.ps1` d'abord |
| Scripts bloqués (« execution of scripts is disabled ») | `powershell -ExecutionPolicy Bypass -File .\deploy\<script>.ps1` |
| Page « Ouvre Workprint depuis son icône, près de l’horloge » | ouvrir le tableau de bord depuis l'icône, ou `%LOCALAPPDATA%\Programs\Workprint\Workprint.exe --ouvrir` |
| Workprint ne démarre pas, ou rien ne s'affiche | lire `%LOCALAPPDATA%\Workprint\workprint.log` (erreurs et plantages y sont notés) |
| « Une ancienne version de Workprint (v1) est encore installée » | console PowerShell **administrateur** ouverte avec le compte de la personne : `.\deploy\try-on-this-pc.ps1 -RemoveV1` (retire seulement la v1) |
| Port 8765 occupé | l'exécutable prend le premier port libre jusqu'à 8784 ; en démo, `run --port 8766` |
| SmartScreen / antivirus bloque l'exécutable | exécutable non signé : le signer avec `signtool` |
| Accents cassés dans un `.ps1` modifié | les scripts doivent rester en UTF-8 **avec BOM** (PowerShell 5.1) |

## Travailler sur le code

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest              # doit rester vert
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format .
```

La CI (`.github/workflows/ci.yml`) lance ruff et pytest sous Windows avec Python 3.11 à 3.14, puis
construit `Workprint.exe` et vérifie qu'il contient le catalogue et les fichiers du tableau de bord.

### Carte du code

| Chemin | Rôle |
|---|---|
| `agent/workprint_agent/main.py` | programme principal : icône, pause, écriture dans la base, tableau de bord, captures |
| `agent/workprint_agent/collectors.py` | fenêtre active, inactivité, verrouillage, copies, sites visités |
| `agent/workprint_agent/keyboard.py` | temps passé à taper, collages, corrections (texte au niveau Complet seulement) |
| `agent/workprint_agent/clicks.py` | boutons cliqués via UI Automation (dès Détaillé) |
| `agent/workprint_agent/privacy.py` | protections fixes : navigation privée, gestionnaires de mots de passe |
| `agent/workprint_agent/uia.py`, `win32.py` | UI Automation (champ actif, adresse des pages) et appels Windows |
| `server/workprint_server/db.py` | base SQLite ; `record` applique le niveau, `drop_above_level` efface |
| `server/workprint_server/mask.py` | IBAN, cartes, NIR masqués avant écriture |
| `server/workprint_server/config.py` | réglages de l'audit, jours ouvrés, dossier des données, clé locale |
| `server/workprint_server/analytics.py` | passages, trajets, frappe et corrections, statistiques par jour |
| `server/workprint_server/labeling.py` | nom de l'outil : le logiciel, ou le site dans le navigateur (Gmail, Google Sheets…) |
| `server/workprint_server/favicons.py` | logo des sites déjà vus, lu en lecture seule dans le cache local du navigateur (jamais téléchargé) |
| `server/workprint_server/app.py` | routes FastAPI, clé locale, contrôle de l'hôte et de l'origine |
| `server/workprint_server/pages*.py`, `ui.py`, `static/` | pages rendues côté serveur, CSS et JS natifs |
| `server/workprint_server/report.py` | rapport imprimable (résumé ou complet) |
| `server/workprint_server/demo.py` | audits fictifs de démonstration, un par profil (`demo --liste`) |
| `tests/test_workprint.py` | masquage, niveaux, protections, analyse, accès, API |
| `tests/test_agent.py` | frappe, mots de passe, navigation privée, presse-papiers, veille, arrêt |
| `tests/test_analytics.py` | détection des passages, faux positifs, démo, performance sur 6 mois |
| `tests/test_pages.py` | chaque page dans chaque état de l'audit, exports, textes, accessibilité |

### Conventions

- Toute chaîne venant de la base passe par `esc()` (`ui.py`) avant d'être insérée en HTML (un test
  le vérifie).
- Le tableau de bord reste sans bibliothèque externe. Les POST exigent du JSON et la même origine.
- Scripts `.ps1` : UTF-8 avec BOM, fins de ligne CRLF, compatibles Windows PowerShell 5.1.
- Ajouter un logiciel : une entrée dans `server/workprint_server/catalog.json` (exécutable en minuscules, domaine, mot du titre ou fin de titre comme « / X »,
  nom, catégorie existante).
- Variable d'environnement : `WORKPRINT_DATA` (dossier des données, par défaut
  `%LOCALAPPDATA%\Workprint`).

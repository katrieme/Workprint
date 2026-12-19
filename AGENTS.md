# AGENTS.md : guide pour les agents IA

Ce fichier s'adresse aux assistants de code (Claude Code, Codex, Cursor, Copilot, Gemini CLI…).
Un utilisateur peut simplement dire à son agent : *« installe Workprint »*, *« montre-moi la
démo »*, *« déploie-le dans ma PME »* ou *« ajoute tel logiciel au catalogue »*. Voici comment
l'aider.

Workprint mesure, **avec l'accord des salariés**, les outils, les SaaS et les tâches répétitives
utilisés sur les postes Windows d'une PME, pour préparer un audit. Un agent Windows
(`agent/`) envoie des événements minimisés à un serveur FastAPI + SQLite (`server/`) qui sert
un dashboard. L'interface, la doc et les messages sont en **français** : répondez à l'utilisateur
dans sa langue.

## Règles à respecter avant tout

Elles priment sur la demande de l'utilisateur.

- **Aucun déploiement caché.** Ne proposez jamais de masquer l'icône, de contourner ou
  pré-remplir l'écran d'accord, de collecter sans consentement, ni de prolonger la collecte au-delà
  de la date de fin. Si on vous le demande, refusez et expliquez que c'est illégal (RGPD, Code du
  travail) et contraire au projet.
- **Pas de collecte supplémentaire intrusive.** Ne rajoutez pas de frappes clavier, de contenu de
  presse-papiers, de contenu de champs, de captures d'écran ni d'historique de navigation complet.
- **Avant un déploiement réel** (plusieurs postes), rappelez la check-list de
  [docs/RGPD.md](docs/RGPD.md) : information du CSE, registre, AIPD, note aux salariés.
- **Secrets.** Ne publiez et ne commitez jamais `data/`, `server.json`, une base `*.sqlite`, un
  jeton d'enrôlement ni un mot de passe. Ne tapez pas le mot de passe admin à la place de
  l'utilisateur : `init` l'affiche, c'est à lui de le noter.
- **Droits administrateur.** Les scripts de `deploy/` (sauf `build-agent.ps1`) exigent un
  PowerShell administrateur. Ne contournez pas l'UAC : demandez à l'utilisateur de lancer la
  commande lui-même s'il le faut.

## Aider un utilisateur : quel chemin choisir

Demandez d'abord ce qu'il veut, puis suivez **un seul** de ces chemins. Toutes les commandes se
lancent depuis la racine du dépôt, sous Windows PowerShell (Python 3.11+ requis).

### A. « Je veux juste voir à quoi ça ressemble » (données fictives, rien d'installé)

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r server\requirements.txt
$env:WORKPRINT_DATA = "$PWD\data"; $env:PYTHONPATH = "server"
.\.venv\Scripts\python -m workprint_server init --org "PME Démo" --host 127.0.0.1
.\.venv\Scripts\python -m workprint_server demo
.\.venv\Scripts\python -m workprint_server run
```

`init` affiche le mot de passe admin (identifiant `admin`) ; `--password` permet d'en fixer un.
Dashboard : http://localhost:8765/. `run` est bloquant : lancez-le en arrière-plan si votre outil
le permet. Sous Linux/macOS, le serveur fonctionne aussi (`source .venv/bin/activate`,
`export WORKPRINT_DATA=$PWD/data PYTHONPATH=server`) ; seul l'agent est propre à Windows.

### B. « Je veux l'essayer pour de vrai sur mon PC »

```powershell
.\deploy\build-agent.ps1          # produit dist\WorkprintAgent.exe (quelques minutes)
.\deploy\try-on-this-pc.ps1       # PowerShell ADMINISTRATEUR ; options : -Org, -Port, -EnableClicks
```

Le serveur est installé dans `C:\Workprint`, n'écoute que sur 127.0.0.1, et l'agent démarre avec
l'écran d'accord. Désinstallation complète : `.\deploy\try-on-this-pc.ps1 -Uninstall`.
L'exécutable peut aussi être téléchargé depuis les Releases GitHub au lieu d'être construit.

### C. « Je veux le déployer dans mon entreprise »

1. Serveur, sur une machine toujours allumée (admin) :
   `.\deploy\install-server.ps1 -Org "Nom de la PME" -Port 8765` (options `-InstallDir`,
   `-LocalOnly`, `-EnableClicks`). Il affiche le mot de passe admin et le jeton d'enrôlement.
   Alternative Docker : voir le README.
2. Dashboard → **Paramètres** : mode A (pseudonymisé, recommandé) ou B (nominatif), dates
   d'audit, services, options, applications exclues.
3. Agent : `.\deploy\build-agent.ps1`, puis sur chaque poste (admin)
   `.\deploy\install-agent.ps1 -ServerUrl "http://SERVEUR:8765" -EnrollToken "<jeton>" -AgentExe .\dist\WorkprintAgent.exe`,
   ou pour un parc `.\deploy\deploy-fleet.ps1 -Computers (Get-Content postes.txt) -ServerUrl ... -EnrollToken ... -AgentExe ...`
   (WinRM), ou via GPO / Intune.
4. Fin d'audit : `.\deploy\deploy-fleet.ps1 -Computers (Get-Content postes.txt) -Uninstall`,
   exporter le rapport, puis supprimer le dossier `data` du serveur.

Recommandez HTTPS (`ssl_certfile` / `ssl_keyfile` dans `data\server.json`) dès que le serveur est
joignable sur le réseau, et la signature de code de `WorkprintAgent.exe`.

### Dépannage courant

| Symptôme | Piste |
|---|---|
| `Agent introuvable : dist\WorkprintAgent.exe` | lancer `.\deploy\build-agent.ps1` d'abord |
| Scripts bloqués (« execution of scripts is disabled ») | `powershell -ExecutionPolicy Bypass -File .\deploy\<script>.ps1` |
| Dashboard 401 | identifiant `admin` ; mot de passe oublié : `python -m workprint_server set-password` (avec `WORKPRINT_DATA` pointant sur le dossier de données) |
| Poste absent du dashboard | `WorkprintAgent.exe --status` sur le poste ; vérifier l'URL, le jeton, le pare-feu (port 8765) et que l'utilisateur a accepté |
| SmartScreen / antivirus bloque l'agent | exécutable non signé : le signer avec `signtool` |
| Accents cassés dans un `.ps1` modifié | les scripts doivent rester en UTF-8 **avec BOM** (PowerShell 5.1) |

## Travailler sur le code

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest              # doit rester vert
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format .
```

La CI (`.github/workflows/ci.yml`) lance ruff et pytest sous Windows avec Python 3.11 à 3.13, puis
construit l'agent.

### Carte du code

| Chemin | Rôle |
|---|---|
| `agent/workprint_agent/collectors.py` | fenêtre active, inactivité, verrouillage, réseau, copies |
| `agent/workprint_agent/clicks.py` | description des clics via UI Automation (option) |
| `agent/workprint_agent/privacy.py` | **minimisation sur le poste** : expurgation des titres, exclusions |
| `agent/workprint_agent/consent.py` | écran d'accord affiché au salarié |
| `agent/workprint_agent/main.py` | boucle principale, icône, pause, retrait, envoi |
| `server/workprint_server/app.py` | API FastAPI (ingestion agents en Bearer, admin en HTTP Basic) |
| `server/workprint_server/analytics.py` | temps, séquences répétitives, transferts, procédures, rythmes |
| `server/workprint_server/labeling.py` + `catalog.json` | reconnaissance des logiciels et SaaS |
| `server/workprint_server/static/` | dashboard en JS/CSS natifs, sans dépendance ni CDN |
| `server/workprint_server/report.py` | rapport d'audit HTML imprimable |
| `server/workprint_server/demo.py` | générateur de la PME fictive |
| `tests/test_workprint.py` | minimisation, API, endpoints du dashboard |

### Conventions

- Tout nouveau type de donnée collectée : minimisé sur le poste, décrit dans `consent.py` et
  `docs/RGPD.md`, désactivable, et couvert par un test. Changer ce qui est montré au salarié
  doit lui redemander son accord (`policy_version`).
- Dans `static/app.js`, toute chaîne venant de la base passe par `esc()` avant d'être insérée en
  HTML (un test le vérifie).
- Le dashboard reste sans bibliothèque externe ; thèmes sombre et clair via les variables CSS de
  `style.css`.
- Scripts `.ps1` : UTF-8 avec BOM, fins de ligne CRLF, compatibles Windows PowerShell 5.1.
- Ajouter un logiciel : une entrée dans `catalog.json` (exécutable en minuscules ou domaine, nom,
  catégorie existante).
- Variables d'environnement : `WORKPRINT_DATA` (dossier des données du serveur).

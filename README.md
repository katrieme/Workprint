<p align="center">
  <img src="docs/logo.svg" width="72" height="72" alt="">
</p>

<h1 align="center">Workprint</h1>

<p align="center">
  <strong>Cartographier les usages réels d'une PME avant un audit : outils, SaaS, tâches répétitives.</strong><br>
  Avec l'accord des salariés, sans frappes clavier ni captures d'écran.
</p>

<p align="center">
  <a href="https://github.com/katrieme/Workprint/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/katrieme/Workprint/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-6a4ce2"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab">
  <img alt="Agent Windows 10/11" src="https://img.shields.io/badge/agent-Windows%2010%2F11-0078d4">
  <img alt="RGPD" src="https://img.shields.io/badge/RGPD-consentement%20%2B%20minimisation-2e7d32">
</p>

![Vue d'ensemble du dashboard](docs/screenshots/overview-dark.png)

> **English summary.** Workprint is a consent-based, privacy-first workplace analytics tool for
> small businesses. A lightweight Windows agent measures which tools, SaaS and repetitive task
> sequences (app switches, copy-paste between apps, identical click procedures) people actually use;
> a self-hosted server labels and analyses the data so that a digital-transformation audit starts
> from facts instead of interviews. No keystrokes, no clipboard content, no screenshots. Pseudonymised
> (A) or named (B) mode, explicit opt-in per employee, withdrawal erases data. The UI and docs are in
> French.

---

Un agent léger installé sur les postes Windows mesure, avec l'accord des salariés, quels outils sont
utilisés, combien de temps, quels services en ligne, et surtout **quelles tâches répétitives**
(enchaînements d'outils, copier-coller entre logiciels, suites de clics identiques). Un serveur central
étiquette et analyse ces données pour produire une **base factuelle avant l'audit**, au lieu de
déclaratif et d'entretiens à l'aveugle.

```
 Postes Windows                          Serveur de la PME (Windows, Linux ou Docker)
┌──────────────────────┐   HTTPS/HTTP   ┌───────────────────────────────────────────┐
│ WorkprintAgent.exe   │  jeton d'enrôl.│ API d'ingestion → SQLite                   │
│ • fenêtre active     │ ─────────────▶ │ Étiquetage (catalogue + manuel)            │
│ • inactivité/verrou. │  lots / 60 s   │ Analyses : temps, SaaS, séquences,         │
│ • connexions réseau  │  file locale   │   copier-coller, procédures de clics       │
│ • copies (compteur)  │  si hors ligne │ Dashboard web + rapport imprimable + CSV   │
│ • clics (option)     │                └───────────────────────────────────────────┘
│ minimisation locale  │
└──────────────────────┘
```

## Ce que ça produit

- **Vue d'ensemble** : temps actif par poste et par jour, répartition par catégorie, nombre de changements d'outil par heure, part du temps passé dans des tâches répétitives.
- **Tâches répétitives** : séquences d'outils qui reviennent, classées par un score d'automatisation qui combine temps cumulé, régularité, copier-coller et nombre de postes. Exemple : `Outlook → Acrobat Reader → Sage`, 9 fois par jour, avec copie.
- **Flux de copier-coller** : de quel outil vers quel outil on recopie, ce qui indique les ressaisies manuelles.
- **Procédures de clics** (option) : `Divalto : Bouton « Nouvelle commande » → Champ → Bouton « Ajouter ligne » → Bouton « Valider »`, répété 29 fois par jour.
- **Outils** : temps par logiciel. Les SaaS ouverts dans le navigateur sont reconnus à partir du titre de l'onglet (« Pennylane (web) »).
- **SaaS et serveurs** : services en ligne et serveurs internes réellement contactés, par application, « shadow IT » compris.
- **Rythmes** : carte de chaleur jour × heure et profil horaire.
- **Postes / services** : pseudonymisé (A) ou nominatif (B), au choix dans les paramètres.
- **Étiquetage** : on nomme et classe les logiciels métier, serveurs et sites inconnus ; toutes les analyses sont recalculées.
- **Rapport d'audit** HTML imprimable en PDF, et **export CSV** (Excel) de tout, y compris le journal brut.

<table>
  <tr>
    <td><img src="docs/screenshots/repetitive-dark.png" alt="Tâches répétitives et flux de copier-coller"></td>
    <td><img src="docs/screenshots/rhythms-dark.png" alt="Rythmes : carte de chaleur jour × heure"></td>
  </tr>
  <tr>
    <td><img src="docs/screenshots/settings-dark.png" alt="Paramètres : politique de collecte, mode A ou B"></td>
    <td><img src="docs/screenshots/overview-light.png" alt="Vue d'ensemble en thème clair"></td>
  </tr>
</table>

## Vie privée, by design

L'agent n'installe **aucun hook clavier ou souris**. Il ne collecte **jamais** les frappes, le contenu
du presse-papiers, des champs, des fichiers ou des e-mails, ni de captures d'écran. Les titres sont
expurgés sur le poste, avant tout envoi : e-mails, numéros, montants, chemins. Les fenêtres privées
et les gestionnaires de mots de passe sont ignorés.

Chaque salarié voit un écran d'information, accepte ou refuse, peut mettre en pause et retirer son
accord : le retrait efface ses données du serveur. La collecte s'arrête seule à la date de fin
d'audit. **Lire [docs/RGPD.md](docs/RGPD.md) avant tout déploiement** : CSE, registre, AIPD et
modèle de note d'information.

## Usage responsable

Workprint est conçu pour des **audits ponctuels, annoncés et consentis**, dont la finalité est
d'améliorer les outils et de supprimer les tâches pénibles. Il n'est **pas** un outil de
surveillance ou d'évaluation individuelle :

- pas de mode caché : l'agent affiche toujours son icône et demande l'accord de chaque personne ;
- pas d'usage disciplinaire ni de mesure de productivité individuelle ;
- durée limitée, données supprimées une fois l'audit livré.

Détourner l'outil de cet usage serait contraire au RGPD et au Code du travail, et à l'esprit du projet.

## Avec un agent IA

Le plus simple : clonez le dépôt et demandez à votre assistant de code (Claude Code, Codex,
Cursor, Copilot…) *« montre-moi la démo de Workprint »*, *« installe-le sur mon PC »* ou
*« aide-moi à le déployer dans ma PME »*. Le fichier [AGENTS.md](AGENTS.md) lui donne les
commandes, le dépannage et les règles à respecter (consentement, secrets, droits administrateur).

```powershell
git clone https://github.com/katrieme/Workprint.git
cd Workprint
```

## Installation

### 1. Serveur

Sur une machine Windows allumée en permanence, en administrateur, avec Python 3.11+ :

```powershell
.\deploy\install-server.ps1 -Org "Nom de la PME" -Port 8765
```

Le script affiche le **mot de passe admin** et le **jeton d'enrôlement** : notez-les. Le dashboard
est ensuite accessible sur `http://NOM-DU-SERVEUR:8765/`.

<details><summary>Autres options (Linux/Docker, manuel)</summary>

```bash
docker build -t workprint server/
docker run --rm -v workprint-data:/data workprint python -m workprint_server init --org "Ma PME"
docker run -d --name workprint -p 8765:8765 -v workprint-data:/data --restart unless-stopped workprint
```

Manuellement : `pip install -r server/requirements.txt`, puis depuis `server/` :
`python -m workprint_server init`, puis `python -m workprint_server run`. La variable
`WORKPRINT_DATA` choisit le dossier des données. Pour HTTPS, renseignez `ssl_certfile` et
`ssl_keyfile` dans `data/server.json`.
</details>

### 2. Politique de collecte

Dans le dashboard, onglet **Paramètres** : choisissez le mode **A (pseudonymisé)** ou **B
(nominatif)**, les dates d'audit, les services proposés aux salariés, les options (réseau, copies,
clics) et les applications à exclure.

### 3. Agent

Construire l'exécutable (une fois), ou le télécharger depuis les
[Releases](https://github.com/katrieme/Workprint/releases) :

```powershell
.\deploy\build-agent.ps1
```

Installer sur un poste, en administrateur. La commande exacte, avec le jeton, est affichée dans
Paramètres → Déployer l'agent :

```powershell
.\deploy\install-agent.ps1 -ServerUrl "http://srv-audit:8765" -EnrollToken "<jeton>" -AgentExe .\dist\WorkprintAgent.exe
```

Sur tout le parc (WinRM) :

```powershell
.\deploy\deploy-fleet.ps1 -Computers (Get-Content postes.txt) -ServerUrl "http://srv-audit:8765" -EnrollToken "<jeton>" -AgentExe .\dist\WorkprintAgent.exe
```

Vous pouvez aussi passer par une GPO (script de démarrage) ou Intune (Win32 app) qui appelle
`install-agent.ps1`. L'agent se lance à chaque ouverture de session, avec les droits de
l'utilisateur. Si un poste est hors ligne, les événements attendent dans une file locale.

### 4. Fin d'audit

```powershell
.\deploy\deploy-fleet.ps1 -Computers (Get-Content postes.txt) -Uninstall
```

Exportez le rapport et les CSV, puis supprimez le dossier `data` du serveur une fois l'audit livré.

## Essayer

**Sur des données fictives**, sans rien installer sur le poste :

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r server\requirements.txt
$env:WORKPRINT_DATA = "$PWD\data"; $env:PYTHONPATH = "server"
.\.venv\Scripts\python -m workprint_server init --org "PME Démo"
.\.venv\Scripts\python -m workprint_server demo
.\.venv\Scripts\python -m workprint_server run
```

La commande `demo` charge une PME fictive de 12 postes sur 10 jours (compta, commerciaux,
logistique…). Ouvrez http://localhost:8765/ avec l'identifiant `admin` et le mot de passe affiché
par `init`. Pour effacer ces postes : onglet Postes → Effacer.

**Sur son propre poste**, serveur et agent ensemble (PowerShell administrateur) :

```powershell
.\deploy\try-on-this-pc.ps1
```

## Développement

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format --check .
```

La CI GitHub Actions exécute le lint et les tests sous Windows (Python 3.11 à 3.13), construit
`WorkprintAgent.exe` et l'attache aux releases pour les tags `v*`. Les captures du README se
régénèrent avec `docs/screenshots/capture.py`. Voir [CONTRIBUTING.md](CONTRIBUTING.md).

## Structure

| Dossier | Contenu |
|---|---|
| `agent/workprint_agent/` | Agent Windows : `collectors.py` (fenêtres, inactivité, réseau, copies), `clicks.py` (UI Automation), `privacy.py` (minimisation), `consent.py` (écran d'accord), `main.py` (icône, envoi, pause, retrait) |
| `server/workprint_server/` | `app.py` (API), `db.py` (SQLite), `labeling.py` + `catalog.json` (≈150 logiciels et SaaS courants en PME française), `analytics.py` (séquences, transferts, procédures), `report.py`, `static/` (dashboard sans dépendance externe) |
| `deploy/` | Build PyInstaller, installation et désinstallation agent / serveur, déploiement parc, essai local |
| `docs/` | `RGPD.md` (cadre légal, check-list, note d'information), captures |
| `tests/` | Tests de la minimisation, de l'API et du dashboard |

## Limites connues

- L'agent fonctionne seulement sous Windows (10/11). Les postes macOS et Linux ne sont pas couverts.
- Les domaines sont lus dans le cache DNS de Windows. Derrière un proxy, ou avec le DNS-over-HTTPS du navigateur, on voit le proxy et non le site : la reconnaissance par titre d'onglet prend alors le relais.
- Les clics dans les applications lancées en administrateur, ou dans certains logiciels anciens sans support UI Automation, sont décrits comme « Personnalisé » ou ignorés.
- Les sessions Bureau à distance (RDS/TSE) fonctionnent : un agent tourne par session. Il faut toutefois installer l'agent sur le serveur RDS.
- Signez l'exécutable (certificat de signature de code) : sinon SmartScreen et certains antivirus le bloquent.

## Licence

[MIT](LICENSE). Les signalements de sécurité suivent [SECURITY.md](SECURITY.md).

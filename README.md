<p align="center">
  <img src="docs/logo.svg" width="88" height="76" alt="">
</p>

<h1 align="center">Workprint</h1>

<p align="center">
  <strong>Combien de temps perds-tu chaque jour ? Workprint mesure le temps passé à recopier d'un outil à l'autre, sur ton PC, pendant quelques jours ou quelques mois.</strong><br>
  Tout reste sur l'ordinateur. Tu choisis ce qui est noté.
</p>

<p align="center">
  <a href="https://github.com/katrieme/Workprint/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/katrieme/Workprint/actions/workflows/ci.yml/badge.svg"></a>
  <a href="LICENSE"><img alt="Licence MIT" src="https://img.shields.io/badge/licence-MIT-0a68dc"></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/python-3.11%2B-3776ab">
  <img alt="Windows 10/11" src="https://img.shields.io/badge/Windows-10%2F11-0078d4">
</p>

> **English summary.** Workprint measures, on one Windows PC and for a few days or months, how much time a
> person spends re-keying data from one app into another (copy, paste, read here and type there).
> It runs as a single program with a tray icon and a local dashboard on 127.0.0.1. Nothing leaves
> the computer. The person picks a collection level (Essential, Detailed, Complete) before starting;
> passwords, private browsing and excluded apps are never recorded, and IBAN or card numbers are
> stored masked. The UI and docs are in French.

---

Workprint repère les **trajets** qui reviennent : « copie dans VS Code, colle dans Claude, tape le prompt,
recopie la réponse », 109 fois en 4 jours ; ou « Outlook → Excel → portail fournisseurs » dans une PME. Il compte le temps passé, ce qui est retapé à la
main (lu dans un logiciel puis tapé aussitôt dans un autre) et corrigé juste après un collage, et le traduit en heures et en euros par an. De quoi savoir
quoi automatiser en premier.

<p align="center">
  <img src="docs/screenshots/aujourdhui.png" width="860" alt="Page Aujourd'hui : 55 min recopiées à la main, la courbe de la journée et le détail heure par heure">
</p>
<p align="center"><sub>Captures prises sur la démo : un audit inventé, aucune donnée réelle.</sub></p>

## Comment ça marche

Un seul programme, `Workprint.exe`, sur un seul PC :

- il note l'activité dans une base locale (`%LOCALAPPDATA%\Workprint`) ;
- il affiche une icône près de l'horloge, toujours visible pendant l'audit (pause, reprise,
  ouverture du tableau de bord) ;
- il sert le tableau de bord dans le navigateur (`127.0.0.1`
  seulement), protégé par une clé locale tirée au hasard. Rien n'est joignable depuis le réseau, rien n'est envoyé sur internet.

Au premier lancement, l'écran **Démarrage** s'ouvre : on choisit le niveau, la durée (5 jours,
10 jours, 1 mois, 6 mois) et on lance l'audit. Rien n'est noté avant le premier jour de l'audit, ni
pendant une pause, ni après la fin.

<p align="center">
  <img src="docs/screenshots/demarrage.png" width="860" alt="Écran Démarrage : choix du niveau de collecte et de la durée de l'audit">
</p>

## Ce qui est noté

| | Essentiel | Détaillé (par défaut) | Complet |
|---|:-:|:-:|:-:|
| Logiciels utilisés et temps passé | ✓ | ✓ | ✓ |
| Passages d'un logiciel à l'autre | ✓ | ✓ | ✓ |
| Nombre de copier-coller | ✓ | ✓ | ✓ |
| Temps passé à taper (sans le texte) | ✓ | ✓ | ✓ |
| Corrections juste après un collage | ✓ | ✓ | ✓ |
| Titre des fenêtres et fichiers ouverts (d'où le nom des outils web : Gmail, Google Sheets…) | | ✓ | ✓ |
| Sites visités | | ✓ | ✓ |
| Boutons cliqués | | ✓ | ✓ |
| Texte copié et texte tapé | | | ✓ |
| Adresse des pages (sans paramètres) | | | ✓ |
| Capture d'écran quand une répétition est repérée | | | ✓ |

Le niveau se change à tout moment dans **Paramètres**. En baissant le niveau, on peut effacer ce
qui avait été noté en plus.

**À tous les niveaux, jamais** : les champs de mot de passe, la navigation privée, les logiciels
exclus, les gestionnaires de mots de passe. Les IBAN, numéros de carte et de sécurité sociale sont
enregistrés masqués (`[IBAN]`, `[CARTE]`, `[N° SÉCU]`), jamais en clair. Le NAS canadien n'est masqué
(`[NAS]`) que s'il suit son libellé, s'il est dans une colonne « NAS » ou « SIN », ou s'il est écrit avec
des tirets ; sinon, il reste lisible. Voir [docs/RGPD.md](docs/RGPD.md).

## Le tableau de bord

- **Aujourd'hui** : le temps recopié depuis ce matin, heure par heure, minute par minute.
- **Jour par jour** : chaque jour de l'audit, le jour le plus lourd, ce que ça coûte par an.
- **Vue d'ensemble** : les trajets qui coûtent le plus de temps, les outils en cause, ce qui revient
  à date fixe.
- **Données** : rapport résumé ou complet (à imprimer en PDF), données brutes en CSV ou JSON.
- **Paramètres** : pause, durée, niveau, logiciels et sites exclus, coût horaire, effacement.

<p align="center">
  <img src="docs/screenshots/jour-par-jour.png" width="420" alt="Jour par jour : une carte par jour, ce que ça coûte par an, le jour le plus lourd">
  <img src="docs/screenshots/vue-ensemble.png" width="420" alt="Vue d'ensemble : les trajets qui coûtent le plus de temps, avec un passage type">
</p>

## Essayer

**Sur des données fictives** (l'audit inventé d'une freelance tech qui code avec Claude, 10 jours arrêtés au
4e ; rien n'est noté sur le PC ; `demo --liste` donne d'autres profils : comptable dans une PME, tout dans
Chrome, niveau Essentiel, premier jour, audit de 3 mois…) :

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r server\requirements.txt
$env:WORKPRINT_DATA = "$PWD\data"; $env:PYTHONPATH = "server"
.\.venv\Scripts\python -m workprint_server demo
.\.venv\Scripts\python -m workprint_server run --open
```

**Pour de vrai sur son PC** (pas besoin d'être administrateur) :

```powershell
.\deploy\build-agent.ps1        # produit dist\Workprint.exe (quelques minutes)
.\deploy\try-on-this-pc.ps1     # l'installe pour toi et le lance
```

Pour tout retirer : `.\deploy\try-on-this-pc.ps1 -Uninstall -PurgeData`.

## Avec un agent IA

Clone le dépôt et demande à ton assistant de code *« montre-moi la démo de Workprint »* ou
*« installe-le sur mon PC »*. Le fichier [AGENTS.md](AGENTS.md) lui donne les commandes et les
règles à respecter.

## Développement

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements-dev.txt
.\.venv\Scripts\python -m pytest
.\.venv\Scripts\python -m ruff check .
.\.venv\Scripts\python -m ruff format --check .
```

La CI exécute le lint et les tests sous Windows (Python 3.11 à 3.14), construit `Workprint.exe`, vérifie
qu'il contient bien le tableau de bord et l'attache aux releases pour les tags `v*`. Voir [CONTRIBUTING.md](CONTRIBUTING.md).

| Dossier | Contenu |
|---|---|
| `agent/workprint_agent/` | collecte : `collectors.py` (fenêtres, copies, réseau), `keyboard.py` (frappe et collages), `clicks.py` (boutons), `privacy.py` (protections fixes), `uia.py` et `win32.py` (accès à Windows), `main.py` (icône, base, tableau de bord) |
| `server/workprint_server/` | `db.py` (base SQLite, niveaux), `mask.py` (IBAN, cartes, n° de sécu), `analytics.py` (passages et trajets), `labeling.py` (nom de l'outil, même dans le navigateur), `favicons.py` (logo des sites, lu dans le cache local du navigateur), `pages*.py` + `static/` (tableau de bord sans dépendance externe), `report.py`, `demo.py` (profils fictifs) |
| `deploy/` | construction de l'exécutable, installation sur le PC |
| `docs/` | `RGPD.md`, logo, captures du README (prises sur la démo) |
| `tests/` | masquage, niveaux, protections, analyse, pages, accès au tableau de bord |

## Limites connues

- Windows 10 et 11 seulement.
- Les captures d'écran du niveau Complet ne peuvent pas masquer un IBAN affiché à l'écran.
- Le recopiage sans copier-coller (lire dans un logiciel, taper aussitôt dans un autre) est repéré
  par le rythme des gestes, pas par le contenu : une frappe courte juste après un changement de
  logiciel peut être comptée à tort, et un recopiage très lent peut être manqué.
- Les collages sont comptés via Ctrl+V, Maj+Inser et le menu « Coller » ; un glisser-déposer ne
  l'est pas.
- Les chiffres des jours passés peuvent bouger un peu au fil de l'audit : les trajets sont
  recherchés sur tout l'audit, et un trajet repéré plus tard compte aussi pour les jours d'avant.
- La navigation privée est reconnue par le titre ou le nom accessible de la fenêtre (Edge, Chrome,
  Brave, Firefox, en français et en anglais) ; un navigateur qui ne l'indique nulle part (Tor
  Browser, Firefox réglé en navigation privée permanente) ne serait pas reconnu.
- Les logiciels lancés en administrateur, ou très anciens, décrivent mal leurs boutons.
- Le logo d'un site est lu dans le cache du navigateur (Chrome, Edge, Brave, Vivaldi, Firefox), jamais
  téléchargé : un site absent de ce cache, par exemple après un nettoyage, garde une icône en lettre.
- Signe l'exécutable (certificat de signature de code) : sinon SmartScreen et certains antivirus
  le bloquent.

## Licence

[MIT](LICENSE). Les signalements de sécurité suivent [SECURITY.md](SECURITY.md).

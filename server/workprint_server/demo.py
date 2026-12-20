"""Données de démonstration : des audits inventés, un par profil (voir `PROFILS`).

Le profil par défaut, « freelance », est un audit de 10 jours en cours, au 4e jour (jeudi 4 juin 2026,
15 h) : une freelance tech, seule, qui code avec Claude et gère ses clients et son admin. « comptable »
raconte la même semaine dans une PME (Outlook, Excel, Divalto) et sert de référence aux tests. Les autres
servent à vérifier les pages dans d'autres situations : tout dans le navigateur, presque rien de répété,
niveau Essentiel, premier jour, audit arrêté après 3 mois.

Les gestes sont simulés un par un (fenêtres, copies, collages, frappes) puis passent par le même
calcul que les vraies données. Les chiffres sont inventés ; les noms de fichiers, de sites et de
personnes aussi.
"""

from __future__ import annotations

import random
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

from .db import Database
from .labeling import load_catalog

NOW = datetime(2026, 6, 4, 15, 0)
START = date(2026, 6, 1)

# activité -> (exécutable, titre de fenêtre)
APPS = {
    "Outlook": ("outlook.exe", "Boîte de réception - Outlook"),
    "Excel": ("excel.exe", "Suivi_juin.xlsx - Excel"),
    "Portail": ("chrome.exe", "Portail fournisseurs - Commandes - Google Chrome"),
    "Qonto": ("chrome.exe", "Qonto - Transactions - Google Chrome"),
    "HubSpot": ("chrome.exe", "HubSpot - Contacts - Google Chrome"),
    "Divalto": ("divalto.exe", "Divalto - Saisie des écritures"),
    "Acrobat Reader": ("acrord32.exe", "Facture_juin.pdf - Adobe Acrobat Reader"),
    "Sage": ("sage.exe", "Sage - Comptabilité"),
    "Word": ("winword.exe", "Courrier.docx - Word"),
    "Teams": ("ms-teams.exe", "Conversation - Microsoft Teams"),
}
APP_NAMES = {
    "outlook.exe": "Microsoft Outlook",
    "excel.exe": "Microsoft Excel",
    "chrome.exe": "Google Chrome",
    "divalto.exe": "Divalto",
    "acrord32.exe": "Adobe Acrobat Reader",
    "sage.exe": "Sage",
    "winword.exe": "Microsoft Word",
    "ms-teams.exe": "Microsoft Teams",
}

# passage type : (geste, activité, secondes) ; "k" = frappe (avec sa probabilité), "r" = lecture seule.
# Chaque passage simulé est reconnu comme un passage du trajet (voir `simulated`).
TRAJETS = {
    "T1": [
        ("c", "Outlook", 14),
        ("p", "Excel", 12),
        ("c", "Outlook", 17),
        ("p", "Excel", 22),
        ("p", "Portail", 10),
        ("k", "Portail", 22, 0.31),
    ],
    "T2": [("c", "Qonto", 30), ("p", "Divalto", 25), ("r", "Divalto", 40)],
    "T3": [("r", "Acrobat Reader", 8), ("k", "Divalto", 14, 1.0), ("r", "Divalto", 6)],
    "T4": [("c", "Acrobat Reader", 30), ("p", "Sage", 12), ("k", "Sage", 30, 0.4)],
    "T5": [("c", "Outlook", 30), ("p", "HubSpot", 40)],
    "T6": [("c", "Excel", 40), ("p", "Excel", 50)],
    "T7": [("c", "Portail", 50), ("p", "Outlook", 70)],
    "T8": [("c", "Divalto", 90), ("p", "Excel", 110)],
    "T9": [("c", "Outlook", 80), ("p", "Word", 100)],
    "T10": [("c", "Teams", 30), ("p", "Excel", 30)],
}
# passages par jour (lundi → jeudi ; les jours suivants reprennent la même semaine)
COUNTS = {
    "T1": [33, 32, 28, 29],
    "T2": [16, 18, 12, 12],
    "T3": [14, 34, 22, 30],
    "T4": [2, 5, 3, 4],
    "T5": [4, 8, 6, 6],
    "T6": [2, 6, 4, 4],
    "T7": [1, 2, 1, 1],
    "T8": [0, 1, 1, 1],
    "T9": [0, 1, 1, 1],
    "T10": [0, 1, 1, 1],
}
# (heure de début, trajet, part des passages du jour)
SCHEDULE = [
    ("08:06", "T1", 0.31),
    ("09:05", "T2", 1.0),
    ("09:58", "T10", 1.0),
    ("10:02", "T1", 0.17),
    ("10:40", "T3", 1.0),
    ("11:20", "T1", 0.2),
    ("11:40", "T9", 1.0),
    ("11:50", "T5", 1.0),
    ("13:32", "T1", 0.24),
    ("14:10", "T6", 1.0),
    ("14:25", "T7", 1.0),
    ("14:40", "T8", 1.0),
    ("15:05", "T1", 1.0),
    ("16:42", "T4", 1.0),
]
# Ce que montrent les pages au jeudi 15 h (vérifié par tests/test_analytics.py) : chaque passage simulé
# est reconnu une fois. Outlook → Excel → Portail : 120 passages de 2 min 32 (40 avec une saisie),
# Qonto → Divalto 58 de 1 min 27, Acrobat Reader → Divalto 100 de 29 s (tous tapés), Outlook → HubSpot
# 24 de 1 min 18, Excel → Excel 16, Acrobat Reader → Sage 10, Portail → Outlook 5, et 3 chacun pour
# Divalto → Excel, Outlook → Word et Teams → Excel. Recopié : 2 h 14, 2 h 40, 2 h 08, puis 2 h 05 le
# jeudi à 15 h, soit 2 h 20 par jour complet en moyenne (9,1 h en tout).
SCALE = {"T1": 1.95, "T2": 2.0, "T3": 1.0}
FILLER = ["Outlook", "Outlook", "Excel", "Teams", "Divalto"]


@dataclass(frozen=True)
class Work:
    """Une façon de travailler : logiciels et sites, passages types et journée type."""

    apps: dict  # activité -> (exécutable, titre de fenêtre[, adresse])
    app_names: dict
    trajets: dict
    counts: dict  # passages par jour ; les jours suivants reprennent la même série
    schedule: list
    filler: list  # ce qui remplit le temps entre deux passages
    scale: dict = field(default_factory=dict)
    filler_typing: tuple = ("Outlook",)  # où l'on tape en dehors des passages
    copy_text: dict = field(default_factory=dict)  # texte copié (noté au niveau Complet seulement)
    typed_text: dict = field(default_factory=dict)  # texte tapé (idem)


COMPTABLE = Work(APPS, APP_NAMES, TRAJETS, COUNTS, SCHEDULE, FILLER, SCALE)

# -- « Tout dans Chrome » : presque tout se fait dans le navigateur, au niveau Complet --------------
CHROME = " - Google Chrome"
WEB = Work(
    apps={
        "Gmail": (
            "chrome.exe",
            "Boîte de réception (12) - studio@exemple.fr - Gmail" + CHROME,
            "https://mail.google.com/mail/u/0/#inbox",
        ),
        "Google Sheets": (
            "chrome.exe",
            "Suivi devis 2026 - Google Sheets" + CHROME,
            "https://docs.google.com/spreadsheets/d/1AbCdEf/edit",
        ),
        "Google Docs": (
            "chrome.exe",
            "Proposition commerciale - Google Docs" + CHROME,
            "https://docs.google.com/document/d/1XyZ/edit",
        ),
        "Notion": ("chrome.exe", "Clients | Notion" + CHROME, "https://www.notion.so/studio/Clients"),
        "Dribbble": ("chrome.exe", "Shots populaires | Dribbble" + CHROME, "https://dribbble.com/shots/popular"),
        "Pennylane": ("chrome.exe", "Factures - Pennylane" + CHROME, "https://app.pennylane.com/factures"),
        "Figma": ("figma.exe", "Maquette site vitrine – Figma"),
        "Claude": ("claude.exe", "Claude"),
        "Slack": ("slack.exe", "général (Canal) - Studio Lumen - Slack"),
    },
    app_names={"chrome.exe": "Google Chrome", "figma.exe": "Figma", "claude.exe": "Claude", "slack.exe": "Slack"},
    trajets={
        "W1": [
            ("c", "Gmail", 14),
            ("p", "Google Sheets", 10),
            ("c", "Gmail", 8),
            ("p", "Google Sheets", 9),
            ("k", "Google Sheets", 12, 0.5),
        ],
        "W2": [
            ("c", "Gmail", 10),
            ("p", "Claude", 6),
            ("k", "Claude", 14, 0.8),
            ("r", "Claude", 18),
            ("c", "Claude", 5),
            ("p", "Gmail", 8),
            ("k", "Gmail", 20, 0.6),
        ],
        "W3": [("c", "Google Sheets", 10), ("p", "Notion", 12), ("k", "Notion", 10, 0.4)],
        "W4": [("c", "Gmail", 14), ("p", "Pennylane", 10), ("k", "Pennylane", 16, 1.0)],
        "W5": [("c", "Figma", 16), ("p", "Slack", 7)],
        "W6": [("r", "Dribbble", 26), ("c", "Dribbble", 4), ("p", "Figma", 20)],
        "W7": [("c", "Notion", 14), ("p", "Google Docs", 16)],
    },
    counts={
        "W1": [18, 22, 20, 19],
        "W2": [9, 12, 10, 11],
        "W3": [6, 8, 7, 6],
        "W4": [3, 4, 2, 5],
        "W5": [5, 6, 4, 6],
        "W6": [4, 3, 5, 4],
        "W7": [1, 2, 1, 2],
    },
    schedule=[
        ("08:40", "W1", 0.4),
        ("09:30", "W2", 0.5),
        ("10:15", "W4", 1.0),
        ("10:45", "W6", 1.0),
        ("11:30", "W5", 0.5),
        ("13:45", "W1", 1.0),
        ("14:40", "W3", 1.0),
        ("15:20", "W2", 1.0),
        ("16:10", "W5", 1.0),
        ("16:40", "W7", 1.0),
    ],
    filler=["Gmail", "Gmail", "Slack", "Notion", "Dribbble", "Figma", "Claude"],
    scale={},
    filler_typing=("Gmail", "Slack", "Claude"),
    copy_text={
        "Gmail": [
            "Devis D-2026-118, refonte du site vitrine",
            "Réf. client LUM-0457",
            "RIB : FR76 3000 6000 0112 3456 7890 189",
            "Livraison souhaitée le 15 juin",
        ],
        "Google Sheets": ["LUM-0457\tBoulangerie Martin\t2 400 €", "LUM-0461\tCabinet Roux\t1 150 €"],
        "Claude": ["Bonjour, merci pour votre retour. Vous trouverez ci-joint le devis mis à jour."],
        "Figma": ["Accueil v3", "Palette : #1D4ED8, #F59E0B"],
        "Dribbble": ["https://dribbble.com/shots/inspiration-boulangerie"],
        "Notion": ["Boulangerie Martin : site vitrine, 3 pages, livraison le 15 juin"],
    },
    typed_text={
        "Gmail": ["Bonjour, je vous renvoie le devis corrigé. Bonne journée", "Merci, c'est noté pour jeudi."],
        "Claude": ["Reformule ce mail en plus court et plus poli", "Résume les demandes du client en 3 points"],
        "Google Sheets": ["envoyé", "en attente", "signé"],
        "Pennylane": ["Facture F-2026-061 Boulangerie Martin"],
        "Notion": ["À relancer lundi"],
        "Slack": ["Nouvelle version de l'accueil en ligne", "Je regarde ça cet après-midi"],
    },
)

# -- « Peu de répétition » : beaucoup de frappe, des copies, mais jamais 3 fois le même chemin ------
VARIE = Work(
    apps={
        "Outlook": APPS["Outlook"],
        "Excel": ("excel.exe", "Budget_service.xlsx - Excel"),
        "Word": ("winword.exe", "Compte rendu réunion.docx - Word"),
        "PowerPoint": ("powerpnt.exe", "Bilan trimestriel.pptx - PowerPoint"),
        "Teams": APPS["Teams"],
        "Acrobat Reader": ("acrord32.exe", "Contrat_cadre.pdf - Adobe Acrobat Reader"),
        "LinkedIn": ("chrome.exe", "(3) Fil d'actualité | LinkedIn" + CHROME),
    },
    app_names={**APP_NAMES, "powerpnt.exe": "Microsoft PowerPoint"},
    trajets={
        "V1": [("c", "Outlook", 20), ("p", "Word", 15)],
        "V2": [("c", "Excel", 20), ("p", "PowerPoint", 25)],
        "V3": [("c", "Acrobat Reader", 15), ("p", "Excel", 10)],
        "V4": [("c", "Teams", 10), ("p", "Outlook", 15)],
        "V5": [("c", "Word", 12), ("p", "Teams", 10)],
        "V6": [("c", "LinkedIn", 10), ("p", "Excel", 10)],
        "V7": [("c", "PowerPoint", 10), ("p", "Word", 12)],
        "V8": [("c", "Acrobat Reader", 20), ("p", "Outlook", 15)],
    },
    counts={key: [1, 1] for key in ("V1", "V2", "V3", "V4")} | {key: [1, 0] for key in ("V5", "V6", "V7", "V8")},
    schedule=[
        ("08:50", "V1", 1.0),
        ("09:40", "V2", 1.0),
        ("10:30", "V5", 1.0),
        ("11:15", "V3", 1.0),
        ("14:00", "V6", 1.0),
        ("14:50", "V4", 1.0),
        ("15:40", "V7", 1.0),
        ("16:30", "V8", 1.0),
    ],
    filler=["Word", "Word", "Outlook", "Excel", "Teams", "PowerPoint"],
    filler_typing=("Word", "Outlook", "Teams"),
)


# -- « Freelance tech » : seule, à l'aise avec l'IA, du code, des clients et l'admin à côté ------------
FREELANCE = Work(
    apps={
        "VS Code": ("code.exe", "page.tsx - nova-site - Visual Studio Code"),
        "Claude": ("claude.exe", "Claude"),
        "ChatGPT": ("chrome.exe", "ChatGPT" + CHROME, "https://chatgpt.com/"),
        "Notion": ("notion.exe", "Brief Atelier Nova"),
        "Gmail": (
            "chrome.exe",
            "Boîte de réception (4) - hello@exemple.fr - Gmail" + CHROME,
            "https://mail.google.com/mail/u/0/#inbox",
        ),
        "Linear": ("linear.exe", "NOVA-42 Retours page d'accueil"),
        "Stripe": ("chrome.exe", "Paiements – Stripe" + CHROME, "https://dashboard.stripe.com/payments"),
        "Pennylane": ("chrome.exe", "Factures - Pennylane" + CHROME, "https://app.pennylane.com/factures"),
        "X": ("chrome.exe", "Accueil / X" + CHROME, "https://x.com/home"),
        "LinkedIn": ("chrome.exe", "(2) Fil d'actualité | LinkedIn" + CHROME, "https://www.linkedin.com/feed/"),
        "Figma": ("figma.exe", "Nova – Accueil v4 – Figma"),
        "Slack": ("slack.exe", "clients-nova (Canal) - Freelance - Slack"),
        "Terminal": ("windowsterminal.exe", "nova-site"),
    },
    app_names={
        "code.exe": "Visual Studio Code",
        "claude.exe": "Claude",
        "chrome.exe": "Google Chrome",
        "notion.exe": "Notion",
        "linear.exe": "Linear",
        "figma.exe": "Figma",
        "slack.exe": "Slack",
        "windowsterminal.exe": "Terminal",
    },
    trajets={
        # le ping-pong avec l'IA : du code vers Claude, la réponse relue puis recollée dans le code
        "F1": [
            ("c", "VS Code", 8),
            ("p", "Claude", 5),
            ("k", "Claude", 14, 0.85),
            ("r", "Claude", 20),
            ("c", "Claude", 5),
            ("p", "VS Code", 9),
        ],
        # le même contexte recollé au début d'une conversation
        "F2": [("c", "Notion", 10), ("p", "Claude", 6), ("k", "Claude", 18, 1.0)],
        # les retours client, du mail au ticket
        "F3": [("c", "Gmail", 12), ("p", "Linear", 8), ("k", "Linear", 20, 0.7)],
        # l'admin : un paiement Stripe ressaisi en facture dans Pennylane
        "F4": [("c", "Stripe", 14), ("p", "Pennylane", 10), ("r", "Stripe", 8), ("k", "Pennylane", 22, 1.0)],
        # publier partout : le même post sur X puis LinkedIn
        "F5": [("c", "Notion", 10), ("p", "X", 8), ("k", "X", 16, 0.6), ("c", "X", 4), ("p", "LinkedIn", 10)],
        # une maquette partagée au client
        "F6": [("c", "Figma", 12), ("p", "Slack", 6)],
        # un mail reformulé par ChatGPT
        "F7": [("c", "Gmail", 8), ("p", "ChatGPT", 5), ("r", "ChatGPT", 15), ("c", "ChatGPT", 4), ("p", "Gmail", 8)],
    },
    counts={
        "F1": [26, 31, 24, 33],
        "F2": [6, 5, 7, 6],
        "F3": [7, 9, 6, 8],
        "F4": [3, 2, 5, 4],
        "F5": [2, 1, 2, 2],
        "F6": [4, 5, 3, 4],
        "F7": [3, 4, 3, 3],
    },
    schedule=[
        ("08:45", "F3", 0.5),
        ("09:10", "F7", 0.5),
        ("09:30", "F2", 0.5),
        ("09:45", "F1", 0.45),
        ("11:30", "F6", 0.5),
        ("11:50", "F5", 1.0),
        ("13:45", "F2", 1.0),
        ("14:00", "F1", 1.0),
        ("15:40", "F3", 1.0),
        ("16:10", "F7", 1.0),
        ("16:30", "F6", 1.0),
        ("17:00", "F4", 1.0),
    ],
    filler=["VS Code", "VS Code", "VS Code", "Terminal", "Gmail", "Slack", "Figma", "X"],
    filler_typing=("VS Code", "Gmail", "Slack"),
)


@dataclass(frozen=True)
class Profil:
    """Une personne fictive et l'état de son audit au moment figé de la démo."""

    name: str
    story: str
    work: Work
    now: datetime
    start: date = START
    level: str = "detailed"
    duration: str = "10d"
    started_at: datetime | None = None  # l'heure du clic sur « Lancer l'audit », le premier jour
    stopped_at: datetime | None = None  # audit arrêté avant sa fin prévue
    excluded: list = field(
        default_factory=lambda: [
            {"key": "whatsapp.exe", "label": "WhatsApp"},
            {"key": "banque", "label": "Banque en ligne"},
        ]
    )


PROFILS = {
    "freelance": Profil(
        "Freelance tech",
        "seule, du code, Claude et ChatGPT, des clients et l'admin à côté",
        FREELANCE,
        NOW,
        excluded=[{"key": "whatsapp.exe", "label": "WhatsApp"}, {"key": "youtube", "label": "YouTube"}],
    ),
    "comptable": Profil("Comptable", "Outlook, Excel et Divalto, beaucoup de recopie", COMPTABLE, NOW),
    "web": Profil(
        "Tout dans Chrome",
        "Gmail, Google Sheets, Notion, Dribbble et Claude, au niveau Complet",
        WEB,
        datetime(2026, 6, 3, 16, 30),
        level="complete",
        excluded=[{"key": "youtube", "label": "YouTube"}],
    ),
    "varie": Profil(
        "Peu de répétition",
        "beaucoup de frappe, presque rien de recopié",
        VARIE,
        datetime(2026, 6, 2, 17, 0),
        duration="5d",
        excluded=[],
    ),
    "essentiel": Profil(
        "Niveau Essentiel", "la même journée que Comptable, sans titres ni sites", COMPTABLE, NOW, level="essential"
    ),
    "premier-jour": Profil(
        "Premier jour",
        "l'audit vient d'être lancé",
        COMPTABLE,
        datetime(2026, 6, 1, 9, 40),
        started_at=datetime(2026, 6, 1, 8, 55),
        excluded=[],
    ),
    "trois-mois": Profil(
        "Arrêté après 3 mois",
        "un audit de 6 mois arrêté au bout de 3",
        COMPTABLE,
        datetime(2026, 4, 8, 10, 0),
        start=date(2026, 1, 5),
        duration="6m",
        stopped_at=datetime(2026, 4, 3, 17, 30),
    ),
}

DEFAULT = "freelance"  # le profil chargé par `demo` sans argument


class _Gen:
    def __init__(self, rnd: random.Random, stop: datetime, done: Counter, work: Work = COMPTABLE):
        self.rnd = rnd
        self.stop = stop.timestamp()
        self.events: list[dict] = []
        self.cur: dict | None = None
        self.done = done
        self.work = work

    def iso(self, ts: float) -> str:
        return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")

    def focus(self, label: str, t0: float, t1: float) -> None:
        if t0 >= self.stop:
            return
        t1 = min(t1, self.stop)
        exe, title, *url = self.work.apps[label]
        if self.cur and self.cur["label"] == label and abs(self.cur["end"] - t0) < 1:
            self.cur["end"] = t1
            return
        self.close()
        self.cur = {"label": label, "start": t0, "end": t1, "app": exe, "title": title, "url": url[0] if url else ""}

    def close(self) -> None:
        if self.cur and self.cur["end"] - self.cur["start"] >= 1:
            c = self.cur
            ev = {
                "type": "focus",
                "start": self.iso(c["start"]),
                "end": self.iso(c["end"]),
                "app": c["app"],
                "app_name": self.work.app_names[c["app"]],
                "title": c["title"],
                "doc_ext": "xlsx" if "xlsx" in c["title"] else ("pdf" if ".pdf" in c["title"] else ""),
            }
            if c["url"]:
                ev["url"] = c["url"]
            self.events.append(ev)
        self.cur = None

    def ev(self, etype: str, ts: float, **kw) -> None:
        if ts < self.stop:
            self.events.append({"type": etype, "ts": self.iso(ts), **kw})

    def typing(self, label: str, t0: float, t1: float, deletes: int) -> None:
        if t0 < self.stop:
            keys = int((min(t1, self.stop) - t0) * self.rnd.uniform(2.2, 3.4))
            ev = {
                "type": "typing",
                "start": self.iso(t0),
                "end": self.iso(min(t1, self.stop)),
                "app": self.work.apps[label][0],
                "keys": keys,
                "deletes": deletes,
            }
            if label in self.work.typed_text:
                ev["text"] = self.rnd.choice(self.work.typed_text[label])
            self.events.append(ev)

    def passage(self, key: str, t: float) -> float:
        if t < self.stop:
            self.done[key] += 1
        for step in self.work.trajets[key]:
            kind, label, sec = step[0], step[1], step[2]
            sec = sec * self.work.scale.get(key, 1.5) * self.rnd.uniform(0.82, 1.2)
            if kind == "k":
                if self.rnd.random() > step[3]:
                    continue
                self.focus(label, t, t + sec)
                deletes = self.rnd.randint(1, 4) if self.rnd.random() < 0.3 else 0
                self.typing(label, t + 1, t + sec - 1, deletes)
            else:
                self.focus(label, t, t + sec)
                exe = self.work.apps[label][0]
                if kind == "c":
                    extra = (
                        {"text": self.rnd.choice(self.work.copy_text[label])} if label in self.work.copy_text else {}
                    )
                    self.ev("copy", t + sec * 0.6, app=exe, **extra)
                elif kind == "p":
                    self.ev("paste", t + 2, app=exe)
            t += sec
        return t

    def filler(self, t: float, until: float, avoid: str = "") -> float:
        while t < until - 20:
            label = self.rnd.choice([a for a in self.work.filler if a != avoid])
            avoid = ""
            sec = min(until - t, self.rnd.uniform(60, 260))
            self.focus(label, t, t + sec)
            if label in self.work.filler_typing and sec > 90 and self.rnd.random() < 0.5:
                self.typing(label, t + 40, t + 40 + self.rnd.uniform(20, 50), 0)
            t += sec
        return max(t, until)


def _ts(day: date, hhmm: str) -> float:
    h, m = map(int, hhmm.split(":"))
    return datetime.combine(day, datetime.min.time()).replace(hour=h, minute=m).timestamp()


def generate(now: datetime = NOW, seed: int = 4, work: Work = COMPTABLE, start: date = START) -> list[dict]:
    return _simulate(now, seed, work, start)[0]


def simulated(now: datetime = NOW, seed: int = 4, work: Work = COMPTABLE, start: date = START) -> Counter:
    """Passages simulés de chaque trajet (commencés avant `now`)."""
    return _simulate(now, seed, work, start)[1]


def _simulate(now: datetime, seed: int, work: Work = COMPTABLE, start: date = START) -> tuple[list[dict], Counter]:
    rnd = random.Random(seed)
    events: list[dict] = []
    done: Counter = Counter()
    day = start
    k = 0
    period = len(next(iter(work.counts.values())))
    while day <= now.date():
        if day.weekday() < 5:
            g = _Gen(
                rnd,
                now if day == now.date() else datetime.combine(day, datetime.min.time()).replace(hour=18),
                done,
                work,
            )
            g.ev("session", _ts(day, "07:58"), kind="start")
            col = k % period  # les jours suivants reprennent la même série
            left = {key: work.counts[key][col] for key in work.counts}
            t = _ts(day, "08:00")
            lunch0, lunch1 = _ts(day, "12:15"), _ts(day, "13:30")
            for hhmm, key, share in work.schedule:
                at = _ts(day, hhmm)
                if at > t:
                    if t < lunch0 <= at:
                        t = g.filler(t, lunch0)
                        g.close()
                        g.events.append({"type": "idle", "start": g.iso(lunch0), "end": g.iso(min(lunch1, g.stop))})
                        t = lunch1
                    t = g.filler(t, at)
                n = left[key] if share >= 1 else round(work.counts[key][col] * share)
                n = min(n, left[key])
                for _ in range(n):
                    t = g.passage(key, t)
                    if rnd.random() < 0.15:  # une pause dans un autre logiciel
                        t = g.filler(t, t + rnd.uniform(60, 180), avoid=work.trajets[key][-1][1])
                left[key] -= n
            g.filler(t, _ts(day, "18:00"))
            g.close()
            events.extend(g.events)
            k += 1
        day += timedelta(1)
    return events, done


def seed(db: Database, now: datetime | None = None, profil: str = "comptable") -> Profil:
    """Charge l'audit fictif d'un profil (efface les données). `now` remplace le moment figé du profil."""
    p = PROFILS[profil]
    now = now or p.now
    db.erase_all()
    db.seed_labels(load_catalog())
    if p.work is COMPTABLE:
        with db.conn() as c:
            c.execute(
                "INSERT OR REPLACE INTO labels VALUES"
                " ('title', 'portail fournisseurs', 'Portail', 'Métier / Production', 'manual')"
            )
    extra = {}
    if p.started_at:
        extra["started_at"] = p.started_at.timestamp()
    if p.stopped_at:
        extra.update(stopped_on=p.stopped_at.date().isoformat(), stopped_at=p.stopped_at.timestamp())
    db.set_settings(
        status="stopped" if p.stopped_at else "running",
        level=p.level,
        duration=p.duration,
        start=p.start.isoformat(),
        hourly_cost=35,
        demo=True,
        demo_profile=profil,
        demo_now=now.isoformat(timespec="minutes"),
        excluded=p.excluded,
        **extra,
    )
    until = min(now, p.stopped_at) if p.stopped_at else now
    db.record(generate(until, work=p.work, start=p.start), p.level)
    return p

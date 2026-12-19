"""Données de démonstration : une PME fictive de 12 postes sur 2 semaines.

Sert à tester le dashboard et à montrer le rendu avant un déploiement réel.
Les agents de démo sont préfixés « demo- » et peuvent être effacés depuis le dashboard.
"""

from __future__ import annotations

import random
import uuid
from datetime import datetime, timedelta
from datetime import time as dtime
from zoneinfo import ZoneInfo

from .config import ServerConfig, database_path
from .db import Database

CHROME = ("chrome.exe", "Google Chrome")
APPS = {
    "outlook": (
        "outlook.exe",
        "Microsoft Outlook",
        "Boîte de réception - [email] - Outlook",
        "",
        ["outlook.office365.com"],
    ),
    "excel": (
        "excel.exe",
        "Microsoft Excel",
        "Suivi_reglements_[n].xlsx - Excel",
        "xlsx",
        ["officeclient.microsoft.com"],
    ),
    "excel_devis": ("excel.exe", "Microsoft Excel", "Grille_tarifs_[n].xlsx - Excel", "xlsx", []),
    "word": ("winword.exe", "Microsoft Word", "Devis_client_[n].docx - Word", "docx", []),
    "ppt": ("powerpnt.exe", "Microsoft PowerPoint", "Comite_direction_[n].pptx - PowerPoint", "pptx", []),
    "acrobat": (
        "acrord32.exe",
        "Adobe Acrobat Reader",
        "Facture_fournisseur_[n].pdf - Adobe Acrobat Reader",
        "pdf",
        [],
    ),
    "sage": (
        "maestria.exe",
        "Sage 100 Comptabilité",
        "Sage 100cloud Comptabilité - Saisie journal ACH",
        "",
        ["192.168.1.10"],
    ),
    "divalto": ("divalto.exe", "Divalto Infinity", "Divalto - Préparation commandes", "", ["192.168.1.12"]),
    "teams": ("ms-teams.exe", "Microsoft Teams", "Conversation | Microsoft Teams", "", ["teams.microsoft.com"]),
    "explorer": ("explorer.exe", "Explorateur Windows", "Factures [n]", "", []),
    "pennylane": (*CHROME, "Pennylane - Transactions à justifier - Google Chrome", "", ["app.pennylane.com"]),
    "qonto": (*CHROME, "Qonto - Comptes - Google Chrome", "", ["app.qonto.com"]),
    "hubspot": (*CHROME, "Contacts | HubSpot - Google Chrome", "", ["app-eu1.hubspot.com"]),
    "linkedin": (*CHROME, "LinkedIn - Google Chrome", "", ["www.linkedin.com"]),
    "urssaf": (*CHROME, "Mon espace - URSSAF - Google Chrome", "", ["www.urssaf.fr"]),
    "netent": (*CHROME, "net-entreprises.fr - DSN - Google Chrome", "", ["www.net-entreprises.fr"]),
    "transporteur": (*CHROME, "Suivi expéditions - Geodis - Google Chrome", "", ["espace-client.geodis.com"]),
    "google": (*CHROME, "Google - Google Chrome", "", ["www.google.com"]),
    "youtube": (*CHROME, "YouTube - Google Chrome", "", ["www.youtube.com", "rr3---sn-25ge7nsd.googlevideo.com"]),
    "metier": ("planprod.exe", "PlanProd Atelier", "PlanProd - Ordonnancement", "", ["192.168.1.15"]),
}

# Procédures de clics observées dans chaque outil lors des routines (type, libellé)
PROCEDURES = {
    "sage": [
        ("Bouton", "Nouvelle pièce"),
        ("Liste déroulante", "Journal"),
        ("Champ", ""),
        ("Champ", ""),
        ("Bouton", "Équilibrer"),
        ("Bouton", "Valider"),
    ],
    "acrobat": [("Bouton", "Rechercher"), ("Document", "")],
    "outlook": [("Élément de liste", ""), ("Bouton", "Ouvrir la pièce jointe")],
    "qonto": [("Onglet", "Transactions"), ("Bouton", "Exporter"), ("Bouton", "CSV")],
    "excel": [("Onglet", "Données"), ("Bouton", "Coller"), ("Bouton", "Trier")],
    "pennylane": [("Onglet", "Transactions"), ("Bouton", "Justifier"), ("Bouton", "Ajouter un justificatif")],
    "hubspot": [("Bouton", "Créer un contact"), ("Champ", ""), ("Bouton", "Enregistrer")],
    "divalto": [("Bouton", "Nouvelle commande"), ("Champ", ""), ("Bouton", "Ajouter ligne"), ("Bouton", "Valider")],
    "transporteur": [("Bouton", "Créer une expédition"), ("Champ", ""), ("Bouton", "Imprimer étiquette")],
    "netent": [("Onglet", "DSN"), ("Bouton", "Déposer"), ("Bouton", "Valider le dépôt")],
    "word": [("Onglet", "Fichier"), ("Élément de menu", "Exporter en PDF")],
    "metier": [("Onglet", "Planning"), ("Bouton", "Recalculer"), ("Bouton", "Publier")],
}

# routine = [(app, (min_s, max_s), copie ?)]
ROUTINES = {
    "Comptabilité": [
        ([("outlook", (20, 60), False), ("acrobat", (30, 90), True), ("sage", (60, 180), False)], 9),
        (
            [
                ("qonto", (40, 120), True),
                ("excel", (60, 200), False),
                ("qonto", (30, 90), True),
                ("excel", (40, 120), False),
            ],
            5,
        ),
        ([("pennylane", (60, 180), True), ("explorer", (10, 30), False), ("pennylane", (40, 120), False)], 4),
        ([("excel", (120, 400), True), ("outlook", (40, 120), False)], 2),
    ],
    "Commercial": [
        ([("outlook", (30, 90), True), ("hubspot", (60, 150), False)], 7),
        ([("excel_devis", (60, 180), True), ("word", (120, 300), False), ("outlook", (30, 90), False)], 4),
        ([("linkedin", (60, 240), True), ("hubspot", (40, 120), False)], 3),
    ],
    "Administration": [
        ([("excel", (60, 200), True), ("netent", (60, 200), False)], 3),
        ([("outlook", (30, 100), True), ("word", (60, 200), False), ("outlook", (20, 60), False)], 5),
        ([("urssaf", (60, 180), True), ("excel", (40, 120), False)], 2),
    ],
    "Logistique": [
        ([("outlook", (20, 60), True), ("divalto", (60, 200), True), ("transporteur", (40, 120), False)], 8),
        ([("divalto", (60, 180), True), ("excel", (60, 200), False)], 4),
    ],
    "Direction": [
        ([("excel", (120, 400), False), ("ppt", (120, 400), True)], 2),
        ([("outlook", (60, 200), False), ("teams", (60, 300), False)], 5),
    ],
    "Production": [
        ([("metier", (120, 400), True), ("excel", (60, 200), False)], 5),
        ([("outlook", (30, 90), False), ("metier", (60, 300), False)], 3),
    ],
}
FILLERS = {
    "Comptabilité": ["outlook", "excel", "teams", "google"],
    "Commercial": ["outlook", "hubspot", "teams", "google", "linkedin"],
    "Administration": ["outlook", "word", "excel", "teams"],
    "Logistique": ["outlook", "divalto", "excel", "teams"],
    "Direction": ["outlook", "teams", "excel", "ppt", "google"],
    "Production": ["metier", "outlook", "excel"],
}
STAFF = [
    ("Comptabilité", "Claire Martin"),
    ("Comptabilité", "Julien Petit"),
    ("Comptabilité", "Sophie Bernard"),
    ("Commercial", "Thomas Robert"),
    ("Commercial", "Léa Richard"),
    ("Commercial", "Hugo Durand"),
    ("Administration", "Nadia Moreau"),
    ("Logistique", "Karim Laurent"),
    ("Logistique", "Emma Simon"),
    ("Logistique", "Lucas Michel"),
    ("Direction", "Isabelle Lefebvre"),
    ("Production", "Marc Garcia"),
]


def _iso(dt: datetime) -> str:
    return dt.astimezone(ZoneInfo("UTC")).isoformat(timespec="seconds")


def _day_events(rng: random.Random, dept: str, day: datetime, tz) -> list[dict]:
    events: list[dict] = []
    net: dict[tuple, list] = {}

    def focus(key: str, start: datetime, seconds: float, copy: bool, routine: bool = False) -> datetime:
        exe, name, title, ext, hosts = APPS[key]
        end = start + timedelta(seconds=seconds)
        proc = PROCEDURES.get(key, [])
        if proc and (routine or rng.random() < 0.3):
            clicks = proc if routine else rng.sample(proc, k=min(len(proc), rng.randint(1, 2)))
            step = seconds / (len(clicks) + 1)
            for k, (control, label) in enumerate(clicks):
                ts = start + timedelta(seconds=step * (k + 1) + rng.uniform(-1, 1))
                events.append(
                    {
                        "type": "click",
                        "ts": _iso(ts),
                        "app": exe,
                        "control": control,
                        "name": label,
                        "automation_id": "",
                    }
                )
        events.append(
            {
                "type": "focus",
                "start": _iso(start),
                "end": _iso(end),
                "app": exe,
                "app_name": name,
                "title": title,
                "doc_ext": ext,
            }
        )
        if copy:
            events.append(
                {"type": "clip", "ts": _iso(start + timedelta(seconds=seconds * rng.uniform(0.5, 0.95))), "app": exe}
            )
        for h in hosts:
            k = (exe, h)
            if k in net:
                net[k][1] = end
                net[k][2] += max(1, int(seconds // 30))
            else:
                net[k] = [start, end, max(1, int(seconds // 30))]
        return end

    blocks = [(dtime(8, 30), dtime(12, 15)), (dtime(13, 30), dtime(17, 45))]
    routines = ROUTINES[dept]
    weights = [w for _, w in routines]
    for b0, b1 in blocks:
        t = datetime.combine(day.date(), b0, tz) + timedelta(minutes=rng.randint(-10, 20))
        end = datetime.combine(day.date(), b1, tz) + timedelta(minutes=rng.randint(-15, 20))
        events.append({"type": "session", "ts": _iso(t), "kind": "unlock"})
        while t < end:
            r = rng.random()
            if r < 0.45:
                seq = rng.choices([s for s, _ in routines], weights)[0]
                for key, (lo, hi), copy in seq:
                    t = focus(key, t, rng.uniform(lo, hi), copy and rng.random() < 0.85, routine=True)
                    t += timedelta(seconds=rng.uniform(1, 6))
            elif r < 0.9:
                key = rng.choice(FILLERS[dept])
                t = focus(key, t, rng.uniform(30, 600), rng.random() < 0.1)
            elif r < 0.95:
                idle = rng.uniform(180, 900)
                events.append({"type": "idle", "start": _iso(t), "end": _iso(t + timedelta(seconds=idle))})
                t += timedelta(seconds=idle)
            else:
                t = focus("youtube" if rng.random() < 0.5 else "google", t, rng.uniform(60, 300), False)
        events.append({"type": "session", "ts": _iso(t), "kind": "lock"})
    for (exe, host), (s, e, n) in net.items():
        events.append(
            {
                "type": "net",
                "start": _iso(s),
                "end": _iso(e),
                "app": exe,
                "host": host,
                "port": 443 if not host.startswith("192.") else 1433,
                "samples": n,
                "lan": host.startswith("192."),
            }
        )
    events.append(
        {
            "type": "net",
            "start": _iso(day.replace(hour=9)),
            "end": _iso(day.replace(hour=17)),
            "app": "svchost.exe",
            "host": "ctldl.windowsupdate.com",
            "port": 443,
            "samples": 40,
            "lan": False,
        }
    )
    return events


def seed(cfg: ServerConfig, agents: int = 12, days: int = 10, db: Database | None = None) -> None:
    db = db or Database(database_path())
    tz = ZoneInfo(cfg.get("timezone", "Europe/Paris"))
    rng = random.Random(42)
    named = cfg.policy["privacy_mode"] == "named"
    today = datetime.now(tz).replace(hour=0, minute=0, second=0, microsecond=0)
    workdays = []
    d = today - timedelta(days=1)
    while len(workdays) < days:
        if d.weekday() < 5:
            workdays.append(d)
        d -= timedelta(days=1)
    workdays.reverse()

    total = 0
    for i in range(agents):
        dept, person = STAFF[i % len(STAFF)]
        agent_id = f"demo-{uuid.UUID(int=rng.getrandbits(128))}"
        ident = {
            "agent_id": agent_id,
            "mode": "named" if named else "pseudonymized",
            "department": dept,
            "consent_at": _iso(workdays[0]),
            "agent_version": "demo",
            "os": "Windows-11-demo",
            "policy_version": cfg.policy.get("policy_version", 1),
        }
        if named:
            ident.update(username=f"PME\\{person.split()[0].lower()}", display_name=person, machine=f"PC-{i + 1:02d}")
        else:
            ident.update(user_key=f"demo{i:02d}", machine_key=f"demopc{i:02d}")
        db.register_agent(ident)
        for day in workdays:
            if rng.random() < 0.08:  # congé
                continue
            events = _day_events(rng, dept, day, tz)
            total += sum(v for k, v in db.ingest(agent_id, events).items() if k != "rejected")
    print(f"Démo : {agents} postes, {len(workdays)} jours, {total} événements chargés.")

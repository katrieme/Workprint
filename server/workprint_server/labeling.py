"""Étiquetage : transforme exe / domaines / titres en activités métier lisibles.

Priorité : étiquette manuelle > catalogue > description de l'exécutable > nom brut.
Pour les navigateurs, le titre de l'onglet permet de reconnaître le SaaS utilisé.
"""

from __future__ import annotations

import ipaddress
import json
from functools import lru_cache
from pathlib import Path

CATALOG_PATH = Path(__file__).with_name("catalog.json")
UNCATEGORIZED = "Non classé"
TWO_LEVEL_SUFFIXES = {"gouv.fr", "co.uk", "com.fr", "asso.fr", "com.au", "co.jp", "com.br"}


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


def registrable_domain(host: str) -> str:
    host = (host or "").lower().rstrip(".")
    try:
        ipaddress.ip_address(host)
        return host
    except ValueError:
        pass
    parts = host.split(".")
    if len(parts) <= 2:
        return host
    if ".".join(parts[-2:]) in TWO_LEVEL_SUFFIXES:
        return ".".join(parts[-3:])
    return ".".join(parts[-2:])


class Labeler:
    def __init__(self, labels: dict[str, dict[str, tuple[str, str, str]]]):
        catalog = load_catalog()
        self.apps = labels.get("app", {})
        self.domains = labels.get("domain", {})
        self.browsers = set(catalog.get("browsers", []))
        # mots-clés de titre : catalogue puis manuels (prioritaires)
        self.title_keywords: list[tuple[str, str, str]] = []
        manual_titles = labels.get("title", {})
        for key, (label, category, _src) in manual_titles.items():
            self.title_keywords.append((key.lower(), label, category))
        for key, (label, category) in catalog.get("title_keywords", {}).items():
            if key not in manual_titles:
                self.title_keywords.append((key.lower(), label, category))

    def app(self, exe: str, app_name: str = "") -> tuple[str, str, bool]:
        """(étiquette, catégorie, étiquetée ?) pour un exécutable."""
        exe = (exe or "").lower()
        hit = self.apps.get(exe)
        if hit:
            return hit[0], hit[1], True
        name = app_name or exe.removesuffix(".exe") or "inconnu"
        return name, UNCATEGORIZED, False

    def activity(self, exe: str, app_name: str, title: str) -> tuple[str, str]:
        """Activité pour un segment de focus (le SaaS si on le reconnaît dans le navigateur)."""
        exe = (exe or "").lower()
        if exe in self.browsers and title:
            low = title.lower()
            for keyword, label, category in self.title_keywords:
                if keyword in low:
                    return f"{label} (web)", category
        label, category, _ = self.app(exe, app_name)
        return label, category

    def domain(self, host: str) -> tuple[str, str, bool, str]:
        """(étiquette, catégorie, étiquetée ?, domaine principal)."""
        host = (host or "").lower().rstrip(".")
        base = registrable_domain(host)
        parts = host.split(".")
        for i in range(len(parts) - 1):
            hit = self.domains.get(".".join(parts[i:]))
            if hit:
                return hit[0], hit[1], True, base
        return base, UNCATEGORIZED, False, base

"""Étiquetage : transforme exe / domaines / titres en activités métier lisibles.

Priorité : étiquette manuelle > catalogue > description de l'exécutable > nom brut.
Pour les navigateurs, le titre de l'onglet permet de reconnaître le SaaS utilisé.
"""

from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from urllib.parse import urlsplit

CATALOG_PATH = Path(__file__).with_name("catalog.json")
UNCATEGORIZED = "Non classé"
UNKNOWN_APP = "Non identifié"
BROWSER_SUFFIX = re.compile(r"\s+[-—–]\s+(Google Chrome|Microsoft\u200b? Edge|Mozilla Firefox|Brave|Opera|Vivaldi)\s*$")
TITLE_SEPARATORS = re.compile(r"\s+(?:[-—–|·•])\s+")


def site_name(host: str) -> str:
    """Nom lisible d'un domaine inconnu : « www.dribbble.com » → « Dribbble », « mon.example.co.uk » → « Example »."""
    parts = host.lower().removeprefix("www.").split(".")[:-1]
    if len(parts) > 1 and parts[-1] in ("co", "com", "gouv", "org", "ac", "net"):
        parts = parts[:-1]
    name = parts[-1] if parts else host
    return name[:1].upper() + name[1:]


def site_in_title(title: str) -> str:
    """Nom du site en fin de titre d'onglet (« … | Dribbble » → « Dribbble »), s'il ressemble à un nom :
    court, avec une majuscule, sans adresse e-mail ni chiffres seuls. Sinon une chaîne vide."""
    parts = TITLE_SEPARATORS.split(BROWSER_SUFFIX.sub("", title or "").strip())
    if len(parts) < 2:
        return ""
    name = parts[-1].strip()
    ok = (
        2 <= len(name) <= 24
        and len(name.split()) <= 3
        and name[0].isupper()
        and "@" not in name
        and not name.replace(" ", "").isdigit()
        and not re.search(r"\d{3,}", name)
    )
    return name if ok else ""


@lru_cache(maxsize=1)
def load_catalog() -> dict:
    return json.loads(CATALOG_PATH.read_text(encoding="utf-8"))


class Labeler:
    def __init__(self, labels: dict[str, dict[str, tuple[str, str, str]]]):
        catalog = load_catalog()
        self.apps = labels.get("app", {})
        self.domains = labels.get("domain", {})
        self.browsers = set(catalog.get("browsers", []))
        self.catalog_domains = {k: tuple(v) for k, v in catalog.get("domains", {}).items()}
        # mots-clés de titre : catalogue puis manuels (prioritaires)
        self.title_keywords: list[tuple[str, str, str]] = []
        manual_titles = labels.get("title", {})
        for key, (label, category, _src) in manual_titles.items():
            self.title_keywords.append((key.lower(), label, category))
        for key, (label, category) in catalog.get("title_keywords", {}).items():
            if key not in manual_titles:
                self.title_keywords.append((key.lower(), label, category))
        # fins de titre (« Accueil / X ») : un mot trop court pour être cherché partout dans le titre
        self.title_suffixes = [(k.lower(), lab, cat) for k, (lab, cat) in catalog.get("title_suffixes", {}).items()]

    def app(self, exe: str, app_name: str = "") -> tuple[str, str, bool]:
        """(étiquette, catégorie, étiquetée ?) pour un exécutable."""
        exe = (exe or "").lower()
        hit = self.apps.get(exe)
        if hit:
            return hit[0], hit[1], True
        if exe in ("", "inconnu"):  # Windows n'a pas donné le programme (souvent une fenêtre administrateur)
            return UNKNOWN_APP, UNCATEGORIZED, False
        name = app_name or exe.removesuffix(".exe")
        return name, UNCATEGORIZED, False

    def activity(self, exe: str, app_name: str, title: str, url: str = "") -> tuple[str, str]:
        """Activité pour un segment de focus. Dans un navigateur, l'outil utilisé plutôt que le navigateur :
        mot connu du titre, puis adresse de la page (niveau Complet), puis nom du site en fin de titre."""
        exe = (exe or "").lower()
        if exe in self.browsers:
            low = (title or "").lower()
            for keyword, label, category in self.title_keywords:
                if keyword in low:
                    return label, category
            bare = BROWSER_SUFFIX.sub("", title or "").strip().lower()
            for suffix, label, category in self.title_suffixes:
                if bare.endswith(suffix):
                    return label, category
            hit = self.site(url) or ((site_in_title(title), UNCATEGORIZED) if site_in_title(title) else None)
            if hit:
                return hit
        label, category, _ = self.app(exe, app_name)
        return label, category

    def site(self, url: str) -> tuple[str, str] | None:
        """(outil, catégorie) d'après l'adresse : domaine connu, sinon le domaine lui-même (« dribbble.com »)."""
        host = urlsplit(url if "//" in (url or "") else "//" + (url or "")).hostname or ""
        host = host.lower().removeprefix("www.")
        if not host or "." not in host or host.replace(".", "").isdigit():
            return None
        path = urlsplit(url).path if "//" in url else ""
        if host == "docs.google.com":  # Docs, Sheets et Slides partagent le même domaine
            for part, name in (("/spreadsheets", "Google Sheets"), ("/presentation", "Google Slides")):
                if path.startswith(part):
                    return name, "Bureautique"
        parts = host.split(".")
        for i in range(len(parts) - 1):  # mail.google.com, puis google.com
            key = ".".join(parts[i:])
            hit = self.domains.get(key) or self.catalog_domains.get(key)
            if hit:
                return hit[0], hit[1]
        return site_name(host), UNCATEGORIZED

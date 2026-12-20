"""Protections fixes, valables à tous les niveaux de collecte.

- jamais les champs de mot de passe (vérifié par UI Automation, voir keyboard.py) ;
- jamais la navigation privée ;
- jamais les logiciels exclus ni les gestionnaires de mots de passe ;
- jamais le tableau de bord de Workprint lui-même ;
- les IBAN, cartes et numéros de sécurité sociale sont masqués avant d'être écrits (db.record).
"""

from __future__ import annotations

import logging
import re
import threading

log = logging.getLogger("workprint.privacy")

# Logiciels jamais enregistrés, quel que soit le niveau.
ALWAYS_PRIVATE_APPS = {
    "keepass.exe",
    "keepassxc.exe",
    "1password.exe",
    "bitwarden.exe",
    "dashlane.exe",
    "nordpass.exe",
    "lastpass.exe",
    "protonpass.exe",
    "proton pass.exe",
    "enpass.exe",
    "roboform.exe",
    "robotaskbaricon.exe",
    "keeper.exe",
    "keeperpasswordmanager.exe",
    "keeper password manager.exe",
    "keeweb.exe",
    "keepassx.exe",
    "pwsafe.exe",
    "buttercup.exe",
    "stpass.exe",  # Sticky Password
    "stickypassword.exe",
    "authy.exe",
    "authy desktop.exe",
    "lockapp.exe",
    "logonui.exe",
    "consent.exe",
    "credentialuibroker.exe",
}
# Workprint ne note jamais sa propre fenêtre ni son tableau de bord.
SELF_APPS = {"workprint.exe"}
SELF_HOST = "workprint.localhost"  # ancienne adresse du tableau de bord, toujours reconnue
SELF_TITLE_SUFFIX = "· workprint"

# Marqueurs de navigation privée dans le titre de la fenêtre.
PRIVATE_MARKERS = (
    "inprivate",
    "incognito",
    "navigation privée",
    "private browsing",
    "fenêtre privée",
    "mode privé",
)
# Pages des navigateurs qui affichent des mots de passe (titre ou adresse).
PASSWORD_PAGE_MARKERS = (
    "chrome://password-manager",
    "chrome://settings/passwords",
    "edge://wallet",
    "edge://settings/passwords",
    "brave://password-manager",
    "brave://settings/passwords",
    "opera://settings/passwords",
    "vivaldi://settings/passwords",
    "about:logins",
    "gestionnaire de mots de passe",
    "password manager",
    "identifiants et mots de passe",
    # gestionnaires de mots de passe ouverts dans le navigateur (coffre en ligne ou extension)
    "bitwarden",
    "1password",
    "lastpass",
    "dashlane",
    "keeper security",
    "keeper vault",
    "keeper password",
    "nordpass",
    "proton pass",
    "roboform",
    "enpass",
)
# Sites des coffres en ligne : l'hôte et tous ses sous-domaines.
PASSWORD_HOSTS = (
    "bitwarden.com",
    "bitwarden.eu",
    "1password.com",
    "1password.eu",
    "1password.ca",
    "lastpass.com",
    "dashlane.com",
    "keepersecurity.com",
    "keepersecurity.eu",
    "nordpass.com",
    "pass.proton.me",
    "roboform.com",
    "enpass.io",
)
# Pages d'extensions (gestionnaires de mots de passe, entre autres) : jamais notées.
EXTENSION_SCHEMES = ("chrome-extension://", "moz-extension://", "extension://", "ms-browser-extension://")
# Navigateurs Chromium : le titre de la fenêtre ne dit pas si elle est privée, son nom
# accessible (UI Automation) si.
CHROMIUM = {"chrome.exe", "msedge.exe", "brave.exe", "opera.exe", "vivaldi.exe"}
BROWSERS = CHROMIUM | {"firefox.exe"}
# Mots ajoutés par le navigateur au nom accessible d'une fenêtre privée.
PRIVATE_NAME_RE = re.compile(r"incognito|inprivate|privée|privé|private", re.I)

DOC_EXT_RE = re.compile(r"\.([a-z0-9]{2,5})\b", re.I)
KNOWN_DOC_EXT = {
    "xlsx", "xls", "xlsm", "csv", "docx", "doc", "pdf", "pptx", "ppt", "odt", "ods", "txt",
    "msg", "eml", "xml", "json", "png", "jpg", "jpeg", "dwg", "zip", "rtf", "html", "sql",
}  # fmt: skip


def doc_extension(title: str) -> str:
    for match in DOC_EXT_RE.finditer(title or ""):
        ext = match.group(1).lower()
        if ext in KNOWN_DOC_EXT:
            return ext
    return ""


def is_private_window(title: str) -> bool:
    lowered = (title or "").lower()
    return any(marker in lowered for marker in PRIVATE_MARKERS)


def host_of(url: str) -> str:
    """Hôte d'une adresse (« https://vault.bitwarden.com/#/ » ou simplement « vault.bitwarden.com »)."""
    value = (url or "").strip().lower()
    if "://" in value:
        value = value.split("://", 1)[1]
    value = value.split("/", 1)[0].split("?", 1)[0].split("#", 1)[0]
    value = value.rsplit("@", 1)[-1]
    if value.startswith("["):  # IPv6
        return value.split("]", 1)[0] + "]"
    return value.split(":", 1)[0].rstrip(".")


def is_password_host(url: str) -> bool:
    host = host_of(url)
    return bool(host) and any(host == h or host.endswith("." + h) for h in PASSWORD_HOSTS)


def is_password_page(title: str, url: str = "") -> bool:
    hay = f"{title} {url}".lower()
    if any(marker in hay for marker in PASSWORD_PAGE_MARKERS):
        return True
    low = (url or "").strip().lower()
    return low.startswith(EXTENSION_SCHEMES) or is_password_host(low)


def is_workprint(exe: str, title: str = "", url: str = "", port: int = 0) -> bool:
    """Vrai pour Workprint lui-même et pour son tableau de bord ouvert dans un navigateur."""
    if (exe or "").lower() in SELF_APPS:
        return True
    hay = f"{title} {url}".lower()
    if SELF_HOST in hay or (port and f"127.0.0.1:{port}" in hay):
        return True
    # « Accueil · Workprint », suivi dans un navigateur de « - Google Chrome », « - Microsoft Edge »…
    return SELF_TITLE_SUFFIX in (title or "").lower()


def never_record(exe: str, title: str, url: str = "") -> bool:
    """Vrai pour une fenêtre dont rien ne doit être noté (ni temps, ni frappe, ni copie)."""
    return (exe or "").lower() in ALWAYS_PRIVATE_APPS or is_private_window(title) or is_password_page(title, url)


def private_name(name: str, title: str) -> bool:
    """Le nom accessible d'une fenêtre Chromium signale-t-il la navigation privée ?

    Le nom reprend le titre de la page puis ce qu'ajoute le navigateur (« (Incognito) »,
    « InPrivate »…) : on ne cherche les marqueurs que dans cet ajout, pour qu'une page
    intitulée « Private equity » ne soit pas prise pour une fenêtre privée.
    """
    name, title = name or "", title or ""
    rest = name.replace(title, " ", 1) if title and title in name else name
    return bool(PRIVATE_NAME_RE.search(rest))


class PrivateWindows:
    """Décide si une fenêtre de navigateur est privée, avec un cache par (hwnd, titre).

    Pour un navigateur Chromium dont on ne peut pas lire le nom accessible, la fenêtre est
    considérée comme privée : rien n'est noté plutôt que risquer de noter une navigation privée.
    """

    MAX_CACHE = 500

    def __init__(self, read_name=None):
        self._read_name = read_name  # hwnd -> str | None (UI Automation) ; injectable pour les tests
        self._cache: dict[tuple[int, str], bool] = {}
        self._warned = False
        self._lock = threading.Lock()

    def _name(self, hwnd: int) -> str | None:
        if self._read_name is not None:
            return self._read_name(hwnd)
        from . import uia

        return uia.window_name(hwnd)

    def is_private(self, hwnd: int, exe: str, title: str) -> bool:
        if is_private_window(title):
            return True
        if (exe or "").lower() not in CHROMIUM:
            return False
        key = (hwnd, title or "")
        with self._lock:
            cached = self._cache.get(key)
        if cached is not None:
            return cached
        name = self._name(hwnd) if hwnd else None
        if name is None:  # inconnu : on ferme (pas mis en cache, on réessaiera)
            if not self._warned:
                self._warned = True
                log.warning("navigation privée indéterminable pour %s : fenêtre ignorée", exe)
            return True
        private = private_name(name, title)
        with self._lock:
            if len(self._cache) > self.MAX_CACHE:
                self._cache.clear()
            self._cache[key] = private
        return private


PRIVATE = PrivateWindows()

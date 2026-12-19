"""Minimisation des données, appliquée sur le poste AVANT tout envoi."""

from __future__ import annotations

import hashlib
import hmac
import re

# Applications dont le titre de fenêtre n'est jamais conservé.
ALWAYS_PRIVATE_APPS = {
    "keepass.exe",
    "keepassxc.exe",
    "1password.exe",
    "bitwarden.exe",
    "dashlane.exe",
    "lockapp.exe",
    "logonui.exe",
    "consent.exe",
    "credentialuibroker.exe",
}
# Marqueurs de navigation privée : le titre est supprimé.
PRIVATE_MARKERS = ("inprivate", "navigation privée", "incognito", "private browsing", "fenêtre privée")

DOC_EXT_RE = re.compile(r"\.([a-z0-9]{2,5})\b", re.I)
KNOWN_DOC_EXT = {
    "xlsx",
    "xls",
    "xlsm",
    "csv",
    "docx",
    "doc",
    "pdf",
    "pptx",
    "ppt",
    "odt",
    "ods",
    "txt",
    "msg",
    "eml",
    "xml",
    "json",
    "png",
    "jpg",
    "jpeg",
    "dwg",
    "zip",
    "rtf",
    "html",
    "sql",
    "py",
}

_REDACTIONS = [
    (re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
    (re.compile(r"https?://\S+"), "[url]"),
    (re.compile(r"\b(?:\+33|0)\s?[1-9](?:[\s.-]?\d{2}){4}\b"), "[tel]"),
    (re.compile(r"\bFR\d{2}[ \d]{10,30}\b", re.I), "[iban]"),
    (re.compile(r"\d[\d\s./-]{3,}\d"), "[n]"),  # numéros de facture, montants, dates
    (re.compile(r"[A-Za-z]:\\[^\s]*|\\\\[^\s]*"), "[chemin]"),
]


def doc_extension(title: str) -> str:
    for match in DOC_EXT_RE.finditer(title or ""):
        ext = match.group(1).lower()
        if ext in KNOWN_DOC_EXT:
            return ext
    return ""


def redact(title: str) -> str:
    out = title
    for pattern, repl in _REDACTIONS:
        out = pattern.sub(repl, out)
    return out[:200]


def filter_title(title: str, exe: str, mode: str, excluded: set[str]) -> str:
    """Applique le niveau de détail choisi : full | redacted | none."""
    exe = (exe or "").lower()
    if not title or mode == "none" or exe in ALWAYS_PRIVATE_APPS or exe in excluded:
        return ""
    lowered = title.lower()
    if any(marker in lowered for marker in PRIVATE_MARKERS):
        return ""
    if mode == "full":
        return title[:300]
    return redact(title)


def pseudonym(salt: str, value: str) -> str:
    """Identifiant stable et non réversible sans le sel du serveur."""
    digest = hmac.new(salt.encode(), value.lower().encode(), hashlib.sha256).hexdigest()
    return digest[:24]

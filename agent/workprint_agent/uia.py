"""UI Automation, une instance par thread (COM l'exige)."""

from __future__ import annotations

import logging
import threading
import time
from urllib.parse import urlsplit

log = logging.getLogger("workprint.uia")
_local = threading.local()

UIA_EDIT = 50004
UIA_DOCUMENT = 50030
UIA_VALUE_PATTERN = 10002
TREE_SCOPE_CHILDREN = 2
URL_SEARCH_MAX_NODES = 400  # barre d'outils seulement : le contenu de la page n'est jamais parcouru
URL_SEARCH_MAX_DEPTH = 12
INTERNAL_SCHEMES = ("chrome://", "edge://", "brave://", "opera://", "vivaldi://", "about:")


RETRY_S = 60  # UI Automation indisponible : nouvel essai au bout d'une minute


def get():
    """(module, IUIAutomation) pour le thread courant, ou (None, None) si indisponible."""
    cached = getattr(_local, "uia", None)
    if cached is not None and (cached[1] is not None or time.monotonic() - _local.failed_at < RETRY_S):
        return cached
    try:
        import comtypes
        import comtypes.client

        if not getattr(_local, "com", False):
            comtypes.CoInitialize()
            _local.com = True
        mod = comtypes.client.GetModule("UIAutomationCore.dll")
        _local.uia = (mod, comtypes.client.CreateObject(mod.CUIAutomation, interface=mod.IUIAutomation))
    except Exception:
        if cached is None:
            log.warning("UI Automation indisponible dans %s", threading.current_thread().name)
        _local.uia, _local.failed_at = (None, None), time.monotonic()
    return _local.uia


def release() -> None:
    """Libère UI Automation et COM pour le thread courant (threads de courte durée : captures)."""
    _local.__dict__.pop("uia", None)
    _local.__dict__.pop("bars", None)
    if _local.__dict__.pop("com", False):
        try:
            import gc

            import comtypes

            gc.collect()  # les objets COM du thread sont libérés avant CoUninitialize
            comtypes.CoUninitialize()
        except Exception:
            log.debug("CoUninitialize impossible", exc_info=True)


# Champs où un terminal reçoit la frappe (xterm.js dans VS Code, Cursor, Tabby, Hyper…) : pas du texte.
TERMINAL_CLASS_MARKERS = ("xterm", "terminal")


def focused_field(require_value: bool = False) -> str | None:
    """Nature du champ qui a le focus, lue à chaque touche, sans cache.

    « password » : champ de mot de passe ; « text » : champ de saisie ou document vérifié (type
    Edit ou Document, pas un terminal) ; « other » : tout le reste ; None : illisible.
    `require_value` exige en plus que le champ expose sa valeur (éditeurs de code).
    """
    mod, uia = get()
    if uia is None:
        return None
    try:
        element = uia.GetFocusedElement()
        if element.CurrentIsPassword:
            return "password"
        if element.CurrentControlType not in (UIA_EDIT, UIA_DOCUMENT):
            return "other"
        cls = (element.CurrentClassName or "").lower()
        if any(marker in cls for marker in TERMINAL_CLASS_MARKERS):
            return "other"
        if require_value and not element.GetCurrentPattern(UIA_VALUE_PATTERN):
            return "other"
        return "text"
    except Exception:
        return None


def focused_is_password() -> bool | None:
    """Vrai si le champ qui a le focus est un mot de passe ; None si on ne sait pas."""
    field = focused_field()
    return None if field is None else field == "password"


def window_name(hwnd: int) -> str | None:
    """Nom accessible d'une fenêtre (Chromium y signale la navigation privée) ; None si illisible."""
    _, uia = get()
    if uia is None or not hwnd:
        return None
    try:
        return uia.ElementFromHandle(hwnd).CurrentName or ""
    except Exception:
        return None


def clean_url(value: str) -> str:
    """Adresse sans paramètres ni ancre (schéma, hôte et chemin seulement)."""
    value = (value or "").strip()
    if not value or " " in value:
        return ""  # recherche en cours de saisie, pas une adresse
    low = value.lower()
    if low.startswith(INTERNAL_SCHEMES):
        return value.split("?", 1)[0].split("#", 1)[0]
    if "." not in value:
        return ""
    if "://" not in value:
        value = "https://" + value
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        if parts.port:
            host = f"{host}:{parts.port}"
    except ValueError:
        return ""
    if not host:
        return ""
    return f"{parts.scheme}://{host}{parts.path}"


def _find_address_bar(uia, root):
    """Premier champ de saisie trouvé en largeur, sans jamais descendre dans la page (Document)."""
    true_cond = uia.CreateTrueCondition()
    queue = [(root, 0)]
    seen = 0
    while queue and seen < URL_SEARCH_MAX_NODES:
        element, depth = queue.pop(0)
        children = element.FindAll(TREE_SCOPE_CHILDREN, true_cond)
        for i in range(children.Length if children else 0):
            child = children.GetElement(i)
            seen += 1
            ctype = child.CurrentControlType
            if ctype == UIA_EDIT:
                return child
            if ctype != UIA_DOCUMENT and depth + 1 < URL_SEARCH_MAX_DEPTH:
                queue.append((child, depth + 1))
    return None


def browser_url(hwnd: int) -> str:
    """Adresse affichée dans la barre d'un navigateur (Chrome, Edge, Brave, Firefox…).

    Le champ d'adresse trouvé est gardé par fenêtre (et par thread, COM l'exige) : les lectures
    suivantes ne coûtent qu'un appel.
    """
    mod, uia = get()
    if uia is None or not hwnd:
        return ""
    bars = getattr(_local, "bars", None)
    if bars is None:
        bars = _local.bars = {}
    cached = bars.get(hwnd)
    if cached is not None:
        value = _read_value(mod, cached)
        if value is not None:
            return clean_url(value)
        bars.pop(hwnd, None)  # élément disparu : on cherche à nouveau
    try:
        edit = _find_address_bar(uia, uia.ElementFromHandle(hwnd))
    except Exception:
        return ""
    if edit is None:
        return ""
    if len(bars) > 50:
        bars.clear()
    bars[hwnd] = edit
    return clean_url(_read_value(mod, edit) or "")


def _read_value(mod, edit) -> str | None:
    """Valeur du champ, "" pour un champ de mot de passe, None si l'élément est illisible."""
    try:
        if edit.CurrentIsPassword:
            return ""
        pattern = edit.GetCurrentPattern(UIA_VALUE_PATTERN)
        return pattern.QueryInterface(mod.IUIAutomationValuePattern).CurrentValue or ""
    except Exception:
        return None

"""Boutons cliqués (dès le niveau Détaillé), via UI Automation.

Pour chaque clic (bouton principal de la souris), on note QUEL élément d'interface a été cliqué : son type (bouton, onglet,
menu…) et, pour les seuls éléments de commande, son libellé (« Valider », « Nouvelle écriture »).
La valeur d'un champ, le texte d'un document ou le contenu d'une liste ne sont jamais lus.
Un clic sur « Coller » compte comme un collage.

Les protections sont vérifiées sur la fenêtre cliquée elle-même (pas seulement sur la fenêtre
active) : rien n'est noté dans une fenêtre privée ou un logiciel exclu, et un libellé qui reprend
un site exclu, une page privée ou un chemin de fichier n'est pas gardé.

L'état du bouton principal (le droit si les boutons sont inversés) est lu par sondage
(GetAsyncKeyState), puis l'élément sous le curseur est interrogé via UI Automation.
"""

from __future__ import annotations

import ctypes
import logging
import re
import threading
import time

from . import uia

log = logging.getLogger("workprint.clicks")
CONTROL_TYPES = {
    50000: "Bouton",
    50001: "Calendrier",
    50002: "Case à cocher",
    50003: "Liste déroulante",
    50004: "Champ",
    50005: "Lien",
    50006: "Image",
    50007: "Élément de liste",
    50008: "Liste",
    50009: "Menu",
    50010: "Barre de menus",
    50011: "Élément de menu",
    50013: "Bouton radio",
    50014: "Barre de défilement",
    50018: "Onglets",
    50019: "Onglet",
    50020: "Texte",
    50021: "Barre d'outils",
    50023: "Arborescence",
    50024: "Nœud",
    50025: "Personnalisé",
    50026: "Groupe",
    50028: "Grille",
    50029: "Cellule / ligne",
    50030: "Document",
    50031: "Bouton partagé",
    50032: "Fenêtre",
    50033: "Volet",
    50034: "En-tête",
    50035: "Colonne",
    50036: "Tableau",
    50037: "Barre de titre",
}
# Types dont le libellé décrit une commande (et non du contenu métier) : libellé conservé.
NAMED_TYPES = {50000, 50002, 50003, 50011, 50013, 50019, 50031, 50035}
AUTOMATION_ID_RE = re.compile(r"^[A-Za-z][\w.-]{1,40}$")
# Libellé qui ressemble à un chemin ou à un nom de fichier (liste des fichiers récents…) : jamais gardé.
PATH_RE = re.compile(r"[A-Za-z]:[\\/]|\\\\|/[^/\s]+/|\.[A-Za-z0-9]{2,5}$")
VK_LBUTTON, VK_RBUTTON = 0x01, 0x02
POLL_S = 0.025
SWAP_CHECK_S = 5.0

PASTE_NAMES = {"coller", "paste", "coller la valeur", "coller les valeurs"}
PASTE_SUFFIX_RE = re.compile(r"\s*\((ctrl|ctrl\.)\s*\+\s*v\)$")


def paste_name(name: str) -> bool:
    """« Coller », « &Coller\tCtrl+V », « Coller (Ctrl+V) »… : un clic qui colle."""
    label = (name or "").split("\t", 1)[0].replace("&", "").strip().lower()
    return PASTE_SUFFIX_RE.sub("", label) in PASTE_NAMES


def describe_element(element) -> tuple[str, str, str, int]:
    """(type, libellé, automation_id, pid) d'un élément UIA."""
    type_id = int(element.CurrentControlType)
    control = CONTROL_TYPES.get(type_id, "Autre")
    name = auto_id = ""
    if type_id in NAMED_TYPES and not element.CurrentIsPassword:
        name = (element.CurrentName or "").strip()[:80]
        aid = (element.CurrentAutomationId or "").strip()
        auto_id = aid if AUTOMATION_ID_RE.match(aid) else ""
    return control, name, auto_id, int(element.CurrentProcessId)


def private_titles() -> list[str]:
    """Titres des fenêtres privées ouvertes (navigateurs) : un libellé qui les reprend n'est pas gardé."""
    from . import win32
    from .privacy import BROWSERS, PRIVATE

    found, names = [], {}
    for hwnd, pid, title in win32.top_windows():
        exe = names.get(pid)
        if exe is None:
            exe = names[pid] = win32.process_name(pid)
        if exe in BROWSERS and PRIVATE.is_private(hwnd, exe, title):
            found.append(title)
    return found


def name_leaks(name: str, titles: list[str]) -> bool:
    """Le libellé reprend-il le titre d'une fenêtre privée (ou la page qu'elle affiche) ?"""
    low = name.lower()
    for title in titles:
        page = title.rsplit(" - ", 1)[0].strip().lower()
        if low in title.lower() or (len(page) >= 4 and page in low):
            return True
    return False


class ClickCollector(threading.Thread):
    """`agent` fournit : collecting(), level(), window(), allowed(), emit(event), on_paste(app, t),
    on_click(t)."""

    def __init__(self, agent):
        super().__init__(name="clicks", daemon=True)
        self.agent = agent
        self.stop_event = threading.Event()
        self.user32 = None  # remplaçable dans les tests

    @staticmethod
    def primary_button() -> int:
        """Bouton principal : le gauche, ou le droit si les boutons sont inversés (gauchers)."""
        from . import win32

        return VK_RBUTTON if win32.mouse_buttons_swapped() else VK_LBUTTON

    def _click(self, auto, mod, x: int, y: int, ts: float) -> None:
        """Décrit le clic, après avoir vérifié les protections sur la fenêtre cliquée elle-même (qui
        n'est pas forcément celle au premier plan)."""
        from . import win32
        from .collectors import stamp

        root = win32.window_at(x, y)
        fg_hwnd, fg_exe, fg_allowed = self.agent.window()
        element = auto.ElementFromPoint(mod.tagPOINT(x, y))
        control, name, auto_id, pid = describe_element(element)
        app = win32.process_name(pid)  # relu à chaque clic : un numéro de processus peut être réutilisé
        title = win32.window_title(root) if root else ""
        root_app = win32.process_name(win32.window_pid(root)) if root else app
        if root and root == fg_hwnd:
            # fenêtre active : la décision de la collecte tient compte de l'adresse du site
            if not fg_allowed:
                return
        elif not self.agent.allowed(root_app, title, "", root):
            return
        if not self.agent.allowed(app, title, "", root):
            return
        if name and (
            not self.agent.allowed(app, name, "")  # libellé qui signale une page privée, un site exclu…
            or PATH_RE.search(name)
            or name_leaks(name, private_titles())
        ):
            name = auto_id = ""
        if paste_name(name):
            self.agent.on_paste(app, ts)
        self.agent.emit(
            {
                "type": "click",
                "ts": stamp(ts),
                "app": app,
                "control": control,
                "name": name,
                "automation_id": auto_id,
            }
        )

    def run(self) -> None:
        try:
            self._loop()
        except Exception:
            log.exception("collecte des clics arrêtée")

    def _loop(self) -> None:
        from . import win32

        mod, auto = uia.get()
        if auto is None:
            log.warning("UI Automation indisponible : boutons cliqués non notés")
        user32 = self.user32 or ctypes.windll.user32
        pressed = False
        button, checked = VK_LBUTTON, -SWAP_CHECK_S
        while not self.stop_event.wait(POLL_S):
            try:
                now = time.monotonic()
                if now - checked >= SWAP_CHECK_S:  # relu régulièrement : le réglage peut changer
                    button, checked = self.primary_button(), now
                down = bool(user32.GetAsyncKeyState(button) & 0x8000)
                if down and not pressed and self.agent.collecting():
                    ts = time.time()
                    self.agent.on_click(ts)  # un clic termine la rafale de frappe en cours
                    if auto is None:
                        mod, auto = uia.get()  # nouvel essai (au plus une fois par minute)
                    if auto is not None and self.agent.level() != "essential":
                        pos = win32.cursor_pos()
                        if pos:
                            try:
                                self._click(auto, mod, pos[0], pos[1], ts)
                            except Exception as exc:  # élément disparu, accès refusé (fenêtre admin)…
                                log.debug("clic non décrit : %s", exc)
                pressed = down
            except Exception:
                log.exception("clic non traité")

    def stop(self) -> None:
        self.stop_event.set()

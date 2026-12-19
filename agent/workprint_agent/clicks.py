"""Capture des clics (option `collect_clicks`) via UI Automation.

Pour chaque clic gauche, on enregistre QUEL élément d'interface a été cliqué :
son type (bouton, onglet, menu…) et, pour les seuls éléments de commande, son libellé
(« Valider », « Nouvelle écriture »). On ne lit jamais la valeur d'un champ, le texte
d'un document, ni le contenu d'une liste : pour ces éléments seul le type est conservé.

Aucun hook système n'est installé : l'état du bouton gauche est lu par sondage
(GetAsyncKeyState), puis l'élément sous le curseur est interrogé via UI Automation.
"""

from __future__ import annotations

import ctypes
import logging
import os
import re
import threading
import time
from ctypes import wintypes

from . import privacy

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
VK_LBUTTON = 0x01
POLL_S = 0.025


class POINT(ctypes.Structure):
    _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]


def describe_element(element, title_mode: str) -> tuple[str, str, str, int]:
    """(type, libellé, automation_id, pid) d'un élément UIA, après minimisation."""
    type_id = int(element.CurrentControlType)
    control = CONTROL_TYPES.get(type_id, "Autre")
    name = auto_id = ""
    if type_id in NAMED_TYPES and title_mode != "none":
        raw = (element.CurrentName or "").strip()
        name = privacy.redact(raw)[:60]
        aid = (element.CurrentAutomationId or "").strip()
        auto_id = aid if AUTOMATION_ID_RE.match(aid) else ""
    return control, name, auto_id, int(element.CurrentProcessId)


class ClickCollector(threading.Thread):
    def __init__(self, policy, emit, is_running):
        super().__init__(name="clicks", daemon=True)
        self.policy = policy
        self.emit = emit
        self.is_running = is_running
        self.excluded = {a.lower() for a in policy.excluded_apps} | privacy.ALWAYS_PRIVATE_APPS
        self.stop_event = threading.Event()
        self._proc_names: dict[int, str] = {}

    def _process_name(self, pid: int) -> str:
        name = self._proc_names.get(pid)
        if name is None:
            from . import win32

            name = os.path.basename(win32.process_path(pid)).lower() or "inconnu"
            if len(self._proc_names) > 500:
                self._proc_names.clear()
            self._proc_names[pid] = name
        return name

    def run(self) -> None:
        try:
            import comtypes
            import comtypes.client

            comtypes.CoInitialize()
            uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
            uia = comtypes.client.CreateObject(uia_mod.CUIAutomation, interface=uia_mod.IUIAutomation)
        except Exception:
            log.exception("UI Automation indisponible : capture des clics désactivée")
            return
        user32 = ctypes.windll.user32
        pressed = False
        while not self.stop_event.wait(POLL_S):
            down = bool(user32.GetAsyncKeyState(VK_LBUTTON) & 0x8000)
            if down and not pressed and self.is_running():
                pt = POINT()
                user32.GetCursorPos(ctypes.byref(pt))
                ts = time.time()
                try:
                    from .collectors import iso

                    element = uia.ElementFromPoint(uia_mod.tagPOINT(pt.x, pt.y))
                    control, name, auto_id, pid = describe_element(element, self.policy.title_mode)
                    app = self._process_name(pid)
                    if app not in self.excluded:
                        self.emit(
                            {
                                "type": "click",
                                "ts": iso(ts),
                                "app": app,
                                "control": control,
                                "name": name,
                                "automation_id": auto_id,
                            }
                        )
                except Exception as exc:  # élément disparu, accès refusé (fenêtre admin)…
                    log.debug("clic non décrit : %s", exc)
            pressed = down

    def stop(self) -> None:
        self.stop_event.set()

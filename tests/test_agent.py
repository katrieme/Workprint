"""Tests de l'agent Windows : protections du clavier, des clics et des copies, découpage du temps,
effacement, icône, arrêt.

Aucun hook clavier n'est posé, le presse-papiers n'est jamais lu, aucune capture n'est prise et
Workprint n'est jamais lancé : les touches, fenêtres, horloges et appels Windows sont simulés.
"""

import ctypes
import logging
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "agent")]

pytestmark = pytest.mark.skipif(sys.platform != "win32", reason="agent Windows")

if sys.platform == "win32":
    from workprint_agent import clicks, collectors, keyboard, privacy, uia, win32  # noqa: E402
    from workprint_server.config import Audit  # noqa: E402

NO = (False, False, False, False, False)
SHIFT = (True, False, False, False, False)
CTRL = (False, True, False, False, False)
ALT = (False, False, True, False, False)
WIN = (False, False, False, False, True)
TAB, ENTER, BACK = 0x09, 0x0D, 0x08
FIELD = {True: "password", False: "text", None: None}


# -- clavier -----------------------------------------------------------------------------------
class KeyAgent:
    def __init__(self, level="complete", allowed=True, hwnd=0, app="divalto.exe"):
        self.events, self.pastes = [], []
        self._level, self._allowed, self.hwnd, self.app = level, allowed, hwnd, app

    def collecting(self):
        return True

    def level(self):
        return self._level

    def window(self):
        return self.hwnd, self.app, self._allowed

    def emit(self, ev):
        self.events.append(ev)

    def on_paste(self, app, t):
        self.pastes.append(app)


def fields(monkeypatch, password=False):
    """Champ qui a le focus : True (mot de passe), False (champ de saisie vérifié), None (illisible),
    une valeur de uia.focused_field, ou une liste (une valeur par touche)."""
    if isinstance(password, list):
        checks = [FIELD.get(p, p) for p in password]
        default = "text"
    else:
        checks, default = [], FIELD.get(password, password)
    seen = []

    def focused_field(require_value=False):
        seen.append(require_value)
        return checks.pop(0) if checks else default

    monkeypatch.setattr(uia, "focused_field", focused_field)
    return seen


def collector(monkeypatch, agent, window_class="Edit"):
    monkeypatch.setattr(win32, "window_class", lambda hwnd: window_class)
    k = keyboard.KeyboardCollector(agent)
    monkeypatch.setattr(k, "_translate", lambda u, vk, scan, mods, hwnd: (1, chr(vk).lower()))
    return k


def typing(monkeypatch, agent, keys, password=False, window_class="Edit"):
    """Tape `keys` : (vk, mods) ou un caractère, chacune traitée aussitôt (pas de retard)."""
    fields(monkeypatch, password)
    k = collector(monkeypatch, agent, window_class)
    t = 1000.0
    for key in keys:
        vk, mods = (ord(key.upper()), NO) if isinstance(key, str) else key
        k.clock = lambda t=t: t
        k._handle(None, t, vk, 0, mods)
        t += 0.1
    k._close()
    return agent.events


def test_password_typed_after_tab_is_neither_counted_nor_kept(monkeypatch):
    # « user », Tab, puis le mot de passe : le champ change de nature au milieu de la rafale
    checks = [False] * 5 + [True] * 6
    events = typing(monkeypatch, KeyAgent(), [*"user", (TAB, NO), *"secret"], password=checks)
    assert len(events) == 1
    assert events[0]["keys"] == 5  # u s e r Tab ; aucune touche du mot de passe
    assert events[0]["text"] == ""  # le texte de toute la rafale est abandonné
    assert "secret" not in str(events)


def test_tab_stays_inside_the_burst(monkeypatch):
    events = typing(monkeypatch, KeyAgent(), [*"fr76", (TAB, NO), *"3000"])
    assert [e["text"] for e in events] == ["fr76\t3000"]


def test_unknown_field_drops_the_whole_text(monkeypatch):
    events = typing(monkeypatch, KeyAgent(), [*"abcd"], password=[False, False, None, False])
    assert [(e["keys"], e["text"]) for e in events] == [(4, "")]


def test_text_is_kept_only_in_a_verified_edit_or_document(monkeypatch):
    for field in ("other", None):  # liste, bouton, terminal xterm.js… ou champ illisible
        events = typing(monkeypatch, KeyAgent(), [*"abc"], password=field)
        assert [(e["keys"], e["text"]) for e in events] == [(3, "")]
    assert typing(monkeypatch, KeyAgent(), [*"abc"], password="text")[0]["text"] == "abc"
    # éditeur de code : le champ doit en plus exposer sa valeur (jamais le terminal intégré)
    seen = fields(monkeypatch, "text")
    k = collector(monkeypatch, KeyAgent(app="code.exe"))
    k.clock = lambda: 1000.0
    k._handle(None, 1000.0, ord("A"), 0, NO)
    assert seen == [True]


def test_focused_field_reads_the_control_type(monkeypatch):
    class Element:
        def __init__(self, ctype, cls="", password=False, value=True):
            self.CurrentControlType, self.CurrentClassName = ctype, cls
            self.CurrentIsPassword, self.value = password, value

        def GetCurrentPattern(self, pattern):  # noqa: N802 (nom UI Automation)
            return object() if self.value else None

    class Auto:
        element = None

        def GetFocusedElement(self):  # noqa: N802
            if self.element is None:
                raise OSError("illisible")
            return self.element

    auto = Auto()
    monkeypatch.setattr(uia, "get", lambda: (None, auto))
    cases = [
        (Element(uia.UIA_EDIT), "text"),
        (Element(uia.UIA_DOCUMENT), "text"),
        (Element(uia.UIA_EDIT, password=True), "password"),
        (Element(50008), "other"),  # liste
        (Element(uia.UIA_EDIT, "xterm-helper-textarea"), "other"),  # terminal intégré de VS Code
        (None, None),
    ]
    for element, expected in cases:
        auto.element = element
        assert uia.focused_field() == expected
    auto.element = Element(uia.UIA_EDIT, value=False)
    assert uia.focused_field(require_value=True) == "other"
    assert uia.focused_is_password() is False


def test_late_key_keeps_counts_but_no_text(monkeypatch):
    fields(monkeypatch, False)
    agent = KeyAgent()
    k = collector(monkeypatch, agent)
    for i, ch in enumerate("abcd"):
        t = 1000 + i * 0.1
        k.clock = lambda t=t, i=i: t + (0.5 if i == 2 else 0.01)  # 3e touche traitée 0,5 s trop tard
        k._handle(None, t, ord(ch.upper()), 0, NO)
    k._close()
    assert [(e["keys"], e["text"]) for e in agent.events] == [(4, "")]


def test_key_typed_in_another_window_is_neither_counted_nor_read(monkeypatch):
    fields(monkeypatch, False)
    agent = KeyAgent(hwnd=10)
    k = collector(monkeypatch, agent)
    k.clock = lambda: 1000.0
    k._handle(None, 1000.0, ord("A"), 0, NO, 10)
    k._handle(None, 1000.0, ord("B"), 0, NO, 99)  # tapée dans une autre fenêtre (mot de passe ?)
    k._handle(None, 1000.0, ord("C"), 0, NO, 10)
    k._close()
    assert [(e["keys"], e["text"]) for e in agent.events] == [(2, "")]


@pytest.mark.parametrize(
    "app, window_class",
    [
        ("powershell.exe", "ConsoleWindowClass"),
        ("windowsterminal.exe", "Edit"),
        ("mstsc.exe", "Edit"),
        ("anydesk.exe", "Edit"),
        ("vmware-remotemks.exe", "Edit"),
        ("virtualboxvm.exe", "Edit"),
        ("mobaxterm.exe", "Edit"),
        ("conemu64.exe", "VirtualConsoleClass"),
        ("idea64.exe", "SunAwtFrame"),  # JetBrains (Java)
        ("javaw.exe", "SunAwtDialog"),
    ],
)
def test_console_remote_and_java_text_is_never_kept(monkeypatch, app, window_class):
    events = typing(monkeypatch, KeyAgent(hwnd=1234, app=app), [*"dir"], window_class=window_class)
    assert [(e["keys"], e["text"]) for e in events] == [(3, "")]


def test_navigation_and_shortcuts_are_not_typing(monkeypatch):
    keys = [
        (0x25, NO), (0x28, NO), (0x24, NO), (0x23, NO), (0x21, NO),  # flèches, Début, Fin, Page préc.
        (0x74, NO), (0x1B, NO), (0x2D, NO), (0xAF, NO), (0xB3, NO),  # F5, Échap, Inser, volume, lecture
        (ord("R"), WIN), (TAB, ALT), (ord("S"), CTRL),  # Win+R, Alt+Tab, Ctrl+S
    ]  # fmt: skip
    assert typing(monkeypatch, KeyAgent(), keys) == []


def test_ctrl_backspace_and_ctrl_delete_are_deletions(monkeypatch):
    events = typing(monkeypatch, KeyAgent(), [*"ab", (0x20, NO), *"cd", (BACK, CTRL), (0x2E, CTRL)])
    assert events[0]["deletes"] == 2
    assert events[0]["text"] == "ab "


def test_dead_keys_compose_french_accents(monkeypatch):
    assert keyboard.compose("^", "e") == "ê"
    assert keyboard.compose("¨", "i") == "ï"
    assert keyboard.compose("`", "a") == "à"
    assert keyboard.compose("~", "n") == "ñ"
    assert keyboard.compose("^", " ") == "^"
    assert keyboard.compose("^", "q") == "^q"
    assert keyboard.compose("", "e") == "e"

    agent = KeyAgent()
    fields(monkeypatch, False)
    k = collector(monkeypatch, agent)
    out = iter([(1, "f"), (1, "o"), (1, "r"), (-1, "^"), (1, "e"), (1, "t")])
    monkeypatch.setattr(k, "_translate", lambda *a: next(out))
    for i, ch in enumerate("forxet"):
        k.clock = lambda i=i: 1000 + i * 0.1
        k._handle(None, 1000 + i * 0.1, ord(ch.upper()), 0, NO)
    k._close()
    assert agent.events[0]["text"] == "forêt"


def test_click_ends_the_burst(monkeypatch):
    agent = KeyAgent()
    fields(monkeypatch, False)
    k = collector(monkeypatch, agent)
    k.clock = lambda: 1001.0
    k._handle(None, 1001.0 - 0.1, ord("A"), 0, NO)
    k.on_click(1000.95)
    k._handle(None, 1001.0, ord("B"), 0, NO)
    k._close()
    assert [e["text"] for e in agent.events] == ["a", "b"]


def test_keyboard_counts_typing_and_pastes(monkeypatch):
    """Même scénario que dans test_workprint.py, sans dépendre de la disposition du clavier."""
    keys = [(0x41, NO), (0x42, NO), (BACK, NO), (0x43, NO), (0x56, CTRL)]  # a b ⌫ c Ctrl+V

    def run(agent, password):
        return typing(monkeypatch, agent, keys, password=password), agent

    events, agent = run(KeyAgent("detailed"), False)
    assert agent.pastes == ["divalto.exe"]
    assert [(e["keys"], e["deletes"], e["text"]) for e in events] == [(4, 1, "")]
    assert run(KeyAgent("complete"), False)[0][0]["text"] == "ac"
    assert run(KeyAgent("complete"), None)[0][0]["text"] == ""  # champ inconnu : pas de texte
    assert run(KeyAgent("complete"), True)[0] == []  # mot de passe : rien du tout
    assert run(KeyAgent("complete", allowed=False), False)[0] == []  # logiciel exclu


def test_paste_and_existing_protections(monkeypatch):
    agent = KeyAgent(level="detailed")
    events = typing(monkeypatch, agent, ["a", (ord("V"), CTRL), (0x2D, SHIFT)])
    assert agent.pastes == ["divalto.exe", "divalto.exe"]
    assert [(e["keys"], e["text"]) for e in events] == [(1, "")]
    assert typing(monkeypatch, KeyAgent(allowed=False), [*"abc"]) == []
    assert typing(monkeypatch, KeyAgent(), [*"abc"], password=True) == []


def test_burst_of_a_window_that_becomes_excluded_is_dropped(monkeypatch):
    agent = KeyAgent(hwnd=7)
    fields(monkeypatch, False)
    k = collector(monkeypatch, agent)
    k.clock = lambda: 1000.0
    k._handle(None, 1000.0, ord("A"), 0, NO)
    agent._allowed = False  # site exclu depuis, dans la même fenêtre
    k._handle(None, 1000.1, ord("B"), 0, NO)
    k._close()
    assert agent.events == []


# -- navigation privée, gestionnaires de mots de passe, Workprint lui-même -------------------
def test_private_chromium_window_by_accessible_name():
    names = {1: "Gmail - Google Chrome (Incognito)", 2: "Gmail - Google Chrome", 3: None}
    pw = privacy.PrivateWindows(read_name=names.get)
    assert pw.is_private(1, "chrome.exe", "Gmail - Google Chrome")
    assert not pw.is_private(2, "chrome.exe", "Gmail - Google Chrome")
    assert pw.is_private(3, "msedge.exe", "Gmail - Microsoft Edge")  # illisible : on ferme
    assert not pw.is_private(3, "excel.exe", "Suivi.xlsx - Excel")  # pas un navigateur Chromium
    page = privacy.PrivateWindows(read_name=lambda h: "Private equity - Google Chrome")
    assert not page.is_private(4, "chrome.exe", "Private equity - Google Chrome")  # titre de page
    assert privacy.PrivateWindows(read_name=lambda h: "Accueil - InPrivate - Microsoft Edge").is_private(
        5, "msedge.exe", "Accueil - Microsoft Edge"
    )


def test_private_detection_fails_closed_when_uia_is_unavailable(monkeypatch):
    monkeypatch.setattr(uia, "window_name", lambda hwnd: None)
    assert privacy.PrivateWindows().is_private(42, "brave.exe", "Nouvel onglet - Brave")
    monkeypatch.setattr(uia, "window_name", lambda hwnd: "Nouvel onglet - Brave")
    assert not privacy.PrivateWindows().is_private(42, "brave.exe", "Nouvel onglet - Brave")


def test_password_managers_pages_and_workprint_are_never_recorded():
    for exe in ("lastpass.exe", "enpass.exe", "roboform.exe", "keeperpasswordmanager.exe", "protonpass.exe"):
        assert privacy.never_record(exe, "")
    for exe in ("keeweb.exe", "keepassx.exe", "pwsafe.exe", "buttercup.exe", "stpass.exe", "authy desktop.exe"):
        assert privacy.never_record(exe, "")
    assert privacy.never_record("chrome.exe", "Gestionnaire de mots de passe Google - Google Chrome")
    assert privacy.never_record("msedge.exe", "Portefeuille", "edge://wallet/passwords")
    assert privacy.is_workprint("workprint.exe")
    assert privacy.is_workprint("chrome.exe", "Accueil · Workprint - Google Chrome")
    assert privacy.is_workprint("chrome.exe", "", "http://127.0.0.1:8770/", port=8770)
    assert not privacy.is_workprint("chrome.exe", "Suivi - Google Chrome", "https://exemple.fr/")


@pytest.mark.parametrize(
    "title, url",
    [
        ("Coffres | Bitwarden Web vault - Google Chrome", ""),
        ("1Password - Microsoft Edge", ""),
        ("Mon coffre - Google Chrome", "https://vault.bitwarden.com/#/vault"),
        ("Accueil - Google Chrome", "https://my.1password.com/home"),
        ("Accueil - Google Chrome", "https://equipe.1password.eu/"),
        ("Coffre - Google Chrome", "https://lastpass.com/vault/"),
        ("Coffre - Google Chrome", "https://app.dashlane.com/"),
        ("Coffre - Google Chrome", "https://keepersecurity.com/vault/"),
        ("Coffre - Google Chrome", "https://app.nordpass.com/"),
        ("Coffre - Google Chrome", "https://pass.proton.me/"),
        ("Extension - Google Chrome", "chrome-extension://nngceckbapebfimnlniiiahkandclblb/popup.html"),
        ("Extension - Firefox", "moz-extension://1234/popup.html"),
        ("Extension - Microsoft Edge", "extension://abcd/index.html"),
        ("RoboForm - Google Chrome", ""),
        ("Proton Pass - Google Chrome", ""),
    ],
)
def test_password_managers_in_the_browser_are_never_recorded(title, url):
    assert privacy.never_record("chrome.exe", title, url)


def test_password_manager_hosts_match_whole_domains():
    assert privacy.never_record("chrome.exe", "", "vault.bitwarden.com")  # hôte seul (sites visités)
    assert privacy.is_password_host("eu.vault.keepersecurity.com")
    assert not privacy.is_password_host("notkeepersecurity.com")
    assert not privacy.never_record("chrome.exe", "Compta - Google Chrome", "https://proton.me/mail")
    assert privacy.host_of("https://user@Vault.Bitwarden.com:443/#/") == "vault.bitwarden.com"


def test_urls_lose_query_and_fragment():
    assert uia.clean_url("exemple.fr/compte?id=42&token=abc#haut") == "https://exemple.fr/compte"
    assert uia.clean_url("https://user:pw@banque.fr:8443/virement?montant=1") == "https://banque.fr:8443/virement"
    assert uia.clean_url("chrome://password-manager/passwords?q=x") == "chrome://password-manager/passwords"
    assert uia.clean_url("recherche en cours") == ""


def test_uia_failure_is_retried_after_a_minute(monkeypatch):
    import comtypes.client

    calls = []

    def broken(name):
        calls.append(name)
        raise OSError("indisponible")

    monkeypatch.setattr(comtypes.client, "GetModule", broken)
    results = []

    def work():  # un thread neuf : son cache UI Automation est vide
        results.append(uia.get())
        results.append(uia.get())  # échec gardé en mémoire : pas de nouvel essai
        uia._local.failed_at -= 61
        results.append(uia.get())  # une minute plus tard : nouvel essai
        uia.release()

    thread = threading.Thread(target=work)
    thread.start()
    thread.join()
    assert results == [(None, None)] * 3
    assert len(calls) == 2


# -- clics -------------------------------------------------------------------------------------
class ClickAgent:
    """Fenêtre active 10 (Excel) ; fenêtre 20 : Edge privé ; site « banque » exclu."""

    def __init__(self, fg=(10, "excel.exe", True)):
        self.fg, self.events, self.pastes = fg, [], []
        self.private = {20}

    def window(self):
        return self.fg

    def allowed(self, exe, title="", url="", hwnd=0):
        if privacy.never_record(exe, title, url) or hwnd in self.private:
            return False
        return "banque" not in f"{title} {url}".lower()

    def emit(self, ev):
        self.events.append(ev)

    def on_paste(self, app, t):
        self.pastes.append(app)


class Clickable:
    def __init__(self, name, pid=100, ctype=50000):
        self.CurrentControlType, self.CurrentName, self.CurrentProcessId = ctype, name, pid
        self.CurrentIsPassword, self.CurrentAutomationId = False, "btnOk"


def click(monkeypatch, agent, element, root=10, titles=None, private_titles=()):
    titles = titles or {10: "Suivi.xlsx - Excel", 20: "Ma banque - Microsoft Edge", 30: "Compta - Google Chrome"}
    pids = {10: 100, 20: 200, 30: 300}
    exes = {100: "excel.exe", 200: "msedge.exe", 300: "chrome.exe"}
    monkeypatch.setattr(win32, "window_at", lambda x, y: root)
    monkeypatch.setattr(win32, "window_title", lambda hwnd: titles.get(hwnd, ""))
    monkeypatch.setattr(win32, "window_pid", lambda hwnd: pids.get(hwnd, 0))
    monkeypatch.setattr(win32, "process_name", lambda pid: exes.get(pid, "inconnu"))
    monkeypatch.setattr(clicks, "private_titles", lambda: list(private_titles))

    class Auto:
        @staticmethod
        def ElementFromPoint(pt):  # noqa: N802
            return element

    mod = type("Mod", (), {"tagPOINT": staticmethod(lambda x, y: (x, y))})
    clicks.ClickCollector(agent)._click(Auto(), mod, 5, 5, 1000.0)
    return agent.events


def test_click_in_the_active_window_is_described(monkeypatch):
    events = click(monkeypatch, ClickAgent(), Clickable("Valider"))
    assert [(e["app"], e["control"], e["name"], e["automation_id"]) for e in events] == [
        ("excel.exe", "Bouton", "Valider", "btnOk")
    ]


def test_click_in_a_private_or_excluded_background_window_is_not_recorded(monkeypatch):
    # la fenêtre active (Excel) est autorisée, mais le clic tombe dans une fenêtre Edge privée
    assert click(monkeypatch, ClickAgent(), Clickable("Valider", pid=200), root=20) == []
    # fenêtre Chrome en arrière-plan sur un site exclu (titre)
    titles = {30: "Ma Banque - Virements - Google Chrome"}
    assert click(monkeypatch, ClickAgent(), Clickable("Valider", pid=300), root=30, titles=titles) == []
    # fenêtre active refusée par la collecte (adresse d'un site exclu)
    assert click(monkeypatch, ClickAgent(fg=(10, "excel.exe", False)), Clickable("Valider")) == []


@pytest.mark.parametrize(
    "name",
    [
        "Ma banque - virement",  # site exclu
        "Nouvel onglet InPrivate",  # navigation privée
        r"C:\Users\moi\Documents\Salaires 2026.xlsx",  # chemin de fichier
        "Salaires 2026.xlsx",  # nom de fichier
        "Résultats d'analyse",  # reprend le titre d'une fenêtre privée
    ],
)
def test_sensitive_click_labels_are_not_kept(monkeypatch, name):
    events = click(monkeypatch, ClickAgent(), Clickable(name), private_titles=["Résultats d'analyse - Google Chrome"])
    assert [(e["name"], e["automation_id"]) for e in events] == [("", "")]


def test_paste_from_a_menu_is_counted_once(monkeypatch):
    agent = ClickAgent()
    for name in ("&Coller\tCtrl+V", "Coller (Ctrl+V)", "Copier"):
        click(monkeypatch, agent, Clickable(name, ctype=50011))
    assert agent.pastes == ["excel.exe", "excel.exe"]
    assert clicks.paste_name("Paste") and not clicks.paste_name("Collage spécial…")


def test_swapped_mouse_buttons_use_the_right_button(monkeypatch):
    monkeypatch.setattr(win32, "mouse_buttons_swapped", lambda: True)
    assert clicks.ClickCollector.primary_button() == clicks.VK_RBUTTON
    monkeypatch.setattr(uia, "get", lambda: (None, None))

    class User32:
        def __init__(self):
            self.n = 0

        def GetAsyncKeyState(self, vk):  # noqa: N802 : bouton droit enfoncé une fois sur deux
            self.n += 1
            return 0x8000 if vk == clicks.VK_RBUTTON and self.n % 2 else 0

    class Agent:
        clicks = 0

        def collecting(self):
            return True

        def level(self):
            return "essential"

        def on_click(self, t):
            Agent.clicks += 1

    c = clicks.ClickCollector(Agent())
    c.user32 = User32()
    thread = threading.Thread(target=c.run)
    thread.start()
    time.sleep(0.4)
    c.stop()
    thread.join()
    assert Agent.clicks >= 2  # les appuis sur le bouton droit (principal) sont des clics
    monkeypatch.setattr(win32, "mouse_buttons_swapped", lambda: False)
    assert clicks.ClickCollector.primary_button() == clicks.VK_LBUTTON


# -- fenêtre active, inactivité, veille, copies --------------------------------------------------
class Screen:
    """Horloge, fenêtres, dernière action et presse-papiers simulés."""

    def __init__(self, monkeypatch):
        self.now = 1000.0
        self.last_input = 1000.0
        self.fg = (10, 100, "Suivi.xlsx - Excel")
        self.paths = {
            100: r"C:\Office\excel.exe",
            200: r"C:\Divalto\divalto.exe",
            300: r"C:\KeePass\keepass.exe",
            400: r"C:\Edge\msedge.exe",
        }
        self.windows = {10: (100, "Suivi.xlsx - Excel")}  # hwnd -> (pid, titre) des fenêtres visibles
        self.seq = 1
        self.owner = (0, 0)
        for name, fn in {
            "session_locked": lambda: False,
            "idle_seconds": lambda: self.now - self.last_input,
            "foreground_window": lambda: self.fg,
            "process_path": lambda pid: self.paths.get(pid, ""),
            "process_name": lambda pid: Path(self.paths.get(pid, "inconnu")).name.lower(),
            "window_title": lambda hwnd: self.windows.get(hwnd, (0, ""))[1],
            "window_pid": lambda hwnd: self.windows.get(hwnd, (0, ""))[0],
            "root_window": lambda hwnd: hwnd,
            "is_window_visible": lambda hwnd: hwnd in self.windows,
            "file_description": lambda path: "",
            "exe_icon_png": lambda path: None,
            "clipboard_sequence": lambda: self.seq,
            "clipboard_private": lambda: False,
            "clipboard_owner": lambda: self.owner,
            "clipboard_text": lambda: "texte copié",
        }.items():
            monkeypatch.setattr(win32, name, fn, raising=False)
        monkeypatch.setattr(uia, "browser_url", lambda hwnd: "")
        monkeypatch.setattr(collectors, "private_browsers", lambda: set())


class ActivityAgent:
    def __init__(self, threshold=120):
        self.events, self.copies, self.threshold, self.last_private = [], [], threshold, 0.0
        self.published = None
        self.private_hwnds: set[int] = set()
        self.excluded: set[str] = set()
        self.db = self

    def has_icon(self):
        return set()

    def set_icon(self, exe, png):
        pass

    def emit(self, ev):
        self.events.append(ev)

    def level(self):
        return "complete"

    def idle_threshold(self):
        return self.threshold

    def allowed(self, exe, title="", url="", hwnd=0):
        if privacy.never_record(exe, title, url) or hwnd in self.private_hwnds:
            return False
        return exe not in self.excluded and not any(k in f"{title} {url}".lower() for k in self.excluded)

    def publish_window(self, *decision):
        self.published = decision

    def on_copy(self, app, t, text):
        self.copies.append((app, text))

    def of(self, kind):
        return [e for e in self.events if e["type"] == kind]


def run_seconds(screen, act, seconds, active=True):
    for _ in range(seconds):
        screen.now += 1
        if active:
            screen.last_input = screen.now
        act.sample(screen.now)


def test_sleep_gap_closes_the_segment_at_the_last_sample(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    run_seconds(screen, act, 10)  # dernier échantillon à 1010
    screen.now = screen.last_input = 5000.0  # réveil après la veille
    act.sample(screen.now)
    run_seconds(screen, act, 3)
    act.flush(screen.now)
    focus, idle = agent.of("focus"), agent.of("idle")
    assert (focus[0]["start"], focus[0]["end"]) == (1000.0, 1011.0)
    assert (idle[0]["start"], idle[0]["end"]) == (1011.0, 5000.0)
    assert all(isinstance(e["start"], float) for e in focus + idle)


def test_a_slow_pass_is_not_taken_for_a_sleep(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    run_seconds(screen, act, 5)
    act.awake(screen.now + 6)  # le reste du passage (sites visités, UI Automation) a pris 6 s
    screen.now += 7
    screen.last_input = screen.now
    act.sample(screen.now)
    act.flush(screen.now)
    assert agent.of("idle") == []
    assert [(f["start"], f["end"]) for f in agent.of("focus")] == [(1000.0, 1012.0)]


def test_idle_is_not_counted_twice(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent(threshold=120)
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    run_seconds(screen, act, 50)  # Excel actif jusqu'à 1050
    run_seconds(screen, act, 10, active=False)  # personne ne touche à rien
    screen.fg = (20, 200, "Saisie - Divalto")  # une fenêtre surgit à 1060 sans action
    run_seconds(screen, act, 130, active=False)  # inactivité détectée à 1170 (début : 1050)
    run_seconds(screen, act, 5)  # retour à 1195
    act.flush(screen.now)
    focus, idle = agent.of("focus"), agent.of("idle")
    assert [(f["app"], f["start"], f["end"]) for f in focus[:1]] == [("excel.exe", 1000.0, 1050.0)]
    assert all(f["end"] <= 1050.0 or f["start"] >= 1191.0 for f in focus)  # rien pendant l'inactivité
    assert (idle[0]["start"], idle[0]["end"]) == (1050.0, 1191.0)


def test_segment_closed_by_a_focus_change_is_kept_when_activity_follows(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    run_seconds(screen, act, 20)
    screen.fg = (20, 200, "Saisie - Divalto")
    run_seconds(screen, act, 20)
    focus = agent.of("focus")
    assert [(f["app"], f["start"], f["end"]) for f in focus] == [("excel.exe", 1000.0, 1021.0)]
    assert focus[0]["_title"] == "Suivi.xlsx - Excel"  # gardé en mémoire pour revérifier les exclusions


def test_copy_made_during_a_pause_is_not_recorded_on_resume(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    screen.seq = 2
    run_seconds(screen, act, 1)
    assert agent.copies == [("excel.exe", "texte copié")]
    act.reset(screen.now)  # pause
    screen.seq = 3  # copie pendant la pause
    screen.now += 600
    run_seconds(screen, act, 2)
    assert len(agent.copies) == 1
    screen.seq = 4
    run_seconds(screen, act, 1)
    assert len(agent.copies) == 2


def test_copy_is_attributed_to_the_clipboard_owner(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    screen.owner, screen.seq = (77, 200), 2  # copié dans Divalto (fenêtre cachée), Excel au premier plan
    run_seconds(screen, act, 1)
    screen.owner, screen.seq = (88, 300), 3  # copié dans KeePass : jamais noté
    run_seconds(screen, act, 1)
    monkeypatch.setattr(win32, "clipboard_private", lambda: True)
    screen.owner, screen.seq = (0, 0), 4  # copie marquée privée
    run_seconds(screen, act, 1)
    assert agent.copies == [("divalto.exe", "texte copié")]


def test_copy_from_a_private_window_is_dropped(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    # fenêtre Edge privée propriétaire de la copie, une fenêtre Edge normale au premier plan
    screen.windows.update({40: (400, "Compte - Microsoft Edge"), 41: (400, "Accueil - Microsoft Edge")})
    agent.private_hwnds = {40}
    screen.fg = (41, 400, "Accueil - Microsoft Edge")
    screen.owner, screen.seq = (40, 400), 2
    run_seconds(screen, act, 1)
    assert agent.copies == []
    # propriétaire introuvable (fenêtre cachée) alors qu'une fenêtre privée du navigateur est ouverte
    monkeypatch.setattr(collectors, "private_browsers", lambda: {"msedge.exe"})
    screen.owner, screen.seq = (99, 400), 3
    run_seconds(screen, act, 1)
    screen.owner, screen.seq = (0, 0), 4  # propriétaire inconnu, navigateur au premier plan
    run_seconds(screen, act, 1)
    assert agent.copies == []
    # la fenêtre propriétaire normale, elle, est notée
    screen.owner, screen.seq = (41, 400), 5
    run_seconds(screen, act, 1)
    assert agent.copies == [("msedge.exe", "texte copié")]


def test_copy_from_an_excluded_site_is_dropped(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    agent.excluded = {"banque"}
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    screen.windows[50] = (400, "Ma Banque - Microsoft Edge")
    screen.owner, screen.seq = (50, 400), 2
    run_seconds(screen, act, 1)
    assert agent.copies == []


def test_excluded_window_resets_the_clipboard(monkeypatch):
    screen, agent = Screen(monkeypatch), ActivityAgent()
    act = collectors.ActivityCollector(agent)
    act.sample(screen.now)
    screen.fg = (30, 300, "Base.kdbx - KeePass")
    screen.seq = 2
    run_seconds(screen, act, 2)
    screen.fg = (10, 100, "Suivi.xlsx - Excel")
    run_seconds(screen, act, 2)
    assert agent.copies == []
    assert agent.published[3] == "excel.exe" and agent.published[4] is True


def test_clipboard_text_reads_only_the_global_block(monkeypatch):
    """Lecture bornée par GlobalSize et coupée au premier caractère nul (presse-papiers simulé)."""
    buf = ctypes.create_unicode_buffer("abc\0secret-après", 40)
    for name, fn in {
        "IsClipboardFormatAvailable": lambda fmt: 1,
        "OpenClipboard": lambda hwnd: 1,
        "GetClipboardData": lambda fmt: 1,
        "CloseClipboard": lambda: 1,
    }.items():
        monkeypatch.setattr(win32.user32, name, fn)
    for name, fn in {
        "GlobalSize": lambda h: 20,  # 10 caractères
        "GlobalLock": lambda h: ctypes.addressof(buf),
        "GlobalUnlock": lambda h: 1,
    }.items():
        monkeypatch.setattr(win32.kernel32, name, fn)
    monkeypatch.setattr(win32, "clipboard_private", lambda: False)
    assert win32.clipboard_text() == "abc"
    buf.value = "x" * 30
    assert win32.clipboard_text() == "x" * 10  # jamais au-delà du bloc


# -- sites visités ---------------------------------------------------------------------------
def test_dns_cache_is_refreshed_at_most_every_two_minutes(monkeypatch):
    dns = collectors.DnsCache()
    refreshes = []
    monkeypatch.setattr(dns, "_refresh_async", lambda: (refreshes.append(1), setattr(dns, "_last", time.time())))
    monkeypatch.setattr(dns, "_reverse_async", lambda ip: None)
    for i in range(20):
        dns.lookup(f"10.0.0.{i}")
    assert len(refreshes) == 1
    dns._last -= 121
    dns.lookup("10.0.0.1")
    assert len(refreshes) == 2
    path = collectors.powershell_path().lower()
    assert path.endswith(r"\system32\windowspowershell\v1.0\powershell.exe") and Path(path).is_absolute()


def test_network_aggregate_is_rechecked_and_discarded():
    agent = ActivityAgent()
    net = collectors.NetworkCollector(agent)
    net._agg = {
        ("chrome.exe", "intranet.local", 443): {"start": 1.0, "end": 2.0, "samples": 2, "lan": True},
        ("chrome.exe", "www.mabanque.fr", 443): {"start": 1.0, "end": 2.0, "samples": 2, "lan": False},
    }
    agent.excluded = {"mabanque"}
    net.recheck()
    assert list(net._agg) == [("chrome.exe", "intranet.local", 443)]
    net.discard()
    net.flush()
    assert agent.events == []


# -- agent : écriture, effacement, exclusions, niveau ------------------------------------------
T0 = datetime(2026, 6, 2, 10).timestamp()  # mardi, pendant l'audit simulé
RUNNING = {"status": "running", "start": "2026-06-01", "duration": "10d", "level": "complete"}


class FakeDb:
    def __init__(self, fail=0, **settings):
        self.batches, self.fail = [], fail
        self.values = {**RUNNING, **settings}

    def settings(self):
        return dict(self.values)

    def record(self, events, level="detailed"):
        if self.fail:
            self.fail -= 1
            raise OSError("base verrouillée")
        self.batches.append(list(events))
        return {}

    def written(self):
        return [e for batch in self.batches for e in batch]


@pytest.fixture
def make_agent(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKPRINT_DATA", str(tmp_path))
    from workprint_agent import main

    def make(db=None):
        return main.Agent(db or FakeDb())

    return make


def focus(app="excel.exe", t=T0, title="Suivi.xlsx - Excel", url="", seconds=60):
    return {
        "type": "focus", "start": t, "end": t + seconds, "app": app, "app_name": "", "title": title,
        "doc_ext": "", "url": url, "_title": title, "_url": url,
    }  # fmt: skip


def test_window_reuses_the_collector_decision_with_the_url(make_agent, monkeypatch):
    agent = make_agent()
    monkeypatch.setattr(win32, "foreground_window", lambda: (5, 50, "Mes comptes - Google Chrome"))
    agent.publish_window(5, 50, "Mes comptes - Google Chrome", "chrome.exe", False)  # site exclu par adresse
    assert agent.window() == (5, "chrome.exe", False)


def test_failed_write_keeps_the_events(make_agent):
    db = FakeDb(fail=1)
    agent = make_agent(db)
    agent.emit({"type": "paste", "ts": T0, "app": "excel.exe"})
    with pytest.raises(OSError):
        agent.flush()
    agent.flush()
    assert db.batches == [[{"type": "paste", "ts": T0, "app": "excel.exe"}]]


def test_internal_fields_are_never_written(make_agent):
    db = FakeDb()
    agent = make_agent(db)
    agent.emit(focus())
    agent.flush()
    assert db.written()[0]["title"] == "Suivi.xlsx - Excel"
    assert not any(k.startswith("_") for k in db.written()[0])


def test_events_outside_the_audit_are_not_written(make_agent):
    db = FakeDb()
    agent = make_agent(db)
    agent.emit({"type": "paste", "ts": datetime(2026, 6, 6, 10).timestamp(), "app": "excel.exe"})  # samedi
    agent.emit({"type": "paste", "ts": datetime(2026, 6, 13, 0, 30).timestamp(), "app": "excel.exe"})  # fin d'audit
    agent.emit({"type": "paste", "ts": T0, "app": "excel.exe"})
    agent.flush()
    assert [e["ts"] for e in db.written()] == [T0]


class Part:
    def __init__(self):
        self.discarded = self.rechecked = 0
        self.network = self

    def discard(self):
        self.discarded += 1

    def recheck(self, *args):
        self.rechecked += 1


def test_erase_drops_everything_held_in_memory(make_agent, tmp_path):
    db = FakeDb()
    agent = make_agent(db)
    agent.collector, agent.keyboard = Part(), Part()
    (tmp_path / "captures").mkdir()
    (tmp_path / "captures" / "20260602-100000-000.jpg").write_bytes(b"jpg")
    (tmp_path / "workprint.log.1").write_text("ancien journal", encoding="utf-8")
    agent.emit(focus())
    agent.emit({"type": "shot", "ts": T0, "app": "excel.exe", "file": "20260602-100000-000.jpg"})
    agent.on_copy("excel.exe", T0, "IBAN")
    db.values = {}  # « Tout effacer » vide les réglages : l'audit revient à l'écran de démarrage
    agent.reload("erase")
    # un collecteur qui écrit encore son segment commencé avant l'effacement (course entre threads)
    agent.emit(focus(t=time.time() - 30))
    agent.emit({"type": "typing", "start": time.time() - 5, "end": time.time(), "app": "excel.exe", "keys": 3})
    agent.flush()
    assert db.written() == []
    assert agent.collector.discarded == agent.keyboard.discarded == 1
    assert agent._last_copy is None
    assert not (tmp_path / "workprint.log.1").exists()
    assert not (tmp_path / "captures" / "20260602-100000-000.jpg").exists()
    agent.reload()  # sans argument : l'ancien appel du tableau de bord marche toujours


def test_exclusion_drops_buffered_events_of_that_app_and_site(make_agent):
    db = FakeDb()
    agent = make_agent(db)
    agent.collector, agent.keyboard = Part(), Part()
    agent.emit(focus())
    agent.emit({"type": "typing", "start": T0 + 5, "end": T0 + 9, "app": "excel.exe", "keys": 4, "text": "abcd"})
    agent.emit(focus("chrome.exe", T0 + 60, "Ma Banque - Google Chrome"))
    agent.emit({"type": "paste", "ts": T0 + 70, "app": "chrome.exe"})  # pendant la page exclue
    agent.emit({"type": "paste", "ts": T0 + 200, "app": "chrome.exe"})  # après
    agent.emit({"type": "paste", "ts": T0 + 30, "app": "divalto.exe"})
    db.values["excluded"] = [{"key": "excel.exe"}, {"key": "banque"}]
    agent.reload("exclude")
    agent.flush()
    assert [(e["type"], e["app"], e.get("ts")) for e in db.written()] == [
        ("paste", "chrome.exe", T0 + 200),
        ("paste", "divalto.exe", T0 + 30),
    ]
    assert agent.collector.rechecked == agent.keyboard.rechecked == 1


def test_lowering_the_level_strips_buffered_fields(make_agent, tmp_path):
    db = FakeDb()
    agent = make_agent(db)
    agent.collector, agent.keyboard = Part(), Part()
    (tmp_path / "captures").mkdir()
    shot = tmp_path / "captures" / "20260602-100000-001.jpg"
    shot.write_bytes(b"jpg")
    agent.emit(focus(url="https://exemple.fr/compte"))
    agent.emit({"type": "typing", "start": T0, "end": T0 + 4, "app": "excel.exe", "keys": 4, "text": "abcd"})
    agent.emit({"type": "click", "ts": T0, "app": "excel.exe", "control": "Bouton", "name": "Valider"})
    agent.emit({"type": "net", "start": T0, "end": T0 + 9, "app": "excel.exe", "host": "exemple.fr", "port": 443})
    agent.emit({"type": "shot", "ts": T0, "app": "excel.exe", "file": shot.name})
    db.values["level"] = "essential"
    agent.reload("level")
    agent.flush()
    written = db.written()
    assert [e["type"] for e in written] == ["focus", "typing"]
    assert (written[0]["title"], written[0]["url"], written[1]["text"]) == ("", "", "")
    assert not shot.exists()
    assert agent.collector.discarded == 1  # sites visités en mémoire oubliés


def test_session_rows_only_while_collecting(make_agent, monkeypatch):
    from workprint_agent import main

    started = []

    class Fake:
        def __init__(self, agent):
            pass

        def start(self):
            started.append(self)

        def stop(self):
            pass

    monkeypatch.setattr(main, "CollectorThread", Fake)
    monkeypatch.setattr(keyboard, "KeyboardCollector", Fake)
    monkeypatch.setattr(clicks, "ClickCollector", Fake)

    db = FakeDb(status="setup")
    agent = make_agent(db)
    agent._tray_ready = agent._icon_ok = True
    agent._ensure_collectors()  # audit pas lancé : rien ne démarre, aucune ligne de session
    agent.finish()
    assert started == [] and db.written() == []

    for status, collecting, rows in (("finished", False, []), ("running", False, []), ("running", True, ["start"])):
        db = FakeDb(status=status, start="2099-01-05")  # audit à venir (ou terminé)
        agent = make_agent(db)
        agent._tray_ready = agent._icon_ok = True
        monkeypatch.setattr(agent, "_audit_collecting", lambda c=collecting: c)
        agent._ensure_collectors()
        assert bool(agent._parts) == (status == "running")
        monkeypatch.setattr(agent, "_admit", lambda evs: evs)
        agent.finish()
        assert [e["kind"] for e in db.written() if e["type"] == "session"] == rows + (["stop"] if rows else [])


def test_nothing_is_collected_while_the_icon_is_missing(make_agent, monkeypatch):
    agent = make_agent()
    monkeypatch.setattr(agent, "_audit_collecting", lambda: True)
    assert not agent.collecting()
    agent._icon_ok = True
    assert agent.collecting()


def test_quit_writes_the_last_segment_before_stopping(make_agent, monkeypatch):
    db = FakeDb()
    agent = make_agent(db)
    order = []

    class Collector:
        def stop(self):
            order.append("stop")
            agent.emit(focus())

    class Server:
        started = True

        @property
        def should_exit(self):
            return False

        @should_exit.setter
        def should_exit(self, value):
            order.append("server")

    monkeypatch.setattr(agent, "_audit_collecting", lambda: True)
    agent._parts = [Collector()]
    agent._session_open = True
    agent.server = Server()
    agent.finish()
    agent.finish()  # second appel sans effet
    written = db.written()
    assert [e["type"] for e in written[:1]] == ["focus"]
    assert order == ["stop", "server"]
    assert agent._finished


def test_shutdown_before_the_icon_runs_really_stops(make_agent, monkeypatch):
    import pystray

    runs = []

    class Icon:
        def __init__(self, *args, **kwargs):
            self._message_handlers = {}

        def run(self, setup=None):
            runs.append(setup)

        def stop(self):
            pass

    monkeypatch.setattr(pystray, "Icon", Icon)
    agent = make_agent()
    agent.shutdown()  # --quitter reçu pendant le démarrage
    agent.run_tray()
    assert runs == []
    # l'icône a démarré entre-temps : la mise en place l'arrête au lieu de lancer la collecte
    stopped = []
    agent._tray_setup(type("I", (), {"stop": lambda self: stopped.append(1)})())
    assert stopped == [1] and not agent._tray_ready


def test_tray_icon_is_added_again_when_it_disappears(make_agent, monkeypatch):
    from pystray._util import win32 as pw

    class Icon:
        _hwnd, _icon_handle, title, icon = 1, 2, "", None

        def _assert_icon_handle(self):
            pass

        def update_menu(self):
            pass

    agent = make_agent()
    agent.icon, agent._tray_ready = Icon(), True
    calls = []
    answers = {pw.NIM_MODIFY: False, pw.NIM_ADD: True}
    monkeypatch.setattr(agent, "_tray_notify", lambda code, flags, **kw: calls.append(code) or answers[code])
    agent.refresh_tray(force=True)  # l'icône a disparu (explorateur redémarré) : elle est remise
    assert calls == [pw.NIM_MODIFY, pw.NIM_ADD] and agent._icon_ok
    answers[pw.NIM_ADD] = False
    agent.refresh_tray(force=True)  # impossible de la remettre : plus rien n'est noté
    assert not agent._icon_ok and not agent.collecting()
    agent._on_taskbar_created(0, 0)  # remise demandée par Windows, à côté de la boucle de l'icône


def test_status_texts_are_in_french(make_agent):
    agent = make_agent()

    def status(settings, now):
        agent.audit = Audit.load({**RUNNING, **settings}, now)
        agent._audit_at = time.time()
        return agent.status_text()

    monday = datetime(2026, 12, 21, 9)  # lundi 21 décembre
    assert status({"start": "2026-12-22"}, monday) == "Commence mardi 22 décembre"
    assert status({"start": "2026-12-21"}, monday) == "Audit en cours · Jour 1 sur 10"
    paused = datetime(2026, 12, 21, 14, 30).timestamp()
    assert status({"start": "2026-12-21", "paused_until": paused}, monday) == "En pause jusqu’à 14 h 30"
    friday = datetime(2026, 12, 18, 17)
    until = datetime(2026, 12, 21, 8).timestamp()
    assert status({"start": "2026-12-14", "paused_until": until}, friday) == "En pause jusqu’à lundi 8 h"
    saturday = datetime(2026, 12, 19, 10)
    assert status({"start": "2026-12-14"}, saturday) == "Reprend lundi 21 décembre"
    assert status({"status": "setup"}, monday) == "Audit pas encore lancé"
    assert status({"status": "stopped"}, monday) == "Audit terminé, plus rien n’est noté"
    from workprint_agent import main

    assert main.jour(date(2026, 6, 1)) == "lundi 1er juin"
    assert agent.pause_item_text().startswith("Pause jusqu’à ")


def test_dashboard_url_uses_a_one_time_ticket(make_agent):
    agent = make_agent()
    agent.port = 8770

    class State:
        @staticmethod
        def ticket():
            return "abc"

    agent.app = type("App", (), {"state": State()})()
    assert agent.url() == "http://127.0.0.1:8770/ouvrir?t=abc"
    agent.app = None
    assert agent.url() == "http://127.0.0.1:8770/"  # jamais la clé locale dans l'adresse


def test_second_launch_signals_the_running_instance(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKPRINT_DATA", str(tmp_path))
    from workprint_agent import main

    (tmp_path / "port.txt").write_text("8770", encoding="utf-8")
    signals, opened, boxes = [], [], []
    monkeypatch.setattr(main, "setup_logging", lambda: None)
    monkeypatch.setattr(win32, "single_instance", lambda name: None)
    monkeypatch.setattr(win32, "signal_event", lambda name: signals.append(name) or True)
    monkeypatch.setattr(win32, "message_box", lambda *a, **k: boxes.append(a))
    monkeypatch.setattr(main.webbrowser, "open", lambda url: opened.append(url))
    assert main.main([]) == 0
    assert signals == [main.OPEN_EVENT] and opened == [] and boxes == []
    monkeypatch.setattr(win32, "signal_event", lambda name: False)  # instance encore en démarrage
    assert main.main(["--ouvrir"]) == 0
    assert opened == [] and boxes == [("Workprint tourne déjà. Utilise l’icône près de l’horloge.",)]


def test_fatal_startup_error_shows_a_french_message(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKPRINT_DATA", str(tmp_path))
    from workprint_agent import main

    boxes = []
    monkeypatch.setattr(main, "setup_logging", lambda: None)
    monkeypatch.setattr(win32, "single_instance", lambda name: 1)
    monkeypatch.setattr(main, "Database", lambda path: (_ for _ in ()).throw(RuntimeError("base illisible")))
    monkeypatch.setattr(win32, "message_box", lambda text, **k: boxes.append(text))
    assert main.main([]) == 1
    assert boxes and boxes[0].startswith("Workprint s’est arrêté") and "Traceback" not in boxes[0]


def test_crash_hooks_write_to_the_log(monkeypatch, tmp_path):
    monkeypatch.setenv("WORKPRINT_DATA", str(tmp_path))
    from workprint_agent import main

    root = logging.getLogger()
    before = list(root.handlers)
    monkeypatch.setattr(threading, "excepthook", threading.excepthook)
    monkeypatch.setattr(sys, "excepthook", sys.excepthook)
    try:
        main.setup_logging()
        thread = threading.Thread(target=lambda: 1 / 0, name="essai")
        thread.start()
        thread.join()
        for handler in root.handlers:
            handler.flush()
        text = (tmp_path / "workprint.log").read_text(encoding="utf-8")
        assert "erreur dans le thread essai" in text and "ZeroDivisionError" in text
        main.truncate_logs()
        assert (tmp_path / "workprint.log").read_text(encoding="utf-8") == ""
    finally:
        import faulthandler

        faulthandler.disable()
        for handler in root.handlers[:]:
            if handler not in before:
                root.removeHandler(handler)
                handler.close()


def test_copy_link_expires_after_30_minutes(make_agent):
    agent = make_agent()
    agent.on_copy("excel.exe", 1000.0, "")
    agent.on_paste("divalto.exe", 1000.0 + 31 * 60)
    assert agent._last_copy is None

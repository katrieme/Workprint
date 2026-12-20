"""Frappe au clavier : temps passé à taper, collages, corrections.

Un hook clavier bas niveau (WH_KEYBOARD_LL), posé seulement pendant la collecte, reçoit chaque
touche. Il ne fait que la poser dans une file ; un second thread regroupe les touches en
« rafales » (une rafale = de la frappe continue dans une même fenêtre, sans pause de plus de 5 s
ni clic) et produit :

  typing  {start, end, app, keys, deletes, text}   text seulement au niveau Complet
  paste   {ts, app}                                Ctrl+V ou Maj+Inser

Protections, à tous les niveaux :
- le champ qui a le focus est vérifié à CHAQUE touche : une touche tapée dans un champ de mot
  de passe n'est ni comptée ni lue, et le texte de toute la rafale en cours est abandonné ;
- au niveau Complet, le texte n'est gardé que si le champ est vérifié comme un champ de saisie
  ou un document (UI Automation) ; sinon (champ illisible, liste, terminal…), seul le nombre de
  touches est noté, et le texte de toute la rafale est abandonné ;
- une touche traitée en retard (plus de 0,25 s) ou dans une autre fenêtre que celle où elle a
  été tapée : le champ n'est plus sûr, le texte de la rafale est abandonné ;
- le texte n'est jamais gardé dans une console ou un terminal, un bureau à distance ou une
  machine virtuelle (les champs de mot de passe y sont invisibles), ni dans une fenêtre Java ;
- rien n'est noté dans un logiciel exclu, une fenêtre privée ou un gestionnaire de mots de passe.

Ne comptent pas comme de la frappe : flèches, Début/Fin, Page préc./suiv., F1-F24, Échap, Inser,
touches multimédia et de volume, raccourcis Windows (Win+…) et Alt+… (Alt+Tab).
"""

from __future__ import annotations

import ctypes
import logging
import queue
import threading
import time
import unicodedata
from ctypes import wintypes

from . import uia

log = logging.getLogger("workprint.keyboard")

WH_KEYBOARD_LL = 13
WM_KEYDOWN, WM_SYSKEYDOWN, WM_QUIT = 0x100, 0x104, 0x12
LLKHF_INJECTED = 0x10
BURST_GAP_S = 5.0
HOOK_CHECK_MS = 5000  # le hook est posé ou retiré selon la collecte, vérifié toutes les 5 s
HOOK_SILENT_S = 120  # aucune touche depuis 2 min alors que la personne tape sans bouger la souris : hook reposé
KEY_LATE_S = 0.25  # au-delà, le champ qui a le focus n'est plus forcément celui où la touche a été tapée

VK_BACK, VK_TAB, VK_RETURN, VK_SHIFT, VK_CONTROL, VK_MENU, VK_CAPITAL = 0x08, 0x09, 0x0D, 0x10, 0x11, 0x12, 0x14
VK_INSERT, VK_DELETE, VK_V, VK_Z, VK_LWIN, VK_RWIN = 0x2D, 0x2E, 0x56, 0x5A, 0x5B, 0x5C
MODIFIERS = {VK_SHIFT, VK_CONTROL, VK_MENU, VK_CAPITAL, 0xA0, 0xA1, 0xA2, 0xA3, 0xA4, 0xA5}
NON_TYPING = (
    {0x03, 0x13, 0x1B}  # Annuler, Pause, Échap
    | set(range(0x21, 0x2D))  # Page préc./suiv., Fin, Début, flèches, Sélection, Impr. écran
    | {VK_INSERT, 0x2F}  # Inser seul, Aide
    | {VK_LWIN, VK_RWIN, 0x5D, 0x5F}  # Windows, Menu, Veille
    | set(range(0x70, 0x88))  # F1-F24
    | {0x90, 0x91}  # Verr. num., Arrêt défil.
    | set(range(0xA6, 0xB8))  # navigateur, volume, multimédia, lanceurs
)
# Fenêtres où le texte tapé n'est jamais gardé (seul le nombre de touches est noté).
CONSOLE_CLASSES = {
    "ConsoleWindowClass", "CASCADIA_HOSTING_WINDOW_CLASS", "PseudoConsoleWindow", "mintty",
    "VirtualConsoleClass",  # ConEmu, Cmder
}  # fmt: skip
NO_TEXT_CLASS_PREFIXES = ("SunAwt",)  # fenêtres Java (dont les IDE JetBrains) : champs invisibles à UI Automation
CONSOLE_APPS = {
    # consoles et terminaux
    "conhost.exe", "openconsole.exe", "windowsterminal.exe", "wt.exe", "mintty.exe", "putty.exe",
    "kitty.exe", "alacritty.exe", "wezterm-gui.exe", "wezterm.exe", "conemu.exe", "conemu64.exe",
    "cmder.exe", "mobaxterm.exe", "securecrt.exe", "termius.exe", "tabby.exe", "hyper.exe",
    # bureaux à distance et machines virtuelles : un mot de passe tapé dedans n'est pas détectable
    "mstsc.exe", "msrdc.exe", "msrdcw.exe", "wfica32.exe", "cdviewer.exe", "vmconnect.exe",
    "virtualboxvm.exe", "vmplayer.exe", "vncviewer.exe", "tvnviewer.exe", "anydesk.exe",
    "teamviewer.exe", "rustdesk.exe", "parsecd.exe",
}  # fmt: skip
NO_TEXT_APP_PREFIXES = ("vmware", "parsec", "vncviewer")
# Éditeurs de code : terminal intégré dans la même fenêtre, le texte n'est gardé que dans un champ
# qui expose sa valeur (l'éditeur), jamais dans le terminal.
CODE_EDITORS = {"code.exe", "code - insiders.exe", "cursor.exe", "windsurf.exe", "vscodium.exe", "codium.exe"}
# Touches mortes (claviers français) : accent posé sur la lettre suivante.
COMBINING = {"^": "\u0302", "¨": "\u0308", "`": "\u0300", "~": "\u0303", "´": "\u0301"}


def compose(dead: str, ch: str) -> str:
    """Accent d'une touche morte + lettre suivante : « ^ » puis « e » donne « ê »."""
    if not dead:
        return ch
    if ch == " ":
        return dead
    mark = COMBINING.get(dead)
    if mark and len(ch) == 1:
        out = unicodedata.normalize("NFC", ch + mark)
        if len(out) == 1:
            return out
    return dead + ch


def delete_word(chars: list[str]) -> None:
    """Ctrl+Retour arrière : efface le mot précédent (et les espaces qui le suivent)."""
    while chars and chars[-1].isspace():
        chars.pop()
    while chars and not chars[-1].isspace():
        chars.pop()


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ctypes.c_size_t),
    ]


HOOKPROC = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM)


def _api():
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    user32.SetWindowsHookExW.restype = wintypes.HHOOK
    user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, wintypes.HINSTANCE, wintypes.DWORD]
    user32.CallNextHookEx.restype = ctypes.c_ssize_t
    user32.CallNextHookEx.argtypes = [wintypes.HHOOK, ctypes.c_int, wintypes.WPARAM, wintypes.LPARAM]
    user32.UnhookWindowsHookEx.argtypes = [wintypes.HHOOK]
    user32.GetMessageW.argtypes = [ctypes.POINTER(wintypes.MSG), wintypes.HWND, wintypes.UINT, wintypes.UINT]
    user32.PostThreadMessageW.argtypes = [wintypes.DWORD, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SetTimer.restype = ctypes.c_size_t
    user32.SetTimer.argtypes = [wintypes.HWND, ctypes.c_size_t, wintypes.UINT, ctypes.c_void_p]
    user32.GetKeyboardLayout.restype = wintypes.HKL
    user32.GetKeyboardLayout.argtypes = [wintypes.DWORD]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.ToUnicodeEx.argtypes = [
        wintypes.UINT, wintypes.UINT, ctypes.c_char_p, wintypes.LPWSTR, ctypes.c_int, wintypes.UINT, wintypes.HKL,
    ]  # fmt: skip
    kernel32.GetModuleHandleW.restype = wintypes.HMODULE
    kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
    return user32, kernel32


def no_text_app(app: str) -> bool:
    """Logiciel où le texte tapé n'est jamais gardé : console, terminal, bureau à distance, machine virtuelle."""
    app = (app or "").lower()
    return app in CONSOLE_APPS or app.startswith(NO_TEXT_APP_PREFIXES)


class Burst:
    def __init__(self, t: float, app: str, hwnd: int, keep_text: bool):
        self.t0 = self.t1 = t
        self.app = app
        self.hwnd = hwnd
        self.keys = self.deletes = 0
        self.chars: list[str] = []
        self.keep_text = keep_text

    def drop_text(self) -> None:
        self.keep_text = False
        self.chars.clear()


class KeyboardCollector:
    """`agent` fournit : collecting(), level(), window() -> (hwnd, exe, allowed), emit(event),
    on_paste(app, t)."""

    def __init__(self, agent):
        self.agent = agent
        self.keys: queue.Queue = queue.Queue(maxsize=10000)
        self._hook_tid = 0
        self._stop = threading.Event()
        self._burst: Burst | None = None
        self._dead = ""
        self._break_at = 0.0
        self._last_key = time.time()
        self._cursor: tuple[int, int] | None = None
        self.clock = time.time  # remplaçable dans les tests
        self._consoles: dict[int, bool] = {}

    # -- hook (thread dédié, doit répondre vite) -----------------------------------------
    def _hook_thread(self) -> None:
        try:
            self._hook_loop()
        except Exception:
            log.exception("hook clavier arrêté")

    def _hook_loop(self) -> None:
        user32, kernel32 = _api()
        self._hook_tid = threading.get_native_id()

        def proc(code, wparam, lparam):
            if code == 0 and wparam in (WM_KEYDOWN, WM_SYSKEYDOWN):
                k = ctypes.cast(lparam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if not k.flags & LLKHF_INJECTED:
                    now = time.time()
                    self._last_key = now
                    mods = (
                        bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000),
                        bool(user32.GetAsyncKeyState(VK_CONTROL) & 0x8000),
                        bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000),
                        bool(user32.GetKeyState(VK_CAPITAL) & 1),
                        bool((user32.GetAsyncKeyState(VK_LWIN) | user32.GetAsyncKeyState(VK_RWIN)) & 0x8000),
                    )
                    try:  # fenêtre au premier plan au moment de la touche (appel très rapide)
                        self.keys.put_nowait((now, k.vkCode, k.scanCode, mods, int(user32.GetForegroundWindow() or 0)))
                    except queue.Full:
                        pass
            return user32.CallNextHookEx(None, code, wparam, lparam)

        self._proc = HOOKPROC(proc)  # garder une référence, sinon le rappel est libéré
        user32.SetTimer(None, 0, HOOK_CHECK_MS, None)  # WM_TIMER dans la file de ce thread
        hook = None
        hooked_at = 0.0
        refused = False
        msg = wintypes.MSG()
        while not self._stop.is_set():
            want = self._safe_collecting()
            now = time.time()
            if hook and not want:
                user32.UnhookWindowsHookEx(hook)  # pause, fin de journée : retiré
                hook = None
            elif hook and self._hook_silent(now, hooked_at):
                log.info("hook clavier muet depuis %d s alors que la personne tape : reposé", HOOK_SILENT_S)
                user32.UnhookWindowsHookEx(hook)
                hook = None
            if want and not hook:
                hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._proc, kernel32.GetModuleHandleW(None), 0)
                hooked_at = self._last_key = now
                if hook:
                    log.info("hook clavier posé")
                    refused = False
                elif not refused:
                    refused = True
                    log.error("hook clavier refusé (%d)", ctypes.get_last_error())
            if user32.GetMessageW(ctypes.byref(msg), None, 0, 0) <= 0:
                break  # WM_QUIT
        if hook:
            user32.UnhookWindowsHookEx(hook)

    def _safe_collecting(self) -> bool:
        try:
            return bool(self.agent.collecting())
        except Exception:
            return False

    def _hook_silent(self, now: float, hooked_at: float) -> bool:
        """Windows retire parfois un hook sans prévenir (hook trop lent, veille) : aucune touche reçue
        depuis 2 min alors que la personne vient d'agir sans bouger la souris (donc au clavier,
        vraisemblablement). Le reposer ne coûte rien (au pire, elle n'utilisait que la molette)."""
        from . import win32

        cursor = win32.cursor_pos()
        still, self._cursor = cursor is not None and cursor == self._cursor, cursor
        if now - hooked_at < HOOK_SILENT_S or now - self._last_key < HOOK_SILENT_S:
            return False
        return still and win32.idle_seconds() < HOOK_CHECK_MS / 1000

    # -- effacement, exclusions, niveau (appelés par l'agent quand un réglage change) ----------
    def discard(self) -> None:
        """« Tout effacer » : la rafale en cours et les touches en attente sont oubliées."""
        self._burst = None
        self._dead = ""
        try:
            while True:
                self.keys.get_nowait()
        except queue.Empty:
            pass

    def recheck(self, allowed, keep_text: bool) -> None:
        """Après un changement d'exclusions ou de niveau : la rafale en cours d'un logiciel ou d'un
        site désormais exclu est oubliée, et son texte l'est si le niveau ne le permet plus."""
        b = self._burst
        if b is None:
            return
        if not allowed(b):
            self._burst = None
            self._dead = ""
        elif not keep_text:
            b.drop_text()

    # -- regroupement en rafales --------------------------------------------------------
    def on_click(self, t: float) -> None:
        """Un clic termine la rafale en cours (appelé par le thread des clics)."""
        self._break_at = t

    def _close(self) -> None:
        b, self._burst = self._burst, None
        self._dead = ""
        if not b or b.keys == 0:
            return
        from .collectors import stamp

        self.agent.emit(
            {
                "type": "typing",
                "start": stamp(b.t0),
                "end": stamp(max(b.t1, b.t0)),
                "app": b.app,
                "keys": b.keys,
                "deletes": b.deletes,
                "text": "".join(b.chars) if b.keep_text else "",
            }
        )

    def _is_console(self, hwnd: int, app: str) -> bool:
        """Vrai si le texte tapé dans cette fenêtre n'est jamais gardé (console, terminal, bureau à
        distance, machine virtuelle, fenêtre Java)."""
        if no_text_app(app):
            return True
        cached = self._consoles.get(hwnd)
        if cached is None:
            from . import win32

            try:
                cls = win32.window_class(hwnd) if hwnd else ""
                cached = cls in CONSOLE_CLASSES or cls.startswith(NO_TEXT_CLASS_PREFIXES)
            except Exception:
                cached = True  # inconnu : le texte n'est pas gardé
            if len(self._consoles) > 200:
                self._consoles.clear()
            self._consoles[hwnd] = cached
        return cached

    def _translate(self, user32, vk: int, scan: int, mods, hwnd: int) -> tuple[int, str]:
        """(n, texte) de ToUnicodeEx ; n = -1 pour une touche morte (texte = l'accent seul).

        Le drapeau 4 laisse l'état du clavier intact : la frappe de la personne n'est pas
        perturbée, et c'est pourquoi les touches mortes sont recomposées ici (voir compose)."""
        shift, ctrl, alt, caps = mods[:4]
        state = (ctypes.c_ubyte * 256)()
        if shift:
            state[VK_SHIFT] = 0x80
        if ctrl and alt:  # AltGr
            state[VK_CONTROL] = state[VK_MENU] = 0x80
        if caps:
            state[VK_CAPITAL] = 0x01
        tid = user32.GetWindowThreadProcessId(hwnd, None) if hwnd else 0
        buf = ctypes.create_unicode_buffer(8)
        n = user32.ToUnicodeEx(
            vk, scan, ctypes.cast(state, ctypes.c_char_p), buf, 8, 0x4, user32.GetKeyboardLayout(tid)
        )
        if n < 0:
            return -1, buf.value[:1]
        return n, buf.value[:n] if n > 0 else ""

    def _handle(self, user32, t: float, vk: int, scan: int, mods, key_hwnd: int | None = None) -> None:
        """Une touche : `t` heure de la frappe, `key_hwnd` fenêtre au premier plan à cet instant
        (relevée par le hook ; None si inconnue)."""
        shift, ctrl, alt = mods[0], mods[1], mods[2]
        win = len(mods) > 4 and mods[4]
        if vk in MODIFIERS:
            return
        hwnd, app, allowed = self.agent.window()
        if not self.agent.collecting() or not allowed:
            b = self._burst
            if b and b.hwnd == hwnd:
                self._burst = None  # la fenêtre de la rafale est désormais exclue : rien n'en est gardé
            self._close()
            return
        if key_hwnd is not None and key_hwnd != hwnd:
            # touche tapée dans une autre fenêtre (on a changé de fenêtre depuis) : ni comptée, ni lue
            if self._burst:
                self._burst.drop_text()
            return
        late = self.clock() - t > KEY_LATE_S
        b = self._burst
        if b and (b.app != app or b.hwnd != hwnd or t - b.t1 > BURST_GAP_S or self._break_at > b.t1):
            self._close()
            b = None
        if win or (alt and not ctrl):
            return  # raccourci Windows, Alt+Tab, menus : pas de la saisie
        if (ctrl and not alt and vk == VK_V) or (shift and not ctrl and vk == VK_INSERT):
            self._close()
            self.agent.on_paste(app, t)
            return
        if vk in NON_TYPING:
            return
        field = uia.focused_field(require_value=app in CODE_EDITORS)  # à chaque touche, sans cache
        if field == "password":
            if b:
                b.drop_text()  # le texte déjà tapé dans la rafale n'est pas gardé non plus
            self._close()  # la touche du mot de passe n'est ni comptée ni lue
            return
        word = ctrl and not alt and vk in (VK_BACK, VK_DELETE)  # Ctrl+Retour arrière, Ctrl+Suppr
        undo = ctrl and not alt and vk == VK_Z
        if ctrl and not alt and not (undo or word):
            return  # raccourci (Ctrl+S, Ctrl+C…), pas de la saisie
        text_ok = field == "text" and not late and self.agent.level() == "complete"
        if b is None:
            b = self._burst = Burst(t, app, hwnd, text_ok and not self._is_console(hwnd, app))
        elif b.keep_text and not text_ok:
            b.drop_text()  # champ invérifiable à un moment de la rafale : tout le texte est abandonné
        b.t1 = t
        b.keys += 1
        if vk in (VK_BACK, VK_DELETE) or undo:
            b.deletes += 1
            self._dead = ""
            if b.keep_text and vk == VK_BACK:
                if word:
                    delete_word(b.chars)
                elif b.chars:
                    b.chars.pop()
            return
        if not b.keep_text:
            return
        if vk == VK_RETURN:
            b.chars.append(self._dead + "\n")
            self._dead = ""
        elif vk == VK_TAB:
            b.chars.append(self._dead + "\t")  # gardé dans la rafale : un IBAN tapé case par case reste entier
            self._dead = ""
        else:
            n, ch = self._translate(user32, vk, scan, mods, hwnd)
            if n < 0:
                if self._dead:  # deux touches mortes : la première s'écrit telle quelle
                    b.chars.append(self._dead)
                self._dead = ch
                return
            b.chars.append(compose(self._dead, ch))
            self._dead = ""
        if len(b.chars) > 4000:
            self._close()

    def _worker(self) -> None:
        user32, _ = _api()
        uia.get()
        while not self._stop.is_set():
            try:
                t, vk, scan, mods, key_hwnd = self.keys.get(timeout=1.0)
            except queue.Empty:
                b = self._burst
                if b and (time.time() - b.t1 > BURST_GAP_S or self._break_at > b.t1):
                    self._close()
                continue
            try:
                self._handle(user32, t, vk, scan, mods, key_hwnd)
            except Exception:
                log.exception("touche non traitée")
        self._close()

    def start(self) -> None:
        threading.Thread(target=self._hook_thread, name="keyboard-hook", daemon=True).start()
        self._worker_thread = threading.Thread(target=self._worker, name="keyboard", daemon=True)
        self._worker_thread.start()

    def stop(self) -> None:
        self._stop.set()
        if self._hook_tid:
            _api()[0].PostThreadMessageW(self._hook_tid, WM_QUIT, 0, 0)
        if hasattr(self, "_worker_thread"):
            self._worker_thread.join(timeout=3)

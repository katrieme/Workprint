"""Workprint.exe : un seul programme, sur un seul PC.

Il note l'activité dans une base locale (%LOCALAPPDATA%\\Workprint), sert le tableau de bord sur
127.0.0.1 et affiche une icône près de l'horloge, visible tant que l'audit tourne : la collecte ne
démarre qu'une fois l'icône affichée, et rien n'est noté tant qu'elle n'est pas visible. Au premier
lancement, il ouvre l'écran de démarrage : rien n'est noté avant que la personne ait choisi son
niveau et lancé l'audit.

Usage :
  Workprint.exe            démarrage normal (lancé à l'ouverture de session)
  Workprint.exe --ouvrir   ouvre le tableau de bord (et démarre Workprint s'il ne tourne pas)
  Workprint.exe --quitter  arrête proprement Workprint s'il tourne (utilisé à la mise à jour)
"""

from __future__ import annotations

import argparse
import ctypes
import faulthandler
import logging
import logging.handlers
import os
import socket
import sys
import threading
import time
import webbrowser
from datetime import date, datetime

from workprint_server.config import PAUSE_FOREVER, Audit, data_dir, database_path, local_key, pause_end, pause_label
from workprint_server.db import Database

from . import privacy, uia, win32
from .collectors import CollectorThread, stamp

log = logging.getLogger("workprint")
VERSION = "2.0.0"
PORTS = range(8765, 8785)
HOST = "127.0.0.1"  # jamais « localhost » : il peut désigner ::1, qu'un autre compte Windows peut occuper
QUIT_EVENT = "Local\\WorkprintQuit"
OPEN_EVENT = "Local\\WorkprintOpen"
FLUSH_S = 5
CLOCK_S = 10  # l'heure de l'audit (fin de journée, fin d'audit) est relue au moins toutes les 10 s
TRAY_CHECK_S = 60  # présence de l'icône vérifiée chaque minute
MAX_PENDING = 50_000  # événements gardés en mémoire si la base est momentanément inaccessible
WINDOW_CACHE_S = 15  # décision de la collecte sur la fenêtre active, réutilisée par clavier et clics
COPY_TTL_S = 1800  # une copie de plus de 30 min n'est plus associée au collage suivant
SHOT_PAIR_MIN = 3  # une capture quand le même copier-coller revient pour la 3e fois de la journée
SHOT_EVERY_S = 600  # au plus une capture toutes les 10 min pour un même passage
SERVER_START_S = 10
WM_CLOSE, WM_QUERYENDSESSION, WM_ENDSESSION = 0x0010, 0x0011, 0x0016
BLUE, GREY = (10, 104, 220, 255), (138, 143, 152, 255)
# Sur une barre des tâches sombre, des teintes plus claires (maquette « Logo pendant un audit »).
BLUE_DARK, GREY_DARK = (90, 162, 245, 255), (179, 184, 195, 255)
WAVE_S, WAVE_DELAYS, WAVE_FPS = 2.4, (0.0, 0.22, 0.44), 5  # tige, petit arc, grand arc


def wave_opacity(t: float) -> float:
    """Opacité d'un arc à l'instant t (s) du cycle : 0,18 → 1 à 14 % → 0,18 à 46 %, puis repos."""
    x = (t % WAVE_S) / WAVE_S
    if x < 0.14:
        return 0.18 + 0.82 * x / 0.14
    if x < 0.46:
        return 1 - 0.82 * (x - 0.14) / 0.32
    return 0.18


def light_taskbar() -> bool:
    """Barre des tâches claire (réglage Windows « mode Windows : clair ») ; sombre par défaut."""
    try:
        import winreg

        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as key:
            return bool(winreg.QueryValueEx(key, "SystemUsesLightTheme")[0])
    except OSError:
        return False


def animations_on() -> bool:
    """Faux si Windows demande de couper les animations (Accessibilité > Effets d'animation)."""
    try:
        value = ctypes.c_int(1)
        ctypes.windll.user32.SystemParametersInfoW(0x1042, 0, ctypes.byref(value), 0)  # SPI_GETCLIENTAREAANIMATION
        return bool(value.value)
    except Exception:
        return True


JOURS = ("lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche")
MOIS = (
    "janvier", "février", "mars", "avril", "mai", "juin",
    "juillet", "août", "septembre", "octobre", "novembre", "décembre",
)  # fmt: skip
LOG_NAME = "workprint.log"


# -- textes ------------------------------------------------------------------------------------
def heure(t: datetime) -> str:
    """« 14 h 30 », « 8 h »."""
    return f"{t.hour} h {t.minute:02d}" if t.minute else f"{t.hour} h"


def jour(d: date) -> str:
    """« lundi 22 décembre », « lundi 1er juin »."""
    return f"{JOURS[d.weekday()]} {'1er' if d.day == 1 else d.day} {MOIS[d.month - 1]}"


def until_text(until: datetime, today: date) -> str:
    """Fin d'une pause : « 14 h 30 », « demain 8 h », « lundi 8 h », « lundi 22 décembre 8 h »."""
    days = (until.date() - today).days
    if days <= 0:
        return heure(until)
    if days == 1:
        return f"demain {heure(until)}"
    if days < 7:
        return f"{JOURS[until.weekday()]} {heure(until)}"
    return f"{jour(until.date())} {heure(until)}"


# -- journal et plantages -------------------------------------------------------------------------
def quiet_streams() -> None:
    """Sans console (exécutable --noconsole), stdout et stderr valent None : uvicorn et les
    bibliothèques qui écrivent dessus planteraient. On les envoie vers nul."""
    if sys.stdout is None:
        sys.stdout = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115
    if sys.stderr is None:
        sys.stderr = open(os.devnull, "w", encoding="utf-8")  # noqa: SIM115


class LogFile(logging.handlers.RotatingFileHandler):
    """Journal tournant ; les plantages bas niveau (faulthandler) y sont écrits aussi, y compris
    après une rotation."""

    def _fault_on(self) -> None:
        try:
            if self.stream is not None:
                faulthandler.enable(self.stream)
        except (OSError, ValueError, AttributeError):
            pass

    def doRollover(self) -> None:  # noqa: N802 (nom imposé par logging)
        faulthandler.disable()  # le fichier va être fermé et renommé
        try:
            super().doRollover()
        finally:
            self._fault_on()


def setup_logging() -> None:
    handler = LogFile(data_dir() / LOG_NAME, maxBytes=1_000_000, backupCount=2, encoding="utf-8")
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    if not getattr(sys, "frozen", False) and sys.stderr:
        root.addHandler(logging.StreamHandler())
    handler._fault_on()

    def thread_hook(args) -> None:
        if args.exc_type is SystemExit:
            return
        name = args.thread.name if args.thread is not None else "?"
        log.critical("erreur dans le thread %s", name, exc_info=(args.exc_type, args.exc_value, args.exc_traceback))

    def main_hook(exc_type, exc, tb) -> None:
        log.critical("erreur non rattrapée", exc_info=(exc_type, exc, tb))

    threading.excepthook = thread_hook
    sys.excepthook = main_hook


def truncate_logs() -> None:
    """« Tout effacer » : le journal (qui peut citer un logiciel ou une erreur) est vidé aussi."""
    for handler in logging.getLogger().handlers:
        if isinstance(handler, logging.FileHandler):
            handler.acquire()
            try:
                if handler.stream is not None:
                    handler.stream.seek(0)
                    handler.stream.truncate()
            except (OSError, ValueError):
                pass
            finally:
                handler.release()
    for old in data_dir().glob(LOG_NAME + ".*"):
        try:
            old.unlink()
        except OSError:
            pass


def free_port() -> int:
    for port in PORTS:
        with socket.socket() as s:
            try:
                s.bind(("127.0.0.1", port))
                return port
            except OSError:
                continue
    raise RuntimeError("aucun port libre entre 8765 et 8784")


def event_time(ev: dict) -> float | None:
    """Heure d'un événement (son début)."""
    value = ev.get("start", ev.get("ts"))
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class Agent:
    def __init__(self, db: Database):
        self.db = db
        self.key = local_key()
        self.port = 0
        self.audit = Audit.load(db.settings())
        self._audit_at = time.time()
        self._collecting_cache: tuple | None = None
        self.last_private = 0.0
        self.server = None
        self.app = None
        self.icon = None
        self.collector = None
        self.keyboard = None
        self.clicks = None
        self._events: list[dict] = []
        self._lock = threading.Lock()
        self._stop = threading.Event()
        self._quit = threading.Event()
        self._finish_lock = threading.Lock()
        self._finished = False
        self._parts: list = []
        self._parts_lock = threading.Lock()
        self._session_open = False
        self._writer: threading.Thread | None = None
        self._exes: dict[tuple[int, int], str] = {}
        self._fg: tuple | None = None
        self._tray_lock = threading.RLock()
        self._tray_state: tuple | None = None
        self._tray_ready = False  # icône affichée au moins une fois : la collecte peut démarrer
        self._icon_ok = False  # icône visible en ce moment : sinon rien n'est noté
        self._open_now = False
        self._dashboard_done = threading.Event()
        self._handles: list = []
        self._erase_cut = 0.0  # « Tout effacer » : rien de ce qui a commencé avant n'est écrit
        self._timers: set[threading.Timer] = set()
        self._last_copy: tuple[str, float] | None = None
        self._pairs: dict[tuple[str, str], int] = {}
        self._pairs_day: date | None = None
        self._last_shot: dict[tuple[str, str], float] = {}

    # -- réglages ------------------------------------------------------------------------
    def reload(self, kind: str = "settings") -> None:
        """Relit les réglages. Appelé par le tableau de bord APRÈS chaque changement : `kind` vaut
        « settings », « level », « exclude » ou « erase ». Ce qui est encore en mémoire et que le
        changement interdit désormais (tout, après un effacement) n'est jamais écrit."""
        if kind == "erase":
            self._discard_all()
        try:
            self.audit = Audit.load(self.db.settings())
            self._audit_at = time.time()
            self._collecting_cache = None
            self._fg = None  # les exclusions ont pu changer
            if kind == "exclude":
                self._recheck_exclusions()
            elif kind == "level":
                self._apply_level()
            self._ensure_collectors()
        except Exception:
            log.exception("réglages non relus (%s)", kind)
        self.refresh_tray()

    def _discard_all(self) -> None:
        self._erase_cut = time.time()
        with self._lock:
            events, self._events = self._events, []
        for ev in events:
            if ev.get("type") == "shot":
                self._delete_shot(ev.get("file"))
        self._last_copy = None
        self._pairs, self._pairs_day, self._last_shot = {}, None, {}
        for timer in list(self._timers):
            timer.cancel()
        for part in (self.collector, self.keyboard):
            if part is not None:
                try:
                    part.discard()
                except Exception:
                    log.exception("mémoire d'un collecteur non vidée")
        truncate_logs()
        log.info("relevés effacés : mémoire et journal vidés")

    def _recheck_exclusions(self) -> None:
        if self.collector is not None:
            self.collector.recheck()
        if self.keyboard is not None:
            self.keyboard.recheck(self._burst_allowed, self.level() == "complete")
        if self._last_copy and not self.allowed(self._last_copy[0]):
            self._last_copy = None

    def _burst_allowed(self, burst) -> bool:
        title = win32.window_title(burst.hwnd) if burst.hwnd else ""
        return self.allowed(burst.app, title, "")

    def _apply_level(self) -> None:
        level = self.level()
        if level != "complete":
            for timer in list(self._timers):
                timer.cancel()
            if self.keyboard is not None:
                self.keyboard.recheck(lambda b: True, False)
        if level == "essential" and self.collector is not None:
            self.collector.network.discard()

    def _fresh_audit(self) -> Audit:
        """État de l'audit à l'heure réelle (l'horloge est relue au moins toutes les 10 s)."""
        au = self.audit
        if time.time() - self._audit_at >= CLOCK_S:
            now = datetime.now()
            au = self.audit = Audit(au.settings, now.date(), now)
            self._audit_at = time.time()
        return au

    def _audit_collecting(self) -> bool:
        au = self._fresh_audit()
        cached = self._collecting_cache
        if cached is not None and cached[0] is au:
            return cached[1]
        value = au.collecting()
        self._collecting_cache = (au, value)
        return value

    def collecting(self) -> bool:
        """Vrai si l'agent doit noter maintenant : audit en cours à l'heure réelle, et icône visible."""
        return self._icon_ok and self._audit_collecting()

    def level(self) -> str:
        return self.audit.level

    def idle_threshold(self) -> int:
        return int(self.audit.settings.get("idle_threshold_s") or 120)

    def allowed(self, exe: str, title: str = "", url: str = "", hwnd: int = 0) -> bool:
        """Protections fixes (mots de passe, navigation privée, Workprint lui-même) puis exclusions."""
        if privacy.never_record(exe, title, url) or privacy.is_workprint(exe, title, url, self.port):
            return False
        if hwnd and privacy.PRIVATE.is_private(hwnd, (exe or "").lower(), title):
            return False
        return not self.audit.is_excluded(exe, title, url)

    def publish_window(self, hwnd: int, pid: int, title: str, exe: str, allowed: bool) -> None:
        """Décision de la collecte (qui connaît l'adresse du site) sur la fenêtre active."""
        self._fg = (hwnd, pid, title, exe, allowed, time.time())

    def _exe(self, hwnd: int, pid: int) -> str:
        key = (hwnd, pid)  # une fenêtre appartient à un seul processus : pas de confusion de pid
        exe = self._exes.get(key)
        if exe is None:
            exe = win32.process_name(pid)
            if len(self._exes) > 500:
                self._exes.clear()
            self._exes[key] = exe
        return exe

    def window(self) -> tuple[int, str, bool]:
        """(hwnd, exe, autorisé) de la fenêtre au premier plan.

        Reprend la décision de la collecte quand c'est la même fenêtre avec le même titre : elle
        tient compte de l'adresse du site (sites exclus). Sinon, l'adresse est relue ici.
        """
        hwnd, pid, title = win32.foreground_window()
        fg = self._fg
        if fg and fg[:3] == (hwnd, pid, title) and time.time() - fg[5] < WINDOW_CACHE_S:
            return hwnd, fg[3], fg[4]
        exe = self._exe(hwnd, pid)
        url = uia.browser_url(hwnd) if exe in privacy.BROWSERS else ""
        return hwnd, exe, self.allowed(exe, title, url, hwnd)

    # -- écriture ------------------------------------------------------------------------
    def emit(self, event: dict) -> None:
        with self._lock:
            self._events.append(event)

    def _event_allowed(self, ev: dict) -> bool:
        """Revérifie les protections et les exclusions au moment d'écrire (elles ont pu changer)."""
        kind, app = ev.get("type"), ev.get("app") or ""
        if kind == "focus":
            return self.allowed(app, ev.get("_title", ev.get("title", "")), ev.get("_url", ev.get("url", "")))
        if kind == "net":
            return self.allowed(app, "", ev.get("host") or "")
        return self.allowed(app) if app else True

    def _admit(self, events: list[dict]) -> list[dict]:
        """Ce qui sera écrit : rien d'antérieur à un effacement, rien hors des jours et heures de
        l'audit, rien d'un logiciel ou d'un site exclu entre-temps, et seulement les champs que le
        niveau actuel autorise. Les captures écartées sont supprimées du disque."""
        au = self._fresh_audit()
        level = au.level
        detailed, complete = level in ("detailed", "complete"), level == "complete"
        in_audit: dict[tuple, bool] = {}

        def during_audit(t: float) -> bool:
            when = datetime.fromtimestamp(t)
            key = (when.date(), when.hour >= int(au["day_end_hour"]))
            if key not in in_audit:
                at = Audit(au.settings, when.date(), when)
                in_audit[key] = at.status == "running" and when.date() in at.days
            return in_audit[key]

        kept: list[dict] = []
        dropped: list[dict] = []
        spans: list[tuple[str, float, float]] = []  # segments refusés : ce qui s'y est passé l'est aussi
        for ev in events:
            t = event_time(ev)
            ok = t is not None and t >= self._erase_cut and during_audit(t) and self._event_allowed(ev)
            (kept if ok else dropped).append(ev)
            if not ok and ev.get("type") == "focus" and t is not None:
                spans.append((ev.get("app") or "", t, event_time({"ts": ev.get("end")}) or t))
        if spans:
            inside = []
            for ev in kept:
                t = event_time(ev)
                if ev.get("type") not in ("focus", "session", "idle") and any(
                    app == ev.get("app") and t0 <= (t or 0) <= t1 for app, t0, t1 in spans
                ):
                    inside.append(ev)
            if inside:
                ids = {id(ev) for ev in inside}
                kept = [ev for ev in kept if id(ev) not in ids]
                dropped += inside

        out: list[dict] = []
        for ev in kept:
            kind = ev.get("type")
            if (kind in ("click", "net") and not detailed) or (kind == "shot" and not complete):
                dropped.append(ev)
                continue
            clean = {k: v for k, v in ev.items() if not k.startswith("_")}
            if kind == "focus":
                if not detailed:
                    clean["title"] = clean["doc_ext"] = ""
                if not complete:
                    clean["url"] = ""
            elif kind in ("copy", "typing") and not complete:
                clean["text"] = ""
            out.append(clean)
        for ev in dropped:
            if ev.get("type") == "shot":
                self._delete_shot(ev.get("file"))
        return out

    @staticmethod
    def _delete_shot(name) -> None:
        name = str(name or "")
        if not name or os.path.basename(name) != name:
            return
        try:
            (data_dir() / "captures" / name).unlink(missing_ok=True)
        except OSError:
            log.warning("capture %s non supprimée", name)

    def flush(self) -> None:
        with self._lock:
            events, self._events = self._events, []
        if not events:
            return
        events = self._admit(events)
        if not events:
            return
        try:
            # la base applique encore une fois le niveau enregistré, sous son verrou d'écriture
            self.db.record(events, self.level())
        except Exception:
            with self._lock:  # base verrouillée, disque plein… : on réessaiera
                self._events[:0] = events
                if len(self._events) > MAX_PENDING:
                    del self._events[: len(self._events) - MAX_PENDING]
            raise

    def on_click(self, t: float) -> None:
        if self.keyboard is not None:
            self.keyboard.on_click(t)

    def on_copy(self, app: str, t: float, text: str) -> None:
        self._last_copy = (app, t)
        self.emit({"type": "copy", "ts": stamp(t), "app": app, "text": text})

    def on_paste(self, app: str, t: float) -> None:
        self.emit({"type": "paste", "ts": stamp(t), "app": app})
        if self._last_copy and t - self._last_copy[1] > COPY_TTL_S:
            self._last_copy = None
        if self.level() != "complete" or not self._last_copy:
            return
        today = date.today()
        if self._pairs_day != today:
            self._pairs, self._pairs_day = {}, today
        pair = (self._last_copy[0], app)
        self._pairs[pair] = self._pairs.get(pair, 0) + 1
        if self._pairs[pair] >= SHOT_PAIR_MIN and t - self._last_shot.get(pair, 0) > SHOT_EVERY_S:
            self._last_shot[pair] = t
            timer = threading.Timer(0.8, self._screenshot, args=(app,))
            timer.daemon = True
            self._timers.add(timer)
            timer.start()

    def _screenshot(self, app: str) -> None:
        """Capture de la fenêtre où l'on vient de coller (niveau Complet).

        Seule la fenêtre elle-même est dessinée (PrintWindow) : une fenêtre privée ou un logiciel
        exclu posé par-dessus n'apparaît jamais sur la capture."""
        try:
            uia.get()
            hwnd, exe, allowed = self.window()
            if not allowed or exe != app or not self.collecting() or self.level() != "complete":
                return
            img = win32.capture_window(hwnd)
            if img is None:
                return
            img.thumbnail((1600, 1600))
            folder = data_dir() / "captures"
            folder.mkdir(exist_ok=True)
            t = time.time()
            name = datetime.fromtimestamp(t).strftime("%Y%m%d-%H%M%S-") + f"{int(t * 1000) % 1000:03d}.jpg"
            img.save(folder / name, "JPEG", quality=70)
            if not self.collecting() or self.level() != "complete":
                self._delete_shot(name)  # niveau baissé ou effacement pendant la capture
                return
            self.emit({"type": "shot", "ts": stamp(t), "app": app, "file": name})
        except Exception:
            log.exception("capture impossible")
        finally:
            self._timers.discard(threading.current_thread())
            uia.release()

    # -- fin d'audit -----------------------------------------------------------------------
    def housekeeping(self) -> None:
        """Efface tout à la date prévue si « Effacer à la fin » est activé."""
        au = self._fresh_audit()
        if au.status == "finished" and au.settings.get("erase_at_end") and au.erase_on and date.today() >= au.erase_on:
            log.info("fin de conservation : effacement des relevés")
            self.db.erase_all()
            folder = data_dir() / "captures"
            for f in folder.glob("*.jpg") if folder.exists() else []:
                f.unlink(missing_ok=True)
            self.reload("erase")

    def writer_loop(self) -> None:
        last_reload = last_house = time.time()
        while not self._stop.wait(FLUSH_S):
            try:
                self.flush()
            except Exception:
                log.exception("écriture impossible")
            now = time.time()
            try:
                if now - last_reload > TRAY_CHECK_S:  # jour suivant, fin de pause… ; icône toujours là ?
                    last_reload = now
                    self.reload()
                    self.refresh_tray(force=True)
                if now - last_house > 3600:
                    last_house = now
                    self.housekeeping()
            except Exception:
                log.exception("entretien impossible")

    # -- tableau de bord ---------------------------------------------------------------------
    def url(self) -> str:
        """Adresse d'ouverture avec un ticket à usage unique : la clé locale ne passe jamais par
        l'historique du navigateur. Sans ticket, la page d'accueil explique comment ouvrir."""
        ticket = getattr(getattr(self.app, "state", None), "ticket", None)
        if callable(ticket):
            try:
                return f"http://{HOST}:{self.port}/ouvrir?t={ticket()}"
            except Exception:
                log.exception("ticket d'ouverture impossible")
        return f"http://{HOST}:{self.port}/"

    def dashboard_ready(self) -> bool:
        return bool(self.server is not None and getattr(self.server, "started", False))

    def open_dashboard(self) -> None:
        self._dashboard_done.wait(SERVER_START_S * 3 + 5)  # démarrage en cours : on l'attend
        if not self.dashboard_ready():
            threading.Thread(
                target=win32.message_box,
                args=("Le tableau de bord de Workprint n’a pas pu démarrer. Le détail est dans workprint.log.",),
                kwargs={"flags": win32.MB_OK | win32.MB_ICONWARN},
                daemon=True,
            ).start()
            return
        webbrowser.open(self.url())

    def serve(self) -> None:
        try:
            import uvicorn

            from workprint_server.app import create_app

            app = create_app(self.db, self.key, self.port, on_change=self.reload)
            self.app = app
            config = uvicorn.Config(
                app,
                host="127.0.0.1",
                port=self.port,
                log_level="warning",
                access_log=False,
                log_config=None,  # sans console, la configuration de journal par défaut plante
                use_colors=False,
            )
            server = uvicorn.Server(config)
            self.server = server
            server.run()
        except (Exception, SystemExit):  # uvicorn appelle sys.exit si le port est pris
            log.exception("tableau de bord arrêté")

    def start_dashboard(self) -> bool:
        """Démarre le tableau de bord et attend qu'il écoute vraiment (3 ports essayés au plus)."""
        for _ in range(3):
            if self._quit.is_set():
                return False
            self.port = free_port()
            self.server = None
            thread = threading.Thread(target=self.serve, name="dashboard", daemon=True)
            thread.start()
            deadline = time.time() + SERVER_START_S
            while time.time() < deadline and thread.is_alive():
                if self.dashboard_ready():
                    return True
                time.sleep(0.05)
            if self.dashboard_ready():
                return True
            if thread.is_alive():
                log.error("le tableau de bord ne répond pas après %d s (port %d)", SERVER_START_S, self.port)
                return False
            log.error("le tableau de bord n'a pas démarré sur le port %d", self.port)
        return False

    # -- icône -------------------------------------------------------------------------------
    def status_text(self) -> str:
        au = self._fresh_audit()
        if au.status == "setup":
            return "Audit pas encore lancé"
        if au.status == "finished":
            return "Audit terminé, plus rien n’est noté"
        if au.paused():
            until = datetime.fromtimestamp(float(au.settings["paused_until"]))
            if until >= PAUSE_FOREVER:
                return "En pause jusqu’à ce que tu reprennes"
            return f"En pause jusqu’à {until_text(until, au.today)}"
        if not au.collecting():
            nxt = next((d for d in au.days if d > au.today), None)
            if nxt is None:
                return "Rien n’est noté aujourd’hui"
            return f"Commence {jour(nxt)}" if au.day_index == 0 else f"Reprend {jour(nxt)}"
        return f"Audit en cours · Jour {au.day_index} sur {len(au.days)}"

    def tray_state(self) -> tuple:
        au = self._fresh_audit()
        return (self.status_text(), au.collecting(), au.paused(), au.status)

    def tray_image(self, phase: float | None = None):
        """Le logo de l'interface (une tige et deux arcs), sans fond : bleu quand l'audit note, gris sinon.
        `phase` (secondes) : image de l'animation où les arcs s'allument l'un après l'autre."""
        from PIL import Image, ImageDraw

        au = self._fresh_audit()
        light = light_taskbar()
        on = au.collecting()
        color = (BLUE if light else BLUE_DARK) if on or au.status == "finished" else (GREY if light else GREY_DARK)
        k = 4  # dessiné 4 fois plus grand puis réduit, pour des bords lisses
        u = 3.2 * k  # une unité du logo (viewBox 24) ; le logo tient entre x = 2 et 22

        def pt(x: float, y: float) -> tuple[float, float]:
            return (x - 2) * u, (y - 13.5) * u + 32 * k

        w = round(2.4 * u)
        big = Image.new("RGBA", (64 * k, 64 * k), (0, 0, 0, 0))
        for n, delay in enumerate(WAVE_DELAYS):
            alpha = 1.0 if phase is None or not on else wave_opacity(phase - delay)
            layer = Image.new("RGBA", big.size, (0, 0, 0, 0))
            draw = ImageDraw.Draw(layer)
            if n == 0:  # tige : M12 21 v-4
                (sx, sy0), (_, sy1) = pt(12, 17), pt(12, 21)
                draw.line((sx, sy0, sx, sy1), fill=color, width=w)
                ends = [(sx, sy0), (sx, sy1)]
            else:  # M7 17 a5 5 0 0 1 10 0 · M3 15 a9 9 0 0 1 18 0
                cy, r = ((17, 5), (15, 9))[n - 1]
                x0, y0 = pt(12 - r, cy - r)
                x1, y1 = pt(12 + r, cy + r)
                draw.arc((x0, y0, x1, y1), 180, 360, fill=color, width=w)
                ends = [pt(12 - r, cy), pt(12 + r, cy)]
            for cx, cy2 in ends:  # bouts arrondis
                draw.ellipse((cx - w / 2, cy2 - w / 2, cx + w / 2, cy2 + w / 2), fill=color)
            if alpha < 1:
                layer.putalpha(layer.getchannel("A").point(lambda a, f=alpha: int(a * f)))
            big.alpha_composite(layer)
        if au.paused():  # deux barres de pause, en bas à droite
            draw = ImageDraw.Draw(big)
            draw.rounded_rectangle((49 * k, 47 * k, 54 * k, 63 * k), radius=2 * k, fill=color)
            draw.rounded_rectangle((58 * k, 47 * k, 63 * k, 63 * k), radius=2 * k, fill=color)
        return big.resize((64, 64), Image.LANCZOS)

    def animate_tray(self) -> None:
        """Pendant que l'audit note, les arcs de l'icône s'allument l'un après l'autre (un cycle de 2,4 s).
        Coupé si Windows demande moins d'animations ; l'icône reste alors fixe et bleue."""
        frames: list = []
        key = None
        step = 0
        checked = 0.0
        moving = True
        while not self._quit.wait(1 / WAVE_FPS):
            if self.icon is None or not self._tray_ready or not self.collecting():
                frames, key = [], None
                continue
            now = time.monotonic()
            if now - checked > 30:
                checked, moving, light = now, animations_on(), light_taskbar()
                if (light, moving) != key:
                    frames, key = [], (light, moving)
            if not moving:
                continue
            if not frames:  # images du cycle, calculées une fois par thème
                frames = [self.tray_image(i / WAVE_FPS) for i in range(int(WAVE_S * WAVE_FPS))]
            with self._tray_lock:
                if self.collecting():
                    try:
                        self.icon.icon = frames[step % len(frames)]
                    except Exception:
                        log.exception("animation de l'icône interrompue")
                        return
            step += 1

    def _tray_notify(self, code: int, flags: int, **fields) -> bool:
        """Shell_NotifyIcon avec son résultat (pystray l'ignore : un ajout refusé à l'ouverture de
        session passerait inaperçu)."""
        from pystray._util import win32 as pw

        icon = self.icon
        data = pw.NOTIFYICONDATAW(
            cbSize=ctypes.sizeof(pw.NOTIFYICONDATAW), hWnd=icon._hwnd, hID=id(icon), uFlags=flags, **fields
        )
        return bool(pw.Shell_NotifyIcon(code, data))

    def _tray_ensure(self) -> bool:
        """Met l'icône à jour dans la zone de notification, ou l'y ajoute si elle n'y est pas (ou
        plus). Vrai si elle y est."""
        icon = self.icon
        try:
            from pystray._util import win32 as pw

            icon._assert_icon_handle()
            handle, tip = icon._icon_handle, icon.title
        except (ImportError, AttributeError):
            if not getattr(self, "_tray_blind", False):
                self._tray_blind = True
                log.warning("pystray sans accès à Shell_NotifyIcon : présence de l'icône non vérifiable")
            icon.visible = True
            return True
        if self._tray_notify(pw.NIM_MODIFY, pw.NIF_ICON | pw.NIF_TIP, hIcon=handle, szTip=tip):
            return True
        ok = self._tray_notify(
            pw.NIM_ADD,
            pw.NIF_MESSAGE | pw.NIF_ICON | pw.NIF_TIP,
            uCallbackMessage=pw.WM_NOTIFY,
            hIcon=handle,
            szTip=tip,
        )
        if ok:
            icon._visible = True  # pystray met ensuite l'icône à jour lui-même
        return ok

    def _set_icon_ok(self, ok: bool) -> None:
        if ok != self._icon_ok:
            if ok:
                log.info("icône visible : la collecte peut tourner")
            else:
                log.error("icône absente de la zone de notification : rien n'est noté tant qu'elle n'est pas visible")
        self._icon_ok = ok
        self._collecting_cache = None

    def refresh_tray(self, force: bool = False) -> None:
        """Met l'icône à jour si son état a changé ; `force` vérifie aussi qu'elle est toujours
        visible (et la remet sinon). Appelé par l'écriture, le tableau de bord et l'icône."""
        if self.icon is None or not self._tray_ready:
            return
        with self._tray_lock:
            state = self.tray_state()
            if state == self._tray_state and self._icon_ok and not force:
                return
            try:
                if state != self._tray_state:
                    self.icon.icon = self.tray_image()
                    self.icon.title = f"Workprint · {state[0]}"
                    self.icon.update_menu()
                ok = self._tray_ensure()
            except Exception:
                log.exception("icône non mise à jour")
                ok = False
            self._set_icon_ok(ok)
            if ok:
                self._tray_state = state

    def _tray_setup(self, icon) -> None:
        """Lancé par pystray une fois sa fenêtre prête : affiche l'icône (en réessayant tant que
        la zone de notification la refuse, par exemple à l'ouverture de session), puis seulement
        démarre la collecte."""
        try:
            delay = 1.0
            while not self._quit.is_set():
                with self._tray_lock:
                    try:
                        ok = self._tray_ensure()
                    except Exception:
                        log.exception("icône non affichée")
                        ok = False
                    self._set_icon_ok(ok)
                if ok:
                    break
                log.warning("zone de notification indisponible : nouvel essai dans %.0f s", delay)
                self._quit.wait(delay)
                delay = min(delay * 2, 30.0)
            if self._quit.is_set():
                icon.stop()
                return
            self._tray_ready = True
            self._ensure_collectors()
            if self._open_now:
                self.open_dashboard()
        except Exception:
            log.exception("démarrage de l'icône")

    def _later(self, fn, *args) -> None:
        """Action de l'icône exécutée à côté : l'icône ne se fige jamais (base occupée…)."""

        def work():
            try:
                fn(*args)
            except Exception:
                log.exception("action de l'icône")

        threading.Thread(target=work, name="tray-action", daemon=True).start()

    def pause(self, minutes: int) -> None:
        until = pause_end(datetime.now(), minutes, int(self.audit["day_start_hour"]))
        self.db.set_settings(paused_until=until.timestamp())
        self.reload()

    def resume(self) -> None:
        self.db.set_settings(paused_until=0)
        self.reload()

    @staticmethod
    def pause_item_text() -> str:
        label = pause_label(date.today())  # « Jusqu’à demain », « Jusqu’à lundi »
        return "Pause " + label[:1].lower() + label[1:]

    def _on_end_session(self, wparam, lparam) -> int:
        """Windows ferme la session (ou ferme Workprint pour une mise à jour, ENDSESSION_CLOSEAPP) :
        tout est écrit avant de rendre la main, puis Workprint s'arrête."""
        if wparam:
            self.finish()
            self.shutdown()
        return 0

    def _on_close(self, wparam, lparam) -> int:
        self._later(self.shutdown)
        return 0

    def _on_taskbar_created(self, wparam, lparam) -> int:
        """L'explorateur a redémarré : l'icône est remise (et la collecte attend qu'elle le soit)."""
        log.info("zone de notification recréée : icône remise")
        self._later(self.refresh_tray, True)
        return 0

    def run_tray(self) -> None:
        import pystray

        item, menu = pystray.MenuItem, pystray.Menu

        def running(_):
            au = self._fresh_audit()
            return au.status == "running" and not au.paused()

        self._tray_state = self.tray_state()
        self.icon = pystray.Icon(
            "Workprint",
            self.tray_image(),
            f"Workprint · {self._tray_state[0]}",
            menu(
                item(lambda _: self.status_text(), None, enabled=False),
                item("Ouvrir le tableau de bord", lambda: self._later(self.open_dashboard), default=True),
                menu.SEPARATOR,
                item("Pause 1 heure", lambda: self._later(self.pause, 60), visible=running),
                item(lambda _: self.pause_item_text(), lambda: self._later(self.pause, 0), visible=running),
                item("Pause jusqu’à ce que je reprenne", lambda: self._later(self.pause, -1), visible=running),
                item("Reprendre", lambda: self._later(self.resume), visible=lambda _: self._fresh_audit().paused()),
                menu.SEPARATOR,
                item("Quitter Workprint", lambda: self._later(self.shutdown)),
            ),
        )
        # Fenêtre cachée de pystray : sans ces messages, elle refuse la fermeture de session
        # (réponse 0 à WM_QUERYENDSESSION) et les derniers relevés seraient perdus.
        handlers = getattr(self.icon, "_message_handlers", None)
        if isinstance(handlers, dict):
            handlers[WM_QUERYENDSESSION] = lambda wparam, lparam: 1
            handlers[WM_ENDSESSION] = self._on_end_session
            handlers[WM_CLOSE] = self._on_close
            try:
                from pystray._util import win32 as pw

                handlers[pw.WM_TASKBARCREATED] = self._on_taskbar_created
            except (ImportError, AttributeError):
                log.warning("pystray : redémarrage de l'explorateur non suivi")
        else:
            log.warning(
                "pystray sans _message_handlers : fermeture de session et redémarrage de l'explorateur non gérés"
            )
        if self._quit.is_set():
            return
        self.icon.run(setup=self._tray_setup)

    # -- collecteurs ---------------------------------------------------------------------------
    def _ensure_collectors(self) -> None:
        """Démarre la collecte une fois l'icône affichée, et seulement si l'audit est en cours (ou
        à venir, ou en pause) : audit pas lancé ou terminé, seuls l'icône et le tableau de bord tournent."""
        with self._parts_lock:
            if self._parts or not self._tray_ready or self._finished or self._quit.is_set():
                return
            if self._fresh_audit().status != "running":
                return
            from .clicks import ClickCollector
            from .keyboard import KeyboardCollector

            self.collector = CollectorThread(self)
            self.keyboard = KeyboardCollector(self)
            self.clicks = ClickCollector(self)
            self._parts = [self.collector, self.keyboard, self.clicks]
            for part in self._parts:
                part.start()
            log.info("collecte démarrée")
        if self.collecting():
            self._session_open = True
            self.emit({"type": "session", "ts": stamp(time.time()), "kind": "start"})

    # -- cycle de vie ------------------------------------------------------------------------
    def shutdown(self) -> None:
        """« Quitter » : ferme l'icône ; run() termine ensuite proprement (voir finish). Avant que
        l'icône tourne, l'arrêt est pris en compte dès qu'elle démarre (ou elle ne démarre pas)."""
        self._quit.set()
        icon = self.icon
        if icon is not None:
            try:
                icon.stop()
            except Exception:
                log.debug("icône déjà fermée", exc_info=True)

    def _watch_events(self) -> None:
        """`Workprint.exe --quitter` demande un arrêt propre ; un second lancement demande
        l'ouverture du tableau de bord (avec un ticket à usage unique)."""
        try:
            handles = [h for h in self._handles if h]
            if not handles:
                return
            while not self._stop.is_set():
                index = win32.wait_any(handles, 1000)
                if index < 0:
                    continue
                if handles[index] == self._handles[0]:
                    log.info("arrêt demandé par --quitter")
                    self.shutdown()
                    return
                self._later(self.open_dashboard)
        except Exception:
            log.exception("surveillance des demandes arrêtée")

    def finish(self) -> None:
        """Arrêt dans l'ordre : collecteurs (qui écrivent leurs derniers relevés), fin de session,
        dernière écriture, puis tableau de bord. Sans effet au second appel."""
        with self._finish_lock, self._parts_lock:
            if self._finished:
                return
            self._finished = True
            parts = list(self._parts)
        for part in parts:
            try:
                part.stop()
            except Exception:
                log.exception("arrêt d'un collecteur")
        for part in parts:
            if isinstance(part, threading.Thread) and part.is_alive():
                part.join(timeout=5)
        if self._session_open and self._audit_collecting():
            self.emit({"type": "session", "ts": stamp(time.time()), "kind": "stop"})
        self._stop.set()
        if self._writer is not None and self._writer is not threading.current_thread():
            self._writer.join(timeout=10)
        try:
            self.flush()
        except Exception:
            log.exception("dernière écriture impossible")
        if self.server is not None:
            self.server.should_exit = True

    def run(self, open_now: bool = False) -> int:
        win32.dpi_aware()
        # Créés avant le tableau de bord : --quitter et un second lancement marchent pendant le démarrage.
        self._handles = [win32.named_event(QUIT_EVENT), win32.named_event(OPEN_EVENT)]
        threading.Thread(target=self._watch_events, name="events", daemon=True).start()
        self._open_now = open_now or self.audit.status == "setup"
        try:
            ready = self.start_dashboard()
        finally:
            self._dashboard_done.set()
        port_file = data_dir() / "port.txt"
        if ready:
            port_file.write_text(str(self.port), encoding="utf-8")
        self._writer = threading.Thread(target=self.writer_loop, name="writer", daemon=True)
        self._writer.start()
        threading.Thread(target=self.animate_tray, name="tray-wave", daemon=True).start()
        try:
            if not self._quit.is_set():
                self.run_tray()  # bloque jusqu'à « Quitter » ; la collecte démarre une fois l'icône affichée
        except Exception:
            log.exception("icône impossible : Workprint s’arrête (rien n’est noté sans icône visible)")
        self.finish()
        try:
            port_file.unlink(missing_ok=True)
        except OSError:
            pass
        log.info("Workprint arrêté")
        return 0


def fatal(message: str) -> None:
    """Erreur au démarrage : une fenêtre en français, jamais une trace Python."""
    try:
        win32.message_box(message, flags=win32.MB_OK | win32.MB_ICONERROR)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    quiet_streams()
    parser = argparse.ArgumentParser(prog="Workprint")
    parser.add_argument("--ouvrir", action="store_true", help="ouvrir le tableau de bord")
    parser.add_argument("--quitter", action="store_true", help="arrêter proprement Workprint")
    args = parser.parse_args(argv)

    if not win32.IS_WINDOWS:
        print("Workprint fonctionne uniquement sous Windows.")
        return 1
    if args.quitter:
        return 0 if win32.signal_event(QUIT_EVENT) else 1
    try:
        setup_logging()
    except Exception:
        fatal("Workprint n’a pas pu démarrer : son dossier de données n’est pas accessible en écriture.")
        return 1
    try:
        mutex = win32.single_instance("Local\\Workprint")
        if mutex is None:  # déjà lancé : on lui demande d'ouvrir le tableau de bord
            if not win32.signal_event(OPEN_EVENT):
                win32.message_box("Workprint tourne déjà. Utilise l’icône près de l’horloge.")
            return 0
        log.info("démarrage Workprint %s", VERSION)
        return Agent(Database(database_path())).run(open_now=args.ouvrir)
    except Exception:
        log.exception("erreur fatale")
        fatal(
            "Workprint s’est arrêté à cause d’une erreur. Rien n’est noté tant qu’il ne tourne pas.\n\n"
            f"Le détail est dans {data_dir() / LOG_NAME}."
        )
        return 1


if __name__ == "__main__":
    sys.exit(main())

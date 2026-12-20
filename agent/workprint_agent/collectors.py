"""Collecteurs : fenêtre active, inactivité, verrouillage, copies, réseau.

Événements produits (écrits dans la base locale par l'agent, voir main.py) ; les heures sont des
secondes depuis 1970 (UTC), au millième :
  focus    {start, end, app, app_name, title, doc_ext, url}   title/doc_ext dès Détaillé, url au Complet
  idle     {start, end}
  session  {ts, kind: start|stop|lock|unlock}
  copy     {ts, app, text}                                   text au Complet seulement
  net      {start, end, app, host, port, samples, lan}       dès Détaillé
"""

from __future__ import annotations

import ipaddress
import json
import logging
import os
import socket
import subprocess
import threading
import time

from . import uia, win32
from .privacy import BROWSERS, PRIVATE, doc_extension

log = logging.getLogger("workprint.collect")

MIN_SEGMENT_S = 1.0
SEGMENT_MAX_S = 300  # un segment est coupé toutes les 5 min pour que le tableau de bord reste à jour
PRIVATE_QUIET_S = 600
URL_REFRESH_S = 10  # l'adresse est relue à chaque changement d'onglet et toutes les 10 s


def stamp(t: float) -> float:
    """Heure écrite dans la base : secondes depuis 1970, au millième (deux clics dans la même
    seconde restent deux clics)."""
    return round(float(t), 3)


def private_browsers() -> set[str]:
    """Navigateurs dont au moins une fenêtre privée est ouverte en ce moment."""
    found: set[str] = set()
    names: dict[int, str] = {}
    for hwnd, pid, title in win32.top_windows():
        exe = names.get(pid)
        if exe is None:
            exe = names[pid] = win32.process_name(pid)
        if exe in BROWSERS and exe not in found and PRIVATE.is_private(hwnd, exe, title):
            found.add(exe)
    return found


class ActivityCollector:
    """Échantillonne la fenêtre active chaque seconde et découpe le temps en segments.

    Un segment fermé n'est écrit qu'une fois qu'une action de la personne (touche, souris) a eu
    lieu après sa fin : si l'inactivité est détectée avant, il est rogné au début de
    l'inactivité, pour que ce temps ne soit pas compté deux fois.
    """

    def __init__(self, agent, sample_s: float = 1.0):
        self.agent = agent
        self.sample_s = sample_s
        self._current: dict | None = None
        self._pending: list[dict] = []
        self._idle_since: float | None = None
        self._locked = False
        self._clip_seq: int | None = None
        self._last: float | None = None  # fin du passage précédent (heure murale, travail compris)
        self._url_key: tuple | None = None
        self._url = ""
        self._url_at = 0.0
        self._icons_done: set[str] = set()

    # -- segments ------------------------------------------------------------------------
    def _close_current(self, end: float) -> None:
        cur, self._current = self._current, None
        if cur is not None:
            cur["end"] = end
            self._pending.append(cur)

    def _emit_segment(self, seg: dict) -> None:
        if seg["end"] - seg["_t0"] < MIN_SEGMENT_S:
            return
        self.agent.emit(
            {
                "type": "focus",
                "start": stamp(seg["_t0"]),
                "end": stamp(seg["end"]),
                "app": seg["app"],
                "app_name": seg["app_name"],
                "title": seg["title"],
                "doc_ext": seg["doc_ext"],
                "url": seg["url"],
                # titre et adresse complets, gardés en mémoire pour revérifier les exclusions avant
                # l'écriture (retirés par l'agent, jamais écrits)
                "_title": seg.get("_title", ""),
                "_url": seg.get("_url", ""),
            }
        )

    def discard(self) -> None:
        """« Tout effacer » : le segment en cours et ceux en attente sont oubliés, sans être écrits."""
        self._current = None
        self._pending = []
        self._idle_since = None
        self._clip_seq = None
        self._url_key, self._url, self._url_at = None, "", 0.0

    def recheck(self) -> None:
        """Les exclusions ont changé : les segments d'un logiciel ou d'un site désormais exclu sont oubliés."""

        def ok(seg):
            return self.agent.allowed(seg["app"], seg.get("_title", ""), seg.get("_url", ""))

        cur = self._current
        if cur is not None and not ok(cur):
            self._current = None
        self._pending = [seg for seg in self._pending if ok(seg)]

    def _release(self, last_input: float | None = None, cut: float | None = None) -> None:
        """Écrit les segments en attente.

        `cut` : début d'une inactivité, les segments sont rognés à cette heure puis écrits.
        `last_input` : dernière action ; seuls les segments finis avant elle sont écrits.
        Sans l'un ni l'autre, tout est écrit tel quel.
        """
        keep = []
        for seg in self._pending:
            if cut is not None:
                seg["end"] = min(seg["end"], cut)
                self._emit_segment(seg)
            elif last_input is None or seg["end"] <= last_input:
                self._emit_segment(seg)
            else:
                keep.append(seg)
        self._pending = keep

    def flush(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        self._close_current(now)
        self._release()
        if self._idle_since is not None:
            self.agent.emit({"type": "idle", "start": stamp(self._idle_since), "end": stamp(now)})
            self._idle_since = None

    def reset(self, now: float | None = None) -> None:
        """La collecte s'arrête (pause, fin de journée…) : tout est écrit, et une copie faite
        pendant l'arrêt ne sera pas notée à la reprise."""
        self.flush(now)
        self._clip_seq = None
        self._last = None

    # -- échantillon ---------------------------------------------------------------------
    def _icon(self, exe: str, path: str) -> None:
        if exe in self._icons_done:
            return
        self._icons_done.add(exe)
        if exe in self.agent.db.has_icon():
            return
        png = win32.exe_icon_png(path)
        if png:
            self.agent.db.set_icon(exe, png)

    def _browser_url(self, hwnd: int, exe: str, title: str, now: float) -> str:
        """Adresse de l'onglet actif, lue à tous les niveaux pour les exclusions (gardée en mémoire ;
        écrite seulement au niveau Complet)."""
        if exe not in BROWSERS:
            return ""
        key = (hwnd, title)
        if key != self._url_key or now - self._url_at >= URL_REFRESH_S:
            self._url_key, self._url, self._url_at = key, uia.browser_url(hwnd), now
        return self._url

    def awake(self, t: float) -> None:
        """Fin d'un passage de la boucle de collecte : le PC était éveillé jusqu'ici."""
        if self._last is not None:
            self._last = max(self._last, t)

    def sample(self, now: float | None = None) -> None:
        now = time.time() if now is None else now
        work = time.monotonic()
        try:
            self._sample(now)
        finally:
            # fin du passage : un passage lent (UI Automation qui tarde) n'est pas pris pour une veille
            self._last = now + (time.monotonic() - work)

    def _sample(self, now: float) -> None:
        last = self._last
        if last is not None and now - last > 3 * self.sample_s:
            # mise en veille ou horloge qui saute : le segment s'arrête au dernier passage
            gap = last + self.sample_s
            self._close_current(gap)
            self._release(cut=gap)
            self._clip_seq = None
            if self._idle_since is None:
                self._idle_since = gap

        locked = win32.session_locked()
        if locked != self._locked:
            self._locked = locked
            self.flush(now)
            self.agent.emit({"type": "session", "ts": stamp(now), "kind": "lock" if locked else "unlock"})
        if locked:
            self._clip_seq = None
            return

        idle = win32.idle_seconds()
        if idle >= self.agent.idle_threshold():
            if self._idle_since is None:
                idle_start = now - idle
                self._close_current(idle_start)
                self._release(cut=idle_start)
                self._idle_since = idle_start
            self._clip_seq = None
            return
        if self._idle_since is not None:
            self.agent.emit({"type": "idle", "start": stamp(self._idle_since), "end": stamp(now)})
            self._idle_since = None
        self._release(last_input=now - idle)

        hwnd, pid, raw_title = win32.foreground_window()
        path = win32.process_path(pid)
        exe = os.path.basename(path).lower() if path else "inconnu"
        level = self.agent.level()
        full_url = self._browser_url(hwnd, exe, raw_title, now)
        allowed = self.agent.allowed(exe, raw_title, full_url, hwnd)
        self.agent.publish_window(hwnd, pid, raw_title, exe, allowed)
        if exe in BROWSERS and PRIVATE.is_private(hwnd, exe, raw_title):
            self.agent.last_private = now
        if not allowed:
            self._close_current(now)  # logiciel exclu ou fenêtre privée : rien n'est noté
            self._clip_seq = None
            return
        self._clipboard(now, hwnd, raw_title, full_url, exe, level)
        self._icon(exe, path)
        detailed = level in ("detailed", "complete")
        title = raw_title[:300] if detailed else ""
        doc_ext = doc_extension(raw_title) if detailed else ""
        url = full_url if level == "complete" else ""

        cur = self._current
        if (
            cur is None
            or (cur["app"], cur["title"], cur["url"]) != (exe, title, url)
            or now - cur["_t0"] > SEGMENT_MAX_S
        ):
            self._close_current(now)
            self._current = {
                "_t0": now,
                "app": exe,
                "app_name": win32.file_description(path),
                "title": title,
                "doc_ext": doc_ext,
                "url": url,
                "_title": raw_title,
                "_url": full_url,
            }

    def _clipboard(self, now: float, fg_hwnd: int, fg_title: str, fg_url: str, fg_exe: str, level: str) -> None:
        """Une copie est attribuée à la fenêtre propriétaire du presse-papiers (à défaut, à la
        fenêtre active), et les protections s'appliquent à CETTE fenêtre : son logiciel, son titre,
        la navigation privée, et l'adresse du site quand c'est la fenêtre active."""
        seq = win32.clipboard_sequence()
        prev, self._clip_seq = self._clip_seq, seq
        if prev is None or seq == prev:
            return  # première lecture après un arrêt : rien n'est noté
        if win32.clipboard_private():
            return
        owner_hwnd, owner_pid = win32.clipboard_owner()
        root = win32.root_window(owner_hwnd) if owner_hwnd else 0
        title = win32.window_title(root) if root and win32.is_window_visible(root) else ""
        if root and title:  # vraie fenêtre (pas une fenêtre cachée du logiciel) : décision sur elle
            hwnd = root
            app = win32.process_name(win32.window_pid(root))
            url = fg_url if root == fg_hwnd else ""
        elif owner_pid:  # fenêtre cachée : on connaît le logiciel, pas la fenêtre
            hwnd, app, title, url = 0, win32.process_name(owner_pid), "", ""
            if app == fg_exe:
                hwnd, title, url = fg_hwnd, fg_title, fg_url
        else:  # propriétaire inconnu : attribuée à la fenêtre active
            hwnd, app, title, url = fg_hwnd, fg_exe, fg_title, fg_url
        if not self.agent.allowed(app, title, url, hwnd):
            return
        if app in BROWSERS and hwnd != root and app in private_browsers():
            return  # on ne sait pas de quelle fenêtre du navigateur vient la copie : on s'abstient
        text = win32.clipboard_text() if level == "complete" else ""
        self.agent.on_copy(app, now, text)


def powershell_path() -> str:
    """Chemin complet de PowerShell : jamais cherché dans le PATH (un powershell.exe déposé dans
    un dossier du PATH ne serait pas lancé)."""
    root = os.environ.get("SYSTEMROOT") or os.environ.get("WINDIR") or r"C:\Windows"
    return os.path.join(root, "System32", "WindowsPowerShell", "v1.0", "powershell.exe")


class DnsCache:
    """Correspondance IP -> nom de domaine, lue dans le cache DNS de Windows (en arrière-plan)."""

    MAX_ENTRIES = 5000

    def __init__(self, refresh_s: int = 120):
        self.refresh_s = refresh_s  # au plus une lecture du cache DNS toutes les 2 min
        self._map: dict[str, str] = {}
        self._pending: set[str] = set()
        self._last = 0.0
        self._refreshing = False

    def _refresh(self) -> None:
        cmd = [
            powershell_path(),
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-DnsClientCache | Where-Object { $_.Type -in 1,28 } | Select-Object Entry,Data | ConvertTo-Json -Compress",
        ]
        try:
            out = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=20,
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            ).stdout
            rows = json.loads(out) if out.strip() else []
            if isinstance(rows, dict):
                rows = [rows]
            fresh = {
                str(row["Data"]): str(row["Entry"]).lower().rstrip(".")
                for row in rows
                if row.get("Data") and row.get("Entry")
            }
            if len(self._map) + len(fresh) > self.MAX_ENTRIES:
                self._map = {}
            self._map.update(fresh)
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            log.debug("cache DNS indisponible : %s", exc)
        finally:
            self._refreshing = False

    def _refresh_async(self) -> None:
        """La lecture du cache DNS (PowerShell, parfois plusieurs secondes) ne bloque jamais l'échantillonnage."""
        if self._refreshing:
            return
        self._refreshing = True
        self._last = time.time()
        threading.Thread(target=self._refresh, name="dns", daemon=True).start()

    def lookup(self, ip: str) -> str:
        if time.time() - self._last > self.refresh_s:
            self._refresh_async()
        name = self._map.get(ip)
        if name is None:
            self._reverse_async(ip)
        return name or ""

    def _reverse_async(self, ip: str) -> None:
        """Repli quand le cache DNS est vide (navigateurs en DNS-over-HTTPS) : résolution inverse."""
        if ip in self._pending or len(self._pending) > 50:
            return
        self._pending.add(ip)

        def work():
            try:
                host = socket.gethostbyaddr(ip)[0].lower().rstrip(".")
                self._map.setdefault(ip, host)
            except OSError:
                self._map.setdefault(ip, "")
            finally:
                self._pending.discard(ip)

        threading.Thread(target=work, daemon=True).start()


class NetworkCollector:
    """Sites visités (dès Détaillé) : connexions TCP établies, agrégées par logiciel et par hôte."""

    def __init__(self, agent):
        self.agent = agent
        self.dns = DnsCache()
        self._agg: dict[tuple[str, str, int], dict] = {}

    def sample(self) -> None:
        try:
            import psutil
        except ImportError:
            return
        now = time.time()
        try:
            conns = psutil.net_connections(kind="tcp")
        except (psutil.AccessDenied, OSError) as exc:
            log.debug("net_connections : %s", exc)
            return
        private = private_browsers()  # tant qu'une fenêtre privée est ouverte, rien de ce navigateur
        if private:
            self.agent.last_private = now
        names: dict[int, str] = {}  # relu à chaque passage : un numéro de processus peut être réutilisé
        for c in conns:
            if c.status != psutil.CONN_ESTABLISHED or not c.raddr or not c.pid:
                continue
            ip = c.raddr.ip
            try:
                addr = ipaddress.ip_address(ip)
            except ValueError:
                continue
            if addr.is_loopback or addr.is_link_local:
                continue
            exe = names.get(c.pid)
            if exe is None:
                try:
                    exe = psutil.Process(c.pid).name().lower()
                except (psutil.Error, OSError):
                    exe = "inconnu"
                names[c.pid] = exe
            if exe in BROWSERS and (exe in private or now - self.agent.last_private < PRIVATE_QUIET_S):
                continue  # une fenêtre privée est (ou était récemment) ouverte : sites du navigateur ignorés
            host = self.dns.lookup(ip) or ip
            if not self.agent.allowed(exe, "", host):
                continue
            key = (exe, host, c.raddr.port)
            agg = self._agg.get(key)
            if agg is None:
                self._agg[key] = {"start": now, "end": now, "samples": 1, "lan": addr.is_private}
            else:
                agg["end"] = now
                agg["samples"] += 1

    def discard(self) -> None:
        """Effacement, ou niveau Essentiel : les connexions en mémoire sont oubliées sans être écrites."""
        self._agg.clear()

    def recheck(self) -> None:
        """Les exclusions ont changé : les connexions d'un logiciel ou d'un site désormais exclu sont oubliées."""
        for key in list(self._agg):
            if not self.agent.allowed(key[0], "", key[1]):
                self._agg.pop(key, None)

    def flush(self) -> None:
        agg_items, self._agg = list(self._agg.items()), {}
        for (exe, host, port), agg in agg_items:
            if not self.agent.allowed(exe, "", host):
                continue  # exclu depuis : rien n'est écrit
            self.agent.emit(
                {
                    "type": "net",
                    "start": stamp(agg["start"]),
                    "end": stamp(agg["end"]),
                    "app": exe,
                    "host": host,
                    "port": port,
                    "samples": agg["samples"],
                    "lan": agg["lan"],
                }
            )


class CollectorThread(threading.Thread):
    """Boucle de collecte : tourne seulement pendant les jours d'audit, hors pause."""

    SAMPLE_S = 1.0
    NETWORK_S = 30
    FLUSH_S = 60

    def __init__(self, agent):
        super().__init__(name="collector", daemon=True)
        self.agent = agent
        self.stop_event = threading.Event()
        self.activity = ActivityCollector(agent, self.SAMPLE_S)
        self.network = NetworkCollector(agent)

    def run(self) -> None:
        try:
            self._loop()
        except Exception:
            log.exception("collecte arrêtée")

    def _loop(self) -> None:
        uia.get()
        last_net = last_flush = 0.0
        was_running = False
        while not self.stop_event.is_set():
            try:
                now = time.time()
                running = self.agent.collecting()
                if running != was_running:
                    if not running:
                        self.activity.reset(now)
                        self.network.flush()
                    was_running = running
                if running:
                    self.activity.sample(now)
                    if self.agent.level() == "essential":
                        self.network.discard()  # niveau baissé : rien de ce qui était en mémoire n'est écrit
                    else:
                        if now - last_net >= self.NETWORK_S:
                            self.network.sample()
                            last_net = now
                        if now - last_flush >= self.FLUSH_S:
                            self.network.flush()
                            last_flush = now
                    self.activity.awake(time.time())
            except Exception:  # un échantillon raté ne doit jamais arrêter l'agent
                log.exception("échec d'échantillonnage")
            self.stop_event.wait(self.SAMPLE_S)
        try:
            self.activity.reset()
            if self.agent.level() != "essential":
                self.network.flush()
        except Exception:
            log.exception("derniers relevés non écrits")

    def discard(self) -> None:
        self.activity.discard()
        self.network.discard()

    def recheck(self) -> None:
        self.activity.recheck()
        self.network.recheck()

    def stop(self) -> None:
        self.stop_event.set()

"""Collecteurs : activité des fenêtres, sessions, presse-papiers (compteur), réseau.

Les événements produits :
  focus    {start, end, app, app_name, title, doc_ext}
  idle     {start, end}
  session  {ts, kind: start|stop|lock|unlock|pause|resume}
  clip     {ts, app}                       -- une copie a eu lieu dans `app`
  net      {start, end, app, host, port, samples, lan}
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
from datetime import UTC, datetime

from . import privacy, win32
from .config import Policy

log = logging.getLogger("workprint.collect")

MIN_SEGMENT_S = 1.0


def iso(ts: float) -> str:
    return datetime.fromtimestamp(ts, UTC).isoformat(timespec="seconds")


class ActivityCollector:
    """Échantillonne la fenêtre active et découpe le temps en segments."""

    def __init__(self, policy: Policy, emit):
        self.policy = policy
        self.emit = emit
        self.excluded = {a.lower() for a in policy.excluded_apps}
        self._current: dict | None = None
        self._idle_since: float | None = None
        self._locked = False
        self._clip_seq = None

    # -- segments --------------------------------------------------------
    def _close_current(self, end: float) -> None:
        cur = self._current
        self._current = None
        if not cur or end - cur["_t0"] < MIN_SEGMENT_S:
            return
        self.emit(
            {
                "type": "focus",
                "start": iso(cur["_t0"]),
                "end": iso(end),
                "app": cur["app"],
                "app_name": cur["app_name"],
                "title": cur["title"],
                "doc_ext": cur["doc_ext"],
            }
        )

    def flush(self, now: float | None = None) -> None:
        now = now or time.time()
        self._close_current(now)
        if self._idle_since is not None:
            self.emit({"type": "idle", "start": iso(self._idle_since), "end": iso(now)})
            self._idle_since = None

    # -- échantillon -----------------------------------------------------
    def sample(self) -> None:
        now = time.time()
        locked = win32.session_locked()
        if locked != self._locked:
            self._locked = locked
            self.flush(now)
            self.emit({"type": "session", "ts": iso(now), "kind": "lock" if locked else "unlock"})
        if locked:
            return

        idle = win32.idle_seconds()
        if idle >= self.policy.idle_threshold_s:
            if self._idle_since is None:
                idle_start = now - idle
                self._close_current(idle_start)
                self._idle_since = idle_start
            return
        if self._idle_since is not None:
            self.emit({"type": "idle", "start": iso(self._idle_since), "end": iso(now)})
            self._idle_since = None

        _, pid, raw_title = win32.foreground_window()
        path = win32.process_path(pid)
        exe = os.path.basename(path).lower() if path else "inconnu"
        title = privacy.filter_title(raw_title, exe, self.policy.title_mode, self.excluded)
        doc_ext = privacy.doc_extension(raw_title) if exe not in self.excluded else ""

        cur = self._current
        # Un segment est aussi coupé toutes les 5 min pour que le serveur reste à jour.
        if cur is None or cur["app"] != exe or cur["title"] != title or now - cur["_t0"] > 300:
            self._close_current(now)
            self._current = {
                "_t0": now,
                "app": exe,
                "app_name": win32.file_description(path),
                "title": title,
                "doc_ext": doc_ext,
            }

        if self.policy.collect_clipboard_events:
            seq = win32.clipboard_sequence()
            if self._clip_seq is not None and seq != self._clip_seq:
                self.emit({"type": "clip", "ts": iso(now), "app": exe})
            self._clip_seq = seq


class DnsCache:
    """Correspondance IP -> nom de domaine, lue dans le cache DNS de Windows."""

    def __init__(self, refresh_s: int = 120):
        self.refresh_s = refresh_s
        self._map: dict[str, str] = {}
        self._pending: set[str] = set()
        self._last = 0.0

    def _refresh(self) -> None:
        cmd = [
            "powershell",
            "-NoProfile",
            "-NonInteractive",
            "-Command",
            "Get-DnsClientCache | Where-Object { $_.Type -in 1,28 } | "
            "Select-Object Entry,Data | ConvertTo-Json -Compress",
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
            for row in rows:
                if row.get("Data") and row.get("Entry"):
                    self._map[str(row["Data"])] = str(row["Entry"]).lower().rstrip(".")
        except (OSError, ValueError, subprocess.SubprocessError) as exc:
            log.debug("cache DNS indisponible : %s", exc)
        self._last = time.time()

    def lookup(self, ip: str) -> str:
        if time.time() - self._last > self.refresh_s or (ip not in self._map and time.time() - self._last > 15):
            self._refresh()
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
    """Agrège les connexions TCP établies par application et par hôte distant."""

    def __init__(self, policy: Policy, emit):
        self.policy = policy
        self.emit = emit
        self.excluded = {a.lower() for a in policy.excluded_apps}
        self.dns = DnsCache()
        self._agg: dict[tuple[str, str, int], dict] = {}
        self._names: dict[int, str] = {}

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
            exe = self._names.get(c.pid)
            if exe is None:
                try:
                    exe = psutil.Process(c.pid).name().lower()
                except (psutil.Error, OSError):
                    exe = "inconnu"
                self._names[c.pid] = exe
            if exe in self.excluded:
                continue
            host = self.dns.lookup(ip) or ip
            key = (exe, host, c.raddr.port)
            agg = self._agg.get(key)
            if agg is None:
                self._agg[key] = {"start": now, "end": now, "samples": 1, "lan": addr.is_private}
            else:
                agg["end"] = now
                agg["samples"] += 1
        if len(self._names) > 2000:
            self._names.clear()

    def flush(self) -> None:
        for (exe, host, port), agg in self._agg.items():
            self.emit(
                {
                    "type": "net",
                    "start": iso(agg["start"]),
                    "end": iso(agg["end"]),
                    "app": exe,
                    "host": host,
                    "port": port,
                    "samples": agg["samples"],
                    "lan": agg["lan"],
                }
            )
        self._agg.clear()


class CollectorThread(threading.Thread):
    """Boucle principale de collecte, pilotée par la politique et l'état de pause."""

    def __init__(self, policy: Policy, emit, is_paused, is_active):
        super().__init__(name="collector", daemon=True)
        self.policy = policy
        self.emit = emit
        self.is_paused = is_paused
        self.is_active = is_active
        self.stop_event = threading.Event()
        self.activity = ActivityCollector(policy, emit)
        self.network = NetworkCollector(policy, emit) if policy.collect_network else None
        self.clicks = None
        if policy.collect_clicks:
            from .clicks import ClickCollector

            self.clicks = ClickCollector(policy, emit, lambda: self._running and not self.activity._locked)
        self._running = False

    def run(self) -> None:
        if self.clicks:
            self.clicks.start()
        last_net = last_flush = 0.0
        was_running = False
        while not self.stop_event.is_set():
            now = time.time()
            running = self.is_active() and not self.is_paused()
            self._running = running
            if running != was_running:
                if not running:
                    self.activity.flush(now)
                    if self.network:
                        self.network.flush()
                was_running = running
            if running:
                try:
                    self.activity.sample()
                    if self.network and now - last_net >= self.policy.network_interval_s:
                        self.network.sample()
                        last_net = now
                    if self.network and now - last_flush >= self.policy.upload_interval_s:
                        self.network.flush()
                        last_flush = now
                except Exception:  # un échantillon raté ne doit jamais arrêter l'agent
                    log.exception("échec d'échantillonnage")
            self.stop_event.wait(self.policy.sample_interval_s)
        self.activity.flush()
        if self.network:
            self.network.flush()

    def stop(self) -> None:
        self.stop_event.set()
        if self.clicks:
            self.clicks.stop()

"""Point d'entrée de l'agent Workprint.

Usage :
  WorkprintAgent.exe              démarrage normal (lancé à l'ouverture de session)
  WorkprintAgent.exe --consent    réafficher l'écran d'accord (changer d'avis)
  WorkprintAgent.exe --status     afficher l'état local et quitter
"""

from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import platform
import subprocess
import sys
import threading
import time
from datetime import UTC, date, datetime

from . import privacy, win32
from .buffer import EventBuffer
from .client import Client, ServerError
from .collectors import CollectorThread, iso
from .config import AGENT_VERSION, MachineConfig, Policy, State, machine_config_path, user_data_dir
from .consent import ask_consent, information_text

log = logging.getLogger("workprint")
POLICY_REFRESH_S = 3600


def setup_logging() -> None:
    handler = logging.handlers.RotatingFileHandler(
        user_data_dir() / "agent.log", maxBytes=1_000_000, backupCount=2, encoding="utf-8"
    )
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s: %(message)s"))
    root = logging.getLogger()
    root.addHandler(handler)
    root.setLevel(logging.INFO)
    if not getattr(sys, "frozen", False) and sys.stderr:
        root.addHandler(logging.StreamHandler())


def _parse_day(value: str) -> date | None:
    try:
        return date.fromisoformat(value[:10]) if value else None
    except ValueError:
        return None


class Agent:
    def __init__(self, cfg: MachineConfig, state: State):
        self.cfg = cfg
        self.state = state
        self.client = Client(cfg, state.agent_id)
        self.buffer = EventBuffer(user_data_dir() / "buffer.sqlite")
        self.policy: Policy | None = None
        self.collector: CollectorThread | None = None
        self.stop_event = threading.Event()
        self.restart_requested = False
        self.icon = None
        self.last_upload_ok: float | None = None

    # -- politique -------------------------------------------------------
    def load_policy(self, wait: bool = True) -> Policy | None:
        while not self.stop_event.is_set():
            try:
                raw = self.client.policy()
                self.state.set(policy=raw)
                return Policy.from_dict(raw)
            except ServerError as exc:
                cached = self.state.cached_policy()
                if cached:
                    log.warning("politique depuis le cache (%s)", exc)
                    return cached
                if not wait:
                    return None
                log.warning("en attente du serveur : %s", exc)
                self.stop_event.wait(60)
        return None

    def in_audit_window(self) -> bool:
        p = self.policy
        today = date.today()
        start, end = _parse_day(p.audit_start), _parse_day(p.audit_end)
        return (start is None or today >= start) and (end is None or today <= end)

    def audit_over(self) -> bool:
        end = _parse_day(self.policy.audit_end)
        return end is not None and date.today() > end

    # -- accord ----------------------------------------------------------
    def ensure_consent(self, force: bool = False) -> bool:
        key = self.policy.consent_key()
        status = self.state.get("consent")
        if not force and self.state.get("consent_key") == key:
            return status == "accepted"
        accepted, dept = ask_consent(self.policy, self.state.get("department", ""))
        self.state.set(
            consent="accepted" if accepted else "refused",
            consent_key=key,
            consent_at=datetime.now(UTC).isoformat(timespec="seconds"),
            department=dept,
            registered_key=None,
        )
        log.info("accord : %s", "accepté" if accepted else "refusé")
        return accepted

    def identity(self) -> dict:
        p = self.policy
        user = os.environ.get("USERNAME", "inconnu")
        domain = os.environ.get("USERDOMAIN", "")
        machine = platform.node()
        ident = {
            "agent_id": self.state.agent_id,
            "mode": p.privacy_mode,
            "department": self.state.get("department", ""),
            "consent_at": self.state.get("consent_at"),
            "agent_version": AGENT_VERSION,
            "os": platform.platform(),
            "policy_version": p.policy_version,
        }
        if p.privacy_mode == "named":
            ident.update(
                username=f"{domain}\\{user}" if domain else user,
                display_name=win32.user_display_name() or user,
                machine=machine,
            )
        else:
            salt = p.pseudonym_salt or "workprint"
            ident.update(
                user_key=privacy.pseudonym(salt, f"{domain}\\{user}"), machine_key=privacy.pseudonym(salt, machine)
            )
        return ident

    def register_if_needed(self) -> None:
        key = self.policy.consent_key()
        if self.state.get("registered_key") == key:
            return
        try:
            resp = self.client.register(self.identity())
            self.state.set(registered_key=key, alias=resp.get("alias", ""))
            log.info("enregistré auprès du serveur (%s)", resp.get("alias", ""))
        except ServerError as exc:
            log.warning("enregistrement différé : %s", exc)

    # -- pause -----------------------------------------------------------
    def is_paused(self) -> bool:
        until = self.state.get("paused_until") or 0
        return time.time() < until

    def pause(self, seconds: int) -> None:
        self.state.set(paused_until=time.time() + seconds)
        self.emit({"type": "session", "ts": iso(time.time()), "kind": "pause"})
        self.refresh_tray()

    def resume(self) -> None:
        self.state.set(paused_until=0)
        self.emit({"type": "session", "ts": iso(time.time()), "kind": "resume"})
        self.refresh_tray()

    def status_text(self) -> str:
        if self.audit_over():
            return "Audit terminé - collecte arrêtée"
        if not self.in_audit_window():
            return f"En attente du début de l'audit ({self.policy.audit_start})"
        if self.is_paused():
            until = datetime.fromtimestamp(self.state.get("paused_until"))
            return f"En pause jusqu'à {until:%H:%M}"
        return "Collecte active"

    # -- boucle d'envoi ----------------------------------------------------
    def emit(self, event: dict) -> None:
        self.buffer.push(event)

    def upload_once(self) -> None:
        if self.state.get("registered_key") != self.policy.consent_key():
            return
        while True:
            ids, events = self.buffer.peek(2000)
            if not events:
                return
            self.client.ingest(events)
            self.buffer.ack(ids)
            self.last_upload_ok = time.time()
            if len(events) < 2000:
                return

    def uploader_loop(self) -> None:
        last_policy = time.time()
        while not self.stop_event.wait(self.policy.upload_interval_s):
            try:
                self.register_if_needed()
                self.upload_once()
                if time.time() - last_policy > POLICY_REFRESH_S:
                    last_policy = time.time()
                    fresh = self.load_policy(wait=False)
                    if fresh and fresh.consent_key() != self.policy.consent_key():
                        log.info("politique modifiée : nouvel accord nécessaire")
                        self.restart_requested = True
                        self.shutdown()
                        return
                    if fresh:
                        self.policy = fresh
            except ServerError as exc:
                log.warning("envoi différé : %s (%d en attente)", exc, self.buffer.count())
                if exc.status == 409:
                    # le serveur ne nous connaît plus ou le mode a changé : on revérifie
                    self.state.set(registered_key=None)
                    fresh = self.load_policy(wait=False)
                    if fresh and fresh.consent_key() != self.policy.consent_key():
                        self.restart_requested = True
                        self.shutdown()
                        return
            if self.audit_over():
                log.info("fin de la période d'audit")
                self.shutdown()
                return
            self.refresh_tray()

    # -- retrait -----------------------------------------------------------
    def withdraw(self) -> None:
        answer = win32.message_box(
            "Retirer votre accord arrête la collecte sur ce poste et demande l'effacement "
            "de vos données sur le serveur d'audit.\n\nConfirmer ?",
            "Workprint - retirer mon accord",
            win32.MB_YESNO | win32.MB_ICONWARN,
        )
        if answer != win32.IDYES:
            return
        if self.collector:
            self.collector.stop()
            self.collector.join(timeout=5)
        self.buffer.clear()
        try:
            self.client.withdraw()
            erased = True
        except ServerError:
            erased = False
        self.state.set(consent="withdrawn", pending_withdraw=not erased)
        win32.message_box(
            "Votre accord est retiré. "
            + (
                "Vos données ont été effacées du serveur."
                if erased
                else "L'effacement sera demandé dès que le serveur sera joignable."
            )
        )
        self.shutdown()

    # -- icône de notification ----------------------------------------------
    def refresh_tray(self) -> None:
        if self.icon is not None:
            try:
                self.icon.title = f"Workprint - {self.status_text()}"
                self.icon.update_menu()
            except Exception:
                pass

    def run_tray(self) -> None:
        try:
            import pystray
            from PIL import Image, ImageDraw
        except ImportError:
            log.warning("pystray indisponible : pas d'icône")
            self.stop_event.wait()
            return

        # logo Workprint : empreinte stylisée (arcs concentriques) sur fond violet,
        # dessinée en 256 px puis réduite pour des bords lisses
        k = 4
        big = Image.new("RGBA", (64 * k, 64 * k), (0, 0, 0, 0))
        draw = ImageDraw.Draw(big)
        draw.rounded_rectangle((2 * k, 2 * k, 62 * k, 62 * k), radius=15 * k, fill=(106, 76, 226, 255))
        cx, cy, w = 32 * k, 40 * k, 5 * k
        for r in (18 * k, 9 * k):
            draw.arc((cx - r, cy - r, cx + r, cy + r), 180, 360, fill="white", width=w)
        for x0, y1 in (
            (cx - 18 * k + w // 2, 50 * k),
            (cx + 18 * k - w // 2, 45 * k),
            (cx - 9 * k + w // 2, 48 * k),
            (cx + 9 * k - w // 2, 52 * k),
        ):
            draw.line((x0, cy, x0, y1), fill="white", width=w)
        draw.line((cx, cy - k, cx, 55 * k), fill="white", width=w)
        img = big.resize((64, 64), Image.LANCZOS)

        item, menu = pystray.MenuItem, pystray.Menu
        self.icon = pystray.Icon(
            "Workprint",
            img,
            f"Workprint - {self.status_text()}",
            menu(
                item(lambda _: self.status_text(), None, enabled=False),
                menu.SEPARATOR,
                item("Pause 1 heure", lambda: self.pause(3600), visible=lambda _: not self.is_paused()),
                item(
                    "Pause jusqu'à demain",
                    lambda: self.pause(self._seconds_to_tomorrow()),
                    visible=lambda _: not self.is_paused(),
                ),
                item("Reprendre la collecte", lambda: self.resume(), visible=lambda _: self.is_paused()),
                menu.SEPARATOR,
                item("Ce qui est collecté…", lambda: win32.message_box(information_text(self.policy))),
                item("Retirer mon accord…", lambda: threading.Thread(target=self.withdraw, daemon=True).start()),
            ),
        )
        self.icon.run()

    @staticmethod
    def _seconds_to_tomorrow() -> int:
        now = datetime.now()
        tomorrow = datetime(now.year, now.month, now.day).timestamp() + 86400 + 7 * 3600
        return int(tomorrow - now.timestamp())

    # -- cycle de vie -------------------------------------------------------
    def shutdown(self) -> None:
        self.stop_event.set()
        if self.icon is not None:
            try:
                self.icon.stop()
            except Exception:
                pass

    def run(self, force_consent: bool = False) -> int:
        if self.state.get("pending_withdraw"):
            try:
                self.client.withdraw()
                self.state.set(pending_withdraw=False)
            except ServerError:
                pass
        self.policy = self.load_policy()
        if self.policy is None:
            return 0
        if self.audit_over():
            log.info("audit terminé : l'agent ne collecte plus")
            return 0
        if self.state.get("consent") == "withdrawn" and not force_consent:
            return 0
        if not self.ensure_consent(force=force_consent):
            return 0

        self.register_if_needed()
        self.emit({"type": "session", "ts": iso(time.time()), "kind": "start"})
        self.collector = CollectorThread(self.policy, self.emit, self.is_paused, self.in_audit_window)
        self.collector.start()
        uploader = threading.Thread(target=self.uploader_loop, name="uploader", daemon=True)
        uploader.start()

        self.run_tray()  # bloque jusqu'à l'arrêt

        self.stop_event.set()
        if self.collector.is_alive():
            self.collector.stop()
            self.collector.join(timeout=5)
        if self.state.get("consent") == "accepted":
            self.emit({"type": "session", "ts": iso(time.time()), "kind": "stop"})
            try:
                self.upload_once()
            except ServerError:
                pass
        self.buffer.close()
        if self.restart_requested:
            relaunch()
        return 0


def relaunch() -> None:
    args = [sys.executable] if getattr(sys, "frozen", False) else [sys.executable, "-m", "workprint_agent"]
    subprocess.Popen(args, close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="WorkprintAgent")
    parser.add_argument("--consent", action="store_true", help="réafficher l'écran d'accord")
    parser.add_argument("--status", action="store_true", help="afficher l'état local")
    args = parser.parse_args(argv)

    setup_logging()
    if not win32.IS_WINDOWS:
        print("L'agent Workprint fonctionne uniquement sous Windows.")
        return 1

    state = State()
    if args.status:
        buffered = EventBuffer(user_data_dir() / "buffer.sqlite").count()
        win32.message_box(
            f"Identifiant agent : {state.agent_id}\nAccord : {state.get('consent', 'aucun')}\n"
            f"Alias : {state.get('alias', '-')}\nÉvénements en attente d'envoi : {buffered}"
        )
        return 0

    mutex = win32.single_instance("Local\\WorkprintAgent")
    if mutex is None:
        if args.consent:
            win32.message_box("Workprint tourne déjà. Utilisez l'icône près de l'horloge.")
        return 0

    try:
        cfg = MachineConfig.load()
    except (FileNotFoundError, KeyError, ValueError) as exc:
        log.error("configuration introuvable (%s) : %s", machine_config_path(), exc)
        return 2

    log.info("démarrage Workprint %s", AGENT_VERSION)
    return Agent(cfg, state).run(force_consent=args.consent)


if __name__ == "__main__":
    sys.exit(main())

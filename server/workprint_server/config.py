"""Configuration du serveur : data/server.json (créé par `python -m workprint_server init`)."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
from pathlib import Path

DEFAULT_POLICY = {
    "org_name": "Votre entreprise",
    "contact": "",
    "purpose": "Cartographier les outils et les tâches répétitives avant l'audit de transformation",
    "privacy_mode": "pseudonymized",
    "title_mode": "redacted",
    "audit_start": "",
    "audit_end": "",
    "departments": ["Direction", "Comptabilité", "Commercial", "Administration", "Production", "Logistique"],
    "collect_network": True,
    "collect_clipboard_events": True,
    "collect_clicks": False,
    "excluded_apps": [],
    "idle_threshold_s": 120,
    "sample_interval_s": 1.0,
    "network_interval_s": 30,
    "upload_interval_s": 60,
    "policy_version": 1,
}

EDITABLE_POLICY_KEYS = {
    "org_name",
    "contact",
    "purpose",
    "privacy_mode",
    "title_mode",
    "audit_start",
    "audit_end",
    "departments",
    "collect_network",
    "collect_clipboard_events",
    "collect_clicks",
    "excluded_apps",
    "idle_threshold_s",
}


# Ancien nom du produit (avant Workprint) : on reprend ses données et réglages sans rien perdre.
LEGACY_NAME = "taskscope"


def data_dir() -> Path:
    env = os.environ.get("WORKPRINT_DATA") or os.environ.get(f"{LEGACY_NAME.upper()}_DATA")
    path = Path(env) if env else Path.cwd() / "data"
    path.mkdir(parents=True, exist_ok=True)
    return path


def database_path() -> Path:
    """Chemin de la base ; renomme l'ancienne base (taskscope.sqlite) si elle est seule."""
    folder = data_dir()
    new = folder / "workprint.sqlite"
    old = folder / f"{LEGACY_NAME}.sqlite"
    if not new.exists() and old.exists():
        for suffix in ("", "-wal", "-shm"):
            src = folder / f"{LEGACY_NAME}.sqlite{suffix}"
            if src.exists():
                src.rename(folder / f"workprint.sqlite{suffix}")
    return new


def hash_password(password: str, salt: str | None = None) -> str:
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 200_000).hex()
    return f"pbkdf2${salt}${digest}"


def check_password(password: str, stored: str) -> bool:
    try:
        _, salt, _ = stored.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(password, salt), stored)


class ServerConfig:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "server.json"
        self._lock = threading.Lock()
        self.data = json.loads(self.path.read_text(encoding="utf-8-sig"))
        merged = dict(DEFAULT_POLICY)
        merged.update(self.data.get("policy", {}))
        self.data["policy"] = merged

    @classmethod
    def initialize(
        cls, path: Path | None = None, admin_password: str | None = None, org_name: str | None = None
    ) -> tuple[ServerConfig, dict]:
        path = path or data_dir() / "server.json"
        if path.exists():
            raise FileExistsError(path)
        password = admin_password or secrets.token_urlsafe(12)
        policy = dict(DEFAULT_POLICY)
        if org_name:
            policy["org_name"] = org_name
        data = {
            "host": "0.0.0.0",
            "port": 8765,
            "timezone": "Europe/Paris",
            "ssl_certfile": "",
            "ssl_keyfile": "",
            "retention_days": 120,
            "min_group_size": 3,
            "enroll_token": secrets.token_urlsafe(32),
            "admin_user": "admin",
            "admin_password_hash": hash_password(password),
            "pseudonym_salt": secrets.token_hex(32),
            "policy": policy,
        }
        path.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        return cls(path), {"admin_user": "admin", "admin_password": password, "enroll_token": data["enroll_token"]}

    def save(self) -> None:
        with self._lock:
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.path)

    def __getitem__(self, key):
        return self.data[key]

    def get(self, key, default=None):
        return self.data.get(key, default)

    @property
    def policy(self) -> dict:
        return self.data["policy"]

    def agent_policy(self) -> dict:
        """Politique envoyée aux agents (inclut le sel de pseudonymisation)."""
        out = dict(self.policy)
        out["pseudonym_salt"] = self.data["pseudonym_salt"]
        return out

    def update_policy(self, changes: dict) -> dict:
        policy = self.policy
        consent_relevant = False
        for key, value in changes.items():
            if key not in EDITABLE_POLICY_KEYS:
                continue
            if key == "privacy_mode" and value not in ("pseudonymized", "named"):
                raise ValueError("privacy_mode doit valoir 'pseudonymized' ou 'named'")
            if key == "title_mode" and value not in ("full", "redacted", "none"):
                raise ValueError("title_mode doit valoir 'full', 'redacted' ou 'none'")
            if policy.get(key) != value:
                if key in (
                    "purpose",
                    "collect_network",
                    "collect_clipboard_events",
                    "collect_clicks",
                    "excluded_apps",
                    "audit_start",
                    "audit_end",
                    "org_name",
                ):
                    consent_relevant = True
                policy[key] = value
        if consent_relevant:
            # l'information donnée aux salariés change : nouvel accord demandé
            policy["policy_version"] = int(policy.get("policy_version", 1)) + 1
        self.save()
        return policy

"""Configuration de l'agent.

- Configuration machine (écrite par le script d'installation) :
  %PROGRAMDATA%\\Workprint\\agent.json  -> server_url, enroll_token, verify_tls
- Politique de collecte : fournie par le serveur (GET /api/v1/policy), mise en cache.
- État utilisateur (accord, identifiant, service) : %LOCALAPPDATA%\\Workprint\\state.json
"""

from __future__ import annotations

import json
import os
import uuid
from dataclasses import asdict, dataclass, field
from pathlib import Path

AGENT_VERSION = "1.0.0"


# Ancien nom du produit (avant Workprint) : on reprend la configuration et l'accord existants.
LEGACY_NAME = "TaskScope"


def machine_config_path() -> Path:
    override = os.environ.get("WORKPRINT_AGENT_CONFIG")
    if override:
        return Path(override)
    base = Path(os.environ.get("PROGRAMDATA", r"C:\ProgramData"))
    path = base / "Workprint" / "agent.json"
    legacy = base / LEGACY_NAME / "agent.json"
    return legacy if not path.exists() and legacy.exists() else path


def user_data_dir() -> Path:
    override = os.environ.get("WORKPRINT_USER_DIR")
    if override:
        base = Path(override)
    else:
        local = Path(os.environ.get("LOCALAPPDATA", Path.home()))
        base, legacy = local / "Workprint", local / LEGACY_NAME
        if not base.exists() and legacy.exists():
            try:
                legacy.rename(base)  # garde l'identifiant et l'accord déjà donnés
            except OSError:
                base = legacy
    base.mkdir(parents=True, exist_ok=True)
    return base


@dataclass
class MachineConfig:
    server_url: str
    enroll_token: str
    verify_tls: bool = True

    @classmethod
    def load(cls) -> MachineConfig:
        path = machine_config_path()
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        return cls(
            server_url=data["server_url"].rstrip("/"),
            enroll_token=data["enroll_token"],
            verify_tls=bool(data.get("verify_tls", True)),
        )


@dataclass
class Policy:
    """Politique de collecte définie par l'administrateur sur le serveur."""

    org_name: str = "Votre entreprise"
    contact: str = ""
    purpose: str = "Audit des usages informatiques avant transformation"
    privacy_mode: str = "pseudonymized"  # "pseudonymized" | "named"
    title_mode: str = "redacted"  # "full" | "redacted" | "none"
    audit_start: str = ""  # ISO date, vide = immédiat
    audit_end: str = ""  # ISO date, vide = pas de fin
    departments: list[str] = field(default_factory=list)
    collect_network: bool = True
    collect_clipboard_events: bool = True
    collect_clicks: bool = False  # élément d'interface cliqué (type + libellé de commande)
    excluded_apps: list[str] = field(default_factory=list)  # exe en minuscules
    idle_threshold_s: int = 120
    sample_interval_s: float = 1.0
    network_interval_s: int = 30
    upload_interval_s: int = 60
    policy_version: int = 1
    pseudonym_salt: str = ""

    @classmethod
    def from_dict(cls, data: dict) -> Policy:
        known = {k: v for k, v in data.items() if k in cls.__dataclass_fields__}
        return cls(**known)

    def to_dict(self) -> dict:
        return asdict(self)

    def consent_key(self) -> str:
        """Change si l'utilisateur doit redonner son accord."""
        return f"{self.policy_version}:{self.privacy_mode}:{self.title_mode}"


class State:
    """État local de l'utilisateur, persisté en JSON."""

    def __init__(self, path: Path | None = None):
        self.path = path or user_data_dir() / "state.json"
        try:
            self.data = json.loads(self.path.read_text(encoding="utf-8"))
        except (FileNotFoundError, ValueError):
            self.data = {}
        if "agent_id" not in self.data:
            self.data["agent_id"] = str(uuid.uuid4())
            self.save()

    def save(self) -> None:
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(self.path)

    def get(self, key, default=None):
        return self.data.get(key, default)

    def set(self, **values) -> None:
        self.data.update(values)
        self.save()

    @property
    def agent_id(self) -> str:
        return self.data["agent_id"]

    def cached_policy(self) -> Policy | None:
        raw = self.data.get("policy")
        return Policy.from_dict(raw) if raw else None

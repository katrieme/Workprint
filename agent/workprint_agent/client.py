"""Communication avec le serveur central (stdlib uniquement)."""

from __future__ import annotations

import json
import logging
import ssl
import urllib.error
import urllib.request

from .config import MachineConfig

log = logging.getLogger("workprint.client")


class ServerError(Exception):
    def __init__(self, message: str, status: int | None = None):
        super().__init__(message)
        self.status = status


class Client:
    def __init__(self, cfg: MachineConfig, agent_id: str):
        self.cfg = cfg
        self.agent_id = agent_id
        self._ctx = None
        if cfg.server_url.startswith("https") and not cfg.verify_tls:
            self._ctx = ssl.create_default_context()
            self._ctx.check_hostname = False
            self._ctx.verify_mode = ssl.CERT_NONE

    def _request(self, method: str, path: str, body: dict | None = None, timeout: int = 20) -> dict:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(self.cfg.server_url + path, data=data, method=method)
        req.add_header("Authorization", f"Bearer {self.cfg.enroll_token}")
        req.add_header("X-Agent-Id", self.agent_id)
        if data is not None:
            req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=self._ctx) as resp:
                raw = resp.read()
                return json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raise ServerError(f"HTTP {exc.code} sur {path}", exc.code) from exc
        except (urllib.error.URLError, OSError, ValueError) as exc:
            raise ServerError(f"serveur injoignable : {exc}") from exc

    def policy(self) -> dict:
        return self._request("GET", "/api/v1/policy")

    def register(self, identity: dict) -> dict:
        return self._request("POST", "/api/v1/register", identity)

    def ingest(self, events: list[dict]) -> dict:
        return self._request("POST", "/api/v1/ingest", {"agent_id": self.agent_id, "events": events}, timeout=60)

    def withdraw(self) -> dict:
        return self._request("POST", "/api/v1/withdraw", {"agent_id": self.agent_id})

"""Base SQLite du serveur. Les horodatages sont stockés en secondes epoch (UTC)."""

from __future__ import annotations

import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS agents (
    agent_id TEXT PRIMARY KEY,
    alias TEXT, mode TEXT,
    username TEXT, display_name TEXT, machine TEXT,
    user_key TEXT, machine_key TEXT,
    department TEXT DEFAULT '',
    consent_at TEXT, first_seen REAL, last_seen REAL,
    agent_version TEXT, os TEXT, policy_version INTEGER,
    withdrawn_at REAL
);
CREATE TABLE IF NOT EXISTS focus (
    agent_id TEXT, t0 REAL, t1 REAL, dur REAL,
    app TEXT, app_name TEXT, title TEXT, doc_ext TEXT,
    UNIQUE(agent_id, t0, app)
);
CREATE INDEX IF NOT EXISTS focus_agent_t0 ON focus(agent_id, t0);
CREATE INDEX IF NOT EXISTS focus_t0 ON focus(t0);
CREATE TABLE IF NOT EXISTS idle (agent_id TEXT, t0 REAL, t1 REAL, dur REAL, UNIQUE(agent_id, t0));
CREATE TABLE IF NOT EXISTS sessions (agent_id TEXT, ts REAL, kind TEXT, UNIQUE(agent_id, ts, kind));
CREATE TABLE IF NOT EXISTS clips (agent_id TEXT, ts REAL, app TEXT, UNIQUE(agent_id, ts, app));
CREATE INDEX IF NOT EXISTS clips_agent_ts ON clips(agent_id, ts);
CREATE TABLE IF NOT EXISTS clicks (
    agent_id TEXT, ts REAL, app TEXT, control TEXT, name TEXT, automation_id TEXT,
    UNIQUE(agent_id, ts, app)
);
CREATE INDEX IF NOT EXISTS clicks_agent_ts ON clicks(agent_id, ts);
CREATE TABLE IF NOT EXISTS net (
    agent_id TEXT, t0 REAL, t1 REAL, app TEXT, host TEXT, port INTEGER, samples INTEGER, lan INTEGER,
    UNIQUE(agent_id, t0, app, host, port)
);
CREATE INDEX IF NOT EXISTS net_t0 ON net(t0);
CREATE TABLE IF NOT EXISTS labels (
    kind TEXT, key TEXT, label TEXT, category TEXT, source TEXT,
    PRIMARY KEY (kind, key)
);
"""

DATA_TABLES = ("focus", "idle", "sessions", "clips", "clicks", "net")


def to_epoch(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()


class Database:
    def __init__(self, path: Path):
        self.path = path
        self._local = threading.local()
        self._write_lock = threading.Lock()
        with self.conn() as c:
            c.executescript(SCHEMA)

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = sqlite3.connect(str(self.path), timeout=30)
            c.row_factory = sqlite3.Row
            c.execute("PRAGMA journal_mode=WAL")
            c.execute("PRAGMA synchronous=NORMAL")
            self._local.conn = c
        return c

    def query(self, sql: str, params=()) -> list[sqlite3.Row]:
        return self.conn().execute(sql, params).fetchall()

    # -- agents ------------------------------------------------------------
    def register_agent(self, ident: dict) -> str:
        now = time.time()
        with self._write_lock, self.conn() as c:
            row = c.execute("SELECT alias, department FROM agents WHERE agent_id=?", (ident["agent_id"],)).fetchone()
            dept = (ident.get("department") or "").strip()
            named = ident.get("mode") == "named"
            alias = row["alias"] if row and row["department"] == dept and row["alias"] else None
            if alias is None:
                prefix = dept or "Poste"
                n = c.execute("SELECT COUNT(*) FROM agents WHERE alias LIKE ?", (f"{prefix}-%",)).fetchone()[0]
                alias = f"{prefix}-{n + 1:02d}"
            values = dict(
                agent_id=ident["agent_id"],
                alias=alias,
                mode="named" if named else "pseudonymized",
                username=ident.get("username") if named else None,
                display_name=ident.get("display_name") if named else None,
                machine=ident.get("machine") if named else None,
                user_key=None if named else ident.get("user_key"),
                machine_key=None if named else ident.get("machine_key"),
                department=dept,
                consent_at=ident.get("consent_at"),
                agent_version=ident.get("agent_version"),
                os=ident.get("os"),
                policy_version=ident.get("policy_version"),
                now=now,
            )
            c.execute(
                """
                INSERT INTO agents (agent_id, alias, mode, username, display_name, machine, user_key, machine_key,
                                    department, consent_at, first_seen, last_seen, agent_version, os,
                                    policy_version, withdrawn_at)
                VALUES (:agent_id, :alias, :mode, :username, :display_name, :machine, :user_key, :machine_key,
                        :department, :consent_at, :now, :now, :agent_version, :os, :policy_version, NULL)
                ON CONFLICT(agent_id) DO UPDATE SET
                    alias=:alias, mode=:mode, username=:username, display_name=:display_name, machine=:machine,
                    user_key=:user_key, machine_key=:machine_key, department=:department,
                    consent_at=:consent_at, last_seen=:now, agent_version=:agent_version, os=:os,
                    policy_version=:policy_version, withdrawn_at=NULL
            """,
                values,
            )
        return alias

    def agent_exists(self, agent_id: str) -> bool:
        row = self.conn().execute("SELECT withdrawn_at FROM agents WHERE agent_id=?", (agent_id,)).fetchone()
        return bool(row) and row["withdrawn_at"] is None

    def withdraw_agent(self, agent_id: str) -> None:
        """Droit d'effacement : supprime toutes les données d'un agent."""
        with self._write_lock, self.conn() as c:
            for table in DATA_TABLES:
                c.execute(f"DELETE FROM {table} WHERE agent_id=?", (agent_id,))
            c.execute(
                """UPDATE agents SET withdrawn_at=?, username=NULL, display_name=NULL, machine=NULL,
                         user_key=NULL, machine_key=NULL WHERE agent_id=?""",
                (time.time(), agent_id),
            )

    # -- ingestion -----------------------------------------------------------
    def ingest(self, agent_id: str, events: list[dict]) -> dict:
        counts = {"focus": 0, "idle": 0, "session": 0, "clip": 0, "click": 0, "net": 0, "rejected": 0}
        with self._write_lock, self.conn() as c:
            for ev in events:
                try:
                    kind = ev.get("type")
                    if kind == "focus":
                        t0, t1 = to_epoch(ev["start"]), to_epoch(ev["end"])
                        if t1 < t0:
                            raise ValueError
                        c.execute(
                            "INSERT OR IGNORE INTO focus VALUES (?,?,?,?,?,?,?,?)",
                            (
                                agent_id,
                                t0,
                                t1,
                                t1 - t0,
                                str(ev.get("app", ""))[:120],
                                str(ev.get("app_name") or "")[:120],
                                str(ev.get("title") or "")[:300],
                                str(ev.get("doc_ext") or "")[:8],
                            ),
                        )
                    elif kind == "idle":
                        t0, t1 = to_epoch(ev["start"]), to_epoch(ev["end"])
                        c.execute("INSERT OR IGNORE INTO idle VALUES (?,?,?,?)", (agent_id, t0, t1, max(0, t1 - t0)))
                    elif kind == "session":
                        c.execute(
                            "INSERT OR IGNORE INTO sessions VALUES (?,?,?)",
                            (agent_id, to_epoch(ev["ts"]), str(ev.get("kind", ""))[:16]),
                        )
                    elif kind == "clip":
                        c.execute(
                            "INSERT OR IGNORE INTO clips VALUES (?,?,?)",
                            (agent_id, to_epoch(ev["ts"]), str(ev.get("app", ""))[:120]),
                        )
                    elif kind == "click":
                        c.execute(
                            "INSERT OR IGNORE INTO clicks VALUES (?,?,?,?,?,?)",
                            (
                                agent_id,
                                to_epoch(ev["ts"]),
                                str(ev.get("app", ""))[:120],
                                str(ev.get("control") or "")[:40],
                                str(ev.get("name") or "")[:80],
                                str(ev.get("automation_id") or "")[:60],
                            ),
                        )
                    elif kind == "net":
                        c.execute(
                            "INSERT OR IGNORE INTO net VALUES (?,?,?,?,?,?,?,?)",
                            (
                                agent_id,
                                to_epoch(ev["start"]),
                                to_epoch(ev["end"]),
                                str(ev.get("app", ""))[:120],
                                str(ev.get("host", ""))[:255].lower(),
                                int(ev.get("port", 0)),
                                int(ev.get("samples", 1)),
                                int(bool(ev.get("lan"))),
                            ),
                        )
                    else:
                        raise ValueError
                    counts["session" if kind == "session" else kind] += 1
                except (KeyError, ValueError, TypeError):
                    counts["rejected"] += 1
            c.execute("UPDATE agents SET last_seen=? WHERE agent_id=?", (time.time(), agent_id))
        return counts

    # -- étiquettes ------------------------------------------------------------
    def seed_labels(self, catalog: dict) -> None:
        with self._write_lock, self.conn() as c:
            for kind in ("app", "domain"):
                for key, (label, category) in catalog.get(kind + "s", {}).items():
                    c.execute(
                        """INSERT INTO labels VALUES (?,?,?,?, 'catalog')
                                 ON CONFLICT(kind, key) DO UPDATE SET label=excluded.label,
                                 category=excluded.category WHERE labels.source='catalog'""",
                        (kind, key.lower(), label, category),
                    )

    def set_label(self, kind: str, key: str, label: str, category: str) -> None:
        with self._write_lock, self.conn() as c:
            c.execute(
                """INSERT INTO labels VALUES (?,?,?,?, 'manual')
                         ON CONFLICT(kind, key) DO UPDATE SET label=excluded.label, category=excluded.category,
                         source='manual'""",
                (kind, key.lower(), label, category),
            )

    def labels(self) -> dict[str, dict[str, tuple[str, str, str]]]:
        out: dict[str, dict[str, tuple[str, str, str]]] = {"app": {}, "domain": {}}
        for r in self.query("SELECT kind, key, label, category, source FROM labels"):
            out.setdefault(r["kind"], {})[r["key"]] = (r["label"], r["category"], r["source"])
        return out

    # -- rétention -----------------------------------------------------------------
    def purge_older_than(self, days: int) -> None:
        cutoff = time.time() - days * 86400
        with self._write_lock, self.conn() as c:
            for table, col in (
                ("focus", "t0"),
                ("idle", "t0"),
                ("sessions", "ts"),
                ("clips", "ts"),
                ("clicks", "ts"),
                ("net", "t0"),
            ):
                c.execute(f"DELETE FROM {table} WHERE {col} < ?", (cutoff,))

"""File d'attente locale (SQLite) : les événements survivent aux coupures réseau."""

from __future__ import annotations

import json
import sqlite3
import threading
from pathlib import Path

MAX_EVENTS = 200_000  # plafond pour ne jamais saturer le disque du poste


class EventBuffer:
    def __init__(self, path: Path):
        self._lock = threading.Lock()
        self._db = sqlite3.connect(str(path), check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute(
            "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY AUTOINCREMENT, payload TEXT NOT NULL)"
        )
        self._db.commit()

    def push(self, event: dict) -> None:
        with self._lock:
            self._db.execute("INSERT INTO events (payload) VALUES (?)", (json.dumps(event, ensure_ascii=False),))
            count = self._db.execute("SELECT COUNT(*) FROM events").fetchone()[0]
            if count > MAX_EVENTS:
                self._db.execute(
                    "DELETE FROM events WHERE id IN (SELECT id FROM events ORDER BY id LIMIT ?)", (count - MAX_EVENTS,)
                )
            self._db.commit()

    def peek(self, limit: int = 2000) -> tuple[list[int], list[dict]]:
        with self._lock:
            rows = self._db.execute("SELECT id, payload FROM events ORDER BY id LIMIT ?", (limit,)).fetchall()
        return [r[0] for r in rows], [json.loads(r[1]) for r in rows]

    def ack(self, ids: list[int]) -> None:
        if not ids:
            return
        with self._lock:
            self._db.execute("DELETE FROM events WHERE id <= ?", (max(ids),))
            self._db.commit()

    def count(self) -> int:
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM events").fetchone()[0]

    def clear(self) -> None:
        with self._lock:
            self._db.execute("DELETE FROM events")
            self._db.commit()

    def close(self) -> None:
        with self._lock:
            self._db.close()

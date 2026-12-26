"""Base SQLite locale : tout ce que Workprint enregistre reste dans ce fichier, sur ce PC.

Les horodatages sont en secondes epoch (UTC). Les textes (titres, texte copié ou tapé) sont
masqués ici (mask.py) avant d'être écrits, et seulement si le niveau choisi les autorise.
`record` relit les réglages à chaque écriture : rien n'est écrit hors de l'audit (avant le début,
après l'arrêt, après « Tout effacer »), ni pour un logiciel ou un site exclu, ni au-delà du niveau.
L'effacement est définitif : pages remises à zéro (secure_delete) et journal WAL vidé.
"""

from __future__ import annotations

import json
import logging
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

from .config import LEVELS_ORDER, Audit, normalize
from .mask import mask

log = logging.getLogger(__name__)

SCHEMA = """
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE IF NOT EXISTS focus (
    t0 REAL, t1 REAL, dur REAL, app TEXT, app_name TEXT, title TEXT, doc_ext TEXT, url TEXT,
    UNIQUE(t0, app)
);
CREATE TABLE IF NOT EXISTS idle (t0 REAL, t1 REAL, dur REAL, UNIQUE(t0));
CREATE TABLE IF NOT EXISTS sessions (ts REAL, kind TEXT, UNIQUE(ts, kind));
CREATE TABLE IF NOT EXISTS copies (ts REAL, app TEXT, text TEXT, UNIQUE(ts, app));
CREATE TABLE IF NOT EXISTS pastes (ts REAL, app TEXT, UNIQUE(ts, app));
CREATE TABLE IF NOT EXISTS typing (
    t0 REAL, t1 REAL, app TEXT, keys INTEGER, deletes INTEGER, text TEXT,
    UNIQUE(t0, app)
);
CREATE TABLE IF NOT EXISTS clicks (
    ts REAL, app TEXT, control TEXT, name TEXT, automation_id TEXT,
    UNIQUE(ts, app)
);
CREATE TABLE IF NOT EXISTS net (
    t0 REAL, t1 REAL, app TEXT, host TEXT, port INTEGER, samples INTEGER, lan INTEGER,
    UNIQUE(t0, app, host, port)
);
CREATE TABLE IF NOT EXISTS shots (ts REAL, app TEXT, file TEXT, UNIQUE(ts));
CREATE TABLE IF NOT EXISTS icons (app TEXT PRIMARY KEY, png BLOB);
CREATE TABLE IF NOT EXISTS labels (
    kind TEXT, key TEXT, label TEXT, category TEXT, source TEXT,
    PRIMARY KEY (kind, key)
);
"""
# Index des versions précédentes : les index UNIQUE commencent déjà par la colonne de temps.
OLD_INDEXES = ("focus_t0", "copies_ts", "pastes_ts", "typing_t0", "clicks_ts", "net_t0")

# Tables d'événements et leur colonne de temps.
EVENT_TABLES = {
    "focus": "t0",
    "idle": "t0",
    "sessions": "ts",
    "copies": "ts",
    "pastes": "ts",
    "typing": "t0",
    "clicks": "ts",
    "net": "t0",
    "shots": "ts",
}
# Événements rattachés à un logiciel, effacés avec les fenêtres d'un site exclu.
APP_EVENTS = ("copy", "paste", "typing", "click", "shot")

SHOT_NAME = re.compile(r"[\w-]{1,60}\.jpg")
CHECKPOINT_TIMEOUT_MS = 2000
CHECKPOINT_RETRY_S = 600


def to_epoch(value) -> float:
    if isinstance(value, (int, float)):
        return float(value)
    return datetime.fromisoformat(str(value).replace("Z", "+00:00")).timestamp()


def _m(value, size: int) -> str:
    """Texte libre : masqué (IBAN, cartes, n° de sécu) PUIS coupé, pour ne jamais garder un morceau de numéro."""
    return mask(str(value or "")[:20000])[:size]


def _url(value) -> str:
    """Adresse sans paramètres ni ancre : les jetons (liens de connexion, réinitialisation) n'y sont pas gardés."""
    url = str(value or "")[:20000].split("#", 1)[0].split("?", 1)[0]
    clear = unquote(url)  # « NAS%20123456789 » : le numéro n'est reconnu qu'une fois l'adresse décodée
    return _m(clear if mask(clear) != clear else url, 500)


def _like(key: str) -> str:
    return "%" + key.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


def _s(value, size: int) -> str:
    return str(value or "")[:size]


def _lower_level(a: str, b) -> str:
    """Le plus bas des deux niveaux (un niveau inconnu est ignoré)."""
    if b not in LEVELS_ORDER:
        return a
    return LEVELS_ORDER[min(LEVELS_ORDER.index(a), LEVELS_ORDER.index(b))]


def _event_time(ev: dict) -> float:
    return to_epoch(ev["start"] if ev.get("type") in ("focus", "idle", "typing", "net") else ev["ts"])


class Database:
    def __init__(self, path: Path):
        self.path = path
        self._local = threading.local()
        self._write_lock = threading.Lock()
        self._retrying = False
        with self.conn() as c:
            c.executescript(SCHEMA)
            for name in OLD_INDEXES:
                c.execute(f"DROP INDEX IF EXISTS {name}")
        from .labeling import load_catalog

        self.seed_labels(load_catalog())  # à chaque lancement : une mise à jour du catalogue arrive aussi ici

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(str(self.path), timeout=30)
        c.row_factory = sqlite3.Row
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA synchronous=NORMAL")
        c.execute("PRAGMA secure_delete=ON")
        return c

    def conn(self) -> sqlite3.Connection:
        c = getattr(self._local, "conn", None)
        if c is None:
            c = self._local.conn = self._connect()
        return c

    def query(self, sql: str, params=()) -> list[sqlite3.Row]:
        return self.conn().execute(sql, params).fetchall()

    # -- réglages -------------------------------------------------------------
    def settings(self) -> dict:
        return {r["key"]: json.loads(r["value"]) for r in self.query("SELECT key, value FROM settings")}

    def set_settings(self, **values) -> None:
        with self._write_lock, self.conn() as c:
            for key, value in values.items():
                c.execute(
                    "INSERT INTO settings VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                    (key, json.dumps(value, ensure_ascii=False)),
                )

    # -- enregistrement ---------------------------------------------------------
    def record(self, events: list[dict], level: str | None = None) -> dict:
        """Écrit des événements de l'agent, sous le verrou d'écriture et d'après les réglages du moment.

        Un événement est écarté (« dropped ») s'il tombe hors de l'audit (pas commencé, arrêté, effacé)
        ou s'il vient d'un logiciel ou d'un site exclu. Le niveau appliqué est celui des réglages
        (ou `level` s'il est plus bas) : un envoi qui croise une baisse de niveau ne ressuscite rien.
        """
        counts: dict[str, int] = {"rejected": 0, "dropped": 0}
        with self._write_lock, self.conn() as c:
            stored = {r["key"]: json.loads(r["value"]) for r in c.execute("SELECT key, value FROM settings")}
            audit = Audit.load(stored)
            window = audit.record_window()
            current = audit.level if audit.level in LEVELS_ORDER else "essential"
            level = _lower_level(current, level)
            detailed = level in ("detailed", "complete")
            complete = level == "complete"
            hidden = self._excluded_spans(audit, events)
            for ev in events:
                kind = ev.get("type") if isinstance(ev, dict) else None
                try:
                    t = _event_time(ev)
                    if window is None or not window[0] <= t < window[1]:
                        counts["dropped"] += 1
                        continue
                    app = _s(ev.get("app"), 120)
                    excluded = (
                        audit.is_excluded(app, str(ev.get("title") or ""), str(ev.get("url") or ""))
                        if kind == "focus"
                        else audit.is_excluded(app, "", str(ev.get("host") or ""))
                        if kind == "net"
                        else bool(app) and audit.is_excluded(app)
                    )
                    if excluded or (kind in APP_EVENTS and self._inside(hidden, app.lower(), ev)):
                        counts["dropped"] += 1
                        continue
                    if kind == "focus":
                        t0, t1 = to_epoch(ev["start"]), to_epoch(ev["end"])
                        if t1 < t0:
                            raise ValueError
                        c.execute(
                            "INSERT OR IGNORE INTO focus VALUES (?,?,?,?,?,?,?,?)",
                            (
                                t0,
                                t1,
                                t1 - t0,
                                app,
                                _s(ev.get("app_name"), 120),
                                _m(ev.get("title"), 300) if detailed else "",
                                _s(ev.get("doc_ext"), 8) if detailed else "",
                                _url(ev.get("url")) if complete else "",
                            ),
                        )
                    elif kind == "idle":
                        t0, t1 = to_epoch(ev["start"]), to_epoch(ev["end"])
                        c.execute("INSERT OR IGNORE INTO idle VALUES (?,?,?)", (t0, t1, max(0.0, t1 - t0)))
                    elif kind == "session":
                        c.execute("INSERT OR IGNORE INTO sessions VALUES (?,?)", (t, _s(ev.get("kind"), 16)))
                    elif kind == "copy":
                        text = _m(ev.get("text"), 2000) if complete else ""
                        c.execute("INSERT OR IGNORE INTO copies VALUES (?,?,?)", (t, app, text))
                    elif kind == "paste":
                        c.execute("INSERT OR IGNORE INTO pastes VALUES (?,?)", (t, app))
                    elif kind == "typing":
                        t0, t1 = to_epoch(ev["start"]), to_epoch(ev["end"])
                        text = _m(ev.get("text"), 4000) if complete else ""
                        c.execute(
                            "INSERT OR IGNORE INTO typing VALUES (?,?,?,?,?,?)",
                            (t0, t1, app, int(ev.get("keys", 0)), int(ev.get("deletes", 0)), text),
                        )
                    elif kind == "click":
                        if not detailed:
                            continue
                        c.execute(
                            "INSERT OR IGNORE INTO clicks VALUES (?,?,?,?,?)",
                            (
                                t,
                                app,
                                _s(ev.get("control"), 40),
                                _m(ev.get("name"), 80),
                                _s(ev.get("automation_id"), 60),
                            ),
                        )
                    elif kind == "net":
                        if not detailed:
                            continue
                        c.execute(
                            "INSERT OR IGNORE INTO net VALUES (?,?,?,?,?,?,?)",
                            (
                                t,
                                to_epoch(ev["end"]),
                                app,
                                _s(ev.get("host"), 255).lower(),
                                int(ev.get("port", 0)),
                                int(ev.get("samples", 1)),
                                int(bool(ev.get("lan"))),
                            ),
                        )
                    elif kind == "shot":
                        if not complete:
                            continue
                        name = str(ev.get("file") or "")
                        if not SHOT_NAME.fullmatch(name):  # un simple nom de fichier, jamais un chemin
                            raise ValueError
                        c.execute("INSERT OR IGNORE INTO shots VALUES (?,?,?)", (t, app, name))
                    else:
                        raise ValueError
                    counts[kind] = counts.get(kind, 0) + 1
                except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
                    counts["rejected"] += 1
        return counts

    @staticmethod
    def _excluded_spans(audit: Audit, events: list[dict]) -> list[tuple[str, float, float]]:
        """Fenêtres d'un site exclu dans ce même envoi : ce qui y a été fait est écarté aussi."""
        if not audit.exclusions[1]:
            return []
        spans = []
        for ev in events:
            if not isinstance(ev, dict) or ev.get("type") not in ("focus", "net"):
                continue
            try:
                title = str(ev.get("title") or "") if ev["type"] == "focus" else ""
                url = str(ev.get("url") or "") if ev["type"] == "focus" else str(ev.get("host") or "")
                if (title or url) and audit.is_excluded("", title, url):
                    spans.append((str(ev.get("app") or "").lower(), to_epoch(ev["start"]), to_epoch(ev["end"])))
            except (KeyError, ValueError, TypeError, OverflowError):
                continue
        return spans

    @staticmethod
    def _inside(spans, app: str, ev: dict) -> bool:
        if not spans:
            return False
        if ev.get("type") == "typing":
            t0, t1 = to_epoch(ev["start"]), to_epoch(ev["end"])
        else:
            t0 = t1 = to_epoch(ev["ts"])
        return any(a == app and t1 >= s0 and t0 <= s1 for a, s0, s1 in spans)

    def set_icon(self, app: str, png: bytes) -> None:
        with self._write_lock, self.conn() as c:
            c.execute("INSERT OR REPLACE INTO icons VALUES (?, ?)", (app.lower(), png))

    def icon(self, app: str) -> bytes | None:
        row = self.conn().execute("SELECT png FROM icons WHERE app=?", (app.lower(),)).fetchone()
        return bytes(row["png"]) if row else None

    def has_icon(self) -> set[str]:
        return {r["app"] for r in self.query("SELECT app FROM icons")}

    # -- effacement -----------------------------------------------------------------
    @staticmethod
    def _checkpoint(c: sqlite3.Connection) -> bool:
        """Recopie le journal WAL dans la base et le ramène à zéro octet. Faux si un lecteur l'en empêche."""
        c.execute(f"PRAGMA busy_timeout={CHECKPOINT_TIMEOUT_MS}")
        try:
            busy, _log, _done = c.execute("PRAGMA wal_checkpoint(TRUNCATE)").fetchone()
        finally:
            c.execute("PRAGMA busy_timeout=30000")
        return busy == 0

    def _wipe(self) -> bool:
        """Vide le journal WAL : sans ça, le texte effacé y reste lisible.

        Un lecteur ouvert (une page en cours de calcul) peut empêcher de vider le journal : on réessaie,
        puis on continue d'essayer en arrière-plan jusqu'à y arriver. Vrai si le journal est vidé.
        """
        c = self.conn()
        for _ in range(2):
            if self._checkpoint(c):
                return True
        log.warning("journal WAL occupé : il sera vidé dès que possible")
        self._retry_wipe()
        return False

    def _retry_wipe(self) -> None:
        if self._retrying:
            return
        self._retrying = True

        def run():
            c = self._connect()
            try:
                deadline = time.monotonic() + CHECKPOINT_RETRY_S
                while time.monotonic() < deadline:
                    if self._checkpoint(c):
                        return
                    time.sleep(0.5)
                log.error("journal WAL toujours occupé : il sera vidé au prochain effacement ou lancement")
            except sqlite3.Error:
                log.exception("vidage du journal WAL impossible")
            finally:
                c.close()
                self._retrying = False

        threading.Thread(target=run, name="workprint-wal", daemon=True).start()

    def drop_above_level(self, level: str) -> list[str]:
        """Quand on baisse le niveau : efface ce qui avait été noté en plus. Renvoie les captures à supprimer."""
        files: list[str] = []
        with self._write_lock, self.conn() as c:
            if level != "complete":
                files = [r[0] for r in c.execute("SELECT file FROM shots")]
                c.execute("UPDATE focus SET url=''")
                c.execute("UPDATE copies SET text=''")
                c.execute("UPDATE typing SET text=''")
                c.execute("DELETE FROM shots")
            if level == "essential":
                c.execute("UPDATE focus SET title='', doc_ext=''")
                c.execute("DELETE FROM clicks")
                c.execute("DELETE FROM net")
        self._wipe()
        return files

    def forget_app(self, key: str) -> list[str]:
        """Efface tout ce qui a été noté dans un logiciel (clé .exe) ou sur un site (mot du titre ou de l'adresse).

        Pour un site, ses moments sont retrouvés par les titres de fenêtre (mot entier), par l'adresse
        (niveau Complet) et par les connexions vers un hôte qui contient le mot (dès Détaillé) ; on efface,
        pour le même logiciel, les fenêtres, la frappe, les copies, les collages, les clics et les captures
        de ces moments, puis ces connexions. Renvoie les captures à supprimer.
        """
        key = normalize(key)
        if not key:
            return []
        with self._write_lock, self.conn() as c:
            if key.endswith(".exe"):
                files = [r[0] for r in c.execute("SELECT file FROM shots WHERE lower(app)=?", (key,))]
                for table in ("focus", "copies", "pastes", "typing", "clicks", "net", "shots", "icons"):
                    c.execute(f"DELETE FROM {table} WHERE lower(app)=?", (key,))
            else:
                files = self._forget_site(c, key)
        self._wipe()
        return files

    @staticmethod
    def _forget_site(c: sqlite3.Connection, key: str) -> list[str]:
        audit = Audit.load({"excluded": [{"key": key}]})
        like = _like(key)
        spans: list[tuple[float, float, str]] = []
        rows = c.execute(
            "SELECT rowid, t0, t1, app, title, url FROM focus WHERE lower(title) LIKE ? ESCAPE '\\' "
            "OR lower(url) LIKE ? ESCAPE '\\'",
            (like, like),
        ).fetchall()
        focus_ids = []
        for r in rows:
            if audit.is_excluded("", r["title"] or "", r["url"] or ""):
                focus_ids.append(r["rowid"])
                spans.append((r["t0"], r["t1"], r["app"]))
        spans += [
            (r["t0"], r["t1"], r["app"])
            for r in c.execute("SELECT t0, t1, app FROM net WHERE lower(host) LIKE ? ESCAPE '\\'", (like,))
        ]
        files: list[str] = []
        for t0, t1, app in spans:
            files += [
                r[0] for r in c.execute("SELECT file FROM shots WHERE app=? AND ts BETWEEN ? AND ?", (app, t0, t1))
            ]
            for table in ("copies", "pastes", "clicks", "shots"):
                c.execute(f"DELETE FROM {table} WHERE app=? AND ts BETWEEN ? AND ?", (app, t0, t1))
            c.execute("DELETE FROM typing WHERE app=? AND t1 >= ? AND t0 <= ?", (app, t0, t1))
            c.execute("DELETE FROM focus WHERE app=? AND t1 >= ? AND t0 <= ?", (app, t0, t1))
        c.executemany("DELETE FROM focus WHERE rowid=?", [(i,) for i in focus_ids])
        c.execute("DELETE FROM net WHERE lower(host) LIKE ? ESCAPE '\\'", (like,))
        return files

    def erase_all(self) -> None:
        """« Tout effacer » : relevés, icônes, étiquettes ajoutées et réglages (l'audit est à relancer)."""
        with self._write_lock, self.conn() as c:
            for table in EVENT_TABLES:
                c.execute(f"DELETE FROM {table}")
            c.execute("DELETE FROM icons")
            c.execute("DELETE FROM labels WHERE source IS NOT 'catalog'")
            c.execute("DELETE FROM settings")
        with self._write_lock:
            self.conn().execute("VACUUM")
        self._wipe()

    # -- étiquettes ----------------------------------------------------------------------
    def seed_labels(self, catalog: dict) -> None:
        """Ajoute ou met à jour les étiquettes du catalogue, sans toucher à celles qu'on a modifiées."""
        with self._write_lock, self.conn() as c:
            for kind in ("app", "domain"):
                for key, (label, category) in catalog.get(kind + "s", {}).items():
                    c.execute(
                        """INSERT INTO labels VALUES (?,?,?,?, 'catalog')
                                 ON CONFLICT(kind, key) DO UPDATE SET label=excluded.label,
                                 category=excluded.category WHERE labels.source='catalog'""",
                        (kind, key.lower(), label, category),
                    )

    def labels(self) -> dict[str, dict[str, tuple[str, str, str]]]:
        out: dict[str, dict[str, tuple[str, str, str]]] = {"app": {}, "domain": {}}
        for r in self.query("SELECT kind, key, label, category, source FROM labels"):
            out.setdefault(r["kind"], {})[r["key"]] = (r["label"], r["category"], r["source"])
        return out

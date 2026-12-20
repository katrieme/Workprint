"""Icônes des sites, lues dans le cache que le navigateur garde déjà sur le PC.

Chrome, Edge, Brave et Vivaldi rangent l'icône de chaque site ouvert dans un fichier « Favicons »
(SQLite) du profil ; Firefox dans « favicons.sqlite ». On n'y lit que l'icône des sites que
Workprint a déjà notés, en lecture seule : ni historique, ni autre donnée du navigateur.
Rien n'est téléchargé, rien n'est écrit dans la base de Workprint.
"""

from __future__ import annotations

import glob
import os
import sqlite3
from pathlib import Path

PNG = b"\x89PNG\r\n\x1a\n"
CHROMIUM = (
    r"Google\Chrome\User Data",
    r"Microsoft\Edge\User Data",
    r"BraveSoftware\Brave-Browser\User Data",
    r"Vivaldi\User Data",
)


def sources() -> list[tuple[str, Path]]:
    """Les caches d'icônes présents sur ce PC : ("chromium" | "firefox", chemin)."""
    out: list[tuple[str, Path]] = []
    local, roaming = os.environ.get("LOCALAPPDATA", ""), os.environ.get("APPDATA", "")
    if local:
        for root in CHROMIUM:
            out += [("chromium", Path(f)) for f in sorted(glob.glob(os.path.join(local, root, "*", "Favicons")))]
    if roaming:
        pattern = os.path.join(roaming, "Mozilla", "Firefox", "Profiles", "*", "favicons.sqlite")
        out += [("firefox", Path(f)) for f in sorted(glob.glob(pattern))]
    return out


def _patterns(host: str) -> list[str]:
    bare = host.lower().removeprefix("www.")
    return [p % h for h in (bare, "www." + bare) for p in ("https://%s/%%", "http://%s/%%")]


def _open(path: Path) -> sqlite3.Connection:
    # immutable : lecture sans verrou, le navigateur peut garder le fichier ouvert
    return sqlite3.connect("file:%s?mode=ro&immutable=1" % path.as_posix(), uri=True, timeout=1)


def _query(kind: str, con: sqlite3.Connection, pattern: str) -> list[tuple[int, bytes]]:
    if kind == "chromium":
        sql = (
            "SELECT b.width, b.image_data FROM icon_mapping m JOIN favicon_bitmaps b ON b.icon_id = m.icon_id "
            "WHERE m.page_url LIKE ? LIMIT 20"
        )
    else:
        sql = (
            "SELECT i.width, i.data FROM moz_pages_w_icons p JOIN moz_icons_to_pages ip ON ip.page_id = p.id "
            "JOIN moz_icons i ON i.id = ip.icon_id WHERE p.page_url LIKE ? LIMIT 20"
        )
    return [(int(w or 0), bytes(d)) for w, d in con.execute(sql, (pattern,)) if d]


def find(hosts, where: list[tuple[str, Path]] | None = None) -> bytes | None:
    """Icône PNG d'un des sites `hosts` (la plus proche de 32 px), ou None."""
    best: tuple[int, bytes] | None = None
    for kind, path in sources() if where is None else where:
        try:
            con = _open(path)
        except sqlite3.Error:
            continue
        try:
            for host in hosts:
                for pattern in _patterns(host):
                    for width, data in _query(kind, con, pattern):
                        if not data.startswith(PNG) or len(data) > 200_000:
                            continue
                        score = abs(width - 32) if width else 99
                        if best is None or score < best[0]:
                            best = (score, data)
        except sqlite3.Error:  # fichier en cours d'écriture ou d'un autre format : on passe
            pass
        finally:
            con.close()
        if best and best[0] == 0:
            break
    return best[1] if best else None

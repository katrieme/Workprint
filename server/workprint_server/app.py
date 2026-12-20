"""Tableau de bord local : n'écoute que sur 127.0.0.1 et ne s'ouvre qu'avec la clé locale.

L'icône ouvre http://127.0.0.1:<port>/ouvrir?t=<ticket> : un ticket à usage unique, valable une
minute (la clé elle-même ne passe pas dans l'historique). /ouvrir?k=<clé> marche aussi (outil en
ligne de commande, tests). Chaque ouverture crée une session tirée au hasard, gardée en mémoire et
valable 12 h après la dernière visite ; le navigateur la reçoit dans un cookie HttpOnly SameSite=Strict
propre à ce port, qui n'est pas la clé. Seul l'hôte 127.0.0.1:<port> est accepté (contre le « DNS
rebinding », et parce que « localhost » peut viser [::1], où un autre compte Windows pourrait écouter).
Les actions n'acceptent que du JSON envoyé par la page elle-même, et chaque réponse porte une
politique de sécurité (CSP) qui interdit tout script ou contenu externe.
"""

from __future__ import annotations

import hmac
import inspect
import json
import math
import secrets
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlsplit

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import favicons
from .config import (
    DURATIONS,
    INVISIBLE,
    LEVELS_ORDER,
    Audit,
    audit_days,
    data_dir,
    normalize,
    pause_end,
)
from .db import Database
from .labeling import Labeler
from .pages import Ctx, today_page
from .pages import days_page as _days_page
from .pages_audit import data_page, export_cols, export_rows, overview_page, to_csv, to_json
from .pages_setup import settings_page, start_page
from .report import report
from .ui import letter_tile

STATIC = Path(__file__).parent / "static"
TICKET_TTL_S = 60
SESSION_TTL_S = 12 * 3600
MAX_SESSIONS = 50
MAX_COST = 500
CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
    "connect-src 'self'; frame-src 'self'; frame-ancestors 'self'; form-action 'self'; base-uri 'none'; "
    "object-src 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CSP,
    "X-Frame-Options": "SAMEORIGIN",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Resource-Policy": "same-origin",
    "Cross-Origin-Opener-Policy": "same-origin",
}
LOCKED = (
    '<!DOCTYPE html><html lang="fr"><meta charset="utf-8"><title>Workprint</title>'
    '<body style="font-family:Segoe UI,system-ui,sans-serif;background:#F5F5F7;color:#121216;display:grid;place-items:center;height:100vh;margin:0">'
    '<p style="font-size:17px">Ouvre Workprint depuis son icône, près de l’horloge.</p></body></html>'
)
BRAND_WORDS = ("google", "microsoft", "mozilla")


def cookie_name(port: int) -> str:
    """Un cookie par port : deux tableaux de bord sur deux ports ne partagent pas leur session."""
    return f"wp_{port}"


def _thumbs() -> list[str]:
    return json.loads((STATIC / "thumbs.json").read_text(encoding="utf-8"))


def _same(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8", "replace"), b.encode("utf-8", "replace"))


def _number(value) -> float:
    try:
        number = float(value)
    except (TypeError, ValueError) as exc:
        raise HTTPException(400, "Nombre attendu") from exc
    if not math.isfinite(number):
        raise HTTPException(400, "Nombre attendu")
    return number


def _int(value, default: int, lo: int, hi: int) -> int:
    """Nombre entier borné ; une valeur absurde est refusée (400) plutôt que de planter (500)."""
    if value is None or value == "":
        return default
    return max(lo, min(hi, int(_number(value))))


def _cost(value, default: int) -> int:
    """Coût horaire en euros : 0 est permis (pas de montant), au-delà de 500 c'est refusé."""
    if value is None or value == "":
        return default
    number = _number(value)
    if number < 0:
        raise HTTPException(400, "Le coût horaire ne peut pas être négatif")
    if number > MAX_COST:
        raise HTTPException(400, "Coût horaire trop élevé : %d € au plus" % MAX_COST)
    return int(round(number))


def _bool(value) -> bool:
    if isinstance(value, str):
        return value.strip().lower() in ("1", "true", "oui", "on", "yes")
    return bool(value)


def _media_type(content_type: str) -> str:
    return content_type.split(";", 1)[0].strip().lower()


def _secure(resp: Response, path: str) -> Response:
    for name, value in SECURITY_HEADERS.items():
        resp.headers[name] = value
    resp.headers["Cache-Control"] = (
        "max-age=3600"
        if resp.status_code == 200
        and (
            path.startswith("/static/")
            or (path.startswith("/icone/") and resp.headers.get("content-type", "").startswith("image/png"))
        )
        else "no-store"  # une lettre de remplacement n'est pas gardée : la vraie icône arrive peut-être plus tard
    )
    return resp


def remove_shots(files) -> None:
    """Supprime des captures (de simples noms de fichier, jamais un chemin)."""
    folder = data_dir() / "captures"
    for name in files:
        name = Path(str(name)).name
        if name.endswith(".jpg"):
            (folder / name).unlink(missing_ok=True)


def _accepts_kind(callback) -> bool:
    try:
        inspect.signature(callback).bind("settings")
        return True
    except TypeError:
        return False
    except ValueError:  # signature illisible (fonction C) : on essaiera à l'appel
        return True


def create_app(
    db: Database, key: str, port: int = 8765, now: datetime | None = None, on_change=None, site_icons=favicons.find
) -> FastAPI:
    """`now` fige l'heure (tests) ; `on_change(kind)` prévient l'agent après chaque changement ;
    `site_icons(hôtes)` lit l'icône d'un site dans le cache du navigateur (remplacé dans les tests).

    `kind` vaut "settings", "level", "exclude" ou "erase" ; un `on_change()` sans argument marche aussi.
    """
    app = FastAPI(title="Workprint", docs_url=None, redoc_url=None, openapi_url=None)
    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    host = f"127.0.0.1:{port}"
    origin_ok = f"http://{host}"
    cookie = cookie_name(port)
    thumbs = _thumbs()
    exe_of: dict[str, str] = {}
    icon_cache: dict[str, bytes | None] = {}  # icônes de sites, en mémoire seulement
    sessions: dict[str, float] = {}  # session -> fin de validité (horloge monotone)
    tickets: dict[str, float] = {}
    with_kind = on_change is not None and _accepts_kind(on_change)

    def ticket() -> str:
        """Ticket à usage unique pour ouvrir le tableau de bord depuis l'icône."""
        t = secrets.token_urlsafe(24)
        stamp = time.monotonic()
        for old, made in list(tickets.items()):
            if stamp - made > TICKET_TTL_S:
                tickets.pop(old, None)
        tickets[t] = stamp
        return t

    def use_ticket(t: str) -> bool:
        made = tickets.pop(t, None) if t else None
        return made is not None and time.monotonic() - made <= TICKET_TTL_S

    def new_session() -> str:
        stamp = time.monotonic()
        for old, until in list(sessions.items()):
            if until <= stamp:
                sessions.pop(old, None)
        while len(sessions) >= MAX_SESSIONS:
            sessions.pop(min(sessions, key=sessions.get), None)
        s = secrets.token_urlsafe(32)
        sessions[s] = stamp + SESSION_TTL_S
        return s

    def valid_session(value: str) -> bool:
        stamp = time.monotonic()
        for s, until in list(sessions.items()):
            if _same(value, s):
                if until <= stamp:
                    sessions.pop(s, None)
                    return False
                sessions[s] = stamp + SESSION_TTL_S  # 12 h après la dernière visite
                return True
        return False

    app.state.ticket = ticket
    app.state.sessions = sessions

    def changed(kind: str) -> None:
        icon_cache.clear()  # niveau, exclusion, effacement : on relira ce qui reste permis
        if on_change is None:
            return
        if with_kind:
            on_change(kind)
        else:
            on_change()

    def audit() -> Audit:
        return Audit.load(db.settings(), now)

    def _is_browser(exe: str) -> bool:
        return exe.lower() in Labeler(db.labels()).browsers

    def _exe_for_label(label: str) -> str | None:
        """Retrouve l'exécutable d'un nom affiché, parmi les logiciels déjà vus."""
        lab = Labeler(db.labels())
        for r in db.query("SELECT DISTINCT app, app_name FROM focus"):
            if lab.app(r["app"], r["app_name"])[0] == label:
                return r["app"]
        return None

    def _seen(key: str, exe: str | None) -> bool:
        """Vrai si ce logiciel (par son .exe) ou ce site (par un mot) apparaît déjà dans les relevés."""
        if exe:
            return bool(db.query("SELECT 1 FROM focus WHERE lower(app) = ? LIMIT 1", (exe,)))
        probe = Audit.load({"excluded": [{"key": key}]})
        rows = db.query("SELECT DISTINCT app, title, url FROM focus")
        if any(probe.is_excluded(r["app"] or "", r["title"] or "", r["url"] or "") for r in rows):
            return True
        return any(key in normalize(r["host"] or "") for r in db.query("SELECT DISTINCT host FROM net"))

    def _site_hosts(label: str) -> list[str]:
        """Les sites notés sous ce nom : domaine du catalogue, adresses (Complet) ou connexions (Détaillé)."""
        au = audit()
        if au.level == "essential":
            return []
        lab = Labeler(db.labels())
        hosts = [h for h, v in {**lab.catalog_domains, **lab.domains}.items() if v[0] == label]
        rows = db.query("SELECT DISTINCT app, url FROM focus WHERE url IS NOT NULL AND url != ''")
        for r in rows:
            if (r["app"] or "").lower() in lab.browsers and lab.site(r["url"]) and lab.site(r["url"])[0] == label:
                hosts.append(urlsplit(r["url"]).hostname or "")
        word = normalize(label).replace(" ", "")
        if len(word) >= 3:  # « Dribbble » (nom lu dans le titre) → une connexion vers dribbble.com
            for r in db.query("SELECT DISTINCT app, host FROM net"):
                parts = (r["host"] or "").lower().split(".")
                if (r["app"] or "").lower() in lab.browsers and word in parts[:-1]:
                    hosts.append(".".join(parts[parts.index(word) :]))
        seen_hosts = [h for h in dict.fromkeys(hosts) if h]
        return [h for h in seen_hosts if not au.is_excluded("", "", "https://%s/" % h)]

    def _site_icon(label: str) -> bytes | None:
        if label not in icon_cache:
            hosts = _site_hosts(label)
            icon_cache[label] = site_icons(hosts) if hosts else None
        return icon_cache[label]

    def _browser_named(name: str) -> str | None:
        """« Chrome », « Google Chrome », « Edge », « msedge » → l'exécutable du navigateur, sinon None."""
        lab = Labeler(db.labels())
        words = normalize(name).removesuffix(".exe").split()
        if not words:
            return None
        if len(words) == 2 and words[0] in BRAND_WORDS:
            words = words[1:]
        wanted = " ".join(words)
        seen = {r["app"].lower(): r["app_name"] for r in db.query("SELECT DISTINCT app, app_name FROM focus")}
        for exe in sorted(lab.browsers):
            names = {exe.removesuffix(".exe"), normalize(lab.app(exe)[0])}
            if seen.get(exe):
                names.add(normalize(seen[exe]))
                names.add(normalize(seen[exe]).split()[-1])
            if wanted in names or normalize(name) in names:
                return exe
        return None

    def ctx() -> Ctx:
        c = Ctx(db, now)
        exe_of.update(c.data._app_names)
        return c

    def refuse_post(request: Request) -> Response | None:
        """Les actions : JSON uniquement, envoyé par une page de ce même tableau de bord."""
        fetch_site = request.headers.get("sec-fetch-site")
        if fetch_site is not None and fetch_site not in ("same-origin", "none"):
            return Response("Origine refusée.", status_code=403)
        origin = request.headers.get("origin")
        if origin is not None:
            if origin != origin_ok:  # autre site, https:// ou « null »
                return Response("Origine refusée.", status_code=403)
        elif fetch_site != "same-origin":
            return Response("Origine refusée.", status_code=403)
        if _media_type(request.headers.get("content-type", "")) != "application/json":
            return Response("JSON attendu.", status_code=415)
        return None

    async def guard(request: Request, call_next) -> Response:
        if request.headers.get("host", "") != host:
            return Response("Hôte refusé.", status_code=400)
        path = request.url.path
        if path == "/ouvrir":
            if use_ticket(request.query_params.get("t", "")) or _same(request.query_params.get("k", ""), key):
                resp = RedirectResponse("/", status_code=303)
                resp.set_cookie(cookie, new_session(), httponly=True, samesite="strict", path="/")
                return resp
            return HTMLResponse(LOCKED, status_code=401)
        if not path.startswith("/static/") and not valid_session(request.cookies.get(cookie, "")):
            return HTMLResponse(LOCKED, status_code=401)
        if request.method not in ("GET", "HEAD"):
            refused = refuse_post(request)
            if refused is not None:
                return refused
        return await call_next(request)

    @app.middleware("http")
    async def secure(request: Request, call_next):
        return _secure(await guard(request, call_next), request.url.path)

    def html(render) -> Response:
        c = ctx()
        if c.audit.status == "setup" and render is not start_page:
            return RedirectResponse("/demarrage", status_code=303)
        return HTMLResponse(render(c))

    @app.get("/", response_class=HTMLResponse)
    def today():
        return html(today_page)

    @app.get("/jours", response_class=HTMLResponse)
    def days():
        return html(_days_page)

    @app.get("/ensemble", response_class=HTMLResponse)
    def overview():
        return html(overview_page)

    @app.get("/donnees", response_class=HTMLResponse)
    def data():
        return html(lambda c: data_page(c, thumbs))

    @app.get("/parametres", response_class=HTMLResponse)
    def settings():
        return html(settings_page)

    @app.get("/demarrage", response_class=HTMLResponse)
    def start():
        c = ctx()
        if c.audit.status != "setup":
            return RedirectResponse("/", status_code=303)
        return HTMLResponse(start_page(c))

    @app.get("/rapport/{kind}", response_class=HTMLResponse)
    def rapport(kind: str, imprimer: int = 0):
        if kind not in ("resume", "complet"):
            raise HTTPException(404)
        return html(lambda c: report(c, kind, autoprint=bool(imprimer)))

    def _fname(c: Ctx, ext: str) -> str:
        return "workprint-%s.%s" % (c.audit.start.strftime("%Y-%m") if c.audit.start else "audit", ext)

    def export(ext: str, media_type: str, render) -> Response:
        c = ctx()
        if c.audit.status == "setup":
            return RedirectResponse("/demarrage", status_code=303)
        return Response(
            render(c).encode("utf-8"),
            media_type=media_type,
            headers={"Content-Disposition": 'attachment; filename="%s"' % _fname(c, ext)},
        )

    @app.get("/export.csv")
    def export_csv():
        return export(
            "csv",
            "text/csv; charset=utf-8",
            lambda c: "\ufeff" + to_csv(export_rows(c), [k for k, _, _ in export_cols(c.audit.level)]),
        )

    @app.get("/export.json")
    def export_json():
        return export("json", "application/json", lambda c: to_json(export_rows(c)))

    @app.get("/icone/{label}")
    def icone(label: str):
        # un site vu dans un navigateur (« Gmail ») ne prend pas l'icône du navigateur ; « Chrome » lui-même, si
        browser = _browser_named(label)
        exe = browser or exe_of.get(label) or _exe_for_label(label) or ""
        if exe and (browser or not _is_browser(exe)):
            png = db.icon(exe)
            if png:
                return Response(png, media_type="image/png")
        if not exe or _is_browser(exe):  # un site : son icône, si le navigateur l'a gardée
            png = _site_icon(label)
            if png:
                return Response(png, media_type="image/png")
        return Response(letter_tile(label), media_type="image/svg+xml")

    # -- actions -------------------------------------------------------------------------------
    # Le corps est lu ici ; le travail (SQLite, bloquant) tourne dans un fil à part, pas dans la boucle.

    async def body(request: Request) -> dict:
        try:
            data = await request.json()
        except ValueError as exc:
            raise HTTPException(400, "JSON invalide") from exc
        if not isinstance(data, dict):
            raise HTTPException(400, "JSON invalide")
        return data

    def action(path: str, kind: str, needs_body: bool = True):
        def register(fn):
            async def endpoint(request: Request):
                d = await body(request) if needs_body else {}
                extra = await run_in_threadpool(fn, d)
                await run_in_threadpool(changed, kind)
                return JSONResponse({"ok": True, **(extra or {})})

            endpoint.__name__ = fn.__name__
            app.post(path)(endpoint)
            return fn

        return register

    @action("/api/start", "settings")
    def api_start(d: dict):
        level = d.get("level", "detailed")
        duration = d.get("duration", "10d")
        if not isinstance(level, str) or not isinstance(duration, str):
            raise HTTPException(400, "Réglage inconnu")
        if level not in LEVELS_ORDER or duration not in DURATIONS:
            raise HTTPException(400, "Réglage inconnu")
        a = audit()
        if a.status != "setup":
            raise HTTPException(409, "Un audit est déjà en cours")
        cost = _cost(d.get("hourly_cost"), 35)
        t = now or datetime.now()  # l'audit commence au clic : ce jour-là est le Jour 1
        db.set_settings(
            status="running",
            level=level,
            duration=duration,
            hourly_cost=cost,
            start=t.date().isoformat(),
            started_at=t.timestamp(),
            stopped_on=None,
            stopped_at=None,
            paused_until=0,
        )

    @action("/api/level", "level")
    def api_level(d: dict):
        level = d.get("level")
        if level not in LEVELS_ORDER:
            raise HTTPException(400, "Niveau inconnu")
        db.set_settings(level=level)
        if d.get("erase"):
            remove_shots(db.drop_above_level(level))
            if level != "complete":
                remove_shots(p.name for p in (data_dir() / "captures").glob("*.jpg"))

    @action("/api/settings", "settings")
    def api_settings(d: dict):
        values = {}
        if "hourly_cost" in d:
            values["hourly_cost"] = _cost(d["hourly_cost"], 0)
        for k in ("show_euros", "erase_at_end"):
            if k in d:
                values[k] = _bool(d[k])
        db.set_settings(**values)

    @action("/api/pause", "settings")
    def api_pause(d: dict):
        a = audit()
        if a.status != "running":
            raise HTTPException(409, "L’audit n’est pas en cours")
        minutes = _int(d.get("minutes", 60), 60, -1, 24 * 60)  # -1 : jusqu'à « Reprendre »
        until = pause_end(now or datetime.now(), minutes, int(a["day_start_hour"]))
        db.set_settings(paused_until=until.timestamp())

    @action("/api/resume", "settings", needs_body=False)
    def api_resume(d: dict):
        db.set_settings(paused_until=0)

    @action("/api/duration", "settings")
    def api_duration(d: dict):
        duration = d.get("duration")
        if not isinstance(duration, str) or duration not in DURATIONS:
            raise HTTPException(400, "Durée inconnue")
        a = audit()
        if a.status != "running":
            raise HTTPException(409, "L’audit n’est pas en cours")
        if a.start and len(audit_days(a.start, duration)) < a.day_index:
            raise HTTPException(400, "Cette durée est plus courte que les jours déjà mesurés")
        db.set_settings(duration=duration)

    @action("/api/stop", "settings", needs_body=False)
    def api_stop(d: dict):
        a = audit()
        if a.status == "setup":
            raise HTTPException(409, "Aucun audit en cours")
        if a.day_index == 0:  # pas encore commencé : on annule et on revient à l'écran de démarrage
            db.set_settings(status="setup", start=None, stopped_on=None, stopped_at=None, paused_until=0)
        else:
            t = now or datetime.now()
            db.set_settings(status="stopped", stopped_on=t.date().isoformat(), stopped_at=t.timestamp())

    @action("/api/exclude", "exclude")
    def api_exclude(d: dict):
        raw = " ".join(INVISIBLE.sub("", str(d.get("key") or "")).split())[:120]
        if not raw:
            raise HTTPException(400, "Nom vide")
        if not exe_of:
            ctx()
        if raw.lower().endswith(".exe"):
            exe = raw.lower()
            label = Labeler(db.labels()).app(exe)[0]
        else:
            seen = exe_of.get(raw) or _exe_for_label(raw)
            exe = _browser_named(raw) or (seen.lower() if seen and not _is_browser(seen) else None)
            label = raw
        key = exe or normalize(raw)  # un navigateur ou un logiciel par son .exe ; sinon un site, par un mot
        if not exe and len(key) < 3:
            raise HTTPException(400, "Nom trop court : 3 caractères au moins")
        if not _seen(key, exe):  # un nom au hasard n'exclurait rien : seulement ce qui a été vu sur ce PC
            raise HTTPException(400, "Choisis un logiciel ou un site déjà vu sur cet ordinateur.")
        excl = [e for e in db.settings().get("excluded") or [] if isinstance(e, dict) and e.get("key") != key]
        excl.append({"key": key, "label": label})
        db.set_settings(excluded=excl)
        if d.get("erase", True):
            remove_shots(db.forget_app(key))
        return {"key": key}

    @action("/api/unexclude", "exclude")
    def api_unexclude(d: dict):
        excl = [e for e in db.settings().get("excluded") or [] if isinstance(e, dict) and e.get("key") != d.get("key")]
        db.set_settings(excluded=excl)

    @action("/api/erase", "erase", needs_body=False)
    def api_erase(d: dict):
        db.erase_all()
        remove_shots(p.name for p in (data_dir() / "captures").glob("*.jpg"))

    return app

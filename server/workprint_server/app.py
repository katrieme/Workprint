"""API FastAPI : réception des agents + API d'analyse + dashboard."""

from __future__ import annotations

import csv
import hmac
import io
import logging
import secrets
import threading
import zipfile
from datetime import date, datetime
from pathlib import Path

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
from fastapi.security import HTTPBasic, HTTPBasicCredentials
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import analytics, report
from .config import ServerConfig, check_password, database_path
from .db import Database
from .labeling import load_catalog

log = logging.getLogger("workprint.server")
STATIC = Path(__file__).with_name("static")
MAX_EVENTS_PER_BATCH = 5000


class RegisterBody(BaseModel):
    agent_id: str = Field(min_length=8, max_length=64)
    mode: str = "pseudonymized"
    department: str = ""
    consent_at: str | None = None
    agent_version: str | None = None
    os: str | None = None
    policy_version: int | None = None
    username: str | None = None
    display_name: str | None = None
    machine: str | None = None
    user_key: str | None = None
    machine_key: str | None = None


class IngestBody(BaseModel):
    agent_id: str
    events: list[dict]


class WithdrawBody(BaseModel):
    agent_id: str


class LabelBody(BaseModel):
    kind: str  # app | domain | title
    key: str
    label: str
    category: str


def create_app(cfg: ServerConfig | None = None, db: Database | None = None) -> FastAPI:
    cfg = cfg or ServerConfig()
    db = db or Database(database_path())
    db.seed_labels(load_catalog())
    db.purge_older_than(int(cfg.get("retention_days", 120)))

    app = FastAPI(title="Workprint", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.cfg, app.state.db = cfg, db
    basic = HTTPBasic(realm="Workprint")

    def purge_loop():
        stop = threading.Event()
        while not stop.wait(86400):
            db.purge_older_than(int(cfg.get("retention_days", 120)))

    threading.Thread(target=purge_loop, daemon=True, name="purge").start()

    # -- authentification -----------------------------------------------------
    def agent_auth(authorization: str = Header(default="")) -> None:
        token = authorization.removeprefix("Bearer ").strip()
        if not token or not hmac.compare_digest(token, cfg["enroll_token"]):
            raise HTTPException(401, "jeton d'enrôlement invalide")

    def admin_auth(creds: HTTPBasicCredentials = Depends(basic)) -> str:
        ok_user = secrets.compare_digest(creds.username, cfg["admin_user"])
        if not (ok_user and check_password(creds.password, cfg["admin_password_hash"])):
            raise HTTPException(401, "identifiants invalides", headers={"WWW-Authenticate": 'Basic realm="Workprint"'})
        return creds.username

    # -- API agents ---------------------------------------------------------
    @app.get("/api/v1/policy", dependencies=[Depends(agent_auth)])
    def policy():
        return cfg.agent_policy()

    @app.post("/api/v1/register", dependencies=[Depends(agent_auth)])
    def register(body: RegisterBody):
        if body.mode != cfg.policy["privacy_mode"]:
            raise HTTPException(409, "mode de confidentialité obsolète : recharger la politique")
        alias = db.register_agent(body.model_dump())
        return {"alias": alias}

    @app.post("/api/v1/ingest", dependencies=[Depends(agent_auth)])
    def ingest(body: IngestBody):
        if len(body.events) > MAX_EVENTS_PER_BATCH:
            raise HTTPException(413, "lot trop volumineux")
        if not db.agent_exists(body.agent_id):
            raise HTTPException(409, "agent inconnu : enregistrement requis")
        return db.ingest(body.agent_id, body.events)

    @app.post("/api/v1/withdraw", dependencies=[Depends(agent_auth)])
    def withdraw(body: WithdrawBody):
        db.withdraw_agent(body.agent_id)
        return {"erased": True}

    # -- API d'analyse -------------------------------------------------------
    def filters(
        date_from: date | None = Query(None, alias="from"),
        date_to: date | None = Query(None, alias="to"),
        department: str = "",
        agent: str = "",
    ) -> analytics.Filters:
        return analytics.Filters(date_from, date_to, department, agent)

    def dataset(f: analytics.Filters) -> analytics.Dataset:
        min_group = int(cfg.get("min_group_size", 3)) if cfg.policy["privacy_mode"] == "pseudonymized" else 1
        return analytics.Dataset(db, cfg.get("timezone", "Europe/Paris"), f, min_group)

    admin = [Depends(admin_auth)]

    @app.get("/api/admin/overview", dependencies=admin)
    def overview(f: analytics.Filters = Depends(filters)):
        return analytics.overview(dataset(f))

    @app.get("/api/admin/activities", dependencies=admin)
    def activities(f: analytics.Filters = Depends(filters)):
        ds = dataset(f)
        return {
            "activities": analytics.activities(ds),
            "categories": analytics.categories(ds),
            "documents": analytics.documents(ds),
        }

    @app.get("/api/admin/domains", dependencies=admin)
    def domains(f: analytics.Filters = Depends(filters), noise: bool = False):
        return analytics.domains(dataset(f), include_noise=noise)

    @app.get("/api/admin/patterns", dependencies=admin)
    def patterns(f: analytics.Filters = Depends(filters), min_occurrences: int = 4, min_days: int = 2):
        ds = dataset(f)
        return {
            "patterns": analytics.patterns(ds, min_occurrences, min_days),
            "transfers": analytics.transfers(ds),
            "click_actions": analytics.click_actions(ds),
            "click_sequences": analytics.click_sequences(ds),
        }

    @app.get("/api/admin/rhythms", dependencies=admin)
    def rhythms(f: analytics.Filters = Depends(filters)):
        ds = dataset(f)
        return {"heatmap": analytics.heatmap(ds), "daily": analytics.daily(ds)}

    @app.get("/api/admin/people", dependencies=admin)
    def people(f: analytics.Filters = Depends(filters)):
        ds = dataset(f)
        return {
            "people": analytics.people(ds),
            "departments": analytics.departments(ds),
            "mode": cfg.policy["privacy_mode"],
        }

    @app.get("/api/admin/unlabeled", dependencies=admin)
    def unlabeled(f: analytics.Filters = Depends(filters)):
        return analytics.unlabeled(dataset(f))

    @app.get("/api/admin/labels", dependencies=admin)
    def labels():
        rows = db.query(
            "SELECT kind, key, label, category, source FROM labels WHERE source='manual' ORDER BY kind, key"
        )
        return {"categories": load_catalog()["categories"], "manual": [dict(r) for r in rows]}

    @app.post("/api/admin/labels", dependencies=admin)
    def set_label(body: LabelBody):
        if body.kind not in ("app", "domain", "title") or not body.key.strip() or not body.label.strip():
            raise HTTPException(400, "étiquette invalide")
        db.set_label(body.kind, body.key.strip(), body.label.strip(), body.category.strip() or "Non classé")
        return {"ok": True}

    @app.get("/api/admin/meta", dependencies=admin)
    def meta(request: Request):
        depts = sorted(
            {
                r["department"]
                for r in db.query("SELECT DISTINCT department FROM agents WHERE withdrawn_at IS NULL")
                if r["department"]
            }
        )
        agents = [
            {
                "agent_id": r["agent_id"],
                "name": r["display_name"] if r["mode"] == "named" and r["display_name"] else r["alias"],
                "last_seen": r["last_seen"],
            }
            for r in db.query("SELECT * FROM agents WHERE withdrawn_at IS NULL ORDER BY alias")
        ]
        return {
            "policy": cfg.policy,
            "departments": depts,
            "agents": agents,
            "enroll_token": cfg["enroll_token"],
            "server_url": str(request.base_url).rstrip("/"),
            "retention_days": cfg.get("retention_days"),
            "min_group_size": cfg.get("min_group_size"),
        }

    @app.put("/api/admin/policy", dependencies=admin)
    def update_policy(changes: dict):
        try:
            return cfg.update_policy(changes)
        except ValueError as exc:
            raise HTTPException(400, str(exc)) from exc

    @app.delete("/api/admin/agents/{agent_id}", dependencies=admin)
    def erase_agent(agent_id: str):
        db.withdraw_agent(agent_id)
        return {"erased": True}

    @app.get("/api/admin/export.zip", dependencies=admin)
    def export(f: analytics.Filters = Depends(filters)):
        ds = dataset(f)
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:

            def put(name, rows):
                out = io.StringIO()
                if rows:
                    w = csv.DictWriter(out, fieldnames=list(rows[0].keys()), delimiter=";")
                    w.writeheader()
                    for r in rows:
                        w.writerow({k: " > ".join(v) if isinstance(v, list) else v for k, v in r.items()})
                z.writestr(name, "\ufeff" + out.getvalue())

            put("activites.csv", analytics.activities(ds))
            put("taches_repetitives.csv", analytics.patterns(ds))
            put("transferts_copier_coller.csv", analytics.transfers(ds))
            put("saas_et_serveurs.csv", analytics.domains(ds))
            put("actions_clics.csv", analytics.click_actions(ds, limit=10_000))
            put("procedures_clics.csv", analytics.click_sequences(ds, limit=10_000))
            put("postes.csv", analytics.people(ds))
            put(
                "journal_activite.csv",
                [
                    {
                        "poste": ds.agents[x["agent_id"]]["name"],
                        "service": ds.agents[x["agent_id"]]["department"],
                        "debut": ds.local(x["t0"]).isoformat(timespec="seconds"),
                        "fin": ds.local(x["t1"]).isoformat(timespec="seconds"),
                        "duree_s": round(x["dur"]),
                        "activite": x["label"],
                        "categorie": x["category"],
                        "application": x["app"],
                        "titre": x["title"],
                        "type_document": x["doc_ext"],
                    }
                    for x in ds.focus
                ],
            )
        stamp = datetime.now().strftime("%Y%m%d")
        return Response(
            buf.getvalue(),
            media_type="application/zip",
            headers={"Content-Disposition": f'attachment; filename="workprint_{stamp}.zip"'},
        )

    @app.get("/report", dependencies=admin, response_class=HTMLResponse)
    def html_report(f: analytics.Filters = Depends(filters)):
        return report.render(dataset(f), cfg.policy)

    # -- dashboard -------------------------------------------------------------
    @app.get("/", dependencies=admin)
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app

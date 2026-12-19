"""Tests : minimisation côté agent, API serveur, droit d'effacement, analyses."""

import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "agent"), str(ROOT / "server")]

from workprint_agent import privacy  # noqa: E402
from workprint_agent.config import Policy  # noqa: E402
from workprint_server import analytics  # noqa: E402
from workprint_server.app import create_app  # noqa: E402
from workprint_server.config import ServerConfig  # noqa: E402
from workprint_server.db import Database  # noqa: E402
from workprint_server.demo import seed  # noqa: E402

AUTH = ("admin", "test-password-123")


# -- agent : minimisation ------------------------------------------------------
def test_redaction_removes_personal_data():
    title = "RE: facture 2024-118 de jean.dupont@client.fr - 06 12 34 56 78 - C:\\Users\\jd\\compta.xlsx"
    out = privacy.filter_title(title, "outlook.exe", "redacted", set())
    assert "jean.dupont" not in out and "06 12" not in out and "2024-118" not in out and "C:\\" not in out
    assert "[email]" in out and "[tel]" in out


def test_private_windows_and_excluded_apps_are_dropped():
    assert privacy.filter_title("Banque - InPrivate - Microsoft Edge", "msedge.exe", "full", set()) == ""
    assert privacy.filter_title("Coffre", "keepass.exe", "full", set()) == ""
    assert privacy.filter_title("Mon appli", "perso.exe", "full", {"perso.exe"}) == ""
    assert privacy.filter_title("Budget.xlsx - Excel", "excel.exe", "none", set()) == ""


def test_doc_extension_and_pseudonym():
    assert privacy.doc_extension("Facture_[n].pdf - Adobe Acrobat") == "pdf"
    assert privacy.pseudonym("sel", "PME\\Claire") == privacy.pseudonym("sel", "pme\\claire")
    assert privacy.pseudonym("sel", "a") != privacy.pseudonym("autre", "a")


def test_consent_key_changes_with_mode():
    a = Policy(privacy_mode="pseudonymized")
    b = Policy(privacy_mode="named")
    assert a.consent_key() != b.consent_key()


def test_click_names_kept_only_for_commands():
    from workprint_agent.clicks import describe_element

    class El:
        def __init__(self, t, name):
            self.CurrentControlType, self.CurrentName = t, name
            self.CurrentAutomationId, self.CurrentProcessId = "btnSave", 42

    assert describe_element(El(50000, "Valider"), "redacted")[:2] == ("Bouton", "Valider")
    # élément de liste Outlook : son nom contient l'objet du mail -> jamais conservé
    assert describe_element(El(50007, "Facture client Dupont 4500 €"), "redacted")[:2] == ("Élément de liste", "")
    assert describe_element(El(50004, "IBAN FR76..."), "full")[1] == ""
    assert describe_element(El(50000, "Valider"), "none")[1] == ""


# -- serveur ------------------------------------------------------------------
@pytest.fixture()
def server(tmp_path):
    cfg, secrets_ = ServerConfig.initialize(tmp_path / "server.json", admin_password=AUTH[1])
    db = Database(tmp_path / "db.sqlite")
    client = TestClient(create_app(cfg, db))
    client.headers["Authorization"] = f"Bearer {secrets_['enroll_token']}"
    return cfg, db, client


def _ident(mode="pseudonymized", **extra):
    base = {"agent_id": "agent-0001-test", "mode": mode, "department": "Comptabilité", "consent_at": "2026-12-01"}
    base.update(extra)
    return base


def test_agent_flow_register_ingest_withdraw(server):
    cfg, db, c = server
    assert c.get("/api/v1/policy").json()["pseudonym_salt"] == cfg["pseudonym_salt"]
    # pas d'ingestion sans enregistrement
    assert c.post("/api/v1/ingest", json={"agent_id": "agent-0001-test", "events": []}).status_code == 409
    alias = c.post("/api/v1/register", json=_ident(user_key="abc", username="ne-doit-pas-etre-stocke")).json()["alias"]
    assert alias == "Comptabilité-01"
    row = db.query("SELECT * FROM agents")[0]
    assert row["username"] is None and row["user_key"] == "abc"

    events = [
        {
            "type": "focus",
            "start": "2026-12-01T09:00:00+00:00",
            "end": "2026-12-01T09:05:00+00:00",
            "app": "excel.exe",
            "title": "x.xlsx - Excel",
            "doc_ext": "xlsx",
        },
        {"type": "click", "ts": "2026-12-01T09:01:00+00:00", "app": "excel.exe", "control": "Bouton", "name": "Trier"},
        {"type": "clip", "ts": "2026-12-01T09:02:00+00:00", "app": "excel.exe"},
        {
            "type": "net",
            "start": "2026-12-01T09:00:00+00:00",
            "end": "2026-12-01T09:05:00+00:00",
            "app": "chrome.exe",
            "host": "app.pennylane.com",
            "port": 443,
            "samples": 10,
            "lan": False,
        },
        {"type": "bogus"},
    ]
    r = c.post("/api/v1/ingest", json={"agent_id": "agent-0001-test", "events": events}).json()
    assert r["focus"] == 1 and r["click"] == 1 and r["rejected"] == 1
    # renvoi du même lot (accusé perdu) : pas de doublon
    c.post("/api/v1/ingest", json={"agent_id": "agent-0001-test", "events": events})
    assert db.query("SELECT COUNT(*) n FROM focus")[0]["n"] == 1

    assert c.post("/api/v1/withdraw", json={"agent_id": "agent-0001-test"}).json()["erased"]
    for table in ("focus", "clicks", "clips", "net"):
        assert db.query(f"SELECT COUNT(*) n FROM {table}")[0]["n"] == 0


def test_bad_token_and_admin_auth(server):
    _, _, c = server
    assert c.get("/api/v1/policy", headers={"Authorization": "Bearer faux"}).status_code == 401
    assert c.get("/api/admin/overview", headers={"Authorization": ""}).status_code == 401
    assert c.get("/api/admin/overview", auth=AUTH).status_code == 200


def test_mode_switch_forces_reconsent(server):
    cfg, db, c = server
    v1 = cfg.policy["policy_version"]
    r = c.put("/api/admin/policy", json={"privacy_mode": "named"}, auth=AUTH)
    assert r.status_code == 200
    # un agent resté en mode pseudonymisé est refusé : il recharge la politique et redemande l'accord
    assert c.post("/api/v1/register", json=_ident()).status_code == 409
    alias = c.post("/api/v1/register", json=_ident("named", username="PME\\claire", display_name="Claire M.")).json()
    assert alias
    assert db.query("SELECT display_name FROM agents")[0]["display_name"] == "Claire M."
    c.put("/api/admin/policy", json={"collect_clicks": True}, auth=AUTH)
    assert cfg.policy["policy_version"] == v1 + 1
    assert c.put("/api/admin/policy", json={"privacy_mode": "nimporte"}, auth=AUTH).status_code == 400


def test_analytics_on_demo_data(server, tmp_path):
    cfg, db, c = server
    seed(cfg, agents=6, days=4, db=db)
    ds = analytics.Dataset(db, "Europe/Paris", analytics.Filters(), 3)
    ov = analytics.overview(ds)
    assert ov["agents_active"] == 6 and ov["active_hours"] > 50
    pats = analytics.patterns(ds)
    assert pats and all(len(set(p["steps"])) >= 2 for p in pats)
    assert any(p["manual_rekeying"] for p in pats)
    seqs = analytics.click_sequences(ds)
    assert seqs and all(len(s["steps"]) >= 3 for s in seqs)
    assert analytics.transfers(ds)
    labels = {a["label"] for a in analytics.activities(ds)}
    assert "Pennylane (web)" in labels or "Qonto (web)" in labels
    # petits services regroupés en mode pseudonymisé
    assert all(d["agents"] >= 3 or d["department"].startswith("Autres") for d in analytics.departments(ds))
    assert c.get("/report", auth=AUTH).status_code == 200
    assert c.get("/api/admin/export.zip", auth=AUTH).content[:2] == b"PK"


def test_dashboard_escapes_untrusted_titles(server):
    """Les titres viennent des postes : le dashboard doit les échapper (pas d'injection HTML)."""
    js = (ROOT / "server" / "workprint_server" / "static" / "app.js").read_text(encoding="utf-8")
    assert "sample_titles.map(esc)" in js


# -- renommage TaskScope -> Workprint : rien ne se perd ---------------------------------
def test_legacy_data_is_picked_up(tmp_path, monkeypatch):
    from workprint_agent import config as agent_config
    from workprint_server import config as server_config

    data = tmp_path / "data"
    data.mkdir()
    (data / "taskscope.sqlite").write_bytes(b"old-db")
    (data / "taskscope.sqlite-wal").write_bytes(b"wal")
    monkeypatch.delenv("WORKPRINT_DATA", raising=False)
    monkeypatch.setenv("TASKSCOPE_DATA", str(data))
    path = server_config.database_path()
    assert path.name == "workprint.sqlite" and path.read_bytes() == b"old-db"
    assert (data / "workprint.sqlite-wal").exists() and not (data / "taskscope.sqlite").exists()

    local = tmp_path / "local"
    (local / "TaskScope").mkdir(parents=True)
    (local / "TaskScope" / "state.json").write_text('{"consent": true}', encoding="utf-8")
    monkeypatch.delenv("WORKPRINT_USER_DIR", raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    user_dir = agent_config.user_data_dir()
    assert user_dir.name == "Workprint" and (user_dir / "state.json").exists()

    programdata = tmp_path / "pd"
    (programdata / "TaskScope").mkdir(parents=True)
    (programdata / "TaskScope" / "agent.json").write_text("{}", encoding="utf-8")
    monkeypatch.delenv("WORKPRINT_AGENT_CONFIG", raising=False)
    monkeypatch.setenv("PROGRAMDATA", str(programdata))
    assert agent_config.machine_config_path().parent.name == "TaskScope"


@pytest.mark.parametrize(
    "path",
    [
        "/api/admin/overview",
        "/api/admin/activities",
        "/api/admin/domains",
        "/api/admin/domains?noise=true",
        "/api/admin/patterns?min_occurrences=3",
        "/api/admin/rhythms",
        "/api/admin/people",
        "/api/admin/unlabeled",
        "/api/admin/meta",
        "/api/admin/labels",
        "/api/admin/overview?department=Comptabilit%C3%A9",
        "/report",
        "/api/admin/export.zip",
        "/",
    ],
)
def test_dashboard_endpoints_on_demo_data(server, path):
    cfg, db, c = server
    seed(cfg, agents=4, days=3, db=db)
    assert c.get(path, auth=AUTH).status_code == 200
    assert c.get(path, headers={"Authorization": ""}).status_code == 401

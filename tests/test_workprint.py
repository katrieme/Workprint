"""Tests de Workprint : masquage, niveaux de collecte, analyse, tableau de bord local."""

import sqlite3
import sys
import threading
import time
from datetime import date, datetime
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server"), str(ROOT / "agent")]

from workprint_agent import privacy  # noqa: E402
from workprint_server import analytics  # noqa: E402
from workprint_server import db as dbmod  # noqa: E402
from workprint_server.app import create_app  # noqa: E402
from workprint_server.config import DEFAULTS, Audit, audit_days  # noqa: E402
from workprint_server.db import Database  # noqa: E402
from workprint_server.demo import NOW, seed  # noqa: E402
from workprint_server.mask import mask  # noqa: E402

KEY = "cle-de-test"
HOST = {"host": "127.0.0.1:8765"}
POST = {**HOST, "origin": "http://127.0.0.1:8765", "content-type": "application/json"}
RUNNING = {"status": "running", "start": "2026-06-01", "duration": "10d"}
T0 = datetime(2026, 6, 1, 9).timestamp()  # premier jour de l'audit RUNNING


def running_db(tmp_path, level="detailed", **extra) -> Database:
    """Base d'un audit en cours depuis le 1er juin 2026 : db.record n'écrit que pendant un audit."""
    db = Database(tmp_path / "w.sqlite")
    db.set_settings(**RUNNING, level=level, **extra)
    return db


def login(app) -> TestClient:
    """Client déjà ouvert avec la clé locale, comme depuis l'icône."""
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    assert c.get(f"/ouvrir?k={KEY}", follow_redirects=False).status_code == 303
    return c


def valid_nir(body: str) -> str:
    return body + "%02d" % (97 - int(body) % 97)


# -- masquage --------------------------------------------------------------------------------
def test_mask_iban_card_and_nir():
    nir = valid_nir("1850578006084")
    text = f"Virement FR76 3000 6000 0112 3456 7890 189, carte 4111 1111 1111 1111, sécu {nir}"
    out = mask(text)
    assert "[IBAN]" in out and "[CARTE]" in out and "[N° SÉCU]" in out
    assert "3000 6000" not in out and "4111" not in out and nir not in out


def test_mask_leaves_ordinary_numbers():
    for text in ("Facture 2026-0412", "4111 1111 1111 1112", "Commande 1234567890123", "FR76 1234 5678 9012"):
        assert mask(text) == text


# -- niveaux ---------------------------------------------------------------------------------
def _events():
    ts = "2026-06-01T08:00:00+00:00"
    return [
        {"type": "focus", "start": ts, "end": "2026-06-01T08:01:00+00:00", "app": "excel.exe",
         "title": "Suivi.xlsx - Excel", "doc_ext": "xlsx", "url": "https://banque.example/compte"},
        {"type": "copy", "ts": ts, "app": "excel.exe", "text": "FR76 3000 6000 0112 3456 7890 189"},
        {"type": "paste", "ts": ts, "app": "divalto.exe"},
        {"type": "typing", "start": ts, "end": ts, "app": "divalto.exe", "keys": 12, "deletes": 2, "text": "bonjour"},
        {"type": "click", "ts": ts, "app": "divalto.exe", "control": "Bouton", "name": "Valider"},
        {"type": "net", "start": ts, "end": ts, "app": "chrome.exe", "host": "portail.example", "port": 443},
    ]  # fmt: skip


@pytest.mark.parametrize(
    ("level", "title", "url", "text", "clicks", "net"),
    [
        ("essential", "", "", "", 0, 0),
        ("detailed", "Suivi.xlsx - Excel", "", "", 1, 1),
        ("complete", "Suivi.xlsx - Excel", "https://banque.example/compte", "[IBAN]", 1, 1),
    ],
)
def test_level_decides_what_is_written(tmp_path, level, title, url, text, clicks, net):
    db = running_db(tmp_path, level)
    counts = db.record(_events(), "complete")  # le niveau enregistré l'emporte sur celui de l'appelant
    assert counts["rejected"] == 0
    focus = db.query("SELECT title, url FROM focus")[0]
    assert (focus["title"], focus["url"]) == (title, url)
    assert db.query("SELECT text FROM copies")[0]["text"] == text
    assert db.query("SELECT keys FROM typing")[0]["keys"] == 12  # la frappe est comptée à tous les niveaux
    assert db.query("SELECT text FROM typing")[0]["text"] == ("bonjour" if level == "complete" else "")
    assert len(db.query("SELECT * FROM clicks")) == clicks
    assert len(db.query("SELECT * FROM net")) == net


def test_lowering_the_level_erases_extra_data(tmp_path):
    db = running_db(tmp_path, "complete")
    db.record(_events(), "complete")
    db.drop_above_level("essential")
    assert db.query("SELECT title, url FROM focus")[0]["title"] == ""
    assert db.query("SELECT text FROM copies")[0]["text"] == ""
    assert not db.query("SELECT * FROM clicks") and not db.query("SELECT * FROM net")


def test_bad_events_are_rejected(tmp_path):
    db = Database(tmp_path / "w.sqlite")
    counts = db.record([{"type": "focus", "start": "x"}, {"type": "inconnu"}, {"type": "focus"}], "detailed")
    assert counts["rejected"] == 3


# -- protections fixes -----------------------------------------------------------------------
def test_private_windows_and_password_managers_are_never_recorded():
    assert privacy.never_record("msedge.exe", "Nouvel onglet - [InPrivate] - Microsoft Edge")
    assert privacy.never_record("firefox.exe", "Accueil — Navigation privée de Mozilla Firefox")
    assert privacy.never_record("keepass.exe", "Base.kdbx - KeePass")
    assert not privacy.never_record("excel.exe", "Suivi.xlsx - Excel")
    assert privacy.doc_extension("Suivi juin.xlsx - Excel") == "xlsx"


def test_excluded_apps_and_sites():
    au = Audit.load({"excluded": [{"key": "whatsapp.exe"}, {"key": "banque"}]})
    assert au.is_excluded("WhatsApp.exe")
    assert au.is_excluded("chrome.exe", "Ma Banque en ligne - Google Chrome")
    assert au.is_excluded("chrome.exe", "", "https://www.labanquepostale.fr")
    assert not au.is_excluded("excel.exe", "Suivi.xlsx - Excel")


# -- audit -----------------------------------------------------------------------------------
def test_audit_days_skip_weekends_and_holidays():
    days = audit_days(date(2026, 4, 30), "5d")  # 1er mai férié, puis week-end
    assert days == [date(2026, 4, 30), date(2026, 5, 4), date(2026, 5, 5), date(2026, 5, 6), date(2026, 5, 7)]


def test_audit_status_pause_and_stop():
    base = {"status": "running", "start": "2026-06-01", "duration": "10d"}
    now = datetime(2026, 6, 4, 10)
    assert Audit.load(base, now).collecting()
    assert not Audit.load({**base, "paused_until": now.timestamp() + 60}, now).collecting()
    stopped = Audit.load({**base, "status": "stopped", "stopped_on": "2026-06-03"}, now)
    assert stopped.status == "finished" and stopped.days[-1] == date(2026, 6, 3) and not stopped.collecting()
    assert not Audit.load({**base, "start": "2026-06-08"}, now).collecting()


# -- analyse sur la démo -----------------------------------------------------------------------
@pytest.fixture(scope="module")
def demo_db(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("demo") / "w.sqlite")
    seed(db)
    return db


def test_analytics_finds_the_main_trajet(demo_db):
    audit = Audit.load(demo_db.settings(), NOW)
    data = analytics.Data(demo_db, audit, audit.days[0], NOW.date())
    kept, _ = analytics.trajets(data)
    assert kept, "aucun trajet trouvé"
    top = kept[0]
    assert top.name == ("Outlook", "Excel", "Portail")
    assert top.n >= 100 and top.typed > 0
    assert sum(t.seconds for t in kept) > 5 * 3600


# -- tableau de bord ---------------------------------------------------------------------------
@pytest.fixture(scope="module")
def client(demo_db):
    return login(create_app(demo_db, KEY, now=NOW))


@pytest.mark.parametrize(
    "path", ["/", "/jours", "/ensemble", "/donnees", "/parametres", "/rapport/resume", "/rapport/complet"]
)
def test_pages_render_on_demo(client, path):
    r = client.get(path, headers=HOST)
    assert r.status_code == 200 and "<html" in r.text


def test_exports(client):
    csv = client.get("/export.csv", headers=HOST)
    assert csv.status_code == 200 and csv.content.startswith(b"\xef\xbb\xbf")
    assert csv.text.lstrip("\ufeff").splitlines()[0].startswith("date;heure;outil;fenetre;action")
    assert isinstance(client.get("/export.json", headers=HOST).json(), list)


def test_access_needs_the_local_key(demo_db):
    c = TestClient(create_app(demo_db, KEY, now=NOW))
    assert c.get("/", headers=HOST).status_code == 401
    assert c.get("/ouvrir?k=mauvaise", headers=HOST).status_code == 401
    c.cookies.set("wp_8765", KEY)  # la clé elle-même n'est pas un cookie valable
    assert c.get("/", headers=HOST).status_code == 401
    c.cookies.clear()  # un cookie non ASCII ne fait pas planter le serveur
    assert c.get("/", headers={**HOST, "cookie": "wp_8765=é".encode()}).status_code == 401
    r = c.get(f"/ouvrir?k={KEY}", headers=HOST, follow_redirects=False)
    cookie = r.headers["set-cookie"]
    assert r.status_code == 303 and "httponly" in cookie.lower() and KEY not in cookie
    assert c.get("/", headers=HOST).status_code == 200
    assert "script-src 'self'" in c.get("/", headers=HOST).headers["content-security-policy"]
    assert c.get("/", headers={"host": "evil.example"}).status_code == 400
    assert c.get("/", headers={"host": "testserver"}).status_code == 400


def test_ticket_opens_once(demo_db):
    app = create_app(demo_db, KEY, now=NOW)
    t = app.state.ticket()
    c = TestClient(app, base_url="http://127.0.0.1:8765")
    assert c.get(f"/ouvrir?t={t}", follow_redirects=False).status_code == 303
    c2 = TestClient(app, base_url="http://127.0.0.1:8765")
    assert c2.get(f"/ouvrir?t={t}", follow_redirects=False).status_code == 401


def test_posts_need_json_and_same_origin(client):
    assert client.post("/api/settings", headers={**POST, "origin": "http://evil.example"}, json={}).status_code == 403
    plain = {**POST, "content-type": "text/plain"}
    assert client.post("/api/settings", headers=plain, content="x").status_code == 415
    assert client.post("/api/settings", headers=POST, json={"hourly_cost": 35}).status_code == 200


def test_titles_from_the_base_are_escaped(tmp_path):
    db = running_db(tmp_path, "complete")
    evil = "<script>alert(1)</script>"
    t0 = datetime(2026, 6, 1, 9).timestamp()
    events = []
    for i in range(6):  # un petit trajet répété, pour que le titre apparaisse partout
        t = t0 + i * 60
        events += [
            {"type": "focus", "start": t, "end": t + 20, "app": "outlook.exe", "title": evil},
            {"type": "copy", "ts": t + 10, "app": "outlook.exe", "text": evil},
            {"type": "focus", "start": t + 20, "end": t + 50, "app": "excel.exe", "title": evil},
            {"type": "paste", "ts": t + 30, "app": "excel.exe"},
        ]
    assert db.record(events, "complete")["rejected"] == 0
    c = login(create_app(db, KEY, now=datetime(2026, 6, 1, 15)))
    for path in ("/", "/jours", "/ensemble", "/donnees", "/parametres", "/rapport/complet"):
        r = c.get(path, headers=HOST)
        assert r.status_code == 200, path
        assert evil not in r.text, path


# -- corrections de la relecture ----------------------------------------------------------------
@pytest.mark.parametrize(
    "text",
    [
        "fr76 3000 6000 0112 3456 7890 189",
        "FR76-3000-6000-0112-3456-7890-189",
        "FR76\u00a03000\u00a06000\u00a00112\u00a03456\u00a07890\u00a0189",
        "FR76\t3000\t6000\t0112\t3456\t7890\t189",
        "FR76 30006 00001 12345678901 89",
        "4111.1111.1111.1111",
        "4111 1111 1111 1111 12/27",
    ],
)
def test_masking_common_formats(text):
    assert not any(ch.isdigit() for ch in mask(text).replace("12/27", ""))


def test_masking_then_cut_never_keeps_a_piece(tmp_path):
    db = running_db(tmp_path, "complete")
    long = "x" * 1990 + " FR76 3000 6000 0112 3456 7890 189"
    db.record([{"type": "copy", "ts": T0, "app": "a.exe", "text": long}], "complete")
    assert "3000" not in db.query("SELECT text FROM copies")[0]["text"]


def test_erase_leaves_nothing_readable(tmp_path):
    db = running_db(tmp_path, "complete")
    db.record([{"type": "copy", "ts": T0, "app": "a.exe", "text": "SECRET-MOT-UNIQUE"}], "complete")
    db.erase_all()
    for f in tmp_path.iterdir():
        assert b"SECRET-MOT-UNIQUE" not in f.read_bytes(), f.name


def test_forgetting_a_site_erases_what_was_done_there(tmp_path):
    db = running_db(tmp_path, "complete")
    t = T0
    db.record(
        [
            {
                "type": "focus",
                "start": t + 100,
                "end": t + 200,
                "app": "chrome.exe",
                "title": "Banque en ligne - Chrome",
            },
            {"type": "typing", "start": t + 120, "end": t + 130, "app": "chrome.exe", "keys": 9, "text": "123"},
            {"type": "copy", "ts": t + 150, "app": "chrome.exe", "text": "x"},
            {"type": "paste", "ts": t + 160, "app": "chrome.exe"},
            {"type": "focus", "start": t + 300, "end": t + 400, "app": "chrome.exe", "title": "Autre - Chrome"},
            {"type": "copy", "ts": t + 350, "app": "chrome.exe", "text": "y"},
        ],
        "complete",
    )
    db.forget_app("banque")
    assert len(db.query("SELECT * FROM focus")) == 1
    assert [r["text"] for r in db.query("SELECT text FROM copies")] == ["y"]
    assert not db.query("SELECT * FROM typing") and not db.query("SELECT * FROM pastes")


def test_catalog_is_loaded_on_a_real_install(tmp_path):
    db = Database(tmp_path / "w.sqlite")
    assert "excel.exe" in db.labels()["app"]


def _api(tmp_path, now, **settings):
    db = Database(tmp_path / "w.sqlite")
    if settings:
        db.set_settings(**settings)
    return db, login(create_app(db, KEY, now=now))


def test_api_inputs_are_checked(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 1, 10), status="running", start="2026-06-01", duration="10d")
    assert c.post("/api/settings", headers=POST, json={"hourly_cost": "abc"}).status_code == 400
    assert c.post("/api/settings", headers=POST, json={"hourly_cost": "NaN"}).status_code == 400
    assert c.post("/api/duration", headers=POST, json={"duration": ["5d"]}).status_code == 400
    assert c.post("/api/settings", headers=POST, json={"show_euros": "false"}).status_code == 200
    assert db.settings()["show_euros"] is False
    assert c.post("/api/start", headers=POST, json={"level": "detailed"}).status_code == 409
    assert c.post("/api/exclude", headers=POST, json={"key": "e"}).status_code == 400


def test_pause_until_tomorrow_lasts_until_the_next_morning(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 5, 15), status="running", start="2026-06-01", duration="10d")
    assert c.post("/api/pause", headers=POST, json={"minutes": 0}).status_code == 200
    assert datetime.fromtimestamp(db.settings()["paused_until"]) == datetime(2026, 6, 8)  # vendredi → lundi, minuit


def test_stopping_before_the_first_day_goes_back_to_setup(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 6, 10), status="running", start="2026-06-08", duration="10d")
    assert c.post("/api/stop", headers=POST, json={}).status_code == 200
    assert db.settings()["status"] == "setup"


def test_duration_cannot_be_shorter_than_what_was_measured(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 10, 10), status="running", start="2026-06-01", duration="10d")
    assert c.post("/api/duration", headers=POST, json={"duration": "5d"}).status_code == 400
    assert c.post("/api/duration", headers=POST, json={"duration": "1m"}).status_code == 200


def test_demo_refuses_to_erase_a_real_audit(tmp_path, monkeypatch):
    from workprint_server.__main__ import main

    monkeypatch.setenv("WORKPRINT_DATA", str(tmp_path))
    Database(tmp_path / "workprint.sqlite").set_settings(status="running", start="2026-06-01")
    assert main(["demo"]) == 1


# -- masquage : tableaux, CSV, numéros collés -----------------------------------------------------
CARD = "4970 1012 3456 7893"
NIR = valid_nir("1850578006084")


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Dupont\t06 12 34 56 78\t75011\t732 829 320 00074\t4970 1012 3456 7893\tOK",
            "Dupont\t06 12 34 56 78\t75011\t732 829 320 00074\t[CARTE]\tOK",
        ),
        ("Durand\t75011\t4970101234567893", "Durand\t75011\t[CARTE]"),
        ("Dupont;0612345678;4970101234567893;75011", "Dupont;0612345678;[CARTE];75011"),
        ("Nom,Carte,CP\nDurand,4970 1012 3456 7893,75011", "Nom,Carte,CP\nDurand,[CARTE],75011"),
        ("Tél  06 12 34 56 78  carte 4970 1012 3456 7893", "Tél  06 12 34 56 78  carte [CARTE]"),
        ("4970 1012 3456 7893 / 5555 5555 5555 4444 et 4111111111111111", "[CARTE] / [CARTE] et [CARTE]"),
        ("4970\u00a01012\u00a03456\u00a07893", "[CARTE]"),
        ("4970\u202f1012\u202f3456\u202f7893 ok", "[CARTE] ok"),
        ("4970-1012-3456-7893", "[CARTE]"),
        ("CB4970101234567893", "CB[CARTE]"),
        ("Amex 3782 822463 10005, Diners 3056 930902 5904", "Amex [CARTE], Diners [CARTE]"),
        ("Carte\t4970 1012 3456 7893\t12/27\t123\tOK", "Carte\t[CARTE]\tOK"),
        ("carte 4970101234567893 exp 12/2027 cvv 123 merci", "carte [CARTE] merci"),
        ("IBANFR7630006000011234567890189 merci", "IBAN[IBAN] merci"),
        ("IBAN:FR76 3000 6000 0112 3456 7890 189", "IBAN:[IBAN]"),
        ("ref" + "A1" * 60 + "FR7630006000011234567890189", "ref" + "A1" * 60 + "[IBAN]"),
        ("fr76-3000-6000-0112-3456-7890-189", "[IBAN]"),
        ("BE71 0961 2345 6769 et DE89 3704 0044 0532 0130 00", "[IBAN] et [IBAN]"),
        ("Dupont\tFR76 3000 6000 0112 3456 7890 189\t75011", "Dupont\t[IBAN]\t75011"),
        ("sécu " + NIR, "sécu [N° SÉCU]"),
        ("1 85 05 78 006 084 " + NIR[-2:], "[N° SÉCU]"),
        ("1 85 05 78 006 084\t" + NIR[-2:], "[N° SÉCU]"),
        ("NIR 1850578006084 sans clé", "NIR [N° SÉCU] sans clé"),
        ("Durand\t1 85 05 78 006 084\t75011", "Durand\t[N° SÉCU]\t75011"),
    ],
)
def test_masking_table(text, expected):
    assert mask(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "Tél 06 12 34 56 78, +33 6 12 34 56 78",
        "SIRET 732 829 320 00074 / 73282932000074 / 552 100 554 00025",
        "Paris 75011\t75011\t2026-06-01\t1 234 567,89 €",
        "Facture 2026-0412",
        "Commande 1234567890123",
        "4111 1111 1111 1112",
        "FR76 1234 5678 9012",
        "Knowledge base 2026",
        "1 85 13 78 006 084",  # mois 13 : pas un NIR
    ],
)
def test_masking_keeps_ordinary_numbers(text):
    assert mask(text) == text


# NAS canadien : même format et même clé qu'un SIREN, donc reconnu à son libellé ou à ses tirets.
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("NAS 046 454 286", "NAS [NAS]"),
        ("NAS : 046454286 reçu", "NAS : [NAS] reçu"),
        ("nas n° 046.454.286", "nas n° [NAS]"),
        ("N.A.S. 046 454 286", "N.A.S. [NAS]"),
        ("SIN# 046-454-286", "SIN# [NAS]"),
        ("Numéro d'assurance sociale : 046 454 286", "Numéro d'assurance sociale : [NAS]"),
        ("Numéro d’assurance sociale\u00a0: 046\u00a0454\u00a0286", "Numéro d’assurance sociale\u00a0: [NAS]"),
        ("Social insurance number: 046 454 286", "Social insurance number: [NAS]"),
        ("Tremblay\tNAS\t046 454 286\tH2X 1Y4", "Tremblay\tNAS\t[NAS]\tH2X 1Y4"),
        ("NAS 046 454 286 1980-01-01", "NAS [NAS] 1980-01-01"),
        ("T1 2025 Tremblay 046-454-286", "T1 2025 Tremblay [NAS]"),
        ("Tremblay-046-454-286.pdf", "Tremblay-[NAS].pdf"),
        # tout séparateur après le libellé
        ("NAS;046454286", "NAS;[NAS]"),
        ("NAS,046454286", "NAS,[NAS]"),
        ("NAS|046 454 286", "NAS|[NAS]"),
        ("NAS (046 454 286)", "NAS ([NAS])"),
        ("NAS - 046 454 286", "NAS - [NAS]"),
        ("NAS_046454286", "NAS_[NAS]"),
        ("NAS.046.454.286.2025.pdf", "NAS.[NAS].2025.pdf"),
        ("T1_NAS_046_454_286.pdf", "T1_NAS_[NAS].pdf"),
        ('{"nas": "046454286"}', '{"nas": "[NAS]"}'),
        ("SIN number: 046 454 286", "SIN number: [NAS]"),
        ('Votre "NAS" ?\n046 454 286', 'Votre "NAS" ?\n[NAS]'),
        # nom de fichier : une date ou une lettre à côté du numéro
        ("2025-046-454-286.pdf", "2025-[NAS].pdf"),
        ("046-454-286-2025", "[NAS]-2025"),
        ("046-454-286a.pdf", "[NAS]a.pdf"),
        ("Tremblay046-454-286.pdf", "Tremblay[NAS].pdf"),
        ("2025-04-30-046-454-286.pdf", "2025-04-30-[NAS].pdf"),
        ("T1-2025-046-454-286.pdf", "T1-2025-[NAS].pdf"),
        ("T1-046-454-286.pdf", "T1-[NAS].pdf"),
        ("TP-1-046-454-286.pdf", "TP-1-[NAS].pdf"),
        ("RL-1-046-454-286.pdf", "RL-1-[NAS].pdf"),
        ("Nom, prénom, NAS :\n046 454 286, Roy, Anne", "Nom, prénom, NAS :\n[NAS], Roy, Anne"),  # une question
        ("046-454-286-20250430.pdf", "[NAS]-20250430.pdf"),
        # NAS temporaire : commence par 9
        ("NAS: 912 345 675", "NAS: [NAS]"),
        ("2025-900-123-456.pdf", "2025-[NAS].pdf"),
        # point, puis un jour ou un numéro de copie : ce n'est pas une adresse IP
        ("NAS.046.454.286.30.04.2025.pdf", "NAS.[NAS].30.04.2025.pdf"),
        ("NAS: 046.454.286.12 Tremblay", "NAS: [NAS].12 Tremblay"),
        ("NAS 130.192.206.25.pdf", "NAS [NAS].25.pdf"),
        # tirets typographiques (Word)
        ("Tremblay 046\u2011454\u2011286", "Tremblay [NAS]"),
        ("2025\u2013046\u2013454\u2013286.pdf", "2025\u2013[NAS].pdf"),
        ("Tremblay 046\u2014454\u2014286", "Tremblay [NAS]"),
        ("NAS 046\u2011454 286", "NAS [NAS]"),
        ("RL1-046-454-286.pdf", "RL1-[NAS].pdf"),
        # formulaire : pointillés, soulignés, colonnes alignées
        ("NAS" + "." * 40 + " 046 454 286", "NAS" + "." * 40 + " [NAS]"),
        ("NAS : " + "_" * 40 + "046 454 286", "NAS : " + "_" * 40 + "[NAS]"),
        ("NAS" + " " * 300 + "046 454 286", "NAS" + " " * 300 + "[NAS]"),
        # plusieurs numéros après un seul libellé
        ("NAS\t046 454 286\t130 692 544", "NAS\t[NAS]\t[NAS]"),
        ("NAS : 046 454 286 / 130 692 544", "NAS : [NAS] / [NAS]"),
        ("NAS : 046 454 286 et 130 692 544", "NAS : [NAS] et [NAS]"),
        # une carte ou un téléphone à côté ne prend pas une partie du NAS
        ("NAS: 046 454 286 6135550123", "NAS: [NAS] 6135550123"),
        ("4111 1111 1111 1111 046-454-286", "[CARTE] [NAS]"),
    ],
)
def test_masking_canadian_sin(text, expected):
    assert mask(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Nom\tNAS\tVille\r\nTremblay\t046 454 286\tLaval\r\nRoy\tà venir\t\r\nCôté\t912345675\tGatineau\r\n",
            "Nom\tNAS\tVille\r\nTremblay\t[NAS]\tLaval\r\nRoy\tà venir\t\r\nCôté\t[NAS]\tGatineau\r\n",
        ),
        ("Nom;SIN\nTremblay;046454286\nRoy;130692544", "Nom;SIN\nTremblay;[NAS]\nRoy;[NAS]"),
        (
            'Nom,"NAS",Ville\n"Tremblay, Jean","046454286",Laval\n"Roy, Anne",130 692 544,Gatineau',
            'Nom,"NAS",Ville\n"Tremblay, Jean","[NAS]",Laval\n"Roy, Anne",[NAS],Gatineau',
        ),
        ("| Nom | NAS |\n|---|---|\n| Roy | 130 692 544 |", "| Nom | NAS |\n|---|---|\n| Roy | [NAS] |"),
        ("NAS\r\n046454286\r\n130692544", "NAS\r\n[NAS]\r\n[NAS]"),
        (
            "Clients 2025\nNuméro d’assurance sociale (NAS)\tNom\n046454286\tTremblay\n130692544\tRoy",
            "Clients 2025\nNuméro d’assurance sociale (NAS)\tNom\n[NAS]\tTremblay\n[NAS]\tRoy",
        ),
        # seule la colonne du NAS est touchée : le SIREN d'à côté reste lisible
        (
            "SIREN;Nom;NAS\n732829320;Dupont;046454286\n732 829 320;Roy;130692544",
            "SIREN;Nom;NAS\n732829320;Dupont;[NAS]\n732 829 320;Roy;[NAS]",
        ),
        (
            "SIREN;Client;Numéro d'assurance sociale\n732829320;Dupont;046454286",
            "SIREN;Client;Numéro d'assurance sociale\n732829320;Dupont;[NAS]",
        ),
        ("N°;NAS\n100000009;046454286", "N°;NAS\n100000009;[NAS]"),
        ("| # | NAS |\n|---|---|\n| 732829320 | 046 454 286 |", "| # | NAS |\n|---|---|\n| 732829320 | [NAS] |"),
        # un téléphone ou une carte dans la colonne voisine
        (
            "Nom\tNAS\tTéléphone\nTremblay\t046 454 286\t5145550100\nRoy\t046-454-286\t4035550123",
            "Nom\tNAS\tTéléphone\nTremblay\t[NAS]\t5145550100\nRoy\t[NAS]\t4035550123",
        ),
        ("Carte\tNAS\n4111 1111 1111 1111\t046 454 286", "Carte\tNAS\n[CARTE]\t[NAS]"),
        # tous les numéros de la cellule
        ("Nom;NAS\nRoy;046 454 286 et 130 692 544", "Nom;NAS\nRoy;[NAS] et [NAS]"),
        ("Nom\tNAS\nRoy\ttemp. 912345675", "Nom\tNAS\nRoy\ttemp. [NAS]"),
        # guillemet seul (« idem ») : ce n'est pas une cellule entre guillemets
        (
            'Nom\tVille\tNAS\r\nCôté\t"\t130692544\r\nDubé\t"\t912345675\r\n',
            'Nom\tVille\tNAS\r\nCôté\t"\t[NAS]\r\nDubé\t"\t[NAS]\r\n',
        ),
        (
            '| Nom | Ville | NAS |\n| Côté | " | 130692544 |\n| Dubé | " | 912345675 |',
            '| Nom | Ville | NAS |\n| Côté | " | [NAS] |\n| Dubé | " | [NAS] |',
        ),
        # espace avant le guillemet : la virgule du nom ne décale pas la colonne
        ('N°, Nom, NAS\n1, "Tremblay, Jean", 046454286', 'N°, Nom, NAS\n1, "Tremblay, Jean", [NAS]'),
        # libellé en fin de ligne, numéro seul sur la ligne suivante
        ("Nom\tPrénom\tNAS\r\n046 454 286\r\n", "Nom\tPrénom\tNAS\r\n[NAS]\r\n"),
        ("Tremblay, son NAS :\n046 454 286, reçu", "Tremblay, son NAS :\n[NAS], reçu"),
        ("Tremblay\tNAS\n\t\t046 454 286", "Tremblay\tNAS\n\t\t[NAS]"),
        ("Nom, prénom, NAS :\n046 454 286, reçu", "Nom, prénom, NAS :\n[NAS], reçu"),
        ("Tremblay\tNAS\n\n046 454 286\tLaval", "Tremblay\tNAS\n\n[NAS]\tLaval"),
        # une seule colonne, avec des cases vides ou sans numéro
        ("NAS\r\n046454286\r\n\r\nà venir\r\n130692544", "NAS\r\n[NAS]\r\n\r\nà venir\r\n[NAS]"),
        # la colonne s'arrête avec le tableau
        ("Nom;NAS\nRoy;046454286\n\nNom;N°\nDupont;732829320", "Nom;NAS\nRoy;[NAS]\n\nNom;N°\nDupont;732829320"),
        ("Nom;NAS\nRoy;046454286\nNom;SIREN\nDupont;732829320", "Nom;NAS\nRoy;[NAS]\nNom;SIREN\nDupont;732829320"),
    ],
)
def test_masking_canadian_sin_in_a_table_column(text, expected):
    assert mask(text) == expected


@pytest.mark.parametrize(
    "text",
    [
        "SIREN 732 829 320",
        "732 829 320 / 732829320",  # un SIREN sans libellé ne se distingue pas d'un NAS : laissé
        "NAS 046 454 287",  # clé fausse
        "046-454-287",
        "Cousin 732 829 320",
        "sinon 732 829 320",
        "NAS Synology 732 829 320",  # serveur de fichiers
        "NAS Synology ; 732829320",
        "NAS (192.168.110.20)",  # adresse IP
        "SIREN\tClient\tNAS\n732829320\tDupont\tDS920",
        "| SIREN | NAS |\n|---|---|\n| 732829320 | DS920 |",
        "Le NAS, puis le SIREN\n732829320",
        "NAS;250;180;122",
        "NAS / tél. 514 555 0100",
        "NAS : 514-555-0100",
        "514-555-0100, 1-514-555-0100",
        "Réf. 12-046-454-286",
        "046-454-286-01",
        "2025-046-454-287.pdf",
        "FA-2025-0412-046",
        "SIREN, Client, NAS\n732829320, Dupont, DS920",
        '"SIREN","NAS"\n"732829320","DS920"',
        # dossiers d'un serveur de fichiers nommé NAS
        "\\\\NAS\\732829320\\bilan.pdf",
        "\\\\srv-nas\\732829320",
        "http://nas/732829320",
        "Clients > NAS > 732829320",
        # n° de TVA et références écrits avec des tirets
        "N° TVA : FR44-732-829-320",
        "Facture F2025-123-456-782",
        "PO4501-123-456-782",
        # NAS est ici un article, pas un en-tête
        "Désignation\tQté\nNAS\t1\nÉcran\t2\n\nSIREN\tClient\n732 829 320\tDupont",
        "Désignation\nQté\nPrix\nNAS\n1\n450,00 €\nTotal TTC\n540,00 €\n732 829 320 00074\nRCS Paris",
    ],
)
def test_masking_canadian_sin_keeps_other_numbers(text):
    assert mask(text) == text


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("T1%20046-454-286.pdf", "T1 [NAS].pdf"),
        ("NAS%20046454286.pdf", "NAS [NAS].pdf"),
        ("NAS%3A%20046%20454%20286.pdf?NAS=046454286", "NAS: [NAS].pdf"),
        ("RIB%20FR76%203000%206000%200112%203456%207890%20189.pdf", "RIB [IBAN].pdf"),
        ("Compte%20rendu%3F.pdf", "Compte%20rendu%3F.pdf"),  # rien à masquer : adresse laissée telle quelle
    ],
)
def test_masking_reads_through_an_encoded_address(tmp_path, path, expected):
    db = running_db(tmp_path, "complete")
    ev = {"type": "focus", "start": T0, "end": T0 + 5, "app": "msedge.exe", "title": "PDF"}
    db.record([{**ev, "url": "https://exemple.sharepoint.com/Documents/" + path}], "complete")
    assert db.query("SELECT url FROM focus")[0]["url"] == "https://exemple.sharepoint.com/Documents/" + expected


def test_masking_a_long_text_keeps_nothing_of_the_numbers():
    text = ("Dupont\t06 12 34 56 78\t%s\t%s\n" % (CARD, NIR)) * 200
    out = mask(text)
    assert "4970" not in out and "7893" not in out and "1850578" not in out
    assert out.count("[CARTE]") == 200 and out.count("[N° SÉCU]") == 200


# -- db.record : garde-fou ---------------------------------------------------------------------------
def _ev(t, app="excel.exe", title="Suivi.xlsx - Excel"):
    return [
        {"type": "focus", "start": t, "end": t + 60, "app": app, "title": title},
        {"type": "copy", "ts": t + 10, "app": app, "text": "x"},
        {"type": "typing", "start": t + 20, "end": t + 30, "app": app, "keys": 5},
    ]


def test_record_writes_nothing_outside_the_audit(tmp_path):
    db = Database(tmp_path / "w.sqlite")
    assert db.record(_ev(T0), "detailed")["dropped"] == 3  # écran de démarrage : rien
    db.set_settings(**RUNNING, level="detailed")
    before = datetime(2026, 5, 29, 9).timestamp()
    counts = db.record(_ev(before) + _ev(T0), "detailed")
    assert counts["dropped"] == 3 and counts["focus"] == 1
    after_end = datetime(2026, 6, 13, 0, 30).timestamp()  # 10 jours ouvrés : fin le 12 juin à minuit
    assert db.record(_ev(after_end), "detailed")["dropped"] == 3
    db.set_settings(status="stopped", stopped_on="2026-06-02", stopped_at=datetime(2026, 6, 2, 11).timestamp())
    late = db.record(_ev(datetime(2026, 6, 2, 10).timestamp()) + _ev(datetime(2026, 6, 2, 12).timestamp()))
    assert late["dropped"] == 3 and late["focus"] == 1  # l'envoi tardif d'avant l'arrêt est gardé
    db.erase_all()  # « Tout effacer » : un envoi en retard de l'agent n'écrit plus rien
    assert db.record(_ev(T0), "detailed")["dropped"] == 3
    assert not db.query("SELECT * FROM focus")


def test_record_applies_exclusions_and_the_stored_level(tmp_path):
    db = running_db(tmp_path, "essential", excluded=[{"key": "whatsapp.exe"}, {"key": "banque"}])
    events = [
        *_ev(T0, "whatsapp.exe", "WhatsApp"),
        *_ev(T0 + 100, "chrome.exe", "Ma Banque - Google Chrome"),  # copie et frappe dans le site exclu aussi
        {"type": "net", "start": T0, "end": T0 + 9, "app": "chrome.exe", "host": "www.mabanque.fr", "port": 443},
        *_ev(T0 + 200, "excel.exe", "Suivi.xlsx - Excel"),
    ]
    counts = db.record(events, "complete")
    assert counts["dropped"] == 7
    rows = db.query("SELECT app, title FROM focus")
    assert [(r["app"], r["title"]) for r in rows] == [("excel.exe", "")]  # Essentiel : pas de titre
    assert [r["app"] for r in db.query("SELECT app FROM copies")] == ["excel.exe"]


def test_exclusion_words_are_whole_words():
    au = Audit.load({"excluded": [{"key": "edge"}, {"key": "Banque en ligne"}]})
    assert au.is_excluded("x.exe", "Nouvel onglet - Microsoft\u200b Edge")
    assert not au.is_excluded("x.exe", "Knowledge base - Confluence")
    assert au.is_excluded("x.exe", "BANQUE   EN LIGNE - Chrome")
    assert not au.is_excluded("x.exe", "Banque enligne")


def test_defaults_are_never_shared():
    au = Audit.load({})
    au.settings["excluded"].append({"key": "x.exe"})
    assert DEFAULTS["excluded"] == [] and Audit.load({}).settings["excluded"] == []


@pytest.mark.parametrize(
    ("start", "last"),
    [
        (date(2027, 3, 31), date(2027, 4, 30)),
        (date(2026, 8, 31), date(2026, 9, 30)),
        (date(2028, 1, 31), date(2028, 2, 29)),
        (date(2027, 1, 29), date(2027, 2, 26)),  # 28 février 2027 : un dimanche
        (date(2026, 6, 2), date(2026, 7, 1)),
    ],
)
def test_one_month_audit_keeps_its_last_day(start, last):
    assert audit_days(start, "1m")[-1] == last


def test_audit_days_are_computed_once():
    au = Audit.load({**RUNNING, "duration": "6m"}, datetime(2026, 6, 4, 10))
    assert au.days is not au.days and au.days == au.days  # une copie à chaque fois, calculée une fois
    assert au._days is au._days


# -- exclusions par le tableau de bord ---------------------------------------------------------------
def test_excluding_a_browser_by_its_name_excludes_the_program(tmp_path):
    db = running_db(tmp_path)
    db.record(
        [
            *_ev(T0, "chrome.exe", "Portail - Google Chrome"),
            {"type": "net", "start": T0, "end": T0 + 9, "app": "chrome.exe", "host": "portail.example", "port": 443},
            *_ev(T0 + 100, "msedge.exe", "Accueil - Microsoft\u200b Edge"),
            *_ev(T0 + 200, "excel.exe", "Knowledge.xlsx - Excel"),
        ]
    )
    db.set_icon("chrome.exe", b"png")
    c = login(create_app(db, KEY, now=datetime(2026, 6, 1, 15)))
    assert c.post("/api/exclude", headers=POST, json={"key": "Chrome"}).json()["key"] == "chrome.exe"
    assert c.post("/api/exclude", headers=POST, json={"key": "Microsoft Edge"}).json()["key"] == "msedge.exe"
    assert {r["app"] for r in db.query("SELECT app FROM focus")} == {"excel.exe"}
    assert not db.query("SELECT * FROM net") and db.icon("chrome.exe") is None
    keys = [e["key"] for e in db.settings()["excluded"]]
    assert keys == ["chrome.exe", "msedge.exe"]
    assert db.record(_ev(T0 + 500, "chrome.exe", "Autre - Google Chrome"))["dropped"] == 3


def test_a_name_never_seen_cannot_be_excluded(tmp_path):
    db = running_db(tmp_path)
    db.record(_ev(T0, "excel.exe", "Suivi.xlsx - Excel"))
    c = login(create_app(db, KEY, now=datetime(2026, 6, 1, 15)))
    r = c.post("/api/exclude", headers=POST, json={"key": "prout"})
    assert r.status_code == 400 and "déjà vu" in r.json()["detail"]
    assert c.post("/api/exclude", headers=POST, json={"key": "inconnu.exe"}).status_code == 400
    assert not db.settings().get("excluded")
    page = c.get("/parametres").text
    assert 'value="Excel"' in page and "prout" not in page  # seulement ce qui a été vu, avec une case à cocher
    assert c.post("/api/exclude", headers=POST, json={"key": "Excel"}).json()["key"] == "excel.exe"
    assert 'value="Excel"' not in c.get("/parametres").text  # déjà exclu : plus proposé


def test_excluding_a_site_at_detailed_erases_its_moments(tmp_path):
    db = running_db(tmp_path, "detailed")
    t = T0
    db.record(
        [  # au niveau Détaillé, pas d'adresse : le site se voit par ses connexions
            {"type": "focus", "start": t, "end": t + 100, "app": "chrome.exe", "title": "Mon espace - Google Chrome"},
            {"type": "net", "start": t, "end": t + 100, "app": "chrome.exe", "host": "www.mabanque.fr", "port": 443},
            {"type": "copy", "ts": t + 10, "app": "chrome.exe"},
            {"type": "paste", "ts": t + 20, "app": "chrome.exe"},
            {"type": "typing", "start": t + 30, "end": t + 40, "app": "chrome.exe", "keys": 8},
            {"type": "click", "ts": t + 50, "app": "chrome.exe", "control": "Bouton", "name": "Virer"},
            {"type": "copy", "ts": t + 60, "app": "excel.exe"},  # un autre logiciel au même moment : gardé
            {"type": "focus", "start": t + 300, "end": t + 400, "app": "chrome.exe", "title": "Portail - Chrome"},
            {"type": "copy", "ts": t + 350, "app": "chrome.exe"},
            {"type": "click", "ts": t + 360, "app": "chrome.exe", "control": "Bouton", "name": "OK"},
        ]
    )
    c = login(create_app(db, KEY, now=datetime(2026, 6, 1, 15)))
    assert c.post("/api/exclude", headers=POST, json={"key": "banque"}).json()["key"] == "banque"
    assert [r["title"] for r in db.query("SELECT title FROM focus")] == ["Portail - Chrome"]
    assert [(r["app"], r["ts"]) for r in db.query("SELECT app, ts FROM copies ORDER BY ts")] == [
        ("excel.exe", t + 60),
        ("chrome.exe", t + 350),
    ]
    assert not db.query("SELECT * FROM pastes") and not db.query("SELECT * FROM typing")
    assert [r["name"] for r in db.query("SELECT name FROM clicks")] == ["OK"]
    assert not db.query("SELECT * FROM net")


# -- journal WAL -------------------------------------------------------------------------------------
def test_erase_empties_the_wal_even_with_a_reader_open(tmp_path, monkeypatch):
    monkeypatch.setattr(dbmod, "CHECKPOINT_TIMEOUT_MS", 50)
    db = running_db(tmp_path, "complete")
    db.record([{"type": "copy", "ts": T0, "app": "a.exe", "text": "SECRET-MOT-UNIQUE"}])
    reading, release = threading.Event(), threading.Event()

    def reader():
        c = sqlite3.connect(str(tmp_path / "w.sqlite"))
        c.execute("BEGIN")
        c.execute("SELECT count(*) FROM copies").fetchone()
        reading.set()
        release.wait(5)
        c.rollback()
        c.close()

    th = threading.Thread(target=reader)
    th.start()
    reading.wait(5)
    db.erase_all()  # le lecteur bloque le vidage : il continue en arrière-plan
    release.set()
    th.join()
    wal = tmp_path / "w.sqlite-wal"
    deadline = time.monotonic() + 5
    while wal.exists() and wal.stat().st_size and time.monotonic() < deadline:
        time.sleep(0.05)
    assert not wal.exists() or wal.stat().st_size == 0
    for f in tmp_path.iterdir():
        assert b"SECRET-MOT-UNIQUE" not in f.read_bytes(), f.name


def test_catalog_updates_reach_an_existing_install(tmp_path):
    db = Database(tmp_path / "w.sqlite")
    with db.conn() as c:
        c.execute("UPDATE labels SET label='Vieux nom' WHERE kind='app' AND key='excel.exe'")
        c.execute("DELETE FROM labels WHERE kind='app' AND key='winword.exe'")
        c.execute("UPDATE labels SET label='Mon outil', source='manual' WHERE kind='app' AND key='outlook.exe'")
    labels = Database(tmp_path / "w.sqlite").labels()["app"]
    assert labels["excel.exe"][0] == "Excel" and "winword.exe" in labels
    assert labels["outlook.exe"][:1] == ("Mon outil",)


# -- accès au tableau de bord ------------------------------------------------------------------------
def test_each_login_gets_its_own_session_that_expires(tmp_path):
    db = running_db(tmp_path)
    app = create_app(db, KEY, now=datetime(2026, 6, 1, 15))
    a, b = login(app), login(app)
    assert a.cookies.get("wp_8765") and a.cookies.get("wp_8765") != b.cookies.get("wp_8765")
    assert a.get("/parametres").status_code == 200
    app.state.sessions[a.cookies.get("wp_8765")] = time.monotonic() - 1  # 12 h sans visite
    assert a.get("/parametres").status_code == 401
    assert b.get("/parametres").status_code == 200
    other = TestClient(create_app(db, KEY, port=8766, now=datetime(2026, 6, 1, 15)), base_url="http://127.0.0.1:8766")
    other.cookies.set("wp_8766", b.cookies.get("wp_8765"))  # une session d'un autre port ne vaut rien ici
    assert other.get("/parametres").status_code == 401


@pytest.mark.parametrize("host", ["localhost:8765", "workprint.localhost:8765", "[::1]:8765", "127.0.0.1:8766"])
def test_only_127_0_0_1_on_its_port_is_accepted(demo_db, host):
    c = TestClient(create_app(demo_db, KEY, now=NOW), base_url="http://127.0.0.1:8765")
    assert c.get(f"/ouvrir?k={KEY}", headers={"host": host}, follow_redirects=False).status_code == 400


def test_security_headers_on_every_response(client, demo_db):
    anon = TestClient(create_app(demo_db, KEY, now=NOW), base_url="http://127.0.0.1:8765")
    responses = [
        anon.get("/"),  # 401
        anon.get("/", headers={"host": "evil.example"}),  # 400
        client.post("/api/settings", headers={**POST, "origin": "http://evil.example"}, json={}),  # 403
        client.post("/api/settings", headers={**POST, "content-type": "text/plain"}, content="x"),  # 415
        client.get("/"),
        client.get("/static/css/app.css"),
    ]
    assert [r.status_code for r in responses] == [401, 400, 403, 415, 200, 200]
    for r in responses:
        assert "script-src 'self'" in r.headers["content-security-policy"]
        assert r.headers["x-content-type-options"] == "nosniff"
        assert r.headers["x-frame-options"] == "SAMEORIGIN"
        assert r.headers["referrer-policy"] == "no-referrer"
        assert r.headers["cross-origin-resource-policy"] == "same-origin"
        assert r.headers["cross-origin-opener-policy"] == "same-origin"
    assert all(r.headers["cache-control"] == "no-store" for r in responses[:5])


@pytest.mark.parametrize(
    ("headers", "status"),
    [
        ({"sec-fetch-site": "cross-site"}, 403),
        ({"sec-fetch-site": "same-site"}, 403),
        ({"origin": "https://127.0.0.1:8765"}, 403),
        ({"origin": "null"}, 403),
        ({"origin": None}, 403),  # ni Origin ni Sec-Fetch-Site
        ({"origin": None, "sec-fetch-site": "same-origin"}, 200),
        ({"content-type": "application/json; charset=utf-8"}, 200),
        ({"content-type": "application/jsonx"}, 415),
        ({"content-type": "text/plain; application/json"}, 415),
        ({"sec-fetch-site": "same-origin"}, 200),
    ],
)
def test_posts_are_same_origin_json_only(client, headers, status):
    h = {k: v for k, v in {**POST, **headers}.items() if v is not None}
    assert client.post("/api/settings", headers=h, content=b'{"show_euros": true}').status_code == status


def test_browser_icon_is_shown_for_the_browser_but_not_for_its_sites(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 2, 10), status="running", start="2026-06-01", duration="10d")
    t = datetime(2026, 6, 2, 9).timestamp()
    db.record(
        [
            {"type": "focus", "start": t, "end": t + 60, "app": "chrome.exe", "title": "Nouvel onglet - Google Chrome"},
            {
                "type": "focus",
                "start": t + 60,
                "end": t + 120,
                "app": "chrome.exe",
                "title": "Boîte de réception - Gmail - Google Chrome",
            },
        ],
        "detailed",
    )
    db.set_icon("chrome.exe", b"\x89PNG fake")
    assert c.get("/icone/Chrome").headers["content-type"] == "image/png"
    assert c.get("/icone/Gmail").headers["content-type"].startswith("image/svg")
    assert c.get("/icone/Gmail").headers["cache-control"] == "no-store"  # la lettre n'est pas gardée
    assert c.get("/icone/Chrome").headers["cache-control"] == "max-age=3600"


def test_pause_until_resumed_has_no_end(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 5, 15), status="running", start="2026-06-01", duration="10d")
    assert c.post("/api/pause", headers=POST, json={"minutes": -1}).status_code == 200
    a = Audit.load(db.settings(), datetime(2026, 6, 12, 15))
    assert a.paused() and not a.collecting()  # toujours en pause une semaine plus tard
    assert "jusqu’à ce que tu reprennes" in c.get("/").text
    assert c.post("/api/resume", headers=POST, json={}).status_code == 200
    assert not Audit.load(db.settings(), datetime(2026, 6, 5, 15, 1)).paused()


def test_hourly_cost_zero_is_kept_and_too_high_is_refused(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 1, 10), **RUNNING)
    assert c.post("/api/settings", headers=POST, json={"hourly_cost": 0}).status_code == 200
    assert db.settings()["hourly_cost"] == 0
    r = c.post("/api/settings", headers=POST, json={"hourly_cost": 501})
    assert r.status_code == 400 and "500" in r.json()["detail"] and db.settings()["hourly_cost"] == 0
    assert c.post("/api/settings", headers=POST, json={"hourly_cost": -1}).status_code == 400


def test_start_accepts_a_zero_cost(tmp_path):
    db, c = _api(tmp_path, datetime(2026, 6, 1, 10))
    assert c.post("/api/start", headers=POST, json={"level": "detailed", "hourly_cost": 0}).status_code == 200
    assert db.settings()["hourly_cost"] == 0 and "consent_at" not in db.settings()


@pytest.mark.parametrize("path", ["/rapport/resume", "/rapport/complet", "/export.csv", "/export.json"])
def test_reports_and_exports_wait_for_the_start(tmp_path, path):
    _, c = _api(tmp_path, datetime(2026, 6, 1, 10))
    r = c.get(path, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/demarrage"


def test_agent_is_told_what_changed(tmp_path):
    kinds, calls = [], []
    db = running_db(tmp_path)
    c = login(create_app(db, KEY, now=datetime(2026, 6, 1, 10), on_change=kinds.append))
    c.post("/api/level", headers=POST, json={"level": "essential", "erase": True})
    db.record(_ev(T0, "whatsapp.exe", "WhatsApp"))
    c.post("/api/exclude", headers=POST, json={"key": "whatsapp.exe"})
    c.post("/api/settings", headers=POST, json={"show_euros": False})
    c.post("/api/erase", headers=POST, json={})
    assert kinds == ["level", "exclude", "settings", "erase"]
    assert db.record(_ev(T0))["dropped"] == 3  # après « Tout effacer », plus rien n'est écrit
    (tmp_path / "b").mkdir()
    old = login(create_app(running_db(tmp_path / "b"), KEY, on_change=lambda: calls.append(1)))
    assert old.post("/api/resume", headers=POST, json={}).status_code == 200 and calls == [1]


def test_cli_messages(tmp_path, monkeypatch, capsys):
    from workprint_server.__main__ import main

    monkeypatch.setenv("WORKPRINT_DATA", str(tmp_path))
    assert main(["demo"]) == 0
    out = capsys.readouterr().out
    assert "Démo chargée : un audit fictif de 10 jours" in out and "{" not in out
    (tmp_path / "port.txt").write_text("8771", encoding="utf-8")
    assert main(["url"]) == 0
    out = capsys.readouterr().out
    assert "http://127.0.0.1:8771" in out and "?k=" not in out and "localhost" not in out


def test_browser_tabs_are_named_by_the_tool_not_the_browser():
    from workprint_server.labeling import Labeler, site_in_title

    lab = Labeler({})
    chrome = ("chrome.exe", "Google Chrome")
    assert lab.activity(*chrome, "Boîte de réception - moi@exemple.fr - Gmail - Google Chrome")[0] == "Gmail"
    assert lab.activity(*chrome, "Récap - moi", "https://mail.google.com/mail/u/0/")[0] == "Gmail"
    assert lab.activity(*chrome, "Budget", "https://docs.google.com/spreadsheets/d/x")[0] == "Google Sheets"
    assert lab.activity(*chrome, "Images | Dribbble - Google Chrome", "https://dribbble.com/shots")[0] == "Dribbble"
    assert lab.activity(*chrome, "Divalto, éditeur ERP - Google Chrome", "https://www.divalto.com/")[0] == "Divalto"
    assert lab.activity(*chrome, "Facture - Mon Espace - Google Chrome")[0] == "Mon Espace"  # niveau Détaillé
    assert lab.activity(*chrome, "Divalto, éditeur ERP - Google Chrome")[0] == "Google Chrome"  # rien à nommer
    assert lab.activity(*chrome, "Shots", "https://dribbble.com/shots")[0] == "Dribbble"  # même nom, titre ou pas
    assert site_in_title("Récap - moi@exemple.fr - Google Chrome") == ""  # jamais une adresse e-mail
    assert site_in_title("Commande 123456 - Google Chrome") == ""
    assert lab.activity("excel.exe", "Excel", "Suivi - Mon Espace")[0] != "Mon Espace"  # hors navigateur : le logiciel


def test_freelance_tools_are_named_at_the_detailed_level():
    """Sans l'adresse des pages (niveau Détaillé), le titre suffit pour les outils d'une freelance tech."""
    from workprint_server.labeling import Labeler, load_catalog

    lab = Labeler({"app": {k: (v[0], v[1], "catalog") for k, v in load_catalog()["apps"].items()}})
    chrome = ("chrome.exe", "Google Chrome")
    assert lab.activity(*chrome, "Accueil / X - Google Chrome") == ("X", "Communication")
    assert lab.activity(*chrome, "(3) Hugo sur X : « Nouveau projet » / X - Google Chrome")[0] == "X"
    assert lab.activity(*chrome, "Box / Xbox - Google Chrome")[0] != "X"  # la fin doit être exactement « / X »
    assert lab.activity(*chrome, "ChatGPT - Google Chrome") == ("ChatGPT", "IA / Assistants")
    assert lab.activity(*chrome, "Paiements – Stripe - Google Chrome")[0] == "Stripe"
    assert lab.activity("claude.exe", "Claude", "Claude") == ("Claude", "IA / Assistants")
    assert lab.activity("cursor.exe", "Cursor", "app.tsx - Cursor")[0] == "Cursor"
    assert lab.activity("linear.exe", "Linear", "NOVA-42")[0] == "Linear"


def test_known_web_tools_get_their_colour_without_download():
    from workprint_server.ui import letter_tile

    assert 'fill="#EA4335"' in letter_tile("Gmail") and ">G<" in letter_tile("Gmail")
    assert 'fill="#E3E5EA"' in letter_tile("Mon Espace")  # inconnu : gris
    assert ">?<" in letter_tile("Non identifié")


def test_curve_never_dips_below_its_points():
    import re

    from workprint_server.ui import smooth

    d = smooth([(0, 100), (10, 100), (20, 100), (30, 40), (40, 10)])  # plat à zéro (y=100), puis montée
    ys = [float(y) for y in re.findall(r"[\d.]+,([\d.]+)", d)]
    assert max(ys) <= 100 and min(ys) >= 10


# -- icônes des sites, lues dans le cache du navigateur ----------------------------------------------


def _chromium_cache(path, pages):
    import sqlite3

    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE icon_mapping (id INTEGER PRIMARY KEY, page_url TEXT, icon_id INTEGER);"
        "CREATE TABLE favicon_bitmaps (id INTEGER PRIMARY KEY, icon_id INTEGER, image_data BLOB, width INTEGER);"
    )
    for i, (url, width, data) in enumerate(pages, 1):
        con.execute("INSERT INTO icon_mapping (page_url, icon_id) VALUES (?, ?)", (url, i))
        con.execute("INSERT INTO favicon_bitmaps (icon_id, image_data, width) VALUES (?, ?, ?)", (i, data, width))
    con.commit()
    con.close()


def _firefox_cache(path, url, data):
    import sqlite3

    con = sqlite3.connect(path)
    con.executescript(
        "CREATE TABLE moz_pages_w_icons (id INTEGER PRIMARY KEY, page_url TEXT);"
        "CREATE TABLE moz_icons (id INTEGER PRIMARY KEY, width INTEGER, data BLOB);"
        "CREATE TABLE moz_icons_to_pages (page_id INTEGER, icon_id INTEGER);"
    )
    con.execute("INSERT INTO moz_pages_w_icons VALUES (1, ?)", (url,))
    con.execute("INSERT INTO moz_icons VALUES (1, 32, ?)", (data,))
    con.execute("INSERT INTO moz_icons_to_pages VALUES (1, 1)")
    con.commit()
    con.close()


def test_site_icons_are_read_from_the_browser_cache(tmp_path):
    from workprint_server import favicons

    png16, png32 = favicons.PNG + b"16", favicons.PNG + b"32"
    _chromium_cache(
        tmp_path / "Favicons",
        [
            ("https://mail.google.com/mail/u/0/", 16, png16),
            ("https://mail.google.com/mail/u/1/", 32, png32),
            ("https://www.dribbble.com/shots", 32, b"<svg/>"),  # pas un PNG : ignoré
        ],
    )
    _firefox_cache(tmp_path / "favicons.sqlite", "https://dribbble.com/", favicons.PNG + b"ff")
    where = [("chromium", tmp_path / "Favicons"), ("firefox", tmp_path / "favicons.sqlite")]
    assert favicons.find(["mail.google.com"], where) == png32  # la taille la plus proche de 32 px
    assert favicons.find(["dribbble.com"], where) == favicons.PNG + b"ff"
    assert favicons.find(["google.com"], where) is None  # pas de correspondance approximative
    assert favicons.find(["x.fr"], [("chromium", tmp_path / "absent")]) is None


def test_site_icon_only_for_sites_already_seen_and_allowed(tmp_path):
    asked = []

    def fake(hosts):
        asked.append(sorted(hosts))
        return b"\x89PNG site"

    db = running_db(tmp_path)
    db.record(
        [
            {
                "type": "focus",
                "start": T0,
                "end": T0 + 60,
                "app": "chrome.exe",
                "title": "Boîte - Gmail - Google Chrome",
            },
            {"type": "focus", "start": T0 + 60, "end": T0 + 90, "app": "chrome.exe", "title": "Shots | Dribbble"},
            {
                "type": "net",
                "start": T0 + 60,
                "end": T0 + 90,
                "app": "chrome.exe",
                "host": "cdn.dribbble.com",
                "port": 443,
            },
        ]
    )
    c = login(create_app(db, KEY, now=datetime(2026, 6, 1, 15), site_icons=fake))
    assert c.get("/icone/Gmail").headers["content-type"] == "image/png"
    assert c.get("/icone/Dribbble").headers["content-type"] == "image/png"
    assert c.get("/icone/Prout").headers["content-type"].startswith("image/svg")  # jamais vu : rien n'est cherché
    assert ["mail.google.com"] in asked and ["dribbble.com"] in asked and len(asked) == 2
    c.post("/api/exclude", headers=POST, json={"key": "Dribbble", "erase": True})
    assert c.get("/icone/Dribbble").headers["content-type"].startswith("image/svg")  # exclu : plus d'icône
    c.post("/api/level", headers=POST, json={"level": "essential", "erase": True})
    assert c.get("/icone/Gmail").headers["content-type"].startswith("image/svg")  # Essentiel : pas de sites

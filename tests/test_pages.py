"""Les pages s'affichent dans tous les états de l'audit, et leurs textes restent justes."""

import csv
import io
import re
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parent.parent
sys.path[:0] = [str(ROOT / "server")]

from workprint_server import analytics, ui  # noqa: E402
from workprint_server.app import create_app  # noqa: E402
from workprint_server.config import Audit, audit_days  # noqa: E402
from workprint_server.db import Database  # noqa: E402
from workprint_server.demo import DEFAULT, PROFILS, seed  # noqa: E402
from workprint_server.pages import Ctx  # noqa: E402
from workprint_server.pages_audit import to_csv, tools  # noqa: E402

KEY = "cle-de-test-pages-0123456789abcdef"
NB = "\u202f"  # espace fine insécable des heures, pourcentages et ponctuations
STATIC = ROOT / "server" / "workprint_server" / "static"
PAGES = ["/", "/jours", "/ensemble", "/donnees", "/parametres", "/rapport/resume", "/rapport/complet"]
EXPORTS = ["/export.csv", "/export.json"]


def _ts(d: date, h: int, m: int = 0, s: int = 0) -> float:
    return datetime.combine(d, datetime.min.time()).replace(hour=h, minute=m, second=s).timestamp()


def _day_events(d: date, n: int = 4, hour: int = 9, title: bool = True) -> list[dict]:
    """Un trajet Outlook → Excel répété `n` fois, avec une frappe et un clic."""
    ev: list[dict] = []
    t = _ts(d, hour)
    for _ in range(n):
        ev += [
            {"type": "focus", "start": t, "end": t + 20, "app": "outlook.exe", "app_name": "Outlook",
             "title": "Boîte de réception - Outlook" if title else ""},
            {"type": "copy", "ts": t + 10, "app": "outlook.exe", "text": ""},
            {"type": "focus", "start": t + 20, "end": t + 60, "app": "excel.exe", "app_name": "Excel",
             "title": "=cmd|' /C calc'!A0 - Excel" if title else ""},
            {"type": "paste", "ts": t + 25, "app": "excel.exe"},
            {"type": "typing", "start": t + 30, "end": t + 40, "app": "excel.exe", "keys": 8, "deletes": 1},
            {"type": "click", "ts": t + 45, "app": "excel.exe", "control": "Bouton", "name": "Valider"},
            {"type": "net", "start": t, "end": t + 50, "app": "excel.exe", "host": "portail.example", "port": 443},
        ]  # fmt: skip
        t += 300
    return ev


def _db(tmp_path, **settings) -> Database:
    db = Database(tmp_path / "w.sqlite")
    if settings:
        db.set_settings(**settings)
    return db


def _client(db: Database, now: datetime) -> TestClient:
    """Client authentifié comme l'icône le fait : /ouvrir avec la clé, puis le cookie de session."""
    c = TestClient(create_app(db, KEY, now=now), base_url="http://127.0.0.1:8765")
    r = c.get("/ouvrir?k=" + KEY, follow_redirects=False)
    assert r.status_code in (302, 303, 307), r.status_code
    return c


def _render_all(c: TestClient, allow_redirect: bool = False) -> dict[str, str]:
    out = {}
    for path in PAGES + EXPORTS:
        r = c.get(path, follow_redirects=False)
        ok = (200, 303) if allow_redirect else (200,)
        assert r.status_code in ok, (path, r.status_code, r.text[:500])
        out[path] = r.text
    return out


def _text(html: str) -> str:
    """Le texte visible d'une page : sans balises, styles ni scripts."""
    html = re.sub(r"<(style|script)\b.*?</\1>", "", html, flags=re.S)
    return re.sub(r"<[^>]+>", " ", html)


def analytics_weeks(days: list[date]) -> list[tuple]:
    return sorted({d.isocalendar()[:2] for d in days})


def _running(start: date, duration: str = "10d", level: str = "detailed", **extra) -> dict:
    return {"status": "running", "level": level, "duration": duration, "start": start.isoformat(), **extra}


# -- états de l'audit -------------------------------------------------------------------------------


def test_empty_database_in_setup(tmp_path):
    c = _client(_db(tmp_path), datetime(2026, 12, 18, 10))
    r = c.get("/", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == "/demarrage"
    page = c.get("/demarrage")
    assert page.status_code == 200
    assert "Jour 1 · aujourd’hui" in page.text
    _render_all(c, allow_redirect=True)


@pytest.mark.parametrize(
    ("now", "label"),
    [
        (datetime(2026, 12, 19, 10), "Jour 1 · aujourd’hui"),  # samedi : l'audit commence au clic
        (datetime(2026, 12, 18, 19), "Jour 1 · aujourd’hui"),  # vendredi soir
        (datetime(2026, 12, 21, 10), "Jour 1 · aujourd’hui"),
    ],
)
def test_start_page_shows_the_real_first_day(tmp_path, now, label):
    c = _client(_db(tmp_path), now)
    assert label in c.get("/demarrage").text


def test_audit_starts_at_the_click_even_on_a_weekend(tmp_path):
    db = _db(tmp_path)
    c = _client(db, datetime(2026, 12, 20, 17, 30))  # dimanche
    r = c.post(
        "/api/start",
        headers={"Origin": "http://127.0.0.1:8765", "Sec-Fetch-Site": "same-origin"},
        json={"level": "detailed", "duration": "5d"},
    )
    assert r.status_code == 200
    a = Audit.load(db.settings(), datetime(2026, 12, 20, 17, 31))
    assert a.start == date(2026, 12, 20) and a.collecting() and a.day_index == 1
    assert a.days[1] == date(2026, 12, 21)  # puis les jours ouvrés
    lo, _ = a.record_window()
    assert lo == datetime(2026, 12, 20, 17, 30).timestamp()  # rien d'avant le clic


def test_upcoming_audit(tmp_path):
    now = datetime(2026, 12, 17, 10)  # jeudi ; l'audit commence lundi
    db = _db(tmp_path, **_running(date(2026, 12, 21)))
    c = _client(db, now)
    pages = _render_all(c)
    s = pages["/parametres"]
    assert "Annuler l’audit" in s and "Arrêter l’audit" not in s
    assert 'data-act="pause"' not in s
    assert "lundi 21 décembre" in s


def test_first_day_without_data(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 21)))
    pages = _render_all(_client(db, datetime(2026, 12, 21, 7, 30)))
    days = pages["/jours"]
    assert "≈ 0 semaine" not in days and "≈ 0 h" not in days
    assert "0 min recopiées" not in days


def test_first_day_with_data_has_no_absurd_average(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 21)))
    db.record(_day_events(date(2026, 12, 21)), "detailed")
    pages = _render_all(_client(db, datetime(2026, 12, 21, 11, 5)))
    days = pages["/jours"]
    assert "≈ 0 semaine" not in days and "soit ≈ 0 h" not in days
    assert "1 jour mesuré<" in days or "1 jour mesuré " in days
    assert "1 jour mesurés" not in days
    assert "À 11" + NB + "h" + NB + "05" in pages["/"]
    # un seul trajet : le rapport complet ne dit pas « Les 1 trajet »
    full = pages["/rapport/complet"]
    assert "Le trajet repéré" in full and "Les 1 trajet" not in full
    for path in PAGES:
        text = _text(pages[path])
        assert not re.search(r"\b1 (jours|passages|lignes|trajets|corrections|semaines)\b", text), path


def test_essential_level(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 14), level="essential"))
    for d in (date(2026, 12, 14), date(2026, 12, 15), date(2026, 12, 16)):
        db.record(_day_events(d, title=False), "essential")
    pages = _render_all(_client(db, datetime(2026, 12, 16, 15)))
    rows = list(csv.reader(io.StringIO(pages["/export.csv"].lstrip("\ufeff")), delimiter=";"))
    actions = {r[4] for r in rows[1:]}
    assert "Clic" not in actions and "Site" not in actions
    assert "adresse" not in rows[0]


def test_paused_until_later_today_and_tomorrow(tmp_path):
    now = datetime(2026, 12, 16, 9, 0)
    db = _db(
        tmp_path,
        **_running(date(2026, 12, 14), paused_until=datetime(2026, 12, 16, 9, 5).timestamp()),
        day_start_hour=8,  # une journée de travail réglée sur 8 h – 18 h
        day_end_hour=18,
    )
    c = _client(db, now)
    pages = _render_all(c)
    assert "jusqu’à 9" + NB + "h" + NB + "05" in pages["/"]
    db.set_settings(paused_until=datetime(2026, 12, 17, 8).timestamp())
    assert "jusqu’à demain, 8" + NB + "h" in c.get("/").text
    db.set_settings(paused_until=datetime(2026, 12, 17, 0).timestamp())
    assert "jusqu’à demain, 8" + NB + "h" in c.get("/").text
    s = c.get("/parametres").text
    assert 'data-act="resume"' in s


def test_stopped_before_start(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 21), status="stopped", stopped_on="2026-12-17"))
    _render_all(_client(db, datetime(2026, 12, 17, 10)), allow_redirect=True)


def test_finished_audit(tmp_path):
    start = date(2026, 6, 1)
    db = _db(tmp_path, **_running(start, duration="5d"))
    for d in audit_days(start, "5d"):
        db.record(_day_events(d, n=3 + d.day % 3), "detailed")
    # activité après la fin : elle ne doit compter nulle part
    db.record(_day_events(date(2026, 6, 10), n=10), "detailed")
    c = _client(db, datetime(2026, 6, 12, 10))
    pages = _render_all(c)
    days = pages["/jours"]
    assert "Terminé" in days
    assert "5 jours mesurés" in days
    s = pages["/parametres"]
    assert "Audit terminé, <mark>5 jours mesurés</mark>" in s
    ctx = Ctx(db, datetime(2026, 6, 12, 10))
    assert all(f["t0"] < _ts(date(2026, 6, 6), 0) for f in ctx.data.focus)


def test_finished_single_day_wording(tmp_path):
    start = date(2026, 6, 1)
    db = _db(tmp_path, **_running(start, status="stopped", stopped_on="2026-06-01"))
    db.record(_day_events(start), "detailed")
    pages = _render_all(_client(db, datetime(2026, 6, 3, 10)))
    assert "1 jour mesuré" in pages["/parametres"] and "1 jours" not in pages["/parametres"]


@pytest.mark.parametrize(("duration", "now"), [("1m", datetime(2026, 6, 24, 10)), ("6m", datetime(2026, 9, 15, 11))])
def test_long_audits_with_sparse_data(tmp_path, duration, now):
    start = date(2026, 6, 2)
    db = _db(tmp_path, **_running(start, duration=duration))
    for d in audit_days(start, duration)[::4]:
        if d <= now.date():
            db.record(_day_events(d, n=3), "detailed")
    c = _client(db, now)
    pages = _render_all(c)
    if duration == "1m":
        assert "au 1<sup>er</sup> juillet 2026" in pages["/rapport/resume"]
    if duration == "6m":
        assert "Une barre par semaine" in pages["/ensemble"]
        # le rapport groupe aussi par semaine, et les 27 semaines tiennent dans la page (étiquettes espacées)
        report = pages["/rapport/resume"]
        assert 'class="zq-dd zq-many"' in report and ">S1<" in report
        assert report.count('class="zq-db"') == len(analytics_weeks(audit_days(start, duration)))
    # plus tard, après la fin
    end = audit_days(start, duration)[-1]
    _render_all(_client(db, datetime.combine(end + timedelta(10), datetime.min.time()).replace(hour=10)))


def test_demo_data_after_the_end(tmp_path):
    db = _db(tmp_path)
    seed(db)
    pages = _render_all(_client(db, datetime(2026, 6, 4, 15)))
    assert "Le jour le plus lourd" in pages["/jours"]
    db.set_settings(demo=False)
    pages = _render_all(_client(db, datetime(2026, 6, 30, 10)))
    assert "Terminé" in pages["/jours"]
    assert "€" in pages["/rapport/resume"]
    db.set_settings(show_euros=False)
    assert "€" not in _client(db, datetime(2026, 6, 30, 10)).get("/rapport/resume").text


# -- exports ---------------------------------------------------------------------------------------


def test_csv_uses_semicolons_and_neutralises_formulas(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 14)))
    db.record(_day_events(date(2026, 12, 14)), "detailed")
    c = _client(db, datetime(2026, 12, 14, 15))
    raw = c.get("/export.csv").content
    assert raw.startswith("\ufeff".encode())
    text = raw.decode("utf-8-sig")
    rows = list(csv.reader(io.StringIO(text), delimiter=";"))
    assert rows[0][:3] == ["date", "heure", "outil"]
    assert all(len(r) == len(rows[0]) for r in rows)
    for r in rows[1:]:
        for cell in r:
            assert not cell or cell[0] not in "=+-@\t\r"
    assert any(r[3].startswith("'=cmd") for r in rows[1:])
    actions = {r[rows[0].index("action")] for r in rows[1:]}
    assert {"Clic", "Site", "Copie", "Collage", "Saisie"} <= actions
    site = next(r for r in rows[1:] if r[4] == "Site")
    assert site[rows[0].index("adresse")] == "portail.example"
    js = c.get("/export.json").json()
    assert any(r["action"] == "Clic" and "Valider" in r["fenetre"] for r in js)
    data = c.get("/donnees").text
    assert "Clic" in data and "}\n  }" not in data


def test_to_csv_escapes_every_dangerous_prefix():
    rows = [{"a": "=1+1", "b": "+33", "c": "-2", "d": "@SUM", "e": "\tx", "f": "\rx", "g": "ok", "h": 5}]
    line = to_csv(rows).split("\n")[1]
    assert line == "'=1+1;'+33;'-2;'@SUM;'\tx;\"'\rx\";ok;5"
    # précédée d'espaces, de tabulations ou de retours à la ligne, une formule reste neutralisée
    rows = [{"a": "  =1+1", "b": "\n=2", "c": " \t-3", "d": "a=b", "e": " ok"}]
    out = next(csv.reader(io.StringIO(to_csv(rows)), delimiter=";"))
    out = list(csv.reader(io.StringIO(to_csv(rows)), delimiter=";"))[1]
    assert out == ["'  =1+1", "'\n=2", "' \t-3", "a=b", " ok"]


# -- textes ----------------------------------------------------------------------------------------


def test_french_helpers():
    assert ui.plural(1, "jour mesuré", "jours mesurés") == "1 jour mesuré"
    assert ui.day_month(date(2026, 7, 1)) == "1er juillet"
    assert ui.day_month(date(2026, 7, 2)) == "2 juillet"
    assert ui.clock(datetime(2026, 1, 1, 9, 5)) == "9" + NB + "h" + NB + "05"
    assert ui.clock(datetime(2026, 1, 1, 7, 0)) == "7" + NB + "h"
    assert ui.hm(2 * 3600 + 40 * 60) == "2" + NB + "h" + NB + "40" and ui.pct(19) == "19" + NB + "%"
    assert ui.day_short(date(2026, 6, 1)) == "Lun. 1er"
    assert "jours </h1>" not in ui.lead("1 h", "en 3 jours", ".")
    assert "jours.</h1>" in ui.lead("1 h", "en 3 jours", ".").replace('<span class="ldg">', "").replace("</span>", "")


@pytest.mark.parametrize(("n", "text"), [(0, "0 jour"), (1, "1 jour"), (2, "2 jours"), (1250, "1" + NB + "250 jours")])
def test_plurals(n, text):
    assert ui.plural(n, "jour") == text


def test_hover_icons_cannot_break_out_of_css():
    css = ui.hover_icons(['a"]{}\n</style><script>alert(1)</script>', "Excel"])
    body = css[len("<style>") : -len("</style>")]
    assert "<" not in body and "\n" not in body and '"]{}' not in body
    assert "Excel" in body


def test_typical_passage_has_one_typing_line(tmp_path):
    db = _db(tmp_path)
    seed(db)
    ctx = Ctx(db)
    kept, _ = ctx.trajets()
    for t in kept:
        steps = t.typical()
        typing = [(k, a) for k, a, _ in steps if k == "k"]
        assert len(typing) == len(set(typing)), (t.name, steps)


def test_day_note_and_moments_plurals():
    p = analytics.Passage(_ts(date(2026, 6, 1), 9), _ts(date(2026, 6, 1), 9, 1), [], ("Outlook", "Excel"))
    assert analytics.day_note([p]).startswith("1 passage ")
    p.typed_s, p.typed_by_app = 60, {"Excel": 60}
    assert analytics.moments([p], date(2026, 6, 1))[0]["text"] == "1 saisie tapée dans Excel"


def test_no_month_end_row_on_short_audits(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 14)))
    db.record(_day_events(date(2026, 12, 14)), "detailed")
    pages = _render_all(_client(db, datetime(2026, 12, 15, 15)))
    assert "fin de mois" not in pages["/ensemble"]
    assert "fin de mois" not in pages["/rapport/resume"]


def test_settings_duration_dialog_knows_elapsed_days(tmp_path):
    start = date(2026, 6, 1)
    db = _db(tmp_path, **_running(start, duration="10d"))
    s = _client(db, datetime(2026, 6, 9, 10)).get("/parametres").text
    assert 'data-elapsed="7"' in s


def test_days_with_activity_but_nothing_recopied(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 14)))
    t = _ts(date(2026, 12, 14), 9)
    db.record([{"type": "focus", "start": t, "end": t + 600, "app": "excel.exe", "app_name": "Excel"}], "detailed")
    pages = _render_all(_client(db, datetime(2026, 12, 16, 10)))
    days = pages["/jours"]
    assert "Moins d’une heure" in days and "Rien de recopié pour l’instant." in days
    assert "0 min recopiées" not in days


# -- cohérence des chiffres -----------------------------------------------------------------------


def _demo(tmp_path) -> Database:
    db = _db(tmp_path)
    seed(db)
    return db


def test_tools_per_app_never_exceed_the_total(tmp_path):
    ctx = Ctx(_demo(tmp_path))
    kept, _ = ctx.trajets()
    apps, pairs = tools(ctx.data, kept)
    total = sum(t.seconds for t in kept)
    assert apps and sum(s for _, s, _ in apps) <= total + 1
    assert len({a for a, _, _ in apps}) == len(apps)
    # un trajet d'un logiciel vers lui-même ne compte pas son temps deux fois
    t = kept[0]
    same = analytics.Trajet.__new__(analytics.Trajet)
    same.__dict__.update(t.__dict__)
    same.name = (t.name[0], t.name[0])
    apps2, _ = tools(ctx.data, [same])
    assert sum(s for _, s, _ in apps2) <= same.seconds + 1


def _hm_seconds(text: str) -> int:
    text = text.replace(NB, " ")
    m = re.fullmatch(r"(\d+) h (\d+)", text)
    if m:
        return int(m[1]) * 3600 + int(m[2]) * 60
    m = re.fullmatch(r"(\d+) min", text)
    assert m, text
    return int(m[1]) * 60


def test_today_covers_the_whole_day_by_default(tmp_path):
    d = date(2026, 12, 15)
    db = _db(tmp_path, **_running(date(2026, 12, 14)))
    db.record(_day_events(d, n=2, hour=6) + _day_events(d, n=2, hour=22), "detailed")
    page = _client(db, datetime(2026, 12, 15, 23, 50)).get("/").text
    assert 'class="nt e"' in page  # l'heure, près du bord droit, reste dans l'écran
    assert "Avant " not in page and "Après " not in page  # 6 h et 22 h sont dans la journée


def test_today_rows_add_up_to_the_header_with_early_and_late_work(tmp_path):
    d = date(2026, 12, 15)
    db = _db(tmp_path, **_running(date(2026, 12, 14)), day_start_hour=8, day_end_hour=18)
    db.record(_day_events(d, n=4, hour=7) + _day_events(d, n=4, hour=10) + _day_events(d, n=4, hour=18), "detailed")
    page = _client(db, datetime(2026, 12, 15, 20)).get("/").text
    assert "Avant 8" + NB + "h" in page and "Après 18" + NB + "h" in page
    assert "depuis 7" + NB + "h" in page and "depuis 8" + NB + "h." not in page
    head = _hm_seconds(re.search(r'<h1 class="ld"><mark>([^<]+)</mark>', page)[1])
    rows = [_hm_seconds(x) for x in re.findall(r'<span class="w5hr" role="cell"><b>([^<]+)</b>', page)]
    assert head > 0 and abs(sum(rows) - head) <= 60 * len(rows)


def test_audit_stopped_during_the_day(tmp_path):
    d = date(2026, 12, 15)
    stop = datetime(2026, 12, 15, 11)
    db = _db(
        tmp_path,
        **_running(date(2026, 12, 14), status="stopped", stopped_on=d.isoformat(), stopped_at=stop.timestamp()),
    )
    db.record(_day_events(date(2026, 12, 14)) + _day_events(d), "detailed")
    pages = _render_all(_client(db, datetime(2026, 12, 15, 15)))
    today, days = pages["/"], pages["/jours"]
    assert "à venir" not in today and "Habituellement" not in today
    assert "Pas mesuré" in today and "depuis 8" not in today
    assert "En cours" not in days and "depuis 8" not in days
    # le jour arrêté en route ne compte pas comme un jour entier
    assert "(1 jour)" in days


def test_hourly_cost_zero_means_no_euros(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 14), hourly_cost=0))
    db.record(_day_events(date(2026, 12, 14)), "detailed")
    pages = _render_all(_client(db, datetime(2026, 12, 16, 10)))
    assert "€" not in _text(pages["/jours"]) and "€" not in _text(pages["/rapport/resume"])
    assert 'id="wp-costin" type="number" min="0" max="500" value="0"' in pages["/parametres"]


def test_settings_timeline_on_a_weekend_and_before_the_start(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 14)))
    s = _client(db, datetime(2026, 12, 19, 10)).get("/parametres").text  # samedi, après le Jour 5
    assert "Aujourd’hui · Jour 5" in s
    (tmp_path / "b").mkdir()
    db2 = _db(tmp_path / "b", **_running(date(2026, 12, 21)))
    s2 = _client(db2, datetime(2026, 12, 17, 10)).get("/parametres").text
    assert "Début · Jour 1" in s2


def test_not_started_wording(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 12, 22)))
    page = _client(db, datetime(2026, 12, 17, 10)).get("/").text
    assert "L’audit commence mardi 22 décembre. Rien n’est noté avant." in page
    assert "</mark> ligne enregistrée en 0 jour" in _client(db, datetime(2026, 12, 17, 10)).get("/donnees").text


# -- textes, accessibilité et styles ---------------------------------------------------------------


def _all_pages(tmp_path) -> dict[str, str]:
    pages = _render_all(_client(_demo(tmp_path), datetime(2026, 6, 4, 15)))
    (tmp_path / "start").mkdir()
    pages["/demarrage"] = _client(_db(tmp_path / "start"), datetime(2026, 12, 18, 10)).get("/demarrage").text
    return {k: v for k, v in pages.items() if not k.startswith("/export")}


def test_pages_say_tu_and_use_french_spacing(tmp_path):
    for path, html in _all_pages(tmp_path).items():
        text = _text(html)
        assert not re.search(r"\b(vous|votre|vos|Revenez|Utilisez|Choisissez)\b", text, re.I), path
        # espace fine insécable (jamais une espace ordinaire) avant ? ! ; : % €
        flat = re.sub(r"<[^>]+>", "", re.sub(r"<(style|script)\b.*?</\1>", "", html, flags=re.S))
        bad = re.findall(r".{0,20}(?: [?!;%€]| :(?!\d)|\d[%€])", flat)
        assert not bad, (path, bad[:5])


def test_every_page_has_main_and_one_h1(tmp_path):
    for path, html in _all_pages(tmp_path).items():
        assert html.count("<main") == 1, path
        assert len(re.findall(r"<h1[\s>]", html)) == 1, path


def test_dialogs_and_rows_are_accessible(tmp_path):
    pages = _all_pages(tmp_path)
    for path in ("/parametres", "/donnees"):
        assert 'role="dialog" aria-modal="true" aria-labelledby=' in pages[path], path
        assert "/static/js/modal.js" in pages[path]
    ov = pages["/ensemble"]
    assert 'aria-expanded="true" aria-controls="zq-p0"' in ov and 'id="zq-p0"' in ov
    assert 'role="table"' in ov and 'aria-haspopup="true"' in ov
    assert 'aria-current="page"' in ov
    start = pages["/demarrage"]
    assert 'role="radio" aria-checked="true"' in start and '<input type="checkbox" class="wp-okc">' in start


def test_small_text_colours_have_enough_contrast():
    """Les gris trop clairs pour du texte (#8A8F9C, #7A7F8C, #A3A8B3, #B3B8C3) ne servent plus qu'aux bordures et icônes."""
    allowed = {".zq-cpt", ".zq-ni svg"}  # légende sur fond noir, icône
    for f in (STATIC / "css").glob("*.css"):
        if f.parent.name != "css":
            continue
        for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", f.read_text(encoding="utf-8")):
            sel = sel.strip().split("\n")[-1]
            for colour in ("#8A8F9C", "#7A7F8C", "#A3A8B3", "#B3B8C3", "#C25A1C"):
                if re.search(r"(?<![-\w])color:" + colour, body, re.I):
                    assert sel in allowed, (f.name, sel, colour)


# -- profils de démonstration ------------------------------------------------------------------------


@pytest.mark.parametrize("profil", sorted(PROFILS))
def test_every_demo_profile_renders_every_page(tmp_path, profil):
    db = _db(tmp_path)
    p = seed(db, profil=profil)
    pages = _render_all(_client(db, datetime(2026, 12, 20, 10)))  # le moment figé du profil l'emporte
    banner = "figé au %s %d" % (ui.day_long(p.now), p.now.year)
    assert banner in _text(pages["/"]), profil
    for path, html in pages.items():
        assert "&lt;span" not in html and "&lt;b" not in html, (profil, path)  # jamais de balise affichée en texte
    if profil != DEFAULT:
        assert "(%s)" % p.name in _text(pages["/"])
    ctx = Ctx(db)
    assert ctx.now == p.now
    assert ctx.audit.level == p.level
    assert ctx.audit.status == ("finished" if p.stopped_at else "running")


def test_web_profile_names_tools_and_masks_the_iban(tmp_path):
    db = _db(tmp_path)
    seed(db, profil="web")
    ctx = Ctx(db)
    names = {t.name for t in ctx.trajets()[0]}
    assert ("Gmail", "Google Sheets") in names and ("Dribbble", "Figma") in names
    home = _text(_client(db, datetime(2026, 6, 3, 16, 30)).get("/").text)
    for tool in ("Gmail", "Google Sheets", "Notion", "Dribbble", "Claude"):
        assert tool in home, tool
    texts = [c["text"] for c in ctx.data.copies if c.get("text")]
    assert any("[IBAN]" in t for t in texts)
    assert not any("3000 6000" in t for t in texts)


def test_data_page_says_which_canadian_sins_are_masked(tmp_path):
    db = _db(tmp_path, **_running(date(2026, 6, 1)))
    text = _text(_client(db, datetime(2026, 6, 3, 16, 30)).get("/donnees").text)
    assert "(NAS) écrits après leur libellé ou avec des tirets, remplacés par [NAS]" in text
    assert "les autres restent lisibles" in text


def test_freelance_profile_is_the_default_and_names_her_tools(tmp_path):
    assert DEFAULT == "freelance" and PROFILS[DEFAULT].level == "detailed"
    db = _db(tmp_path)
    p = seed(db, profil=DEFAULT)
    ctx = Ctx(db)
    kept = ctx.trajets()[0]
    assert kept[0].name == ("VS Code", "Claude")  # le ping-pong avec l'IA coûte le plus
    names = {t.name for t in kept}
    for name in [("Gmail", "Linear"), ("Notion", "Claude"), ("Stripe", "Pennylane"), ("Notion", "X", "LinkedIn")]:
        assert name in names, name
    home = _text(_client(db, p.now).get("/").text)
    assert "Données de démonstration :" in home.replace("\u202f", " ")  # le profil par défaut n'est pas nommé
    for tool in ("VS Code", "Claude", "Gmail", "Linear"):
        assert tool in home, tool
    assert not re.search(r"(?<!\d)0\s?min ·", home.replace("\u202f", " "))  # jamais « 0 min » dans Tapé à la main


def test_varied_profile_recopies_nothing(tmp_path):
    db = _db(tmp_path)
    seed(db, profil="varie")
    ctx = Ctx(db)
    kept, loose = ctx.trajets()
    assert not kept and loose
    assert sum(t["keys"] for t in ctx.data.typing) > 1000  # on tape beaucoup, sans rien retaper


def test_essential_profile_keeps_no_titles(tmp_path):
    db = _db(tmp_path)
    seed(db, profil="essentiel")
    assert not db.query("SELECT 1 FROM focus WHERE title != '' OR url != ''")
    assert {t.name for t in Ctx(db).trajets()[0]} >= {("Chrome", "Divalto")}


def test_first_day_profile_starts_at_the_click(tmp_path):
    db = _db(tmp_path)
    p = seed(db, profil="premier-jour")
    first = db.query("SELECT MIN(t0) AS t FROM focus")[0]["t"]
    assert first >= p.started_at.timestamp()


def test_three_month_profile_stops_at_the_stop(tmp_path):
    db = _db(tmp_path)
    p = seed(db, profil="trois-mois")
    last = db.query("SELECT MAX(t1) AS t FROM focus")[0]["t"]
    assert last <= p.stopped_at.timestamp()
    assert len(db.query("SELECT DISTINCT date(t0, 'unixepoch', 'localtime') FROM focus")) > 60


def test_long_audit_weeks_say_their_month_and_today_says_it_ended(tmp_path):
    db = _db(tmp_path)
    seed(db, profil="trois-mois")
    c = _client(db, datetime(2026, 4, 8, 10))
    jours = _text(c.get("/jours").text)
    assert "Semaine 1 · 5 – 9 janvier" in jours
    assert "Semaine 13 · 30 mars – 3 avril" in jours
    assert "L’audit s’est terminé le vendredi 3 avril." in _text(c.get("/").text)


def test_report_day_bars_share_one_unit(tmp_path):
    db = _db(tmp_path)
    seed(db, profil="web")
    html = _client(db, datetime(2026, 6, 3, 16, 30)).get("/rapport/complet").text
    values = re.findall(r'<div class="zq-db"><b>([^<]*)</b>', html)
    assert values and all(re.fullmatch(r"\d+,\d", v) for v in values if v), values

"""Analyse : ce qui compte (ou non) comme recopié, la démo, et la vitesse sur un long audit."""

import random
import sys
import time
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "server"))

from workprint_server import analytics as A  # noqa: E402
from workprint_server import demo  # noqa: E402
from workprint_server.config import Audit, audit_days  # noqa: E402
from workprint_server.db import Database  # noqa: E402

D1 = date(2026, 6, 1)
DAYS3 = [D1, date(2026, 6, 2), date(2026, 6, 3)]
NAMES = {
    "outlook.exe": "Outlook",
    "excel.exe": "Excel",
    "chrome.exe": "Google Chrome",
    "ms-teams.exe": "Teams",
    "winword.exe": "Word",
    "acrord32.exe": "Adobe Acrobat Reader",
    "divalto.exe": "Divalto",
    "explorer.exe": "Explorateur Windows",
}


def _ts(d: date, h: int, m: int = 0, s: float = 0) -> float:
    return datetime.combine(d, datetime.min.time()).replace(hour=h, minute=m).timestamp() + s


def F(t0, t1, app, title="x"):
    return {"type": "focus", "start": t0, "end": t1, "app": app, "app_name": NAMES.get(app, app), "title": title}


def K(t0, t1, app, deletes=0):
    return {"type": "typing", "start": t0, "end": t1, "app": app, "keys": int((t1 - t0) * 3), "deletes": deletes}


def _data(tmp_path, events, start=D1, duration="10d", now=None, name="w") -> A.Data:
    db = Database(tmp_path / (name + ".sqlite"))
    db.set_settings(status="running", level="detailed", duration=duration, start=start.isoformat())
    if events:
        db.record(events, "detailed")
    now = now or datetime.combine(start + timedelta(14), datetime.min.time())
    audit = Audit.load(db.settings(), now)
    return A.Data(db, audit, audit.days[0], audit.days[-1])


def _summary(data):
    kept, _ = A.trajets(data)
    return [(" → ".join(t.name), t.n) for t in kept]


# -- « lu dans A, tapé dans B » ----------------------------------------------------------------


def test_ordinary_work_is_not_recopied(tmp_path):
    """Dix jours sans aucun copier-coller : on change de logiciel et on tape (réponses, notes)."""
    apps = [("outlook.exe", "Boîte - Outlook"), ("excel.exe", "Suivi.xlsx - Excel"), ("winword.exe", "C.docx - Word"),
            ("ms-teams.exe", "Chat - Teams"), ("chrome.exe", "Intranet - Google Chrome")]  # fmt: skip
    rnd = random.Random(7)
    ev, active = [], 0.0
    for d in audit_days(D1, "10d"):
        t, end = _ts(d, 8, 30), _ts(d, 17, 30)
        while t < end:
            exe, title = rnd.choice(apps)
            sec = rnd.uniform(20, 300)
            ev.append(F(t, t + sec, exe, title))
            active += sec
            if rnd.random() < 0.5:
                s = t + rnd.uniform(2, 12)
                ev.append(K(s, min(t + sec - 1, s + rnd.uniform(5, 90)), exe, rnd.randint(0, 2)))
            t += sec
    data = _data(tmp_path, ev)
    assert len(data.focus) > 1500 and len(data.typing) > 700
    kept, _ = A.trajets(data)
    assert sum(t.seconds for t in kept) < 0.03 * active
    assert len(kept) <= 1, _summary(data)


def test_return_from_lunch_is_not_a_read(tmp_path):
    ev = []
    for d in DAYS3:
        ev += [
            F(_ts(d, 12), _ts(d, 12, 14), "outlook.exe", "Boîte - Outlook"),
            {"type": "idle", "start": _ts(d, 12, 14), "end": _ts(d, 13, 30)},
            F(_ts(d, 13, 30), _ts(d, 13, 45), "winword.exe", "Courrier.docx - Word"),
            K(_ts(d, 13, 30, 2), _ts(d, 13, 30, 20), "winword.exe"),
            F(_ts(d, 13, 45), _ts(d, 13, 46), "outlook.exe", "Boîte - Outlook"),
        ]
    data = _data(tmp_path, ev)
    assert len(data.focus) == 9 and len(data.typing) == 3
    assert data.passages() == []


def test_long_composition_after_a_switch_is_not_recopied(tmp_path):
    ev = []
    for d in DAYS3:
        t = _ts(d, 10)
        ev += [F(t, t + 20, "ms-teams.exe", "Chat - Teams"), F(t + 20, t + 300, "outlook.exe", "Nouveau - Outlook"),
               F(t + 300, t + 320, "ms-teams.exe", "Chat - Teams")]  # fmt: skip
        # la réponse est tapée en plusieurs rafales (l'agent coupe après 5 s sans touche)
        ev += [K(t + 22 + 20 * i, t + 36 + 20 * i, "outlook.exe", 2) for i in range(12)]
    data = _data(tmp_path, ev)
    assert len(data.typing) == 36
    assert data.passages() == []


def test_rekeying_between_two_windows_is_recopied(tmp_path):
    """Lire une valeur dans un PDF, la taper dans le logiciel de gestion, et recommencer."""
    ev = []
    for d in DAYS3:
        t = _ts(d, 10)
        for _ in range(4):
            ev += [F(t, t + 8, "acrord32.exe", "F.pdf - Adobe Acrobat Reader"), F(t + 8, t + 26, "divalto.exe", "Divalto"),
                   K(t + 9, t + 21, "divalto.exe")]  # fmt: skip
            t += 26
    data = _data(tmp_path, ev)
    kept, _ = A.trajets(data)
    assert [(t.name, t.n) for t in kept] == [(("Acrobat Reader", "Divalto"), 12)]
    assert all(p.typed_s > 0 for p in kept[0].passages)


# -- frappe après un collage -----------------------------------------------------------------------


def _paste_then_type(d, length, deletes):
    t = _ts(d, 11)
    return [
        F(t, t + 15, "chrome.exe", "Portail fournisseurs - Google Chrome"),
        {"type": "copy", "ts": t + 10, "app": "chrome.exe"},
        F(t + 15, t + 600, "outlook.exe", "Nouveau message - Outlook"),
        {"type": "paste", "ts": t + 20, "app": "outlook.exe"},
        K(t + 30, t + 30 + length, "outlook.exe", deletes),
    ]


def test_paste_then_long_text_counts_only_the_start(tmp_path):
    ev = [e for d in DAYS3 for e in _paste_then_type(d, 480, 60)]
    kept, _ = A.trajets(_data(tmp_path, ev))
    (t,) = kept
    assert t.n == 3
    for p in t.passages:
        assert p.typed_s <= A.TYPE_CAP_S
        assert p.dur <= 2 * 60
    assert t.corrections == 0  # les effacements sont dans le courriel, pas juste après le collage


def test_correction_right_after_a_paste(tmp_path):
    ev = [e for d in DAYS3 for e in _paste_then_type(d, 8, 2)]
    kept, _ = A.trajets(_data(tmp_path, ev))
    assert kept[0].corrections == 3 and kept[0].typed_s == pytest.approx(24)


def test_typing_long_after_a_paste_is_not_attached(tmp_path):
    ev = []
    for d in DAYS3:
        ev += _paste_then_type(d, 0, 0)[:-1]
        ev.append(K(_ts(d, 11) + 20 + A.PASTE_TYPE_S + 20, _ts(d, 11) + 90, "outlook.exe"))
    kept, _ = A.trajets(_data(tmp_path, ev))
    assert kept[0].typed_s == 0


# -- étiquettes, passages, passage type ------------------------------------------------------------


def test_paste_just_before_the_new_window_is_seen(tmp_path):
    """Ctrl+V noté 0,5 s avant que la fenêtre du portail soit enregistrée : même trajet."""
    ev = []
    for i, d in enumerate([*DAYS3, date(2026, 6, 4)]):
        t = _ts(d, 9)
        ev += [F(t, t + 20, "outlook.exe", "Boîte - Outlook"), {"type": "copy", "ts": t + 10, "app": "outlook.exe"},
               F(t + 20, t + 60, "chrome.exe", "Portail fournisseurs - Google Chrome"),
               {"type": "paste", "ts": t + (19.5 if i % 2 else 25), "app": "chrome.exe"}]  # fmt: skip
    db = Database(tmp_path / "w.sqlite")
    with db.conn() as c:
        c.execute("INSERT OR REPLACE INTO labels VALUES ('title', 'portail fournisseurs', 'Portail', 'X', 'manual')")
    data = _data(tmp_path, ev)
    assert _summary(data) == [("Outlook → Portail", 4)]


def test_two_copy_pastes_in_a_row_are_two_passages(tmp_path):
    ev = []
    for d in DAYS3:
        t = _ts(d, 9)
        for _ in range(2):
            ev += [F(t, t + 20, "outlook.exe", "Boîte - Outlook"), {"type": "copy", "ts": t + 10, "app": "outlook.exe"},
                   F(t + 20, t + 40, "excel.exe", "a.xlsx - Excel"), {"type": "paste", "ts": t + 25, "app": "excel.exe"}]  # fmt: skip
            t += 40
    assert _summary(_data(tmp_path, ev)) == [("Outlook → Excel", 6)]


@pytest.fixture(scope="module")
def demo_data(tmp_path_factory):
    db = Database(tmp_path_factory.mktemp("demo") / "w.sqlite")
    demo.seed(db)
    audit = Audit.load(db.settings(), demo.NOW)
    return A.Data(db, audit, audit.days[0], audit.days[-1])


def test_typical_steps_add_up_to_the_typical_passage(demo_data):
    kept, _ = A.trajets(demo_data)
    for t in kept:
        steps = t.typical()
        assert t.typical_s == t.median
        assert sum(s for _, _, s in steps) == pytest.approx(t.typical_s), t.name


def test_typing_in_the_middle_of_a_passage_stays_in_its_place(tmp_path):
    """Ping-pong avec une IA : on colle dans Claude, on tape le prompt, puis on recopie la réponse.
    La frappe apparaît à sa place dans le passage type, pas à la fin."""
    db = Database(tmp_path / "w.sqlite")
    p = demo.seed(db, profil="freelance")
    audit = Audit.load(db.settings(), p.now)
    kept, _ = A.trajets(A.Data(db, audit, audit.days[0], audit.days[-1]))
    first = kept[0]
    assert first.name == ("VS Code", "Claude")
    steps = [(k, a) for k, a, _ in first.typical()]
    assert steps == [("c", "VS Code"), ("p", "Claude"), ("k", "Claude"), ("c", "Claude"), ("p", "VS Code")]
    assert sum(s for _, _, s in first.typical()) == pytest.approx(first.typical_s)


# -- temps actif -------------------------------------------------------------------------------------


def test_overlapping_windows_never_exceed_the_hour(tmp_path):
    ev = [F(_ts(D1, 9), _ts(D1, 10), "excel.exe", "a.xlsx - Excel"),
          F(_ts(D1, 9, 0, 0.5), _ts(D1, 10), "excel.exe", "a.xlsx - Excel"),
          F(_ts(D1, 9, 30), _ts(D1, 9, 45), "outlook.exe", "Boîte - Outlook")]  # fmt: skip
    data = _data(tmp_path, ev)
    assert A.active_seconds_by_hour(data, D1)[9] == pytest.approx(3600)
    at = A.app_time(data, _ts(D1, 0), _ts(D1, 23))
    assert at["Excel"] == pytest.approx(45 * 60) and at["Outlook"] == pytest.approx(15 * 60)


def test_file_explorer_counts_but_not_the_desktop(tmp_path):
    ev = [F(_ts(D1, 9), _ts(D1, 9, 10), "explorer.exe", "Documents"),
          F(_ts(D1, 9, 10), _ts(D1, 9, 20), "explorer.exe", ""),
          F(_ts(D1, 9, 20), _ts(D1, 9, 30), "explorer.exe", "Program Manager")]  # fmt: skip
    data = _data(tmp_path, ev)
    assert [(f["label"], f["dur"]) for f in data.focus] == [("Explorateur de fichiers", 600)]


# -- la démo raconte ce que montrent les pages -------------------------------------------------------

DEMO_NAMES = {
    "T1": ("Outlook", "Excel", "Portail"),
    "T2": ("Qonto", "Divalto"),
    "T3": ("Acrobat Reader", "Divalto"),
    "T4": ("Acrobat Reader", "Sage"),
    "T5": ("Outlook", "HubSpot"),
    "T6": ("Excel", "Excel"),
    "T7": ("Portail", "Outlook"),
    "T8": ("Divalto", "Excel"),
    "T9": ("Outlook", "Word"),
    "T10": ("Teams", "Excel"),
}


def test_demo_matches_its_story(demo_data):
    kept, loose = A.trajets(demo_data)
    got = {t.name: t for t in kept}
    sim = demo.simulated()
    assert {k: got[n].n for k, n in DEMO_NAMES.items()} == {k: sim[k] for k in DEMO_NAMES}
    assert len(kept) == len(DEMO_NAMES) and not loose
    assert sum(sim.values()) == 342
    assert round(got[DEMO_NAMES["T1"]].median) == 152  # 2 min 32
    assert got[DEMO_NAMES["T3"]].typed == got[DEMO_NAMES["T3"]].n
    stats = {s.day: s.rec_s for s in A.day_stats(demo_data, audit_days(demo.START, "10d")[:4])}
    full = [stats[d] for d in DAYS3]
    assert 2 * 3600 <= sum(full) / 3 <= 2.5 * 3600  # ≈ 2 h 20 par jour


def test_demo_can_be_generated_after_its_thursday():
    events = demo.generate(datetime(2026, 6, 12, 18))
    assert max(e.get("ts") or e.get("end") for e in events) > "2026-06-12"


# -- vitesse sur un long audit -------------------------------------------------------------------------


def test_six_months_of_dense_work_stay_fast(tmp_path):
    rnd = random.Random(1)
    apps = [("outlook.exe", "Boîte - Outlook"), ("excel.exe", "Suivi.xlsx - Excel"),
            ("chrome.exe", "Portail fournisseurs - Google Chrome"), ("divalto.exe", "Divalto - Saisie"),
            ("acrord32.exe", "F.pdf - Adobe Acrobat Reader"), ("ms-teams.exe", "Chat - Teams")]  # fmt: skip
    start = date(2026, 1, 5)
    days = audit_days(start, "6m")
    F_, C, P, T = [], [], [], []
    for d in days:
        t, end = _ts(d, 8), _ts(d, 18)
        while t < end:
            if rnd.random() < 0.35:
                for a, k in rnd.choice([[(0, "c"), (1, "p"), (2, "p")], [(4, "r"), (3, "k")], [(5, "c"), (1, "p")]]):
                    exe, title = apps[a]
                    sec = rnd.uniform(8, 40)
                    F_.append((t, t + sec, sec, exe, NAMES[exe], title, "", ""))
                    if k == "c":
                        C.append((t + sec / 2, exe, ""))
                    elif k == "p":
                        P.append((t + 2, exe))
                    elif k == "k":
                        T.append((t + 1, t + sec - 1, exe, int(sec * 3), 0, ""))
                    t += sec
            else:
                exe, title = rnd.choice(apps)
                sec = rnd.uniform(20, 240)
                F_.append((t, t + sec, sec, exe, NAMES[exe], title, "", ""))
                if rnd.random() < 0.5:
                    T.append((t + 5, t + 5 + min(sec - 6, rnd.uniform(5, 60)), exe, 50, 1, ""))
                t += sec
    db = Database(tmp_path / "w.sqlite")
    with db.conn() as c:
        c.executemany("INSERT INTO focus VALUES (?,?,?,?,?,?,?,?)", F_)
        c.executemany("INSERT INTO copies VALUES (?,?,?)", C)
        c.executemany("INSERT INTO pastes VALUES (?,?)", P)
        c.executemany("INSERT INTO typing VALUES (?,?,?,?,?,?)", T)
    db.set_settings(status="running", level="detailed", duration="6m", start=start.isoformat())
    audit = Audit.load(db.settings(), datetime.combine(days[-1], datetime.min.time()).replace(hour=19))
    data = A.Data(db, audit, audit.days[0], audit.days[-1])
    assert len(data.focus) > 50_000
    t0 = time.perf_counter()
    kept, _ = A.trajets(data)
    stats = A.day_stats(data, audit.days)
    rec = A.recopied(data)
    for d in audit.days[-5:]:
        A.app_recopied_time(data, rec, _ts(d, 0), _ts(d, 23, 59))
        A.app_time(data, _ts(d, 0), _ts(d, 23, 59))
        [A.switches(data, _ts(d, h), _ts(d, h + 1)) for h in range(8, 18)]
    A.app_recopied_time(data, rec, 0, 1e12)
    assert time.perf_counter() - t0 < 2.0
    assert len(stats) == len(audit.days) and kept

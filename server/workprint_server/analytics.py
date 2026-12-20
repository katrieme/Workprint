"""Ce que Workprint calcule : le temps passé à recopier d'un logiciel à l'autre.

Vocabulaire (celui de l'interface) :
- un **passage** : une suite de gestes qui fait passer une information d'un logiciel à un autre
  (copier dans Outlook, coller dans Excel, coller dans le portail, retaper une référence…) ;
- un **trajet** : des passages qui suivent le même chemin de logiciels (« Outlook → Excel → Portail »)
  et qui reviennent au moins `MIN_PASSAGES` fois ;
- **recopié** : le temps des passages qui appartiennent à un trajet ;
- **tapé** : le temps de frappe pendant ces passages (la saisie à la main) ;
- une **correction** : un effacement juste après un collage, dans le même logiciel.

Le découpage en passages ne dépend d'aucun contenu : seulement des copies, des collages, des
périodes de frappe et des changements de fenêtre.

Les trajets sont cherchés sur tout l'audit à la fois : un chemin qui ne revient qu'à partir du
3e jour devient un trajet, et les passages des jours précédents qui le suivent comptent alors
aussi. Les chiffres d'un jour passé peuvent donc encore bouger (un peu) tant que l'audit avance ;
c'est voulu : plus l'audit dure, mieux les trajets sont reconnus.
"""

from __future__ import annotations

import bisect
import heapq
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from datetime import time as dtime

from .config import Audit
from .db import Database
from .labeling import Labeler
from .ui import JOURS, plural

RUN_GAP_S = 120  # au-delà de 2 minutes sans geste, une nouvelle suite commence
MAX_SPAN_S = 600  # un passage tient en 10 minutes
MAX_PATTERN = 8  # gestes au plus dans un passage type
MIN_PASSAGES = 3  # un trajet revient au moins 3 fois
LEAD_S = 5  # temps compté avant le premier geste
TAIL_S = 5  # et après le dernier
EDGE_S = 30  # temps compté au plus avant le premier geste (lecture) et après le dernier
# frappe après un collage : seule celle qui commence dans les 30 s fait partie du passage, et au
# plus 40 s de frappe par collage (au-delà, c'est de la rédaction, pas de la recopie)
PASTE_TYPE_S = 30
TYPE_CAP_S = 40
# « lu dans A, tapé dans B » (gestes n et k), sans aucun copier-coller. Ça ne compte que si tout
# ressemble à une recopie :
SWITCH_GAP_S = 2  # B suit A sans trou (pas de pause, de veille ni de déjeuner entre les deux)
READ_MIN_S = 3  # A est resté au premier plan au moins 3 s (le temps de lire une valeur)
READ_MAX_S = 60  # et au plus 1 min (au-delà, on y travaillait) ;
READ_MAX_BACK_S = 120  # 2 min s'il y a un aller-retour : B → A → B, ou retour à A juste après B
READ_SWITCH_S = 6  # la frappe commence moins de 6 s après l'arrivée dans B
KEY_MAX_S = 40  # au plus 40 s de frappe dans B : une valeur, une référence, pas un courriel
LEAVE_S = 10  # B est quitté moins de 10 s après la dernière touche
SYSTEM_APPS = {"searchhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe"}
# explorer.exe est à la fois le bureau, la barre des tâches et l'Explorateur de fichiers : seules
# les fenêtres de l'Explorateur (un titre de dossier) comptent. Sans titre (niveau Essentiel), on
# ne peut pas les distinguer : explorer.exe est alors ignoré.
SHELL_TITLES = {
    "",
    "program manager",
    "task switching",
    "sélecteur de tâches",
    "task view",
    "affichage des tâches",
    "barre des tâches",
    "taskbar",
    "démarrer",
    "start",
    "notification center",
    "centre de notifications",
}


def _is_shell(app: str, title: str | None) -> bool:
    if app in SYSTEM_APPS:
        return True
    return app == "explorer.exe" and (title or "").strip().lower() in SHELL_TITLES


# -- chargement ---------------------------------------------------------------------


def _epoch(d: date) -> float:
    return datetime.combine(d, dtime.min).timestamp()


def _normalize_focus(rows: list[dict]) -> list[dict]:
    """Une seule fenêtre au premier plan à la fois : un segment renvoyé deux fois (redémarrage de
    l'agent) est fusionné ; un segment qui en recouvre un autre s'interrompt pendant celui-ci et
    reprend après."""
    heap = [(f["t0"], i, f) for i, f in enumerate(rows)]
    heapq.heapify(heap)
    n = len(heap)
    out: list[dict] = []
    while heap:
        _, _, f = heapq.heappop(heap)
        if out and f["t0"] < out[-1]["t1"]:
            last = out[-1]
            if f["app"] == last["app"] and (f.get("title") or "") == (last.get("title") or ""):
                last["t1"] = max(last["t1"], f["t1"])
                last["dur"] = last["t1"] - last["t0"]
                continue
            if last["t1"] > f["t1"]:
                rest = {**last, "t0": f["t1"], "dur": last["t1"] - f["t1"]}
                heapq.heappush(heap, (rest["t0"], n, rest))
                n += 1
            last["t1"] = f["t0"]
            last["dur"] = last["t1"] - last["t0"]
            if last["dur"] <= 0:
                out.pop()
        out.append(f)
    return out


class Data:
    """Événements d'une période, avec le nom lisible de chaque logiciel.

    Les passages et les trajets sont calculés une fois puis gardés (`passages()`, `trajets(data)`)."""

    def __init__(self, db: Database, audit: Audit, d_from: date, d_to: date):
        self.db = db
        self.audit = audit
        self.labeler = Labeler(db.labels())
        self.d_from, self.d_to = d_from, d_to
        t0, t1 = _epoch(d_from), _epoch(d_to + timedelta(1))
        p = (t0, t1)
        focus = []
        labels: dict[tuple, str] = {}
        for r in db.query("SELECT * FROM focus WHERE t0 >= ? AND t0 < ? ORDER BY t0", p):
            if _is_shell(r["app"], r["title"]):
                continue
            f = dict(r)
            f["dur"] = f["t1"] - f["t0"]
            key = (r["app"], r["app_name"], r["title"], r["url"] or "")
            if key not in labels:
                labels[key] = self.labeler.activity(*key)[0]
            f["label"] = labels[key]
            focus.append(f)
        self.focus = _normalize_focus(focus)
        self.idle = [dict(r) for r in db.query("SELECT * FROM idle WHERE t0 >= ? AND t0 < ? ORDER BY t0", p)]
        self.copies = [dict(r) for r in db.query("SELECT * FROM copies WHERE ts >= ? AND ts < ? ORDER BY ts", p)]
        self.pastes = [dict(r) for r in db.query("SELECT * FROM pastes WHERE ts >= ? AND ts < ? ORDER BY ts", p)]
        self.typing = [dict(r) for r in db.query("SELECT * FROM typing WHERE t0 >= ? AND t0 < ? ORDER BY t0", p)]
        self._span = p
        self._clicks: list[dict] | None = None
        self._net: list[dict] | None = None
        self._starts = [f["t0"] for f in self.focus]
        self._passages: list[Passage] | None = None
        self._trajets: tuple[list[Trajet], list[Passage]] | None = None
        self._app_names: dict[str, str] = {}
        for f in self.focus:
            self._app_names.setdefault(f["label"], f["app"])

    @property
    def clicks(self) -> list[dict]:
        """Boutons cliqués (lus seulement si une page en a besoin : les exports)."""
        if self._clicks is None:
            q = "SELECT * FROM clicks WHERE ts >= ? AND ts < ? ORDER BY ts"
            self._clicks = [dict(r) for r in self.db.query(q, self._span)]
        return self._clicks

    @property
    def net(self) -> list[dict]:
        """Sites contactés (lus seulement si une page en a besoin : les exports)."""
        if self._net is None:
            q = "SELECT * FROM net WHERE t0 >= ? AND t0 < ? ORDER BY t0"
            self._net = [dict(r) for r in self.db.query(q, self._span)]
        return self._net

    def label_at(self, ts: float, app: str) -> str:
        """Nom de l'activité à cet instant (le site reconnu dans le navigateur, sinon le logiciel)."""
        i = bisect.bisect_right(self._starts, ts) - 1
        if 0 <= i < len(self.focus):
            f = self.focus[i]
            if f["app"] == app and f["t0"] - 2 <= ts <= f["t1"] + 2:
                return f["label"]
        # geste noté juste avant que la nouvelle fenêtre ne soit vue (collage puis bascule enregistrée)
        if i + 1 < len(self.focus):
            f = self.focus[i + 1]
            if f["app"] == app and ts >= f["t0"] - 2:
                return f["label"]
        return self.labeler.app(app)[0]

    def focus_start(self, ts: float) -> float:
        i = bisect.bisect_right(self._starts, ts) - 1
        return self.focus[i]["t0"] if 0 <= i < len(self.focus) and self.focus[i]["t1"] >= ts else ts

    def focus_end(self, ts: float) -> float:
        i = bisect.bisect_right(self._starts, ts) - 1
        return self.focus[i]["t1"] if 0 <= i < len(self.focus) and self.focus[i]["t1"] >= ts else ts

    def focus_between(self, t0: float, t1: float) -> list[dict]:
        """Segments de premier plan qui touchent [t0, t1) (les segments ne se chevauchent pas)."""
        i = max(0, bisect.bisect_right(self._starts, t0) - 1)
        j = bisect.bisect_left(self._starts, t1)
        return [f for f in self.focus[i:j] if f["t1"] > t0]

    def local(self, ts: float) -> datetime:
        return datetime.fromtimestamp(ts)

    def passages(self) -> list[Passage]:
        if self._passages is None:
            self._passages = find_passages(self)
        return self._passages


# -- passages ----------------------------------------------------------------------


@dataclass
class Passage:
    t0: float
    t1: float
    tokens: list[tuple[str, str, float]]  # (geste, activité, instant)
    apps: tuple[str, ...]
    typed_s: float = 0.0
    typed_keys: int = 0
    typed_by_app: dict = field(default_factory=dict)
    typing: list[tuple[float, float, str]] = field(default_factory=list)
    corrections: int = 0

    @property
    def dur(self) -> float:
        return self.t1 - self.t0

    @property
    def name(self) -> tuple[str, ...]:
        return self.apps if len(self.apps) > 1 else (self.apps[0], self.apps[0])

    @property
    def day(self) -> date:
        return datetime.fromtimestamp(self.t0).date()


def _block(focus: list[dict], i: int, step: int) -> int:
    """Dernier indice (dans le sens `step`) des segments collés au segment i avec la même activité."""
    j = i
    while 0 <= j + step < len(focus):
        a, b = (focus[j], focus[j + step]) if step > 0 else (focus[j + step], focus[j])
        if focus[j + step]["label"] != focus[i]["label"] or b["t0"] - a["t1"] > SWITCH_GAP_S:
            break
        j += step
    return j


def _read_type(data: Data, i: int, typing_starts: list[float], paste_ts: list[float]):
    """« Lu dans A, tapé dans B » quand le segment i (B) commence juste après A : les gestes (n, k)
    ou None. Voir les constantes SWITCH_GAP_S… LEAVE_S : une lecture courte, une frappe courte,
    vite commencée et vite quittée (un aller-retour entre A et B permet une lecture plus longue).
    Une réponse à un message, un courriel ou le retour de pause ne comptent pas."""
    focus = data.focus
    cur = focus[i]
    if i == 0 or focus[i - 1]["label"] == cur["label"]:
        return None  # pas une arrivée dans B (ou B continue sous un autre titre)
    prev = focus[i - 1]
    if cur["t0"] - prev["t1"] > SWITCH_GAP_S or not READ_MIN_S <= prev["dur"] <= READ_MAX_BACK_S:
        return None
    last_i = _block(focus, i, 1)
    end = focus[last_i]["t1"]
    bursts = []
    j = bisect.bisect_left(typing_starts, cur["t0"] - 1)
    while j < len(typing_starts) and typing_starts[j] < end:
        if data.typing[j]["app"] == cur["app"]:
            bursts.append(data.typing[j])
        j += 1
    if not bursts or bursts[0]["t0"] - cur["t0"] > READ_SWITCH_S:
        return None
    first = bursts[0]["t0"]
    k = bisect.bisect_right(paste_ts, first) - 1
    if k >= 0 and first - paste_ts[k] <= PASTE_TYPE_S:
        return None  # frappe après un collage : elle est rattachée au collage
    typed = sum(max(0.0, min(t["t1"], end) - t["t0"]) for t in bursts)
    if typed > KEY_MAX_S or end - max(t["t1"] for t in bursts) > LEAVE_S:
        return None
    a0 = _block(focus, i - 1, -1)
    nxt = focus[last_i + 1] if last_i + 1 < len(focus) else None
    before = focus[a0 - 1] if a0 >= 1 else None
    back = (nxt is not None and nxt["label"] == prev["label"] and nxt["t0"] - end <= SWITCH_GAP_S) or (
        before is not None and before["label"] == cur["label"] and focus[a0]["t0"] - before["t1"] <= SWITCH_GAP_S
    )
    if prev["dur"] > (READ_MAX_BACK_S if back else READ_MAX_S):
        return None
    return ("n", prev["label"], max(prev["t0"], cur["t0"] - min(prev["dur"], EDGE_S))), ("k", cur["label"], first)


def _tokens(data: Data) -> list[tuple[str, str, float]]:
    """Gestes dans l'ordre : copies (c), collages (p), et « lu dans A puis tapé dans B » (n, k)."""
    toks: list[tuple[str, str, float]] = []
    for c in data.copies:
        toks.append(("c", data.label_at(c["ts"], c["app"]), c["ts"]))
    for p in data.pastes:
        toks.append(("p", data.label_at(p["ts"], p["app"]), p["ts"]))
    paste_ts = [p["ts"] for p in data.pastes]
    typing_starts = [t["t0"] for t in data.typing]
    for i in range(1, len(data.focus)):
        nk = _read_type(data, i, typing_starts, paste_ts)
        if nk:
            toks.extend(nk)
    toks.sort(key=lambda x: x[2])
    return toks


def _runs(toks: list[tuple[str, str, float]]) -> list[list[tuple[str, str, float]]]:
    runs: list[list] = []
    cur: list = []
    for t in toks:
        if cur and (
            t[2] - cur[-1][2] > RUN_GAP_S
            or datetime.fromtimestamp(t[2]).date() != datetime.fromtimestamp(cur[-1][2]).date()
        ):
            runs.append(cur)
            cur = []
        cur.append(t)
    if cur:
        runs.append(cur)
    return runs


def _periodic(key: tuple) -> bool:
    """La même suite répétée (A → B, A → B) : ce sont deux passages, pas un passage type."""
    n = len(key)
    return any(n % d == 0 and key == key[:d] * (n // d) for d in range(1, n // 2 + 1))


def _patterns(runs) -> dict[tuple, int]:
    """Pour chaque suite de gestes possible, combien de fois elle revient sans se chevaucher."""
    where: dict[tuple, list[tuple[int, int]]] = defaultdict(list)
    for r, run in enumerate(runs):
        for i, tok in enumerate(run):
            if tok[0] not in ("c", "n"):
                continue
            for n in range(2, min(MAX_PATTERN, len(run) - i) + 1):
                last = run[i + n - 1]
                if last[2] - tok[2] > MAX_SPAN_S:
                    break
                if last[0] not in ("p", "k"):
                    continue
                key = tuple((k, a) for k, a, _ in run[i : i + n])
                where[key].append((r, i))
    counts: dict[tuple, int] = {}
    for key, places in where.items():
        if len(places) < MIN_PASSAGES or _periodic(key):
            continue
        n, count, last = len(key), 0, (-1, -1)
        for r, i in places:
            if r != last[0] or i >= last[1]:
                count += 1
                last = (r, i + n)
        if count >= MIN_PASSAGES:
            counts[key] = count
    return counts


def _cut(run, counts) -> list[list]:
    """Découpe une suite de gestes en passages : le passage type le plus couvrant d'abord."""
    out, i = [], 0
    while i < len(run):
        if run[i][0] not in ("c", "n"):
            i += 1
            continue
        best, best_score = 0, 0
        for n in range(2, min(MAX_PATTERN, len(run) - i) + 1):
            key = tuple((k, a) for k, a, _ in run[i : i + n])
            c = counts.get(key)
            if c and c * n >= best_score:
                best, best_score = n, c * n
        if not best:
            # pas de passage type connu : une seule copie (ou lecture) et ce qui suit jusqu'au dernier collage
            j = i + 1
            while j < len(run) and run[j][0] not in ("p", "k"):
                j += 1
            if j >= len(run):
                break
            while j + 1 < len(run) and run[j + 1][0] == run[j][0] and run[j + 1][0] in ("p", "k"):
                j += 1
            best = j - i + 1
        out.append(run[i : i + best])
        i += best
    return out


def find_passages(data: Data) -> list[Passage]:
    runs = _runs(_tokens(data))
    counts = _patterns(runs)
    passages: list[Passage] = []
    for run in runs:
        for seg in _cut(run, counts):
            apps: list[str] = []
            for _, a, _ in seg:
                if a not in apps:
                    apps.append(a)
            t0 = seg[0][2] - min(EDGE_S, max(LEAD_S, seg[0][2] - data.focus_start(seg[0][2])))
            t1 = seg[-1][2] + min(EDGE_S, max(TAIL_S, data.focus_end(seg[-1][2]) - seg[-1][2]))
            passages.append(Passage(t0, t1, list(seg), tuple(apps)))
    passages.sort(key=lambda p: p.t0)
    _attach_typing(data, passages)
    # les passages ne se chevauchent pas, et la frappe comptée reste dans son passage
    for a, b in zip(passages, passages[1:], strict=False):
        if a.t1 > b.t0:
            a.t1 = max(a.t0 + 1, b.t0)
            if any(e > a.t1 for _, e, _ in a.typing):
                _clip_typing(a)
    return passages


def _clip_typing(p: Passage) -> None:
    kept = [(t0, min(t1, p.t1), a) for t0, t1, a in p.typing if t0 < p.t1]
    p.typing = kept
    p.typed_s = sum(t1 - t0 for t0, t1, _ in kept)
    p.typed_by_app = {}
    for t0, t1, a in kept:
        p.typed_by_app[a] = p.typed_by_app.get(a, 0) + t1 - t0


def _attach_typing(data: Data, passages: list[Passage]) -> None:
    """Rattache à chaque passage la frappe qui suit un collage (moins de PASTE_TYPE_S après) ou une
    lecture (geste k), dans le même logiciel. Au plus TYPE_CAP_S de frappe par geste : un texte
    rédigé après avoir collé un lien n'est pas de la recopie. Une correction (effacement) ne compte
    que si l'essentiel de la frappe a été rattaché."""
    starts = [p.t0 for p in passages]
    used: dict[tuple[int, float], float] = defaultdict(float)  # frappe déjà rattachée à chaque geste
    for t in data.typing:
        i = bisect.bisect_right(starts, t["t0"] + 1) - 1
        if i < 0:
            continue
        p = passages[i]
        label = data.label_at(t["t0"], t["app"])
        if label not in p.apps:
            continue
        anchor, after_paste = None, False
        for k, a, ts in reversed(p.tokens):
            if a != label or k not in ("p", "k") or ts > t["t0"] + 2:
                continue
            if k == "p" and t["t0"] - ts <= PASTE_TYPE_S:
                anchor, after_paste = ts, True
            elif k == "k" and t["t0"] - ts <= TYPE_CAP_S:
                anchor = ts
            break
        if anchor is None:
            continue
        full = max(1.0, t["t1"] - t["t0"])
        room = min(TYPE_CAP_S - used[(i, anchor)], p.t0 + MAX_SPAN_S - t["t0"])
        dur = min(full, room)
        if dur < 1:
            continue
        used[(i, anchor)] += dur
        p.typed_s += dur
        p.typed_keys += round(int(t["keys"] or 0) * dur / full)
        p.typed_by_app[label] = p.typed_by_app.get(label, 0) + dur
        p.typing.append((t["t0"], t["t0"] + dur, label))
        if after_paste and t["deletes"] and dur >= 0.5 * full:
            p.corrections += 1
        p.t1 = max(p.t1, min(t["t0"] + dur + TAIL_S, p.t0 + MAX_SPAN_S))


# -- trajets --------------------------------------------------------------------------


@dataclass
class Trajet:
    name: tuple[str, ...]
    passages: list[Passage]

    @property
    def seconds(self) -> float:
        return sum(p.dur for p in self.passages)

    @property
    def n(self) -> int:
        return len(self.passages)

    @property
    def typed(self) -> int:
        return sum(1 for p in self.passages if p.typed_s)

    @property
    def typed_s(self) -> float:
        return sum(p.typed_s for p in self.passages)

    @property
    def corrections(self) -> int:
        return sum(p.corrections for p in self.passages)

    @property
    def median(self) -> float:
        return statistics.median(p.dur for p in self.passages)

    @staticmethod
    def _shape(p: Passage) -> tuple[tuple, int | None]:
        """Suite de gestes d'un passage ; une étape « Tape dans » s'ajoute pour la frappe qui suit
        un collage, sauf si la suite contient déjà « Tape dans » ce logiciel. Elle se place après le
        geste qui la précède (on colle dans Claude, on tape, puis on copie la réponse), et l'indice de ce
        geste est renvoyé (None sans étape ajoutée)."""
        base = tuple((k, a) for k, a, _ in p.tokens)
        if not p.typed_s or any(k == "k" and a in p.typed_by_app for k, a in base):
            return base, None
        first = min((t0 for t0, _, _ in p.typing), default=None)
        j = len(base) - 1
        if first is not None:
            j = max([i for i, (_, _, ts) in enumerate(p.tokens) if ts <= first + 2], default=0)
        return base[: j + 1] + (("k", ""),) + base[j + 1 :], j

    @property
    def typical_s(self) -> float:
        """Durée d'un passage type : la médiane des passages (c'est la somme des étapes de `typical`)."""
        return self.median

    def typical(self) -> list[tuple[str, str, float]]:
        """Passage type : la suite de gestes la plus fréquente, avec la durée médiane de chaque geste
        (la lecture avant le premier geste comptée dans le premier), ramenées pour que leur somme
        fasse `typical_s`."""
        shapes = Counter(self._shape(p)[0] for p in self.passages)
        shape = shapes.most_common(1)[0][0]
        durs: list[list[float]] = [[] for _ in shape]
        for p in self.passages:
            sig, j = self._shape(p)
            if sig != shape:
                continue
            times = [t for _, _, t in p.tokens]
            begins = [min(p.t0, times[0])] + times[1:]
            ends = times[1:] + [p.t1]
            each = [e - t for t, e in zip(begins, ends, strict=False)]
            if j is not None:  # la frappe se retire du geste qui la précède et devient une étape
                each[j] -= p.typed_s
                each.insert(j + 1, p.typed_s)
            for i, d in enumerate(each):
                durs[i].append(max(1.0, d))
        steps = []
        for i, (k, a) in enumerate(shape):
            if k == "k" and not a:
                typed = Counter()
                for p in self.passages:
                    typed.update(p.typed_by_app)
                a = typed.most_common(1)[0][0] if typed else self.name[-1]
            steps.append((k, a, statistics.median(durs[i]) if durs[i] else 0.0))
        total = sum(s for _, _, s in steps)
        if total > 0:
            f = self.typical_s / total
            steps = [(k, a, s * f) for k, a, s in steps]
        return steps


def trajets(data: Data) -> tuple[list[Trajet], list[Passage]]:
    """Trajets qui reviennent (les plus coûteux d'abord) et passages isolés.

    Calculés une fois par `Data` (sur tout l'audit : voir la note en tête du module)."""
    if data._trajets is None:
        data._trajets = _find_trajets(data)
    kept, loose = data._trajets
    return list(kept), list(loose)


def _find_trajets(data: Data) -> tuple[list[Trajet], list[Passage]]:
    groups: dict[tuple, list[Passage]] = defaultdict(list)
    for p in data.passages():
        groups[p.name].append(p)
    kept, loose = [], []
    for name, ps in groups.items():
        if len(ps) >= MIN_PASSAGES:
            kept.append(Trajet(name, ps))
        else:
            loose.extend(ps)
    kept.sort(key=lambda t: -t.seconds)
    return kept, loose


def recopied(data: Data) -> list[Passage]:
    """Passages qui comptent comme « recopié » : ceux des trajets qui reviennent."""
    kept, _ = trajets(data)
    return sorted((p for t in kept for p in t.passages), key=lambda p: p.t0)


# -- activité au fil du temps -------------------------------------------------------------


def active_seconds_by_hour(data: Data, day: date) -> list[float]:
    """Secondes actives par heure (0-23) pour un jour (au plus 3600 : les segments de premier plan
    ne se chevauchent pas, voir `_normalize_focus`)."""
    out = [0.0] * 24
    d0, d1 = _epoch(day), _epoch(day + timedelta(1))
    for f in data.focus_between(d0, d1):
        _spread(out, max(f["t0"], d0), min(f["t1"], d1), 3600, d0)
    return [min(3600.0, s) for s in out]


def _spread(bins: list[float], t0: float, t1: float, width: float, origin: float) -> None:
    t = t0
    while t < t1:
        i = int((t - origin) // width)
        edge = origin + (i + 1) * width
        chunk = min(t1, edge) - t
        if 0 <= i < len(bins):
            bins[i] += chunk
        t += max(chunk, 1e-6)


def minutes(passages: list[Passage], data: Data, day: date, h0: int, h1: int) -> list[dict]:
    """Une case par minute entre h0 et h1 : recopié, tapé, autre travail ou rien."""
    origin = _epoch(day) + h0 * 3600
    n = (h1 - h0) * 60
    rec = [0.0] * n
    typed = [0.0] * n
    rec_name: list[str] = [""] * n
    active = [0.0] * n
    app_at: list[Counter] = [Counter() for _ in range(n)]
    for p in passages:
        if p.day != day:
            continue
        before = rec[:]
        _spread(rec, p.t0, p.t1, 60, origin)
        for i in range(n):
            if rec[i] > before[i] and not rec_name[i]:
                rec_name[i] = " → ".join(p.name)
        for t0, t1, _ in p.typing:
            _spread(typed, t0, t1, 60, origin)
    for f in data.focus_between(origin, origin + n * 60):
        before = active[:]
        _spread(active, f["t0"], f["t1"], 60, origin)
        for i in range(n):
            if active[i] > before[i]:
                app_at[i][f["label"]] += active[i] - before[i]
    out = []
    for i in range(n):
        app = app_at[i].most_common(1)[0][0] if app_at[i] else ""
        if typed[i] >= 20:
            kind = "typed"
        elif rec[i] >= 20:
            kind = "rec"
        elif active[i] >= 5:
            kind = "work"
        else:
            kind = "none"
        out.append({"kind": kind, "app": app, "trajet": rec_name[i]})
    return out


def switches(data: Data, t0: float, t1: float) -> int:
    """Changements de logiciel entre t0 et t1."""
    i = max(1, bisect.bisect_left(data._starts, t0))
    j = bisect.bisect_left(data._starts, t1)
    f = data.focus
    return sum(1 for k in range(i, j) if f[k - 1]["label"] != f[k]["label"])


def app_time(data: Data, t0: float, t1: float) -> Counter:
    """Temps au premier plan de chaque logiciel entre t0 et t1."""
    acc: Counter = Counter()
    for f in data.focus_between(t0, t1):
        acc[f["label"]] += min(f["t1"], t1) - max(f["t0"], t0)
    return acc


def app_recopied_time(data: Data, passages: list[Passage], t0: float, t1: float) -> Counter:
    """Temps passé dans chaque logiciel pendant les passages, entre t0 et t1 (« Par logiciel »).

    Rapide sur un long audit : seuls les segments de premier plan de chaque passage sont lus."""
    spans = sorted((max(p.t0, t0), min(p.t1, t1)) for p in passages if p.t1 > t0 and p.t0 < t1)
    acc: Counter = Counter()
    merged: list[list[float]] = []
    for a, b in spans:  # des passages qui se chevauchent ne comptent qu'une fois
        if merged and a <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], b)
        else:
            merged.append([a, b])
    for a, b in merged:
        for f in data.focus_between(a, b):
            lo, hi = max(a, f["t0"]), min(b, f["t1"])
            if hi > lo:
                acc[f["label"]] += hi - lo
    return acc


# -- dates fixes ---------------------------------------------------------------------------


def fixed_dates(tr: list[Trajet], days: list[date]) -> list[dict]:
    """Ce qui revient à date fixe : chaque jour, à heure fixe, un jour de la semaine, en fin de mois."""
    out = []
    nd = len(days)
    for t in tr[:12]:
        per = Counter(p.day for p in t.passages)
        present = [d for d in days if per.get(d)]
        if nd >= 3 and len(present) >= max(3, round(0.8 * nd)):
            tod = sorted(
                datetime.fromtimestamp(p.t0).hour * 60 + datetime.fromtimestamp(p.t0).minute for p in t.passages
            )
            low = tod[len(tod) // 10]
            if low >= 15 * 60:
                h, m = divmod(low // 10 * 10, 60)
                out.append(
                    {
                        "rule": "Chaque jour, après %d h %02d" % (h, m) if m else "Chaque jour, après %d h" % h,
                        "trajet": t,
                        "per": per,
                    }
                )
            else:
                out.append({"rule": "Chaque jour", "trajet": t, "per": per})
            continue
        for wd in range(5):
            wdays = [d for d in days if d.weekday() == wd]
            if len(wdays) < 2:
                continue
            hits = [d for d in wdays if per.get(d)]
            others = sum(per[d] for d in present if d.weekday() != wd)
            if len(hits) == len(wdays) and others <= 0.1 * sum(per.values()):
                out.append({"rule": "Chaque " + JOURS[wd], "trajet": t, "per": per})
                break
        else:
            ends = [d for d in days if (d + timedelta(1)).month != d.month or (d + timedelta(3)).month != d.month]
            month_ends = {(d.year, d.month) for d in ends}
            if len(month_ends) >= 2:
                in_end = sum(per[d] for d in ends)
                if in_end >= 0.6 * sum(per.values()):
                    out.append({"rule": "Les derniers jours du mois", "trajet": t, "per": per})
    return out[:4]


# -- résumé des jours ------------------------------------------------------------------------


@dataclass
class DayStat:
    day: date
    rec_s: float
    typed_s: float
    passages: int
    by_hour: list[float]
    top_apps: list[str]
    note: str


def day_stats(data: Data, days: list[date]) -> list[DayStat]:
    rec = recopied(data)
    by_day: dict[date, list[Passage]] = defaultdict(list)
    for p in rec:
        by_day[p.day].append(p)
    out = []
    for d in days:
        ps = by_day.get(d, [])
        hours = [0.0] * 24
        for p in ps:
            _spread(hours, p.t0, p.t1, 3600, _epoch(d))
        apps = app_recopied_time(data, ps, _epoch(d), _epoch(d + timedelta(1)))
        out.append(
            DayStat(
                d,
                sum(p.dur for p in ps),
                sum(p.typed_s for p in ps),
                len(ps),
                hours,
                [a for a, _ in apps.most_common(3)],
                day_note(ps),
            )
        )
    return out


def day_note(ps: list[Passage]) -> str:
    if not ps:
        return "Aucun passage"
    names = Counter(p.name for p in ps)
    name, n = names.most_common(1)[0]
    hours = [datetime.fromtimestamp(p.t0).hour for p in ps if p.name == name]
    when = "le matin" if statistics.median(hours) < 12 else "l’après-midi"
    typed = sum(1 for p in ps if p.typed_s)
    text = "%s %s, surtout %s" % (plural(n, "passage"), " → ".join(name), when)
    if typed and typed >= len(ps) / 3:
        text += ", souvent retapés"
    return text


def moments(passages: list[Passage], day: date, limit: int = 5) -> list[dict]:
    """Les moments de la journée : les passages proches regroupés, décrits par leur trajet."""
    ps = [p for p in passages if p.day == day]
    groups: list[list[Passage]] = []
    for p in ps:
        if (
            groups
            and p.t0 - groups[-1][-1].t1 < 20 * 60
            and (p.name == groups[-1][-1].name or p.t0 - groups[-1][-1].t1 < 60)
        ):
            groups[-1].append(p)
        else:
            groups.append([p])
    out = []
    for g in groups:
        names = Counter(p.name for p in g)
        name, n = names.most_common(1)[0]
        typed = [p for p in g if p.typed_s]
        typed_apps = Counter()
        for p in typed:
            typed_apps.update(p.typed_by_app)
        if typed and sum(p.typed_s for p in typed) >= 0.5 * sum(p.dur for p in g) and typed_apps:
            what = plural(len(typed), "saisie tapée", "saisies tapées")
            text, kind = "%s dans %s" % (what, typed_apps.most_common(1)[0][0]), "typed"
        elif n == 1:
            text, kind = "Un passage %s" % " → ".join(name), "rec"
        else:
            text, kind = "%d passages %s" % (n, " → ".join(name)), "rec"
        out.append({"t0": g[0].t0, "t1": g[-1].t1, "text": text, "kind": kind, "weight": sum(p.dur for p in g)})
    out.sort(key=lambda m: -m["weight"])
    return sorted(out[:limit], key=lambda m: m["t0"])

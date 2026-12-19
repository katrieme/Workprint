"""Analyses pour l'audit : temps par outil, SaaS, rythmes, tâches répétitives, ressaisies."""

from __future__ import annotations

import bisect
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from datetime import time as dtime
from zoneinfo import ZoneInfo

from .db import Database
from .labeling import UNCATEGORIZED, Labeler

NOISE_CATEGORIES = {"Système"}
MERGE_GAP_S = 60  # deux segments de la même activité séparés de < 60 s fusionnent
CHAIN_GAP_S = 300  # au-delà de 5 min sans activité, une nouvelle séquence commence
MIN_STEP_S = 3  # les passages éclair (alt-tab) sont ignorés
MAX_PATTERN_SPAN_S = 900  # une tâche répétitive tient en 15 min
TRANSFER_WINDOW_S = 120  # copie puis changement d'application dans les 2 min = transfert


@dataclass
class Filters:
    date_from: date | None = None
    date_to: date | None = None
    department: str = ""
    agent_id: str = ""


@dataclass
class Step:
    agent: str
    t0: float
    t1: float
    label: str
    category: str
    clips: int = 0


class Dataset:
    """Données filtrées et étiquetées, prêtes à analyser."""

    def __init__(self, db: Database, tz: str, filters: Filters, min_group_size: int = 1):
        self.db = db
        self.tz = ZoneInfo(tz)
        self.filters = filters
        self.min_group_size = min_group_size
        self.labeler = Labeler(db.labels())

        agents = db.query("SELECT * FROM agents WHERE withdrawn_at IS NULL")
        self.agents = {a["agent_id"]: dict(a) for a in agents}
        for a in self.agents.values():
            a["name"] = a["display_name"] if a["mode"] == "named" and a["display_name"] else a["alias"]
        keep = [
            aid
            for aid, a in self.agents.items()
            if (not filters.department or a["department"] == filters.department)
            and (not filters.agent_id or aid == filters.agent_id)
        ]
        self.agent_ids = set(keep)

        t_from = self._epoch(filters.date_from) if filters.date_from else 0
        t_to = self._epoch(filters.date_to + timedelta(days=1)) if filters.date_to else 1e12
        self.t_from, self.t_to = t_from, t_to
        marks = ",".join("?" * len(keep)) or "''"
        params = (*keep, t_from, t_to)

        self.focus = []
        for r in db.query(
            f"SELECT * FROM focus WHERE agent_id IN ({marks}) AND t0 >= ? AND t0 < ? ORDER BY agent_id, t0", params
        ):
            label, category = self.labeler.activity(r["app"], r["app_name"], r["title"])
            self.focus.append({**dict(r), "label": label, "category": category})
        self.idle = [
            dict(r) for r in db.query(f"SELECT * FROM idle WHERE agent_id IN ({marks}) AND t0 >= ? AND t0 < ?", params)
        ]
        self.clips = [
            dict(r)
            for r in db.query(
                f"SELECT * FROM clips WHERE agent_id IN ({marks}) AND ts >= ? AND ts < ? ORDER BY agent_id, ts", params
            )
        ]
        self.clicks = [
            dict(r)
            for r in db.query(
                f"SELECT * FROM clicks WHERE agent_id IN ({marks}) AND ts >= ? AND ts < ? ORDER BY agent_id, ts", params
            )
        ]
        self.net = [
            dict(r) for r in db.query(f"SELECT * FROM net WHERE agent_id IN ({marks}) AND t0 >= ? AND t0 < ?", params)
        ]
        self._steps: dict[str, list[Step]] | None = None

    # -- utilitaires --------------------------------------------------------
    def _epoch(self, d: date) -> float:
        return datetime.combine(d, dtime.min, self.tz).timestamp()

    def local(self, ts: float) -> datetime:
        return datetime.fromtimestamp(ts, self.tz)

    def calendar_days(self) -> int:
        if getattr(self, "_calendar_days", None) is None:
            self._calendar_days = len({self.local(f["t0"]).date() for f in self.focus})
        return self._calendar_days

    def effective_min_days(self, wanted: int) -> int:
        """Sur un essai d'une seule journée, on n'exige pas 2 jours d'observation."""
        return max(1, min(wanted, self.calendar_days()))

    def agent_days(self) -> int:
        return len({(f["agent_id"], self.local(f["t0"]).date()) for f in self.focus})

    def steps(self) -> dict[str, list[Step]]:
        """Séquence d'activités par agent, nettoyée et fusionnée."""
        if self._steps is not None:
            return self._steps
        by_agent: dict[str, list[Step]] = defaultdict(list)
        for f in self.focus:
            if f["dur"] < MIN_STEP_S or f["category"] in NOISE_CATEGORIES:
                continue
            seq = by_agent[f["agent_id"]]
            if seq and seq[-1].label == f["label"] and f["t0"] - seq[-1].t1 < MERGE_GAP_S:
                seq[-1].t1 = max(seq[-1].t1, f["t1"])
            else:
                seq.append(Step(f["agent_id"], f["t0"], f["t1"], f["label"], f["category"]))
        clips_by_agent: dict[str, list[float]] = defaultdict(list)
        for c in self.clips:
            clips_by_agent[c["agent_id"]].append(c["ts"])
        for agent, seq in by_agent.items():
            ts_list = clips_by_agent.get(agent, [])
            for s in seq:
                lo = bisect.bisect_left(ts_list, s.t0)
                hi = bisect.bisect_right(ts_list, s.t1)
                s.clips = hi - lo
        self._steps = dict(by_agent)
        return self._steps


def _h(seconds: float) -> float:
    return round(seconds / 3600, 2)


# -- analyses -------------------------------------------------------------------


def activities(ds: Dataset) -> list[dict]:
    total = sum(f["dur"] for f in ds.focus) or 1
    acc: dict[str, dict] = {}
    for f in ds.focus:
        a = acc.setdefault(
            f["label"],
            {
                "label": f["label"],
                "category": f["category"],
                "seconds": 0.0,
                "agents": set(),
                "segments": 0,
                "apps": set(),
            },
        )
        a["seconds"] += f["dur"]
        a["agents"].add(f["agent_id"])
        a["segments"] += 1
        a["apps"].add(f["app"])
    days = max(ds.agent_days(), 1)
    out = []
    for a in acc.values():
        out.append(
            {
                "label": a["label"],
                "category": a["category"],
                "hours": _h(a["seconds"]),
                "share": round(100 * a["seconds"] / total, 1),
                "agents": len(a["agents"]),
                "segments": a["segments"],
                "apps": sorted(a["apps"]),
                "minutes_per_agent_day": round(a["seconds"] / 60 / days, 1),
            }
        )
    return sorted(out, key=lambda x: -x["hours"])


def categories(ds: Dataset) -> list[dict]:
    acc: Counter = Counter()
    for f in ds.focus:
        acc[f["category"]] += f["dur"]
    total = sum(acc.values()) or 1
    return [{"category": c, "hours": _h(s), "share": round(100 * s / total, 1)} for c, s in acc.most_common()]


def documents(ds: Dataset) -> list[dict]:
    acc: Counter = Counter()
    count: Counter = Counter()
    for f in ds.focus:
        if f["doc_ext"]:
            acc[f["doc_ext"]] += f["dur"]
            count[f["doc_ext"]] += 1
    return [{"ext": e, "hours": _h(s), "segments": count[e]} for e, s in acc.most_common()]


def domains(ds: Dataset, include_noise: bool = False) -> list[dict]:
    acc: dict[str, dict] = {}
    for n in ds.net:
        label, category, labeled, base = ds.labeler.domain(n["host"])
        if not include_noise and category in NOISE_CATEGORIES:
            continue
        key = label if labeled else base
        d = acc.setdefault(
            key,
            {
                "label": key,
                "category": category,
                "labeled": labeled,
                "domains": set(),
                "apps": Counter(),
                "agents": set(),
                "samples": 0,
                "lan": bool(n["lan"]),
                "days": set(),
            },
        )
        d["domains"].add(base)
        d["apps"][ds.labeler.app(n["app"])[0]] += n["samples"]
        d["agents"].add(n["agent_id"])
        d["samples"] += n["samples"]
        d["days"].add(ds.local(n["t0"]).date())
    out = []
    for d in acc.values():
        out.append(
            {
                "label": d["label"],
                "category": d["category"],
                "labeled": d["labeled"],
                "domains": sorted(d["domains"])[:8],
                "apps": [a for a, _ in d["apps"].most_common(4)],
                "agents": len(d["agents"]),
                "days": len(d["days"]),
                "samples": d["samples"],
                "lan": d["lan"],
            }
        )
    return sorted(out, key=lambda x: (-x["agents"], -x["samples"]))


def heatmap(ds: Dataset) -> dict:
    """Minutes actives par jour de semaine (0 = lundi) et par heure."""
    grid = [[0.0] * 24 for _ in range(7)]
    for f in ds.focus:
        t = f["t0"]
        while t < f["t1"]:
            lt = ds.local(t)
            next_hour = (lt.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)).timestamp()
            chunk = min(f["t1"], next_hour) - t
            grid[lt.weekday()][lt.hour] += chunk / 60
            t += max(chunk, 1)
    return {"grid": [[round(v, 1) for v in row] for row in grid]}


def daily(ds: Dataset) -> list[dict]:
    active: Counter = Counter()
    idle: Counter = Counter()
    agents: dict = defaultdict(set)
    for f in ds.focus:
        d = ds.local(f["t0"]).date().isoformat()
        active[d] += f["dur"]
        agents[d].add(f["agent_id"])
    for i in ds.idle:
        idle[ds.local(i["t0"]).date().isoformat()] += i["dur"]
    return [
        {"date": d, "active_hours": _h(active[d]), "idle_hours": _h(idle[d]), "agents": len(agents[d])}
        for d in sorted(set(active) | set(idle))
    ]


def patterns(ds: Dataset, min_occurrences: int = 4, min_days: int = 2, limit: int = 60) -> list[dict]:
    """Séquences d'activités qui se répètent (n-grammes de 2 à 4 étapes)."""
    found: dict[tuple, dict] = {}
    for agent, seq in ds.steps().items():
        chains, cur = [], []
        for s in seq:
            if cur and s.t0 - cur[-1].t1 > CHAIN_GAP_S:
                chains.append(cur)
                cur = []
            cur.append(s)
        if cur:
            chains.append(cur)
        for chain in chains:
            for n in (2, 3, 4):
                for i in range(len(chain) - n + 1):
                    window = chain[i : i + n]
                    span = window[-1].t1 - window[0].t0
                    if span > MAX_PATTERN_SPAN_S:
                        continue
                    key = tuple(s.label for s in window)
                    if len(set(key)) < 2:
                        continue
                    p = found.setdefault(
                        key,
                        {
                            "durations": [],
                            "agents": set(),
                            "days": set(),
                            "clips": 0,
                            "categories": [s.category for s in window],
                            "intervals": [],
                        },
                    )
                    p["durations"].append(span)
                    p["intervals"].append((agent, window[0].t0, window[-1].t1))
                    p["agents"].add(agent)
                    p["days"].add((agent, ds.local(window[0].t0).date()))
                    p["clips"] += sum(s.clips for s in window)

    out = []
    for key, p in found.items():
        occ = len(p["durations"])
        if occ < min_occurrences or len({d for _, d in p["days"]}) < ds.effective_min_days(min_days):
            continue
        median = statistics.median(p["durations"])
        agent_days = len(p["days"])
        kind = "aller-retour" if len(key) >= 3 and key[0] == key[-1] else "enchaînement"
        clips_per = p["clips"] / occ
        out.append(
            {
                "steps": list(key),
                "categories": p["categories"],
                "kind": kind,
                "occurrences": occ,
                "agents": len(p["agents"]),
                "agent_days": agent_days,
                "per_agent_day": round(occ / agent_days, 1),
                "median_minutes": round(median / 60, 1),
                "total_hours": _h(sum(p["durations"])),
                "copies_per_occurrence": round(clips_per, 1),
                "manual_rekeying": clips_per >= 1,
                "_intervals": p["intervals"],
            }
        )
    # on retire les sous-séquences entièrement expliquées par une séquence plus longue
    out.sort(key=lambda x: (-x["total_hours"], -len(x["steps"])))
    kept: list[dict] = []
    for p in out:
        dominated = any(
            len(k["steps"]) > len(p["steps"])
            and _contains(k["steps"], p["steps"])
            and k["occurrences"] >= 0.8 * p["occurrences"]
            for k in kept
        )
        if not dominated:
            kept.append(p)
    for p in kept:
        # score d'automatisation : temps consommé x régularité x indice de ressaisie
        p["automation_score"] = round(
            p["total_hours"]
            * (1 + min(p["per_agent_day"], 10) / 10)
            * (1.5 if p["manual_rekeying"] else 1.0)
            * (1 + 0.2 * (p["agents"] - 1)),
            2,
        )
    kept.sort(key=lambda x: -x["automation_score"])
    kept = kept[:limit]
    # part réelle du temps couverte par ces tâches (union des intervalles, sans double compte)
    ds.repetitive_seconds = _union_seconds(i for p in kept for i in p["_intervals"])
    ds.rekeying_seconds = _union_seconds(i for p in kept if p["manual_rekeying"] for i in p["_intervals"])
    for p in kept:
        del p["_intervals"]
    return kept


def _union_seconds(intervals) -> float:
    by_agent: dict[str, list[tuple[float, float]]] = defaultdict(list)
    for agent, t0, t1 in intervals:
        by_agent[agent].append((t0, t1))
    total = 0.0
    for spans in by_agent.values():
        spans.sort()
        cur0, cur1 = spans[0]
        for t0, t1 in spans[1:]:
            if t0 > cur1:
                total += cur1 - cur0
                cur0, cur1 = t0, t1
            else:
                cur1 = max(cur1, t1)
        total += cur1 - cur0
    return total


def _contains(longer: list, shorter: list) -> bool:
    n = len(shorter)
    return any(longer[i : i + n] == shorter for i in range(len(longer) - n + 1))


def transfers(ds: Dataset, limit: int = 40) -> list[dict]:
    """Copie dans A puis passage à B peu après : indice de ressaisie / copier-coller entre outils."""
    acc: dict[tuple[str, str], dict] = {}
    steps = ds.steps()
    for agent, seq in steps.items():
        starts = [s.t0 for s in seq]
        clip_ts = [c["ts"] for c in ds.clips if c["agent_id"] == agent]
        for ts in clip_ts:
            i = bisect.bisect_right(starts, ts) - 1
            if i < 0 or i >= len(seq) or seq[i].t1 + MERGE_GAP_S < ts:
                continue
            src = seq[i]
            for j in range(i + 1, len(seq)):
                if seq[j].t0 - ts > TRANSFER_WINDOW_S:
                    break
                if seq[j].label != src.label:
                    a = acc.setdefault((src.label, seq[j].label), {"count": 0, "agents": set(), "days": set()})
                    a["count"] += 1
                    a["agents"].add(agent)
                    a["days"].add((agent, ds.local(ts).date()))
                    break
    out = [
        {
            "source": s,
            "target": t,
            "count": a["count"],
            "agents": len(a["agents"]),
            "per_agent_day": round(a["count"] / max(len(a["days"]), 1), 1),
        }
        for (s, t), a in acc.items()
    ]
    return sorted(out, key=lambda x: -x["count"])[:limit]


CLICK_CHAIN_GAP_S = 90  # au-delà de 90 s entre deux clics, une nouvelle suite d'actions commence


def _labeled_clicks(ds: Dataset) -> dict[str, list[tuple[float, str, str]]]:
    """Clics par agent : (ts, activité, action lisible), l'activité venant du segment en cours."""
    steps = ds.steps()
    out: dict[str, list[tuple[float, str, str]]] = defaultdict(list)
    starts_cache: dict[str, list[float]] = {}
    for c in ds.clicks:
        agent = c["agent_id"]
        seq = steps.get(agent, [])
        starts = starts_cache.setdefault(agent, [s.t0 for s in seq])
        i = bisect.bisect_right(starts, c["ts"]) - 1
        if 0 <= i < len(seq) and seq[i].t1 + 5 >= c["ts"]:
            activity = seq[i].label
        else:
            activity = ds.labeler.app(c["app"])[0]
        action = f"{c['control']} « {c['name']} »" if c["name"] else c["control"]
        out[agent].append((c["ts"], activity, action))
    return out


def click_actions(ds: Dataset, limit: int = 60) -> list[dict]:
    """Actions d'interface les plus fréquentes (ex. Sage : Bouton « Valider »)."""
    acc: dict[tuple[str, str], dict] = {}
    for agent, clicks in _labeled_clicks(ds).items():
        for ts, activity, action in clicks:
            a = acc.setdefault((activity, action), {"count": 0, "agents": set(), "days": set()})
            a["count"] += 1
            a["agents"].add(agent)
            a["days"].add((agent, ds.local(ts).date()))
    out = [
        {
            "activity": act,
            "action": action,
            "count": a["count"],
            "agents": len(a["agents"]),
            "per_agent_day": round(a["count"] / max(len(a["days"]), 1), 1),
        }
        for (act, action), a in acc.items()
    ]
    return sorted(out, key=lambda x: -x["count"])[:limit]


def click_sequences(ds: Dataset, min_occurrences: int = 5, min_days: int = 2, limit: int = 40) -> list[dict]:
    """Suites de 3 à 6 clics identiques qui se répètent : procédures manuelles à automatiser."""
    found: dict[tuple, dict] = {}
    for agent, clicks in _labeled_clicks(ds).items():
        chains, cur = [], []
        for item in clicks:
            if cur and item[0] - cur[-1][0] > CLICK_CHAIN_GAP_S:
                chains.append(cur)
                cur = []
            cur.append(item)
        if cur:
            chains.append(cur)
        for chain in chains:
            for n in range(3, 7):
                for i in range(len(chain) - n + 1):
                    window = chain[i : i + n]
                    key = tuple(f"{a} : {b}" for _, a, b in window)
                    if len(set(key)) < 2:
                        continue
                    p = found.setdefault(key, {"durations": [], "agents": set(), "days": set()})
                    p["durations"].append(window[-1][0] - window[0][0])
                    p["agents"].add(agent)
                    p["days"].add((agent, ds.local(window[0][0]).date()))
    out = []
    for key, p in found.items():
        occ = len(p["durations"])
        if occ < min_occurrences or len({d for _, d in p["days"]}) < ds.effective_min_days(min_days):
            continue
        out.append(
            {
                "steps": list(key),
                "occurrences": occ,
                "agents": len(p["agents"]),
                "per_agent_day": round(occ / len(p["days"]), 1),
                "median_seconds": round(statistics.median(p["durations"])),
                "total_hours": _h(sum(p["durations"])),
            }
        )
    out.sort(key=lambda x: (-x["occurrences"] * len(x["steps"]), -len(x["steps"])))
    kept: list[dict] = []
    for p in out:
        s = p["steps"]
        # même procédure vue par une fenêtre décalée ou plus courte : on ne garde que la première
        redundant = any(
            k["occurrences"] >= 0.8 * p["occurrences"]
            and (_contains(k["steps"], s) or _contains(k["steps"], s[1:]) or _contains(k["steps"], s[:-1]))
            for k in kept
        )
        if not redundant:
            kept.append(p)
    return kept[:limit]


def people(ds: Dataset) -> list[dict]:
    acc: dict[str, dict] = {}
    for aid in ds.agent_ids:
        acc[aid] = {"seconds": 0.0, "idle": 0.0, "switches": 0, "copies": 0, "days": set(), "top": Counter()}
    for f in ds.focus:
        a = acc[f["agent_id"]]
        a["seconds"] += f["dur"]
        a["days"].add(ds.local(f["t0"]).date())
        a["top"][f["label"]] += f["dur"]
    for i in ds.idle:
        acc[i["agent_id"]]["idle"] += i["dur"]
    for agent, seq in ds.steps().items():
        acc[agent]["switches"] = max(len(seq) - 1, 0)
    for c in ds.clips:
        acc[c["agent_id"]]["copies"] += 1
    out = []
    for aid, a in acc.items():
        ag = ds.agents[aid]
        hours = a["seconds"] / 3600
        days = max(len(a["days"]), 1)
        out.append(
            {
                "agent_id": aid,
                "name": ag["name"],
                "alias": ag["alias"],
                "mode": ag["mode"],
                "department": ag["department"],
                "machine": ag.get("machine") or "",
                "last_seen": ag["last_seen"],
                "consent_at": ag["consent_at"],
                "agent_version": ag["agent_version"],
                "days": len(a["days"]),
                "active_hours": round(hours, 1),
                "hours_per_day": round(hours / days, 1),
                "idle_hours": _h(a["idle"]),
                "switches_per_hour": round(a["switches"] / hours, 1) if hours else 0,
                "copies_per_day": round(a["copies"] / days, 1),
                "top_activities": [k for k, _ in a["top"].most_common(3)],
            }
        )
    return sorted(out, key=lambda x: (x["department"], x["name"]))


def departments(ds: Dataset) -> list[dict]:
    acc: dict[str, dict] = {}
    for f in ds.focus:
        dept = ds.agents[f["agent_id"]]["department"] or "Sans service"
        d = acc.setdefault(dept, {"agents": set(), "seconds": 0.0, "top": Counter()})
        d["agents"].add(f["agent_id"])
        d["seconds"] += f["dur"]
        d["top"][f["label"]] += f["dur"]
    out, others = [], {"agents": set(), "seconds": 0.0, "top": Counter()}
    for dept, d in acc.items():
        if len(d["agents"]) < ds.min_group_size:
            others["agents"] |= d["agents"]
            others["seconds"] += d["seconds"]
            others["top"].update(d["top"])
            continue
        out.append(
            {
                "department": dept,
                "agents": len(d["agents"]),
                "hours": _h(d["seconds"]),
                "top": [{"label": k, "hours": _h(v)} for k, v in d["top"].most_common(5)],
            }
        )
    if others["agents"]:
        out.append(
            {
                "department": f"Autres (groupes < {ds.min_group_size} pers.)",
                "agents": len(others["agents"]),
                "hours": _h(others["seconds"]),
                "top": [{"label": k, "hours": _h(v)} for k, v in others["top"].most_common(5)],
            }
        )
    return sorted(out, key=lambda x: -x["hours"])


def unlabeled(ds: Dataset) -> dict:
    apps: dict[str, dict] = {}
    for f in ds.focus:
        _, _, labeled = ds.labeler.app(f["app"], f["app_name"])
        if labeled:
            continue
        a = apps.setdefault(
            f["app"], {"key": f["app"], "app_name": f["app_name"], "seconds": 0.0, "agents": set(), "sample_titles": []}
        )
        a["seconds"] += f["dur"]
        a["agents"].add(f["agent_id"])
        if f["title"] and len(a["sample_titles"]) < 3 and f["title"] not in a["sample_titles"]:
            a["sample_titles"].append(f["title"])
    doms: dict[str, dict] = {}
    for n in ds.net:
        label, _, labeled, base = ds.labeler.domain(n["host"])
        if labeled:
            continue
        d = doms.setdefault(base, {"key": base, "samples": 0, "agents": set(), "apps": set(), "lan": bool(n["lan"])})
        d["samples"] += n["samples"]
        d["agents"].add(n["agent_id"])
        d["apps"].add(n["app"])
    return {
        "apps": sorted(
            (
                {
                    "key": a["key"],
                    "app_name": a["app_name"],
                    "hours": _h(a["seconds"]),
                    "agents": len(a["agents"]),
                    "sample_titles": a["sample_titles"],
                }
                for a in apps.values()
            ),
            key=lambda x: -x["hours"],
        )[:200],
        "domains": sorted(
            (
                {
                    "key": d["key"],
                    "samples": d["samples"],
                    "agents": len(d["agents"]),
                    "apps": sorted(d["apps"])[:5],
                    "lan": d["lan"],
                }
                for d in doms.values()
            ),
            key=lambda x: (-x["agents"], -x["samples"]),
        )[:200],
    }


def _hourly_profile(ds: Dataset, agent_days: int) -> list[float]:
    """Minutes actives moyennes par heure de la journée, par jour-poste."""
    grid = heatmap(ds)["grid"]
    return [round(sum(row[h] for row in grid) / max(agent_days, 1), 1) for h in range(24)]


def overview(ds: Dataset) -> dict:
    active = sum(f["dur"] for f in ds.focus)
    idle = sum(i["dur"] for i in ds.idle)
    agent_days = ds.agent_days()
    steps = ds.steps()
    switches = sum(max(len(s) - 1, 0) for s in steps.values())
    saas = {d["label"] for d in domains(ds) if d["category"] not in NOISE_CATEGORIES | {UNCATEGORIZED} and not d["lan"]}
    pats = patterns(ds)
    trans = transfers(ds)
    acts = activities(ds)
    return {
        "agents_registered": len(ds.agents),
        "agents_active": len({f["agent_id"] for f in ds.focus}),
        "agent_days": agent_days,
        "active_hours": _h(active),
        "idle_hours": _h(idle),
        "hours_per_agent_day": round(active / 3600 / agent_days, 1) if agent_days else 0,
        "distinct_activities": len(acts),
        "distinct_saas": len(saas),
        "switches_per_hour": round(switches / (active / 3600), 1) if active else 0,
        "copies_per_agent_day": round(len(ds.clips) / agent_days, 1) if agent_days else 0,
        "repetitive_share": round(100 * getattr(ds, "repetitive_seconds", 0) / active, 1) if active else 0,
        "rekeying_share": round(100 * getattr(ds, "rekeying_seconds", 0) / active, 1) if active else 0,
        "rekeying_hours": _h(getattr(ds, "rekeying_seconds", 0)),
        "hourly": _hourly_profile(ds, agent_days),
        "repetitive_patterns": len(pats),
        "rekeying_patterns": sum(1 for p in pats if p["manual_rekeying"]),
        "clicks_per_agent_day": round(len(ds.clicks) / agent_days, 1) if agent_days else 0,
        "rekeying_transfers": sum(t["count"] for t in trans),
        "categories": categories(ds),
        "top_activities": acts[:10],
        "top_patterns": pats[:5],
        "top_rekeying": next((p for p in pats if p["manual_rekeying"]), None),
        "top_transfers": trans[:8],
        "daily": daily(ds),
        "period": {
            "from": ds.local(min(f["t0"] for f in ds.focus)).date().isoformat() if ds.focus else None,
            "to": ds.local(max(f["t0"] for f in ds.focus)).date().isoformat() if ds.focus else None,
        },
    }

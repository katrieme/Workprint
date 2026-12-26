"""Vue d'ensemble, Données, et les morceaux partagés avec le rapport imprimable."""

from __future__ import annotations

import bisect
import csv
import io
import json
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from . import analytics as A
from . import icons_svg as S
from .pages import BLUE, Ctx, empty, not_started
from .ui import NB, chain, dur, esc, hd, ic, lead, num, page, plural

STEP_COLORS = ["#0A68DC", "#4C93EC", "#9DC0EE", "#BCD3F3"]
VERB = {"c": "Copie dans", "p": "Colle dans", "k": "Tape dans", "n": "Lit ou cherche dans"}
TOP = 10  # trajets détaillés dans Vue d'ensemble et le rapport complet


# -- colonnes du temps (jours, ou semaines pour un long audit) ------------------------------


def columns(ctx: Ctx) -> list[tuple[str, str, list[date]]]:
    """(lettre, numéro, jours) : un jour par colonne jusqu'à 20 jours, sinon une semaine."""
    days = ctx.audit.days
    if len(days) <= 20:
        return [("LMMJVSD"[d.weekday()], str(d.day), [d]) for d in days]
    weeks: dict[tuple, list[date]] = defaultdict(list)
    for d in days:
        weeks[d.isocalendar()[:2]].append(d)
    return [("S", str(i + 1), ds) for i, ds in enumerate(weeks.values())]


# -- un trajet en détail ------------------------------------------------------------------------


def step_bar(t: A.Trajet) -> tuple[str, str, float]:
    steps = t.typical()
    apps = list(t.name)
    bar, items = [], []
    for i, (k, a, sec) in enumerate(steps):
        color = "#F2B48C" if k == "k" else STEP_COLORS[min(apps.index(a) if a in apps else 0, 3)]
        bar.append('<i style="flex:%d;background:%s"></i>' % (max(1, round(sec)), color))
        items.append(
            '<li%s><span class="zq-sn">%d</span>%s<span>%s %s</span><span class="zq-sd">%s</span></li>'
            % (' class="zq-or"' if k == "k" else "", i + 1, ic(a, 16), VERB[k], esc(a), dur(sec))
        )
    # durée d'un passage type : la médiane, à laquelle les étapes s'additionnent exactement
    total = getattr(t, "typical_s", None) or sum(s for _, _, s in steps)
    return "".join(bar), "".join(items), total


def when_text(counts: list[int], h0: int) -> str:
    if not any(counts):
        return ""
    order = sorted(range(len(counts)), key=lambda i: -counts[i])
    a = order[0]
    second = next((i for i in order[1:] if abs(i - a) >= 3 and counts[i] >= 0.6 * counts[a]), None)
    if second is None:
        return "Surtout vers %d%sh." % (h0 + a, NB)
    first, then = sorted([a, second])
    part = "Le matin" if h0 + first < 12 else "Vers %d%sh" % (h0 + first, NB)
    return "%s, puis vers %d%sh." % (part, h0 + then, NB)


def trajet_cards(ctx: Ctx, t: A.Trajet, hx: str = "h3") -> str:
    bar, items, total = step_bar(t)
    h0, h1 = ctx.h0, ctx.h1
    hours = Counter(datetime.fromtimestamp(p.t0).hour for p in t.passages)
    counts = [hours.get(h, 0) for h in range(h0, h1)]
    mx = max(counts) or 1
    hb = "".join(
        '<i style="height:%d%%;background:%s" title="%d%sh"></i>'
        % (max(4, round(100 * c / mx)), BLUE if c == mx else "#9DC0EE", h0 + i, NB)
        for i, c in enumerate(counts)
    )
    said = ", ".join("%d%sh%s: %d" % (h0 + i, NB, NB, c) for i, c in enumerate(counts) if c)
    noon = 100 * (12 - h0) / (h1 - h0)
    durs = sorted(p.dur for p in t.passages)
    lo, hi = durs[len(durs) // 10], durs[min(len(durs) - 1, len(durs) * 9 // 10)]
    acc = []
    if t.typed:
        acc.append(
            '<li><b class="zq-or">%s</b> %s sur %s avec une saisie à la main.</li>'
            % (num(t.typed), "passage" if t.typed < 2 else "passages", num(t.n))
        )
    else:
        acc.append("<li>Tout est copié-collé, rien n’est tapé.</li>")
    acc.append(
        "<li><b>%s</b> %s juste après un collage.</li>"
        % (num(t.corrections), "correction" if t.corrections == 1 else "corrections")
        if t.corrections
        else "<li>Aucune correction après coup.</li>"
    )
    if hi - lo >= 10:
        acc.append("<li>Entre <b>%s</b> et <b>%s</b> selon les passages.</li>" % (dur(lo), dur(hi)))
    return (
        '<div class="zq-pc" role="cell"><%(h)s class="zq-k hx">Un passage type · %(typ)s</%(h)s><div class="zq-sb" aria-hidden="true">%(bar)s</div><ol class="zq-stp">%(items)s</ol></div>'
        '<div class="zq-pc" role="cell"><%(h)s class="zq-k hx">À quelle heure</%(h)s><div class="zq-hb" role="img" aria-label="Passages par heure%(nb)s: %(said)s">%(hb)s</div>'
        '<div class="zq-hx" aria-hidden="true"><span style="left:0">%(h0)d%(nb)sh</span>'
        '<span style="left:%(noon).0f%%;transform:translateX(-50%%)">12%(nb)sh</span><span style="right:0">%(h1)d%(nb)sh</span></div><p class="zq-ws">%(when)s</p></div>'
        '<div class="zq-pc" role="cell"><%(h)s class="zq-k hx">Ce qui accroche</%(h)s><ul class="zq-ac">%(acc)s</ul></div>'
    ) % {
        "h": hx,
        "typ": dur(total),
        "bar": bar,
        "items": items,
        "nb": NB,
        "said": esc(said),
        "hb": hb,
        "h0": h0,
        "noon": noon,
        "h1": h1,
        "when": when_text(counts, h0),
        "acc": "".join(acc),
    }


def tools(data: A.Data, kept: list[A.Trajet]) -> tuple[list, list]:
    """« Par logiciel » : le temps réellement passé dans chaque logiciel pendant les passages (la somme
    ne dépasse jamais le total recopié) et le nombre de trajets où il apparaît. « Par passage d'un
    logiciel à l'autre » : le temps des trajets qui font ce passage."""
    passages = [p for t in kept for p in t.passages]
    by_app = A.app_recopied_time(data, passages, 0, float("inf")) if passages else Counter()
    n_app: Counter = Counter()
    by_pair: dict[tuple, float] = defaultdict(float)
    for t in kept:
        for a in dict.fromkeys(t.name):
            n_app[a] += 1
        for pair in dict.fromkeys(zip(t.name, t.name[1:], strict=False)):
            by_pair[pair] += t.seconds
    apps = sorted(((a, s, n_app[a]) for a, s in by_app.items() if s > 0), key=lambda x: -x[1])
    pairs = sorted(by_pair.items(), key=lambda x: -x[1])
    return apps, pairs


def fixed_rows(ctx: Ctx, kept: list[A.Trajet]) -> list[dict]:
    rows = []
    cols = columns(ctx)
    measured = ctx.measured
    # la moyenne ne compte que les jours entiers : ni aujourd'hui en cours, ni un jour arrêté en route
    partial = {ctx.partial_day()} | ({ctx.today} if ctx.in_progress else set())
    whole = [d for d in measured if d not in partial]
    for f in A.fixed_dates(kept, measured):
        t, per = f["trajet"], f["per"]
        vals = [sum(per.get(d, 0) for d in ds) for _, _, ds in cols]
        mx = max(vals) or 1
        cells = []
        for (_, _, ds), v in zip(cols, vals, strict=False):
            if ds[0] > ctx.today:
                cells.append('<i style="background:transparent;box-shadow:inset 0 0 0 1px #ECEEF2"></i>')
            else:
                cells.append(
                    '<i style="background:rgba(10,104,220,%.2f)"></i>' % (0.12 + 0.88 * v / mx)
                    if v
                    else '<i style="background:#EEF0F4"></i>'
                )
        hit = [d for d in whole if per.get(d)] or [d for d in measured if per.get(d)]
        per_day = int(sum(per.get(d, 0) for d in hit) / (len(hit) or 1) + 0.5)  # arrondi « au plus proche »
        if f["rule"].startswith("Chaque jour, après"):
            text = "%s par jour, toujours en fin de journée" % plural(per_day, "fois", "fois")
        elif f["rule"] == "Chaque jour":
            text = "%s par jour en moyenne" % plural(per_day, "fois", "fois")
        else:
            text = "%s ce jour-là, en moyenne" % plural(per_day, "fois", "fois")
        rows.append({"rule": f["rule"], "trajet": t, "cells": "".join(cells), "text": text})
    return rows


def _month_end(d: date) -> bool:
    """Un des derniers jours ouvrés du mois (même règle que `analytics.fixed_dates`)."""
    return (d + timedelta(1)).month != d.month or (d + timedelta(3)).month != d.month


def month_end_note(ctx: Ctx, rules: list[str]) -> str | None:
    """Texte de la ligne « Chaque semaine, fin de mois » quand on ne peut pas encore conclure.

    Rien sur un audit trop court pour voir une semaine ou un mois revenir, ni quand une règle
    de ce genre a déjà été trouvée.
    """
    n, m = len(ctx.measured), len(ctx.audit.days)
    weekly = any(r.startswith("Chaque ") and not r.startswith("Chaque jour") for r in rules)
    monthly = "Les derniers jours du mois" in rules
    if m < 20 or weekly or monthly:
        return None
    month_ends = {(d.year, d.month) for d in ctx.measured if _month_end(d)}
    if len(month_ends) >= 2:
        return None
    return (
        "Pas encore visible%s: %s sur %d." % (NB, plural(n, "jour mesuré", "jours mesurés"), m)
        if n < m
        else "Pas visible sur un audit de %s." % plural(m, "jour")
    )


# ===================================================================== Vue d'ensemble


def overview_page(ctx: Ctx) -> str:
    kept, _ = ctx.trajets()
    measured = ctx.measured
    if not measured:
        return empty(ctx, "overview", "overview", "Vue d’ensemble", not_started(ctx))
    total = sum(t.seconds for t in kept)
    grey = "sur %d." % len(ctx.audit.days) if len(measured) < len(ctx.audit.days) else "."
    head = lead(hd(total), "recopiées à la main, en %s" % plural(len(measured), "jour"), grey)
    if not kept:
        body = (
            head
            + '<p class="wp-empty">Aucun trajet ne revient encore trois fois. Reviens après quelques heures de travail.</p>'
        )
        return page("Vue d’ensemble", "overview", "overview", body, banner=ctx.banner(), footer=ctx.footer())
    top = kept[:TOP]
    mx = top[0].seconds
    cols = columns(ctx)
    # le menu filtre les lignes affichées : il compte donc parmi elles (les 10 premiers trajets)
    app_n = Counter(a for t in top for a in dict.fromkeys(t.name))
    among = '<p class="zq-mnh">Parmi les %d premiers trajets</p>' % len(top) if len(kept) > len(top) else ""
    menu = (
        among
        + '<button type="button" data-tool="" class="on" aria-pressed="true"><span class="zq-ap"><span>Tous les outils</span></span></button>'
        + "".join(
            '<button type="button" data-tool="%s" aria-pressed="false"><span class="zq-ap">%s<span>%s</span></span><span class="zq-mu">%s</span></button>'
            % (esc(a), ic(a), esc(a), plural(n, "trajet"))
            for a, n in app_n.most_common()
        )
    )
    chips = (
        '<div class="zq-chips" role="group" aria-label="Filtrer les trajets"><button type="button" data-f="all" class="on" aria-pressed="true">Tout</button>'
        '<button type="button" data-f="typ" aria-pressed="false">Tapé à la main</button><button type="button" data-f="cor" aria-pressed="false">Avec corrections</button>'
        '<div class="zq-tw"><button type="button" class="zq-tool" aria-haspopup="true" aria-expanded="false" aria-controls="zq-menu"><span class="zq-ap"><span class="zq-tic"></span><span class="zq-tl">Outil</span>%s</span></button>'
        '<div class="zq-mn" id="zq-menu" role="group" aria-label="Outils">%s</div></div></div>'
    ) % (S.MENU_CHEV, menu)
    rows = []
    for i, t in enumerate(top):
        dur_by_day: dict[date, float] = defaultdict(float)
        for p in t.passages:
            dur_by_day[p.day] += p.dur
        vals = [sum(dur_by_day.get(d, 0) for d in ds) for _, _, ds in cols if ds[0] <= ctx.today]
        vmax = max(vals) or 1
        n = max(1, len(vals))
        w = (128 - 2 * (n - 1)) / n
        bars = "".join(
            '<rect x="%.1f" y="%.1f" width="%.1f" height="%.1f" rx="1" fill="#0A68DC" fill-opacity="%s"></rect>'
            % (j * (w + 2), 28 - max(0.8, 28 * v / vmax), w, max(0.8, 28 * v / vmax), ".95" if v == vmax else ".4")
            for j, v in enumerate(vals)
        )
        typed = (
            '<span class="zq-or">%s</span>' % plural(t.typed, "avec saisie", "avec saisie")
            if t.typed
            else '<span class="zq-mu">Rien de tapé</span>'
        )
        corr = (
            "<span>%s</span>" % plural(t.corrections, "correction")
            if t.corrections
            else '<span><span class="zq-mu">Aucune correction</span></span>'
        )
        route = " → ".join(t.name)
        rows.append(
            '<div class="zq-rw%s" role="row" data-i="%d" data-typ="%d" data-cor="%d" data-tools="%s"><span class="zq-rk" role="cell">%d</span><span class="zq-tj" role="cell">%s</span>'
            '<span class="zq-tm" role="cell"><b>%s</b><i aria-hidden="true"><u style="width:%.1f%%"></u></i></span><span class="zq-fq" role="cell">%s<span>%s le passage</span></span>'
            '<span class="zq-fq" role="cell">%s%s</span><span class="zq-sp" role="cell"><svg width="128" height="28" viewBox="0 0 128 28" aria-hidden="true" style="display:block">%s</svg></span>'
            '<span class="zq-cv" role="cell"><button type="button" aria-expanded="%s" aria-controls="zq-p%d" aria-label="Détail du trajet %s">%s</button></span></div>'
            '<div class="zq-px%s" role="row" id="zq-p%d" data-p="%d">%s</div>'
            % (
                " open" if i == 0 else "",
                i,
                1 if t.typed else 0,
                1 if t.corrections else 0,
                esc("|".join(dict.fromkeys(t.name))),
                i + 1,
                chain(t.name),
                hd(t.seconds),
                100 * t.seconds / mx,
                plural(t.n, "fois", "fois"),
                dur(t.median),
                typed,
                corr,
                bars,
                "true" if i == 0 else "false",
                i,
                esc(route),
                S.CHEV,
                " open" if i == 0 else "",
                i,
                i,
                trajet_cards(ctx, t),
            )
        )
    table = (
        '<section class="zq-sc"><div class="zq-sh"><h2>Ce qui coûte le plus de temps</h2>%s</div><div class="zq-cd" role="table" aria-label="Ce qui coûte le plus de temps">'
        '<div class="zq-hd" role="row"><span role="columnheader"><span class="vh">Rang</span></span><span role="columnheader">Trajet</span><span role="columnheader">Temps</span>'
        '<span role="columnheader">Fréquence</span><span role="columnheader">À la main</span><span role="columnheader">%s</span><span role="columnheader"><span class="vh">Détail</span></span></div>'
        '%s</div><p class="zq-none" hidden>Aucun trajet ne correspond à ce filtre.</p><p class="vh" role="status" aria-live="polite" id="zq-count"></p></section>'
    ) % (chips, "Une barre par jour" if len(ctx.audit.days) <= 20 else "Une barre par semaine", "".join(rows))

    apps, pairs = tools(ctx.data, kept)
    amx = apps[0][1] if apps else 1
    arows = "".join(
        '<div class="zq-tr%s"><span class="zq-ap">%s<span>%s</span></span><i aria-hidden="true"><u style="width:%.1f%%"></u></i><b>%s</b><span class="zq-mu">%s</span></div>'
        % (" zq-x" if j == 0 else "", ic(a), esc(a), 100 * s / amx, hd(s), plural(n, "trajet"))
        for j, (a, s, n) in enumerate(apps[:8])
    )
    pmx = pairs[0][1] if pairs else 1
    prows = "".join(
        '<div class="zq-tr"><span class="zq-ap">%s</span><i aria-hidden="true"><u style="width:%.1f%%"></u></i><b>%s</b></div>'
        % (chain(p), 100 * s / pmx, hd(s))
        for p, s in pairs[:8]
    )
    tools_s = (
        '<section class="zq-sc"><div class="zq-sh"><h2>Les outils en cause</h2></div><div class="zq-two"><div class="zq-cd zq-pad"><h3 class="zq-k hx">Par outil</h3>%s</div>'
        '<div class="zq-cd zq-pad"><h3 class="zq-k hx">Par passage d’un outil à l’autre</h3>%s</div></div></section>'
    ) % (arows, prows)

    axis = "".join("<span>%s<b>%s</b></span>" % (a, b) for a, b, _ in cols)
    frows = fixed_rows(ctx, kept)
    frs = "".join(
        '<div class="zq-rr"><span class="zq-rl">%s<span class="zq-rl2">%s</span></span><span>%s</span><div class="zq-st" aria-hidden="true" style="grid-template-columns:repeat(%d,1fr)">%s</div><span class="zq-rt">%s</span></div>'
        % (
            esc(r["rule"]),
            chain(r["trajet"].name, 16),
            chain(r["trajet"].name, 16, labels=False),
            len(cols),
            r["cells"],
            esc(r["text"]),
        )
        for r in frows
    )
    note = month_end_note(ctx, [r["rule"] for r in frows])
    nope = '<div class="zq-rr zq-nope"><span class="zq-rl">%s</span><span></span><div class="zq-st zq-e">%s</div><span class="zq-rt"></span></div>'
    if note:
        frs += nope % ("Chaque semaine, fin de mois", note)
    if not frs:
        frs = nope % ("Rien pour l’instant", "Aucun trajet ne revient à date fixe.")
    fixed = (
        '<section class="zq-sc"><div class="zq-sh"><h2>Ce qui revient à date fixe</h2></div><div class="zq-cd zq-pad3"><div class="zq-rr zq-hd2" aria-hidden="true"><span></span><span></span>'
        '<div class="zq-ax zq-d" style="grid-template-columns:repeat(%d,1fr)">%s</div><span></span></div>%s</div></section>'
    ) % (len(cols), axis, frs)
    body = head + table + tools_s + fixed
    return page(
        "Vue d’ensemble", "overview", "overview", body, script="overview", banner=ctx.banner(), footer=ctx.footer()
    )


# ===================================================================== Données (export)

COLS = [
    ("date", "Date", "Le jour de l’événement"),
    ("heure", "Heure", "À la seconde près"),
    ("outil", "Outil", "Le logiciel, ou le site dans le navigateur, au premier plan"),
    ("fenetre", "Fenêtre", "Le titre de la fenêtre, ou le site dans un navigateur"),
    ("action", "Action", "Copie, Collage, Saisie, Lecture ou Bascule"),
    ("duree_s", "Durée", "En secondes"),
    ("trajet", "Trajet", "La répétition reconnue, si c’en est une"),
    ("passage", "Passage", "Le numéro du passage dans ce trajet"),
    ("corrige", "Corrigé", "Oui si la valeur a été reprise après coup"),
]
DANGEROUS = ("=", "+", "-", "@", "\t", "\r")


def export_cols(level: str) -> list[tuple[str, str, str]]:
    """Colonnes de l'export : les clics et les sites contactés s'ajoutent dès le niveau Détaillé."""
    if level == "essential":
        return list(COLS)
    cols = [
        (
            c,
            n,
            {
                "fenetre": "Le titre de la fenêtre, le site dans un navigateur, ou le bouton cliqué",
                "action": "Copie, Collage, Saisie, Lecture, Bascule, Clic ou Site",
            }.get(c, d),
        )
        for c, n, d in COLS
    ]
    if level == "complete":
        return cols + [
            ("texte", "Texte", "Le texte copié ou tapé, IBAN, cartes et n° de sécu masqués"),
            ("adresse", "Adresse", "L’adresse de la page (sans paramètres), ou le site contacté"),
        ]
    return cols + [("adresse", "Adresse", "Le site contacté, pour les lignes Site")]


def _short_title(title: str, label: str) -> str:
    t = (title or "").strip()
    for sep in (" - Google Chrome", " - Microsoft Edge", " — Mozilla Firefox", " - Mozilla Firefox"):
        t = t.replace(sep, "")
    if " - " in t:
        first, rest = (x.strip() for x in t.split(" - ", 1))
        if label.lower() in rest.lower() or "." in first:
            t = first
        elif first.lower() == label.lower():
            t = rest
    return t[:80]


def export_rows(ctx: Ctx) -> list[dict]:
    """Toutes les données de l'audit, une ligne par événement, dans l'ordre du temps.

    Une ligne appartient au passage d'un trajet quand son instant tombe pendant ce passage, quel que
    soit le geste (lecture, copie, collage, saisie, clic…)."""
    data = ctx.data
    level = ctx.audit.level
    keys = [c for c, _, _ in export_cols(level)]
    kept, _ = ctx.trajets()
    spans: list[tuple[float, float, str, int]] = []
    corr_typing: set[float] = set()
    for t in kept:
        name = " → ".join(t.name)
        for i, p in enumerate(t.passages):
            spans.append((p.t0, p.t1, name, i + 1))
            if p.corrections:
                for t0, _, _ in p.typing:
                    corr_typing.add(round(t0, 3))
    spans.sort()
    starts = [s[0] for s in spans]

    def tag(ts: float) -> tuple[str, int] | None:
        i = bisect.bisect_right(starts, ts) - 1
        # le passage commencé le plus tard avant cet instant et pas encore fini (deux trajets peuvent se chevaucher)
        for j in range(i, max(-1, i - 8), -1):
            if ts <= spans[j][1]:
                return spans[j][2], spans[j][3]
        return None

    rows: list[tuple[float, dict]] = []

    def add(ts: float, label: str, window: str, action: str, sec: float, text: str = "", url: str = ""):
        tr = tag(ts)
        r = {
            "date": datetime.fromtimestamp(ts).strftime("%Y-%m-%d"),
            "heure": datetime.fromtimestamp(ts).strftime("%H:%M:%S"),
            "outil": label,
            "fenetre": window,
            "action": action,
            "duree_s": int(round(sec)),
            "trajet": tr[0] if tr else "",
            "passage": tr[1] if tr else "",
            "corrige": "Oui" if round(ts, 3) in corr_typing else "Non",
            "texte": text or "",
            "adresse": url or "",
        }
        rows.append((ts, {k: r[k] for k in keys}))

    def title(ts: float, label: str) -> str:
        return _short_title(_title_at(data, ts), label)

    for f in data.focus:
        add(
            f["t0"],
            f["label"],
            _short_title(f.get("title") or "", f["label"]),
            "Lecture" if f["dur"] >= 3 else "Bascule",
            f["dur"],
            url=f.get("url") or "",
        )
    for c in data.copies:
        label = data.label_at(c["ts"], c["app"])
        add(c["ts"], label, title(c["ts"], label), "Copie", 0, text=c.get("text") or "")
    for p in data.pastes:
        label = data.label_at(p["ts"], p["app"])
        add(p["ts"], label, title(p["ts"], label), "Collage", 0)
    for t in data.typing:
        label = data.label_at(t["t0"], t["app"])
        add(t["t0"], label, title(t["t0"], label), "Saisie", t["t1"] - t["t0"], text=t.get("text") or "")
    if level != "essential":
        for k in data.clicks:
            what = " ".join(x for x in (k.get("control") or "", "« %s »" % k["name"] if k.get("name") else "") if x)
            add(k["ts"], data.label_at(k["ts"], k["app"]), what, "Clic", 0)
        for n in data.net:
            add(n["t0"], data.label_at(n["t0"], n["app"]), "", "Site", max(0.0, n["t1"] - n["t0"]), url=n["host"])
    rows.sort(key=lambda x: x[0])
    # durée d'une copie ou d'un collage : jusqu'au geste suivant (au plus 2 minutes)
    steps = [(ts, r) for ts, r in rows if r["action"] != "Site"]
    for i, (ts, r) in enumerate(steps):
        if r["action"] in ("Copie", "Collage") and i + 1 < len(steps):
            r["duree_s"] = int(min(120, round(steps[i + 1][0] - ts)))
    return [r for _, r in rows]


def _title_at(data: A.Data, ts: float) -> str:
    i = bisect.bisect_right(data._starts, ts) - 1
    return data.focus[i].get("title") or "" if 0 <= i < len(data.focus) else ""


def _cell(v):
    """Une cellule qu'un tableur ne prendra pas pour une formule (« '=… »), même précédée d'espaces ou de retours."""
    if not isinstance(v, str):
        return v
    return "'" + v if v.startswith(DANGEROUS) or v.lstrip(" \t\r\n").startswith(DANGEROUS[:4]) else v


def to_csv(rows: list[dict], cols: list[str] | None = None) -> str:
    """CSV pour Excel en français : point-virgule, UTF-8 (le BOM est ajouté à l'envoi)."""
    fields = list(rows[0].keys()) if rows else (cols or [c for c, _, _ in COLS])
    buf = io.StringIO()
    w = csv.DictWriter(buf, fieldnames=fields, delimiter=";", lineterminator="\n")
    w.writeheader()
    w.writerows({k: _cell(v) for k, v in r.items()} for r in rows)
    return buf.getvalue()


def to_json(rows: list[dict]) -> str:
    return json.dumps(rows, ensure_ascii=False, separators=(",", ":"))


def _size(n: float) -> str:
    if n < 1024 * 1024:
        return "%d%sKo" % (max(1, round(n / 1024)), NB)
    return ("%.1f" % (n / 1024 / 1024)).replace(".", ",") + NB + "Mo"


def _estimate(rows: list[dict], fn, sample: int = 400) -> float:
    """Taille d'un export, estimée sur un échantillon de lignes (sans tout écrire en mémoire)."""
    if len(rows) <= sample:
        return len(fn(rows).encode())
    step = len(rows) / sample
    return len(fn([rows[int(i * step)] for i in range(sample)]).encode()) * len(rows) / sample


def _thumb(html: str, slot: str, value: str) -> str:
    """Remplit l'emplacement {{slot}} d'une vignette (thumbs.json) ; une vignette sans emplacement est une erreur."""
    key = "{{%s}}" % slot
    if key not in html:
        raise ValueError("thumbs.json : emplacement %s introuvable" % key)
    return html.replace(key, value)


def data_page(ctx: Ctx, thumbs: list[str]) -> str:
    rows = export_rows(ctx)
    kept, _ = ctx.trajets()
    total = sum(t.seconds for t in kept)
    cols = export_cols(ctx.audit.level)
    keys = [c for c, _, _ in cols]
    size_csv = _size(_estimate(rows, lambda r: to_csv(r, keys)))
    size_json = _size(_estimate(rows, to_json))
    n_pages = 1 + min(TOP, len(kept)) + 2
    t1 = kept[0] if kept else None
    th0 = _thumb(thumbs[0], "recopie", hd(total))
    th1 = _thumb(thumbs[1], "trajet1", "Trajet 1 · <em>%s</em>" % hd(t1.seconds) if t1 else "Trajets")
    go = (
        '<button type="button" class="zq-go" data-go="%%s" aria-label="%%s"><span class="i-dl">%s</span><span class="i-ok">%s</span><span class="lb">Télécharger</span></button>'
        % (S.DL, S.DONE)
    )
    month = ctx.audit.start.strftime("%Y-%m") if ctx.audit.start else "audit"
    cards = (
        '<div class="zq-dc"><div class="zq-tb" aria-hidden="true">%s</div><h3 class="zq-dn hx">Rapport résumé</h3><div class="zq-dm">PDF · 2 pages</div><div class="zq-da">%s'
        '<button type="button" class="zq-pv" data-pv="/rapport/resume" aria-label="Aperçu du rapport résumé">Aperçu</button></div></div>'
        '<div class="zq-dc"><div class="zq-tb" aria-hidden="true">%s</div><h3 class="zq-dn hx">Rapport complet</h3><div class="zq-dm">PDF · %d pages</div><div class="zq-da">%s'
        '<button type="button" class="zq-pv" data-pv="/rapport/complet" aria-label="Aperçu du rapport complet">Aperçu</button></div></div>'
        '<div class="zq-dc"><div class="zq-tb" aria-hidden="true">%s</div><h3 class="zq-dn hx">Données brutes</h3><div class="zq-dm">%s · <span class="zq-sz" data-csv="CSV · %s" data-json="JSON · %s">CSV · %s</span></div>'
        '<div class="zq-da">%s<div class="zq-fm" role="group" aria-label="Format des données"><button type="button" data-fmt="csv" class="on" aria-pressed="true">CSV</button>'
        '<button type="button" data-fmt="json" aria-pressed="false">JSON</button></div></div></div>'
    ) % (
        th0,
        go % ("/rapport/resume?imprimer=1", "Télécharger le rapport résumé"),
        th1,
        n_pages,
        go % ("/rapport/complet?imprimer=1", "Télécharger le rapport complet"),
        thumbs[2],
        plural(len(rows), "ligne"),
        size_csv,
        size_json,
        size_csv,
        go % ("/export.csv", "Télécharger les données brutes"),
    )
    dl = (
        '<section class="zq-sc"><div class="zq-sh"><h2>Télécharger</h2></div><div class="zq-dg">%s</div></section>'
        % cards
    )
    # exemple de chaque colonne : la première valeur non vide (une ligne Site pour l'adresse…)
    sample = {c: next((r[c] for r in rows if r.get(c) not in ("", None)), "") for c, _, _ in cols}
    crow = "".join(
        '<div class="zq-cr" role="row"><code role="rowheader">%s</code><b role="cell">%s</b><span role="cell">%s</span><em role="cell">%s</em></div>'
        % (c, n, d, esc(sample[c]))
        for c, n, d in cols
    )
    head_csv = to_csv(rows[:24], keys).split("\n")
    pre_csv = "<b>%s</b>\n%s" % (esc(head_csv[0]), esc("\n".join(head_csv[1:25])))
    js = json.dumps(rows[:4], ensure_ascii=False, indent=2)
    if len(rows) > 4:
        js = js[:-2] + ",\n  …\n]"
    pre_json = esc(js)
    content = (
        '<section class="zq-sc"><div class="zq-sh"><h2>Ce que contiennent les données</h2></div><div class="zq-ct"><div class="zq-cl" role="table" aria-label="Ce que contiennent les données">'
        '<div class="zq-cr zq-ch" role="row"><span role="columnheader">Colonne</span><span role="columnheader"><span class="vh">Nom</span></span>'
        '<span role="columnheader">Ce que c’est</span><span role="columnheader">Exemple</span></div>%s</div><div class="zq-cp"><div class="zq-cpt">Les premières lignes · <span class="zq-fn" data-csv="workprint-%s.csv" data-json="workprint-%s.json">workprint-%s.csv</span></div>'
        '<div class="zq-cw" data-v="csv"><pre class="zq-code" tabindex="0" aria-label="Les premières lignes, en CSV">%s</pre></div><div class="zq-cw" data-v="json" style="display:none"><pre class="zq-code" tabindex="0" aria-label="Les premières lignes, en JSON">%s</pre></div></div></div></section>'
    ) % (crow, month, month, month, pre_csv, pre_json)
    never = [
        "Les mots de passe",
        "La navigation privée",
        "Les logiciels et sites exclus",
        "Les IBAN, remplacés par [IBAN]",
        "Les numéros de carte, remplacés par [CARTE]",
        "Les n° de sécurité sociale, remplacés par [N° SÉCU]",
        "Les n° d’assurance sociale canadiens (NAS) écrits après leur libellé ou avec des tirets, remplacés par [NAS] (les autres restent lisibles)",
    ]
    nv = (
        '<section class="zq-sc"><div class="zq-sh"><h2>Jamais enregistré</h2></div><ul class="zq-nv">%s</ul></section>'
        % "".join('<li class="zq-ni">%s<span>%s</span></li>' % (S.NV, n) for n in never)
    )
    modal = (
        '<div class="zq-ov" style="display:none"><div class="zq-bk"></div><div class="zq-mo wp-mo" role="dialog" aria-modal="true" aria-labelledby="zq-mtitle"><div class="zq-mt"><div><h2 class="zq-mn2 hx" id="zq-mtitle"></h2></div>'
        '<button type="button" class="zq-cx" aria-label="Fermer l’aperçu">%s</button></div><iframe class="wp-frame" title="Aperçu du rapport"></iframe></div></div>'
    ) % S.CLOSE
    body = (
        '<div class="cc"><h1 class="ld"><mark>%s</mark> %s en %s.</h1></div>'
        % (
            num(len(rows)),
            "ligne enregistrée" if len(rows) < 2 else "lignes enregistrées",
            plural(len(ctx.measured), "jour"),
        )
        + dl
        + content
        + nv
        + modal
    )
    return page("Données", "data", "data", body, script=("modal", "data"), banner=ctx.banner(), footer=ctx.footer())

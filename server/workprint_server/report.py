"""Rapports imprimables (résumé et complet) : des pages A4 à enregistrer en PDF depuis le navigateur."""

from __future__ import annotations

from . import icons_svg as S
from .pages import YEAR_DAYS, Ctx, hourly_cost
from .pages_audit import TOP, columns, fixed_rows, month_end_note, tools, trajet_cards
from .ui import (
    MOIS,
    NB,
    chain,
    day_month,
    day_num,
    day_short,
    dur,
    esc,
    eur,
    hd,
    ic,
    num,
    pct,
    plural,
    stamp,
    stylesheets,
)


def _period(ctx: Ctx) -> str:
    days = ctx.audit.days
    if not days:
        return ""
    a, b = days[0], days[-1]

    def n(d) -> str:
        return day_num(d).replace("er", "<sup>er</sup>")

    if (a.year, a.month) == (b.year, b.month):
        return "Audit du %s au %s %s %d" % (n(a), n(b), MOIS[b.month - 1], b.year)
    if a.year == b.year:
        return "Audit du %s %s au %s %s %d" % (n(a), MOIS[a.month - 1], n(b), MOIS[b.month - 1], b.year)
    return "Audit du %s %s %d au %s %s %d" % (n(a), MOIS[a.month - 1], a.year, n(b), MOIS[b.month - 1], b.year)


def _page(ctx: Ctx, i: int, n: int, inner: str) -> str:
    return (
        '<div class="zq-pw"><div class="zq-pp"><div class="zq-ph"><span class="zq-pb2">%sWorkprint</span><span>%s</span><span>%d / %d</span></div>%s</div></div>'
        % (S.BRAND, _period(ctx), i, n, inner)
    )


def _trajet_rows(kept, limit: int) -> str:
    if not kept:
        return '<p class="zq-lede">Aucun trajet ne revient encore trois fois.</p>'
    mx = kept[0].seconds
    out = []
    for t in kept[:limit]:
        typed = min(1.0, t.typed_s / t.seconds) if t.seconds else 0
        tk = '<i style="flex:%.3f"></i>' % (1 - typed) + ('<u style="flex:%.3f"></u>' % typed if typed > 0.005 else "")
        out.append(
            '<div class="zq-fr"><span class="zq-frc">%s</span><b>%s</b><span class="zq-tk2" aria-hidden="true"><span style="width:%.1f%%">%s</span></span></div>'
            % (chain(t.name), hd(t.seconds), 100 * t.seconds / mx, tk)
        )
    return "".join(out)


def _first(ctx: Ctx, kept, limit: int, title: str) -> str:
    total = sum(t.seconds for t in kept)
    measured, days = ctx.measured, ctx.audit.days
    stats: dict = {}
    for p in (p for t in kept for p in t.passages):
        stats[p.day] = stats.get(p.day, 0) + p.dur
    # une barre par jour, ou par semaine au-delà de 20 jours (comme Vue d'ensemble)
    cols = columns(ctx)
    weekly = len(days) > 20
    vals = [sum(stats.get(d, 0) for d in ds) for _, _, ds in cols]
    mx = max(vals + [1])
    bars = []
    # au-delà de 14 colonnes (un long audit), une étiquette sur deux ou sur trois, et pas de valeur au-dessus des barres
    many = len(cols) > 14
    every = 1 if not many else (2 if len(cols) <= 28 else 3)
    for k, ((_, num_, ds), v) in enumerate(zip(cols, vals, strict=False)):
        label = ("S%s" % num_ if many else "Sem. %s" % num_) if weekly else day_short(ds[0])
        if many and k % every and k != len(cols) - 1:
            label = ""
        # le titre dit « heures » : toutes les barres en heures décimales, même sous une heure (0,9)
        value = ("%.1f" % (v / 3600)).replace(".", ",") if not many else ""
        if ds[0] in measured:
            bars.append(
                '<div class="zq-db"><b>%s</b><i style="height:%d%%"></i><span>%s</span></div>'
                % (value, round(100 * v / mx), label)
            )
        else:
            bars.append(
                '<div class="zq-db"><b></b><i style="height:0"></i><span class="zq-fut">%s</span></div>' % label
            )
    said = "; ".join(
        "%s%s: %s" % ("Semaine %s" % num_ if weekly else day_short(ds[0]), NB, hd(v))
        for (_, num_, ds), v in zip(cols, vals, strict=False)
        if ds[0] in measured
    )
    grey = ' <span class="ldg">sur %d</span>' % len(days) if len(measured) < len(days) else ""
    per_day = ctx.per_day()
    if per_day is None:
        lede = "La moyenne par jour sera connue à la fin du premier jour."
    else:
        lede = "Soit %s" % ctx.per_day_basis()
        cost = hourly_cost(ctx.settings, 0)
        if ctx.settings.get("show_euros", True) and cost > 0:
            lede += ", ≈ %s par an à %s/h (%d jours travaillés par an)" % (
                eur(round(per_day * YEAR_DAYS / 3600 * cost, -1)),
                eur(cost),
                YEAR_DAYS,
            )
        lede += "."
    if ctx.audit.status != "finished" and ctx.audit.end:
        lede += " Rapport provisoire%s: l’audit se termine le %s." % (NB, day_month(ctx.audit.end))
    return (
        '<h1 class="zq-t1"><mark>%s</mark> recopiées à la main, en %s%s.</h1><p class="zq-lede">%s</p><h2 class="zq-k2 hx">%s</h2>'
        '<div class="zq-dd%s" role="img" aria-label="%s" style="grid-template-columns:repeat(%d,1fr)">%s</div><h2 class="zq-k2 hx">%s</h2>%s'
    ) % (
        hd(total),
        plural(len(measured), "jour"),
        grey,
        lede,
        "Heures recopiées, semaine par semaine" if weekly else "Heures recopiées, jour par jour",
        " zq-many" if many else "",
        esc(said),
        len(bars),
        "".join(bars),
        title,
        _trajet_rows(kept, limit),
    )


def _tools_page(ctx: Ctx, kept) -> str:
    apps, _ = tools(ctx.data, kept)
    if not apps:
        return '<h2 class="zq-t2">Les outils en cause</h2>'
    mx = apps[0][1]
    rows = "".join(
        '<div class="zq-tr"><span class="zq-ap">%s<span>%s</span></span><span class="zq-tk2" aria-hidden="true"><span style="width:%.1f%%"><i style="flex:1"></i></span></span><b>%s</b><em>%s</em></div>'
        % (
            ic(a),
            esc(a),
            100 * s / mx,
            hd(s),
            plural(n, "trajet"),
        )
        for a, s, n in apps[:10]
    )
    return '<h2 class="zq-t2">Les outils en cause</h2>' + rows


def _fixed_page(ctx: Ctx, kept) -> str:
    frows = fixed_rows(ctx, kept)
    rows = "".join(
        '<div class="zq-fx"><b>%s</b>%s<span>%s</span></div>'
        % (esc(r["rule"]), chain(r["trajet"].name), esc(r["text"]))
        for r in frows
    )
    note = month_end_note(ctx, [r["rule"] for r in frows])
    if note:
        rows += '<div class="zq-fx zq-mu"><b>Chaque semaine, fin de mois</b><span></span><span>%s</span></div>' % note
    level = ctx.level_note() + " Jamais de mots de passe ni de navigation privée."
    return '<h2 class="zq-t2">Ce qui revient à date fixe</h2>%s<div class="zq-nl">%s</div>' % (
        rows or '<p class="zq-lede">Rien de régulier pour l’instant.</p>',
        esc(level),
    )


def _trajet_page(ctx: Ctx, t, i: int, n: int, total: float) -> str:
    share = round(100 * t.seconds / total) if total else 0
    typed = round(100 * t.typed / t.n) if t.n else 0
    return (
        '<p class="zq-k2">Trajet %d sur %d</p><h2 class="zq-t3 hx">%s</h2><div class="zq-st2"><div><b class="zq-big">%s</b><span>%s du temps recopié</span></div>'
        '<div><b>%s</b><span>%s</span></div><div><b>%s</b><span>par passage</span></div><div><b>%s</b><span>des passages avec saisie</span></div></div><div class="zq-dt">%s</div>'
    ) % (
        i,
        n,
        chain(t.name),
        hd(t.seconds),
        pct(share),
        num(t.n),
        "passage" if t.n < 2 else "passages",
        dur(t.median),
        pct(typed),
        trajet_cards(ctx, t),
    )


def report(ctx: Ctx, kind: str, autoprint: bool = False) -> str:
    kept, _ = ctx.trajets()
    total = sum(t.seconds for t in kept)
    if kind == "resume":
        inner = [
            _first(ctx, kept, 5, "Ce qui coûte le plus de temps"),
            _tools_page(ctx, kept) + '<div style="height:28px"></div>' + _fixed_page(ctx, kept),
        ]
    else:
        top = kept[:TOP]
        title = (
            "Le trajet repéré"
            if len(top) == 1
            else "Les %s, du plus coûteux au moins coûteux" % plural(len(top), "trajet")
        )
        inner = [_first(ctx, kept, TOP, title)]
        inner += [_trajet_page(ctx, t, i + 1, len(top), total) for i, t in enumerate(top)]
        inner += [_tools_page(ctx, kept), _fixed_page(ctx, kept)]
    n = len(inner)
    pages = "".join(_page(ctx, i + 1, n, x) for i, x in enumerate(inner))
    title = "Rapport %s · Workprint" % ("résumé" if kind == "resume" else "complet")
    js = '<script src="/static/js/print.js?v=%s"></script>' % stamp() if autoprint else ""
    return (
        '<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>%s</title>%s'
        '</head><body class="wp-report"><main class="g">%s</main>%s</body></html>'
    ) % (title, stylesheets(["common", "overview", "data", "report"]), pages, js)

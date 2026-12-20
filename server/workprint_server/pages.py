"""Les pages du tableau de bord, rendues côté serveur avec les styles des maquettes."""

from __future__ import annotations

import statistics
from collections import Counter
from datetime import date, datetime, timedelta

from . import analytics as A
from . import icons_svg as S
from .config import PAUSE_FOREVER, Audit, next_workday
from .db import Database
from .ui import (
    LEVEL_NAMES,
    NB,
    clock,
    day_long,
    day_month,
    day_num,
    day_short,
    esc,
    eur,
    hd,
    hm,
    hover_icons,
    ic,
    lead,
    level_sentence,
    num,
    page,
    pct,
    pill_chain,
    plural,
    smooth,
)

BLUE, ORANGE, GREY = "#0A68DC", "#E07A3A", "#DCE3EE"
ORANGE_TXT = "#A84C14"  # orange des petits textes (contraste 4,5:1) ; #D9661F reste pour les barres
YEAR_DAYS, WEEK_HOURS = 220, 35  # hypothèses de la projection sur un an
LEVEL_ORDER = ["essential", "detailed", "complete"]


def _ts(d: date, h: int, m: int = 0) -> float:
    return (
        datetime.combine(d, datetime.min.time()) + timedelta(hours=h, minutes=m)
    ).timestamp()  # 24 h : minuit suivant


def hourly_cost(settings: dict, default: float = 35) -> float:
    """Coût horaire enregistré ; 0 est une vraie valeur (pas d'euros), seul « rien » prend le défaut."""
    v = settings.get("hourly_cost")
    return float(default) if v is None or v == "" else float(v)


def demo_now(settings: dict) -> datetime:
    """Moment figé d'un audit de démonstration."""
    from .demo import NOW

    try:
        return datetime.fromisoformat(settings.get("demo_now") or "")
    except ValueError:
        return NOW


class Ctx:
    """Ce dont toutes les pages ont besoin : la base, l'audit et les calculs de la période."""

    def __init__(self, db: Database, now: datetime | None = None):
        self.db = db
        self.settings = db.settings()
        self.now = now or datetime.now()
        if self.settings.get("demo"):
            self.now = demo_now(self.settings)
        self.audit = Audit.load(self.settings, self.now)
        self.today = self.now.date()
        # la période de l'audit, et rien après son dernier jour : toutes les pages comptent pareil
        days = self.audit.days or [self.today]
        self.data = A.Data(db, self.audit, days[0], days[-1])
        self.h0 = int(self.audit["day_start_hour"])
        self.h1 = int(self.audit["day_end_hour"])
        self._tr = None

    @property
    def measured(self) -> list[date]:
        return [d for d in self.audit.days if d <= self.today]

    @property
    def in_progress(self) -> bool:
        """Vrai tant que la journée d'aujourd'hui est en cours de mesure."""
        return self.audit.status == "running" and self.today in self.audit.days

    @property
    def stop_ts(self) -> float:
        """Instant de l'arrêt de l'audit (0 s'il n'a pas été arrêté)."""
        if self.settings.get("status") != "stopped":
            return 0.0
        return float(self.settings.get("stopped_at") or 0)

    def partial_day(self) -> date | None:
        """Jour où l'audit a été arrêté avant la fin de la journée de travail : il ne compte pas comme un jour entier."""
        if self.settings.get("status") != "stopped":
            return None
        if self.stop_ts:
            t = datetime.fromtimestamp(self.stop_ts)
            return t.date() if t.hour < self.h1 else None
        so = self.settings.get("stopped_on")
        if so and date.fromisoformat(so) == self.today and self.now.hour < self.h1:
            return self.today
        return None

    def measure_end(self, d: date) -> float:
        """Jusqu'où le jour `d` a été mesuré : maintenant pour aujourd'hui, l'arrêt s'il a eu lieu ce jour-là."""
        t = self.now.timestamp() if d == self.today else _ts(d + timedelta(1), 0)
        return min(t, self.stop_ts) if self.stop_ts else t

    def full_days(self) -> list[date]:
        """Jours travaillés et terminés : la base des moyennes (aujourd'hui exclu s'il est en cours, comme
        un jour où l'audit a été arrêté en cours de journée)."""
        active = {datetime.fromtimestamp(f["t0"]).date() for f in self.data.focus}
        partial = self.partial_day()
        return [d for d in self.measured if d in active and d != partial and not (d == self.today and self.in_progress)]

    def per_day(self) -> float | None:
        """Temps recopié moyen par jour travaillé (jours terminés), ou None s'il n'y en a pas encore."""
        full = self.full_days()
        if not full:
            return None
        keep = set(full)
        return sum(p.dur for p in self.recopied() if p.day in keep) / len(full)

    def per_day_basis(self) -> str:
        """« 3,1 h par jour travaillé (22 jours) » : la base de la moyenne et de la projection sur un an."""
        per_day = self.per_day()
        if per_day is None:
            return ""
        return "%s par jour travaillé (%s)" % (hd(per_day), plural(len(self.full_days()), "jour"))

    def trajets(self):
        if self._tr is None:
            self._tr = A.trajets(self.data)
        return self._tr

    def recopied(self):
        kept, _ = self.trajets()
        return sorted((p for t in kept for p in t.passages), key=lambda p: p.t0)

    def data_level(self) -> str:
        """Niveau des données réellement présentes (plus haut que le niveau choisi s'il a été baissé
        en gardant ce qui avait été noté)."""
        d = self.data
        if (
            any(c.get("text") for c in d.copies)
            or any(t.get("text") for t in d.typing)
            or any(f.get("url") for f in d.focus)
            or self.db.query("SELECT 1 FROM shots LIMIT 1")
        ):
            return "complete"
        if any(f.get("title") for f in d.focus) or d.clicks or d.net:
            return "detailed"
        return "essential"

    def level_note(self) -> str:
        """Le niveau de collecte en une phrase ; dit aussi quand des données d'un niveau plus haut ont été gardées."""
        level = self.audit.level if self.audit.level in LEVEL_ORDER else "detailed"
        kept = self.data_level()
        if LEVEL_ORDER.index(kept) > LEVEL_ORDER.index(level):
            return (
                "Niveau %s depuis le changement de niveau%s; ce qui avait été noté avant, au niveau %s, a été gardé."
                % (LEVEL_NAMES[level], NB, LEVEL_NAMES[kept])
            )
        return level_sentence(level)

    def footer(self) -> str:
        """Le niveau en une ligne courte, et les protections fixes."""
        level = self.audit.level if self.audit.level in LEVEL_ORDER else "detailed"
        short = {
            "essential": "les gestes, sans contenu",
            "detailed": "plus les fenêtres, fichiers, sites et boutons cliqués",
            "complete": "plus le texte copié et tapé, les adresses et des captures",
        }[level]
        text = "Niveau %s%s: %s." % (LEVEL_NAMES[level], NB, short)
        kept = self.data_level()
        if LEVEL_ORDER.index(kept) > LEVEL_ORDER.index(level):
            text = "Niveau %s (ce qui a été noté avant, au niveau %s, est gardé)." % (
                LEVEL_NAMES[level],
                LEVEL_NAMES[kept],
            )
        text += " Jamais de mots de passe, et tout reste sur cet ordinateur."
        return (
            '<footer class="wp-foot" style="margin-top:52px;padding-top:20px;border-top:1px solid rgba(18,18,22,.08);'
            'display:flex;align-items:center;gap:10px;font-size:13.5px;color:#5F6470">%s<span>%s</span></footer>'
        ) % (S.FOOT, esc(text))

    def banner(self) -> str:
        if self.settings.get("demo"):
            from .demo import DEFAULT, PROFILS

            p = PROFILS.get(self.settings.get("demo_profile") or "comptable")
            who = "" if p is None or p is PROFILS[DEFAULT] else " (%s)" % p.name
            return '<div class="wp-banner">Données de démonstration%s%s: un audit inventé, figé au %s %d, %s.</div>' % (
                esc(who),
                NB,
                day_long(self.now),
                self.now.year,
                clock(self.now),
            )
        if self.audit.paused():
            until = datetime.fromtimestamp(float(self.settings.get("paused_until") or 0))
            if until >= PAUSE_FOREVER:
                return '<div class="wp-banner">Audit en pause jusqu’à ce que tu reprennes. Rien n’est noté en ce moment.</div>'
            return '<div class="wp-banner">Audit en pause jusqu’à %s. Rien n’est noté en ce moment.</div>' % (
                pause_end(until, self.today, self.h0)
            )
        if self.audit.status == "finished":
            return (
                '<div class="wp-banner">L’audit est terminé%s: plus rien n’est noté. Les rapports sont prêts dans Données.</div>'
                % NB
            )
        return ""


def pause_end(until: datetime, today: date, h0: int) -> str:
    """« 9 h 05 », « demain, 8 h » ou « lundi 21 décembre, 8 h »."""
    if until.date() == today:
        return clock(until)
    day, at = until.date(), clock(until)
    if (until.hour, until.minute) <= (h0, 0):
        # avant le début de la journée de travail : rien n'est noté avant le prochain jour ouvré, à h0
        day, at = next_workday(day), ("minuit" if h0 == 0 else "%d%sh" % (h0, NB))
    when = "demain" if day == today + timedelta(1) else day_long(day)
    return "%s, %s" % (when, at)


def not_started(ctx: Ctx) -> str:
    days = ctx.audit.days
    if days and days[0] > ctx.today:
        return "L’audit commence %s. Rien n’est noté avant." % day_long(days[0])
    if ctx.audit.status == "finished":
        return "L’audit a été arrêté avant son premier jour. Rien n’a été noté."
    return "L’audit n’a pas encore commencé."


def empty(ctx: Ctx, active: str, css: str, title: str, text: str) -> str:
    body = '<div class="cc"><h1 class="ld">%s</h1></div><p class="wp-empty">%s</p>' % (title, text)
    return page(title, css, active, body, banner=ctx.banner(), footer=ctx.footer())


# ===================================================================== Aujourd'hui


def _y(minutes: float) -> float:
    return max(12.0, min(246.0, 250 - minutes * 165 / 48))


def _hour_minutes(ctx: Ctx, d: date) -> list[float]:
    acc = A.active_seconds_by_hour(ctx.data, d)
    return [acc[h] / 60 for h in range(ctx.h0, ctx.h1)]


def _h(h: int) -> str:
    """« 8 h »"""
    return "%d%sh" % (h, NB)


def _overlap(a0: float, a1: float, b0: float, b1: float) -> float:
    return max(0.0, min(a1, b1) - max(a0, b0))


def today_page(ctx: Ctx) -> str:
    d = ctx.today
    if d not in ctx.audit.days:
        if not ctx.measured:
            text = not_started(ctx)
        elif ctx.audit.status == "finished":
            so = ctx.settings.get("stopped_on")
            last = date.fromisoformat(so) if so else ctx.audit.end
            text = "L’audit s’est terminé le %s. Ce qui a été mesuré est dans Jour par jour et Vue d’ensemble." % (
                day_long(last)
            )
        else:
            text = "Aujourd’hui n’est pas un jour de l’audit. Les jours mesurés sont dans Jour par jour."
        return empty(ctx, "today", "today", "Aujourd’hui", text)
    live = ctx.in_progress
    h0, h1 = ctx.h0, ctx.h1
    nh = h1 - h0
    span = nh * 3600
    t_day0 = _ts(d, h0)
    t_now = ctx.measure_end(d)  # maintenant, ou l'arrêt de l'audit
    now = datetime.fromtimestamp(t_now)
    frac_now = max(0.0, min(1.0, (t_now - t_day0) / span))
    cur_h = min(nh, int(frac_now * nh)) if frac_now < 1 else nh
    rec = ctx.recopied()
    rec_today = [p for p in rec if p.day == d]
    before = [x for x in ctx.measured if x < d][-3:]

    # --- la courbe : minutes actives par heure, aujourd'hui et les jours précédents
    today_m = _hour_minutes(ctx, d)
    past_m = [_hour_minutes(ctx, x) for x in before]
    usual = [statistics.mean(p[h] for p in past_m) for h in range(nh)] if past_m else [0.0] * nh
    series = []
    for h in range(nh):
        if h < cur_h:
            series.append(today_m[h])
        elif h == cur_h and frac_now < 1:
            done = frac_now * nh - cur_h
            series.append(today_m[h] / done if done > 0.15 else (usual[h] or today_m[h]))
        else:
            series.append(usual[h])

    def pts(vals):
        p = [(0.0, _y(vals[0]))] + [((h + 0.5) * 1000 / nh, _y(v)) for h, v in enumerate(vals)]
        return p + [(1000.0, _y(vals[-1]))]

    nowx = frac_now * 1000
    svg = [
        '<svg viewBox="0 0 1000 250" preserveAspectRatio="none" aria-hidden="true"><defs>'
        '<linearGradient id="lg" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#0A68DC" stop-opacity=".28"></stop>'
        '<stop offset="1" stop-color="#0A68DC" stop-opacity="0"></stop></linearGradient>'
        '<clipPath id="lr"><rect x="0" y="0" width="%.0f" height="250"></rect></clipPath><clipPath id="lf"><rect x="%.0f" y="0" width="%.0f" height="250">'
        "</rect></clipPath></defs>" % (nowx, nowx, 1000 - nowx)
    ]
    for i, pm in enumerate(past_m):
        svg.append(
            '<path d="%s" fill="none" stroke="#0A68DC" stroke-opacity="%.2f" stroke-width="2" vector-effect="non-scaling-stroke"></path>'
            % (smooth(pts(pm)), 0.28 + 0.12 * (i + 3 - len(past_m)))
        )
    for y in (155, 105, 55):
        svg.append(
            '<line x1="0" x2="1000" y1="%d" y2="%d" stroke="#121216" stroke-opacity="0.12" stroke-dasharray="2 6" vector-effect="non-scaling-stroke"></line>'
            % (y, y)
        )
    if len(past_m) >= 2:
        hi = [max(p[h] for p in past_m) for h in range(nh)]
        lo = [min(p[h] for p in past_m) for h in range(nh)]
        top, bot = pts(hi), pts(lo)[::-1]
        svg.append(
            '<path d="%s L%.1f,%.1f %s Z" fill="#0A68DC" fill-opacity=".10"></path>'
            % (smooth(top), bot[0][0], bot[0][1], smooth(bot)[1:].split(" ", 1)[1] if len(bot) > 1 else "")
        )
    d_today = smooth(pts(series))
    svg.append(
        '<g clip-path="url(#lr)"><path d="%s L1000,250 L0,250 Z" fill="url(#lg)"></path><path d="%s" fill="none" stroke="#0A68DC" stroke-width="3.5" stroke-linecap="round" vector-effect="non-scaling-stroke"></path></g>'
        % (d_today, d_today)
    )
    if past_m and frac_now < 1 and live:
        svg.append(
            '<g clip-path="url(#lf)"><path d="%s" fill="none" stroke="#0A68DC" stroke-width="3" stroke-dasharray="1 8" stroke-linecap="round" vector-effect="non-scaling-stroke"></path></g>'
            % d_today
        )
    svg.append("</svg>")
    ynow = _y(series[min(cur_h, nh - 1)])
    hz, said = [], []
    for h in range(nh):
        y = _y(series[h])
        future = h > cur_h
        hh = h0 + h
        if h <= cur_h and frac_now > h / nh:
            head = "%s – %s · aujourd’hui" % (_h(hh), _h(hh + 1))
            m, u = round(today_m[h]), round(usual[h])
            if not past_m:
                body = "<b>%s actives</b>Premier jour de l’audit" % hm(m * 60)
            else:
                body = "<b>%s actives</b>%s" % (
                    hm(m * 60),
                    "Comme les autres jours" if abs(m - u) <= 2 else "Habituellement ≈ %s" % hm(u * 60),
                )
        elif not live:
            future = True
            head = "%s – %s" % (_h(hh), _h(hh + 1))
            body = "<b>Pas mesuré</b>L’audit a été arrêté à %s" % clock(now)
        else:
            future = True
            head = "%s – %s · à venir" % (_h(hh), _h(hh + 1))
            body = (
                "<b>≈ %s habituellement</b>D’après %s"
                % (
                    hm(round(usual[h]) * 60),
                    "le jour précédent" if len(past_m) == 1 else "les %d jours précédents" % len(past_m),
                )
                if past_m
                else "<b>Pas encore mesuré</b>"
            )
        # bulles près d'un bord : alignées sur ce bord (l1 et r2 seulement sur téléphone, voir responsive.css)
        edge = {0: " l0", 1: " l1", 2: " l1", nh - 3: " r2", nh - 2: " r1", nh - 1: " r0"}.get(h, "")
        hz.append(
            '<div class="hz%s" style="left:%.4f%%;width:%.4f%%"><span class="dt" style="top:%.0fpx%s"></span><span class="tp" style="top:%.0fpx"><em>%s</em>%s</span></div>'
            % (edge, h * 100 / nh, 100 / nh, y, ";border-style:dotted" if future else "", y - 18, head, body)
        )
        said.append("<li>%s%s: %s</li>" % (head, NB, body.replace("<b>", "").replace("</b>", ", ").rstrip(", ")))
    now_s = now.strftime("%H:%M") if frac_now < 1 else "%02d:00" % h1
    curve = (
        '<div class="bl"><h2 class="vh">Temps actif, heure par heure</h2><ul class="vh">%s</ul>%s<div class="nw" style="left:%.1f%%;top:%.0fpx"></div>'
        '<span class="nt%s" style="left:%.1f%%" aria-hidden="true"><i></i>%s</span><span class="pt" style="left:%.1f%%;top:%.0fpx"></span>'
        '<div aria-hidden="true">%s</div>%s</div>'
        % (
            "".join(said),
            "".join(svg),
            frac_now * 100,
            ynow,
            " e" if frac_now > 0.94 else " s" if frac_now < 0.06 else "",  # près d'un bord : collée à ce bord
            frac_now * 100,
            now_s,
            frac_now * 100,
            ynow,
            "".join(hz),
            '<p class="bl-empty">Rien de noté pour l’instant. La courbe se remplit au fil de la journée.</p>'
            if live and not any(today_m)
            else "",
        )
    )

    # --- les trois cartes
    total_rec = sum(p.dur for p in rec_today)
    total_typed = sum(p.typed_s for p in rec_today)
    steps = max(2, int((t_now - t_day0) // 300) + 1)

    def cumul(day: date) -> list[float]:
        ps = [p for p in rec if p.day == day]
        base = _ts(day, h0)
        out = []
        for i in range(steps):
            t = base + i * 300
            out.append(sum(min(p.t1, t) - p.t0 for p in ps if p.t0 < t))
        # le dernier point compte tout ce qui précède maintenant (comme le titre de la page)
        out[-1] = sum(_overlap(p.t0, p.t1, 0, base + (t_now - t_day0)) for p in ps)
        return out

    c_today = cumul(d)
    c_past = [cumul(x) for x in before]
    c_usual = [statistics.mean(c[i] for c in c_past) for i in range(steps)] if c_past else None
    top = max(c_today + (c_usual or [0])) or 1
    X = lambda i: i * 300 / (steps - 1)  # noqa: E731
    Yk = lambda v: 82 - v / top * 72  # noqa: E731
    line_t = " ".join("%.1f,%.1f" % (X(i), Yk(v)) for i, v in enumerate(c_today))
    kv = '<svg viewBox="0 0 300 86" preserveAspectRatio="none" style="display:block;width:100%;height:86px;overflow:visible" aria-hidden="true">'
    if c_usual:
        line_u = " ".join("%.1f,%.1f" % (X(i), Yk(v)) for i, v in enumerate(c_usual))
        poly = line_t + " " + " ".join("%.1f,%.1f" % (X(i), Yk(v)) for i, v in reversed(list(enumerate(c_usual))))
        kv += '<polygon points="%s" fill="#0A68DC" fill-opacity=".09"></polygon>' % poly
        kv += (
            '<polyline points="%s" fill="none" stroke="#A9B8CF" stroke-width="2" stroke-dasharray="3 4" stroke-linecap="round" vector-effect="non-scaling-stroke"></polyline>'
            % line_u
        )
    kv += (
        '<polyline points="%s" fill="none" stroke="#0A68DC" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"></polyline></svg>'
        % line_t
    )
    at = "À %s" % clock(now)
    if c_usual:
        diff = c_today[-1] - c_usual[-1]
        kn = ("+" if diff >= 0 else "−") + NB + hm(abs(diff))
        legend = (
            '<span><i style="background:#0A68DC"></i>Aujourd’hui · %s</span><span><i style="background:#A9B8CF"></i>D’habitude · %s</span>'
            % (hm(c_today[-1]), hm(c_usual[-1]))
        )
    else:
        kn, legend = (
            hm(c_today[-1]),
            '<span><i style="background:#0A68DC"></i>Aujourd’hui · %s</span>' % hm(c_today[-1]),
        )
    card1 = (
        '<div class="sc"><h2 class="kt hx">Par rapport à d’habitude</h2><div class="kh"><span class="kn">%s</span><span class="ks">%s</span></div><div class="kv">%s</div><div class="kg">%s</div></div>'
        % (kn, at, kv, legend)
    )

    by_name: dict[tuple, list] = {}
    for p in rec_today:
        by_name.setdefault(p.name, []).append(p)
    if by_name:
        name, ps = max(by_name.items(), key=lambda kv_: sum(p.dur for p in kv_[1]))
        app_t = A.app_recopied_time(ctx.data, ps, _ts(d, 0), t_now)
        on = max(name, key=lambda a: app_t.get(a, 0))
        hours_n = Counter(datetime.fromtimestamp(p.t0).hour for p in ps)
        last_h = max(h0 + 1, min(h1, now.hour + 1))
        # de la première heure d’activité du jour à maintenant : pas une colonne par heure de la nuit
        seen = [datetime.fromtimestamp(f["t0"]).hour for f in ctx.data.focus_between(_ts(d, h0), t_now)]
        first_h = max(h0, min([*seen, *hours_n]))
        cols = list(range(min(first_h, last_h - 1), last_h))
        mx = max(hours_n.values())
        sparse = len(cols) > 8  # beaucoup de colonnes : une heure sur deux est nommée
        bars = "".join(
            '<div class="kc2%s"><b>%s</b><i style="height:%d%%"></i><span>%s</span></div>'
            % (
                " top" if hours_n.get(h) == mx else "",
                hours_n.get(h) or "",
                max(4, round(100 * hours_n.get(h, 0) / mx)),
                _h(h) if not sparse or h % 2 == 0 else "",
            )
            for h in cols
        )
        said_bars = ", ".join("%s%s: %d" % (_h(h), NB, hours_n.get(h, 0)) for h in cols)
        card2 = (
            '<div class="sc"><h2 class="kt hx">Ce qui a pris le plus de temps</h2><div class="kh"><span class="kn">%s</span><span class="ks">%s</span></div>'
            '<div style="margin-top:14px">%s</div><div class="kcol" role="img" aria-label="Passages par heure%s: %s" style="grid-template-columns:repeat(%d,minmax(0,1fr))">%s</div></div>'
        ) % (
            hm(sum(p.dur for p in ps)),
            plural(len(ps), "passage"),
            pill_chain(name, on),
            NB,
            esc(said_bars),
            len(cols),
            bars,
        )
    else:
        card2 = '<div class="sc"><h2 class="kt hx">Ce qui a pris le plus de temps</h2><div class="kh"><span class="kn">—</span><span class="ks">Aucun passage pour l’instant</span></div></div>'

    typed_app: Counter = Counter()
    for p in rec_today:
        typed_app.update(p.typed_by_app)
    shades = ["#E07A3A", "#F6C6A4", "#FBE3D2"]
    squares, legend3 = [], []
    for i, (a, sec) in enumerate(typed_app.most_common(3)):
        if i and sec < 30:  # jamais « 0 min » sous le premier outil
            continue
        n = max(1, round(sec / 60))
        squares += ['<i style="background:%s"></i>' % shades[i]] * n
        legend3.append('<span><i style="background:%s"></i>%s · %s</span>' % (shades[i], hm(sec), esc(a)))
    card3 = (
        '<div class="sc"><h2 class="kt hx">Tapé à la main</h2><div class="kh"><span class="kn" style="color:#C25A1C">%s</span><span class="ks">Une case par minute</span></div>'
        '<div class="ksq" aria-hidden="true">%s</div><div class="ksl">%s</div></div>'
    ) % (
        hm(total_typed),
        "".join(squares[:72]),
        "".join(legend3)
        or '<p class="kempty">Seulement ce que tu retapes d’un outil à l’autre, quand le même chemin revient'
        " au moins 3 fois. Le reste de ta frappe n’est pas compté ici.</p>",
    )
    cards = '<section class="sb k2">%s%s%s</section>' % (card1, card2, card3)

    # --- heure par heure (avec avant et après la journée de travail, si l'ordinateur a servi)
    cells = A.minutes(rec_today, ctx.data, d, h0, h1)
    rows, apps_seen = [], set()
    sw = [A.switches(ctx.data, _ts(d, h0 + h), _ts(d, h0 + h + 1)) for h in range(nh)]
    past_hours = [h for h in range(nh) if _ts(d, h0 + h) < t_now]  # heures commencées, l'heure en cours comprise
    busiest = max(past_hours, key=lambda h: sw[h]) if past_hours and max(sw[h] for h in past_hours) > 0 else None

    def row_sums(t_a: float, t_b: float) -> tuple[float, float, int]:
        rec_s = sum(_overlap(p.t0, p.t1, t_a, t_b) for p in rec_today)
        typed_s = sum(_overlap(a, b, t_a, t_b) for p in rec_today for a, b, _ in p.typing)
        typed_n = sum(1 for p in rec_today if p.typed_s and t_a <= p.t0 < t_b)
        return rec_s, typed_s, typed_n

    def row_end(label: str, grid: str, t_a: float, t_b: float, changes: int, extra: str = "", plain: str = "") -> str:
        """Une ligne du tableau ; `plain` est l’heure en texte seul (sans le badge Pic), lue à voix haute."""
        apps = A.app_time(ctx.data, t_a, min(t_b, t_now))
        names = [a for a, _ in apps.most_common()]
        icons = "".join('<span class="w5ha" title="%s">%s</span>' % (esc(a), ic(a, 16, a)) for a in names[:3])
        if len(names) > 3:  # les autres outils de l'heure : comptés, et nommés au survol
            rest = ", ".join(names[3:])
            icons += '<span class="w5ha w5hm" title="%s" aria-label="et %s">+%d</span>' % (
                esc(rest),
                esc(rest),
                len(names) - 3,
            )
        rec_s, typed_s, typed_n = row_sums(t_a, t_b)
        tp = ' <span class="otx">· %s</span>' % plural(typed_n, "avec saisie", "avec saisie") if typed_n else ""
        what = "%s%s: %s recopiées%s" % (
            plain or label,
            NB,
            hm(rec_s),
            ", dont %s tapées" % hm(typed_s) if typed_s else "",
        )
        return (
            '<div class="w5hrw%s" role="row"><span class="w5hl" role="rowheader">%s</span><div class="w5hc%s" role="cell"><span class="vh">%s</span>%s</div>'
            '<span class="w5hi" role="cell">%s</span><span class="w5hr" role="cell"><b>%s</b>%s<em>%s</em></span></div>'
        ) % (
            extra,
            label,
            " w5ho" if extra else "",
            esc(what),
            grid,
            icons,
            hm(rec_s),
            tp,
            plural(changes, "changement"),
        )

    first = next((f["t0"] for f in ctx.data.focus_between(_ts(d, 0), t_day0)), None)
    if first is not None:
        t_a = max(first, _ts(d, 0))
        rows.append(
            row_end(
                "Avant " + _h(h0),
                '<span aria-hidden="true">De %s à %s</span>' % (clock(datetime.fromtimestamp(t_a)), _h(h0)),
                _ts(d, 0),
                t_day0,
                A.switches(ctx.data, _ts(d, 0), t_day0),
                " w5xo",
            )
        )
    shown = range(nh)
    if nh == 24:  # journée entière : de la première heure utile (lancement, première activité) à maintenant
        seen = [f["t0"] for f in ctx.data.focus_between(t_day0, t_now)[:1]]
        if ctx.audit.start == d and ctx.settings.get("started_at"):
            seen.append(float(ctx.settings["started_at"]))
        h_from = int((max(t_day0, min(seen)) - t_day0) // 3600) if seen else min(cur_h, nh - 1)
        h_to = min(cur_h, nh - 1) if live else max(h_from, min(nh - 1, int((t_now - t_day0 - 1) // 3600)))
        shown = range(min(h_from, h_to), h_to + 1)
    for h in shown:
        hh = h0 + h
        t_a, t_b = _ts(d, hh), _ts(d, hh + 1)
        out = []
        for m in range(60):
            c = cells[h * 60 + m]
            tm = t_a + m * 60
            if tm >= t_now:
                out.append('<i style="background:transparent;box-shadow:inset 0 0 0 1px #ECEEF2"></i>')
                continue
            hhmm = "%d%sh%s%02d" % (hh, NB, NB, m)
            if c["kind"] == "none":
                out.append('<i style="background:%s" data-h="%s" data-t="Pas d’activité"></i>' % (GREY, hhmm))
                continue
            what = {"rec": c["trajet"] or "recopié", "typed": "tapé à la main", "work": "autre travail"}[c["kind"]]
            color = {"rec": BLUE, "typed": ORANGE, "work": GREY}[c["kind"]]
            apps_seen.add(c["app"])
            out.append(
                '<i style="background:%s" data-h="%s" data-t="%s · %s" data-a="%s"></i>'
                % (color, hhmm, esc(c["app"]), esc(what), esc(c["app"]))
            )
        label = "%s%s" % (
            _h(hh),
            '<span class="w5hb" title="Le plus de changements d’outil">Pic<span class="vh"> de changements</span></span>'
            if h == busiest
            else "",
        )
        if t_a >= t_now:
            rows.append(
                '<div class="w5hrw w5fu" role="row"><span class="w5hl" role="rowheader">%s</span><div class="w5hc" role="cell" aria-hidden="true">%s</div>'
                '<span class="w5hi" role="cell"></span><span class="w5hr" role="cell" style="color:#6B7080">%s</span></div>'
                % (label, "".join(out), "À venir" if live else "Pas mesuré")
            )
            continue
        rows.append(
            row_end(
                label,
                '<span aria-hidden="true" style="display:contents">%s</span>' % "".join(out),
                t_a,
                t_b,
                sw[h],
                plain=_h(hh) + (", le plus de changements d’outil" if h == busiest else ""),
            )
        )
    t_late = _ts(d, h1)
    if t_now > t_late and ctx.data.focus_between(t_late, t_now):
        last = min(t_now, max(f["t1"] for f in ctx.data.focus_between(t_late, t_now)))
        rows.append(
            row_end(
                "Après " + _h(h1),
                '<span aria-hidden="true">De %s à %s</span>' % (_h(h1), clock(datetime.fromtimestamp(last))),
                t_late,
                _ts(d + timedelta(1), 0),
                A.switches(ctx.data, t_late, t_now),
                " w5xo",
            )
        )
    hours = (
        '<section class="w5qw"><div class="w5qh"><h2 class="hx">Heure par heure</h2><div class="w5qs"><span><i style="background:#0A68DC"></i><b>%s</b> recopiées</span>'
        '<span><i style="background:#E07A3A"></i><b>%s</b> tapées</span><span><i style="background:#DCE3EE"></i>Le reste du travail</span></div></div>'
        '<div role="table" aria-label="Heure par heure"><div class="w5hh" role="row"><span role="columnheader"><span class="vh">Heure</span></span>'
        '<div class="w5hx" role="columnheader"><span class="vh">Minute par minute</span><span aria-hidden="true">:00</span><span aria-hidden="true">:15</span>'
        '<span aria-hidden="true">:30</span><span aria-hidden="true">:45</span></div>'
        '<span class="mt mono" role="columnheader">OUTILS</span><span role="columnheader"><span class="vh">Recopié</span></span></div>%s</div></section>'
    ) % (hm(total_rec), hm(total_typed), "".join(rows))

    # --- moments et logiciels
    mrows = "".join(
        '<div class="sr" style="grid-template-columns:140px 14px 1fr"><span class="h" style="text-align:left;color:#5F6470">%s – %s</span><span class="mk%s" aria-hidden="true"></span><span class="mtx">%s</span></div>'
        % (
            clock(datetime.fromtimestamp(m["t0"])),
            clock(datetime.fromtimestamp(m["t1"])),
            " k" if m["kind"] == "typed" else "",
            esc(m["text"]),
        )
        for m in A.moments(rec_today, d)
    )
    if not mrows:
        mrows = '<div class="sr" style="grid-template-columns:1fr"><span style="color:#6B7080">Rien de répétitif pour l’instant.</span></div>'
    t_end = min(t_now, _ts(d, 23, 59))
    at_ = A.app_time(ctx.data, _ts(d, 0), t_end)
    ar = A.app_recopied_time(ctx.data, rec_today, _ts(d, 0), t_end)
    top_t = max(at_.values()) if at_ else 1
    head = (
        '<div class="sr" role="row" style="grid-template-columns:150px 1fr 70px 56px"><span class="mt" role="columnheader">OUTIL</span><span class="mt" role="columnheader">TEMPS · PART RECOPIÉE</span>'
        '<span class="mt" role="columnheader" style="text-align:right">TEMPS</span><span class="mt" role="columnheader" style="text-align:right">RECOPIÉ</span></div>'
    )
    arows = []
    for a, t in at_.most_common(8):
        share = min(100, round(100 * ar.get(a, 0) / t))
        arows.append(
            '<div class="sr" role="row" style="grid-template-columns:150px 1fr 70px 56px"><span class="apn" role="cell" style="display:flex;align-items:center;gap:8px">%s<span>%s</span></span>'
            '<span role="cell" aria-hidden="true" style="display:flex;height:8px;border-radius:4px;overflow:hidden;background:#DCE3EE;width:%d%%"><i style="display:block;background:#0A68DC;width:%d%%"></i></span>'
            '<span class="h" role="cell" style="color:#121216">%s</span><span class="h" role="cell" style="color:#0A68DC">%s</span></div>'
            % (
                ic(a),
                esc(a),
                max(1, round(100 * t / top_t)),
                share,
                hm(t) if t >= 30 else "<%s1%smin" % (NB, NB),
                pct(share),
            )
        )
    more = [a for a, _ in at_.most_common()[8:]]
    if more:  # au-delà de 8 outils : nommés en une ligne plutôt qu'oubliés
        shown = ", ".join(esc(n) for n in more[:4]) + (" et %d autres" % (len(more) - 4) if len(more) > 4 else "")
        arows.append(
            '<div class="sr" role="row" style="grid-template-columns:1fr"><span role="cell" style="color:#6B7080;font-size:14px">'
            "Aussi%s: %s.</span></div>" % (NB, shown)
        )
    lists = (
        '<section class="sl"><div><h2>Les moments d’aujourd’hui</h2>%s</div><div><h2>Où passe ta journée</h2><div role="table" aria-label="Où passe ta journée">%s%s</div></div></section>'
        % (mrows, head, "".join(arows))
    )

    if not live:
        grey = "aujourd’hui."
    elif first is not None:
        grey = "depuis %s." % clock(datetime.fromtimestamp(max(first, _ts(d, 0))))
    elif ctx.audit.start == d and ctx.settings.get("started_at"):
        grey = "depuis %s." % clock(datetime.fromtimestamp(float(ctx.settings["started_at"])))
    elif h0 == 0:
        grey = "aujourd’hui."
    else:
        grey = "depuis %s." % _h(h0)
    body = lead(hm(total_rec), "recopiées à la main", grey) + curve + cards + hours + hover_icons(apps_seen) + lists
    return page("Aujourd’hui", "today", "today", body, banner=ctx.banner(), footer=ctx.footer())


# ===================================================================== Jour par jour


def _spark(vals: list[float], gid: str, top: float, dotted: bool = False, clip: float | None = None) -> str:
    n = len(vals)
    pts = (
        [(0.0, 78 - vals[0] / top * 60)]
        + [((i + 0.5) * 240 / n, 78 - v / top * 60) for i, v in enumerate(vals)]
        + [(240.0, 78 - vals[-1] / top * 60)]
    )
    d = smooth(pts)
    if dotted:
        return (
            '<svg viewBox="0 0 240 80" preserveAspectRatio="none" style="display:block;width:100%%;height:74px" aria-hidden="true"><path d="%s" fill="none" stroke="#0A68DC" '
            'stroke-opacity=".45" stroke-width="2" stroke-dasharray="1 6" stroke-linecap="round" vector-effect="non-scaling-stroke"></path></svg>'
        ) % d
    w = 240.0 if clip is None else clip * 240
    return (
        '<svg viewBox="0 0 240 80" preserveAspectRatio="none" style="display:block;width:100%%;height:74px" aria-hidden="true"><defs><linearGradient id="sg%s" x1="0" y1="0" x2="0" y2="1">'
        '<stop offset="0" stop-color="#0A68DC" stop-opacity=".25"></stop><stop offset="1" stop-color="#0A68DC" stop-opacity="0"></stop></linearGradient>'
        '<clipPath id="sc%s"><rect x="0" y="0" width="%.1f" height="80"></rect></clipPath></defs><g clip-path="url(#sc%s)"><path d="%s L240,80 L0,80 Z" fill="url(#sg%s)"></path>'
        '<path d="%s" fill="none" stroke="#0A68DC" stroke-width="2.5" stroke-linecap="round" vector-effect="non-scaling-stroke"></path></g></svg>'
    ) % (gid, gid, w, gid, d, gid, d)


def _weeks(days: list[date]) -> list[list[date]]:
    """Les jours groupés par semaine (lundi → dimanche)."""
    weeks: list[list[date]] = []
    for x in days:
        if not weeks or x.isocalendar()[:2] != weeks[-1][0].isocalendar()[:2]:
            weeks.append([])
        weeks[-1].append(x)
    return weeks


def days_page(ctx: Ctx) -> str:
    days = ctx.audit.days
    measured = ctx.measured
    if not measured:
        return empty(ctx, "days", "days", "Jour par jour", not_started(ctx))
    live = ctx.in_progress
    stats = {s.day: s for s in A.day_stats(ctx.data, measured)}
    total = sum(s.rec_s for s in stats.values())
    hours = {x: [m / 60 for m in stats[x].by_hour[ctx.h0 : ctx.h1]] for x in measured}
    top = max([max(v) for v in hours.values()] + [1])
    # moyennes et « le plus lourd » : seulement les jours terminés où l'ordinateur a servi
    full = ctx.full_days()
    base = full or measured
    usual = [statistics.mean(hours[x][i] for x in base) for i in range(ctx.h1 - ctx.h0)]
    heavy = max(full, key=lambda x: stats[x].rec_s) if full else None

    prog = "".join('<i class="%s"></i>' % ("d" if x < ctx.today else ("n" if x == ctx.today else "")) for x in days)
    weeks = _weeks(days)
    long_audit = len(weeks) > 6
    blocks = []
    for wi, wk in enumerate(weeks):
        if long_audit and all(x > ctx.today for x in wk) and wi > 0 and weeks[wi - 1][-1] > ctx.today:
            continue
        cards, coming = [], []
        for x in wk:
            if x > ctx.today:
                coming.append(day_short(x))
                cards.append(
                    '<div class="dy fu"><div class="dh"><span style="color:#6B7080">%s</span><em style="background:#F1F2F5;color:#5F6470">À venir</em></div><div class="ds">%s</div></div>'
                    % (day_short(x), _spark(usual or [0], "f%s" % x.toordinal(), top, dotted=True))
                )
                continue
            s = stats[x]
            now_day = x == ctx.today and live
            tag = ""
            if now_day:
                tag = '<em style="background:#0A68DC;color:#fff">Aujourd’hui</em>'
            elif x == heavy and len(full) > 1:
                tag = '<em style="background:#FFF1E8;color:#B4491E">Le plus lourd</em>'
            sub = ("jusqu’ici" if ctx.h0 == 0 else "depuis %d%sh" % (ctx.h0, NB)) if now_day else "recopiées"
            clip = None
            if now_day:
                clip = max(0.02, min(1.0, (ctx.now.hour + ctx.now.minute / 60 - ctx.h0) / (ctx.h1 - ctx.h0)))
            icons = "".join(ic(a, 16, a) for a in s.top_apps)
            cards.append(
                '<div class="dy%s"><div class="dh"><span>%s</span>%s</div><div class="dv">%s<small>%s</small></div><div class="ds">%s</div>'
                '<div class="df"><span class="otx">%s tapées</span><span class="ap">%s</span></div></div>'
                % (
                    " on" if now_day else "",
                    day_short(x),
                    tag,
                    hm(s.rec_s),
                    sub,
                    _spark(hours[x], "d%s" % x.toordinal(), top, clip=clip),
                    hm(s.typed_s),
                    icons,
                )
            )
        strip = '<p class="dfs">À venir%s: %s</p>' % (NB, ", ".join(coming)) if coming else ""
        when = ""
        if days[0].month != days[-1].month:  # sur plusieurs mois, « Lun. 5 » ne suffit plus : la semaine dit son mois
            a, b = wk[0], wk[-1]
            when = " · %s – %s" % (day_num(a) if a.month == b.month else day_month(a), day_month(b))
        blocks.append(
            '<div class="wk"><h2 class="hx">Semaine %d%s</h2></div><div class="dg">%s</div>%s'
            % (wi + 1, when, "".join(cards), strip)
        )

    # --- ce que ça coûte
    per_day = ctx.per_day()
    year_h = (per_day or 0) * YEAR_DAYS / 3600
    weeks_y = year_h / WEEK_HOURS
    cost = hourly_cost(ctx.settings, 0)
    show_eur = bool(ctx.settings.get("show_euros", True)) and cost > 0
    nb = max(0, min(52, round(weeks_y)))
    grid = "".join(
        '<i style="display:block;height:14px;border-radius:3px;background:%s"></i>' % (BLUE if i < nb else "#E6E7EB")
        for i in range(52)
    )
    euros = (
        (
            '<div style="display:flex;align-items:baseline;gap:8px;margin-top:16px"><span style="font-size:26px;font-weight:500;letter-spacing:-.03em">≈ %s</span>'
            '<span style="font-size:14px;color:#5F6470">par an, à %s/h</span></div>'
        )
        % (eur(round(year_h * cost, -1)), eur(cost))
        if show_eur and per_day is not None
        else ""
    )
    if per_day is None:
        big, sub = "—", "Calculé à la fin du premier jour."
    elif weeks_y < 0.5:
        big = "≈ %s" % plural(round(year_h), "heure") if year_h >= 1 else "Moins d’une heure"
        sub = "de travail par an."
    else:
        big, sub = "≈ %s" % plural(round(weeks_y), "semaine"), "de travail par an, soit ≈ %s%sh." % (num(year_h), NB)
    basis = (
        '<p class="fnote">D’après %s, %d jours travaillés par an et %d%sh par semaine.</p>'
        % (ctx.per_day_basis(), YEAR_DAYS, WEEK_HOURS, NB)
        if per_day is not None
        else ""
    )
    c1 = (
        '<div class="sc"><h2 class="t hx">Ce que ça coûte</h2><div class="bg">%s</div><div style="font-size:14.5px;color:#5F6470;margin-top:8px">%s</div>%s'
        '<div role="img" aria-label="%s de travail sur 52" style="display:grid;grid-template-columns:repeat(26,1fr);gap:3px;margin-top:20px">%s</div>'
        '<div class="mono" style="display:flex;justify-content:space-between;margin-top:8px;font-size:11px;color:#5F6470"><span>%s</span><span>52 semaines</span></div>%s</div>'
    ) % (big, sub, euros, plural(nb, "semaine"), grid, plural(nb, "semaine"), basis)
    # les 10 derniers jours ; le plus lourd y figure toujours
    shown = measured[-10:]
    if heavy is not None and heavy not in shown:
        shown = sorted(set(measured[-9:]) | {heavy})
    mxd = max(stats[x].rec_s for x in shown) or 1
    cols = []
    for x in shown:
        s = stats[x]
        hot = x == heavy
        cols.append(
            '<div style="display:flex;flex-direction:column;align-items:center;gap:8px;min-width:0"><div style="width:100%%;height:96px;display:flex;flex-direction:column;justify-content:flex-end">'
            '<div style="height:%.1f%%;display:flex;flex-direction:column;gap:0"><i style="display:block;flex:%d;border-radius:6px 6px 0 0;background:#E07A3A;opacity:%s"></i>'
            '<i style="display:block;flex:%d;border-radius:0 0 6px 6px;background:%s"></i></div></div><span style="font-size:12.5px;%s">%s</span></div>'
            % (
                100 * s.rec_s / mxd,
                round(s.typed_s / 60),
                "1" if hot else ".55",
                max(1, round((s.rec_s - s.typed_s) / 60)),
                BLUE if hot else "#A9C8F2",
                "color:#121216;font-weight:500" if hot else "color:#5F6470;",
                day_short(x),
            )
        )
    said = "; ".join("%s%s: %s" % (day_short(x), NB, hm(stats[x].rec_s)) for x in shown)
    if heavy is not None and stats[heavy].rec_s > 0:
        avg = statistics.mean(stats[x].rec_s for x in full)
        above = round(100 * (stats[heavy].rec_s - avg) / avg) if avg else 0
        heavy_t, heavy_x = (
            day_short(heavy),
            "%s recopiées%s"
            % (
                hm(stats[heavy].rec_s),
                ", %s au-dessus de la moyenne" % pct(above) if above > 0 and len(full) > 1 else "",
            ),
        )
    else:
        heavy_t = "—"
        heavy_x = "Connu à la fin du premier jour." if heavy is None else "Rien de recopié pour l’instant."
    c2 = (
        '<div class="sc"><h2 class="t hx">Le jour le plus lourd</h2><div class="bg">%s</div><div role="img" aria-label="Heures recopiées par jour%s: %s" style="display:grid;grid-template-columns:repeat(%d,1fr);gap:14px;margin-top:22px">%s</div>'
        '<div class="tx">%s</div></div>'
    ) % (heavy_t, NB, esc(said), len(cols), "".join(cols), heavy_x)

    # --- ce qui reste : une case par jour, ou par semaine au-delà de 40 jours
    finished = ctx.audit.status == "finished"
    left = 0 if finished else len([x for x in days if x > ctx.today])

    def done_share(x: date) -> float:
        if x < ctx.today or (finished and x <= ctx.today):
            return 1.0
        if x == ctx.today:
            return max(0.0, min(1.0, (ctx.now.hour + ctx.now.minute / 60 - ctx.h0) / (ctx.h1 - ctx.h0)))
        return 0.0

    groups = [[x] for x in days] if len(days) <= 40 else _weeks(days)
    rem = []
    for g in groups:
        p = round(100 * sum(done_share(x) for x in g) / len(g))
        bg = (
            BLUE if p >= 100 else ("#E6E7EB" if p <= 0 else "linear-gradient(90deg,#0A68DC %d%%,#E6E7EB %d%%)" % (p, p))
        )
        rem.append('<i style="display:block;height:95px;border-radius:8px;background:%s"></i>' % bg)
    end = ctx.audit.end
    if finished:
        rem_t, rem_x = "Terminé", ("Audit terminé le %s." % day_long(end) if end else "Audit terminé.")
    else:
        rem_t = plural(left, "jour") if left else "Dernier jour"
        if not end:
            rem_x = ""
        elif ctx.h1 >= 24:
            rem_x = "Fin de l’audit le %s au soir." % day_long(end)
        else:
            rem_x = "Fin de l’audit le %s, à %d%sh." % (day_long(end), ctx.h1, NB)
    c3 = (
        '<div class="sc"><h2 class="t hx">Ce qui reste</h2><div class="bg">%s</div><div role="img" aria-label="%s sur %d" style="display:grid;grid-template-columns:repeat(%d,1fr);gap:4px;margin-top:22px;height:101px">%s</div>'
        '<div class="mono" style="display:flex;justify-content:space-between;margin-top:8px;font-size:11px;color:#5F6470"><span>%s</span><span>%s</span></div>'
        '<div class="tx">%s</div></div>'
    ) % (
        rem_t,
        plural(len(measured), "jour mesuré", "jours mesurés"),
        len(days),
        len(groups),
        "".join(rem),
        plural(len(measured), "jour mesuré", "jours mesurés"),
        plural(len(days), "jour"),
        rem_x,
    )
    sb = '<section class="sb" style="margin-top:40px">%s%s%s</section>' % (c1, c2, c3)
    head = (
        '<div class="sr" role="row" style="grid-template-columns:70px 1fr 74px 64px"><span class="mt" role="columnheader">JOUR</span><span class="mt" role="columnheader">EN BREF</span>'
        '<span class="mt" role="columnheader" style="text-align:right">RECOPIÉ</span><span class="mt" role="columnheader" style="text-align:right">TAPÉ</span></div>'
    )
    rows = "".join(
        '<div class="sr" role="row" style="grid-template-columns:70px 1fr 74px 64px"><span class="h" role="rowheader" style="text-align:left;color:#5F6470">%s</span><span role="cell" style="font-size:13.5px">%s</span>'
        '<span class="h" role="cell" style="color:#121216">%s</span><span class="h" role="cell" style="color:%s">%s</span></div>'
        % (
            day_short(x),
            "En cours" if x == ctx.today and live else esc(stats[x].note),
            hm(stats[x].rec_s),
            ORANGE_TXT,
            hm(stats[x].typed_s),
        )
        for x in measured
    )
    sl = (
        '<section class="sl" style="grid-template-columns:1fr"><div><h2>Les jours, en bref</h2><div role="table" aria-label="Les jours, en bref">%s%s</div></div></section>'
        % (head, rows)
    )
    grey = "sur %d." % len(days) if len(measured) < len(days) else "."
    body = (
        lead(hd(total), "recopiées à la main, en %s" % plural(len(measured), "jour"), grey)
        + '<div class="pr2" aria-hidden="true" style="grid-template-columns:repeat(%d,1fr)">%s</div>'
        % (len(days), prog)
        + "".join(blocks)
        + sb
        + sl
    )
    return page("Jour par jour", "days", "days", body, banner=ctx.banner(), footer=ctx.footer())

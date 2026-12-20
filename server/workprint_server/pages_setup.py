"""Démarrage (première ouverture) et Paramètres."""

from __future__ import annotations

import json
from datetime import date

from . import icons_svg as S
from .config import DURATIONS, LEVELS_ORDER, audit_days, pause_label
from .labeling import Labeler
from .pages import Ctx, hourly_cost
from .ui import JOURS, LEVEL_GAIN, LEVELS, MASKED, NB, day_long, day_month, day_num, esc, ic, num, page, plural

ITEMS = [
    ("Les logiciels que tu utilises, et combien de temps", 0),
    ("Les passages d’un logiciel à l’autre", 0),
    ("Le nombre de copier-coller", 0),
    ("Le temps passé à taper", 0),
    ("Les corrections faites juste après un collage", 0),
    ("Le titre des fenêtres et les fichiers ouverts", 1),
    ("Les sites visités", 1),
    ("Les boutons cliqués", 1),
    ("Le texte copié", 2),
    ("Le texte tapé", 2),
    ("L’adresse des pages (sans paramètres)", 2),
    ("Une capture d’écran quand un copier-coller revient", 2),
]
LEVEL_CARDS = LEVELS
DUR_CHIPS = [
    ("5d", "5 jours", "5", "jours ouvrés", "Jour 5"),
    ("10d", "10 jours", "10", "jours ouvrés", "Jour 10"),
    ("1m", "1 mois", "1", "mois", "Mois 1"),
    ("6m", "6 mois", "6", "mois", "Mois 6"),
]
DOT = '<span class="nd" style="width:18px;height:18px;place-items:center;flex:none"><i style="display:block;width:6px;height:6px;border-radius:50%;background:#C9CBD1"></i></span>'


def _check(level_i: int, need: int, text: str, size: int = 14, pad: str = "") -> str:
    """Une ligne de « Ce qui est noté » : coche si le niveau la note, point sinon (et « non noté » pour les lecteurs d'écran)."""
    on = need <= level_i
    return (
        '<li class="lr wp-it%s" data-need="%d" style="grid-template-columns:20px 1fr;%s"><span class="ck">%s</span>%s'
        '<span style="font-family:inherit;font-size:%dpx">%s<span class="vh wp-st">%s</span></span></li>'
        % (
            "" if on else " off",
            need,
            pad or "border-top:1px solid #EEF0F3",
            S.CHECK,
            DOT,
            size,
            esc(text),
            ", noté" if on else ", non noté",
        )
    )


def first_day(ctx: Ctx) -> date:
    """Premier jour de l'audit s'il est lancé maintenant : aujourd'hui, l'audit commence au clic."""
    return ctx.today


def _never(texts) -> str:
    return "".join(
        '<li style="display:inline-flex;align-items:center;gap:7px;font-size:13px;color:#5F6470;white-space:nowrap">%s%s</li>'
        % (S.NEVER, t)
        for t in texts
    )


def start_page(ctx: Ctx) -> str:
    lv = LEVELS_ORDER.index(ctx.settings.get("level") or "detailed")
    cards = "".join(
        '<div role="radio" aria-checked="%s" tabindex="%d" class="wp-lv%s" data-lv="%s" data-i="%d"><div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px">'
        '<b style="font-weight:500;font-size:15.5px">%s</b>%s</div><div style="font-size:13px;color:#5F6470;margin-top:4px">%s</div></div>'
        % (
            "true" if i == lv else "false",
            0 if i == lv else -1,
            " on" if i == lv else "",
            key,
            i,
            name,
            '<span class="tag">Par défaut</span>' if key == "detailed" else "",
            sub,
        )
        for i, (key, name, sub) in enumerate(LEVEL_CARDS)
    )
    items = "".join(_check(lv, need, text) for text, need in ITEMS)
    never = _never(
        (
            "Jamais les mots de passe",
            "Jamais la navigation privée",
            "Jamais les logiciels et sites exclus",
            MASKED,
        )
    )
    dur_key = ctx.settings.get("duration") or "10d"
    sel = next((c for c in DUR_CHIPS if c[0] == dur_key), DUR_CHIPS[1])
    first = first_day(ctx)
    day1 = "aujourd’hui" if first == ctx.today else "%s %s" % (JOURS[first.weekday()], day_num(first))
    rows = []
    for k, label, _big, _unit, fin in DUR_CHIPS:
        last = audit_days(first, k)[-1]
        on = k == sel[0]
        rows.append(
            '<div role="radio" aria-checked="%s" tabindex="%d" class="wp-drow wp-dur%s" data-d="%s" data-fin="%s" data-end="%s">'
            '<b style="font-weight:500;font-size:15.5px">%s</b>%s<span class="wp-to">jusqu’au %s</span></div>'
            % (
                "true" if on else "false",
                0 if on else -1,
                " on" if on else "",
                k,
                fin,
                esc(day_long(last)),
                label,
                '<span class="tag">Par défaut</span>' if k == "10d" else "",
                esc(day_month(last)),
            )
        )
    sel_end = day_long(audit_days(first, sel[0])[-1])
    body = (
        '<div class="cc"><h1 class="ld">Combien de temps <mark>perds</mark>-tu chaque jour%s?</h1></div>'
        '<div class="bl wp-hero">%s<div class="nw" style="left:10%%;top:52%%"></div><span class="pt" style="left:10%%;top:52%%"></span><span class="pl b s" style="left:10%%;top:44%%">Jour 1 · %s</span>'
        '<span class="pl e" style="left:86%%;top:38%%"><span class="wp-fin">%s</span> · Rapports et données</span></div>'
        '<section class="sb wp-start" style="margin-top:20px"><div class="sc" style="grid-column:span 2"><h2 class="t hx" id="wp-noted">Ce qui est noté</h2>'
        '<div role="radiogroup" aria-labelledby="wp-noted" style="display:grid;grid-template-columns:repeat(3,1fr);gap:10px;margin-top:14px">%s</div>'
        '<ul class="wp-list" style="display:grid;grid-template-columns:1fr 1fr;grid-auto-flow:column;grid-template-rows:repeat(6,auto);column-gap:28px;margin-top:16px">%s</ul>'
        '<ul class="wp-list" style="display:flex;flex-wrap:wrap;gap:10px 22px;margin-top:16px;padding-top:14px;border-top:1px solid #E6E7EB">%s</ul></div>'
        '<div class="sc wp-audit"><h2 class="t hx" id="wp-dur">Durée de l’audit</h2>'
        '<div role="radiogroup" aria-labelledby="wp-dur" class="wp-drows">%s</div>'
        '<div class="wp-when">Dès que tu lances l’audit, jusqu’au <b class="wp-end">%s</b><span>Ensuite, les week-ends et jours fériés ne comptent pas.</span></div></div></section>'
        '<div style="display:flex;flex-direction:column;align-items:center;gap:18px;margin-top:40px"><label class="wp-ok" style="display:flex;align-items:center;gap:12px;font-size:14.5px;cursor:pointer;user-select:none">'
        '<input type="checkbox" class="wp-okc"><span class="box" aria-hidden="true" style="display:grid;place-items:center;width:22px;height:22px;border-radius:6px"><span class="tick" style="line-height:0">%s</span></span>'
        "J’ai compris ce qui est noté, et tout reste sur cet ordinateur.</label>"
        '<button type="button" class="bt wp-go" disabled aria-describedby="wp-why" style="font-size:16px;padding:16px 34px;background:#E6E7EB;color:#5F6470;border-color:#E6E7EB;cursor:not-allowed">Lancer l’audit</button>'
        '<p class="wp-why" id="wp-why">Coche la case ci-dessus pour lancer l’audit.</p><p class="wp-msg" role="alert" hidden></p></div>'
    ) % (
        NB,
        S.START_CURVE,
        esc(day1),
        sel[4],
        cards,
        items,
        never,
        "".join(rows),
        esc(sel_end),
        S.TICK,
    )
    return page("Démarrage", "setup", "start", body, script="start", show_tabs=False)


def _points(ctx: Ctx, days: list[date]) -> list[tuple[str, date, date]]:
    """Frise : (étiquette, premier jour, dernier jour), un point par jour ou par semaine au-delà de 20 jours."""
    if len(days) <= 20:
        return [("Jour %d" % (i + 1), d, d) for i, d in enumerate(days)]
    weeks: list[list[date]] = []
    for d in days:
        if not weeks or d.isocalendar()[:2] != weeks[-1][0].isocalendar()[:2]:
            weeks.append([])
        weeks[-1].append(d)
    return [("Sem. %d" % (i + 1), w[0], w[-1]) for i, w in enumerate(weeks)]


def _edge(pos: float) -> str:
    """Étiquette près d'un bord de la frise : alignée sur ce bord pour ne pas sortir de l'écran."""
    return " e" if pos > 80 else " s" if pos < 20 else ""


def _frise(ctx: Ctx, days: list[date], upcoming: bool, finished: bool) -> str:
    points = _points(ctx, days)
    k = len(points)
    if not k:
        return ""
    if upcoming:
        cur = 0
    elif finished:
        cur = k - 1
    else:
        # le dernier point déjà commencé (un samedi ou un jour férié : le dernier jour ouvré passé)
        cur = max((i for i, p in enumerate(points) if p[1] <= ctx.today), default=0)
    x = lambda i: (i + 0.5) * 100 / k  # noqa: E731
    parts = [
        '<i style="position:absolute;left:0;width:%.1f%%;top:119px;height:3px;background:#0A68DC;border-radius:0 2px 2px 0"></i>'
        % x(cur),
        '<i style="position:absolute;left:%.1f%%;right:0;top:119px;border-top:3px dotted #9DC0EE"></i>' % x(cur),
    ]
    for i, (_lab, first, _last) in enumerate(points):
        if i == cur:
            continue
        done = first <= ctx.today and not upcoming
        style = "background:#0A68DC" if done else "background:#F5F5F7;border:2px solid #8A8F9C"
        parts.append(
            '<span style="position:absolute;left:%.1f%%;top:120px;width:12px;height:12px;border-radius:50%%;%s;transform:translate(-50%%,-50%%)"></span>'
            % (x(i), style)
        )
    if upcoming:
        here = "Début · %s" % points[cur][0]
    elif finished:
        here = "Fin de l’audit"
    else:
        here = "Aujourd’hui · %s" % points[cur][0]
    parts.append(
        '<span class="pt" style="left:%.1f%%;top:120px"></span><span class="pl b%s" style="left:%.1f%%;top:100px">%s</span>'
        % (x(cur), _edge(x(cur)), x(cur), here)
    )
    if cur != k - 1:
        far = x(k - 1) - x(cur) > 25  # sinon les deux étiquettes se chevauchent : celle-ci passe au-dessus
        parts.append(
            '<span class="pl%s" style="left:%.1f%%;top:%dpx">Rapport final</span>'
            % (_edge(x(k - 1)), x(k - 1), 100 if far else 52)
        )
    step = 1 if k <= 12 else max(1, k // 10)
    for i, (lab, _, _) in enumerate(points):
        now = i == cur
        if i % step == 0 or now or i == k - 1:
            parts.append(
                '<span class="ax%s" style="left:%.1f%%;top:136px;margin-top:0;%s">%s</span>'
                % (
                    (" now" if now else " end") + (" s" if i == 0 else " e" if i == k - 1 else "")
                    if now or i in (0, k - 1)
                    else "",
                    x(i),
                    "color:#121216" if now else "",
                    lab,
                )
            )
    return (
        '<div class="bl wp-frise" role="img" aria-label="%s, sur %s" style="height:170px;margin-top:40px">%s</div>'
        % (
            esc(here),
            plural(len(days), "jour"),
            "".join(parts),
        )
    )


def _pause_label(ctx: Ctx) -> str:
    return pause_label(ctx.today)


def settings_page(ctx: Ctx) -> str:
    au = ctx.audit
    days = au.days
    n = len(days)
    idx = au.day_index or 0
    finished = au.status == "finished"
    upcoming = bool(days) and days[0] > ctx.today and not finished
    measured = len(ctx.measured)
    if upcoming:
        title = "Audit prêt, début <mark>%s</mark>." % day_long(days[0])
    elif finished and not measured:
        title = "Audit arrêté avant son <mark>premier jour</mark>."
    elif finished:
        title = "Audit terminé, <mark>%s</mark>." % plural(measured, "jour mesuré", "jours mesurés")
    elif au.paused():
        title = "Audit en pause, <mark>Jour %d</mark> sur %d." % (idx, n)
    else:
        title = "Audit en cours, <mark>Jour %d</mark> sur %d." % (idx, n)
    frise = _frise(ctx, days, upcoming, finished)
    paused = au.paused()
    # la durée ne peut pas devenir plus courte que les jours déjà commencés
    start = au.start
    lens = {k: len(audit_days(start, k)) for k in DURATIONS} if start else {}
    if paused:
        pause = '<button type="button" class="bt wp-ib" data-act="resume">%sReprendre</button>' % S.PLAY
    elif upcoming:
        pause = ""
    else:
        pause = '<button type="button" class="bt wp-ib" data-act="pause" data-long="%s">%sMettre en pause</button>' % (
            esc(_pause_label(ctx)),
            S.PAUSE,
        )
    actions = (
        (
            '<div class="ca wp-actions" style="margin-top:34px">%s<button type="button" class="bt" data-act="duration" data-elapsed="%d" data-lens="%s">Changer la durée</button>'
            '<button type="button" class="bt" data-act="stop"%s style="color:#B4232C">%s</button></div>'
        )
        % (
            pause,
            measured,
            esc(json.dumps(lens)),
            ' data-cancel="1"' if upcoming else "",
            "Annuler l’audit" if upcoming else "Arrêter l’audit",
        )
        if au.status == "running"
        else ""
    )
    lv = LEVELS_ORDER.index(au.level)
    gain = {"essential": "", **LEVEL_GAIN}
    chips = "".join(
        '<button type="button" class="wp-lvc%s" aria-pressed="%s" data-lv="%s" data-i="%d" data-name="%s" data-gain="%s">%s</button>'
        % (" on" if i == lv else "", "true" if i == lv else "false", key, i, name, esc(gain[key]), name)
        for i, (key, name, _) in enumerate(LEVEL_CARDS)
    )
    shown = [(t, need) for t, need in ITEMS if need <= max(1, lv)]
    items = "".join(_check(lv, need, t, 13.5, "padding:7px 0") for t, need in shown)
    extra = (
        ""
        if lv == 2
        else '<p style="font-size:12.5px;color:#5F6470;margin:10px 0 0;line-height:1.45">Complet ajoute %s.</p>'
        % LEVEL_GAIN["complete"]
    )
    c1 = (
        '<div class="sc"><h2 class="t hx" id="wp-lvt">Ce qui est noté</h2><div role="group" aria-labelledby="wp-lvt" style="display:flex;gap:6px;margin-top:14px">%s</div><ul class="wp-list" style="margin-top:12px">%s</ul>%s'
        '<div style="margin-top:8px;padding-top:6px;border-top:1px solid #E6E7EB"><div style="display:flex;align-items:center;gap:8px;font-size:12.5px;color:#5F6470;margin-top:6px">%sJamais les mots de passe ni la navigation privée</div>'
        '<div style="display:flex;align-items:center;gap:8px;font-size:12.5px;color:#5F6470;margin-top:6px">%s%s</div></div></div>'
    ) % (chips, items, extra, S.LOCK, S.SHIELD, MASKED)
    erase_on = au.erase_on
    erase_txt = (
        (
            "Supprime les relevés le %s, %d jours après la fin de l’audit."
            % (day_month(erase_on), int(ctx.settings.get("erase_after_days") or 30))
        )
        if erase_on
        else "Supprime les relevés 30 jours après la fin de l’audit."
    )
    on = bool(ctx.settings.get("erase_at_end", True))
    c2 = (
        '<div class="sc"><h2 class="t hx">Options</h2><div style="margin-top:12px"><div style="display:flex;justify-content:space-between;align-items:center;gap:16px;padding:14px 0;border-top:1px solid #E6E7EB">'
        '<span><span id="wp-erl" style="display:block;font-size:14.5px">Effacer à la fin</span><span id="wp-erd" style="display:block;font-size:13px;color:#5F6470;margin-top:3px">%s</span></span>'
        '<span class="tg%s wp-toggle" role="switch" tabindex="0" aria-checked="%s" aria-labelledby="wp-erl" aria-describedby="wp-erd" data-key="erase_at_end"></span></div></div>'
        '<p class="wp-msg" role="alert" hidden></p></div>'
    ) % (erase_txt, " on" if on else "", "true" if on else "false")
    cost = hourly_cost(ctx.settings)
    show_eur = bool(ctx.settings.get("show_euros", True))
    shown_cost = num(cost).replace(NB, "")
    c3 = (
        '<div class="sc"><h2 class="t hx"><label for="wp-costin">Coût horaire</label></h2><div class="bg"><input class="wp-num wp-costin" id="wp-costin" type="number" min="0" max="500" value="%s" style="width:%sch" aria-describedby="wp-costx"><small>€/h</small></div>'
        '<div class="tx" id="wp-costx">Sert à traduire les heures en euros, sur Jour par jour et dans le rapport. À 0, aucun montant n’est affiché.</div><p class="wp-msg" role="alert" hidden></p>'
        '<div style="display:flex;gap:8px;margin-top:18px"><button type="button" class="cp wp-eur" data-on="%d" style="padding:8px 14px;color:#5F6470">%s</button></div></div>'
    ) % (
        shown_cost,
        len(shown_cost) + 0.2,
        1 if show_eur else 0,
        "Ne pas afficher d’euros" if show_eur else "Afficher les euros",
    )
    excl = ctx.settings.get("excluded") or []
    erows = "".join(
        '<div class="sr" style="grid-template-columns:minmax(0,1fr) auto"><span class="wp-exn" style="display:inline-flex;align-items:center;gap:7px;white-space:nowrap">%s<span>%s</span></span>'
        '<button type="button" class="h wp-unex" data-key="%s" aria-label="Retirer %s" style="color:#5F6470">Retirer</button></div>'
        % (
            ic(e.get("label") or e.get("key"), 16),
            esc(e.get("label") or e.get("key")),
            esc(e.get("key")),
            esc(e.get("label") or e.get("key")),
        )
        for e in excl
    )
    # ce qui a déjà été vu sur ce PC, une fois chacun : un nom au hasard n'exclurait rien
    lab = Labeler(ctx.db.labels())
    taken = {str(e.get(k) or "").lower() for e in excl for k in ("key", "label")}
    found: dict[str, str] = {}
    for f in ctx.data.focus:
        exe = (f["app"] or "").lower()
        if exe in ("", "inconnu"):  # programme non identifié : rien à exclure
            continue
        if f["label"] and f["label"] not in found:
            site = exe in lab.browsers and f["label"] != lab.app(exe)[0]
            found[f["label"]] = "Site" if site else "Logiciel"
    picks = sorted(
        ((k, n) for n, k in found.items() if n.lower() not in taken),
        key=lambda kn: (kn[0] != "Logiciel", kn[1].lower()),
    )
    items = "".join(
        '<label class="wp-pi" data-name="%s"><input type="checkbox" value="%s">%s<span>%s</span><small>%s</small></label>'
        % (esc(n.lower()), esc(n), ic(n, 18), esc(n), kind)
        for kind, n in picks
    )
    if picks:
        pick = (
            '%s<div class="wp-picks" role="group" aria-label="Logiciels et sites vus sur cet ordinateur">%s</div>'
            '<div class="wp-pf"><button type="button" class="bt wp-exgo" disabled>Exclure</button>'
            '<button type="button" class="h wp-excancel">Annuler</button><span class="wp-err" role="alert"></span></div>'
        ) % (
            '<input type="search" class="wp-text wp-find" placeholder="Chercher" aria-label="Chercher un logiciel ou un site">'
            if len(picks) > 8
            else "",
            items,
        )
    else:
        pick = '<p class="wp-none">Les logiciels et sites apparaîtront ici dès que tu les auras utilisés.</p>'
    add = (
        '<div class="sr" style="grid-template-columns:1fr"><button type="button" class="wp-add" aria-expanded="false" aria-controls="wp-pick">'
        "+ Exclure un logiciel ou un site</button></div>"
        '<div class="wp-pick" id="wp-pick" hidden>%s</div>'
    ) % pick
    data_rows = (
        '<div class="sr" style="grid-template-columns:1fr auto"><span>Emplacement</span><span class="h" style="color:#5F6470">Cet ordinateur uniquement</span></div>'
        '<div class="sr" style="grid-template-columns:1fr auto"><span>Envoi sur internet</span><span class="h" style="color:#5F6470">Aucun</span></div>'
        '<div class="sr" style="grid-template-columns:1fr auto"><span>Format du rapport</span><span class="h" style="color:#5F6470">PDF, via l’impression du navigateur</span></div>'
        '<button type="button" class="sr wp-erase" style="grid-template-columns:1fr auto"><span style="color:#B4232C">Tout effacer maintenant</span><span class="h" style="color:#B4232C" aria-hidden="true">→</span></button>'
    )
    sl = (
        '<section class="sl"><div><h2>Logiciels et sites exclus</h2>%s%s</div><div><h2>Données</h2>%s</div></section>'
        % (
            erows,
            add,
            data_rows,
        )
    )
    modal = (
        '<div class="wp-ov" style="display:none"><div class="wp-bk"></div><div class="wp-dlg" role="dialog" aria-modal="true" aria-labelledby="wp-dt" aria-describedby="wp-dp">'
        '<h2 class="wp-dt" id="wp-dt"></h2><p class="wp-dp" id="wp-dp"></p><div class="wp-dx"></div><p class="wp-dn" id="wp-dn"></p>'
        '<div class="wp-db"><button type="button" class="cp wp-no" style="padding:9px 18px">Annuler</button><button type="button" class="bt wp-yes" style="padding:10px 20px">OK</button></div></div></div>'
    )
    body = (
        '<div class="cc"><h1 class="ld">%s</h1></div>' % title
        + frise
        + actions
        + '<section class="sb wp-set" style="margin-top:30px">%s%s%s</section>' % (c1, c2, c3)
        + sl
        + modal
    )
    return page("Paramètres", "setup", "settings", body, script=("modal", "settings"), banner=ctx.banner())

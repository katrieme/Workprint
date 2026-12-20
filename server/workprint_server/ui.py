"""Briques communes des pages : gabarit, navigation, icônes, formats français.

Toute chaîne qui vient de la base (noms de logiciels, titres, textes) passe par `esc()`.
"""

from __future__ import annotations

import html
from datetime import date
from pathlib import Path
from urllib.parse import quote

from . import icons_svg as S

JOURS_COURTS = ["Lun.", "Mar.", "Mer.", "Jeu.", "Ven.", "Sam.", "Dim."]
JOURS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
MOIS = [
    "janvier",
    "février",
    "mars",
    "avril",
    "mai",
    "juin",
    "juillet",
    "août",
    "septembre",
    "octobre",
    "novembre",
    "décembre",
]
STATIC = Path(__file__).parent / "static"


def stamp() -> str:
    """Change quand un fichier statique change : force le navigateur à recharger CSS et JS."""
    return "%x" % int(max((f.stat().st_mtime for f in STATIC.rglob("*") if f.is_file()), default=0))


TABS = [
    ("today", "/", "Aujourd’hui"),
    ("days", "/jours", "Jour par jour"),
    ("overview", "/ensemble", "Vue d’ensemble"),
    ("data", "/donnees", "Données"),
]


def esc(s: object) -> str:
    return html.escape(str(s if s is not None else ""), quote=True)


# -- formats -----------------------------------------------------------------------------

NB = "\u202f"  # espace fine insécable : « 2 h 40 », « 19 % », « 35 €/h », « recopier ? »


def hm(sec: float) -> str:
    """2 h 40 · 21 min"""
    m = int(round(sec / 60))
    if m < 60:
        return "%d%smin" % (m, NB)
    h, m = divmod(m, 60)
    return "%d%sh%s%02d" % (h, NB, NB, m)


def hd(sec: float) -> str:
    """10,8 h · 42 min (moins d'une heure : en minutes, pour ne jamais afficher « 0,0 h »)"""
    if sec < 3570:  # 0,99 h s'arrondirait à « 1,0 h »
        return hm(sec)
    return ("%.1f" % (sec / 3600)).replace(".", ",") + NB + "h"


def dur(sec: float) -> str:
    """14 s · 1 min · 1 min 21"""
    s = int(round(sec))
    if s < 60:
        return "%d%ss" % (s, NB)
    m, s = divmod(s, 60)
    return "%d%smin" % (m, NB) if s == 0 else "%d%smin%s%02d" % (m, NB, NB, s)


def num(n: float) -> str:
    """19 285"""
    return f"{int(round(n)):,}".replace(",", NB)


def pct(n: float) -> str:
    """19 %"""
    return "%d%s%%" % (round(n), NB)


def eur(n: float) -> str:
    """1 250 €"""
    return num(n) + NB + "€"


def day_short(d: date) -> str:
    """Lun. 1er · Mar. 2"""
    return "%s %s" % (JOURS_COURTS[d.weekday()], day_num(d))


def day_num(d: date) -> str:
    """1er, 2, 3… (le premier du mois s'écrit « 1er »)."""
    return "1er" if d.day == 1 else str(d.day)


def day_month(d: date) -> str:
    """1er juillet · 14 juillet"""
    return "%s %s" % (day_num(d), MOIS[d.month - 1])


def day_long(d: date) -> str:
    """lundi 1er juin"""
    return "%s %s" % (JOURS[d.weekday()], day_month(d))


def clock(t) -> str:
    """9 h 05 · 7 h (sans zéro devant l'heure)."""
    return "%d%sh%s%02d" % (t.hour, NB, NB, t.minute) if t.minute else "%d%sh" % (t.hour, NB)


def plural(n: int, one: str, many: str | None = None) -> str:
    """1 jour · 3 jours · 0 jour · 1 250 jours (en français, zéro prend le singulier)."""
    return "%s %s" % (num(n), one if abs(n) < 2 else (many or one + "s"))


# -- niveaux de collecte : les mêmes mots partout (pied de page, rapport, Démarrage, Paramètres) --

# ce que chaque niveau ajoute au précédent
LEVEL_GAIN = {
    "detailed": "les fenêtres, fichiers, sites et boutons cliqués",
    "complete": "le texte copié et tapé, l’adresse des pages (sans paramètres) et des captures quand un copier-coller revient",
}
LEVELS = [
    ("essential", "Essentiel", "Les gestes, sans contenu"),
    ("detailed", "Détaillé", "Plus " + LEVEL_GAIN["detailed"]),
    ("complete", "Complet", "Plus " + LEVEL_GAIN["complete"]),
]
LEVEL_NAMES = {k: n for k, n, _ in LEVELS}
MASKED = "IBAN, cartes et n° de sécu masqués"


def level_sentence(level: str) -> str:
    """« Niveau Détaillé : les gestes, plus les fenêtres, fichiers, sites et boutons cliqués. »"""
    what = {
        "essential": "les gestes, sans contenu",
        "detailed": "les gestes, plus " + LEVEL_GAIN["detailed"],
        "complete": "les gestes, %s, plus %s" % (LEVEL_GAIN["detailed"], LEVEL_GAIN["complete"]),
    }
    level = level if level in what else "detailed"
    return "Niveau %s%s: %s." % (LEVEL_NAMES[level], NB, what[level])


# -- icônes des logiciels ------------------------------------------------------------------


def icon_url(label: str) -> str:
    return "/icone/" + quote(label, safe="")


def ic(label: str, size: int = 18, alt: str = "") -> str:
    """Icône d'un logiciel. `alt` : son nom, quand l'icône est seule à le dire."""
    return '<img src="%s" width="%d" height="%d" alt="%s" style="flex:none;display:block;border-radius:4px">' % (
        esc(icon_url(label)),
        size,
        size,
        esc(alt),
    )


def chip(label: str, size: int = 18) -> str:
    return '<span class="zq-ap">%s<span>%s</span></span>' % (ic(label, size), esc(label))


ARROW = '<span class="arw" aria-hidden="true">→</span>'


def chain(names, size: int = 18, labels: bool = True) -> str:
    """Trajet : les logiciels l'un après l'autre. Sans les noms, chaque icône a son nom pour texte."""
    parts = [chip(n, size) if labels else '<span class="zq-ap">%s</span>' % ic(n, size, n) for n in names]
    label = "" if labels else ' role="img" aria-label="%s"' % esc(" → ".join(names))
    return '<span class="zq-ch"%s>%s</span>' % (label, ARROW.join(parts))


def pill_chain(names, on: str | None = None) -> str:
    """Trajet en pastilles (carte « Ce qui a pris le plus de temps »)."""
    out = []
    for n in names:
        style = (
            "background:#fff;color:#0A68DC;box-shadow:0 0 0 1.5px #0A68DC;font-weight:500"
            if n == on
            else "background:#fff;color:#121216;box-shadow:0 0 0 1px #DADBE0"
        )
        out.append(
            '<span class="pll" style="display:inline-flex;align-items:center;gap:8px;padding:5px 11px 5px 6px;border-radius:999px;font-size:13px;%s">%s<span>%s</span></span>'
            % (style, ic(n, 18), esc(n))
        )
    arrow = '<span class="arw2" aria-hidden="true">→</span>'
    return '<div style="display:flex;flex-wrap:wrap;align-items:center;gap:6px">%s</div>' % arrow.join(out)


def hover_icons(labels) -> str:
    """Icône dans l'infobulle des cases minute (une règle par logiciel présent)."""
    rules = []
    for a in sorted(set(labels)):
        if not a:
            continue
        rules.append(
            '.w5hc i[data-a="%s"]:hover:before{background-image:url("%s")}' % (css_str(a), css_str(icon_url(a)))
        )
    return "<style>%s</style>" % "".join(rules)


def css_str(s: str) -> str:
    """Texte sûr dans une chaîne CSS : tout ce qui n'est pas une lettre ou un chiffre ASCII devient « \\HH »."""
    return "".join(c if c.isascii() and c.isalnum() else "\\%x " % ord(c) for c in s)


# Outils en ligne connus : une pastille à leur couleur, puisque rien n'est téléchargé (pas de favicon).
TOOL_COLORS = {
    "gmail": "#EA4335",
    "google docs": "#4285F4",
    "google sheets": "#0F9D58",
    "google slides": "#F4B400",
    "google drive": "#1FA463",
    "google agenda": "#4285F4",
    "google meet": "#00897B",
    "google": "#4285F4",
    "youtube": "#FF0000",
    "microsoft 365": "#D83B01",
    "sharepoint": "#038387",
    "onedrive": "#0364B8",
    "notion": "#191919",
    "chatgpt": "#10A37F",
    "claude": "#D97757",
    "hubspot": "#FF7A59",
    "salesforce": "#00A1E0",
    "pennylane": "#00B386",
    "qonto": "#1D1D1B",
    "slack": "#4A154B",
    "linkedin": "#0A66C2",
    "dropbox": "#0061FF",
    "trello": "#0079BF",
    "canva": "#00C4CC",
    "figma": "#1E1E1E",
    "dribbble": "#EA4C89",
    "whatsapp": "#25D366",
}


def letter_tile(label: str) -> str:
    """Icône de secours : la première lettre, sur la couleur de l'outil s'il est connu, sinon sur du gris."""
    name = label.strip()
    color = TOOL_COLORS.get(name.lower())
    letter = esc("?" if name == "Non identifié" else (name[:1] or "?").upper())
    bg, ink = (color, "#FFFFFF") if color else ("#E3E5EA", "#4A4F5C")
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="32" height="32" viewBox="0 0 32 32">'
        '<rect width="32" height="32" rx="8" fill="%s"/>'
        '<text x="16" y="21.5" text-anchor="middle" font-family="Segoe UI,Arial,sans-serif" font-size="16" font-weight="600" fill="%s">%s</text></svg>'
    ) % (bg, ink, letter)


# -- gabarit --------------------------------------------------------------------------------


def nav(active: str, show_tabs: bool = True) -> str:
    pills = "".join(
        '<a%s href="%s">%s</a>' % (' class="on" aria-current="page"' if k == active else "", href, label)
        for k, href, label in TABS
    )
    if not show_tabs:
        return (
            '<header class="nav"><div style="justify-self:start"><a class="brand" href="/">%sWorkprint</a></div><span></span><div class="tools"></div></header>'
            % S.BRAND
        )
    return (
        '<header class="nav"><div style="justify-self:start;display:flex;align-items:center;gap:16px"><a class="brand" href="/">%sWorkprint</a></div>\n'
        '<nav class="pills" aria-label="Pages">%s</nav>\n'
        '<div class="tools"><a class="set%s" href="/parametres"%s>%sParamètres</a></div></header>'
    ) % (
        S.BRAND,
        pills,
        " on" if active == "settings" else "",
        ' aria-current="page"' if active == "settings" else "",
        S.GEAR,
    )


# feuilles de chaque page, après common.css (Données reprend celle de Vue d'ensemble)
SHEETS = {"data": ("overview", "data"), "setup": ()}


def stylesheets(names) -> str:
    v = stamp()
    return "".join('<link rel="stylesheet" href="/static/css/%s.css?v=%s">' % (n, v) for n in names)


def scripts(names) -> str:
    v = stamp()
    return "".join('<script src="/static/js/%s.js?v=%s"></script>' % (n, v) for n in names)


def page(
    title: str,
    css: str,
    active: str,
    body: str,
    script: str | tuple = "",
    show_tabs: bool = True,
    banner: str = "",
    footer: str = "",
) -> str:
    sheets = ["common", *SHEETS.get(css, (css,)), "app", "responsive"]
    js = (script,) if isinstance(script, str) and script else tuple(script or ())
    return (
        '<!DOCTYPE html>\n<html lang="fr"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>%s · Workprint</title><link rel="icon" href="/static/favicon.svg?v=%s">%s</head><body><div class="g">%s%s<main>%s</main>%s</div>%s</body></html>'
    ) % (esc(title), stamp(), stylesheets(sheets), banner, nav(active, show_tabs), body, footer, scripts(js))


def lead(mark: str, rest: str, grey: str = "") -> str:
    sep = "" if grey[:1] in (".", ",", "…") else " "
    g = '%s<span class="ldg">%s</span>' % (sep, grey) if grey else ""
    return '<div class="cc"><h1 class="ld"><mark>%s</mark> %s%s</h1></div>' % (mark, rest, g)


def smooth(pts) -> str:
    """Courbe lisse qui ne dépasse jamais les points (cubique monotone, Fritsch-Carlson) :
    pas de creux sous zéro avant une montée, pas de bosse au-dessus d'un plateau."""
    pts = list(pts)
    d = "M%.1f,%.1f" % pts[0]
    n = len(pts)
    if n < 2:
        return d
    dx = [pts[i + 1][0] - pts[i][0] for i in range(n - 1)]
    sl = [(pts[i + 1][1] - pts[i][1]) / dx[i] if dx[i] else 0.0 for i in range(n - 1)]
    m = [sl[0]] + [0.0 if sl[i - 1] * sl[i] <= 0 else (sl[i - 1] + sl[i]) / 2 for i in range(1, n - 1)] + [sl[-1]]
    for i in range(n - 1):
        if sl[i] == 0:
            m[i] = m[i + 1] = 0.0
            continue
        a, b = m[i] / sl[i], m[i + 1] / sl[i]
        if a * a + b * b > 9:
            t = 3 / (a * a + b * b) ** 0.5
            m[i], m[i + 1] = t * a * sl[i], t * b * sl[i]
    for i in range(n - 1):
        (x1, y1), (x2, y2), h = pts[i], pts[i + 1], dx[i] / 3
        d += " C%.1f,%.1f %.1f,%.1f %.1f,%.1f" % (x1 + h, y1 + m[i] * h, x2 - h, y2 - m[i + 1] * h, x2, y2)
    return d

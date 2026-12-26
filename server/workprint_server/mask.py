"""Masquage des données sensibles : un IBAN devient [IBAN], une carte [CARTE], un n° de sécu [N° SÉCU],
un NAS canadien [NAS].

Appliqué au moment d’écrire dans la base (db.record), avant tout stockage, et avant de couper un
texte trop long. On ne masque que ce qui se vérifie :

- IBAN : code pays + 2 chiffres de clé, longueur exacte du pays, clé modulo 97. Il est cherché
  partout, même collé à un mot (« IBANFR76… ») ou coupé par des espaces, points, tirets ou tabulations.
- Carte : 13 à 19 chiffres, préfixe d’un réseau de cartes, clé de Luhn. Les cartes sont cherchées
  cellule par cellule (une tabulation, un retour à la ligne, « ; », « , » ou plusieurs espaces
  séparent deux valeurs d’un tableau), en commençant au début d’un groupe de chiffres et en
  préférant le numéro le plus long : un téléphone, un code postal ou un SIRET voisins restent intacts.
  La date d’expiration et le cryptogramme qui suivent une carte sont masqués avec elle.
- NIR : 13 chiffres plausibles (sexe, mois, département), suivis ou non de la clé (97 − n mod 97).
- NAS (numéro d’assurance sociale, Canada) : 9 chiffres, clé de Luhn. Un SIREN a la même forme et la même
  clé : le NAS n’est donc masqué qu’après son libellé (« NAS », « SIN »…), dans une colonne de tableau
  qui porte ce libellé, ou écrit avec des tirets.

Les chiffres peuvent être séparés par des espaces (y compris insécables), des points ou des tirets.
"""

from __future__ import annotations

import re

# Séparateurs à l'intérieur d'un numéro (un seul à la fois entre deux groupes de chiffres).
INNER = " .\\-\u00a0\u202f\u2007"
# Pour l'IBAN, la tabulation est aussi acceptée : sa clé modulo 97 et sa longueur exacte suffisent.
IBAN_RUN = re.compile(r"[A-Za-z0-9]+(?:[\t%s]{1,2}[A-Za-z0-9]+)*" % INNER)
# Une cellule : ce qui est entre deux tabulations, retours à la ligne, « ; », « , », « | » ou 2 espaces et plus.
CELL_SPLIT = re.compile(r"[\t\r\n\v\f;,|]|[ \u00a0\u202f\u2007]{2,}")
DIGIT_RUN = re.compile(r"\d+(?:[%s]\d+)*" % INNER)
DIGIT_GROUP = re.compile(r"\d+")

_S = "[\t%s]{0,2}" % INNER
NIR_RE = re.compile(
    rf"(?<![0-9A-Za-z])(?P<body>[12]{_S}\d\d{_S}(?:0[1-9]|1[0-2]|20|3\d|4[0-2]|[5-9]\d){_S}(?:\d\d|2[AB]){_S}\d{{3}}{_S}\d{{3}})"
    rf"(?:(?P<sep>{_S})(?P<key>\d\d))?(?![0-9])",
    re.I,
)
# NAS après son libellé, quelle que soit la ponctuation entre les deux (« NAS : 123 456 789 », « SIN;123456789 »),
# sauf « / », « \ » et « > » : un serveur de fichiers s'appelle souvent NAS (« \\NAS\732829320 »).
_NAS_WORD = r"(?:n\.?a\.?s|s\.?i\.?n|assurance[\W_]+sociale|social[\W_]+insurance)(?![A-Za-zÀ-ÿ])"
_NAS_NO = r"(?:n[°ºo]|num[ée]ro|number)"
_NAS_GAP = r"(?:[^\w\\/>]|_)*"
_NAS_S = "[\t_\u2010-\u2015%s]{0,3}" % INNER
_NAS_NUMBER = rf"(?<!\d)(?!192\.168\.)\d{{3}}{_NAS_S}\d{{3}}{_NAS_S}\d{{3}}(?!\d)"  # pas l'adresse IP d'un serveur
NAS_NUMBER_RE = re.compile(_NAS_NUMBER)
NAS_LABELLED_RE = re.compile(
    rf"(?<![0-9A-Za-zÀ-ÿ]){_NAS_WORD}(?P<gap>{_NAS_GAP}(?:{_NAS_NO}{_NAS_GAP})?)"
    rf"(?P<numbers>{_NAS_NUMBER}(?:(?:[^\w\r\n]|_|et|and)*{_NAS_NUMBER})*)",
    re.I,
)
# NAS écrit 123-456-789, même après une date ou un formulaire fiscal (« 2025-123-456-789.pdf », « TP-1-123-456-789 »)
# ou avant une date. D'autres chiffres accrochés par un tiret (« 12-123-456-789 », « FR44-732-829-320 ») en font une
# référence plus longue : laissée.
_D = "[\\-\u2010-\u2015]"
_NAS_DATE = rf"(?:\d\d{_D}){{0,2}}(?:19|20)\d\d(?:{_D}?\d\d){{0,2}}"
NAS_DASHED_RE = re.compile(
    rf"(?:(?<![0-9A-Za-zÀ-ÿ])(?:{_NAS_DATE}|(?:TP?|RL)-?\d{{1,4}}){_D}|(?<!\d)(?<!\d-))"
    rf"(?P<number>\d{{3}}{_D}\d{{3}}{_D}\d{{3}})(?:{_D}{_NAS_DATE})?(?!-?\d)",
    re.I,
)
# NAS dans un tableau : une cellule d'en-tête qui ne contient que le libellé, et les numéros placés dessous.
_NAS_P = rf"[^\w\t;,|]|_|{_NAS_NO}"
NAS_HEADER_RE = re.compile(rf"(?:{_NAS_P}|de?)*{_NAS_WORD}(?:{_NAS_P}|{_NAS_WORD})*", re.I)
NAS_TABLES = {
    sep: re.compile(rf'(?P<cell> *"(?! *[{sep}\r\n])(?:[^"]|"")*" *|[^{sep}\r\n]*)(?P<end>[{sep}]|\r\n?|\n|\Z)')
    for sep in "\t;,|"
}
SIREN_RE = re.compile(r"\bsire[nt]\b", re.I)
# Date d'expiration (MM/AA ou MM/AAAA) et cryptogramme qui suivent une carte masquée.
CARD_TAIL = re.compile(
    r"\[CARTE\](?:[\s;,|:/\-]{1,3}(?:exp\w*\.?\s*:?\s*)?(?:0[1-9]|1[0-2])\s?[/.\-]\s?(?:20)?\d\d(?!\d))?"
    r"(?:[\s;,|:/\-]{1,3}(?:cvv|cvc|crypto\w*)?\.?\s*:?\s*\d{3,4}(?![\d/]))?",
    re.I,
)
# Longueur de l'IBAN par pays (registre SWIFT) : évite de prendre un BIC ou un code voisin.
IBAN_LENGTHS = {
    "AD": 24, "AE": 23, "AL": 28, "AT": 20, "AZ": 28, "BA": 20, "BE": 16, "BG": 22, "BH": 22, "BR": 29,
    "BY": 28, "CH": 21, "CR": 22, "CY": 28, "CZ": 24, "DE": 22, "DK": 18, "DO": 28, "EE": 20, "EG": 29,
    "ES": 24, "FI": 18, "FO": 18, "FR": 27, "GB": 22, "GE": 22, "GI": 23, "GL": 18, "GR": 27, "GT": 28,
    "HR": 21, "HU": 28, "IE": 22, "IL": 23, "IQ": 23, "IS": 26, "IT": 27, "JO": 30, "KW": 30, "KZ": 20,
    "LB": 28, "LC": 32, "LI": 21, "LT": 20, "LU": 20, "LV": 21, "LY": 25, "MC": 27, "MD": 24, "ME": 22,
    "MK": 19, "MR": 27, "MT": 31, "MU": 30, "NL": 18, "NO": 15, "PK": 24, "PL": 28, "PS": 29, "PT": 25,
    "QA": 29, "RO": 24, "RS": 22, "SA": 24, "SC": 31, "SE": 24, "SI": 19, "SK": 24, "SM": 27, "ST": 25,
    "SV": 28, "TL": 23, "TN": 24, "TR": 26, "UA": 29, "VA": 22, "VG": 24, "XK": 20,
    "GF": 27, "GP": 27, "MQ": 27, "RE": 27, "PF": 27, "TF": 27, "YT": 27, "NC": 27, "BL": 27, "MF": 27,
    "PM": 27, "WF": 27,
}  # fmt: skip


def _iban_ok(compact: str) -> bool:
    s = compact.upper()
    if not 15 <= len(s) <= 34 or not s[:2].isalpha() or not s[2:4].isdigit():
        return False
    moved = s[4:] + s[:4]
    try:
        digits = "".join(str(int(ch, 36)) for ch in moved)
    except ValueError:
        return False
    return int(digits) % 97 == 1


def _luhn_ok(digits: str) -> bool:
    total = 0
    for i, ch in enumerate(reversed(digits)):
        d = int(ch)
        if i % 2:
            d *= 2
            if d > 9:
                d -= 9
        total += d
    return total % 10 == 0


def _card_prefix_ok(digits: str) -> bool:
    """Préfixe plausible d'un réseau de cartes pour cette longueur (Visa, Mastercard, Amex, Diners, CB…)."""
    n = len(digits)
    if n == 13:
        return digits[0] == "4"
    if n == 14:
        return digits[:2] in ("30", "36", "38", "39")
    if n == 15:
        return digits[:2] in ("34", "37")
    return 16 <= n <= 19 and digits[0] in "23456"


def _card_ok(digits: str) -> bool:
    return 13 <= len(digits) <= 19 and _card_prefix_ok(digits) and _luhn_ok(digits)


def _grouping_ok(sizes: list[int]) -> bool:
    """Découpage d'une carte telle qu'on l'écrit : 4-4-4-4, 4-6-5, ou de longs blocs (pas 06 12 34…)."""
    if len(sizes) == 1:
        return True
    if all(s == 4 for s in sizes[:-1]) and 1 <= sizes[-1] <= 4:
        return True
    if sizes in ([4, 6, 5], [4, 6, 4]):
        return True
    return all(s >= 4 for s in sizes)


# -- IBAN -------------------------------------------------------------------------------------------
def _ibans(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    for m in IBAN_RUN.finditer(text):
        raw, base = m.group(0), m.start()
        pos = [i for i, ch in enumerate(raw) if ch.isalnum()]
        compact = "".join(raw[i] for i in pos).upper()
        i = 0
        while i <= len(compact) - 15:
            n = IBAN_LENGTHS.get(compact[i : i + 2])
            if n and i + n <= len(compact) and compact[i + 2 : i + 4].isdigit() and _iban_ok(compact[i : i + n]):
                spans.append((base + pos[i], base + pos[i + n - 1] + 1))
                i += n
            else:
                i += 1
    return spans


# -- cartes -----------------------------------------------------------------------------------------
def _cards_in_run(run: str, base: int) -> list[tuple[int, int]]:
    groups = [(g.start(), g.end()) for g in DIGIT_GROUP.finditer(run)]
    spans: list[tuple[int, int]] = []
    a = 0
    while a < len(groups):
        best = None
        digits = ""
        sizes: list[int] = []
        for b in range(a, len(groups)):  # du début d'un groupe à la fin d'un groupe, le plus long d'abord
            g0, g1 = groups[b]
            digits += run[g0:g1]
            sizes.append(g1 - g0)
            if len(digits) > 19:
                break
            if _card_ok(digits) and _grouping_ok(sizes):
                best = b
        if best is not None:
            spans.append((base + groups[a][0], base + groups[best][1]))
            a = best + 1
            continue
        g0, g1 = groups[a]
        if g1 - g0 > 19:  # chiffres collés (cellules jointes) : on cherche la carte à l'intérieur
            spans += _cards_in_digits(run[g0:g1], base + g0)
        a += 1
    return spans


def _cards_in_digits(digits: str, base: int) -> list[tuple[int, int]]:
    """Toutes les cartes possibles dans une longue suite de chiffres : on ne sait pas laquelle est la vraie."""
    return [
        (base + i, base + i + n)
        for i in range(len(digits) - 12)
        for n in range(13, 20)
        if i + n <= len(digits) and _card_ok(digits[i : i + n])
    ]


def _cards(text: str) -> list[tuple[int, int]]:
    spans: list[tuple[int, int]] = []
    start = 0
    for cut in [*CELL_SPLIT.finditer(text), None]:
        end = cut.start() if cut else len(text)
        cell = text[start:end]
        for m in DIGIT_RUN.finditer(cell):
            spans += _cards_in_run(m.group(0), start + m.start())
        if cut:
            start = cut.end()
    return spans


# -- NIR --------------------------------------------------------------------------------------------
def _nir_parts_ok(body: str) -> bool:
    """Département (01 à 99, 2A, 2B), commune et numéro d'ordre non nuls."""
    dept, commune, order = body[5:7], body[7:10], body[10:13]
    return dept != "00" and commune != "000" and order != "000"


def _nir_sub(m: re.Match) -> str:
    body = re.sub("[^0-9A-Za-z]", "", m.group("body")).upper()
    if not _nir_parts_ok(body):
        return m.group(0)
    key = m.group("key")
    if key is None:
        return "[N° SÉCU]"
    number = int(body.replace("2A", "19").replace("2B", "18"))
    if 97 - number % 97 == int(key):
        return "[N° SÉCU]"
    if m.group("sep"):  # clé séparée mais fausse : le NIR seul reste plausible
        return "[N° SÉCU]" + m.group("sep") + key
    return m.group(0)  # 15 chiffres collés sans clé valable : un autre numéro


# -- NAS --------------------------------------------------------------------------------------------
def _nas(text: str) -> list[tuple[int, int]]:
    spans = [m.span("number") for m in NAS_DASHED_RE.finditer(text)] + _nas_columns(text)
    for m in NAS_LABELLED_RE.finditer(text):
        if not _nas_header_above(text, m):
            spans += [n.span() for n in NAS_NUMBER_RE.finditer(text, *m.span("numbers"))]
    return [(a, b) for a, b in spans if _luhn_ok(re.sub(r"\D", "", text[a:b]))]


def _nas_header_above(text: str, m: re.Match) -> bool:
    """Vrai si le libellé est un en-tête (« SIREN;Client;NAS ») et le numéro, une autre colonne de la ligne suivante.
    Suivi de « : », le libellé est une question : le numéro y répond."""
    if "\n" not in m.group("gap") or ":" in m.group("gap") or re.search(r"\n\s*\n", m.group("gap")):
        return False
    line = text[text.rfind("\n", 0, m.start()) + 1 : m.start("gap")]
    row = text[text.rfind("\n", 0, m.start("numbers")) + 1 :].split("\n", 1)[0]
    cut = max(line.rfind(sep) for sep in NAS_TABLES)
    if cut < 0 or not NAS_HEADER_RE.fullmatch(line, cut + 1):
        return False
    sep = line[cut]
    return m.group("gap").rsplit("\n", 1)[1].count(sep) < line.count(sep) <= row.count(sep)


def _nas_columns(text: str) -> list[tuple[int, int]]:
    """Numéros sous un en-tête « NAS », jusqu'à une ligne vide ou un en-tête « SIREN ».

    Si le libellé est seul sur sa ligne, la colonne accepte les lignes vides et s'arrête à un nombre trop
    court pour un NAS (« NAS », « 1 », « 450,00 € » : une facture).
    """
    spans: list[tuple[int, int]] = []
    for sep, cells in NAS_TABLES.items():
        columns: set[int] = set()
        col, single = 0, False
        for m in cells.finditer(text):
            cell, last = m.group("cell"), m.group("end") != sep
            if NAS_HEADER_RE.fullmatch(cell):
                columns.add(col)
                single = last and not col
            elif last and not col and not single and not cell.strip():
                columns.clear()
            elif col in columns:
                spans += [n.span() for n in NAS_NUMBER_RE.finditer(text, *m.span("cell"))]
                if SIREN_RE.search(cell) or single and 0 < sum(ch.isdigit() for ch in cell) < 8:
                    columns.remove(col)
            col = 0 if last else col + 1
    return spans


def _replace(text: str, spans: list[tuple[int, int]], token: str) -> str:
    if not spans:
        return text
    out, last = [], 0
    for a, b in sorted(spans):
        if a < last:  # chevauchement : on étend le masque
            last = max(last, b)
            continue
        out += [text[last:a], token]
        last = b
    out.append(text[last:])
    return "".join(out)


def mask(text: str | None) -> str:
    if not text:
        return text or ""
    text = _replace(text, _nas(text), "[NAS]")  # en premier : une carte ou un NIR voisin prendrait une partie du NAS
    text = _replace(text, _ibans(text), "[IBAN]")
    text = _replace(text, _cards(text), "[CARTE]")
    if "[CARTE]" in text:
        text = CARD_TAIL.sub("[CARTE]", text)
    return NIR_RE.sub(_nir_sub, text)

"""Text som streck, så att plattans egen penna kan skriva den.

Handstilen efterliknar dagbokens kopparstick: Hershey scriptc, där nedstrecken är dubbla som med en bred penna,
lutad framåt. Typsnittet har bara ASCII. Bokstäverna å, ä och ö sätts ihop av a, A, o, O och prickar.
Koordinaterna följer sidan: y växer nedåt.
"""
from __future__ import annotations

import unicodedata
from functools import lru_cache
from math import ceil, cos, dist, pi, sin

from HersheyFonts import HersheyFonts

Punkt = tuple[float, float]
Drag = list[Punkt]

TYPSNITT = "scriptc"
SKALA = 2.6
RADHOJD = 90.0
MAX_STEG = 8.0
TOPP = 16 * SKALA
NEDHANG = 24 * SKALA  # Svansen på g, j och y når 21 enheter under mittlinjen i scriptc.
FRAMLUT = 0.25  # Enheter åt höger per enhet uppåt, räknat från svansens botten.
SVANS = 21
BAS = {"å": "a", "ä": "a", "ö": "o", "Å": "A", "Ä": "A", "Ö": "O"}
PRICK_Y_LITEN, PRICK_Y_STOR = -4.0, -15.0
PRICK_LANGD = 1.5
PRICK_AVSTAND = 2.2
RING_RADIE = 1.8
RING_SIDOR = 8
LUTNING = 1.5
ERSATT = str.maketrans({"—": "-", "–": "-", "−": "-", "“": '"', "”": '"', "„": '"',
                        "«": '"', "»": '"', "‘": "'", "’": "'", "…": "...", " ": " "})


@lru_cache(maxsize=1)
def _typsnitt() -> HersheyFonts:
    typsnitt = HersheyFonts()
    typsnitt.load_default_font(TYPSNITT)
    return typsnitt


@lru_cache(maxsize=128)
def _glyf(tecken: str):
    return next(iter(_typsnitt().glyphs_for_text(BAS.get(tecken, tecken))))


def _lutad(glyf, a: float, b: float) -> float:
    """x i enheter från pennans läge, efter lutningen."""
    return a - glyf.left_offset + (SVANS - b) * FRAMLUT


@lru_cache(maxsize=1)
def _utstick() -> tuple[float, float]:
    """Hur långt svansar och lutning når till vänster om pennan och till höger om sista tecknets bredd."""
    vanster = hoger = 0.0
    for tecken in [*map(chr, range(33, 127)), *BAS]:
        glyf = _glyf(tecken)
        for a, b in [p for streck in glyf.strokes for p in streck]:
            x = _lutad(glyf, a, b)
            vanster, hoger = max(vanster, -x), max(hoger, x - glyf.char_width)
    return vanster * SKALA, hoger * SKALA


def _spel() -> float:
    return sum(_utstick())


def rensa_text(text: str) -> str:
    """Bara tecken som handstilen kan skriva. Andra accenter faller tillbaka på sin bokstav."""
    ut: list[str] = []
    for tecken in text.translate(ERSATT):
        if tecken in BAS or " " <= tecken <= "~":
            ut.append(tecken)
        elif tecken.isspace():
            ut.append(" ")
        elif " " <= (bas := unicodedata.normalize("NFKD", tecken)[0]) <= "~":
            ut.append(bas)
    return " ".join("".join(ut).split())


def _framsteg(tecken: str) -> float:
    return _glyf(tecken).char_width * SKALA


def _bredd(text: str) -> float:
    return sum(_framsteg(t) for t in text)


def _delat_ord(ord_: str, bredd: float) -> list[str]:
    bitar = [""]
    for tecken in ord_:
        if bitar[-1] and _bredd(bitar[-1] + tecken) > bredd:
            bitar.append("")
        bitar[-1] += tecken
    return bitar


def _radbryt(text: str, bredd: float) -> list[str]:
    rader: list[str] = []
    rad = ""
    for ord_ in text.split():
        for bit in _delat_ord(ord_, bredd):
            prov = f"{rad} {bit}".strip()
            if _bredd(prov) <= bredd:
                rad = prov
            else:
                rader.append(rad)
                rad = bit
    return [*rader, rad] if rad else rader


def _kapad(rad: str, bredd: float) -> str:
    while rad and _bredd(rad + "...") > bredd:
        rad = rad[:-1]
    return rad.rstrip() + "..."


def _prickar(tecken: str) -> list[Drag]:
    glyf = _glyf(tecken)
    mitt = glyf.left_offset + glyf.char_width / 2 + LUTNING
    y = PRICK_Y_STOR if tecken.isupper() else PRICK_Y_LITEN
    if tecken in "åÅ":
        steg = range(RING_SIDOR + 1)
        return [[(mitt + RING_RADIE * cos(2 * pi * n / RING_SIDOR), y + RING_RADIE * sin(2 * pi * n / RING_SIDOR))
                  for n in steg]]
    return [[(mitt + sida * PRICK_AVSTAND, y), (mitt + sida * PRICK_AVSTAND, y + PRICK_LANGD)] for sida in (-1, 1)]


def tatat(drag: Drag) -> Drag:
    """Delar långa sträckor, så att plattan får en punkt i pennans takt."""
    ut = drag[:1]
    for a, b in zip(drag, drag[1:]):
        delar = max(1, ceil(dist(a, b) / MAX_STEG))
        ut.extend((a[0] + (b[0] - a[0]) * n / delar, a[1] + (b[1] - a[1]) * n / delar) for n in range(1, delar + 1))
    return ut


def _tecken(tecken: str, x: float, y: float) -> list[Drag]:
    glyf = _glyf(tecken)
    bitar = [list(streck) for streck in glyf.strokes]
    if tecken in BAS:
        bitar.extend(_prickar(tecken))
    return [tatat([(x + _lutad(glyf, a, b) * SKALA, y + b * SKALA) for a, b in bit]) for bit in bitar]


def antal_rader(text: str, bredd: float) -> int:
    return len(_radbryt(rensa_text(text), bredd - _spel()))


def textens_hojd(text: str, bredd: float) -> float:
    """Från första radens topp till sista radens lägsta svans, i en spalt med den bredden."""
    rader = antal_rader(text, bredd)
    return (rader - 1) * RADHOJD + TOPP + NEDHANG if rader else 0.0


def drag_for_text(text: str, x: float, y: float, bredd: float, max_rader: int) -> list[Drag]:
    """Dragen för texten från (x, y). Text som inte får plats kortas med tre punkter."""
    if max_rader <= 0:
        return []
    rader = _radbryt(rensa_text(text), bredd - _spel())
    if len(rader) > max_rader:
        rader = [*rader[:max_rader - 1], _kapad(rader[max_rader - 1], bredd - _spel())]
    drag: list[Drag] = []
    for nummer, rad in enumerate(rader):
        penna_x = x + _utstick()[0]
        for tecken in rad:
            drag.extend(_tecken(tecken, penna_x, y + nummer * RADHOJD + TOPP))
            penna_x += _framsteg(tecken)
    return drag

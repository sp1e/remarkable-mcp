"""Gör en skiss till en ren SVG: handritade linjer, cirklar och rektanglar rätas ut, resten behålls som ritat."""
from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from math import dist, hypot, sqrt

from remarkable_mcp.animering import _bana, _svg_data
from remarkable_mcp.rendering import Streck, farg, ram

MIN_STORLEK = 10.0
SLUTEN_ANDEL = 0.2
LINJE_AVVIKELSE = 0.04
LINJE_UTSTICK = 0.05
CIRKEL_SPRIDNING = 0.07
REKT_AVVIKELSE = 0.08
REKT_TACKNING = 0.7

Punkt = tuple[float, float]


@dataclass(frozen=True)
class Linje:
    x1: float
    y1: float
    x2: float
    y2: float


@dataclass(frozen=True)
class Cirkel:
    cx: float
    cy: float
    r: float


@dataclass(frozen=True)
class Rektangel:
    x: float
    y: float
    bredd: float
    hojd: float


Form = Linje | Cirkel | Rektangel


def _linje(punkter: list[Punkt]) -> Linje | None:
    """Rak om ingen punkt ligger långt från linjen mellan ändarna eller sticker ut förbi dem."""
    (ax, ay), (bx, by) = punkter[0], punkter[-1]
    langd = hypot(bx - ax, by - ay)
    for x, y in punkter:
        tvars = abs((bx - ax) * (y - ay) - (by - ay) * (x - ax)) / langd
        langs = ((x - ax) * (bx - ax) + (y - ay) * (by - ay)) / langd ** 2
        if tvars > LINJE_AVVIKELSE * langd or not -LINJE_UTSTICK <= langs <= 1 + LINJE_UTSTICK:
            return None
    return Linje(ax, ay, bx, by)


def _cirkel(punkter: list[Punkt]) -> Cirkel | None:
    """Mitten vägs med sträckan, inte med antalet punkter: pennan lämnar fler punkter där den går sakta."""
    bitar = [((ax, ay), (bx, by), dist((ax, ay), (bx, by))) for (ax, ay), (bx, by) in zip(punkter, punkter[1:])]
    total = sum(langd for _, _, langd in bitar)
    cx = sum((ax + bx) / 2 * langd for (ax, _), (bx, _), langd in bitar) / total
    cy = sum((ay + by) / 2 * langd for (_, ay), (_, by), langd in bitar) / total
    prov = [(dist(punkt, (cx, cy)), langd / 2) for a, b, langd in bitar for punkt in (a, b)]
    radie = sum(avstand * vikt for avstand, vikt in prov) / total
    spridning = sqrt(sum((avstand - radie) ** 2 * vikt for avstand, vikt in prov) / total)
    if spridning > CIRKEL_SPRIDNING * radie:
        return None
    return Cirkel(cx, cy, radie)


def _rektangel(punkter: list[Punkt], x0: float, y0: float, x1: float, y1: float) -> Rektangel | None:
    """Alla punkter nära ramens kanter, och varje kant täckt. Ett L ritat fram och tillbaka faller på det sista."""
    bredd, hojd = x1 - x0, y1 - y0
    if min(bredd, hojd) < MIN_STORLEK:
        return None
    tolerans = REKT_AVVIKELSE * min(bredd, hojd)
    if any(min(x - x0, x1 - x, y - y0, y1 - y) > tolerans for x, y in punkter):
        return None
    kanter = [([x for x, y in punkter if y - y0 <= tolerans], bredd),
              ([x for x, y in punkter if y1 - y <= tolerans], bredd),
              ([y for x, y in punkter if x - x0 <= tolerans], hojd),
              ([y for x, y in punkter if x1 - x <= tolerans], hojd)]
    if any(max(varden) - min(varden) < REKT_TACKNING * sida for varden, sida in kanter):
        return None
    return Rektangel(x0, y0, bredd, hojd)


def kann_igen(punkter: Sequence[Punkt]) -> Form | None:
    """Formen strecket föreställer, eller None om det ska behållas som ritat."""
    punkter = [(float(x), float(y)) for x, y in punkter]
    if len(punkter) < 2:
        return None
    x0, x1 = min(x for x, _ in punkter), max(x for x, _ in punkter)
    y0, y1 = min(y for _, y in punkter), max(y for _, y in punkter)
    storlek = hypot(x1 - x0, y1 - y0)
    if storlek < MIN_STORLEK:
        return None
    if dist(punkter[0], punkter[-1]) > SLUTEN_ANDEL * storlek:
        return _linje(punkter)
    return _cirkel(punkter) or _rektangel(punkter, x0, y0, x1, y1)


def _element(streck: Streck, x0: float, y0: float) -> str:
    ton = "#{:02x}{:02x}{:02x}".format(*farg(streck.linje))
    tjocklek = max(2.0, sum(p.width for p in streck.punkter) / len(streck.punkter) / 4)
    stil = f'fill="none" stroke="{ton}" stroke-width="{tjocklek:.1f}" stroke-linecap="round" stroke-linejoin="round"'
    form = kann_igen([(p.x + streck.dx - x0, p.y + streck.dy - y0) for p in streck.punkter])
    if isinstance(form, Linje):
        return f'<line x1="{form.x1:.1f}" y1="{form.y1:.1f}" x2="{form.x2:.1f}" y2="{form.y2:.1f}" {stil}/>'
    if isinstance(form, Cirkel):
        return f'<circle cx="{form.cx:.1f}" cy="{form.cy:.1f}" r="{form.r:.1f}" {stil}/>'
    if isinstance(form, Rektangel):
        return f'<rect x="{form.x:.1f}" y="{form.y:.1f}" width="{form.bredd:.1f}" height="{form.hojd:.1f}" {stil}/>'
    return f'<path d="{_svg_data(_bana(streck, x0, y0)[0])}" {stil}/>'


def ren_svg(streck: list[Streck]) -> str:
    """Igenkända streck blir <line>, <circle> och <rect>. Övriga blir <path>, så att inget som ritats försvinner."""
    x0, y0, x1, y1 = ram(streck)
    bredd, hojd = round(x1 - x0), round(y1 - y0)
    delar = "".join(_element(s, x0, y0) for s in streck)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {bredd} {hojd}">'
            f'<rect width="{bredd}" height="{hojd}" fill="#fff"/>{delar}</svg>')

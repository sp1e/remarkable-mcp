"""Gör en sida till en fristående SVG där strecken växer fram i skrivordning."""
from __future__ import annotations

from math import dist

from remarkable_mcp.rendering import Streck, farg, ram

PAUS_ANDEL = 0.15
MIN_STEG_PX = 1.5
MIN_SEKUNDER = 1.0
MAX_SEKUNDER = 120.0
STIL = ("path{fill:none;stroke-linecap:round;stroke-linejoin:round;stroke-dasharray:1;stroke-dashoffset:1;"
        "animation-name:skriv;animation-timing-function:linear;animation-fill-mode:forwards}"
        "@keyframes skriv{to{stroke-dashoffset:0}}")


def _bana(streck: Streck, x0: float, y0: float) -> tuple[list[tuple[float, float]], float]:
    """Punkter i bildens koordinater, glesade så att filen inte blir större än det syns."""
    bana: list[tuple[float, float]] = []
    langd = 0.0
    for p in streck.punkter:
        punkt = (p.x + streck.dx - x0, p.y + streck.dy - y0)
        if bana and dist(bana[-1], punkt) < MIN_STEG_PX:
            continue
        if bana:
            langd += dist(bana[-1], punkt)
        bana.append(punkt)
    return bana, langd


def _svg_data(bana: list[tuple[float, float]]) -> str:
    x, y = bana[0]
    resten = "".join(f"L{a:.1f} {b:.1f}" for a, b in bana[1:])
    return f"M{x:.1f} {y:.1f}{resten or 'h.01'}"


def animerad_svg(streck: list[Streck], sekunder: float = 12.0) -> str:
    sekunder = min(MAX_SEKUNDER, max(MIN_SEKUNDER, sekunder))
    x0, y0, x1, y1 = ram(streck)
    banor = [(s, *_bana(s, x0, y0)) for s in streck]
    total = sum(langd for _, _, langd in banor) or 1.0
    skrivtid = sekunder * (1 - PAUS_ANDEL)
    paus = sekunder * PAUS_ANDEL / max(1, len(banor))
    tid = 0.0
    delar = []
    for s, bana, langd in banor:
        varaktighet = max(0.01, skrivtid * langd / total)
        ton = "#{:02x}{:02x}{:02x}".format(*farg(s.linje))
        tjocklek = max(2.0, sum(p.width for p in s.punkter) / len(s.punkter) / 4)
        delar.append(f'<path pathLength="1" d="{_svg_data(bana)}" stroke="{ton}" stroke-width="{tjocklek:.1f}" '
                     f'style="animation-duration:{varaktighet:.3f}s;animation-delay:{tid:.3f}s"/>')
        tid += varaktighet + paus
    bredd, hojd = round(x1 - x0), round(y1 - y0)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {bredd} {hojd}"><style>{STIL}</style>'
            f'<rect width="{bredd}" height="{hojd}" fill="#fff"/>{"".join(delar)}</svg>')

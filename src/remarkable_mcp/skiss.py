"""Claudes skisser. Ritformatet blir drag i sidans koordinater, och allt annat avvisas.

Svaret är modellens text och styrs av handskriften, så det läses som indata: bara de fyra formerna, begränsade
tal och inga drag utanför marginalen. Koordinaterna går från 0 till 1000 på varje axel, eftersom bilden kan skalas
om på vägen till Claude. Punkter som hamnar i marginalen flyttas in till den.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from math import atan2, cos, pi, sin

from remarkable_mcp.handstil import Drag, Punkt, drag_for_text, tatat
from remarkable_mcp.rendering import BREDD, HOJD

RUBRIK = "SKISS"
SKALA = 1000.0
MARGINAL = 160.0  # Appens verktygsfält tar drag som börjar närmare kanten än 113 bildpunkter.
MAX_RADER = 30
MAX_PUNKTER = 40
MAX_TEXT = 40
KURVSTEG = 16
SPETS_LANGD = 40.0
SPETS_VINKEL = pi / 7
TAL = re.compile(r"\d{1,4}(?:\.\d{1,3})?")


class OgiltigSkiss(ValueError):
    """Raden följer inte ritformatet."""


def dela_svar(svar: str) -> tuple[str, list[str]]:
    """Texten före raden SKISS och raderna efter den."""
    rader = svar.splitlines()
    for nummer, rad in enumerate(rader):
        if rad.strip() == RUBRIK:
            return "\n".join(rader[:nummer]).strip(), [r.strip() for r in rader[nummer + 1:] if r.strip()]
    return svar.strip(), []


def inom_sidan(punkt: Punkt) -> Punkt:
    return (min(max(punkt[0], MARGINAL - BREDD / 2), BREDD / 2 - MARGINAL),
            min(max(punkt[1], MARGINAL), HOJD - MARGINAL))


def _tal(ord_: str) -> float:
    if not TAL.fullmatch(ord_) or float(ord_) > SKALA:
        raise OgiltigSkiss(f"Inget tal mellan 0 och 1000: {ord_[:20]!r}")
    return float(ord_)


def _punkt(x: str, y: str) -> Punkt:
    return (_tal(x) / SKALA - 0.5) * BREDD, _tal(y) / SKALA * HOJD


def _punkter(tal: list[str], minst: int, mest: int = MAX_PUNKTER) -> list[Punkt]:
    if len(tal) % 2 or not minst <= len(tal) / 2 <= mest:
        raise OgiltigSkiss(f"Fel antal koordinater: {len(tal)}")
    return [_punkt(x, y) for x, y in zip(tal[::2], tal[1::2])]


def _linje(tal: list[str]) -> list[Drag]:
    return [tatat(_punkter(tal, 2))]


def _catmull(a: float, b: float, c: float, d: float, t: float) -> float:
    return 0.5 * (2 * b + (c - a) * t + (2 * a - 5 * b + 4 * c - d) * t ** 2 + (3 * b - a - 3 * c + d) * t ** 3)


def _kurva(tal: list[str]) -> list[Drag]:
    """En mjuk kurva som går genom alla punkterna."""
    punkter = _punkter(tal, 2)
    stod = [punkter[0], *punkter, punkter[-1]]
    ut = punkter[:1]
    for a, b, c, d in zip(stod, stod[1:], stod[2:], stod[3:]):
        for n in range(1, KURVSTEG + 1):
            t = n / KURVSTEG
            ut.append((_catmull(a[0], b[0], c[0], d[0], t), _catmull(a[1], b[1], c[1], d[1], t)))
    return [tatat(ut)]


def _pil(tal: list[str]) -> list[Drag]:
    start, spets = _punkter(tal, 2, 2)
    vinkel = atan2(spets[1] - start[1], spets[0] - start[0]) + pi
    vingar = [(spets[0] + SPETS_LANGD * cos(vinkel + sida * SPETS_VINKEL),
               spets[1] + SPETS_LANGD * sin(vinkel + sida * SPETS_VINKEL)) for sida in (-1, 1)]
    return [tatat([start, spets]), tatat([vingar[0], spets, vingar[1]])]


def _text(delar: list[str]) -> list[Drag]:
    text = " ".join(delar[2:])
    if len(delar) < 3 or len(text) > MAX_TEXT:
        raise OgiltigSkiss(f"Texten ska ha 1 till {MAX_TEXT} tecken.")
    x, y = inom_sidan(_punkt(delar[0], delar[1]))
    return drag_for_text(text, x, y, BREDD / 2 - MARGINAL - x, 1)


FORMER = {"linje": _linje, "kurva": _kurva, "pil": _pil, "text": _text}


def skissens_drag(rader: Sequence[str]) -> list[Drag]:
    """Dragen i sidans koordinater: x från mitten, y nedåt. En enda ogiltig rad stoppar hela skissen."""
    if len(rader) > MAX_RADER:
        raise OgiltigSkiss(f"För många rader: {len(rader)}")
    drag: list[Drag] = []
    for rad in rader:
        form, *resten = rad.split() or [""]
        if form not in FORMER:
            raise OgiltigSkiss(f"Okänd form: {form[:20]!r}")
        drag.extend(FORMER[form](resten))
    return [[inom_sidan(p) for p in d] for d in drag]

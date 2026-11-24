"""Kalendern på plattan: en länkad vektor-PDF som fungerar utan kabel, Wi-Fi och synk.

    remarkable-kalender                     skriver "Kalender 2026–2027.pdf" i utkorgen
    remarkable-kalender --ladda-upp         lägger den också på plattan via USB-webben
    remarkable-kalender --prov [--ladda-upp]  provfilen "Kalender länkprov.pdf" med tre länkade sidor

Kalendern har 477 sidor: översikt, 14 månader, 58 veckor och 404 dagar (23 november 2026 till
31 december 2027). Flikarna till höger och knapparna på vecko- och dagsidorna är interna länkar.
Filen behöver nå plattan en gång, sedan behöver kalendern ingen anslutning.
"""

from __future__ import annotations

import argparse
import calendar
import io
import json
import logging
import os
import sys
from dataclasses import dataclass
from datetime import date, timedelta
from collections.abc import Callable, Mapping
from pathlib import Path

import reportlab
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

from remarkable_mcp.kalender import (
    MANADER,
    VECKODAGAR,
    Sida,
    ar_rod,
    sidor,
    namn_pa_dagen,
    nyckel_dag,
    nyckel_manad,
    nyckel_vecka,
)
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.server import datamapp
from remarkable_mcp.uppladdning import Avvisad, ladda_upp

PX = 72 / 226
BREDD_PT = 1404 * PX
HOJD_PT = 1872 * PX
PROVFIL = "Kalender länkprov.pdf"
KALENDERFIL = "Kalender 2026–2027.pdf"

BREDD_PX, HOJD_PX = 1404, 1872
VERKTYGSFALT_PX = 113
MIN_LANK_PX = 89
_FONTMAPP = Path(reportlab.__file__).parent / "fonts"
TYPSNITT = (
    (r"C:\Windows\Fonts\segoeui.ttf", r"C:\Windows\Fonts\seguisb.ttf"),
    (str(_FONTMAPP / "Vera.ttf"), str(_FONTMAPP / "VeraBd.ttf")),
)

VANSTER = 120                    # innehållet börjar till höger om verktygsfältet
FLIK_BREDD = 90
FLIK_X = BREDD_PX - FLIK_BREDD
STANGKNAPP_PX = 140              # plattans stängknapp i övre högra hörnet: tryck vid y 56 stängde dokumentet, vid y 120 inte
HOGER = FLIK_X - 24
INNEHALL = HOGER - VANSTER
TEXT_GRA = 0.42                  # gråtoner: 0 är svart, 1 är vitt
UTANFOR_GRA = 0.72
LINJE_GRA = 0.6
DATUMREMSA = 96                  # månadsrutans länk: bara remsan med datumet, så att pennan kan skriva under

_PROVSIDOR = (
    ("Sida 1", "Tryck med fingret på knapparna.", (("Till sida 2", "sida2"), ("Till sida 3", "sida3"))),
    ("Sida 2", "Hit kom du från sida 1.", (("Tillbaka till sida 1", "sida1"),)),
    ("Sida 3", "Hit kom du från sida 1.", (("Tillbaka till sida 1", "sida1"),)),
)


def _pt(px: float) -> float:
    return px * PX


def _knapp(canvas: Canvas, x: float, y: float, bredd: float, hojd: float, text: str, mal: str) -> None:
    """Ritar en knapp med ram och text och länkar den till bokmärket `mal`. Mått i bildpunkter från övre vänstra hörnet."""
    x0, y0, x1, y1 = _pt(x), HOJD_PT - _pt(y + hojd), _pt(x + bredd), HOJD_PT - _pt(y)
    canvas.setLineWidth(1.5)
    canvas.rect(x0, y0, x1 - x0, y1 - y0)
    canvas.setFont("Helvetica", 20)
    canvas.drawCentredString((x0 + x1) / 2, (y0 + y1) / 2 - 7, text)
    canvas.linkRect("", mal, (x0, y0, x1, y1), relative=0, thickness=0)


def bygg_provfil() -> bytes:
    """Tre sidor: sida 1 länkar till sida 2 och 3, de länkar tillbaka till sida 1."""
    buf = io.BytesIO()
    canvas = Canvas(buf, pagesize=(BREDD_PT, HOJD_PT))
    canvas.setTitle("Kalender länkprov")
    for nr, (rubrik, rad, knappar) in enumerate(_PROVSIDOR, 1):
        canvas.bookmarkPage(f"sida{nr}")
        canvas.setFont("Helvetica-Bold", 30)
        canvas.drawString(_pt(300), HOJD_PT - _pt(260), rubrik)
        canvas.setFont("Helvetica", 16)
        canvas.drawString(_pt(300), HOJD_PT - _pt(340), rad)
        for i, (text, mal) in enumerate(knappar):
            _knapp(canvas, 300, 520 + i * 360, 800, 240, text, mal)
        canvas.showPage()
    canvas.save()
    return buf.getvalue()


@dataclass(frozen=True)
class _Duk:
    """Canvas, typsnitten och nycklarna till sidorna som finns. Alla mått i bildpunkter från övre vänstra hörnet."""

    c: Canvas
    normal: str
    fet: str
    giltiga: frozenset[str]


def _y(px: float) -> float:
    return HOJD_PT - px * PX


def _lank(c: Canvas, rekt_px: tuple[float, float, float, float], nyckel: str, giltiga: frozenset[str]) -> bool:
    """Länkar rektangeln (x, y, bredd, höjd) till sidan `nyckel` om den sidan finns i kalendern."""
    if nyckel not in giltiga:
        return False
    x, y, b, h = rekt_px
    c.linkRect("", nyckel, (_pt(x), _y(y + h), _pt(x + b), _y(y)), relative=0, thickness=0)
    return True


def _text(d: _Duk, x: float, y: float, s: str, storlek: float, *, fet: bool = False,
          gra: float = 0.0, justera: str = "v") -> None:
    """Text med baslinjen på y. `justera` är v (vänster), c (centrerad) eller h (höger)."""
    d.c.setFillGray(gra)
    d.c.setFont(d.fet if fet else d.normal, _pt(storlek))
    rita = {"v": d.c.drawString, "c": d.c.drawCentredString, "h": d.c.drawRightString}[justera]
    rita(_pt(x), _y(y), s)


def _bredd(d: _Duk, s: str, storlek: float, fet: bool = False) -> float:
    return pdfmetrics.stringWidth(s, d.fet if fet else d.normal, _pt(storlek)) / PX


def _linje(d: _Duk, x0: float, y0: float, x1: float, y1: float, *, gra: float = LINJE_GRA, bredd: float = 1.5) -> None:
    d.c.setStrokeGray(gra)
    d.c.setLineWidth(_pt(bredd))
    d.c.line(_pt(x0), _y(y0), _pt(x1), _y(y1))


def _ruta(d: _Duk, x: float, y: float, b: float, h: float, *, gra: float | None = LINJE_GRA,
          fyll: float | None = None, bredd: float = 1.5, radie: float = 0) -> None:
    d.c.setLineWidth(_pt(bredd))
    if gra is not None:
        d.c.setStrokeGray(gra)
    if fyll is not None:
        d.c.setFillGray(fyll)
    d.c.roundRect(_pt(x), _y(y + h), _pt(b), _pt(h), _pt(radie), stroke=int(gra is not None), fill=int(fyll is not None))


def _radbryt(d: _Duk, text: str, storlek: float, max_bredd: float) -> list[str]:
    rader, rad = [], ""
    for ord_ in text.split():
        forsok = f"{rad} {ord_}".strip()
        if rad and _bredd(d, forsok, storlek) > max_bredd:
            rader.append(rad)
            rad = ord_
        else:
            rad = forsok
    return [*rader, rad] if rad else rader


def _namn_i_ruta(d: _Duk, text: str, x: float, y: float, max_bredd: float) -> None:
    """Röda dagens namn på en rad om det ryms i 16–20 bildpunkter, annars radbrutet."""
    for storlek in (20, 19, 18, 17, 16):
        if _bredd(d, text, storlek) <= max_bredd:
            _text(d, x, y, text, storlek)
            return
    for i, rad in enumerate(_radbryt(d, text, 19, max_bredd)):
        _text(d, x, y + i * 24, rad, 19)


def _manadsnamn(forsta: date) -> str:
    return MANADER[forsta.month - 1].capitalize()


def _mandagar(forsta: date) -> list[date]:
    """Måndagarna i de veckor som har minst en dag i månaden."""
    sista = forsta.replace(day=calendar.monthrange(forsta.year, forsta.month)[1])
    mandag, ut = forsta - timedelta(days=forsta.weekday()), []
    while mandag <= sista:
        ut.append(mandag)
        mandag += timedelta(days=7)
    return ut


def _aktiv_flik(sida: Sida) -> str:
    return "oversikt" if sida.slag == "oversikt" else nyckel_manad(sida.forsta.year, sida.forsta.month)


def _flikar(d: _Duk, manader: list[Sida], aktiv: str) -> None:
    """Översikt och en flik per månad längs högerkanten, med luckor efter Ö och vid årsskiftet."""
    poster: list[tuple[str, str, str | None, bool]] = [("Ö", "oversikt", None, False)]
    for i, s in enumerate(manader):
        nytt_ar = i == 0 or manader[i - 1].forsta.year != s.forsta.year
        poster.append((MANADER[s.forsta.month - 1][0].upper(), s.nyckel, str(s.forsta.year) if nytt_ar else None, nytt_ar))
    lucka, mellan = 28, 4
    luckor = sum(1 for p in poster if p[3])
    yta = HOJD_PX - STANGKNAPP_PX - 30 - lucka * luckor - mellan * (len(poster) - 1)
    hojd = min(116, yta / len(poster))
    y = STANGKNAPP_PX + (yta - len(poster) * hojd) / 2
    for bokstav, nyckel, ar, nytt_ar in poster:
        y += lucka if nytt_ar else 0
        aktiv_nu = nyckel == aktiv
        _ruta(d, FLIK_X + 6, y, FLIK_BREDD + 20, hojd, gra=None if aktiv_nu else LINJE_GRA,
              fyll=0.0 if aktiv_nu else None, radie=14)
        farg = 1.0 if aktiv_nu else 0.0
        mitt = FLIK_X + 6 + (FLIK_BREDD - 6) / 2
        _text(d, mitt, y + hojd / 2 + (6 if ar else 14), bokstav, 40, fet=True, gra=farg, justera="c")
        if ar:
            _text(d, mitt, y + hojd / 2 + 36, ar, 17, gra=farg if aktiv_nu else TEXT_GRA, justera="c")
        _lank(d.c, (FLIK_X, y, FLIK_BREDD, hojd), nyckel, d.giltiga)
        y += hojd + mellan


def _liten_manad(d: _Duk, x: float, y: float, bredd: float, sida: Sida) -> None:
    """Småmånad på översikten: rubrik som länkar till månaden, veckonummer och datum."""
    cell = bredd / 8
    _text(d, x, y + 40, _manadsnamn(sida.forsta), 30, fet=True)
    _text(d, x + bredd, y + 40, str(sida.forsta.year), 20, gra=TEXT_GRA, justera="h")
    _lank(d.c, (x, y, bredd, 56), sida.nyckel, d.giltiga)
    for i, bokstav in enumerate("vMTOTFLS"):
        _text(d, x + cell * (i + 0.5), y + 84, bokstav, 17, gra=TEXT_GRA, justera="c")
    _linje(d, x, y + 94, x + bredd, y + 94)
    for rad, mandag in enumerate(_mandagar(sida.forsta)):
        topp = y + 98 + rad * 52
        _text(d, x + cell / 2, topp + 35, f"{mandag.isocalendar()[1]}", 17, gra=TEXT_GRA, justera="c")
        _lank(d.c, (x, topp, cell, 52), nyckel_vecka(mandag), d.giltiga)
        for i in range(7):
            dag = mandag + timedelta(days=i)
            if dag.month != sida.forsta.month:
                continue
            i_perioden = nyckel_dag(dag) in d.giltiga
            _text(d, x + cell * (i + 1.5), topp + 36, str(dag.day), 22, fet=ar_rod(dag),
                  gra=0.0 if i_perioden else UTANFOR_GRA, justera="c")
            _lank(d.c, (x + cell * (i + 1), topp, cell, 52), nyckel_dag(dag), d.giltiga)


def _oversikt(d: _Duk, sida: Sida, plan: list[Sida]) -> None:
    dagar = [s.forsta for s in plan if s.slag == "dag"]
    manader = [s for s in plan if s.slag == "manad"]
    forsta, sista = dagar[0], dagar[-1]
    ar = f"{forsta.year}–{sista.year}" if forsta.year != sista.year else str(forsta.year)
    _text(d, VANSTER, 96, f"Kalender {ar}", 56, fet=True)
    _text(d, VANSTER, 140, f"{forsta.day} {MANADER[forsta.month - 1]} {forsta.year} till "
          f"{sista.day} {MANADER[sista.month - 1]} {sista.year}", 24, gra=TEXT_GRA)
    rader: list[list[Sida]] = []
    for s in manader:
        if not rader or len(rader[-1]) == 4 or rader[-1][-1].forsta.year != s.forsta.year:
            rader.append([])
        rader[-1].append(s)
    lucka = 30
    bredd = (INNEHALL - 3 * lucka) / 4
    for r, rad in enumerate(rader):
        for k, s in enumerate(rad):
            _liten_manad(d, VANSTER + k * (bredd + lucka), 182 + r * 418, bredd, s)
    if rader and len(rader[0]) <= 2:
        x = VANSTER + 2 * (bredd + lucka)
        hjalp = ("Tryck på ett månadsnamn, ett datum eller ett veckonummer.",
                 "Fet siffra är söndag eller helgdag.",
                 "Flikarna till höger finns på varje sida: Ö är den här översikten.")
        y = 182 + 40
        for stycke in hjalp:
            for rad_text in _radbryt(d, stycke, 21, 2 * bredd + lucka):
                _text(d, x, y, rad_text, 21, gra=TEXT_GRA)
                y += 30
            y += 14


def _manad(d: _Duk, sida: Sida, plan: list[Sida]) -> None:
    namn = _manadsnamn(sida.forsta)
    _text(d, VANSTER, 120, namn, 64, fet=True)
    _text(d, VANSTER + _bredd(d, namn, 64, fet=True) + 22, 120, str(sida.forsta.year), 40, gra=TEXT_GRA)
    veckokol, topp, botten = 96, 232, 1840
    dagbredd = (INNEHALL - veckokol) / 7
    _text(d, VANSTER + veckokol / 2, 212, "v.", 20, gra=TEXT_GRA, justera="c")
    for i, namn_dag in enumerate(VECKODAGAR):
        _text(d, VANSTER + veckokol + dagbredd * (i + 0.5), 212, namn_dag, 20, gra=TEXT_GRA, justera="c")
    mandagar = _mandagar(sida.forsta)
    radhojd = (botten - topp) / len(mandagar)
    for rad, mandag in enumerate(mandagar):
        y = topp + rad * radhojd
        _text(d, VANSTER + veckokol / 2, y + 44, f"{mandag.isocalendar()[1]}", 28, gra=TEXT_GRA, justera="c")
        _lank(d.c, (VANSTER, y, veckokol, radhojd), nyckel_vecka(mandag), d.giltiga)
        for i in range(7):
            dag, x = mandag + timedelta(days=i), VANSTER + veckokol + i * dagbredd
            _ruta(d, x, y, dagbredd, radhojd)
            if dag.month != sida.forsta.month:
                _text(d, x + 12, y + 44, str(dag.day), 34, gra=UTANFOR_GRA)
                continue
            i_perioden = nyckel_dag(dag) in d.giltiga
            _text(d, x + 12, y + 44, str(dag.day), 34, fet=ar_rod(dag), gra=0.0 if i_perioden else UTANFOR_GRA)
            if namn_dag := namn_pa_dagen(dag):
                _namn_i_ruta(d, namn_dag, x + 12, y + 78, dagbredd - 22)
            _lank(d.c, (x, y, dagbredd, DATUMREMSA), nyckel_dag(dag), d.giltiga)


def _veckointervall(mandag: date) -> str:
    sondag = mandag + timedelta(days=6)
    if mandag.year != sondag.year:
        return (f"{mandag.day} {MANADER[mandag.month - 1]} {mandag.year} – "
                f"{sondag.day} {MANADER[sondag.month - 1]} {sondag.year}")
    if mandag.month != sondag.month:
        return f"{mandag.day} {MANADER[mandag.month - 1]} – {sondag.day} {MANADER[sondag.month - 1]} {sondag.year}"
    return f"{mandag.day}–{sondag.day} {MANADER[sondag.month - 1]} {sondag.year}"


def _pil(d: _Duk, x: float, y: float, riktning: str) -> None:
    """Vinkelpil ritad med linjer, så att den inte beror på typsnittet."""
    punkter = {"upp": ((-11, 6), (0, -6), (11, 6)), "vanster": ((6, -11), (-6, 0), (6, 11)),
               "hoger": ((-6, -11), (6, 0), (-6, 11))}[riktning]
    d.c.setStrokeGray(0.0)
    d.c.setLineWidth(_pt(3))
    d.c.setLineCap(1)
    d.c.setLineJoin(1)
    sokvag = d.c.beginPath()
    sokvag.moveTo(_pt(x + punkter[0][0]), _y(y + punkter[0][1]))
    for dx, dy in punkter[1:]:
        sokvag.lineTo(_pt(x + dx), _y(y + dy))
    d.c.drawPath(sokvag, stroke=1, fill=0)


NAV_Y, NAV_HOJD = 200, 96


def _navknapp(d: _Duk, x: float, text: str, nyckel: str, riktning: str, *, fran_hoger: bool = False) -> None:
    """Knapp i navigeringsraden. Ritas bara när målsidan finns, så att kanterna saknar Föregående och Nästa."""
    if nyckel not in d.giltiga:
        return
    bredd = max(160, _bredd(d, text, 26) + 84)
    x = x - bredd if fran_hoger else x
    _ruta(d, x, NAV_Y, bredd, NAV_HOJD, radie=18)
    mitt = NAV_Y + NAV_HOJD / 2
    if riktning == "hoger":
        _text(d, x + bredd - 50, mitt + 9, text, 26, justera="h")
        _pil(d, x + bredd - 28, mitt, riktning)
    else:
        _text(d, x + 50, mitt + 9, text, 26)
        _pil(d, x + 28, mitt, riktning)
    _lank(d.c, (x, NAV_Y, bredd, NAV_HOJD), nyckel, d.giltiga)


def _navigering(d: _Duk, upp: tuple[str, str], fore: tuple[str, str], nasta: tuple[str, str]) -> None:
    _navknapp(d, VANSTER, upp[0], upp[1], "upp")
    _navknapp(d, HOGER, nasta[0], nasta[1], "hoger", fran_hoger=True)
    _navknapp(d, HOGER - 220, fore[0], fore[1], "vanster", fran_hoger=True)


def _linjer(d: _Duk, x0: float, x1: float, y0: float, y1: float, steg: float) -> None:
    y = y0
    while y <= y1:
        _linje(d, x0, y, x1, y, gra=0.75, bredd=1.2)
        y += steg


def _veckodag(d: _Duk, dag: date, x: float, y: float, bredd: float, hojd: float) -> None:
    """Dagens ruta på veckosidan: rubriken länkar till dagsidan, linjer att skriva på."""
    _ruta(d, x, y, bredd, hojd, radie=10)
    i_perioden = nyckel_dag(dag) in d.giltiga
    _text(d, x + 18, y + 46, _dagrubrik(dag), 30, fet=ar_rod(dag), gra=0.0 if i_perioden else UTANFOR_GRA)
    if namn := namn_pa_dagen(dag):
        _text(d, x + 18, y + 78, namn, 20, gra=TEXT_GRA if i_perioden else UTANFOR_GRA)
    _lank(d.c, (x, y, bredd, 96), nyckel_dag(dag), d.giltiga)
    _linjer(d, x + 18, x + bredd - 18, y + 150, y + hojd - 20, 56)


def _vecka(d: _Duk, sida: Sida, plan: list[Sida]) -> None:
    mandag = sida.forsta
    _text(d, VANSTER, 120, f"Vecka {mandag.isocalendar()[1]}", 64, fet=True)
    _text(d, VANSTER, 166, _veckointervall(mandag), 26, gra=TEXT_GRA)
    fore, nasta = mandag - timedelta(days=7), mandag + timedelta(days=7)
    _navigering(d, (_manadsnamn(mandag), nyckel_manad(mandag.year, mandag.month)),
                (f"v. {fore.isocalendar()[1]}", nyckel_vecka(fore)),
                (f"v. {nasta.isocalendar()[1]}", nyckel_vecka(nasta)))
    lucka, topp = 30, 324
    bredd, hojd = (INNEHALL - lucka) / 2, (1840 - topp - 3 * 16) / 4
    for i in range(8):
        x, y = VANSTER + (i // 4) * (bredd + lucka), topp + (i % 4) * (hojd + 16)
        if i < 7:
            _veckodag(d, mandag + timedelta(days=i), x, y, bredd, hojd)
        else:
            _ruta(d, x, y, bredd, hojd, radie=10)
            _text(d, x + 18, y + 46, "Anteckningar", 30, gra=TEXT_GRA)
            _linjer(d, x + 18, x + bredd - 18, y + 150, y + hojd - 20, 56)


def _dagrubrik(dag: date) -> str:
    return f"{VECKODAGAR[dag.weekday()]} {dag.day} {MANADER[dag.month - 1]}"


def _kort_datum(dag: date) -> str:
    return f"{dag.day} {MANADER[dag.month - 1][:3]}"


def _dag(d: _Duk, sida: Sida, plan: list[Sida]) -> None:
    dag = sida.forsta
    vecka = dag.isocalendar()[1]
    _text(d, VANSTER, 120, _dagrubrik(dag), 60, fet=True)
    namn = namn_pa_dagen(dag)
    _text(d, VANSTER, 166, f"{dag.year} · vecka {vecka}" + (f" · {namn}" if namn else ""), 26, gra=TEXT_GRA)
    fore, nasta = dag - timedelta(days=1), dag + timedelta(days=1)
    _navigering(d, (f"Vecka {vecka}", nyckel_vecka(dag)), (_kort_datum(fore), nyckel_dag(fore)),
                (_kort_datum(nasta), nyckel_dag(nasta)))
    topp, botten, mitt = 340, 1840, VANSTER + 520
    timme = (botten - topp) / 16
    for i in range(16):
        y = topp + i * timme
        _text(d, VANSTER, y + 30, f"{7 + i:02d}", 24, gra=TEXT_GRA)
        _linje(d, VANSTER + 50, y, mitt, y, gra=LINJE_GRA, bredd=1.5)
        _linje(d, VANSTER + 50, y + timme / 2, mitt, y + timme / 2, gra=0.82, bredd=1.0)
    _linje(d, VANSTER + 50, botten, mitt, botten, gra=LINJE_GRA, bredd=1.5)
    x0 = mitt + 60
    _text(d, x0, topp + 26, "Att göra", 30, fet=True)
    for i in range(8):
        y = topp + 50 + i * 64
        _ruta(d, x0, y + 18, 30, 30, gra=0.35, radie=4)
        _linje(d, x0 + 50, y + 56, HOGER, y + 56, gra=0.75, bredd=1.2)
    _text(d, x0, topp + 50 + 8 * 64 + 74, "Anteckningar", 30, fet=True)
    _linjer(d, x0, HOGER, topp + 50 + 8 * 64 + 130, botten, 56)


_RITA = {"oversikt": _oversikt, "manad": _manad, "vecka": _vecka, "dag": _dag}


def _valj_typsnitt() -> tuple[str, str]:
    """Första paret i TYPSNITT där båda filerna finns, registrerat under filnamnen."""
    for normal, fet in TYPSNITT:
        if Path(normal).is_file() and Path(fet).is_file():
            namn = (Path(normal).stem, Path(fet).stem)
            for font, fil in zip(namn, (normal, fet)):
                if font not in pdfmetrics.getRegisteredFontNames():
                    pdfmetrics.registerFont(TTFont(font, fil))
            return namn
    raise FileNotFoundError(f"Inget av typsnitten finns: {TYPSNITT}")


def bygg_pdf(plan: list[Sida]) -> bytes:
    """Ritar sidplanen som en PDF där varje sida är ett namngivet mål för länkarna."""
    normal, fet = _valj_typsnitt()
    buf = io.BytesIO()
    c = Canvas(buf, pagesize=(BREDD_PT, HOJD_PT), pageCompression=1)
    dagar = [s.forsta for s in plan if s.slag == "dag"]
    c.setTitle(f"Kalender {dagar[0].year}–{dagar[-1].year}" if dagar else "Kalender")
    d = _Duk(c, normal, fet, frozenset(s.nyckel for s in plan))
    manader = [s for s in plan if s.slag == "manad"]
    for sida in plan:
        c.bookmarkPage(sida.nyckel)
        _RITA[sida.slag](d, sida, plan)
        _flikar(d, manader, _aktiv_flik(sida))
        c.showPage()
    c.save()
    return buf.getvalue()


def _skriv(fil: Path, pdf: bytes) -> Path:
    fil.parent.mkdir(parents=True, exist_ok=True)
    fil.write_bytes(pdf)
    return fil


def kor(miljo: Mapping[str, str], ladda: Callable[[Path], None] | None) -> Path:
    """Bygger kalendern, skriver den i utkorgen och lämnar den till `ladda` när den inte är None.

    Svarar inte plattan ligger filen kvar i utkorgen och felet går vidare.
    """
    fil = _skriv(datamapp(miljo) / "utkorg" / KALENDERFIL, bygg_pdf(sidor()))
    if ladda is not None:
        ladda(fil)
    return fil


def main(argv: list[str] | None = None) -> int:
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    tolk = argparse.ArgumentParser(prog="remarkable-kalender", description="Kalendern på plattan som länkad PDF.")
    tolk.add_argument("--prov", action="store_true", help="skriv provfilen med tre länkade sidor i stället")
    tolk.add_argument("--ladda-upp", action="store_true", help="lägg filen på plattan via USB-webben")
    arg = tolk.parse_args(argv)
    ladda = ladda_upp if arg.ladda_upp else None
    try:
        if arg.prov:
            fil = _skriv(datamapp(os.environ) / "utkorg" / PROVFIL, bygg_provfil())
            if ladda is not None:
                ladda(fil)
        else:
            fil = kor(os.environ, ladda)
        print(json.dumps({"fil": str(fil), "pa_plattan": arg.ladda_upp}, ensure_ascii=False))
    except (PlattanSvararInte, Avvisad, OSError) as fel:
        print(str(fel), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Riddle i PDF:er: Claude ser skärmen med frågan inringad, och svaret skrivs på tom yta närmast frågan.

Allt räknas i skärmens koordinater, så appens zoom och panorering spelar ingen roll. Avbildningen mellan
pennan och skärmen mäts med kryss som projektet ritar och sedan hittar i skärmbilden.
"""
from __future__ import annotations

import io
from collections.abc import Callable, Sequence
from itertools import permutations
from pathlib import Path

from PIL import Image, ImageChops, ImageDraw

from remarkable_mcp.penna import Kalibrering, kalibrering_ur_par, spara_kalibrering
from remarkable_mcp.rendering import BREDD, HOJD

KANT = 160  # Appens verktygsfält tar drag som börjar närmare vänsterkanten än 113 bildpunkter.
HOGERKANT = 40
TOPP = 120  # Zoomvisaren och stängknappen.
BOTTEN = 120
CELL = 20
VIT = 200
LUFT = 40
RAM = 12
ROD = (255, 0, 0)
MITT = BREDD / 2
SKARM_PUNKTER = ((2000, 2000), (7600, 2500), (2500, 11000), (6800, 9000))  # Ojämna, så att ingen spegling passar.
KRYSS = 60
MARKE_MIN = 20
SKILLNAD = 64
TOLERANS = 40
VANTA_S = 2.0
HANDSTIL = 0.6  # Svaret i marginalen skrivs mindre. Mätt 7/11: luckorna i guiden var 80 till 190 bildpunkter höga.

Punkt = tuple[float, float]
Ruta = tuple[float, float, float, float]


class KalibreringMisslyckades(Exception):
    """Märkena gick inte att hitta eller stämmer inte med varandra."""


def ram(drag: Sequence[Sequence[Punkt]]) -> Ruta:
    xs = [x for d in drag for x, _ in d]
    ys = [y for d in drag for _, y in d]
    return min(xs), min(ys), max(xs), max(ys)


def markera(bild: Image.Image, drag: Sequence[Sequence[Punkt]]) -> Image.Image:
    """Skärmbilden med de nya dragen inramade i rött. Koordinaterna räknas från sidans mitt."""
    ut = bild.convert("RGB")
    x0, y0, x1, y1 = ram(drag)
    ImageDraw.Draw(ut).rectangle((x0 + MITT - RAM, y0 - RAM, x1 + MITT + RAM, y1 + RAM), outline=ROD, width=4)
    return ut


def forminskad(drag: Sequence[Sequence[Punkt]], x: float, y: float) -> list[list[Punkt]]:
    """Drag ritade från (0, 0) i full storlek, flyttade till (x, y) i marginalens storlek."""
    return [[(x + px * HANDSTIL, y + py * HANDSTIL) for px, py in d] for d in drag]


def _fria_celler(bild: Image.Image, fraga: Ruta) -> list[list[bool]]:
    kol, rad = BREDD // CELL, HOJD // CELL
    vit = bild.convert("L").crop((0, 0, kol * CELL, rad * CELL)).point(lambda v: 255 if v > VIT else 0)
    medel = vit.reduce(CELL)
    hinder = (fraga[0] + MITT - RAM, fraga[1] - RAM, fraga[2] + MITT + RAM, fraga[3] + RAM)
    fri = []
    for r in range(rad):
        y = r * CELL
        rad_fri = []
        for c in range(kol):
            x = c * CELL
            utanfor = x < KANT or x + CELL > BREDD - HOGERKANT or y < TOPP or y + CELL > HOJD - BOTTEN
            krock = x < hinder[2] and x + CELL > hinder[0] and y < hinder[3] and y + CELL > hinder[1]
            rad_fri.append(not utanfor and not krock and medel.getpixel((c, r)) == 255)
        fri.append(rad_fri)
    return fri


def _rektanglar(fri: list[list[bool]]):
    """Största tomma rektangeln för varje cell och höjd, ur kolumnhöjderna rad för rad."""
    kol = len(fri[0])
    hojder = [0] * kol
    for r, rad in enumerate(fri):
        hojder = [h + 1 if f else 0 for h, f in zip(hojder, rad)]
        for c, h in enumerate(hojder):
            if h == 0:
                continue
            v = c
            while v > 0 and hojder[v - 1] >= h:
                v -= 1
            o = c
            while o + 1 < kol and hojder[o + 1] >= h:
                o += 1
            yield v * CELL, (o - v + 1) * CELL, (r - h + 1) * CELL, (r + 1) * CELL


def ledig_yta(bild: Image.Image, fraga: Ruta, hojd: Callable[[float], float]) -> tuple[float, float, float] | None:
    """Var svaret får plats: x från sidans mitt, y och bredd. Närmast under frågan går först."""
    mal = fraga[3] + LUFT
    mitt = (fraga[0] + fraga[2]) / 2 + MITT
    behov: dict[float, float] = {}
    basta: tuple[float, tuple[float, float, float]] | None = None
    for x0, bredd, topp, botten in _rektanglar(_fria_celler(bild, fraga)):
        inre = bredd - LUFT
        if inre <= 0:
            continue
        h = behov.setdefault(inre, hojd(inre))
        if h > botten - topp:
            continue
        y = min(max(mal, topp), botten - h)
        poang = abs(y - mal) + (0 if y >= fraga[3] else HOJD) + abs(x0 + bredd / 2 - mitt) / 4
        if basta is None or poang < basta[0]:
            basta = (poang, (x0 + LUFT / 2 - MITT, y, inre))
    return basta[1] if basta else None


def _kluster(mask: Image.Image) -> list[list[tuple[int, int]]]:
    bredd, hojd = mask.size
    data = mask.load()
    sett: set[tuple[int, int]] = set()
    grupper = []
    for y in range(hojd):
        for x in range(bredd):
            if not data[x, y] or (x, y) in sett:
                continue
            grupp, koa = [], [(x, y)]
            sett.add((x, y))
            while koa:
                px, py = koa.pop()
                grupp.append((px, py))
                for nx in (px - 1, px, px + 1):
                    for ny in (py - 1, py, py + 1):
                        if 0 <= nx < bredd and 0 <= ny < hojd and data[nx, ny] and (nx, ny) not in sett:
                            sett.add((nx, ny))
                            koa.append((nx, ny))
            grupper.append(grupp)
    return grupper


def hitta_marken(fore: Image.Image, efter: Image.Image) -> list[Punkt]:
    """Mitten på varje nytt märke, från sidans mitt. Ändringar i verktygsfältet och kanterna räknas inte."""
    skillnad = ImageChops.difference(fore.convert("L"), efter.convert("L")).point(lambda v: 255 if v > SKILLNAD else 0)
    skillnad = skillnad.crop((KANT, TOPP, BREDD - HOGERKANT, HOJD - BOTTEN))
    kluster = [g for g in _kluster(skillnad.convert("1")) if len(g) >= MARKE_MIN]
    if not kluster:
        raise KalibreringMisslyckades("Inga kryss syns på skärmen. Välj pennan i verktygsfältet, gå till en tom sida "
                                      "och försök igen.")
    if len(kluster) != len(SKARM_PUNKTER):
        raise KalibreringMisslyckades(f"Hittade {len(kluster)} märken på skärmen, väntade {len(SKARM_PUNKTER)}.")
    return [(sum(x for x, _ in g) / len(g) + KANT - MITT, sum(y for _, y in g) / len(g) + TOPP) for g in kluster]


def skarmkalibrering(enhet: Sequence[Punkt], skarm: Sequence[Punkt]) -> Kalibrering:
    """Tre märken ger avbildningen och det fjärde kontrollerar den. Ordningen på skärmen kan vara vilken som helst."""
    basta: tuple[float, Kalibrering] | None = None
    for ordning in permutations(range(len(enhet))):
        par = [(skarm[ordning[i]], enhet[i]) for i in range(3)]
        try:
            kalibrering = kalibrering_ur_par(par)
        except ValueError:
            continue
        x, y = kalibrering.till_enhet(*skarm[ordning[3]])
        fel = max(abs(x - enhet[3][0]), abs(y - enhet[3][1]))
        if kalibrering.rimlig() and (basta is None or fel < basta[0]):
            basta = (fel, kalibrering)
    if basta is None or basta[0] > TOLERANS:
        raise KalibreringMisslyckades("Märkena på skärmen stämmer inte med varandra.")
    return basta[1]


def kryss(punkter: Sequence[Punkt]) -> list[list[tuple[int, int]]]:
    """Ett kryss per punkt i pennans koordinater. Mitten blir densamma hur axlarna än vänder."""
    drag = []
    for x, y in punkter:
        drag += [[(round(x - KRYSS), round(y)), (round(x + KRYSS), round(y))],
                 [(round(x), round(y - KRYSS)), (round(x), round(y + KRYSS))]]
    return drag


def kalibrera_skarm(skarm: Callable[[], bytes], orientering: Callable[[], str], spela: Callable[[tuple], None],
                    fil: Path, vanta: Callable[[float], None] | None = None) -> Kalibrering:
    """Ritar fyra kryss i den öppna boken och mäter var de hamnar på skärmen."""
    if orientering() != "Portrait":
        raise KalibreringMisslyckades("Håll plattan upprätt med verktygsfältet till vänster och försök igen.")
    fore = Image.open(io.BytesIO(skarm()))
    spela(SKARM_PUNKTER)
    if vanta is None:
        import time
        vanta = time.sleep
    vanta(VANTA_S)
    efter = Image.open(io.BytesIO(skarm()))
    kalibrering = skarmkalibrering(SKARM_PUNKTER, hitta_marken(fore, efter))
    spara_kalibrering(fil, kalibrering)
    return kalibrering

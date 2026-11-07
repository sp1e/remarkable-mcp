"""Ritar en .rm-sida som PNG, så att Claude kan läsa handskriften som bild."""
from __future__ import annotations

import io
import struct
from dataclasses import dataclass
from math import isfinite

from PIL import Image, ImageDraw
from rmscene import read_tree
from rmscene import scene_items as si
from rmscene.text import TextDocument

BREDD = 1404
HOJD = 1872
MARGINAL = 40
MAX_KANT = 2000
MAX_RITYTA = 2 * MAX_KANT
MAX_STRECK_PX = 60
RADHOJD = 70
RADHOJD_PER_STIL = {si.ParagraphStyle.HEADING: 150, si.ParagraphStyle.BULLET: 35,
                    si.ParagraphStyle.BULLET2: 35, si.ParagraphStyle.CHECKBOX: 35,
                    si.ParagraphStyle.CHECKBOX_CHECKED: 35}
SUDD = {si.Pen.ERASER, si.Pen.ERASER_AREA}
LJUSA = {si.Pen.HIGHLIGHTER_1, si.Pen.HIGHLIGHTER_2, si.Pen.SHADER}
VITT = (255, 255, 255)
SVART = (0, 0, 0)
GRATON_LJUS = (215, 215, 215)
PALETT = {si.PenColor.BLACK: SVART, si.PenColor.GRAY: (144, 144, 144), si.PenColor.WHITE: VITT,
          si.PenColor.YELLOW: (251, 247, 25), si.PenColor.GREEN: (0, 255, 0),
          si.PenColor.PINK: (255, 192, 203), si.PenColor.BLUE: (78, 105, 201),
          si.PenColor.RED: (179, 62, 57), si.PenColor.GRAY_OVERLAP: (125, 125, 125),
          si.PenColor.HIGHLIGHT: (255, 237, 117), si.PenColor.GREEN_2: (161, 216, 125),
          si.PenColor.CYAN: (139, 208, 229), si.PenColor.MAGENTA: (183, 130, 205),
          si.PenColor.YELLOW_2: (247, 232, 81)}


class OlasbarSida(Exception):
    """Sidans fil gick inte att tolka."""


@dataclass(frozen=True)
class Sidbild:
    png: bytes
    text: str
    streck: int
    tom: bool


@dataclass(frozen=True)
class Streck:
    linje: si.Line
    punkter: tuple[si.Point, ...]
    dx: float
    dy: float


@dataclass(frozen=True)
class Bakgrund:
    """PDF-sidan under strecken. Bredd och höjd är sidans yta i .rm-enheter, oavsett bildens storlek."""
    bild: Image.Image
    bredd: float
    hojd: float


def _las_text(rottext: si.Text | None) -> tuple[str, dict]:
    """Skriven text och varje teckens y-läge, som ankrade lager utgår från."""
    if rottext is None:
        return "", {}
    stycken = TextDocument.from_scene_item(rottext).contents
    y = rottext.pos_y
    lagen = {}
    rader = []
    for stycke in stycken:
        y += RADHOJD_PER_STIL.get(stycke.style.value, RADHOJD)
        lagen[stycke.start_id] = y
        for spann in stycke.contents:
            lagen.update(dict.fromkeys(spann.i, y))
        rader.append("".join(str(spann) for spann in stycke.contents))
    return "\n".join(rader), lagen


def _samla(grupp: si.Group, dx: float, dy: float, ankare: dict, ut: list[Streck]) -> None:
    if grupp.visible is not None and not grupp.visible.value:
        return
    if grupp.anchor_id is not None:
        dx += grupp.anchor_origin_x.value if grupp.anchor_origin_x else 0.0
        dy += ankare.get(grupp.anchor_id.value, 0.0)
    for barn in grupp.children.values():
        if isinstance(barn, si.Group):
            _samla(barn, dx, dy, ankare, ut)
        elif isinstance(barn, si.Line) and barn.tool not in SUDD:
            giltiga = tuple(p for p in barn.points if isfinite(p.x + dx) and isfinite(p.y + dy))
            if giltiga:
                ut.append(Streck(barn, giltiga, dx, dy))


def farg(linje: si.Line) -> tuple[int, int, int]:
    """Streckets färg. Överstrykning tonas mot vitt, så att bläcket under syns."""
    rgba = linje.color_rgba
    bas = tuple(rgba[:3]) if rgba else PALETT.get(linje.color, SVART)
    if linje.tool not in LJUSA:
        return bas
    return GRATON_LJUS if bas == SVART else tuple((kanal + 255) // 2 for kanal in bas)


def ram(streck: list[Streck], bakgrund: Bakgrund | None = None) -> tuple[float, float, float, float]:
    """Sidans yta i plattans koordinater, utökad med PDF-sidan och det som ritats utanför sidan."""
    xs = [p.x + s.dx for s in streck for p in s.punkter]
    ys = [p.y + s.dy for s in streck for p in s.punkter]
    bredd = max(BREDD, bakgrund.bredd) if bakgrund else BREDD
    hojd = max(HOJD, bakgrund.hojd) if bakgrund else HOJD
    return (min([-bredd / 2, *(x - MARGINAL for x in xs)]), min([0, *(y - MARGINAL for y in ys)]),
            max([bredd / 2, *(x + MARGINAL for x in xs)]), max([hojd, *(y + MARGINAL for y in ys)]))


def _rita(streck: list[Streck], bakgrund: Bakgrund | None) -> Image.Image:
    x0, y0, x1, y1 = ram(streck, bakgrund)
    skala = min(1.0, MAX_RITYTA / max(x1 - x0, y1 - y0))
    bild = Image.new("RGB", (max(1, round((x1 - x0) * skala)), max(1, round((y1 - y0) * skala))), VITT)
    if bakgrund is not None:
        storlek = (max(1, round(bakgrund.bredd * skala)), max(1, round(bakgrund.hojd * skala)))
        bild.paste(bakgrund.bild.resize(storlek), (round((-bakgrund.bredd / 2 - x0) * skala), round(-y0 * skala)))
    rita = ImageDraw.Draw(bild)
    for s in sorted(streck, key=lambda s: s.linje.tool not in LJUSA):
        ton = farg(s.linje)
        punkter = [((p.x + s.dx - x0) * skala, (p.y + s.dy - y0) * skala) for p in s.punkter]
        bredder = [min(MAX_STRECK_PX, max(2, round(p.width / 4 * skala))) for p in s.punkter]
        if len(punkter) == 1:
            x, y = punkter[0]
            rita.ellipse((x - 2, y - 2, x + 2, y + 2), fill=ton)
        for a, b, bredd in zip(punkter, punkter[1:], bredder):
            rita.line([a, b], fill=ton, width=bredd)
    bild.thumbnail((MAX_KANT, MAX_KANT), Image.Resampling.LANCZOS)
    return bild


def las_streck(data: bytes) -> tuple[str, list[Streck]]:
    """Skriven text och synliga streck i skrivordning."""
    if not data:
        return "", []
    streck: list[Streck] = []
    try:
        trad = read_tree(io.BytesIO(data))
        text, ankare = _las_text(trad.root_text)
        _samla(trad.root, 0.0, 0.0, ankare, streck)
    except (ValueError, EOFError, IndexError, KeyError, AssertionError, RecursionError, struct.error) as fel:
        raise OlasbarSida("Sidan gick inte att tolka.") from fel
    return text, streck


def rendera(data: bytes, bakgrund: Bakgrund | None = None) -> Sidbild:
    """Ritar sidan. Med bakgrund ligger strecken ovanpå PDF-sidan."""
    text, streck = las_streck(data)
    if not streck and not text.strip() and bakgrund is None:
        return Sidbild(b"", "", 0, True)
    ut = io.BytesIO()
    _rita(streck, bakgrund).save(ut, format="PNG", optimize=True)
    return Sidbild(ut.getvalue(), text, len(streck), False)

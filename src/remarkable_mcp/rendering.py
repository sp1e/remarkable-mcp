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
GRATON_LJUS = 215


class OlasbarSida(Exception):
    """Sidans fil gick inte att tolka."""


@dataclass(frozen=True)
class Sidbild:
    png: bytes
    text: str
    streck: int
    tom: bool


@dataclass(frozen=True)
class _Streck:
    linje: si.Line
    punkter: tuple[si.Point, ...]
    dx: float
    dy: float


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


def _samla(grupp: si.Group, dx: float, dy: float, ankare: dict, ut: list[_Streck]) -> None:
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
                ut.append(_Streck(barn, giltiga, dx, dy))


def _farg(linje: si.Line) -> int:
    if linje.color == si.PenColor.WHITE:
        return 255
    return GRATON_LJUS if linje.tool in LJUSA else 0


def _rita(streck: list[_Streck]) -> Image.Image:
    xs = [p.x + s.dx for s in streck for p in s.punkter]
    ys = [p.y + s.dy for s in streck for p in s.punkter]
    x0 = min([-BREDD / 2, *(x - MARGINAL for x in xs)])
    x1 = max([BREDD / 2, *(x + MARGINAL for x in xs)])
    y0 = min([0, *(y - MARGINAL for y in ys)])
    y1 = max([HOJD, *(y + MARGINAL for y in ys)])
    skala = min(1.0, MAX_RITYTA / max(x1 - x0, y1 - y0))
    bild = Image.new("L", (max(1, round((x1 - x0) * skala)), max(1, round((y1 - y0) * skala))), 255)
    rita = ImageDraw.Draw(bild)
    for s in sorted(streck, key=lambda s: s.linje.tool not in LJUSA):
        farg = _farg(s.linje)
        punkter = [((p.x + s.dx - x0) * skala, (p.y + s.dy - y0) * skala) for p in s.punkter]
        bredder = [min(MAX_STRECK_PX, max(2, round(p.width / 4 * skala))) for p in s.punkter]
        if len(punkter) == 1:
            x, y = punkter[0]
            rita.ellipse((x - 2, y - 2, x + 2, y + 2), fill=farg)
        for a, b, bredd in zip(punkter, punkter[1:], bredder):
            rita.line([a, b], fill=farg, width=bredd)
    bild.thumbnail((MAX_KANT, MAX_KANT), Image.Resampling.LANCZOS)
    return bild


def rendera(data: bytes) -> Sidbild:
    if not data:
        return Sidbild(b"", "", 0, True)
    streck: list[_Streck] = []
    try:
        trad = read_tree(io.BytesIO(data))
        text, ankare = _las_text(trad.root_text)
        _samla(trad.root, 0.0, 0.0, ankare, streck)
    except (ValueError, EOFError, IndexError, KeyError, AssertionError, RecursionError, struct.error) as fel:
        raise OlasbarSida("Sidan gick inte att tolka.") from fel
    if not streck and not text.strip():
        return Sidbild(b"", "", 0, True)
    ut = io.BytesIO()
    _rita(streck).save(ut, format="PNG", optimize=True)
    return Sidbild(ut.getvalue(), text, len(streck), False)

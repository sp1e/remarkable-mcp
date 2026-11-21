"""Palettremsan: en PDF med färgrutor längs högerkanten, som ligger öppen på plattan medan du ritar.

En bildpunkt i PDF:en är en enhet i plattans .rm-koordinater, så samma tabell ritar rutorna och avgör vilken
ruta pennan träffade. Plattan visar gråskala, därför står färgens namn i varje ruta.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path

from PIL import Image, ImageDraw

from remarkable_mcp.beslutsblad import DPI, _typsnitt
from remarkable_mcp.rendering import BREDD, HOJD

FARGER = (("Svart", "#1a1a1a"), ("Röd", "#d62828"), ("Orange", "#f77f00"), ("Gul", "#f4c20d"),
          ("Grön", "#2a9d48"), ("Turkos", "#17a2b8"), ("Blå", "#1d5fd1"), ("Lila", "#7b2cbf"),
          ("Rosa", "#e85d9c"), ("Brun", "#8b5a2b"))
VERKTYG = (("sudd", "Sudd"), ("angra", "Ångra"), ("tjockare", "Tjockare"), ("tunnare", "Tunnare"))
MIN_FRAN_VANSTER = 160  # Plattans verktygsfält ligger längs vänsterkanten och tar tryck som börjar där.
RUTBREDD = 180
HOGERMARGINAL = 30
TOPP = 130  # Under plattans knappar i sidans övre hörn.
BOTTEN = 70
MELLANRUM = 9
PROVHOJD = 52
TEXTSTORLEK = 28


@dataclass(frozen=True)
class Val:
    """Det en ruta betyder. typ är farg, sudd, angra, tjockare eller tunnare, och varde är färgens hexkod."""
    typ: str
    namn: str
    varde: str = ""


@dataclass(frozen=True)
class Ruta:
    """Rutans läge i PDF:ens bildpunkter, med origo i sidans övre vänstra hörn."""
    val: Val
    x0: int
    y0: int
    x1: int
    y1: int


def _rutor() -> tuple[Ruta, ...]:
    val = [*(Val("farg", namn, kod) for namn, kod in FARGER), *(Val(typ, namn) for typ, namn in VERKTYG)]
    steg = (HOJD - TOPP - BOTTEN + MELLANRUM) / len(val)
    x1 = BREDD - HOGERMARGINAL
    return tuple(Ruta(v, x1 - RUTBREDD, round(TOPP + nr * steg), x1, round(TOPP + (nr + 1) * steg) - MELLANRUM)
                 for nr, v in enumerate(val))


RUTOR = _rutor()


def ruta_vid(x: float, y: float) -> Val | None:
    """Valet i rutan under punkten. Sidans koordinater: x från sidans mitt, y nedåt, som pennans kalibrering ger."""
    px = x + BREDD / 2
    for ruta in RUTOR:
        if ruta.x0 <= px <= ruta.x1 and ruta.y0 <= y <= ruta.y1:
            return ruta.val
    return None


def _rita_ruta(rita: ImageDraw.ImageDraw, ruta: Ruta) -> None:
    """Färgrutor får ett färgprov överst. Namnet står alltid svart på vitt, läsbart i gråskala."""
    rita.rectangle((ruta.x0, ruta.y0, ruta.x1, ruta.y1), fill="#ffffff", outline="#000000", width=3)
    text_y = (ruta.y0 + ruta.y1) / 2
    if ruta.val.typ == "farg":
        rita.rectangle((ruta.x0 + 3, ruta.y0 + 3, ruta.x1 - 3, ruta.y0 + PROVHOJD), fill=ruta.val.varde)
        text_y = (ruta.y0 + PROVHOJD + ruta.y1) / 2
    rita.text(((ruta.x0 + ruta.x1) / 2, text_y), ruta.val.namn, font=_typsnitt(TEXTSTORLEK), fill="#000000",
              anchor="mm")


def palett_bild() -> Image.Image:
    bild = Image.new("RGB", (BREDD, HOJD), "#ffffff")
    rita = ImageDraw.Draw(bild)
    for ruta in RUTOR:
        _rita_ruta(rita, ruta)
    return bild


def palett_pdf(fil: Path) -> Path:
    """Skriver remsan som en ensidig PDF. Resten av sidan är tom rityta. Palettbild sparas utan JPEG-brus."""
    ut = io.BytesIO()
    palett_bild().convert("P", palette=Image.Palette.ADAPTIVE).save(ut, format="PDF", resolution=DPI)
    fil = Path(fil)
    fil.parent.mkdir(parents=True, exist_ok=True)
    fil.write_bytes(ut.getvalue())
    return fil

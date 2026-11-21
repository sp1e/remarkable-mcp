"""Bläcket sjunker in, som i Tom Riddles dagbok: frågan suddas när den skickas och svaret när nästa fråga skickas.

Suddet följer varje drag med pennans baksida, så det rör bara bläck där Riddle eller skribenten nyss skrev. Frågan
sparas som bild och svaret som text i arkivet innan något suddas.
"""
from __future__ import annotations

import math
from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import datetime
from pathlib import Path

from remarkable_mcp.penna import sudd_som_paket
from remarkable_mcp.rendering import BREDD, HOJD

Punkt = tuple[float, float]
FORLANGNING = 12.0  # Mätt 8/11: utan förlängning blev en prick kvar vid streckets ände.


def _pa_sidan(punkt: Punkt) -> Punkt:
    return min(max(punkt[0], -BREDD / 2), BREDD / 2), min(max(punkt[1], 0.0), float(HOJD))


def _bortom(fran: Punkt, till: Punkt) -> Punkt:
    langd = math.dist(fran, till)
    if langd == 0:
        return till
    return (till[0] + (till[0] - fran[0]) / langd * FORLANGNING, till[1] + (till[1] - fran[1]) / langd * FORLANGNING)


def forlangd(drag: list[Punkt]) -> list[Punkt]:
    """Draget förlängt en bit åt båda hållen, inom sidan. En prick blir ett kort vågrätt streck."""
    if len(drag) == 1 or all(p == drag[0] for p in drag):
        x, y = drag[0]
        return [_pa_sidan((x - FORLANGNING, y)), _pa_sidan((x + FORLANGNING, y))]
    return [_pa_sidan(p) for p in (_bortom(drag[1], drag[0]), *drag, _bortom(drag[-2], drag[-1]))]


def skriv_med_suddet(skrivare: Callable[[], AbstractContextManager]) -> Callable:
    """Suddar dragen i pennans koordinater. Lutningen växlar mellan varje sudd, också mellan anrop, eftersom kärnan
    släpper en lutning som inte ändrats och appen då inte suddar."""
    udda = False

    def sudda(drag: list[list[tuple[int, int]]], avbryt: Callable[[], bool]) -> bool:
        nonlocal udda
        with skrivare() as penna:
            for punkter in drag:
                if avbryt():
                    return False
                penna.spela(sudd_som_paket(punkter, udda=udda))
                udda = not udda
        return True
    return sudda


class Arkiv:
    """Frågan som bild och svaret som text, så att inget som sjunker in går förlorat."""

    def __init__(self, mapp: Path):
        self._mapp = mapp

    def fraga(self, png: bytes) -> str:
        self._mapp.mkdir(parents=True, exist_ok=True)
        namn = datetime.now().strftime("%Y-%m-%d_%H%M%S_%f")
        (self._mapp / f"{namn}-fraga.png").write_bytes(png)
        return namn

    def svar(self, namn: str, text: str) -> None:
        (self._mapp / f"{namn}-svar.txt").write_bytes(text.encode("utf-8"))

    def senaste(self, antal: int) -> list[str]:
        """De senaste svaren, äldst först. En fråga utan svar hoppas över."""
        filer = sorted(self._mapp.glob("*-svar.txt")) if self._mapp.is_dir() else []
        return [fil.read_bytes().decode("utf-8", "replace") for fil in filer[-antal:]]

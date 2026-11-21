"""Gör en sida till en film där strecken växer fram i skrivordning, som MP4 eller GIF."""
from __future__ import annotations

import subprocess
import tempfile
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from math import ceil, dist
from pathlib import Path

from PIL import Image, ImageDraw

from remarkable_mcp.rendering import MAX_STRECK_PX, VITT, Streck, farg, ram

SKALA = 0.5
PRICK_LANGD = 1.0
PRICK_RADIE = 2
MIN_SEKUNDER = 0.5
MAX_SEKUNDER = 60.0
MAX_FPS = 30
SLUTPAUS_MS = 1500
FFMPEG_TIDSGRANS_S = 300
MAX_FELTEXT = 300

Punkt = tuple[float, float]


class FilmFel(Exception):
    """Filmen gick inte att göra. Meddelandet är skrivet för att visas för användaren."""


class TomSida(FilmFel):
    """Sidan saknar streck."""


class FfmpegSaknas(FilmFel):
    """MP4 kräver ffmpeg, som inte följer med servern."""


@dataclass(frozen=True)
class _Steg:
    """En bit av ett streck mellan två punkter. En prick har samma start och slut."""
    a: Punkt
    b: Punkt
    bredd: int
    ton: tuple[int, int, int]
    langd: float


def _matt(streck: list[Streck]) -> tuple[int, int]:
    """Rutans mått. Jämna tal, annars vägrar ffmpeg yuv420p."""
    x0, y0, x1, y1 = ram(streck)
    bredd, hojd = ceil((x1 - x0) * SKALA), ceil((y1 - y0) * SKALA)
    return max(2, bredd + bredd % 2), max(2, hojd + hojd % 2)


def _steg(streck: list[Streck]) -> list[_Steg]:
    """Alla streck som bitar i skrivordning. Prickar får en längd, så att de tar plats i filmen."""
    x0, y0, _, _ = ram(streck)
    ut: list[_Steg] = []
    for s in streck:
        ton = farg(s.linje)
        punkter = [((p.x + s.dx - x0) * SKALA, (p.y + s.dy - y0) * SKALA) for p in s.punkter]
        bredder = [min(MAX_STRECK_PX, max(2, round(p.width / 4 * SKALA))) for p in s.punkter]
        bitar = [_Steg(a, b, bredd, ton, dist(a, b)) for a, b, bredd in zip(punkter, punkter[1:], bredder)]
        if not any(bit.langd for bit in bitar):
            bitar = [_Steg(punkter[0], punkter[0], bredder[0], ton, PRICK_LANGD)]
        ut.extend(bitar)
    return ut


def _rita(rita: ImageDraw.ImageDraw, steg: _Steg, andel: float = 1.0) -> None:
    (ax, ay), (bx, by) = steg.a, steg.b
    if steg.a == steg.b:
        rita.ellipse((ax - PRICK_RADIE, ay - PRICK_RADIE, ax + PRICK_RADIE, ay + PRICK_RADIE), fill=steg.ton)
        return
    rita.line([steg.a, (ax + (bx - ax) * andel, ay + (by - ay) * andel)], fill=steg.ton, width=steg.bredd)


def _rutor(streck: list[Streck], antal: int) -> Iterator[Image.Image]:
    bild = Image.new("RGB", _matt(streck), VITT)
    rita = ImageDraw.Draw(bild)
    steg = _steg(streck)
    total = sum(bit.langd for bit in steg)
    klart = 0.0
    nasta = 0
    for ruta in range(1, antal + 1):
        mal = total * ruta / antal
        while nasta < len(steg) and (ruta == antal or klart + steg[nasta].langd <= mal):
            _rita(rita, steg[nasta])
            klart += steg[nasta].langd
            nasta += 1
        kopia = bild.copy()
        if nasta < len(steg) and mal > klart:
            _rita(ImageDraw.Draw(kopia), steg[nasta], (mal - klart) / steg[nasta].langd)
        yield kopia


def bildrutor(streck: list[Streck], antal: int) -> Iterator[Image.Image]:
    """Ruta i av antal visar strecken fram till andelen i/antal av den totala strecklängden."""
    if not streck:
        raise TomSida("Sidan är tom, det finns inga streck att göra film av.")
    return _rutor(streck, max(1, antal))


def _takt(sekunder: float, fps: int) -> tuple[int, int]:
    """Bildfrekvens och antal rutor inom rimliga gränser, så att en felskrivning inte fyller disken."""
    fps = min(MAX_FPS, max(1, round(fps)))
    sekunder = min(MAX_SEKUNDER, max(MIN_SEKUNDER, sekunder))
    return fps, max(1, round(sekunder * fps))


def som_gif(streck: list[Streck], fil: Path, sekunder: float = 8.0, fps: int = 10) -> None:
    """Sista rutan står kvar en stund innan filmen börjar om."""
    fps, antal = _takt(sekunder, fps)
    rutor = bildrutor(streck, antal)
    tid = round(1000 / fps)
    next(rutor).save(Path(fil), format="GIF", save_all=True, append_images=rutor, loop=0,
                     duration=[tid] * (antal - 1) + [tid + SLUTPAUS_MS])


def _kommando(matt: tuple[int, int], fps: int, fil: Path) -> list[str]:
    return ["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{matt[0]}x{matt[1]}",
            "-r", str(fps), "-i", "-", "-pix_fmt", "yuv420p", "-movflags", "+faststart", str(fil)]


def som_mp4(streck: list[Streck], fil: Path, sekunder: float = 8.0, fps: int = 30,
            kor: Callable = subprocess.run) -> None:
    """Rutorna går som rå RGB till ffmpeg via stdin. De mellanlagras på disk, annars ligger hela filmen i minnet."""
    fps, antal = _takt(sekunder, fps)
    rutor = bildrutor(streck, antal)
    fil = Path(fil)
    with tempfile.TemporaryFile() as ra:
        for ruta in rutor:
            ra.write(ruta.tobytes())
        ra.seek(0)
        try:
            utfall = kor(_kommando(_matt(streck), fps, fil), stdin=ra, stdout=subprocess.DEVNULL,
                         stderr=subprocess.PIPE, timeout=FFMPEG_TIDSGRANS_S)
        except FileNotFoundError as fel:
            raise FfmpegSaknas("ffmpeg hittades inte. Installera det med 'winget install Gyan.FFmpeg' och starta om "
                               "servern, eller välj GIF.") from fel
        except subprocess.TimeoutExpired as fel:
            raise FilmFel(f"ffmpeg blev inte klar på {FFMPEG_TIDSGRANS_S} sekunder.") from fel
    if utfall.returncode != 0:
        fil.unlink(missing_ok=True)
        orsak = (utfall.stderr or b"").decode("utf-8", "replace").strip()[-MAX_FELTEXT:]
        raise FilmFel(f"ffmpeg kunde inte göra filmen: {orsak}")

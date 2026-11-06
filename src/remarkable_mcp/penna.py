"""Pennans råa händelser från plattan, och tillbaka som drag.

Händelserna är Linux input_event på aarch64: sekunder, mikrosekunder, typ, kod och värde.
Skrivna händelser ritas av plattans egen app, som också sparar dem. Inga filer på plattan rörs.
"""
from __future__ import annotations

import json
import struct
import subprocess
import time
from collections.abc import Iterable, Iterator
from dataclasses import asdict, dataclass
from pathlib import Path

from remarkable_mcp.platta import ssh_argv
from remarkable_mcp.rendering import BREDD, HOJD

HANDELSE = struct.Struct("<qqHHi")
EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
ABS_X, ABS_Y, ABS_TRYCK, ABS_AVSTAND, ABS_LUTNING_X, ABS_LUTNING_Y = 0, 1, 24, 25, 26, 27
BTN_PENNA, BTN_SUDD, BTN_BERORING = 320, 321, 330
MAX_X, MAX_Y, MAX_TRYCK = 9620, 13000, 4096
ENHET_PENNA = "/dev/input/event2"
ENHET_BERORING = "/dev/input/event3"
AVSTAND_LUFT = 200
TRYCK_DRAG = 2200
PAUS_PAKET_S = 0.004
LASBLOCK = 4096


@dataclass(frozen=True)
class Pennlage:
    x: int = 0
    y: int = 0
    tryck: int = 0
    avstand: int = 0
    lutning_x: int = 0
    lutning_y: int = 0
    narvaro: bool = False
    nere: bool = False
    sudd: bool = False


class Penntolk:
    """Gör en byteström till ett läge per rapport. Poster kan vara delade mellan läsningar."""

    AXLAR = {ABS_X: "x", ABS_Y: "y", ABS_TRYCK: "tryck", ABS_AVSTAND: "avstand",
             ABS_LUTNING_X: "lutning_x", ABS_LUTNING_Y: "lutning_y"}
    KNAPPAR = {BTN_PENNA: "narvaro", BTN_SUDD: "sudd", BTN_BERORING: "nere"}

    def __init__(self):
        self._rest = b""
        self._lage: dict[str, int | bool] = {}

    def mata(self, data: bytes) -> list[Pennlage]:
        data = self._rest + data
        hela = len(data) - len(data) % HANDELSE.size
        self._rest = data[hela:]
        lagen: list[Pennlage] = []
        for _, _, typ, kod, varde in HANDELSE.iter_unpack(data[:hela]):
            if typ == EV_ABS and kod in self.AXLAR:
                self._lage[self.AXLAR[kod]] = varde
            elif typ == EV_KEY and kod in self.KNAPPAR:
                self._lage[self.KNAPPAR[kod]] = bool(varde)
            elif typ == EV_SYN and kod == 0:
                lagen.append(Pennlage(**self._lage))
        return lagen


@dataclass(frozen=True)
class Kalibrering:
    """Från sidans koordinater till pennans: enhet_x = xx*x + xy*y + x0, enhet_y = yx*x + yy*y + y0."""
    xx: float = MAX_X / BREDD
    xy: float = 0.0
    x0: float = MAX_X / 2
    yx: float = 0.0
    yy: float = MAX_Y / HOJD
    y0: float = 0.0

    def till_enhet(self, x: float, y: float) -> tuple[int, int]:
        return (round(self.xx * x + self.xy * y + self.x0), round(self.yx * x + self.yy * y + self.y0))

    def fran_enhet(self, x: float, y: float) -> tuple[float, float]:
        det = self.xx * self.yy - self.xy * self.yx
        a, b = x - self.x0, y - self.y0
        return ((self.yy * a - self.xy * b) / det, (self.xx * b - self.yx * a) / det)


def _los(punkter: list[tuple[float, float]], varden: list[float]) -> tuple[float, float, float]:
    """Löser a*x + b*y + c = värde för tre punkter."""
    (x1, y1), (x2, y2), (x3, y3) = punkter
    v1, v2, v3 = varden
    det = x1 * (y2 - y3) - y1 * (x2 - x3) + x2 * y3 - x3 * y2
    if abs(det) < 1e-6:
        raise ValueError("Punkterna ligger på en linje.")
    a = (v1 * (y2 - y3) - y1 * (v2 - v3) + v2 * y3 - v3 * y2) / det
    b = (x1 * (v2 - v3) - v1 * (x2 - x3) + x2 * v3 - x3 * v2) / det
    c = (x1 * (y2 * v3 - y3 * v2) - y1 * (x2 * v3 - x3 * v2) + v1 * (x2 * y3 - x3 * y2)) / det
    return a, b, c


def kalibrering_ur_par(par: list[tuple[tuple[float, float], tuple[float, float]]]) -> Kalibrering:
    """Tre par (punkt på sidan, punkt för pennan) bestämmer skala, spegling och axelbyte."""
    sida = [p[0] for p in par[:3]]
    xx, xy, x0 = _los(sida, [p[1][0] for p in par[:3]])
    yx, yy, y0 = _los(sida, [p[1][1] for p in par[:3]])
    return Kalibrering(xx, xy, x0, yx, yy, y0)


def spara_kalibrering(fil: Path, kalibrering: Kalibrering) -> None:
    fil.parent.mkdir(parents=True, exist_ok=True)
    fil.write_text(json.dumps(asdict(kalibrering)), encoding="utf-8")


def las_kalibrering(fil: Path) -> Kalibrering | None:
    return Kalibrering(**json.loads(fil.read_text(encoding="utf-8"))) if fil.exists() else None


def _paket(*poster: tuple[int, int, int]) -> bytes:
    return b"".join(HANDELSE.pack(0, 0, *post) for post in (*poster, (EV_SYN, 0, 0)))


def drag_som_paket(punkter: list[tuple[int, int]], tryck: int = TRYCK_DRAG) -> list[bytes]:
    """Ett drag från nedslag till lyft, i pennans koordinater. Varje paket avslutas med en rapport."""
    if not punkter:
        return []
    if any(not (0 <= x <= MAX_X and 0 <= y <= MAX_Y) for x, y in punkter):
        raise ValueError("Draget går utanför skrivytan.")
    x, y = punkter[0]
    return [_paket((EV_KEY, BTN_PENNA, 1), (EV_ABS, ABS_X, x), (EV_ABS, ABS_Y, y),
                   (EV_ABS, ABS_AVSTAND, AVSTAND_LUFT), (EV_ABS, ABS_TRYCK, 0)),
            _paket((EV_KEY, BTN_BERORING, 1), (EV_ABS, ABS_AVSTAND, 0), (EV_ABS, ABS_TRYCK, tryck)),
            *(_paket((EV_ABS, ABS_X, a), (EV_ABS, ABS_Y, b), (EV_ABS, ABS_TRYCK, tryck)) for a, b in punkter[1:]),
            _paket((EV_KEY, BTN_BERORING, 0), (EV_ABS, ABS_TRYCK, 0), (EV_ABS, ABS_AVSTAND, AVSTAND_LUFT)),
            _paket((EV_KEY, BTN_PENNA, 0))]


def strom(vard: str, nyckel: str, enhet: str = ENHET_PENNA) -> Iterator[bytes]:
    """Råa block från en indataenhet på plattan, tills anslutningen bryts."""
    process = subprocess.Popen(ssh_argv(vard, nyckel, f"cat {enhet}"), stdin=subprocess.DEVNULL,
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        while data := process.stdout.read1(LASBLOCK):
            yield data
    finally:
        process.kill()
        process.wait()


class Pennskrivare:
    """Spelar upp drag på plattan i pennans takt. dd delar strömmen i hela poster, som kärnan kräver."""

    def __init__(self, vard: str, nyckel: str, paus_s: float = PAUS_PAKET_S):
        self._paus_s = paus_s
        self._process = subprocess.Popen(
            ssh_argv(vard, nyckel, f"dd ibs={LASBLOCK} obs={HANDELSE.size} of={ENHET_PENNA}"),
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def spela(self, paket: Iterable[bytes]) -> None:
        for data in paket:
            self._process.stdin.write(data)
            self._process.stdin.flush()
            time.sleep(self._paus_s)

    def __enter__(self) -> "Pennskrivare":
        return self

    def __exit__(self, *_) -> None:
        self._process.stdin.close()
        self._process.wait(timeout=10)

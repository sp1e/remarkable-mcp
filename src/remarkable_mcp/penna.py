"""Pennans råa händelser från plattan, och tillbaka som drag.

Händelserna är Linux input_event på aarch64: sekunder, mikrosekunder, typ, kod och värde.
Skrivna händelser ritas av plattans egen app, som också sparar dem. Inga filer på plattan rörs.
"""
from __future__ import annotations

import json
import logging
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
ABS_MT_SLOT, ABS_MT_STORLEK, ABS_MT_VERKTYG, ABS_MT_SPAR = 47, 48, 55, 57
MT_VERKTYG_HANDFLATA = 2
MAX_X, MAX_Y, MAX_TRYCK = 9620, 13000, 4096
ENHET_PENNA = "/dev/input/event2"
ENHET_BERORING = "/dev/input/event3"
AVSTAND_LUFT = 200
TRYCK_DRAG = 3950  # Mätt 8/11: 2200 gav tunna drag (126–198 av 255); Simons egna ligger på 190–228.
PAUS_PAKET_S = 0.004
# Suddets värden ur den riktiga pennans inspelning 8/11.
SUDD_SVAVAR, SUDD_KONTAKT, SUDD_LYFT = 2800, 16500, 1800
SUDD_LUTNING = (-2200, 200)
SUDD_SVAVA = 5
LASBLOCK = 4096
STANG_S = 10
MARGINAL_YTA = 0.2

logg = logging.getLogger(__name__)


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
class Kontakt:
    """En kontakt på beröringsskärmen som började (slut=False) eller släppte (slut=True)."""
    slot: int
    slut: bool
    storlek: int = 0
    handflata: bool = False


class Beroringstolk:
    """Gör beröringsskärmens multitouch-poster till kontakter. Storleken är den största under kontakten.

    Skärmen skickar TOOL_TYPE bara när det ändras, så verktyget minns per slot även mellan kontakter."""

    def __init__(self):
        self._rest = b""
        self._slot = 0
        self._verktyg: dict[int, int] = {}
        self._aktiva: dict[int, list[int]] = {}

    def _slapp(self, slot: int, ut: list[Kontakt]) -> None:
        if slot in self._aktiva:
            storlek, handflata = self._aktiva.pop(slot)
            ut.append(Kontakt(slot, True, storlek, bool(handflata)))

    def mata(self, data: bytes) -> list[Kontakt]:
        data = self._rest + data
        hela = len(data) - len(data) % HANDELSE.size
        self._rest = data[hela:]
        ut: list[Kontakt] = []
        for _, _, typ, kod, varde in HANDELSE.iter_unpack(data[:hela]):
            if typ != EV_ABS:
                continue
            if kod == ABS_MT_SLOT:
                self._slot = varde
            elif kod == ABS_MT_SPAR:
                self._slapp(self._slot, ut)
                if varde >= 0:
                    self._aktiva[self._slot] = [0, self._verktyg.get(self._slot) == MT_VERKTYG_HANDFLATA]
                    ut.append(Kontakt(self._slot, False))
            elif kod == ABS_MT_VERKTYG:
                self._verktyg[self._slot] = varde
                if self._slot in self._aktiva and varde == MT_VERKTYG_HANDFLATA:
                    self._aktiva[self._slot][1] = True
            elif kod == ABS_MT_STORLEK and self._slot in self._aktiva:
                self._aktiva[self._slot][0] = max(self._aktiva[self._slot][0], varde)
        return ut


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

    def rimlig(self) -> bool:
        """Sidans hörn ska hamna på skrivytan, annars är värdena trasiga."""
        if self.xx * self.yy == self.xy * self.yx:
            return False
        horn = [self.till_enhet(x, y) for x in (-BREDD / 2, BREDD / 2) for y in (0, HOJD)]
        return all(abs(x - MAX_X / 2) <= MAX_X * (0.5 + MARGINAL_YTA) and
                   abs(y - MAX_Y / 2) <= MAX_Y * (0.5 + MARGINAL_YTA) for x, y in horn)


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
    """Saknad fil ger None. En trasig fil ger ValueError, så att pennan aldrig ritar på fel plats."""
    if not fil.exists():
        return None
    falt = json.loads(fil.read_text(encoding="utf-8"))
    if not isinstance(falt, dict) or set(falt) != set(asdict(Kalibrering())):
        raise ValueError(f"{fil} har fel fält.")
    try:
        kalibrering = Kalibrering(**{namn: float(varde) for namn, varde in falt.items()})
    except TypeError as fel:
        raise ValueError(f"{fil} har värden som inte är tal.") from fel
    if not kalibrering.rimlig():
        raise ValueError(f"{fil} ryms inte på skrivytan.")
    return kalibrering


def _paket(*poster: tuple[int, int, int]) -> bytes:
    return b"".join(HANDELSE.pack(0, 0, *post) for post in (*poster, (EV_SYN, 0, 0)))


# Både spetsen och suddet släpps. Kärnan släpper den knapp som redan är uppe, så lyftet passar efter penna och sudd.
LYFT = (_paket((EV_KEY, BTN_BERORING, 0), (EV_ABS, ABS_TRYCK, 0))
        + _paket((EV_KEY, BTN_PENNA, 0), (EV_KEY, BTN_SUDD, 0)))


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


def sudd_som_paket(punkter: list[tuple[int, int]], udda: bool = False) -> list[bytes]:
    """Pennans baksida längs punkterna, i pennans koordinater. Suddar det den passerar.

    Härmar den riktiga pennan (inspelad 8/11): spetsen anmäls, byts mot suddet i samma rapport, lutning och avstånd
    följer, och under kontakten är avståndet stort. Kärnan släpper ett ABS-värde som inte ändrats, och utan ny
    lutning suddade appen inte. Växla därför udda mellan två sudd i rad."""
    if not punkter:
        return []
    if any(not (0 <= x <= MAX_X and 0 <= y <= MAX_Y) for x, y in punkter):
        raise ValueError("Suddet går utanför skrivytan.")
    x, y = punkter[0]
    steg = int(udda)
    return [_paket((EV_KEY, BTN_PENNA, 1), (EV_ABS, ABS_AVSTAND, 0), (EV_ABS, ABS_X, x), (EV_ABS, ABS_Y, y)),
            _paket((EV_KEY, BTN_PENNA, 0), (EV_KEY, BTN_SUDD, 1)),
            _paket((EV_ABS, ABS_AVSTAND, SUDD_SVAVAR), (EV_ABS, ABS_LUTNING_X, SUDD_LUTNING[0] - steg),
                   (EV_ABS, ABS_LUTNING_Y, SUDD_LUTNING[1] + steg)),
            *(_paket((EV_ABS, ABS_X, x), (EV_ABS, ABS_Y, y)) for _ in range(SUDD_SVAVA)),
            _paket((EV_KEY, BTN_BERORING, 1), (EV_ABS, ABS_TRYCK, MAX_TRYCK), (EV_ABS, ABS_AVSTAND, SUDD_KONTAKT),
                   (EV_ABS, ABS_X, x), (EV_ABS, ABS_Y, y)),
            *(_paket((EV_ABS, ABS_X, a), (EV_ABS, ABS_Y, b)) for a, b in punkter[1:]),
            _paket((EV_KEY, BTN_BERORING, 0), (EV_ABS, ABS_TRYCK, 0)),
            _paket((EV_ABS, ABS_AVSTAND, SUDD_LYFT)),
            _paket((EV_KEY, BTN_SUDD, 0))]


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


class Lutningsvakt:
    """Injicerade drag saknar lutning, så lutning i strömmen betyder att en riktig penna är nära."""

    def __init__(self):
        self._rest = b""

    def mata(self, data: bytes) -> bool:
        data = self._rest + data
        hela = len(data) - len(data) % HANDELSE.size
        self._rest = data[hela:]
        return any(typ == EV_ABS and kod in (ABS_LUTNING_X, ABS_LUTNING_Y)
                   for _, _, typ, kod, _ in HANDELSE.iter_unpack(data[:hela]))


class Pennskrivare:
    """Spelar upp drag på plattan i pennans takt. dd delar strömmen i hela poster, som kärnan kräver."""

    def __init__(self, vard: str, nyckel: str, paus_s: float = PAUS_PAKET_S):
        self._paus_s = paus_s
        self._pagar = False
        self._process = subprocess.Popen(
            ssh_argv(vard, nyckel, f"dd ibs={LASBLOCK} obs={HANDELSE.size} of={ENHET_PENNA}"),
            stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _skriv(self, data: bytes) -> None:
        self._process.stdin.write(data)
        self._process.stdin.flush()

    def spela(self, paket: Iterable[bytes]) -> None:
        self._pagar = True
        for data in paket:
            self._skriv(data)
            time.sleep(self._paus_s)
        self._pagar = False

    def __enter__(self) -> "Pennskrivare":
        return self

    def __exit__(self, *_) -> None:
        """Ett avbrutet drag lyfts, så att plattan aldrig blir kvar med pennan nere."""
        try:
            if self._pagar:
                self._skriv(LYFT)
            self._process.stdin.close()
            self._process.wait(timeout=STANG_S)
        except (OSError, subprocess.TimeoutExpired) as fel:
            logg.warning("Pennskrivaren stängdes med fel: %s", fel)
            self._process.kill()
            self._process.wait()
            try:
                self._process.stdin.close()
            except OSError as stangfel:
                logg.debug("Röret var redan stängt: %s", stangfel)

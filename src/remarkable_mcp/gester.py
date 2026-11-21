"""Fingergester på plattans skärm: tre fingrar ångrar, två fingrar panorerar och zoomar färgduken.

Handen som håller pennan vilar på samma skärm. Därför räknas bara små kontakter som börjar medan pennan är uppe,
med samma gränser som Riddle mätte för handflator. Lägena är i beröringsskärmens egna enheter.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from math import hypot

from remarkable_mcp.penna import (
    ABS_MT_SLOT,
    ABS_MT_SPAR,
    ABS_MT_STORLEK,
    ABS_MT_VERKTYG,
    EV_ABS,
    EV_SYN,
    HANDELSE,
    MT_VERKTYG_HANDFLATA,
)

ABS_MT_X, ABS_MT_Y = 53, 54
ANGRA, PANORERA, ZOOMA = "angra", "panorera", "zooma"
HANDFLATA_STORLEK = 20  # Samma gräns som i riddle.py. Mätt 8/11: fingrar 8–12, handflator 25–63.
BERORING_MARGINAL_S = 1.5  # Som i riddle.py: handen lyfter strax efter pennan.
TRYCK_S = 0.4
TRYCK_RORELSE = 40.0
PAN_TROSKEL = 4.0
ZOOM_TROSKEL = 0.02
FINGRAR_ANGRA = 3
FINGRAR_VY = 2


@dataclass(frozen=True)
class Beroring:
    """En kontakt och var den är nu. Samma slot igen är en rörelse, slut=True är lyftet."""
    slot: int
    x: float
    y: float
    slut: bool
    storlek: int = 0
    handflata: bool = False


@dataclass(frozen=True)
class Gest:
    typ: str
    dx: float = 0.0
    dy: float = 0.0
    faktor: float = 1.0


class Fingertolk:
    """Gör beröringsskärmens poster till en Beroring per rörd kontakt och rapport.

    Kärnan skickar bara värden som ändrats, så läge och verktyg minns per slot även mellan kontakter."""

    def __init__(self):
        self._rest = b""
        self._slot = 0
        self._lage: dict[int, list] = {}
        self._aktiva: set[int] = set()
        self._rorda: set[int] = set()

    def _falt(self, slot: int) -> list:
        return self._lage.setdefault(slot, [0, 0, 0, False])

    def _som_beroring(self, slot: int, slut: bool) -> Beroring:
        x, y, storlek, handflata = self._falt(slot)
        return Beroring(slot, x, y, slut, storlek, handflata)

    def _spar(self, varde: int, ut: list[Beroring]) -> None:
        if self._slot in self._aktiva:
            self._aktiva.discard(self._slot)
            self._rorda.discard(self._slot)
            ut.append(self._som_beroring(self._slot, True))
        if varde >= 0:
            self._falt(self._slot)[2] = 0
            self._aktiva.add(self._slot)
            self._rorda.add(self._slot)

    def _varde(self, kod: int, varde: int) -> None:
        falt = self._falt(self._slot)
        if kod == ABS_MT_VERKTYG:
            falt[3] = varde == MT_VERKTYG_HANDFLATA
        else:
            falt[{ABS_MT_X: 0, ABS_MT_Y: 1, ABS_MT_STORLEK: 2}[kod]] = varde
        if self._slot in self._aktiva:
            self._rorda.add(self._slot)

    def mata(self, data: bytes) -> list[Beroring]:
        data = self._rest + data
        hela = len(data) - len(data) % HANDELSE.size
        self._rest = data[hela:]
        ut: list[Beroring] = []
        for _, _, typ, kod, varde in HANDELSE.iter_unpack(data[:hela]):
            if typ == EV_SYN and kod == 0:
                ut.extend(self._som_beroring(slot, False) for slot in sorted(self._rorda))
                self._rorda.clear()
            elif typ != EV_ABS:
                continue
            elif kod == ABS_MT_SLOT:
                self._slot = varde
            elif kod == ABS_MT_SPAR:
                self._spar(varde, ut)
            elif kod in (ABS_MT_X, ABS_MT_Y, ABS_MT_STORLEK, ABS_MT_VERKTYG):
                self._varde(kod, varde)
        return ut


class Gesttolk:
    """Gör beröringar till gester. En gest är tiden från första fingret ner till sista fingret upp.

    Pennan och beröringen läses i var sin tråd, därav låset."""

    def __init__(self):
        self._las = threading.Lock()
        self._aktiva: dict[int, tuple[float, float]] = {}
        self._start: dict[int, tuple[float, float]] = {}
        self._borjan = 0.0
        self._flest = 0
        self._forstord = False
        self._rord = False
        self._ref: tuple[float, float, float] | None = None
        self._vantar: set[int] = set()
        self._penna_nere = False
        self._lyft: float | None = None

    def penna(self, nere: bool, nu: float) -> None:
        """Pennan mot skärmen förstör den pågående gesten: handen som ritar är inte ett kommando."""
        with self._las:
            if nere:
                self._penna_nere = self._forstord = True
            elif self._penna_nere:
                self._penna_nere = False
                self._lyft = nu

    def _pennan_stor(self, nu: float) -> bool:
        return self._penna_nere or (self._lyft is not None and nu - self._lyft < BERORING_MARGINAL_S)

    def mata(self, beroring: Beroring, nu: float) -> list[Gest]:
        with self._las:
            if beroring.slut:
                return self._slapp(beroring.slot, nu)
            return self._flytta(beroring, nu)

    def _flytta(self, b: Beroring, nu: float) -> list[Gest]:
        ny = b.slot not in self._aktiva
        if ny and not self._aktiva:
            self._borjan, self._flest, self._rord = nu, 0, False
            self._start = {}
            self._forstord = self._pennan_stor(nu)
        if b.handflata or b.storlek >= HANDFLATA_STORLEK:
            self._forstord = True
        if ny:
            self._aktiva[b.slot] = self._start[b.slot] = (b.x, b.y)
            self._flest = max(self._flest, len(self._aktiva))
            self._vantar.clear()
            self._ref = self._matt() if len(self._aktiva) == FINGRAR_VY else None
            return []
        x0, y0 = self._start[b.slot]
        if hypot(b.x - x0, b.y - y0) > TRYCK_RORELSE:
            self._rord = True
        if len(self._aktiva) == FINGRAR_VY == self._flest and not self._forstord:
            return self._tva(b)
        self._aktiva[b.slot] = (b.x, b.y)
        return []

    def _tva(self, b: Beroring) -> list[Gest]:
        """Fingrarna rapporteras ett i taget. Vyn räknas först när båda har flyttat, annars ser en glidning
        längs linjen mellan fingrarna ut som ett nyp i varje steg."""
        ut = self._jamfor() if b.slot in self._vantar else []
        self._aktiva[b.slot] = (b.x, b.y)
        self._vantar.add(b.slot)
        if len(self._vantar) == FINGRAR_VY:
            ut += self._jamfor()
        return ut

    def _matt(self) -> tuple[float, float, float]:
        """Mittpunkten och avståndet mellan de två fingrarna."""
        (ax, ay), (bx, by) = self._aktiva.values()
        return (ax + bx) / 2, (ay + by) / 2, hypot(bx - ax, by - ay)

    def _jamfor(self) -> list[Gest]:
        self._vantar.clear()
        x, y, avstand = self._matt()
        if self._ref is None:
            self._ref = (x, y, avstand)
            return []
        ref_x, ref_y, ref_avstand = self._ref
        ut: list[Gest] = []
        if hypot(x - ref_x, y - ref_y) >= PAN_TROSKEL:
            ut.append(Gest(PANORERA, dx=x - ref_x, dy=y - ref_y))
            ref_x, ref_y = x, y
        if ref_avstand > 0 and avstand > 0 and abs(avstand / ref_avstand - 1) >= ZOOM_TROSKEL:
            ut.append(Gest(ZOOMA, faktor=avstand / ref_avstand))
            ref_avstand = avstand
        self._ref = (ref_x, ref_y, ref_avstand)
        return ut

    def _slapp(self, slot: int, nu: float) -> list[Gest]:
        if self._aktiva.pop(slot, None) is None:
            return []
        self._vantar.clear()
        self._ref = None
        if self._aktiva:
            return []
        kort = nu - self._borjan <= TRYCK_S
        if self._flest == FINGRAR_ANGRA and kort and not self._forstord and not self._rord:
            return [Gest(ANGRA)]
        return []

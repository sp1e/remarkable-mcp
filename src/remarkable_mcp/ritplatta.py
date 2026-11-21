"""Platten som ritplatta i Windows, med tryck och lutning.

Pennans händelser läses över SSH och blir en syntetisk Windows-penna. Plattans egen app ritar också,
så rita i en tom anteckningsbok. Med --ensam tar AB13-demonen pennan, och då ritar bara datorn.
"""
from __future__ import annotations

import argparse
import ctypes
import os
import sys
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass

from remarkable_mcp.demon import demonstrom, pennblock
from remarkable_mcp.penna import Kalibrering, Pennlage, Penntolk, las_kalibrering, strom
from remarkable_mcp.rendering import BREDD, HOJD

PT_PEN = 3
POINTER_FEEDBACK_DEFAULT = 1
MAX_PENNOR = 1
POINTER_FLAG_INRANGE = 0x2
POINTER_FLAG_INCONTACT = 0x4
POINTER_FLAG_FIRSTBUTTON = 0x10
POINTER_FLAG_DOWN = 0x10000
POINTER_FLAG_UPDATE = 0x20000
POINTER_FLAG_UP = 0x40000
PEN_FLAG_ERASER = 0x4
PEN_MASK_ALLT = 0x1 | 0x4 | 0x8
SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN = 76, 77
SM_CXSCREEN, SM_CYSCREEN = 0, 1
WINDOWS_TRYCK = 1024
TILT_PER_GRAD = 100
MAX_TILT = 90
PENNDATA = POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_FIRSTBUTTON


class POINTER_INFO(ctypes.Structure):
    _fields_ = [("pointerType", wintypes.DWORD), ("pointerId", ctypes.c_uint32), ("frameId", ctypes.c_uint32),
                ("pointerFlags", ctypes.c_uint32), ("sourceDevice", wintypes.HANDLE), ("hwndTarget", wintypes.HWND),
                ("ptPixelLocation", wintypes.POINT), ("ptHimetricLocation", wintypes.POINT),
                ("ptPixelLocationRaw", wintypes.POINT), ("ptHimetricLocationRaw", wintypes.POINT),
                ("dwTime", wintypes.DWORD), ("historyCount", ctypes.c_uint32), ("InputData", ctypes.c_int32),
                ("dwKeyStates", wintypes.DWORD), ("PerformanceCount", ctypes.c_uint64),
                ("ButtonChangeType", ctypes.c_int)]


class POINTER_PEN_INFO(ctypes.Structure):
    _fields_ = [("pointerInfo", POINTER_INFO), ("penFlags", ctypes.c_uint32), ("penMask", ctypes.c_uint32),
                ("pressure", ctypes.c_uint32), ("rotation", ctypes.c_uint32), ("tiltX", ctypes.c_int32),
                ("tiltY", ctypes.c_int32)]


class POINTER_TOUCH_INFO(ctypes.Structure):
    _fields_ = [("pointerInfo", POINTER_INFO), ("touchFlags", ctypes.c_uint32), ("touchMask", ctypes.c_uint32),
                ("rcContact", wintypes.RECT), ("rcContactRaw", wintypes.RECT), ("orientation", ctypes.c_uint32),
                ("pressure", ctypes.c_uint32)]


class _Pekardata(ctypes.Union):
    _fields_ = [("touchInfo", POINTER_TOUCH_INFO), ("penInfo", POINTER_PEN_INFO)]


class POINTER_TYPE_INFO(ctypes.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("type", wintypes.DWORD), ("data", _Pekardata)]


@dataclass(frozen=True)
class Skarm:
    x: int
    y: int
    bredd: int
    hojd: int


def flaggor(fore: Pennlage, nu: Pennlage) -> int | None:
    """Windows flaggor för steget, eller None när pennan varken var eller är nära skärmen."""
    if nu.nere:
        return PENNDATA | (POINTER_FLAG_UPDATE if fore.nere else POINTER_FLAG_DOWN)
    if fore.nere:
        return POINTER_FLAG_INRANGE | POINTER_FLAG_UP
    if nu.narvaro:
        return POINTER_FLAG_INRANGE | POINTER_FLAG_UPDATE
    return POINTER_FLAG_UPDATE if fore.narvaro else None


def till_skarm(lage: Pennlage, kalibrering: Kalibrering, skarm: Skarm, liggande: bool = False) -> tuple[int, int]:
    """Skärmpunkten för pennan. Sidan behåller sina proportioner och centreras."""
    x, y = kalibrering.fran_enhet(lage.x, lage.y)
    u, v = (x + BREDD / 2) / BREDD, y / HOJD
    bredd, hojd = (HOJD, BREDD) if liggande else (BREDD, HOJD)
    if liggande:
        u, v = v, 1 - u
    skala = min(skarm.bredd / bredd, skarm.hojd / hojd)
    vidd, hojdvidd = bredd * skala, hojd * skala
    px = skarm.x + (skarm.bredd - vidd) / 2 + min(max(u, 0.0), 1.0) * vidd
    py = skarm.y + (skarm.hojd - hojdvidd) / 2 + min(max(v, 0.0), 1.0) * hojdvidd
    return min(round(px), skarm.x + skarm.bredd - 1), min(round(py), skarm.y + skarm.hojd - 1)


def pen_info(lage: Pennlage, flagga: int, px: int, py: int) -> POINTER_PEN_INFO:
    info = POINTER_PEN_INFO()
    info.pointerInfo.pointerType = PT_PEN
    info.pointerInfo.pointerFlags = flagga
    info.pointerInfo.ptPixelLocation = wintypes.POINT(px, py)
    info.penFlags = PEN_FLAG_ERASER if lage.sudd else 0
    info.penMask = PEN_MASK_ALLT
    info.pressure = round(max(0, min(lage.tryck, 4096)) / 4096 * WINDOWS_TRYCK)
    info.tiltX = max(-MAX_TILT, min(MAX_TILT, round(lage.lutning_x / TILT_PER_GRAD)))
    info.tiltY = max(-MAX_TILT, min(MAX_TILT, round(lage.lutning_y / TILT_PER_GRAD)))
    return info


class WindowsPenna:
    def __init__(self, skarm: Skarm, kalibrering: Kalibrering, liggande: bool = False,
                 injicera: Callable[[POINTER_TYPE_INFO], None] | None = None):
        self._skarm = skarm
        self._kalibrering = kalibrering
        self._liggande = liggande
        self._injicera = injicera or self._windows_injicerare()
        self._fore = Pennlage()

    @staticmethod
    def skapa_enhet() -> int | None:
        anv = ctypes.WinDLL("user32", use_last_error=True)
        anv.CreateSyntheticPointerDevice.restype = wintypes.HANDLE
        anv.CreateSyntheticPointerDevice.argtypes = [wintypes.DWORD, ctypes.c_uint32, wintypes.DWORD]
        return anv.CreateSyntheticPointerDevice(PT_PEN, MAX_PENNOR, POINTER_FEEDBACK_DEFAULT)

    def _windows_injicerare(self) -> Callable[[POINTER_TYPE_INFO], None]:
        enhet = self.skapa_enhet()
        if not enhet:
            raise OSError("Windows skapade ingen syntetisk penna.")
        anv = ctypes.WinDLL("user32", use_last_error=True)
        anv.InjectSyntheticPointerInput.restype = wintypes.BOOL
        anv.InjectSyntheticPointerInput.argtypes = [wintypes.HANDLE, ctypes.POINTER(POINTER_TYPE_INFO), ctypes.c_uint32]

        def injicera(post: POINTER_TYPE_INFO) -> None:
            if not anv.InjectSyntheticPointerInput(enhet, ctypes.byref(post), 1):
                raise ctypes.WinError(ctypes.get_last_error())
        return injicera

    def flytta(self, lage: Pennlage) -> None:
        flagga = flaggor(self._fore, lage)
        if flagga is not None:
            px, py = till_skarm(lage, self._kalibrering, self._skarm, self._liggande)
            post = POINTER_TYPE_INFO(type=PT_PEN)
            post.penInfo = pen_info(lage, flagga, px, py)
            self._injicera(post)
        self._fore = lage

    def slapp(self) -> None:
        """Lyfter pennan när strömmen bryts, så att Windows inte blir kvar i ett pågående drag."""
        if self._fore.nere:
            self.flytta(Pennlage(x=self._fore.x, y=self._fore.y, narvaro=True))
        if self._fore.narvaro:
            self.flytta(Pennlage(x=self._fore.x, y=self._fore.y))


def _huvudskarm() -> Skarm:
    """Windows mäter injicerade punkter från den virtuella skärmens hörn."""
    anv = ctypes.windll.user32
    return Skarm(-anv.GetSystemMetrics(SM_XVIRTUALSCREEN), -anv.GetSystemMetrics(SM_YVIRTUALSCREEN),
                 anv.GetSystemMetrics(SM_CXSCREEN), anv.GetSystemMetrics(SM_CYSCREEN))


def main() -> int:
    from remarkable_mcp.server import datamapp, ssh_nyckel, vard

    val = argparse.ArgumentParser(description="Plattan som ritplatta i Windows. Rita i en tom anteckningsbok.")
    val.add_argument("--liggande", action="store_true", help="plattan ligger med långsidan mot skärmen")
    val.add_argument("--ensam", action="store_true",
                     help="demonen tar pennan ensam, så att plattans app inte ritar; kräver remarkable-demon installera")
    argument = val.parse_args()
    try:
        kalibrering = las_kalibrering(datamapp(os.environ) / "penna.json") or Kalibrering()
    except ValueError as fel:
        print(f"Kalibreringen går inte att läsa: {fel}", file=sys.stderr)
        return 1
    ctypes.windll.user32.SetProcessDPIAware()
    penna = WindowsPenna(_huvudskarm(), kalibrering, argument.liggande)
    tolk = Penntolk()
    adress, nyckel = vard(os.environ), ssh_nyckel(os.environ)
    kalla = pennblock(demonstrom(adress, nyckel, grab=True)) if argument.ensam else strom(adress, nyckel)
    print("Ritplattan är igång. Plattan ritar inte själv; pennan är låst till datorn. Avsluta med Ctrl+C."
          if argument.ensam else
          "Ritplattan är igång. Rita i en tom anteckningsbok på plattan. Avsluta med Ctrl+C.", flush=True)
    try:
        for block in kalla:
            for lage in tolk.mata(block):
                penna.flytta(lage)
    except KeyboardInterrupt:
        return 0
    finally:
        penna.slapp()
    print("Anslutningen till plattan bröts.", file=sys.stderr)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

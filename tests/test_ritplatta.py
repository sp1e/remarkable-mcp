"""Ritplattan. Fångar en penna som fastnar nere, fel strukturstorlek mot Windows och fel skärmläge."""
import ctypes
import sys

import pytest

from remarkable_mcp.penna import MAX_X, MAX_Y, Kalibrering, Pennlage
from remarkable_mcp.ritplatta import (
    PEN_FLAG_ERASER,
    POINTER_FLAG_DOWN,
    POINTER_FLAG_FIRSTBUTTON,
    POINTER_FLAG_INCONTACT,
    POINTER_FLAG_INRANGE,
    POINTER_FLAG_UP,
    POINTER_FLAG_UPDATE,
    POINTER_INFO,
    POINTER_PEN_INFO,
    POINTER_TOUCH_INFO,
    POINTER_TYPE_INFO,
    PT_PEN,
    Skarm,
    WindowsPenna,
    flaggor,
    pen_info,
    till_skarm,
)

LUFT = Pennlage(x=100, y=200, narvaro=True)
NERE = Pennlage(x=100, y=200, narvaro=True, nere=True, tryck=2048)
BORTA = Pennlage()
SKARM = Skarm(0, 0, 1920, 1080)


def test_strukturerna_har_windows_storlek():
    assert ctypes.sizeof(POINTER_INFO) == 96
    assert ctypes.sizeof(POINTER_PEN_INFO) == 120
    assert ctypes.sizeof(POINTER_TOUCH_INFO) == 144
    assert ctypes.sizeof(POINTER_TYPE_INFO) == 152


@pytest.mark.parametrize("fore, nu, vantad", [
    (BORTA, LUFT, POINTER_FLAG_INRANGE | POINTER_FLAG_UPDATE),
    (LUFT, NERE, POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_FIRSTBUTTON | POINTER_FLAG_DOWN),
    (NERE, NERE, POINTER_FLAG_INRANGE | POINTER_FLAG_INCONTACT | POINTER_FLAG_FIRSTBUTTON | POINTER_FLAG_UPDATE),
    (NERE, LUFT, POINTER_FLAG_INRANGE | POINTER_FLAG_UP),
    (LUFT, BORTA, POINTER_FLAG_UPDATE),
])
def test_flaggor_foljer_pennans_lage(fore, nu, vantad):
    assert flaggor(fore, nu) == vantad


def test_ingen_handelse_nar_pennan_ar_borta():
    assert flaggor(BORTA, BORTA) is None


def test_stampel_mitt_pa_sidan_hamnar_mitt_pa_skarmen():
    assert till_skarm(Pennlage(x=MAX_X // 2, y=MAX_Y // 2), Kalibrering(), SKARM) == (960, 540)


def test_sidan_behaller_sina_proportioner():
    x0, y0 = till_skarm(Pennlage(x=0, y=0), Kalibrering(), SKARM)
    x1, y1 = till_skarm(Pennlage(x=MAX_X, y=MAX_Y), Kalibrering(), SKARM)
    assert (y0, y1) == (0, 1079)
    assert abs((x1 - x0) / (y1 - y0) - 1404 / 1872) < 0.01


def test_liggande_platta_fyller_skarmens_bredd():
    x0, _ = till_skarm(Pennlage(x=0, y=MAX_Y), Kalibrering(), SKARM, liggande=True)
    x1, _ = till_skarm(Pennlage(x=0, y=0), Kalibrering(), SKARM, liggande=True)
    assert abs(x1 - x0) == 1440


def test_skarm_med_forskjutning_paverkar_lage():
    assert till_skarm(Pennlage(x=MAX_X // 2, y=MAX_Y // 2), Kalibrering(), Skarm(1920, 100, 1920, 1080)) == (2880, 640)


def test_lage_utanfor_ytan_klipps_till_skarmen():
    x, y = till_skarm(Pennlage(x=MAX_X + 500, y=MAX_Y + 500), Kalibrering(), SKARM)
    assert x < 1920 and y < 1080


def test_kalibrering_gar_att_vanda():
    k = Kalibrering(0.0, 7.0, 100.0, -6.5, 0.0, 9000.0)
    ex, ey = k.till_enhet(120, 900)
    x, y = k.fran_enhet(ex, ey)
    assert abs(x - 120) < 0.5 and abs(y - 900) < 0.5


def test_tryck_och_lutning_skalas_till_windows():
    info = pen_info(Pennlage(tryck=4096, lutning_x=9000, lutning_y=-4500, narvaro=True), 1, 10, 20)
    assert info.pressure == 1024 and info.tiltX == 90 and info.tiltY == -45
    assert info.pointerInfo.pointerType == PT_PEN
    assert (info.pointerInfo.ptPixelLocation.x, info.pointerInfo.ptPixelLocation.y) == (10, 20)


def test_sudden_sags_till_windows():
    assert pen_info(Pennlage(sudd=True), 1, 0, 0).penFlags & PEN_FLAG_ERASER


def test_negativt_tryck_blir_noll():
    assert pen_info(Pennlage(tryck=-5), 1, 0, 0).pressure == 0


def test_orimlig_lutning_klipps():
    assert pen_info(Pennlage(lutning_x=20000), 1, 0, 0).tiltX == 90


def test_slapp_lyfter_pennan_nar_strommen_bryts():
    skickade = []
    penna = WindowsPenna(SKARM, Kalibrering(), injicera=lambda post: skickade.append(post.penInfo.pointerInfo.pointerFlags))
    penna.flytta(LUFT)
    penna.flytta(NERE)
    penna.slapp()
    assert skickade[-2] == POINTER_FLAG_INRANGE | POINTER_FLAG_UP
    assert skickade[-1] == POINTER_FLAG_UPDATE


def test_slapp_utan_penna_skickar_inget():
    skickade = []
    WindowsPenna(SKARM, Kalibrering(), injicera=skickade.append).slapp()
    assert skickade == []


@pytest.mark.skipif(sys.platform != "win32", reason="kräver Windows")
def test_windows_har_syntetisk_penna():
    assert WindowsPenna.skapa_enhet() is not None

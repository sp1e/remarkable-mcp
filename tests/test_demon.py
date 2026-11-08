"""AB13-demonen, datorns sida. Fångar delade ramar, en bok som inte stämmer och en penna som inte får sin takt."""
import json
import queue
import struct

import pytest

from rm_fabrik import Lager, linje, rm_fil
from remarkable_mcp.demon import (
    BIN,
    Ramtolk,
    TYP_BEROERING,
    TYP_BOK,
    TYP_KNAPP,
    TYP_PENNA,
    bygg_argv,
    matning,
    miljo_for_bygge,
    start_pennlogg,
    stoppa,
)
from remarkable_mcp.animering import animerad_svg, tider_for_strecken
from test_tjanst import FRI, JOBB, FalskPlatta
from remarkable_mcp.lager import Textlager
from remarkable_mcp.penna import Kalibrering, Pennlage, spara_kalibrering
from remarkable_mcp.platta import OgiltigtId, Platta
from remarkable_mcp.rendering import las_streck
from remarkable_mcp.riddle import Riddle, Vakt, _hantera
from remarkable_mcp.penna import Penntolk
from remarkable_mcp.tjanst import Anteckningar, Nekad

BOK = "ec21bf8d-eeac-445d-ad6f-0ba9168d3359"
ANNAN = "a9d7877a-6e8b-4746-bbd7-1cd36d90b07b"


def ram(typ: int, data: bytes = b"") -> bytes:
    return struct.pack("<BH", typ, len(data)) + data


def test_ramar_kan_delas_mellan_lasningar():
    tolk = Ramtolk()
    data = ram(TYP_PENNA, b"abc") + ram(TYP_BOK, BOK.encode())
    assert tolk.mata(data[:2]) == []
    assert tolk.mata(data[2:7]) == [(TYP_PENNA, b"abc")]
    assert tolk.mata(data[7:]) == [(TYP_BOK, BOK.encode())]


def test_okand_ramtyp_hoppas_over():
    assert Ramtolk().mata(ram(99, b"x") + ram(TYP_BOK)) == [(99, b"x"), (TYP_BOK, b"")]


def _matning(*ramar):
    koa: queue.Queue = queue.Queue()
    penna, beroring = [], []
    matning(iter([b"".join(ramar)]), BOK, koa, penna.append, beroring.append)
    return [koa.get_nowait() for _ in range(koa.qsize())], penna, beroring


def test_ratt_bok_oppen_ger_oppen():
    assert _matning(ram(TYP_BOK, BOK.encode()))[0] == [("bok", b"1"), ("slut", b"")]


@pytest.mark.parametrize("oppet", [ANNAN.encode(), b""])
def test_annan_eller_ingen_bok_ar_fel_bok(oppet):
    assert _matning(ram(TYP_BOK, oppet))[0] == [("bok", b""), ("slut", b"")]


def test_penna_och_beroring_nar_vakterna():
    handelser, penna, beroring = _matning(ram(TYP_PENNA, b"p"), ram(TYP_BEROERING, b"b"))
    assert handelser == [("penna", b"p"), ("beroring", b"b"), ("slut", b"")]
    assert penna == [b"p"] and beroring == [b"b"]


def test_knappen_nar_vakten():
    assert _matning(ram(TYP_KNAPP, b""))[0] == [("knapp", b""), ("slut", b"")]


def test_knappen_skickar_frågan_utan_paus():
    vakt = Vakt()
    vakt.bok(True)
    vakt.penna(_lage(4000, 3000), 1.0)
    vakt.penna(_lage(4000, 3000, nere=False), 1.1)
    assert vakt.redo(1.2) is None
    _hantera(("knapp", b""), Penntolk(), vakt, 1.2)
    assert vakt.redo(1.3) == [[(4000, 3000)]]


def test_knappen_utan_bläck_skickar_inget():
    vakt = Vakt()
    vakt.bok(True)
    vakt.knapp()
    assert vakt.redo(10.0) is None


def test_bruten_strom_ger_slut():
    def trasig():
        yield ram(TYP_BOK, BOK.encode())
        raise OSError("bruten")
    koa: queue.Queue = queue.Queue()
    matning(trasig(), BOK, koa, lambda _: None, lambda _: None)
    assert [koa.get_nowait() for _ in range(koa.qsize())] == [("bok", b"1"), ("slut", b"")]


def test_bygget_ar_statiskt_for_arm64():
    miljo = miljo_for_bygge({"PATH": "x"})
    assert miljo["GOOS"] == "linux" and miljo["GOARCH"] == "arm64" and miljo["CGO_ENABLED"] == "0"


def test_bygget_tar_bort_sokvagar():
    assert "-trimpath" in bygg_argv("go", "ut")


def test_binaren_ligger_i_home():
    assert BIN.startswith("/home/root/ab13/")


class Kommandoplatta:
    def __init__(self, svar=b""):
        self.svar = svar
        self.kommandon: list[str] = []

    def kor(self, kommando):
        self.kommandon.append(kommando)
        return self.svar


def test_pennloggen_startas_med_tak_och_utan_bestaende_andring():
    platta = Kommandoplatta()
    start_pennlogg(platta.kor, [BOK])
    kommando = platta.kommandon[0]
    assert "systemd-run" in kommando and "--collect" in kommando and "--tak-s" in kommando
    assert "enable" not in kommando and BOK in kommando


def test_pennloggen_nekar_ogiltiga_id():
    with pytest.raises(ValueError):
        start_pennlogg(Kommandoplatta().kor, ["x; reboot"])


def test_stoppa_anvander_killall_som_finns_pa_plattan():
    platta = Kommandoplatta()
    stoppa(platta.kor)
    assert "pkill" not in platta.kommandon[0] and "killall ab13" in platta.kommandon[0]


def test_stoppa_sager_till_nar_demonen_lever_kvar():
    with pytest.raises(RuntimeError, match="79759"):
        stoppa(Kommandoplatta(b"79759\n").kor)


def test_pennloggen_kraver_nagot_att_logga():
    with pytest.raises(ValueError):
        start_pennlogg(Kommandoplatta().kor, [])


def test_pennloggen_laser_rader_och_hoppar_over_trasiga():
    platta = Kommandoplatta(json.dumps({"t0": 1, "t1": 2, "x": 3, "y": 4, "n": 5}).encode() + b"\ntrasig\n")
    assert Platta(platta.kor).pennlogg(BOK) == [{"t0": 1, "t1": 2, "x": 3, "y": 4, "n": 5}]
    assert BOK in platta.kommandon[0]


def test_pennloggen_nekar_ogiltigt_id_vid_lasning():
    with pytest.raises(OgiltigtId):
        Platta(Kommandoplatta().kor).pennlogg("x; reboot")


def _streck(*linjer):
    return las_streck(rm_fil(Lager(list(linjer))))[1]


def test_tider_matchas_pa_forsta_punkten():
    kalibrering = Kalibrering()
    streck = _streck(linje(0, 100, 50, 100), linje(0, 300, 50, 300))
    logg = []
    for t0, s in ((1000, streck[0]), (5000, streck[1])):
        x, y = kalibrering.till_enhet(s.punkter[0].x + s.dx, s.punkter[0].y + s.dy)
        logg.append({"t0": t0, "t1": t0 + 400, "x": x, "y": y, "n": 5})
    assert tider_for_strecken(streck, logg, kalibrering) == [(1000, 1400), (5000, 5400)]


def test_for_fa_tider_ger_ingen_takt():
    kalibrering = Kalibrering()
    streck = _streck(linje(0, 100, 50, 100), linje(0, 300, 50, 300))
    assert tider_for_strecken(streck, [], kalibrering) is None


def test_animeringen_foljer_riktig_takt():
    streck = _streck(linje(0, 100, 50, 100), linje(0, 300, 50, 300))
    svg = animerad_svg(streck, 10.0, [(1000, 2000), (9000, 10000)])
    forsta, andra = svg.split("animation-delay:")[1:3]
    assert float(forsta.split("s")[0]) == pytest.approx(0.0)
    assert float(andra.split("s")[0]) == pytest.approx(8.0)


class Oppen:
    def oppet_dokument(self):
        return "bok"


def _lage(x, y, nere=True, sudd=False):
    return Pennlage(x=x, y=y, nere=nere, narvaro=not sudd, sudd=sudd)


def test_sudd_i_hornet_skickar_sidan_direkt():
    vakt = Vakt(horn=lambda x, y: x > 9000 and y > 12000)
    vakt.bok(True)
    vakt.penna(_lage(4000, 3000), 1.0)
    vakt.penna(_lage(4000, 3000, nere=False), 1.1)
    vakt.penna(_lage(9500, 12900, sudd=True), 1.2)
    assert vakt.redo(1.3) is None
    vakt.penna(_lage(9500, 12900, nere=False, sudd=True), 1.3)
    assert vakt.redo(1.4) == [[(4000, 3000)]]


def test_sudd_utanfor_hornet_rensar_som_forut():
    vakt = Vakt(horn=lambda x, y: x > 9000 and y > 12000)
    vakt.bok(True)
    vakt.penna(_lage(4000, 3000), 1.0)
    vakt.penna(_lage(4000, 3000, nere=False), 1.1)
    vakt.penna(_lage(4000, 3000, sudd=True), 1.2)
    vakt.penna(_lage(4000, 3000, nere=False, sudd=True), 1.3)
    assert vakt.redo(20.0) is None


def test_hornet_ligger_nere_till_hoger_pa_sidan():
    kalibrering = Kalibrering()
    riddle = Riddle(Oppen(), "bok", kalibrering, lambda p, h: "", None, lambda d: None)
    assert riddle.i_hornet(*kalibrering.till_enhet(1404 / 2 - 50, 1872 - 50))
    assert not riddle.i_hornet(*kalibrering.till_enhet(0, 900))


def test_animeringen_anvander_pennloggen_nar_den_tacker_sidan(tmp_path):
    platta = FalskPlatta()
    tjanst = Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)
    kalibrering = Kalibrering()
    spara_kalibrering(tmp_path / "penna.json", kalibrering)
    s = tjanst.streck(FRI, 1)[0]
    x, y = kalibrering.till_enhet(s.punkter[0].x + s.dx, s.punkter[0].y + s.dy)
    platta.pennloggar[FRI] = [{"t0": 1000, "t1": 4000, "x": x, "y": y, "n": 9}]
    svg = tjanst.animera(FRI, 1, 6.0).read_text(encoding="utf-8")
    assert "animation-duration:6.000s" in svg


def test_utan_kalibrering_lases_ingen_pennlogg(tmp_path):
    platta = FalskPlatta()
    tjanst = Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)
    platta.pennloggar[FRI] = [{"t0": 1000, "t1": 4000, "x": 0, "y": 0, "n": 9}]
    assert "animation-duration:" in tjanst.animera(FRI, 1, 6.0).read_text(encoding="utf-8")


def test_sparrad_bok_ger_ingen_pennlogg(tmp_path):
    platta = FalskPlatta()
    platta.pennlogg = lambda _: pytest.fail("pennloggen lästes")
    tjanst = Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)
    spara_kalibrering(tmp_path / "penna.json", Kalibrering())
    with pytest.raises(Nekad, match="spärrat"):
        tjanst.animera(JOBB, 1, 6.0)

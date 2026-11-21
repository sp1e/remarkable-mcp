"""Färgduken. Fångar drag som tappar tryck eller färg, ångra som tar fel drag och en server som andra sidor kan styra."""
import io
import itertools
import json
import socket
import queue
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from threading import Thread

import pytest
from PIL import Image

from remarkable_mcp.duk import (
    ADRESS,
    CLAUDE_FARG,
    TOKENHUVUD,
    Duk,
    bygg_server,
    lagg_till_skiss,
    kor,
    mata_beroring,
    mata_demon,
    mata_penna,
    som_png,
    som_svg,
)
from remarkable_mcp.demon import HUVUD, TYP_BEROERING, TYP_BOK, TYP_PENNA
from remarkable_mcp.gester import ABS_MT_X, ABS_MT_Y, ANGRA, PANORERA, ZOOMA, Gest, Gesttolk
from remarkable_mcp.penna import (
    ABS_MT_SLOT,
    ABS_MT_SPAR,
    ABS_MT_STORLEK,
    ABS_TRYCK,
    ABS_X,
    ABS_Y,
    BTN_BERORING,
    BTN_PENNA,
    EV_ABS,
    EV_KEY,
    EV_SYN,
    HANDELSE,
    MAX_TRYCK,
    Kalibrering,
    Pennlage,
)
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.skiss import skissens_drag

TOKEN = "provtoken"
ROD = "#d62828"


def penna(x, y, tryck=2048, nere=True, sudd=False):
    ex, ey = Kalibrering().till_enhet(x, y)
    return Pennlage(x=ex, y=ey, tryck=tryck if nere else 0, narvaro=True, nere=nere, sudd=sudd)


def rita(duk, punkter, tryck=2048, sudd=False):
    for x, y in punkter:
        duk.mata(penna(x, y, tryck, sudd=sudd))
    duk.mata(penna(*punkter[-1], nere=False, sudd=sudd))


def tom(ko):
    ut = []
    while True:
        try:
            ut.append(ko.get_nowait())
        except queue.Empty:
            return ut


# Modellen


def test_drag_byggs_av_nedslag_rorelse_och_lyft():
    duk = Duk()
    duk.mata(penna(0, 100, nere=False))
    assert duk.lage()["drag"] == []
    rita(duk, [(0, 100), (50, 150), (100, 200)])
    (drag,) = duk.lage()["drag"]
    assert [(round(x), round(y)) for x, y, _ in drag["punkter"]] == [(0, 100), (50, 150), (100, 200)]
    assert drag["lager"] == "du" and drag["farg"] == duk.farg and drag["bredd"] == duk.bredd


def test_trycket_foljer_med_varje_punkt():
    duk = Duk()
    for x, tryck in ((0, 1024), (10, 2048), (20, MAX_TRYCK)):
        duk.mata(penna(x, 100, tryck))
    duk.mata(penna(20, 100, nere=False))
    assert [t for _, _, t in duk.lage()["drag"][0]["punkter"]] == pytest.approx([0.25, 0.5, 1.0])


def test_kalibreringen_anvands():
    kal = Kalibrering(xx=2.0, x0=100.0, yy=4.0, y0=40.0)
    duk = Duk(kalibrering=kal)
    duk.mata(Pennlage(x=300, y=440, tryck=1000, nere=True))
    duk.mata(Pennlage(x=300, y=440))
    assert duk.lage()["drag"][0]["punkter"][0][:2] == pytest.approx([100.0, 100.0])


def test_tva_drag_far_var_sin_farg_och_bredd():
    duk = Duk()
    rita(duk, [(0, 100), (10, 100)])
    duk.valj_farg(ROD.upper())
    duk.valj_bredd(20)
    rita(duk, [(0, 200), (10, 200)])
    forsta, andra = duk.lage()["drag"]
    assert forsta["farg"] != ROD and (andra["farg"], andra["bredd"]) == (ROD, 20)


@pytest.mark.parametrize("farg", ["röd", "#12345", "#12345g", "red; x", "", None, 7])
def test_ogiltig_farg_avvisas(farg):
    with pytest.raises(ValueError):
        Duk().valj_farg(farg)


@pytest.mark.parametrize("bredd", ["tjock", None, float("nan"), float("inf")])
def test_ogiltig_bredd_avvisas(bredd):
    with pytest.raises(ValueError):
        Duk().valj_bredd(bredd)


def test_bredden_halls_inom_granserna():
    duk = Duk()
    duk.valj_bredd(0)
    assert duk.bredd >= 1
    duk.valj_bredd(10_000)
    assert duk.bredd <= 80


def test_angra_och_gor_om():
    duk = Duk()
    rita(duk, [(0, 100), (10, 100)])
    rita(duk, [(0, 200), (10, 200)])
    andra = duk.lage()["drag"][1]["id"]
    duk.angra()
    assert [round(d["punkter"][0][1]) for d in duk.lage()["drag"]] == [100]
    duk.gor_om()
    assert [d["id"] for d in duk.lage()["drag"]][1] == andra
    duk.angra()
    duk.angra()
    duk.angra()
    assert duk.lage()["drag"] == []


def test_nytt_drag_tommer_gor_om():
    duk = Duk()
    rita(duk, [(0, 100), (10, 100)])
    duk.angra()
    rita(duk, [(0, 300), (10, 300)])
    duk.gor_om()
    assert len(duk.lage()["drag"]) == 1


def test_sudd_tar_bort_korsat_drag_men_inte_det_bredvid():
    duk = Duk()
    rita(duk, [(-100, 500), (100, 500)])
    rita(duk, [(-100, 900), (100, 900)])
    rita(duk, [(0, 400), (0, 600)], sudd=True)
    assert [round(d["punkter"][0][1]) for d in duk.lage()["drag"]] == [900]


def test_suddet_gar_att_angra():
    duk = Duk()
    rita(duk, [(-100, 500), (100, 500)])
    rita(duk, [(0, 400), (0, 600)], sudd=True)
    duk.angra()
    assert len(duk.lage()["drag"]) == 1
    duk.gor_om()
    assert duk.lage()["drag"] == []


def test_rensa_tar_bara_egna_lagret_och_gar_att_angra():
    duk = Duk()
    rita(duk, [(0, 100), (10, 100)])
    lagg_till_skiss(duk, [[(0.0, 300.0), (50.0, 300.0)]])
    duk.rensa()
    assert [d["lager"] for d in duk.lage()["drag"]] == ["claude"]
    duk.angra()
    assert sorted(d["lager"] for d in duk.lage()["drag"]) == ["claude", "du"]


def test_skissen_hamnar_i_claudes_lager_i_egen_farg():
    duk = Duk()
    rita(duk, [(0, 100), (10, 100)])
    antal = lagg_till_skiss(duk, skissens_drag(["linje 100 100 900 900", "pil 200 200 400 400"]))
    claude = [d for d in duk.lage()["drag"] if d["lager"] == "claude"]
    assert antal == len(claude) == 3
    assert {d["farg"] for d in claude} == {CLAUDE_FARG} and CLAUDE_FARG != duk.farg
    duk.angra()
    assert len([d for d in duk.lage()["drag"] if d["lager"] == "claude"]) == 3
    duk.rensa("claude")
    assert duk.lage()["drag"] == []


def test_claudes_lager_gar_att_dolja():
    duk = Duk()
    lagg_till_skiss(duk, [[(0.0, 300.0), (50.0, 300.0)]])
    duk.visa_lager("claude", False)
    assert duk.lage()["lager"] == {"du": True, "claude": False}
    assert CLAUDE_FARG not in som_svg(duk)
    with pytest.raises(ValueError):
        duk.visa_lager("annat", False)


# Händelserna


def test_ny_prenumerant_far_hela_laget_forst():
    duk = Duk()
    rita(duk, [(0, 100), (10, 100)])
    ko = duk.prenumerera()
    forsta = ko.get_nowait()
    assert forsta["typ"] == "lage" and len(forsta["drag"]) == 1 and forsta["farg"] == duk.farg
    assert tom(ko) == []


def test_varje_punkt_och_lyft_blir_en_handelse():
    duk = Duk()
    ko = duk.prenumerera()
    ko.get_nowait()
    rita(duk, [(0, 100), (10, 100), (20, 100)])
    typer = [h["typ"] for h in tom(ko)]
    assert typer == ["kontakt", "start", "punkt", "punkt", "slut"]


def test_handelserna_gar_att_skriva_som_json_och_bar_dragets_id():
    duk = Duk()
    ko = duk.prenumerera()
    rita(duk, [(0, 100), (10, 100)])
    duk.valj_farg(ROD)
    duk.valj_bredd(12)
    duk.angra()
    duk.gor_om()
    duk.visa_lager("claude", False)
    handelser = tom(ko)
    json.dumps(handelser)
    per_typ = {h["typ"]: h for h in handelser}
    id_ = per_typ["start"]["drag"]["id"]
    assert per_typ["punkt"]["id"] == per_typ["slut"]["id"] == id_
    assert per_typ["bort"]["id"] == [id_] and per_typ["ater"]["drag"][0]["id"] == id_
    assert per_typ["farg"]["farg"] == ROD and per_typ["bredd"]["bredd"] == 12
    assert per_typ["lager"] == {"typ": "lager", "lager": "claude", "synligt": False}


def test_avslutad_prenumerant_far_inget_mer():
    duk = Duk()
    ko = duk.prenumerera()
    tom(ko)
    duk.avsluta(ko)
    duk.valj_farg(ROD)
    assert tom(ko) == []


def test_gesterna_styr_duken():
    duk = Duk(gestskala=2.0)
    rita(duk, [(0, 100), (10, 100)])
    ko = duk.prenumerera()
    tom(ko)
    duk.gest(Gest(PANORERA, dx=10, dy=-5))
    duk.gest(Gest(ZOOMA, faktor=1.5))
    duk.gest(Gest(ANGRA))
    vyer = [h for h in tom(ko) if h["typ"] == "vy"]
    assert vyer == [{"typ": "vy", "dx": 20.0, "dy": -10.0, "faktor": 1.0},
                    {"typ": "vy", "dx": 0.0, "dy": 0.0, "faktor": 1.5}]
    assert duk.lage()["drag"] == []


# Strömmarna


def _poster(*poster):
    return b"".join(HANDELSE.pack(0, 0, *post) for post in poster)


def _pennblock(punkter):
    ut = b""
    for nr, (x, y) in enumerate(punkter):
        ex, ey = Kalibrering().till_enhet(x, y)
        start = ((EV_KEY, BTN_PENNA, 1), (EV_KEY, BTN_BERORING, 1)) if nr == 0 else ()
        ut += _poster(*start, (EV_ABS, ABS_X, ex), (EV_ABS, ABS_Y, ey), (EV_ABS, ABS_TRYCK, 2000), (EV_SYN, 0, 0))
    return ut + _poster((EV_KEY, BTN_BERORING, 0), (EV_ABS, ABS_TRYCK, 0), (EV_SYN, 0, 0))


def _tre_fingrar():
    ner = [post for slot in range(3) for post in ((EV_ABS, ABS_MT_SLOT, slot), (EV_ABS, ABS_MT_SPAR, slot + 1),
                                                  (EV_ABS, ABS_MT_X, 200 * slot), (EV_ABS, ABS_MT_Y, 300),
                                                  (EV_ABS, ABS_MT_STORLEK, 9))]
    upp = [post for slot in range(3) for post in ((EV_ABS, ABS_MT_SLOT, slot), (EV_ABS, ABS_MT_SPAR, -1))]
    return _poster(*ner, (EV_SYN, 0, 0)), _poster(*upp, (EV_SYN, 0, 0))


def test_pennans_byte_blir_drag_aven_nar_blocken_delas_mitt_i_en_post():
    duk, gester = Duk(), Gesttolk()
    data = _pennblock([(0, 100), (40, 100), (80, 100)])
    mata_penna(duk, gester, [data[:35], data[35:]], klocka=lambda: 0.0)
    (drag,) = duk.lage()["drag"]
    assert len(drag["punkter"]) == 3


def test_tre_fingrar_pa_skarmen_angrar_draget():
    duk, gester = Duk(), Gesttolk()
    tider = itertools.count(10.0, 0.01)
    mata_penna(duk, gester, [_pennblock([(0, 100), (40, 100)])], klocka=lambda: 0.0)
    mata_beroring(duk, gester, _tre_fingrar(), klocka=lambda: next(tider))
    assert duk.lage()["drag"] == []


def test_demonens_ramar_bar_bade_penna_och_beroring():
    duk, tider = Duk(), itertools.chain([0.0] * 6, itertools.count(10.0, 0.01))
    ner, upp = _tre_fingrar()
    ramar = [(TYP_PENNA, _pennblock([(0, 100), (40, 100)])), (TYP_PENNA, _pennblock([(0, 300), (40, 300)])),
             (TYP_BOK, b"annan-bok"), (TYP_BEROERING, ner), (TYP_BEROERING, upp)]
    ko = duk.prenumerera()
    mata_demon(duk, Gesttolk(), [b"".join(HUVUD.pack(typ, len(data)) + data for typ, data in ramar)],
               klocka=lambda: next(tider))
    assert [round(d["punkter"][0][1]) for d in duk.lage()["drag"]] == [100]
    assert tom(ko)[-1] == {"typ": "tappad"}


def test_kor_oppnar_sidan_och_stanger_servern_nar_plattan_tystnar(capsys):
    duk, oppnade = Duk(), []
    server = bygg_server(duk, 0, None, TOKEN)
    port = server.server_port

    def las_plattan():
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(oppnade[0] + "lage", timeout=5) as svar:
            assert json.loads(svar.read())["typ"] == "lage"
        mata_penna(duk, Gesttolk(), [_pennblock([(0, 100), (40, 100)])])

    assert kor(server, las_plattan, oppnade.append) == 1
    assert oppnade == [f"http://127.0.0.1:{port}/"]
    assert capsys.readouterr().out.strip() == oppnade[0]
    assert len(duk.lage()["drag"]) == 1
    with pytest.raises(OSError):
        socket.create_connection(("127.0.0.1", port), timeout=1).close()


def test_nar_pennstrommen_tar_slut_far_sidan_veta():
    duk = Duk()
    ko = duk.prenumerera()
    mata_penna(duk, Gesttolk(), [], klocka=lambda: 0.0)
    assert tom(ko)[-1] == {"typ": "tappad"}


# Exporten


def test_svg_ar_giltig_xml_med_ratt_farg_och_storlek():
    duk = Duk()
    duk.valj_farg(ROD)
    rita(duk, [(-100, 500), (0, 500), (100, 500)])
    rot = ET.fromstring(som_svg(duk))
    assert rot.tag == "{http://www.w3.org/2000/svg}svg"
    assert rot.get("viewBox") == f"0 0 {BREDD} {HOJD}"
    grupper = rot.findall("{http://www.w3.org/2000/svg}g")
    assert [g.get("stroke") for g in grupper] == [ROD]
    linjer = grupper[0].findall("{http://www.w3.org/2000/svg}line")
    assert len(linjer) == 2 and float(linjer[0].get("x1")) == pytest.approx(BREDD / 2 - 100)


def test_png_har_fargade_bildpunkter_dar_draget_gick():
    duk = Duk()
    duk.valj_farg(ROD)
    duk.valj_bredd(10)
    rita(duk, [(-300, 500), (300, 500)], tryck=MAX_TRYCK)
    bild = Image.open(io.BytesIO(som_png(duk))).convert("RGB")
    assert bild.size == (BREDD, HOJD)
    assert bild.getpixel((BREDD // 2, 500)) == (0xd6, 0x28, 0x28)
    assert bild.getpixel((BREDD // 2 - 300, 500)) == (0xd6, 0x28, 0x28)
    assert bild.getpixel((BREDD // 2, 1000)) == (255, 255, 255)


def test_png_ritar_hart_tryck_bredare_an_latt():
    duk = Duk()
    duk.valj_bredd(20)
    rita(duk, [(-300, 500), (300, 500)], tryck=MAX_TRYCK)
    rita(duk, [(-300, 900), (300, 900)], tryck=MAX_TRYCK // 5)
    bild = Image.open(io.BytesIO(som_png(duk))).convert("RGB")
    vitt = (255, 255, 255)
    assert bild.getpixel((BREDD // 2, 507)) != vitt
    assert bild.getpixel((BREDD // 2, 900)) != vitt and bild.getpixel((BREDD // 2, 907)) == vitt


# Servern


class Server:
    def __init__(self, duk, hamta_skarm=None):
        self.server = bygg_server(duk, 0, hamta_skarm, TOKEN)
        self.port = self.server.server_port
        self._oppnare = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def __enter__(self):
        Thread(target=self.server.serve_forever, args=(0.02,), daemon=True).start()
        return self

    def __exit__(self, *_):
        self.server.shutdown()
        self.server.server_close()

    def oppna(self, vag, data=None, huvuden=None, host=None):
        begaran = urllib.request.Request(f"http://{ADRESS}:{self.port}{vag}", data=data,
                                         method="POST" if data is not None else "GET",
                                         headers={"Host": host or f"{ADRESS}:{self.port}", **(huvuden or {})})
        return self._oppnare.open(begaran, timeout=5)

    def post(self, vag, kropp=None, token=TOKEN, host=None):
        huvuden = {TOKENHUVUD: token} if token else {}
        return self.oppna(vag, json.dumps(kropp or {}).encode("utf-8"), huvuden, host)

    def kod(self, anrop):
        try:
            with anrop() as svar:
                return svar.status
        except urllib.error.HTTPError as fel:
            return fel.code


@pytest.fixture
def duk():
    return Duk()


@pytest.fixture
def server(duk):
    with Server(duk) as s:
        yield s


def test_servern_binder_bara_till_den_egna_datorn(server):
    assert ADRESS == "127.0.0.1"
    assert server.server.server_address[0] == "127.0.0.1"


def test_sidan_serveras_med_token_och_utan_resurser_utifran(server):
    with server.oppna("/") as svar:
        sida = svar.read().decode("utf-8")
        assert svar.headers["Content-Type"].startswith("text/html")
    assert TOKEN in sida and "@TOKEN@" not in sida and "@FARGER@" not in sida
    assert "Väntar på plattan" in sida and "Tappade kontakten" in sida
    assert "http://" not in sida and "https://" not in sida and "//cdn" not in sida


def test_post_utan_token_nekas(server, duk):
    assert server.kod(lambda: server.post("/farg", {"farg": ROD}, token=None)) == 403
    assert server.kod(lambda: server.post("/farg", {"farg": ROD}, token="fel")) == 403
    assert server.kod(lambda: server.post("/rensa", token=None)) == 403
    assert duk.farg != ROD


def test_fel_host_nekas(server, duk):
    assert server.kod(lambda: server.oppna("/", host="elak.example:80")) == 403
    assert server.kod(lambda: server.oppna("/lage", host=f"elak.example:{server.port}")) == 403
    assert server.kod(lambda: server.oppna("/", host=f"{ADRESS}:{server.port + 1}")) == 403
    assert server.kod(lambda: server.post("/farg", {"farg": ROD}, host="elak.example")) == 403
    assert server.kod(lambda: server.oppna("/", host=f"localhost:{server.port}")) == 200
    assert duk.farg != ROD


def test_post_styr_duken(server, duk):
    rita(duk, [(0, 100), (10, 100)])
    assert server.kod(lambda: server.post("/farg", {"farg": ROD})) == 204
    assert server.kod(lambda: server.post("/bredd", {"bredd": 14})) == 204
    assert (duk.farg, duk.bredd) == (ROD, 14)
    assert server.kod(lambda: server.post("/angra")) == 204
    assert duk.lage()["drag"] == []
    assert server.kod(lambda: server.post("/gor-om")) == 204
    assert len(duk.lage()["drag"]) == 1
    assert server.kod(lambda: server.post("/lager", {"lager": "claude", "synligt": False})) == 204
    assert duk.lage()["lager"]["claude"] is False
    assert server.kod(lambda: server.post("/rensa")) == 204
    assert duk.lage()["drag"] == []


def test_ogiltig_post_ger_400_och_andrar_inget(server, duk):
    fore = duk.farg
    assert server.kod(lambda: server.post("/farg", {"farg": "javascript:alert(1)"})) == 400
    assert server.kod(lambda: server.post("/bredd", {"bredd": "x"})) == 400
    assert server.kod(lambda: server.oppna("/farg", b"inte json", {TOKENHUVUD: TOKEN})) == 400
    assert server.kod(lambda: server.oppna("/farg", b"x" * 5000, {TOKENHUVUD: TOKEN})) == 413
    assert server.kod(lambda: server.post("/finns-inte")) == 404
    assert server.kod(lambda: server.oppna("/finns-inte")) == 404
    assert duk.farg == fore


def test_laget_som_json(server, duk):
    rita(duk, [(0, 100), (10, 100)])
    with server.oppna("/lage") as svar:
        lage = json.loads(svar.read().decode("utf-8"))
    assert lage == json.loads(json.dumps(duk.lage()))


def test_exporterna_over_http(server, duk):
    duk.valj_farg(ROD)
    rita(duk, [(-300, 500), (300, 500)])
    with server.oppna("/export.svg") as svar:
        assert svar.headers["Content-Type"].startswith("image/svg+xml")
        assert ROD in svar.read().decode("utf-8")
    with server.oppna("/export.png") as svar:
        assert svar.headers["Content-Type"] == "image/png"
        assert Image.open(io.BytesIO(svar.read())).size == (BREDD, HOJD)


def test_bakgrunden_ar_tom_utan_skarmhamtare(server):
    assert server.kod(lambda: server.oppna("/bakgrund.png")) == 204


def test_bakgrunden_hamtas_fran_plattan():
    with Server(Duk(), lambda: b"\x89PNG-bild") as server:
        with server.oppna("/bakgrund.png") as svar:
            assert (svar.headers["Content-Type"], svar.read()) == ("image/png", b"\x89PNG-bild")


def test_bakgrunden_svarar_503_nar_plattan_ar_borta():
    def borta():
        raise PlattanSvararInte("Plattan svarar inte.")

    with Server(Duk(), borta) as server:
        assert server.kod(lambda: server.oppna("/bakgrund.png")) == 503


def test_handelsestrommen_borjar_med_laget_och_foljer_duken(server, duk):
    rita(duk, [(0, 100), (10, 100)])
    with server.oppna("/handelser") as svar:
        assert svar.headers["Content-Type"].startswith("text/event-stream")
        forsta = svar.readline().decode("utf-8")
        assert forsta.startswith("data: ") and svar.readline() == b"\n"
        lage = json.loads(forsta[6:])
        assert lage["typ"] == "lage" and len(lage["drag"]) == 1
        duk.valj_farg(ROD)
        assert json.loads(svar.readline().decode("utf-8")[6:]) == {"typ": "farg", "farg": ROD}


def test_stangd_webblasare_slutar_prenumerera(server, duk):
    import time

    with server.oppna("/handelser") as svar:
        svar.readline()
        assert duk.prenumeranter() == 1
    grans = time.monotonic() + 5
    while duk.prenumeranter() and time.monotonic() < grans:
        duk.valj_bredd(duk.bredd + 1)
        time.sleep(0.05)
    assert duk.prenumeranter() == 0


def test_ensam_begar_pennlaset_av_demonen(monkeypatch):
    from remarkable_mcp import duk as modul
    sedda = []
    monkeypatch.setattr(modul, "demonstrom", lambda adress, nyckel, grab=False: sedda.append(grab) or iter(()))
    modul.lyssna(modul.Duk(), "10.11.99.1", "nyckel", demon=True, ensam=True)
    assert sedda == [True]


def test_utan_ensam_ritar_plattan_som_vanligt(monkeypatch):
    from remarkable_mcp import duk as modul
    sedda = []
    monkeypatch.setattr(modul, "demonstrom", lambda adress, nyckel, grab=False: sedda.append(grab) or iter(()))
    modul.lyssna(modul.Duk(), "10.11.99.1", "nyckel", demon=True)
    assert sedda == [False]


def test_claudes_skiss_hamnar_i_eget_lager(server, duk):
    assert server.kod(lambda: server.post("/skiss", {"rader": ["linje 200 200 800 800"]})) == 204
    assert [d["lager"] for d in duk.lage()["drag"]] == ["claude"]


def test_trasig_skiss_avvisas_hel(server, duk):
    assert server.kod(lambda: server.post("/skiss", {"rader": ["linje 200 200 800 800", "radera allt"]})) == 400
    assert duk.lage()["drag"] == []


def test_klienten_ritar_pa_den_duk_som_ar_igang(server, duk, tmp_path):
    from remarkable_mcp.dukklient import bild, rita, skriv_kontakt
    skriv_kontakt(tmp_path, server.port, TOKEN)
    assert rita(tmp_path, "pil 200 200 600 600") == 1 or len(duk.lage()["drag"]) >= 1
    assert bild(tmp_path).startswith(b"\x89PNG")


def test_klienten_sager_till_nar_duken_inte_ar_igang(tmp_path):
    from remarkable_mcp.dukklient import rita
    from remarkable_mcp.tjanst import Nekad
    with pytest.raises(Nekad, match="remarkable-fargduk"):
        rita(tmp_path, "linje 1 1 2 2")

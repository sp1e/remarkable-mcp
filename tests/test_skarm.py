"""Claudes ögon. Fångar att bilden hämtas från fel plats och att en spärrad bok visas."""
import gzip
import io
import struct
import urllib.error
import urllib.request
from http.server import HTTPServer
from threading import Thread

import pytest
from PIL import Image
from test_tjanst import FRI, JOBB, FalskPlatta

from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import SKARM_BYTE, Platta, PlattanSvararInte
from remarkable_mcp.prov import FEL, OK, kontrollera_skarm
from remarkable_mcp.skarm import bgra_till_png, bygg_hanterare
from remarkable_mcp.tjanst import Anteckningar, Nekad

DRM = "ffff75e33000-ffff75f99000 rw-s 00000000 00:06 109                        /dev/dri/card0"
DRM2 = "ffff75f99000-ffff760ff000 rw-s 00000000 00:06 109                        /dev/dri/card0"
START = 0xffff760ff000
EFTER = f"{START:x}-{START + 0xc07000:x} rw-p 00000000 00:00 0 "
BILD = bytes([1, 2, 3, 255]) * (SKARM_BYTE // 4)


def block(storlek):
    return struct.pack("<QQ", 0, storlek | 1)


class Minne:
    """Svarar som plattan på maps och dd mot appens minne."""

    def __init__(self, data, rader=(DRM, DRM2, EFTER), start=START):
        self.data = data
        self.rader = rader
        self.start = start
        self.kommandon = []
        self.logg = ""

    def __call__(self, kommando):
        self.kommandon.append(kommando)
        if "orientation" in kommando:
            return self.logg.encode()
        if "grep" in kommando:
            return ("321\n" + "\n".join(self.rader) + "\n").encode()
        delar = dict(d.split("=") for d in kommando.split() if d.startswith(("skip=", "count=")))
        fran = int(delar["skip"]) * 4096 - self.start
        data = self.data[fran:fran + int(delar["count"]) * 4096]
        return gzip.compress(data, 1) if "gzip" in kommando else data


def test_bilden_laser_efter_sista_drm_bufferten():
    minne = Minne(block(SKARM_BYTE + 1264) + BILD + b"\0" * 4096)
    assert Platta(minne).skarm() == BILD


def test_bilden_hittas_efter_mindre_block():
    forsta = block(8192) + b"\xaa" * (8192 - 16)
    minne = Minne(forsta + block(SKARM_BYTE + 1264) + BILD + b"\0" * 8192)
    assert Platta(minne).skarm() == BILD


def test_bilden_hittas_efter_mmappat_block():
    """Mätt 8/11 efter omstart: blocken är mmappade (flagga 2) och nästa block börjar på nästa sidgräns, 16 byte
    efter det förra blockets slut. Utan avrundningen läste sökningen nollor och gav upp."""
    forsta = struct.pack("<QQ", 0, 0x2FF0 | 2) + bytes([0xAA]) * (0x2FF0 - 16) + bytes(16)
    minne = Minne(forsta + struct.pack("<QQ", 0, (SKARM_BYTE + 1264) | 2) + BILD + bytes(4096))
    assert Platta(minne).skarm() == BILD


def test_utan_drm_hittas_ingen_bild():
    with pytest.raises(PlattanSvararInte):
        Platta(Minne(b"", rader=[EFTER])).skarm()


def test_filmappat_omrade_efter_drm_lases_inte():
    rader = (DRM, f"{START:x}-{START + 0x1000:x} r--p 00000000 fe:02 761   /home/root/fil")
    minne = Minne(b"", rader=rader)
    with pytest.raises(PlattanSvararInte):
        Platta(minne).skarm()
    assert not any("/mem" in k for k in minne.kommandon)


def test_for_litet_omrade_ger_ingen_bild():
    rader = (DRM, f"{START:x}-{START + 0x4000:x} rw-p 00000000 00:00 0 ")
    with pytest.raises(PlattanSvararInte):
        Platta(Minne(block(0x2000) + b"\0" * 0x4000, rader=rader)).skarm()


def test_kapad_bild_ger_fel():
    with pytest.raises(PlattanSvararInte):
        Platta(Minne(block(SKARM_BYTE + 1264) + BILD[:4096])).skarm()


def test_trasigt_gzip_ger_fel():
    class Trasigt(Minne):
        def __call__(self, kommando):
            svar = super().__call__(kommando)
            return b"skrap" if "gzip" in kommando else svar

    with pytest.raises(PlattanSvararInte):
        Platta(Trasigt(block(SKARM_BYTE + 1264) + BILD)).skarm()


def test_flera_drm_grupper_ger_omradet_efter_den_sista():
    tidig = f"{START - 0x100000:x}-{START - 0xff000:x} rw-p 00000000 00:00 0 "
    rader = (DRM, tidig, "--", DRM2, EFTER)
    assert Platta(Minne(block(SKARM_BYTE + 1264) + BILD, rader=rader)).skarm() == BILD


def test_laget_ur_appens_logg():
    """Mätt 7/11: plattan vrider sig efter sensorn och loggar 'Setting new orientation InvertedPortrait'."""
    minne = Minne(b"")
    minne.logg = ("Setting new orientation Landscape (setOrientation /src/orientationwrapper.cpp:82)\n"
                  "Setting new orientation InvertedPortrait (setOrientation /src/orientationwrapper.cpp:82)\n")
    assert Platta(minne).orientering() == "InvertedPortrait"


def test_utan_loggrad_star_plattan_upp():
    assert Platta(Minne(b"")).orientering() == "Portrait"


def test_png_har_skarmens_storlek_och_ratt_farg():
    bild = Image.open(io.BytesIO(bgra_till_png(bytes([255, 0, 0, 255]) * (SKARM_BYTE // 4))))
    assert bild.size == (1404, 1872)
    assert bild.convert("RGB").getpixel((10, 10)) == (0, 0, 255)


class SkarmPlatta(FalskPlatta):
    def __init__(self, oppna):
        super().__init__()
        self.oppna = list(oppna)
        self.lasningar = 0
        self.lage = "Portrait"
        self.bild = BILD

    def oppet_dokument(self):
        return self.oppna.pop(0)

    def orientering(self):
        return self.lage

    def skarm(self):
        self.lasningar += 1
        return self.bild


def _tjanst(tmp_path, *oppna):
    platta = SkarmPlatta(oppna)
    return platta, Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)


def test_tillaten_bok_ger_bilden(tmp_path):
    _, tjanst = _tjanst(tmp_path, FRI, FRI)
    assert tjanst.skarm().startswith(b"\x89PNG")


RODD_FORST = bytes([0, 0, 255, 255]) + bytes([255]) * (SKARM_BYTE - 4)


@pytest.mark.parametrize(("lage", "rod"), [("Portrait", (0, 0)), ("InvertedPortrait", (1403, 1871))])
def test_bilden_visas_som_du_haller_plattan(tmp_path, lage, rod):
    platta, tjanst = _tjanst(tmp_path, FRI, FRI)
    platta.lage, platta.bild = lage, RODD_FORST
    bild = Image.open(io.BytesIO(tjanst.skarm())).convert("RGB")
    assert bild.getpixel(rod) == (255, 0, 0)
    assert bild.size == (1404, 1872)


@pytest.mark.parametrize("oppen", [None, JOBB], ids=["ingen bok eller biblioteket", "spärrad bok"])
def test_skarmen_lases_aldrig_utan_tillaten_bok(tmp_path, oppen):
    platta, tjanst = _tjanst(tmp_path, oppen)
    with pytest.raises(Nekad):
        tjanst.skarm()
    assert platta.lasningar == 0


@pytest.mark.parametrize("sedan", [JOBB, None, "197bf446-464d-430e-91e0-48d680ace4b1"],
                         ids=["spärrad bok", "stängd", "annan bok"])
def test_bokbyte_under_lasningen_kastar_bilden(tmp_path, sedan):
    _, tjanst = _tjanst(tmp_path, FRI, sedan)
    with pytest.raises(Nekad):
        tjanst.skarm()


def test_provet_ser_nar_bilden_inte_gar_att_hitta():
    def saknas():
        raise PlattanSvararInte("Hittar inte skärmbilden.")

    assert kontrollera_skarm(lambda: START).status == OK
    utfall = kontrollera_skarm(saknas)
    assert utfall.status == FEL
    assert "Skärmen" in utfall.funktioner


@pytest.fixture
def webb():
    svar = {"hamta": lambda: b"\x89PNG"}
    server = HTTPServer(("127.0.0.1", 0), bygg_hanterare(lambda: svar["hamta"](), 2.0))
    Thread(target=server.serve_forever, daemon=True).start()
    yield svar, f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


def _hamta(url, **huvud):
    oppnare = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    return oppnare.open(urllib.request.Request(url, headers=huvud), timeout=20)


def test_sidan_visar_bilden_i_vald_takt(webb):
    _, adress = webb
    sida = _hamta(adress + "/").read().decode("utf-8")
    assert "/bild.png" in sida
    assert "2000" in sida


def test_bilden_hamtas_utan_cache(webb):
    _, adress = webb
    svar = _hamta(adress + "/bild.png")
    assert svar.read() == b"\x89PNG"
    assert svar.headers["Cache-Control"] == "no-store"
    assert svar.headers["Content-Type"] == "image/png"


def test_nekad_bild_ger_403_med_beskedet(webb):
    svar, adress = webb

    def nekad():
        raise Nekad("Skärmen visas bara när en tillåten bok är öppen.")

    svar["hamta"] = nekad
    with pytest.raises(urllib.error.HTTPError) as fel:
        _hamta(adress + "/bild.png")
    assert fel.value.code == 403
    assert "tillåten bok" in fel.value.read().decode("utf-8")


def test_vilande_platta_ger_503(webb):
    svar, adress = webb

    def sover():
        raise PlattanSvararInte("Kunde inte nå plattan.")

    svar["hamta"] = sover
    with pytest.raises(urllib.error.HTTPError) as fel:
        _hamta(adress + "/bild.png")
    assert fel.value.code == 503


def test_okant_fel_visar_inga_detaljer(webb):
    svar, adress = webb

    def krasch():
        raise RuntimeError("C:/hemlig/sokvag")

    svar["hamta"] = krasch
    with pytest.raises(urllib.error.HTTPError) as fel:
        _hamta(adress + "/bild.png")
    assert fel.value.code == 500
    assert "hemlig" not in fel.value.read().decode("utf-8")


def test_annat_host_huvud_nekas(webb):
    _, adress = webb
    with pytest.raises(urllib.error.HTTPError) as fel:
        _hamta(adress + "/bild.png", Host="evil.example")
    assert fel.value.code == 403


def test_okand_sokvag_ger_404(webb):
    _, adress = webb
    with pytest.raises(urllib.error.HTTPError) as fel:
        _hamta(adress + "/minne")
    assert fel.value.code == 404

"""Datorns fönster som stillbild på plattan.

Testerna fångar tre fel: att e-ink-skärmen ritas om fast inget synbart ändrats (blinkande markör, tät fångst), att
bilden blir större eller tyngre än plattan behöver, och att servern svarar på annat än läsning från 127.0.0.1.
"""
import http.client
import io
import threading
from http.server import HTTPServer

import pytest
from PIL import Image, ImageDraw

from remarkable_mcp.eink import (FANGST_PAUS_S, PLATTA, PORT, Bildkalla, FonsterSaknas, bygg_hanterare,
                                 fanga_fonster, for_plattan, tunnel_argv)

MAX_BYTE = 150_000


def sida(bredd=1404, hojd=1872, rader=40):
    """En vit sida med textrader, ungefär som en PDF eller en chatt."""
    bild = Image.new("RGB", (bredd, hojd), "white")
    rita = ImageDraw.Draw(bild)
    for rad in range(rader):
        rita.text((60, 40 + rad * (hojd - 80) // rader), f"Rad {rad}: en mening med några ord i.", fill="black")
    return bild


def oppna(data):
    return Image.open(io.BytesIO(data))


def test_stor_bild_skalas_ned_med_bevarade_proportioner():
    ut = oppna(for_plattan(Image.new("RGB", (2808, 2000), "white")))
    assert ut.size == (1404, 1000)


def test_hog_bild_begransas_av_hojden():
    ut = oppna(for_plattan(Image.new("RGB", (1000, 3744), "white")))
    assert ut.size == (500, 1872)


def test_liten_bild_forstoras_hogst_till_plattans_matt():
    assert oppna(for_plattan(Image.new("RGB", (1000, 1000), "white"))).size == (1404, 1404)


def test_mycket_liten_bild_forstoras_hogst_tva_ganger():
    assert oppna(for_plattan(Image.new("RGB", (200, 100), "white"))).size == (400, 200)


def test_liggande_roterar_sa_att_ett_brett_fonster_fyller_plattan():
    bild = Image.new("RGB", (1872, 1404), "white")
    bild.paste("black", (0, 0, 300, 300))
    ut = oppna(for_plattan(bild, liggande=True)).convert("L")
    assert ut.size == PLATTA
    assert ut.getpixel((10, 1860)) == 0 and ut.getpixel((10, 10)) == 255


def test_png_ar_graskala_med_fa_nivaer_och_liten():
    bild = sida(2808, 3744, rader=60)
    ImageDraw.Draw(bild).rectangle((100, 100, 600, 300), fill=(200, 30, 30))
    data = for_plattan(bild)
    ut = oppna(data)
    assert ut.format == "PNG" and len(data) < MAX_BYTE
    farger = ut.convert("RGB").getcolors(maxcolors=256)
    assert len(farger) <= 16 and all(r == g == b for _, (r, g, b) in farger)


class Klocka:
    def __init__(self):
        self.nu = 100.0

    def __call__(self):
        return self.nu


class Fonster:
    """Står för fönstret på skärmen: räknar fångsterna och kan bytas eller försvinna."""

    def __init__(self, bild):
        self.bild, self.fangster, self.fel = bild, 0, None

    def __call__(self):
        self.fangster += 1
        if self.fel is not None:
            raise self.fel
        if self.bild is None:
            raise FonsterSaknas("Hittar inget fönster.")
        return self.bild


@pytest.fixture
def kalla():
    fonster, klocka = Fonster(sida()), Klocka()
    return Bildkalla(fonster, klocka=klocka), fonster, klocka


def test_oforandrat_fonster_ger_samma_hash(kalla):
    kalla, fonster, klocka = kalla
    forsta = kalla.version()
    klocka.nu += 5
    assert kalla.version() == forsta and fonster.fangster == 2 and len(forsta) >= 8


def test_liten_andring_ger_samma_hash(kalla):
    kalla, fonster, klocka = kalla
    forsta = kalla.version()
    markor = fonster.bild.copy()
    markor.paste("black", (700, 900, 704, 930))
    fonster.bild = markor
    klocka.nu += 5
    assert kalla.version() == forsta


def test_stor_andring_ger_ny_hash_och_ny_bild(kalla):
    kalla, fonster, klocka = kalla
    forsta, forsta_bild = kalla.version(), kalla.bild()
    fonster.bild = sida(rader=12)
    klocka.nu += 5
    andra = kalla.version()
    assert andra != forsta and kalla.bild() != forsta_bild


def test_ny_textrad_ger_ny_hash(kalla):
    kalla, fonster, klocka = kalla
    forsta = kalla.version()
    ny = fonster.bild.copy()
    ImageDraw.Draw(ny).text((60, 1800), "En ny rad text i chatten som kom nu.", fill="black")
    fonster.bild = ny
    klocka.nu += 5
    assert kalla.version() != forsta


def test_sma_andringar_som_vaxer_ger_till_slut_ny_bild(kalla):
    """Jämförelsen görs mot den bild plattan visar, annars skulle långsam skrift aldrig nå fram."""
    kalla, fonster, klocka = kalla
    forsta = kalla.version()
    for steg in range(1, 40):
        ny = fonster.bild.copy()
        ny.paste("black", (60, 1700, 60 + steg * 30, 1730))
        fonster.bild = ny
        klocka.nu += 5
        if kalla.version() != forsta:
            break
    assert kalla.version() != forsta


def test_fonstret_fangas_hogst_en_gang_per_sekund(kalla):
    kalla, fonster, klocka = kalla
    kalla.version()
    klocka.nu += FANGST_PAUS_S / 2
    kalla.version()
    assert fonster.fangster == 1
    klocka.nu += FANGST_PAUS_S
    kalla.version()
    assert fonster.fangster == 2


def test_fangsten_vilar_nar_ingen_fragar_efter_version(kalla):
    kalla, fonster, klocka = kalla
    assert fonster.fangster == 0
    kalla.version()
    for _ in range(20):
        klocka.nu += 60
        kalla.bild()
    assert fonster.fangster == 1


def test_bilden_gar_att_hamta_utan_att_version_fragats_forst(kalla):
    kalla, fonster, _ = kalla
    assert oppna(kalla.bild()).size == PLATTA and fonster.fangster == 1


def test_fonster_som_forsvinner_ger_fel_och_kommer_tillbaka(kalla):
    kalla, fonster, klocka = kalla
    forsta, bild = kalla.version(), fonster.bild
    fonster.bild = None
    klocka.nu += 5
    with pytest.raises(FonsterSaknas):
        kalla.version()
    klocka.nu += 0.1
    with pytest.raises(FonsterSaknas):
        kalla.version()
    assert fonster.fangster == 2
    fonster.bild = bild
    klocka.nu += 5
    assert kalla.version() == forsta


def test_flera_tradar_fangar_inte_samtidigt(kalla):
    kalla, fonster, _ = kalla
    svar = []
    tradar = [threading.Thread(target=lambda: svar.append(kalla.version())) for _ in range(8)]
    for trad in tradar:
        trad.start()
    for trad in tradar:
        trad.join()
    assert len(set(svar)) == 1 and fonster.fangster == 1


@pytest.fixture
def server(kalla):
    srv = HTTPServer(("127.0.0.1", 0), bygg_hanterare(kalla[0]))
    trad = threading.Thread(target=srv.serve_forever, daemon=True)
    trad.start()
    yield srv, kalla[1], kalla[2]
    srv.shutdown()
    srv.server_close()


def _fraga(srv, metod="GET", vag="/version", host=None):
    port = srv.server_port
    k = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    k.putrequest(metod, vag, skip_host=True)
    k.putheader("Host", host or f"127.0.0.1:{port}")
    k.putheader("Content-Length", "0")
    k.endheaders()
    svar = k.getresponse()
    return svar.status, svar.read(), svar.getheader("Content-Type")


def test_version_och_bild_svarar(server):
    status, version, typ = _fraga(server[0])
    assert status == 200 and typ.startswith("text/plain") and version.decode("ascii").isalnum()
    status, data, typ = _fraga(server[0], vag=f"/skarm.png?v={version.decode('ascii')}")
    assert status == 200 and typ == "image/png" and oppna(data).size == PLATTA


def test_fonster_som_inte_hittas_ger_503(server):
    srv, fonster, _ = server
    fonster.bild = None
    status, data, _ = _fraga(srv)
    assert status == 503 and "fönster" in data.decode("utf-8")
    assert _fraga(srv, vag="/skarm.png")[0] == 503


def test_skarm_som_inte_gar_att_fanga_ger_503(server):
    srv, fonster, _ = server
    fonster.fel = OSError("screen grab failed")
    status, data, _ = _fraga(srv)
    assert status == 503 and "screen grab" not in data.decode("utf-8")


def test_fel_host_nekas(server):
    assert _fraga(server[0], host="evil.example:80")[0] == 403
    assert server[1].fangster == 0


@pytest.mark.parametrize("metod", ["POST", "PUT", "DELETE", "PATCH"])
def test_bara_lasning_ar_tillaten(server, metod):
    assert _fraga(server[0], metod=metod)[0] == 405


@pytest.mark.parametrize("vag", ["/", "/panel.json", "/skarm.png/x", "/version/", "/../version"])
def test_okand_vag_finns_inte(server, vag):
    assert _fraga(server[0], vag=vag)[0] == 404


def test_titelsokningen_ar_skiftlagesokanslig_och_tar_oversta_traffen():
    fonster = [("Anteckningar", (0, 0, 50, 50)), ("Rapport.PDF - Läsare", (10, 20, 110, 220)),
               ("rapport.pdf - kopia", (500, 500, 600, 600))]
    ramar = []

    def grabba(ram):
        ramar.append(ram)
        return Image.new("RGB", (ram[2] - ram[0], ram[3] - ram[1]), "white")

    bild = fanga_fonster("rapport.pdf", lista=lambda: fonster, grabba=grabba)
    assert ramar == [(10, 20, 110, 220)] and bild.size == (100, 200)


def test_fonster_utan_yta_hoppas_over():
    fonster = [("Chatt", (0, 0, 0, 0)), ("Chatt", (5, 5, 25, 45))]
    bild = fanga_fonster("CHATT", lista=lambda: fonster, grabba=lambda ram: Image.new("L", (20, 40)))
    assert bild.size == (20, 40)


def test_ingen_traff_ger_svenskt_fel():
    with pytest.raises(FonsterSaknas, match="fönster"):
        fanga_fonster("saknas", lista=lambda: [("Annat", (0, 0, 10, 10))], grabba=lambda ram: pytest.fail("fångade"))


def test_tunneln_ar_omvand_och_bara_till_eink_servern():
    argv = tunnel_argv("10.11.99.1", "nyckel", "ssh")
    rad = " ".join(argv)
    assert PORT == 4751 and f"-R 127.0.0.1:{PORT}:127.0.0.1:{PORT}" in rad and "-N" in argv
    assert "4750" not in rad and "ExitOnForwardFailure=yes" in rad

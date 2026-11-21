"""Palettremsan. Fångar rutor som koden letar efter på annan plats än PDF:en visar dem, och tryck som blir drag."""
import io

import pypdfium2
import pytest

from remarkable_mcp.beslutsblad import DPI
from remarkable_mcp.duk import Duk
from remarkable_mcp.palett import FARGER, MIN_FRAN_VANSTER, RUTOR, Val, palett_pdf, ruta_vid
from remarkable_mcp.penna import Kalibrering, Pennlage
from remarkable_mcp.rendering import BREDD, HOJD


def mitt(ruta):
    """Rutans mitt i sidans koordinater, där x räknas från mitten."""
    return (ruta.x0 + ruta.x1) / 2 - BREDD / 2, (ruta.y0 + ruta.y1) / 2


def ruta(namn):
    return next(r for r in RUTOR if r.val.namn == namn)


def penna(x, y, nere=True, tryck=2000):
    ex, ey = Kalibrering().till_enhet(x, y)
    return Pennlage(x=ex, y=ey, tryck=tryck if nere else 0, narvaro=True, nere=nere)


def test_minst_tio_farger_och_de_fyra_verktygen():
    namn = [r.val.namn for r in RUTOR]
    assert len(FARGER) >= 10 and len(set(namn)) == len(namn)
    assert {"Sudd", "Ångra", "Tjockare", "Tunnare"} <= set(namn)
    assert all(namn_ in namn for namn_, _ in FARGER)


@pytest.mark.parametrize("r", RUTOR, ids=lambda r: r.val.namn)
def test_varje_ruta_hittas_pa_sin_mittpunkt(r):
    assert ruta_vid(*mitt(r)) == r.val


def test_punkt_utanfor_ger_none():
    assert ruta_vid(0, HOJD / 2) is None
    assert ruta_vid(-BREDD / 2 + 10, 300) is None
    assert ruta_vid(mitt(RUTOR[0])[0], RUTOR[0].y0 - 5) is None


def test_rutorna_overlappar_inte():
    for nr, a in enumerate(RUTOR):
        for b in RUTOR[nr + 1:]:
            assert a.x1 <= b.x0 or b.x1 <= a.x0 or a.y1 <= b.y0 or b.y1 <= a.y0


def test_rutorna_ar_stora_ligger_till_hoger_och_pa_sidan():
    for r in RUTOR:
        assert r.x1 - r.x0 >= 100 and r.y1 - r.y0 >= 100
        assert r.x0 >= MIN_FRAN_VANSTER >= 160
        assert r.x0 > BREDD / 2 and r.x1 <= BREDD and 0 <= r.y0 and r.y1 <= HOJD


def test_pdf_har_en_sida_i_plattans_storlek(tmp_path):
    fil = palett_pdf(tmp_path / "ny" / "palett.pdf")
    pdf = pypdfium2.PdfDocument(io.BytesIO(fil.read_bytes()))
    assert len(pdf) == 1
    bredd, hojd = pdf[0].get_size()
    assert (round(bredd * DPI / 72), round(hojd * DPI / 72)) == (BREDD, HOJD)


def test_rutan_ar_ritad_dar_koden_letar(tmp_path):
    fil = palett_pdf(tmp_path / "palett.pdf")
    bild = pypdfium2.PdfDocument(io.BytesIO(fil.read_bytes()))[0].render(scale=DPI / 72).to_pil().convert("RGB")
    assert abs(bild.width - BREDD) <= 1 and abs(bild.height - HOJD) <= 1
    rod = ruta("Röd")
    r, g, b = bild.getpixel((rod.x0 + 30, rod.y0 + 20))
    assert r > 150 and g < 110 and b < 110
    assert bild.getpixel((rod.x0 - 20, rod.y0 + 20)) == (255, 255, 255)
    assert bild.getpixel((300, 900)) == (255, 255, 255)


def test_tryck_i_rod_ruta_byter_farg_och_ger_inget_drag():
    duk = Duk(palett=ruta_vid)
    x, y = mitt(ruta("Röd"))
    for lage in (penna(x, y), penna(x + 3, y + 2), penna(x + 200, y), penna(x, y, nere=False)):
        duk.mata(lage)
    assert duk.farg == dict(FARGER)["Röd"]
    assert duk.lage()["drag"] == []


def test_drag_som_borjar_utanfor_och_gar_in_i_en_ruta_ar_ett_vanligt_drag():
    duk = Duk(palett=ruta_vid)
    fore = duk.farg
    x, y = mitt(ruta("Röd"))
    for lage in (penna(0, y), penna(x / 2, y), penna(x, y), penna(x, y, nere=False)):
        duk.mata(lage)
    assert duk.farg == fore
    (drag,) = duk.lage()["drag"]
    assert len(drag["punkter"]) == 3


def test_rutan_angra_tar_bort_senaste_draget():
    duk = Duk(palett=ruta_vid)
    for lage in (penna(0, 500), penna(50, 500), penna(50, 500, nere=False)):
        duk.mata(lage)
    x, y = mitt(ruta("Ångra"))
    duk.mata(penna(x, y))
    duk.mata(penna(x, y, nere=False))
    assert duk.lage()["drag"] == []


def test_tjockare_och_tunnare_andrar_bredden():
    duk = Duk(palett=ruta_vid)
    fore = duk.bredd
    for namn in ("Tjockare", "Tjockare", "Tunnare"):
        x, y = mitt(ruta(namn))
        duk.mata(penna(x, y))
        duk.mata(penna(x, y, nere=False))
    assert duk.bredd > fore


def test_rutan_sudd_gor_spetsen_till_sudd_tills_en_farg_valjs():
    duk = Duk(palett=ruta_vid)
    for lage in (penna(-100, 500), penna(100, 500), penna(100, 500, nere=False)):
        duk.mata(lage)
    x, y = mitt(ruta("Sudd"))
    duk.mata(penna(x, y))
    duk.mata(penna(x, y, nere=False))
    for lage in (penna(0, 400), penna(0, 600), penna(0, 600, nere=False)):
        duk.mata(lage)
    assert duk.lage()["drag"] == []
    x, y = mitt(ruta("Blå"))
    duk.mata(penna(x, y))
    duk.mata(penna(x, y, nere=False))
    for lage in (penna(0, 400), penna(0, 600), penna(0, 600, nere=False)):
        duk.mata(lage)
    assert [d["farg"] for d in duk.lage()["drag"]] == [dict(FARGER)["Blå"]]


def test_val_ar_ett_varde():
    assert Val("farg", "Röd", "#d62828") == Val("farg", "Röd", "#d62828")

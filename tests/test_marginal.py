"""Riddle i PDF:er. Fångar svar som skriver över texten, i verktygsfältet eller med fel avbildning."""
import io

import pytest
from PIL import Image, ImageDraw

from remarkable_mcp.marginal import (KANT, SKARM_PUNKTER, hitta_marken, kalibrera_skarm, ledig_yta, markera,
                                     skarmkalibrering, KalibreringMisslyckades)
from remarkable_mcp.penna import Kalibrering
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.riddle import SYSTEM_PDF, Riddle, Vakt, valj_bok

MITT = BREDD / 2


def oppen_vakt():
    vakt = Vakt()
    vakt.bok(True)
    return vakt


def sida(*block):
    """En sida med svarta block i bildpunkter, som stycken text."""
    bild = Image.new("L", (BREDD, HOJD), 255)
    rita = ImageDraw.Draw(bild)
    for ruta in block:
        rita.rectangle(ruta, fill=0)
    return bild


def svart_under(bild, x, y, bredd, hojd):
    return bild.crop((round(x + MITT), round(y), round(x + MITT + bredd), round(y + hojd))).getextrema()[0] < 128


def test_svaret_hamnar_mellan_fragan_och_nasta_stycke():
    bild = sida((100, 200, 1300, 600), (100, 1000, 1300, 1800))
    x, y, bredd = ledig_yta(bild, (-200, 620, 200, 700), lambda b: 150)
    assert 700 <= y and y + 150 <= 1000
    assert not svart_under(bild, x, y, bredd, 150)


def test_full_bredd_saknas_och_svaret_tar_marginalen():
    bild = sida((100, 0, 1000, HOJD))
    x, y, bredd = ledig_yta(bild, (-200, 620, 200, 700), lambda b: 300 if b >= 200 else 10 ** 6)
    assert x + MITT >= 1000 and bredd >= 200
    assert not svart_under(bild, x, y, bredd, 300)


def test_full_sida_ger_ingen_plats():
    assert ledig_yta(sida((0, 0, BREDD, HOJD)), (-200, 620, 200, 700), lambda b: 150) is None


def test_svaret_ror_aldrig_verktygsfaltet():
    x, _, _ = ledig_yta(sida(), (-600, 620, -500, 700), lambda b: 150)
    assert x + MITT >= KANT


def test_svaret_skriver_inte_over_fragan():
    bild = sida()
    fraga = (-300, 800, 300, 900)
    x, y, bredd = ledig_yta(bild, fraga, lambda b: 200)
    assert y >= fraga[3] or y + 200 <= fraga[1]


def test_fragan_ringas_in_i_rott():
    ut = markera(sida(), [[(0, 500), (100, 520)]]).convert("RGB")
    assert (255, 0, 0) in {farg for _, farg in ut.getcolors(1 << 24)}
    assert ut.getpixel((10, 10)) == (255, 255, 255)


def plus(rita, x, y):
    rita.line((x + MITT - 12, y, x + MITT + 12, y), fill=0, width=3)
    rita.line((x + MITT, y - 12, x + MITT, y + 12), fill=0, width=3)


def test_marken_hittas_som_skillnad_mot_bilden_fore():
    fore = sida((100, 100, 1300, 300))
    efter = fore.copy()
    punkter = [(-400, 500), (400, 500), (-400, 1500), (400, 1500)]
    for x, y in punkter:
        plus(ImageDraw.Draw(efter), x, y)
    hittade = sorted(hitta_marken(fore, efter))
    assert len(hittade) == 4
    assert all(abs(a - c) <= 2 and abs(b - d) <= 2 for (a, b), (c, d) in zip(hittade, sorted(punkter)))


def test_inga_marken_pekar_pa_verktyget():
    with pytest.raises(KalibreringMisslyckades, match="pennan"):
        hitta_marken(sida(), sida())


def test_fel_antal_marken_avvisas():
    fore = sida()
    efter = fore.copy()
    plus(ImageDraw.Draw(efter), 0, 500)
    with pytest.raises(KalibreringMisslyckades):
        hitta_marken(fore, efter)


@pytest.mark.parametrize("ordning", [(0, 1, 2, 3), (3, 2, 1, 0), (1, 0, 3, 2)])
def test_skarmkalibrering_klarar_spegling_och_ordning(ordning):
    sann = Kalibrering(xx=-6.8, x0=4800, yy=7.1, y0=-120)
    skarm = [sann.fran_enhet(*p) for p in SKARM_PUNKTER]
    kalibrering = skarmkalibrering(SKARM_PUNKTER, [skarm[i] for i in ordning])
    for p in SKARM_PUNKTER:
        x, y = kalibrering.fran_enhet(*p)
        sx, sy = sann.fran_enhet(*p)
        assert abs(x - sx) < 1 and abs(y - sy) < 1


def test_skarmkalibrering_avvisar_marken_som_inte_stammer():
    skarm = [(-300, 300), (300, 300), (-300, 1500), (100, 900)]
    with pytest.raises(KalibreringMisslyckades):
        skarmkalibrering(SKARM_PUNKTER, skarm)


def test_pdf_valjs_med_namn():
    lista = [{"id": "a", "namn": "Riddle"}, {"id": "b", "namn": "Albanien i lager"}]
    assert valj_bok(lista, "Albanien i lager") == "b"


class Platta:
    def oppet_dokument(self):
        return "pdf"

    def orientering(self):
        return "Portrait"


def _png(bild):
    ut = io.BytesIO()
    bild.save(ut, format="PNG")
    return ut.getvalue()


def test_pdf_fragan_far_skarmen_och_svaret_hamnar_pa_tom_yta():
    skarm = sida((100, 150, 1300, 650), (100, 1100, 1300, 1800))
    bilder: list = []
    skrivna: list = []
    riddle = Riddle(Platta(), "pdf", Kalibrering(), lambda png, historik: bilder.append(png) or "Det är Berat.",
                    lambda drag, avbryt: skrivna.extend(drag) or True, lambda drag: None,
                    skarm=lambda: _png(skarm))
    vakt = oppen_vakt()
    fraga = [[Kalibrering().till_enhet(-200, 700), Kalibrering().till_enhet(200, 720)]]
    assert riddle.svara(fraga, vakt, lambda: False) == "skrivet"
    sett = Image.open(io.BytesIO(bilder[0])).convert("RGB")
    assert (255, 0, 0) in {farg for _, farg in sett.getcolors(1 << 24)}
    punkter = [Kalibrering().fran_enhet(*p) for d in skrivna for p in d]
    assert punkter and all(720 < y < 1100 and x + MITT >= KANT for x, y in punkter)


def test_kort_svar_far_plats_i_en_smal_lucka():
    """Mätt 7/11: på guidens sidor var luckorna 80 till 190 bildpunkter höga."""
    skarm = sida((100, 150, 1300, 650), (100, 830, 1300, 1800))
    skrivna: list = []
    riddle = Riddle(Platta(), "pdf", Kalibrering(), lambda png, historik: "Det är Berat.",
                    lambda drag, avbryt: skrivna.extend(drag) or True, lambda drag: None,
                    skarm=lambda: _png(skarm))
    fraga = [[Kalibrering().till_enhet(-200, 700), Kalibrering().till_enhet(200, 720)]]
    assert riddle.svara(fraga, oppen_vakt(), lambda: False) == "skrivet"
    punkter = [Kalibrering().fran_enhet(*p) for d in skrivna for p in d]
    assert all(732 < y < 830 for _, y in punkter)


def test_pdf_svaret_ska_vara_kort():
    assert "högst 15 ord" in SYSTEM_PDF


def test_pdf_utan_plats_ger_reserv():
    reserv: list = []
    riddle = Riddle(Platta(), "pdf", Kalibrering(), lambda png, historik: "Det är Berat.",
                    lambda drag, avbryt: True, lambda drag: reserv.append(drag),
                    skarm=lambda: _png(sida((0, 0, BREDD, HOJD))))
    fraga = [[Kalibrering().till_enhet(-200, 700), Kalibrering().till_enhet(200, 720)]]
    assert riddle.svara(fraga, oppen_vakt(), lambda: False) == "reserv"
    assert reserv




def test_skarmkalibreringen_ritar_kryss_och_sparar(tmp_path):
    sann = Kalibrering(xx=6.8, x0=4800, yy=7.0, y0=50)
    fore = sida((100, 1650, 1300, 1720))  # Text som kryssen inte rör. Svart bläck på svart text syns inte.
    efter = fore.copy()
    for p in SKARM_PUNKTER:
        plus(ImageDraw.Draw(efter), *sann.fran_enhet(*p))
    bilder = iter([_png(fore), _png(efter)])
    spelat: list = []
    kalibrering = kalibrera_skarm(lambda: next(bilder), lambda: "Portrait", spelat.append, tmp_path / "skarm.json",
                                  vanta=lambda s: None)
    assert spelat == [SKARM_PUNKTER]
    assert (tmp_path / "skarm.json").exists()
    for p in SKARM_PUNKTER:
        x, y = kalibrering.fran_enhet(*p)
        sx, sy = sann.fran_enhet(*p)
        assert abs(x - sx) < 3 and abs(y - sy) < 3


def test_skarmkalibreringen_kraver_uppratt_platta(tmp_path):
    spelat: list = []
    with pytest.raises(KalibreringMisslyckades):
        kalibrera_skarm(lambda: _png(sida()), lambda: "InvertedPortrait", spelat.append, tmp_path / "skarm.json",
                        vanta=lambda s: None)
    assert spelat == []

"""Rendering. Fångar att raderat bläck syns, att streck hamnar fel eller att sidan klipps."""
import dataclasses
import io

import pytest
from PIL import Image, ImageOps
from rmscene import CrdtId
from rmscene import scene_items as si

from rm_fabrik import Lager, linje, rm_fil
from remarkable_mcp.rendering import Bakgrund, OlasbarSida, farg, las_streck, rendera

MITTEN_X = 702  # plattans x=0 ligger mitt på den 1404 breda sidan


def bild(data: bytes) -> Image.Image:
    return Image.open(io.BytesIO(rendera(data).png)).convert("L")


def bestruket(img: Image.Image):
    return ImageOps.invert(img).getbbox()


def test_streck_hamnar_dar_det_skrevs_pa_sidan():
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100)])))
    assert img.size == (1404, 1872)
    assert img.getpixel((MITTEN_X + 50, 100)) < 80
    assert img.getpixel((MITTEN_X + 50, 300)) == 255


def test_alla_lager_ritas():
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100)]), Lager([linje(0, 600, 100, 600)])))
    assert img.getpixel((MITTEN_X + 50, 100)) < 80
    assert img.getpixel((MITTEN_X + 50, 600)) < 80


def test_raderat_bläck_syns_inte():
    resultat = rendera(rm_fil(Lager([linje(0, 100, 100, 100)], raderade=3)))
    assert resultat.streck == 1


def test_dolt_lager_ritas_inte():
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100)], synligt=False), Lager([linje(0, 600, 100, 600)])))
    assert img.getpixel((MITTEN_X + 50, 100)) == 255
    assert img.getpixel((MITTEN_X + 50, 600)) < 80


@pytest.mark.parametrize("verktyg", [si.Pen.ERASER, si.Pen.ERASER_AREA])
def test_suddgummi_ritar_inget(verktyg):
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100, verktyg), linje(0, 600, 100, 600)])))
    assert img.getpixel((MITTEN_X + 50, 100)) == 255
    assert img.getpixel((MITTEN_X + 50, 600)) < 80


def test_overstrykning_ar_ljus_sa_handstilen_under_syns():
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100, si.Pen.HIGHLIGHTER_1)])))
    assert 150 < img.getpixel((MITTEN_X + 50, 100)) < 255


def test_overstrykning_ritas_under_bläcket():
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100), linje(0, 100, 100, 100, si.Pen.HIGHLIGHTER_1)])))
    assert img.getpixel((MITTEN_X + 50, 100)) < 80


def test_vit_penna_ritar_vitt_ovanpa():
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100), linje(0, 100, 100, 100, farg=si.PenColor.WHITE, bredd=40)])))
    assert img.getpixel((MITTEN_X + 50, 100)) > 200


def test_streck_utanfor_sidan_klipps_inte_bort():
    img = bild(rm_fil(Lager([linje(800, 100, 900, 100)])))
    assert img.width > 1404
    assert bestruket(img) is not None


def test_ankare_flyttar_lagret_i_sidled():
    img = bild(rm_fil(Lager([linje(0, 100, 100, 100)], ankare_x=200.0)))
    assert img.getpixel((MITTEN_X + 250, 100)) < 80
    assert img.getpixel((MITTEN_X + 50, 100)) == 255


def test_lager_ankrat_i_text_hamnar_under_texten():
    utan = bestruket(bild(rm_fil(Lager([linje(0, 10, 100, 10)]), text="Rad ett\nRad tva")))
    med = bestruket(bild(rm_fil(Lager([linje(0, 10, 100, 10)], ankare_x=0.0, ankare_id=CrdtId(1, 24)),
                                text="Rad ett\nRad tva")))
    assert med[1] > utan[1] + 200


def test_lang_sida_skalas_ner_utan_att_tappa_proportioner():
    resultat = bild(rm_fil(Lager([linje(0, 4000, 100, 4000)])))
    assert max(resultat.size) == 2000
    assert abs(resultat.width / resultat.height - 1404 / 4040) < 0.01


def test_skriven_text_foljer_med():
    assert rendera(rm_fil(text="Köp mjölk\nRing Ola")).text == "Köp mjölk\nRing Ola"


def test_tom_fil_ar_tom_sida():
    resultat = rendera(b"")
    assert resultat.tom and resultat.streck == 0 and resultat.text == ""


def test_sida_utan_streck_och_text_ar_tom():
    assert rendera(rm_fil(Lager([], raderade=2))).tom


def test_sida_med_bara_text_ar_inte_tom():
    assert not rendera(rm_fil(text="Hej")).tom


def test_trasig_fil_ger_begripligt_fel():
    with pytest.raises(OlasbarSida):
        rendera(b"det har ar inte en rm-fil")


def rgb(data: bytes, bakgrund=None) -> Image.Image:
    return Image.open(io.BytesIO(rendera(data, bakgrund).png)).convert("RGB")


@pytest.mark.parametrize("penfarg, vantad", [(si.PenColor.RED, (179, 62, 57)), (si.PenColor.BLUE, (78, 105, 201)),
                                             (si.PenColor.GRAY, (144, 144, 144)), (si.PenColor.CYAN, (139, 208, 229))])
def test_streck_behaller_sin_farg(penfarg, vantad):
    img = rgb(rm_fil(Lager([linje(0, 100, 100, 100, farg=penfarg)])))
    assert img.getpixel((MITTEN_X + 50, 100)) == vantad


def test_fargad_overstrykning_tonas_mot_vitt():
    img = rgb(rm_fil(Lager([linje(0, 100, 100, 100, si.Pen.HIGHLIGHTER_1, farg=si.PenColor.YELLOW)])))
    r, g, b = img.getpixel((MITTEN_X + 50, 100))
    assert r > 240 and g > 240 and 100 < b < 180


def test_overstrykning_doljer_inte_blacket_under():
    img = rgb(rm_fil(Lager([linje(0, 100, 100, 100), linje(0, 100, 100, 100, si.Pen.HIGHLIGHTER_1,
                                                           farg=si.PenColor.YELLOW, bredd=80)])))
    assert img.getpixel((MITTEN_X + 50, 100)) == (0, 0, 0)


def test_egen_rgba_gar_fore_paletten():
    assert farg(dataclasses.replace(linje(0, 100, 100, 100), color_rgba=(10, 20, 30, 255))) == (10, 20, 30)


def test_svart_overstrykning_blir_ljusgra():
    assert farg(linje(0, 0, 1, 1, si.Pen.SHADER)) == (215, 215, 215)


def test_bakgrund_visas_under_strecken():
    bakgrund = Bakgrund(Image.new("RGB", (1324, 1872), (200, 200, 200)), 1324, 1872)
    img = rgb(rm_fil(Lager([linje(0, 100, 100, 100)])), bakgrund)
    assert img.size == (1404, 1872)
    assert img.getpixel((10, 500)) == (255, 255, 255)
    assert img.getpixel((60, 500)) == (200, 200, 200)
    assert img.getpixel((MITTEN_X + 50, 100)) == (0, 0, 0)


def test_tom_sida_med_bakgrund_ar_inte_tom():
    assert not rendera(b"", Bakgrund(Image.new("RGB", (100, 100)), 100, 100)).tom


def test_bakgrund_fyller_sin_yta_i_rm_enheter():
    bakgrund = Bakgrund(Image.new("RGB", (100, 100), (200, 200, 200)), 2000, 4000)
    img = rgb(rm_fil(Lager([linje(0, 1900, 900, 1900, bredd=80)])), bakgrund)
    assert img.size == (1000, 2000)
    assert img.getpixel((5, 5)) == (200, 200, 200)
    assert img.getpixel((900, 950)) == (0, 0, 0)


def test_las_streck_ger_skrivordning():
    text, streck = las_streck(rm_fil(Lager([linje(0, 1, 9, 1), linje(0, 2, 9, 2)]), text="Hej"))
    assert text.strip() == "Hej"
    assert [s.punkter[0].y for s in streck] == [1, 2]

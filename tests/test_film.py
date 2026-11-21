"""Filmen. Fångar fel antal rutor, bläck som saknas i sista rutan, udda mått till ffmpeg och tyst fel när ffmpeg saknas."""
import types

import pytest
from PIL import Image, ImageChops
from rmscene import scene_items as si

from rm_fabrik import Lager, linje, rm_fil
from remarkable_mcp.film import SKALA, FfmpegSaknas, FilmFel, TomSida, bildrutor, som_gif, som_mp4
from remarkable_mcp.rendering import BREDD, HOJD, las_streck

B, H = round(BREDD * SKALA), round(HOJD * SKALA)


def streck(*linjer):
    return las_streck(rm_fil(Lager(list(linjer))))[1]


def black(bild):
    return bild.width * bild.height - bild.convert("L").histogram()[255]


def plats(x, y):
    """Bildpunkten för en plats på sidan. Sidans x går från mitten."""
    return round((x + BREDD / 2) * SKALA), round(y * SKALA)


def ton(bild, x, y):
    return bild.convert("L").getpixel(plats(x, y))


def falsk_ffmpeg(kod=0):
    anrop = {}

    def kor(kommando, **flaggor):
        anrop["kommando"] = kommando
        anrop["data"] = flaggor["stdin"].read()
        return types.SimpleNamespace(returncode=kod, stderr=b"trasig indata")
    return kor, anrop


def test_ratt_antal_rutor_i_halv_storlek():
    rutor = list(bildrutor(streck(linje(0, 100, 400, 100)), 7))
    assert len(rutor) == 7 and all(r.size == (B, H) and r.mode == "RGB" for r in rutor)


def test_blacket_vaxer_fran_forsta_till_sista_rutan():
    mangd = [black(r) for r in bildrutor(streck(linje(0, 100, 400, 100), linje(0, 300, 400, 300)), 8)]
    assert 0 < mangd[0] < mangd[-1] and mangd == sorted(mangd)


def test_sista_rutan_har_allt_black():
    s = streck(linje(0, 100, 400, 100), linje(-300, 900, 300, 1500), linje(50, 50, 50, 50))
    sista = list(bildrutor(s, 9))[-1]
    hel = next(bildrutor(s, 1))
    assert ImageChops.difference(sista, hel).getbbox() is None
    assert ton(sista, 0, 1200) < 128 and ton(sista, 200, 100) < 128 and ton(sista, 50, 50) < 128


def test_halvvags_ar_strecket_ritat_till_mitten():
    halv = next(bildrutor(streck(linje(0, 100, 400, 100)), 2))
    assert ton(halv, 100, 100) < 128 and ton(halv, 300, 100) == 255


def test_strecken_kommer_i_skrivordning():
    forsta = next(bildrutor(streck(linje(0, 100, 400, 100), linje(0, 300, 400, 300)), 2))
    assert ton(forsta, 200, 100) < 128 and ton(forsta, 200, 300) == 255


def test_strecket_far_sin_farg():
    ruta = next(bildrutor(streck(linje(0, 100, 400, 100, farg=si.PenColor.RED, bredd=40)), 1))
    assert ruta.getpixel(plats(200, 100)) == (179, 62, 57)


@pytest.mark.parametrize("gor", [lambda fil: list(bildrutor([], 5)), lambda fil: som_gif([], fil),
                                 lambda fil: som_mp4([], fil, kor=None)])
def test_tom_sida_ger_fel(tmp_path, gor):
    with pytest.raises(TomSida, match="tom"):
        gor(tmp_path / "x")
    assert not (tmp_path / "x").exists()


def test_gif_gar_att_oppna_och_har_alla_rutor(tmp_path):
    fil = tmp_path / "sida.gif"
    som_gif(streck(linje(0, 100, 600, 100), linje(0, 300, 600, 300)), fil, sekunder=2, fps=5)
    with Image.open(fil) as gif:
        assert gif.format == "GIF" and gif.n_frames == 10 and gif.size == (B, H)


def test_ffmpeg_far_ratt_matt_bildfrekvens_och_alla_rutor(tmp_path):
    kor, anrop = falsk_ffmpeg()
    fil = tmp_path / "sida.mp4"
    som_mp4(streck(linje(0, 100, 400, 100)), fil, sekunder=2, fps=12, kor=kor)
    k = anrop["kommando"]
    assert k[0] == "ffmpeg" and k[-1] == str(fil)
    assert k[k.index("-s") + 1] == f"{B}x{H}" and k[k.index("-r") + 1] == "12"
    assert k.index("-s") < k.index("-i") and k[k.index("-i") + 1] == "-"
    assert k[k.index("-f") + 1] == "rawvideo" and "rgb24" in k[:k.index("-i")] and "yuv420p" in k[k.index("-i"):]
    assert len(anrop["data"]) == B * H * 3 * 24


def test_matten_till_ffmpeg_ar_jamna(tmp_path):
    kor, anrop = falsk_ffmpeg()
    som_mp4(streck(linje(0, 100, 1000, 2001)), tmp_path / "a.mp4", sekunder=1, fps=2, kor=kor)
    k = anrop["kommando"]
    bredd, hojd = map(int, k[k.index("-s") + 1].split("x"))
    assert bredd % 2 == 0 and hojd % 2 == 0 and bredd > B and hojd > H
    assert len(anrop["data"]) == bredd * hojd * 3 * 2


def test_saknad_ffmpeg_ger_svenskt_fel(tmp_path):
    def saknas(*_, **__):
        raise FileNotFoundError("ffmpeg")
    with pytest.raises(FfmpegSaknas, match="ffmpeg"):
        som_mp4(streck(linje(0, 100, 400, 100)), tmp_path / "a.mp4", sekunder=1, fps=2, kor=saknas)


def test_misslyckad_ffmpeg_ger_fel_med_orsaken(tmp_path):
    kor, _ = falsk_ffmpeg(kod=1)
    with pytest.raises(FilmFel, match="trasig indata"):
        som_mp4(streck(linje(0, 100, 400, 100)), tmp_path / "a.mp4", sekunder=1, fps=2, kor=kor)

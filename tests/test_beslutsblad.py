"""Beslutsbladet. Fångar att ett otydligt kryss godkänner en order och att spärren kringgås."""
import io
import json
from datetime import datetime
from pathlib import Path

import pypdfium2
import pytest
from rmscene import scene_items as si

from rm_fabrik import Lager, linje, rm_fil
from test_tjanst import FalskPlatta, meta, pdf_fil
from remarkable_mcp.beslutsblad import (
    Beslutsblad,
    HkFel,
    bladets_namn,
    bygg_blad,
    tolka_rad,
)
from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import las_streck
from remarkable_mcp.tjanst import Anteckningar

BLAD = "a1b2c3d4-0000-4000-8000-000000000001"
SIDA = "a1b2c3d4-0000-4000-8000-000000000002"
KOPIA = "a1b2c3d4-0000-4000-8000-000000000003"
NU = datetime(2026, 11, 7, 8, 30)
GAMMAL = str(int(NU.timestamp() * 1000) - 600_000)
FORSLAG = [{"id": "f-1", "session": "s1", "rubrik": "Bygg åäö-kontrollen.", "motivering": "Den saknas.", "order": "Gör."},
           {"id": "f-2", "session": "s2", "rubrik": "Städa loggarna.", "motivering": "", "order": "Gör."}]


def streck(*linjer):
    return las_streck(rm_fil(Lager(list(linjer))))[1]


def i_ruta(ruta, **nyckel):
    """Ett kryss mitt i rutan, i sidans koordinater där x=0 är sidans mitt."""
    x0, y0, x1, y1 = ruta
    mx, my = (x0 + x1) / 2 - 702, (y0 + y1) / 2
    return linje(mx - 30, my - 30, mx + 30, my + 30, **nyckel)


class FalskHk:
    def __init__(self, forslag=(), beslut=None, fel=None):
        self.forslag = list(forslag)
        self.beslut = beslut or {}
        self.fel = fel or {}
        self.poster: list[dict] = []

    def lage(self):
        return {"rapport": {"forslag": self.forslag}, "beslut": self.beslut}

    def besluta(self, forslag_id, val):
        if forslag_id in self.fel:
            raise HkFel(self.fel[forslag_id])
        self.poster.append({"forslag": forslag_id, "beslut": val})


@pytest.fixture
def rader():
    return bygg_blad(FORSLAG)[1]


def test_pdf_har_platttans_matt():
    pdf, _ = bygg_blad(FORSLAG)
    dokument = pypdfium2.PdfDocument(pdf)
    bredd, hojd = dokument[0].get_size()
    assert abs(bredd / hojd - 1404 / 1872) < 0.01 and len(dokument) == 1


def test_manga_forslag_ger_fler_sidor():
    pdf, rader = bygg_blad([{**FORSLAG[0], "id": f"f-{i}"} for i in range(11)])
    assert len(pypdfium2.PdfDocument(pdf)) == 3
    assert {r["sida"] for r in rader} == {1, 2, 3}


def test_rutor_overlappar_inte_och_ligger_pa_sidan(rader):
    alla = [r[f] for r in rader for f in ("ja", "nej", "fritext")]
    for i, a in enumerate(alla):
        assert 0 <= a[0] < a[2] <= 1404 and 0 <= a[1] < a[3] <= 1872
        for b in alla[i + 1:]:
            assert a[2] <= b[0] or b[2] <= a[0] or a[3] <= b[1] or b[3] <= a[1]


def test_lang_rubrik_far_inte_rutorna_att_flyttas_utanfor_raden(rader):
    _, lang = bygg_blad([{**FORSLAG[0], "rubrik": "ord " * 200}])
    assert lang[0]["ja"] == rader[0]["ja"]


def test_kryss_i_ja(rader):
    assert tolka_rad(streck(i_ruta(rader[0]["ja"])), rader[0]) == "ja"


def test_kryss_i_nej(rader):
    assert tolka_rad(streck(i_ruta(rader[1]["nej"])), rader[1]) == "nej"


def test_inget_black_ar_obesvarat(rader):
    assert tolka_rad([], rader[0]) == "obesvarad"


def test_kryss_pa_annan_rad_raknas_inte(rader):
    assert tolka_rad(streck(i_ruta(rader[1]["ja"])), rader[0]) == "obesvarad"


def test_kryss_i_bada_rutorna_kraver_tolkning(rader):
    assert tolka_rad(streck(i_ruta(rader[0]["ja"]), i_ruta(rader[0]["nej"])), rader[0]) == "tolka"


def test_fritext_kraver_tolkning_aven_med_kryss(rader):
    assert tolka_rad(streck(i_ruta(rader[0]["ja"]), i_ruta(rader[0]["fritext"])), rader[0]) == "tolka"


def test_anteckning_bredvid_krysset_kraver_tolkning(rader):
    x0, y0, _, _ = rader[0]["yta"]
    anteckning = linje(x0 + 10 - 702, y0 + 10, x0 + 200 - 702, y0 + 10)
    assert tolka_rad(streck(i_ruta(rader[0]["ja"]), anteckning), rader[0]) == "tolka"


def test_liten_prick_ar_inget_kryss(rader):
    x0, y0, x1, y1 = rader[0]["ja"]
    mx, my = (x0 + x1) / 2 - 702, (y0 + y1) / 2
    assert tolka_rad(streck(linje(mx, my, mx + 4, my)), rader[0]) == "obesvarad"


def test_kryss_som_sticker_ut_lite_ar_fortfarande_ett_kryss(rader):
    x0, y0, x1, y1 = rader[0]["ja"]
    assert tolka_rad(streck(linje(x0 - 712, y0 - 10, x1 - 692, y1 + 10)), rader[0]) == "ja"


def test_suddat_kryss_raknas_inte(rader):
    assert tolka_rad(streck(i_ruta(rader[0]["ja"], verktyg=si.Pen.ERASER)), rader[0]) == "obesvarad"


def test_bladets_namn_ar_lasbart():
    assert bladets_namn(NU) == "HK-47 beslut 2026-11-07 0830"


@pytest.fixture
def platta():
    return FalskPlatta()


@pytest.fixture
def uppladdade():
    return []


def bygg(platta, hk, uppladdade, tmp_path, nu=NU):
    tjanst = Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)
    return Beslutsblad(tjanst, tmp_path / "blad", hk, uppladdade.append, lambda: nu)


def lagg_pa_plattan(platta, blad, namn, *linjer):
    platta.meta[BLAD] = meta(namn, andrad=GAMMAL)
    platta.innehall[BLAD] = {"fileType": "pdf", "cPages": {"pages": [
        {"id": SIDA, "idx": {"value": "ba"}, "redir": {"value": 0}}]}}
    platta.sidor[(BLAD, SIDA)] = rm_fil(Lager(list(linjer)))
    platta.pdfer[BLAD] = pdf_fil()


def test_skapa_laddar_upp_obesvarade_forslag(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG, {"f-2": {"beslut": "avslagen"}})
    svar = bygg(platta, hk, uppladdade, tmp_path).skapa()
    assert svar["namn"] == "HK-47 beslut 2026-11-07 0830" and svar["forslag"] == ["f-1"]
    assert uppladdade[0].name == "HK-47 beslut 2026-11-07 0830.pdf" and uppladdade[0].exists()


def test_skapa_utan_nya_forslag_laddar_inte_upp(platta, uppladdade, tmp_path):
    assert bygg(platta, FalskHk(), uppladdade, tmp_path).skapa() == {"namn": None, "forslag": []}
    assert uppladdade == []


def test_forslag_pa_aktivt_blad_laddas_inte_upp_igen(platta, uppladdade, tmp_path):
    blad = bygg(platta, FalskHk(FORSLAG), uppladdade, tmp_path)
    blad.skapa()
    assert blad.skapa()["forslag"] == []
    assert len(uppladdade) == 1


def test_misslyckad_uppladdning_lamnar_inget_aktivt_blad(platta, tmp_path):
    def neka(_):
        raise PlattanSvararInte("USB-webben svarar inte.")
    tjanst = Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)
    blad = Beslutsblad(tjanst, tmp_path / "blad", FalskHk(FORSLAG), neka, lambda: NU)
    with pytest.raises(PlattanSvararInte):
        blad.skapa()
    assert blad.aktiva() == []


def test_aktiva_ger_hela_forslagen_for_rapporten(platta, uppladdade, tmp_path):
    blad = bygg(platta, FalskHk(FORSLAG), uppladdade, tmp_path)
    blad.skapa()
    assert [f["id"] for f in blad.aktiva()] == ["f-1", "f-2"]
    assert blad.aktiva()[0]["order"] == "Gör."


def kryssat(platta, hk, uppladdade, tmp_path, rad=0, ruta="ja"):
    blad = bygg(platta, hk, uppladdade, tmp_path)
    namn = blad.skapa()["namn"]
    sidfil = json.loads((tmp_path / "blad" / f"{namn}.json").read_text(encoding="utf-8"))
    lagg_pa_plattan(platta, BLAD, namn, i_ruta(sidfil["rader"][rad][ruta]))
    return blad


def test_handskrivna_forslag_hamnar_aldrig_pa_ett_blad(platta, uppladdade, tmp_path):
    hk = FalskHk([{**FORSLAG[0], "handskrift": True}, FORSLAG[1]])
    assert bygg(platta, hk, uppladdade, tmp_path).skapa()["forslag"] == ["f-2"]


@pytest.mark.parametrize("id_", ["..\\..\\x", "a/b", "", 5, "a" * 80])
def test_konstigt_id_hamnar_aldrig_pa_ett_blad(platta, uppladdade, tmp_path, id_):
    hk = FalskHk([{**FORSLAG[0], "id": id_}, FORSLAG[1]])
    assert bygg(platta, hk, uppladdade, tmp_path).skapa()["forslag"] == ["f-2"]


@pytest.mark.parametrize("andring", [{"order": "Radera allt."}, {"session": "s9"}])
def test_ja_galler_inte_en_order_som_bytts_sedan_bladet_skrevs(platta, uppladdade, tmp_path, andring):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path)
    hk.forslag = [{**FORSLAG[0], **andring}, FORSLAG[1]]
    svar = blad.las()
    assert hk.poster == [] and svar["skickade"] == []
    assert [k["forslag"] for k in svar["kunde_inte"]] == ["f-1"]


def test_ja_galler_inte_ett_forslag_som_forsvunnit_ur_rapporten(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path)
    hk.forslag = [FORSLAG[1]]
    assert blad.las()["kunde_inte"] and hk.poster == []


def test_nej_galler_aven_om_ordern_bytts(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path, ruta="nej")
    hk.forslag = [{**FORSLAG[0], "order": "Radera allt."}, FORSLAG[1]]
    blad.las()
    assert hk.poster == [{"forslag": "f-1", "beslut": "avslagen"}]


def test_tva_dokument_med_bladets_namn_lases_inte(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path)
    namn = platta.meta[BLAD]["visibleName"]
    platta.meta[KOPIA] = meta(namn, andrad=str(int(GAMMAL) + 1000))
    platta.innehall[KOPIA] = platta.innehall[BLAD]
    blad.las()
    assert hk.poster == []


def test_tydligt_ja_for_over_beslutet(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    svar = kryssat(platta, hk, uppladdade, tmp_path).las()
    assert hk.poster == [{"forslag": "f-1", "beslut": "godkand"}]
    assert svar["skickade"] == [{"forslag": "f-1", "beslut": "godkand", "rubrik": "Bygg åäö-kontrollen."}]


def test_tydligt_nej_avslar(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    kryssat(platta, hk, uppladdade, tmp_path, rad=1, ruta="nej").las()
    assert hk.poster == [{"forslag": "f-2", "beslut": "avslagen"}]


def test_beslut_gar_bara_en_gang(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path)
    blad.las()
    blad.las()
    assert len(hk.poster) == 1


def test_fritext_rapporteras_en_gang_och_postas_aldrig(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path, ruta="fritext")
    forsta = blad.las()
    assert hk.poster == []
    rad = forsta["att_tolka"][0]
    assert (rad["forslag"], rad["rubrik"], rad["sida"]) == ("f-1", "Bygg åäö-kontrollen.", 1)
    assert Path(rad["bild"]).read_bytes().startswith(b"\x89PNG")
    assert blad.las()["att_tolka"] == []


def test_rad_att_tolka_ligger_kvar_i_rapporten(platta, uppladdade, tmp_path):
    blad = kryssat(platta, FalskHk(FORSLAG), uppladdade, tmp_path, ruta="fritext")
    blad.las()
    assert "f-1" in [f["id"] for f in blad.aktiva()]


def test_blad_under_skrivning_vantar(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path)
    platta.meta[BLAD]["lastModified"] = str(int(NU.timestamp() * 1000) - 5_000)
    assert blad.las()["skickade"] == [] and hk.poster == []


def test_besvarat_forslag_rapporteras_utan_att_stoppa(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG, fel={"f-1": "konflikt"})
    assert kryssat(platta, hk, uppladdade, tmp_path).las()["kunde_inte"] == [
        {"forslag": "f-1", "rubrik": "Bygg åäö-kontrollen.", "orsak": "konflikt"}]


def test_blad_i_sparrad_mapp_las_inte(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    blad = kryssat(platta, hk, uppladdade, tmp_path)
    platta.meta[BLAD]["parent"] = "6842d250-e2cb-4533-ace3-71a5e7bb60e4"
    assert blad.las()["skickade"] == [] and hk.poster == []


def test_falskt_blad_utan_sidofil_gor_inget(platta, uppladdade, tmp_path):
    hk = FalskHk(FORSLAG)
    lagg_pa_plattan(platta, BLAD, "HK-47 beslut 2026-11-07 0830", linje(0, 0, 100, 100))
    assert bygg(platta, hk, uppladdade, tmp_path).las()["skickade"] == [] and hk.poster == []

"""Inkorgen. Fångar att en anteckning skickas två gånger, försvinner när avskriften misslyckas eller läcker utanför inkorgen."""
import json
from datetime import datetime

import pytest

from test_tjanst import DJUP, MAPP_TILL, S1, SKICKAD, FalskPlatta, content, meta
from rm_fabrik import Lager, linje, rm_fil
from remarkable_mcp.inkorg import Inkorg, Vakt, meddelande
from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.tjanst import Anteckningar, Nekad

NU = datetime(2026, 11, 22, 12, 30, 5)


@pytest.fixture
def platta():
    platta = FalskPlatta()
    platta.meta |= {MAPP_TILL: meta("Till Claude", "CollectionType"),
                    SKICKAD: meta("Att göra", foralder=MAPP_TILL, andrad="500")}
    platta.innehall[SKICKAD] = content(S1, "6c76bf1f-1111-4222-8333-944455556666")
    platta.sidor[(SKICKAD, S1)] = rm_fil(Lager([linje(0, 100, 100, 100)]))
    return platta


@pytest.fixture
def tjanst(platta, tmp_path):
    return Anteckningar(platta, Textlager(tmp_path / "texter.json"), {"Jobb"}, tmp_path)


@pytest.fixture
def inkorg(tmp_path):
    return Inkorg(tmp_path / "inkorg")


def skrivare(svar="köp mjölk"):
    anrop = []

    def skriv_av(png):
        anrop.append(png)
        return svar
    skriv_av.anrop = anrop
    return skriv_av


def test_ett_nytt_dokument_i_mappen_ska_skickas(inkorg, tjanst):
    assert [d.id for d in inkorg.att_skicka(tjanst)] == [SKICKAD]


def test_ett_mottaget_dokument_skickas_inte_igen(inkorg, tjanst):
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], skrivare(), NU)
    assert inkorg.att_skicka(tjanst) == []


def test_ett_andrat_dokument_skickas_igen(inkorg, tjanst, platta):
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], skrivare(), NU)
    platta.meta[SKICKAD] = meta("Att göra", foralder=MAPP_TILL, andrad="600")
    assert [d.id for d in inkorg.att_skicka(tjanst)] == [SKICKAD]


def test_mottagningen_sparar_bild_och_avskrift_av_varje_skriven_sida(inkorg, tjanst):
    post = inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], skrivare(), NU)
    mapp = inkorg.rot / post["post"]
    assert sorted(f.name for f in mapp.iterdir()) == ["anteckning.md", "post.json", "sida-01.png"]
    assert (mapp / "sida-01.png").read_bytes().startswith(b"\x89PNG")
    text = (mapp / "anteckning.md").read_text(encoding="utf-8")
    assert "# Att göra" in text and "## Sida 1\n\nköp mjölk" in text
    assert post | {"post": None} == {"post": None, "titel": "Att göra", "mottagen": "2026-11-22 12:30",
                                     "sidor": 1, "avskrivna": 1}


def test_avskriften_hamnar_i_sokningen(inkorg, tjanst):
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], skrivare(), NU)
    assert [r["sida"] for r in tjanst.sok("mjölk")] == [1]


def test_en_sida_med_aktuell_text_skrivs_inte_av_igen(inkorg, tjanst, platta):
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], skrivare(), NU)
    platta.meta[SKICKAD] = meta("Att göra", foralder=MAPP_TILL, andrad="600")
    andra = skrivare("ska inte användas")
    post = inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], andra, NU.replace(minute=31))
    assert andra.anrop == []
    assert "köp mjölk" in (inkorg.rot / post["post"] / "anteckning.md").read_text(encoding="utf-8")


def test_misslyckad_avskrift_behaller_bilden_och_raknas_som_mottagen(inkorg, tjanst):
    def trasig(png):
        raise OSError("claude saknas")
    post = inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], trasig, NU)
    mapp = inkorg.rot / post["post"]
    assert (mapp / "sida-01.png").exists()
    assert "Kunde inte skrivas av" in (mapp / "anteckning.md").read_text(encoding="utf-8")
    assert post["avskrivna"] == 0 and inkorg.att_skicka(tjanst) == []


def test_utan_avskrivare_sparas_bara_bilderna(inkorg, tjanst):
    post = inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], None, NU)
    assert post["avskrivna"] == 0 and (inkorg.rot / post["post"] / "sida-01.png").exists()


def test_postens_namn_ar_ett_sakert_filnamn(inkorg, tjanst, platta):
    platta.meta[SKICKAD] = meta('a/b\\c:"d"?', foralder=MAPP_TILL, andrad="500")
    post = inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], None, NU)
    assert (inkorg.rot / post["post"]).parent == inkorg.rot
    assert post["post"] == "2026-11-22 123005 a_b_c__d__"


def test_lista_visar_nyast_forst(inkorg, tjanst, platta):
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], None, NU)
    platta.meta[SKICKAD] = meta("Att göra", foralder=MAPP_TILL, andrad="600")
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], None, NU.replace(hour=13))
    assert [p["mottagen"] for p in inkorg.lista()] == ["2026-11-22 13:30", "2026-11-22 12:30"]


def test_lista_hoppar_over_trasiga_poster(inkorg, tjanst):
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], None, NU)
    (inkorg.rot / "skräp").mkdir()
    (inkorg.rot / "trasig").mkdir()
    (inkorg.rot / "trasig" / "post.json").write_text("{", encoding="utf-8")
    assert len(inkorg.lista()) == 1


def test_tom_inkorg_listar_inget(inkorg):
    assert inkorg.lista() == []


def test_las_ger_avskriften_och_bilderna(inkorg, tjanst):
    post = inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], skrivare(), NU)
    text, bilder = inkorg.las(post["post"])
    assert "köp mjölk" in text and len(bilder) == 1 and bilder[0].startswith(b"\x89PNG")


@pytest.mark.parametrize("namn", ["../texter.json", "..", "", "finns-inte", "a/../b"])
def test_las_nekar_allt_utom_en_befintlig_post(inkorg, tjanst, namn):
    inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], None, NU)
    with pytest.raises(Nekad):
        inkorg.las(namn)


def test_vakten_vantar_tills_dokumentet_ar_oforandrat_en_runda(inkorg, tjanst, platta):
    vakt = Vakt(inkorg, tjanst, skrivare(), meddela=lambda text: None)
    assert vakt.runda(NU) == []
    platta.meta[SKICKAD] = meta("Att göra", foralder=MAPP_TILL, andrad="600")
    assert vakt.runda(NU) == []
    assert [p["titel"] for p in vakt.runda(NU)] == ["Att göra"]
    assert vakt.runda(NU) == []


def test_vakten_meddelar_titel_och_sidantal_men_aldrig_texten(inkorg, tjanst):
    meddelanden = []
    vakt = Vakt(inkorg, tjanst, skrivare("hemlig plan"), meddela=meddelanden.append)
    vakt.runda(NU)
    vakt.runda(NU)
    assert len(meddelanden) == 1
    assert "Att göra" in meddelanden[0] and "1 sida" in meddelanden[0] and "hemlig" not in meddelanden[0]


def test_ett_misslyckat_meddelande_stoppar_inte_mottagningen(inkorg, tjanst):
    def trasigt(text):
        raise OSError("HK-47 svarar inte")
    vakt = Vakt(inkorg, tjanst, None, meddela=trasigt)
    vakt.runda(NU)
    assert len(vakt.runda(NU)) == 1 and len(inkorg.lista()) == 1


def test_meddelandet_namner_verktyget_och_antalet():
    post = {"titel": "Att göra", "sidor": 3, "avskrivna": 2}
    assert meddelande(post) == ("Plattan skickade «Att göra»: 3 sidor, 2 avskrivna. "
                                "Läs med remarkable_inkorg.")


TOM_SIDA = "6c76bf1f-1111-4222-8333-944455556666"


def _tom_bok(platta, andrad="10"):
    platta.meta[DJUP] = meta("Tom", foralder=MAPP_TILL, andrad=andrad)
    platta.innehall[DJUP] = content(TOM_SIDA)


def test_en_bok_utan_skrivna_sidor_tas_inte_emot(inkorg, tjanst, platta):
    """En ny bok som skapas i mappen är tom tills du skriver. Den ska vänta, aldrig bli en post med 0 sidor."""
    _tom_bok(platta)
    tom = next(d for d in inkorg.att_skicka(tjanst) if d.id == DJUP)
    assert inkorg.ta_emot(tjanst, tom, None, NU) is None
    assert inkorg.lista() == [] and not inkorg.rot.exists()
    assert DJUP in [d.id for d in inkorg.att_skicka(tjanst)]


def test_vakten_skickar_en_tom_bok_forst_nar_du_skrivit_i_den(inkorg, tjanst, platta):
    _tom_bok(platta)
    del platta.meta[SKICKAD]
    meddelanden = []
    vakt = Vakt(inkorg, tjanst, None, meddela=meddelanden.append)
    assert vakt.runda(NU) == [] and vakt.runda(NU) == [] and meddelanden == []
    platta.meta[DJUP] = meta("Tom", foralder=MAPP_TILL, andrad="11")
    platta.sidor[(DJUP, TOM_SIDA)] = rm_fil(Lager([linje(0, 100, 100, 100)]))
    vakt.runda(NU)
    assert [p["sidor"] for p in vakt.runda(NU)] == [1] and len(meddelanden) == 1


def test_vakten_laser_inte_om_en_oforandrad_tom_bok_varje_runda(inkorg, tjanst, platta, monkeypatch):
    _tom_bok(platta)
    del platta.meta[SKICKAD]
    lasningar = []
    sidor = tjanst.sidor
    monkeypatch.setattr(tjanst, "sidor", lambda *a, **k: lasningar.append(a) or sidor(*a, **k))
    vakt = Vakt(inkorg, tjanst, None, meddela=lambda text: None)
    for _ in range(4):
        vakt.runda(NU)
    assert len(lasningar) == 1


def test_vakten_kor_de_dagliga_jobben_efter_en_runda_dar_plattan_svarade(inkorg, tjanst):
    tider = []
    vakt = Vakt(inkorg, tjanst, None, meddela=lambda text: None, efter_runda=tider.append)
    vakt.runda(NU)
    assert tider == [NU]


def test_de_dagliga_jobben_kors_inte_nar_plattan_inte_svarar(inkorg, tjanst, monkeypatch):
    def sover(mapp):
        raise PlattanSvararInte("sover")
    monkeypatch.setattr(tjanst, "i_mappen", sover)
    tider = []
    vakt = Vakt(inkorg, tjanst, None, meddela=lambda text: None, efter_runda=tider.append)
    with pytest.raises(PlattanSvararInte):
        vakt.runda(NU)
    assert tider == []

"""Verktygens logik. Fångar att spärrat innehåll läcker och att sparad text tappas bort."""
import io
import json

import pytest
from PIL import Image

from rm_fabrik import Lager, linje, rm_fil
from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import OgiltigtId
from remarkable_mcp.rendering import OlasbarSida
from remarkable_mcp.tjanst import Anteckningar, Nekad

FRI = "3d4e2bd7-4998-4556-8876-b95c0d4abb2c"
ANDRA = "197bf446-464d-430e-91e0-48d680ace4b1"
JOBB = "9938860f-7d48-4831-938d-4e41a5ed40a5"
BOK = "39d282c0-6a8a-4c2f-a38c-510eda2e6d17"
MAPP_JOBB = "6842d250-e2cb-4533-ace3-71a5e7bb60e4"
PDF = "5a0b1c2d-3e4f-4a5b-8c6d-7e8f9a0b1c2d"
S1 = "9b1ad61b-9f81-4788-a918-a03b8b4bcd5c"
S2 = "6c76bf1f-1111-4222-8333-944455556666"


def meta(namn, typ="DocumentType", foralder="", andrad="100"):
    return {"type": typ, "visibleName": namn, "parent": foralder, "lastModified": andrad}


def content(*sidor, filtyp="notebook"):
    bokstav = "abcdefgh"
    return {"fileType": filtyp, "cPages": {"pages": [
        {"id": s, "idx": {"timestamp": "1:2", "value": f"b{bokstav[i]}"}} for i, s in enumerate(sidor)]}}


class FalskPlatta:
    def pennlogg(self, dokument_id):
        return self.pennloggar.get(dokument_id, [])

    def __init__(self):
        self.meta = {
            FRI: meta("Idéer", andrad="200"),
            ANDRA: meta("Inköp", andrad="100"),
            BOK: meta("Monte Cristo", andrad="300"),
            MAPP_JOBB: meta("Jobb", "CollectionType"),
            JOBB: meta("Kundmöte", foralder=MAPP_JOBB),
        }
        self.innehall = {FRI: content(S1, S2), ANDRA: content(S1), BOK: content(S1, filtyp="epub"),
                         JOBB: content(S1)}
        self.sidor = {(FRI, S1): rm_fil(Lager([linje(0, 100, 100, 100)])),
                      (ANDRA, S1): rm_fil(Lager([linje(0, 100, 100, 100)])),
                      (JOBB, S1): rm_fil(Lager([linje(0, 100, 100, 100)]))}
        self.stamplar: dict[tuple[str, str], str] = {}
        self.pdfer: dict[str, bytes] = {}
        self.pennloggar: dict[str, list[dict]] = {}
        self.begarda_pdf: list[str] = []
        self.begarda_content: list[str] = []
        self.begarda_sidor: list[tuple[str, str]] = []

    def metadata(self):
        return self.meta

    def content(self, ids):
        ids = list(ids)
        self.begarda_content += ids
        return {i: self.innehall[i] for i in ids}

    def sida(self, dok, sida):
        self.begarda_sidor.append((dok, sida))
        return self.sidor.get((dok, sida), b"")

    def skrivna_sidor(self, dokument_ids):
        ids = set(dokument_ids)
        return {s: self.stamplar.get(s, "1-1") for s in self.sidor if s[0] in ids}

    def pdf(self, dokument_id):
        self.begarda_pdf.append(dokument_id)
        return self.pdfer[dokument_id]


@pytest.fixture
def platta():
    return FalskPlatta()


@pytest.fixture
def lager(tmp_path):
    return Textlager(tmp_path / "texter.json")


@pytest.fixture
def tjanst(platta, lager, tmp_path):
    return Anteckningar(platta, lager, {"Jobb"}, tmp_path)


def test_lista_visar_anteckningar_nyast_forst_med_sidantal(tjanst):
    rader = tjanst.lista()
    assert [(r["namn"], r["sidor"]) for r in rader] == [("Idéer", 2), ("Inköp", 1)]


def test_lista_utelamnar_ebocker_och_sparrade(tjanst):
    namn = [r["namn"] for r in tjanst.lista()]
    assert "Monte Cristo" not in namn and "Kundmöte" not in namn


def test_sparrat_dokuments_innehall_lamnar_aldrig_plattan(tjanst, platta):
    tjanst.lista()
    tjanst.nytt()
    assert JOBB not in platta.begarda_content


def test_sida_ger_bild_och_ar_numrerad_fran_ett(tjanst):
    sida = tjanst.sida(FRI, 1)
    assert sida.bild.png.startswith(b"\x89PNG")
    assert sida.antal_sidor == 2


def test_tom_sida_markeras(tjanst):
    assert tjanst.sida(FRI, 2).bild.tom


@pytest.mark.parametrize("nr", [0, 3, -1])
def test_sida_utanfor_dokumentet_nekas(tjanst, nr):
    with pytest.raises(Nekad):
        tjanst.sida(FRI, nr)


def test_sparrat_dokument_nekas_med_samma_svar_som_okant(tjanst, platta):
    with pytest.raises(Nekad) as sparrat:
        tjanst.sida(JOBB, 1)
    with pytest.raises(Nekad) as okant:
        tjanst.sida("00000000-0000-4000-8000-000000000000", 1)
    assert str(sparrat.value) == str(okant.value)
    assert platta.begarda_sidor == []


def test_spara_text_nekas_for_sparrat_dokument(tjanst):
    with pytest.raises(Nekad):
        tjanst.spara_text(JOBB, 1, "hemligt")


def test_ogiltigt_id_nekas_vid_spara(tjanst):
    with pytest.raises((Nekad, OgiltigtId)):
        tjanst.spara_text("x; rm -rf /", 1, "t")


def test_sokning_hittar_titel_utan_skiftlage(tjanst):
    assert [t["namn"] for t in tjanst.sok("IDÉ")] == ["Idéer"]


def test_sokning_hittar_sparad_text_och_anger_sida(tjanst):
    tjanst.spara_text(FRI, 2, "Bygg en strömning av skärmen")
    traffar = tjanst.sok("strömning")
    assert traffar[0]["namn"] == "Idéer" and traffar[0]["sida"] == 2
    assert "strömning" in traffar[0]["utdrag"]


def test_sokning_visar_inte_text_fran_dokument_som_blivit_sparrat(tjanst, platta):
    tjanst.spara_text(FRI, 1, "hemligt ord")
    platta.meta[FRI] = meta("Idéer", foralder=MAPP_JOBB)
    assert tjanst.sok("hemligt") == []


def test_tom_sokning_ger_inget(tjanst):
    assert tjanst.sok("  ") == []


def test_nytt_listar_dokument_utan_sparad_text(tjanst):
    assert {r["namn"] for r in tjanst.nytt()} == {"Idéer", "Inköp"}


def test_nytt_hoppar_over_tomma_sidor_och_blir_klart(tjanst, platta):
    tjanst.spara_text(FRI, 1, "text")
    assert [r["namn"] for r in tjanst.nytt()] == ["Inköp"]


def test_tom_sida_med_fil_forsvinner_ur_nytt_efter_att_den_visats(tjanst, platta):
    platta.sidor[(FRI, S2)] = rm_fil(Lager([]))
    tjanst.spara_text(FRI, 1, "text")
    assert [r["sidor_att_lasa"] for r in tjanst.nytt() if r["namn"] == "Idéer"] == [[2]]
    tjanst.sida(FRI, 2)
    assert "Idéer" not in [r["namn"] for r in tjanst.nytt()]


def test_nytt_tar_upp_sidan_igen_nar_den_andrats(tjanst, platta):
    tjanst.spara_text(FRI, 1, "text")
    platta.stamplar[(FRI, S1)] = "2-2"
    assert "Idéer" in [r["namn"] for r in tjanst.nytt()]


def test_andrad_sida_flaggar_inte_systersidorna(tjanst, platta):
    platta.sidor[(FRI, S2)] = rm_fil(Lager([linje(0, 100, 100, 100)]))
    tjanst.spara_text(FRI, 1, "ett")
    tjanst.spara_text(FRI, 2, "tva")
    platta.stamplar[(FRI, S2)] = "9-9"
    assert [r["sidor_att_lasa"] for r in tjanst.nytt() if r["namn"] == "Idéer"] == [[2]]


def test_annan_andring_i_dokumentet_flaggar_inte_sparade_sidor(tjanst, platta):
    tjanst.spara_text(FRI, 1, "text")
    platta.meta[FRI] = meta("Idéer", andrad="999")
    assert "Idéer" not in [r["namn"] for r in tjanst.nytt()]


def test_text_overlever_omstart(tjanst, platta, tmp_path):
    tjanst.spara_text(FRI, 1, "kvar")
    ny = Anteckningar(platta, Textlager(tmp_path / "texter.json"), {"Jobb"}, tmp_path)
    assert ny.sok("kvar")[0]["sida"] == 1


def test_sida_visar_tidigare_sparad_text(tjanst):
    tjanst.spara_text(FRI, 1, "tidigare")
    assert tjanst.sida(FRI, 1).sparad_text == "tidigare"


def test_for_lang_text_nekas(tjanst):
    with pytest.raises(Nekad):
        tjanst.spara_text(FRI, 1, "x" * 200_001)


def test_lagret_skrivs_som_lasbar_utf8(tjanst, tmp_path):
    tjanst.spara_text(FRI, 1, "åäö")
    assert "åäö" in (tmp_path / "texter.json").read_text(encoding="utf-8")
    json.loads((tmp_path / "texter.json").read_text(encoding="utf-8"))


def test_trasigt_lager_stoppas_i_stallet_for_att_skrivas_over(tmp_path):
    fil = tmp_path / "texter.json"
    fil.write_text("{trasig", encoding="utf-8")
    with pytest.raises(ValueError):
        Textlager(fil).alla()
    assert fil.read_text(encoding="utf-8") == "{trasig"


def pdf_fil(farg=(120, 120, 120), storlek=(595, 842), sidor=1):
    buf = io.BytesIO()
    bilder = [Image.new("RGB", storlek, farg) for _ in range(sidor)]
    bilder[0].save(buf, format="PDF", save_all=True, append_images=bilder[1:])
    return buf.getvalue()


def content_pdf(*sidor):
    return {"fileType": "pdf", "cPages": {"pages": [
        {"id": s, "idx": {"value": f"b{'abcdef'[i]}"}, "redir": {"value": r}} for i, (s, r) in enumerate(sidor)]}}


@pytest.fixture
def pdf_platta(platta):
    platta.meta[PDF] = meta("Rapport", andrad="150")
    platta.innehall[PDF] = content_pdf((S1, 1), (S2, -1))
    platta.pdfer[PDF] = pdf_fil(sidor=2)
    platta.sidor[(PDF, S1)] = rm_fil(Lager([linje(0, 100, 100, 100, bredd=40)]))
    return platta


def test_pdf_listas_och_flaggas_som_ny(tjanst, pdf_platta):
    assert "Rapport" in [r["namn"] for r in tjanst.lista()]
    assert [r["sidor_att_lasa"] for r in tjanst.nytt() if r["namn"] == "Rapport"] == [[1]]


def test_pdf_sida_visar_bakgrund_och_penna(tjanst, pdf_platta):
    img = Image.open(io.BytesIO(tjanst.sida(PDF, 1).bild.png)).convert("RGB")
    assert img.getpixel((702, 500)) == (120, 120, 120)
    assert img.getpixel((744, 76)) == (0, 0, 0)


def test_streck_utanfor_skarmen_ligger_kvar_pa_a4_sidan(tjanst, pdf_platta):
    pdf_platta.sidor[(PDF, S1)] = rm_fil(Lager([linje(-100, 2500, 100, 2500, bredd=60)]))
    img = Image.open(io.BytesIO(tjanst.sida(PDF, 1).bild.png)).convert("RGB")
    assert img.size == (1414, 2000)
    assert img.getpixel((707, 1892)) == (0, 0, 0)
    assert img.getpixel((5, 1995)) == (120, 120, 120)


def test_insatt_anteckningssida_i_pdf_saknar_bakgrund(tjanst, pdf_platta):
    assert tjanst.sida(PDF, 2).bild.tom
    assert pdf_platta.begarda_pdf == []


def test_pdf_hamtas_en_gang_per_dokument(tjanst, pdf_platta):
    tjanst.sida(PDF, 1)
    tjanst.sida(PDF, 1)
    assert pdf_platta.begarda_pdf == [PDF]


def test_trasig_pdf_ger_begripligt_fel(tjanst, pdf_platta):
    pdf_platta.pdfer[PDF] = b"inte en pdf"
    with pytest.raises(OlasbarSida):
        tjanst.sida(PDF, 1)


def test_sparrad_pdf_hamtas_aldrig(tjanst, platta):
    platta.meta[PDF] = meta("Rapport", foralder=MAPP_JOBB)
    platta.innehall[PDF] = content_pdf((S1, 0))
    with pytest.raises(Nekad):
        tjanst.sida(PDF, 1)
    assert platta.begarda_pdf == []


def test_animering_sparas_som_fil(tjanst):
    fil = tjanst.animera(FRI, 1, 5)
    assert fil.read_text(encoding="utf-8").startswith("<svg") and fil.suffix == ".svg"


def test_animering_av_sparrat_dokument_nekas(tjanst, platta):
    with pytest.raises(Nekad):
        tjanst.animera(JOBB, 1, 5)
    assert platta.begarda_sidor == []


def test_tom_sida_animeras_inte(tjanst):
    with pytest.raises(Nekad):
        tjanst.animera(FRI, 2, 5)


def test_sidfiler_for_provet_ar_nyast_forst(tjanst, platta):
    platta.stamplar = {(FRI, S1): "5-100", (ANDRA, S1): "5-900"}
    assert tjanst.skrivna_sidfiler(1) == [platta.sidor[(ANDRA, S1)]]


def test_sidfiler_for_provet_hamtar_aldrig_sparrat(tjanst, platta):
    tjanst.skrivna_sidfiler(10)
    assert not any(dok == JOBB for dok, _ in platta.begarda_sidor)


# ── Inkorgen: dokument i mappen Till Claude ─────────────────────────────────
MAPP_TILL = "a1b2c3d4-0000-4000-8000-000000000001"
UNDERMAPP = "a1b2c3d4-0000-4000-8000-000000000002"
SKICKAD = "a1b2c3d4-0000-4000-8000-000000000003"
DJUP = "a1b2c3d4-0000-4000-8000-000000000004"


@pytest.fixture
def med_mapp(platta):
    platta.meta |= {MAPP_TILL: meta("Till Claude", "CollectionType"),
                    UNDERMAPP: meta("Möten", "CollectionType", foralder=MAPP_TILL),
                    SKICKAD: meta("Att göra", foralder=MAPP_TILL, andrad="500"),
                    DJUP: meta("Planering", foralder=UNDERMAPP, andrad="400")}
    platta.innehall |= {SKICKAD: content(S1, S2), DJUP: content(S1)}
    platta.sidor |= {(SKICKAD, S1): rm_fil(Lager([linje(0, 100, 100, 100)])),
                     (DJUP, S1): rm_fil(Lager([linje(0, 100, 100, 100)]))}
    return platta


def test_i_mappen_ger_dokumenten_i_mappen_och_dess_undermappar(tjanst, med_mapp):
    assert sorted(d.namn for d in tjanst.i_mappen("Till Claude")) == ["Att göra", "Planering"]


def test_i_mappen_jamfor_mappnamnet_utan_skiftlage_och_blanksteg(tjanst, med_mapp):
    assert len(tjanst.i_mappen(" till claude ")) == 2


def test_i_mappen_hamtar_inget_innehall(tjanst, med_mapp):
    tjanst.i_mappen("Till Claude")
    assert med_mapp.begarda_content == [] and med_mapp.begarda_sidor == []


def test_i_mappen_ger_aldrig_sparrade_dokument(platta, lager, tmp_path, med_mapp):
    sparrad = Anteckningar(platta, lager, {"Jobb", "Till Claude"}, tmp_path)
    assert sparrad.i_mappen("Till Claude") == []


def test_sidor_ger_varje_sida_och_bara_aktuell_sparad_text(tjanst, med_mapp, lager):
    lager.spara(SKICKAD, S1, "gammal", "0-0")
    sidor = tjanst.sidor(SKICKAD)
    assert [s.nummer for s, _ in sidor] == [1, 2]
    assert [text for _, text in sidor] == [None, None]
    lager.spara(SKICKAD, S1, "aktuell", "1-1")
    assert tjanst.sidor(SKICKAD)[0][1] == "aktuell"


def test_sidor_haller_taket(tjanst, med_mapp):
    assert len(tjanst.sidor(SKICKAD, tak=1)) == 1


def test_sidor_nekar_sparrat_dokument(tjanst):
    with pytest.raises(Nekad):
        tjanst.sidor(JOBB)


def test_spara_texter_gar_att_soka_i(tjanst, med_mapp):
    tjanst.spara_texter(SKICKAD, {1: "köp mjölk", 2: "ring Lisa"})
    assert {r["sida"] for r in tjanst.sok("mjölk")} | {r["sida"] for r in tjanst.sok("Lisa")} == {1, 2}

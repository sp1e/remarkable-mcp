"""Den nattliga transkriberingen. Fångar en spärrad bok som blir bild på disken, en körning utan tak och text som
sparas på fel sida."""
import pytest

from remarkable_mcp.lager import Textlager
from remarkable_mcp.tjanst import Anteckningar, Nekad
from remarkable_mcp.riddle import FelKonto, Svarsfel
from remarkable_mcp.transkribering import MAX_SIDOR, klar, olasta, transkribera
from test_tjanst import FRI, JOBB, FalskPlatta


@pytest.fixture
def tjanst(tmp_path):
    return Anteckningar(FalskPlatta(), Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)


def test_olasta_sidor_blir_bilder_pa_datorn(tjanst, tmp_path):
    rader = olasta(tjanst, tmp_path / "ko")
    assert rader and all(r["dokument_id"] != JOBB for r in rader)
    assert all(open(r["bild"], "rb").read(4) == b"\x89PNG" for r in rader)


def test_sparrad_bok_blir_aldrig_bild(tjanst, tmp_path):
    olasta(tjanst, tmp_path / "ko")
    assert not [f for f in (tmp_path / "ko").iterdir() if JOBB in f.name]


def test_en_korning_har_ett_tak(tjanst, tmp_path):
    assert len(olasta(tjanst, tmp_path / "ko", tak=1)) == 1
    assert MAX_SIDOR <= 30


def test_sparad_text_tar_sidan_ur_kon(tjanst, tmp_path):
    forst = olasta(tjanst, tmp_path / "ko")
    rad = forst[0]
    klar(tjanst, tmp_path / "ko", rad["dokument_id"], rad["sida"], "Handla mjölk")
    kvar = olasta(tjanst, tmp_path / "ko")
    assert (rad["dokument_id"], rad["sida"]) not in {(r["dokument_id"], r["sida"]) for r in kvar}
    assert tjanst.sok("mjölk")


def test_avskriften_sparar_texten_for_olasta_sidor(tjanst, tmp_path):
    antal = len(olasta(tjanst, tmp_path / "ko"))
    sparade = transkribera(tjanst, lambda png: "Handla mjölk", tmp_path / "ko")
    assert sparade == antal and tjanst.sok("mjölk")
    assert olasta(tjanst, tmp_path / "ko") == []


def test_tom_avskrift_lamnar_sidan_kvar_i_kon(tjanst, tmp_path):
    assert transkribera(tjanst, lambda png: "  ", tmp_path / "ko") == 0
    assert olasta(tjanst, tmp_path / "ko")


def test_en_sida_som_inte_gick_att_skriva_av_stoppar_inte_resten(tjanst, tmp_path):
    antal = len(olasta(tjanst, tmp_path / "ko"))
    anrop = []

    def skriv_av(png):
        anrop.append(png)
        if len(anrop) == 1:
            raise Svarsfel("Claude svarade inte i tid.")
        return "Ring mamma"
    assert transkribera(tjanst, skriv_av, tmp_path / "ko") == antal - 1


def test_fel_konto_stoppar_hela_avskriften(tjanst, tmp_path):
    def skriv_av(png):
        raise FelKonto("Fel konto.")
    with pytest.raises(FelKonto):
        transkribera(tjanst, skriv_av, tmp_path / "ko")


def test_tom_text_sparas_inte(tjanst, tmp_path):
    with pytest.raises(Nekad):
        klar(tjanst, tmp_path / "ko", FRI, 1, "   ")

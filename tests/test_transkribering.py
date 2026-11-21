"""Den nattliga transkriberingen. Fångar en spärrad bok som blir bild på disken, en körning utan tak och text som
sparas på fel sida."""
import pytest

from remarkable_mcp.lager import Textlager
from remarkable_mcp.tjanst import Anteckningar, Nekad
from remarkable_mcp.transkribering import MAX_SIDOR, klar, olasta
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


def test_tom_text_sparas_inte(tjanst, tmp_path):
    with pytest.raises(Nekad):
        klar(tjanst, tmp_path / "ko", FRI, 1, "   ")

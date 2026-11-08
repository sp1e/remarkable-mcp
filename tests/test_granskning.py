"""Regressionstester från säkerhetsgranskningen: kringgången spärr, flaggor via filnamn, resurser."""
import io
import json
import math
import tarfile

import pytest
from PIL import Image

from rm_fabrik import Lager, linje, rm_fil
from test_platta import DOK, SIDA, Fake, tar_av
from test_tjanst import FRI, FalskPlatta, meta
from remarkable_mcp.katalog import bygg_katalog, saknade_sparrar, sidor_i_ordning
from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import MAX_FILSTORLEK, MAX_PDF, MAX_SIDFIL, OgiltigtId, Platta, PlattanSvararInte, ssh_argv
from remarkable_mcp.rendering import rendera
from remarkable_mcp.tjanst import Anteckningar, Nekad


def mapp(namn, foralder=""):
    return {"type": "CollectionType", "visibleName": namn, "parent": foralder, "lastModified": "1"}


def dok(namn, foralder="", **extra):
    return {"type": "DocumentType", "visibleName": namn, "parent": foralder, "lastModified": "1", **extra}


@pytest.mark.parametrize("variant", ["Jobb ", " Jobb", "Jobb\n", "Jo\u200bbb", "Ｊobb", "Jo\u0301bb"])
def test_namnvarianter_av_sparrad_mapp_spärras_ändå(variant):
    k = bygg_katalog({"m": mapp(variant), "a": dok("Hemligt", "m")}, {"Jobb"})
    assert k.dokument() == []


@pytest.mark.parametrize("trasig", [
    dok("x", parent=["a"]),
    {"type": "DocumentType", "visibleName": "x", "parent": ["a"], "lastModified": "1"},
    {"type": "DocumentType", "visibleName": 7, "parent": "", "lastModified": "1"},
    "inte ett objekt",
])
def test_trasig_post_hoppas_over_och_faller_inte_listan(trasig):
    k = bygg_katalog({"bad": trasig, "ok": dok("Kvar")}, set())
    assert [d.namn for d in k.dokument()] == ["Kvar"]


def test_ogiltig_andringstid_faller_inte_listan():
    k = bygg_katalog({"a": {**dok("Kvar"), "lastModified": "abc"}}, set())
    assert k.hamta("a").andrad == 0


def test_mapp_med_trasigt_namn_doljer_sitt_innehall():
    k = bygg_katalog({"m": {**mapp("x"), "visibleName": None}, "a": dok("Barn", "m")}, set())
    assert k.dokument() == []


def test_lang_titel_kapas():
    k = bygg_katalog({"a": dok("x" * 5000)}, set())
    assert len(k.hamta("a").namn) == 200


def test_saknade_sparrar_hittar_mapp_som_bytt_namn():
    data = {"m": mapp("Jobb 2026"), "a": dok("Rapport", "m")}
    assert saknade_sparrar(data, {"Jobb"}) == {"Jobb"}


def test_dokument_med_sparrens_namn_raknas_inte_som_mappen():
    assert saknade_sparrar({"a": dok("Jobb")}, {"Jobb"}) == {"Jobb"}


def test_befintlig_sparr_ger_inget_att_rapportera():
    assert saknade_sparrar({"m": mapp(" JOBB")}, {"Jobb"}) == set()


@pytest.mark.parametrize("anrop", [
    lambda t: t.lista(), lambda t: t.nytt(), lambda t: t.sok("x"), lambda t: t.sida(FRI, 1),
])
def test_allt_nekas_nar_sparrad_mapp_inte_hittas_pa_plattan(tmp_path, anrop):
    platta = FalskPlatta()
    platta.meta["6842d250-e2cb-4533-ace3-71a5e7bb60e4"] = meta("Jobb 2026", "CollectionType")
    with pytest.raises(Nekad, match="spärrad mapp"):
        anrop(Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path))


def test_metadata_ber_tar_om_filer_med_prefix_sa_namn_inte_blir_flaggor():
    fake = Fake(tar_av({}))
    Platta(fake).metadata()
    assert "./*.metadata" in fake.kommandon[0]


def test_tar_med_prefix_tolkas():
    fake = Fake(tar_av({f"./{DOK}.metadata": b'{"a": 1}'}))
    assert Platta(fake).metadata() == {DOK: {"a": 1}}


def test_skrivna_sidor_ror_bara_tillatna_dokument():
    annat = "197bf446-464d-430e-91e0-48d680ace4b1"
    fake = Fake(f"./{DOK}/{SIDA}.rm 1 2\n".encode())
    assert Platta(fake).skrivna_sidor([DOK]) == {(DOK, SIDA): "1-2"}
    assert DOK in fake.kommandon[0] and annat not in fake.kommandon[0]
    assert "find . " not in fake.kommandon[0]


def test_skrivna_sidor_utan_dokument_ror_inte_plattan():
    fake = Fake()
    assert Platta(fake).skrivna_sidor([]) == {}
    assert fake.kommandon == []


def test_dokument_utan_content_faller_inte_allt():
    assert Platta(Fake(b"")).content([DOK]) == {}


def test_for_stor_tar_medlem_hoppas_over():
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w") as t:
        info = tarfile.TarInfo(f"{DOK}.metadata")
        info.size = MAX_FILSTORLEK + 1
        t.addfile(info, io.BytesIO(b"{}" + b" " * (MAX_FILSTORLEK - 1)))
    assert Platta(Fake(buf.getvalue())).metadata() == {}


@pytest.mark.parametrize("innehall", [b"[1, 2]", b"7", b"[" * 200_000], ids=["lista", "tal", "djup"])
def test_json_som_inte_ar_objekt_hoppas_over(innehall):
    fake = Fake(tar_av({f"{DOK}.metadata": innehall}))
    assert Platta(fake).metadata() == {}


def test_sidfil_lasas_med_tak():
    fake = Fake(b"x")
    Platta(fake).sida(DOK, SIDA)
    assert "dd if=" in fake.kommandon[0] and "bs=1048576 count=33" in fake.kommandon[0]
    assert "head " not in fake.kommandon[0] and "cat " not in fake.kommandon[0]


def test_ssh_ignorerar_anvandarens_sshconfig():
    argv = ssh_argv("10.11.99.1", "C:/nyckel", "ls")
    assert argv[argv.index("-F") + 1] == "none"


def test_extrema_koordinater_ger_begransad_bild():
    png = rendera(rm_fil(Lager([linje(0, 0, 1e9, 1e9)]))).png
    assert max(Image.open(io.BytesIO(png)).size) <= 2000


def test_ogiltiga_koordinater_ignoreras():
    trasig = linje(0, 100, 100, 100)
    trasig.points[5].x = math.nan
    trasig.points[6].y = math.inf
    png = rendera(rm_fil(Lager([trasig]))).png
    assert Image.open(io.BytesIO(png)).size == (1404, 1872)


@pytest.mark.parametrize("content", [
    {"cPages": "trasig"},
    {"cPages": {"pages": ["x", {"id": "utan-idx"}, {"id": "ok", "idx": {"value": "ba"}}]}},
])
def test_trasig_sidlista_faller_inte_listan(content):
    assert set(sidor_i_ordning(content)) <= {"ok"}


def test_saknad_content_fil_ger_inte_tar_fel():
    fake = Fake(tar_av({}))
    Platta(fake).content([DOK])
    assert "[ -f" in fake.kommandon[0]


def test_for_stor_sidfil_nekas():
    with pytest.raises(PlattanSvararInte, match="för stor"):
        Platta(Fake(b"x" * (MAX_SIDFIL + 1))).sida(DOK, SIDA)


def test_pdf_hamtas_med_tak():
    fake = Fake(b"%PDF")
    assert Platta(fake).pdf(DOK) == b"%PDF"
    assert f"{DOK}.pdf" in fake.kommandon[0] and "dd if=" in fake.kommandon[0]


def test_for_stor_pdf_nekas():
    with pytest.raises(PlattanSvararInte, match="för stor"):
        Platta(Fake(b"x" * (MAX_PDF + 1))).pdf(DOK)


def test_pdf_id_valideras():
    fake = Fake()
    with pytest.raises(OgiltigtId):
        Platta(fake).pdf("x; reboot")
    assert fake.kommandon == []

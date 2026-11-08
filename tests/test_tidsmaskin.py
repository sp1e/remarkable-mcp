"""Tidsmaskinen. Fångar att spärrat innehåll sparas, att en gammal bild skrivs över och att raderat inte går att få tillbaka."""
import asyncio
import io
import json
import tarfile

import pytest

from rm_fabrik import Lager, linje, rm_fil
from test_tjanst import ANDRA, FRI, JOBB, MAPP_JOBB, PDF, S1, S2, FalskPlatta, content, meta
from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import OgiltigtId, Platta
from remarkable_mcp.server import bygg_server
from remarkable_mcp.tidsmaskin import MAX_ARKIV_KB
from remarkable_mcp.tjanst import Anteckningar, Nekad

DAG1, DAG2 = "2026-11-07", "2026-11-09"


def tar_av(filer: dict[str, bytes]) -> bytes:
    ut = io.BytesIO()
    with tarfile.open(fileobj=ut, mode="w") as arkiv:
        for namn, data in filer.items():
            post = tarfile.TarInfo(namn)
            post.size = len(data)
            arkiv.addfile(post, io.BytesIO(data))
    return ut.getvalue()


class Tidsplatta(FalskPlatta):
    def __init__(self):
        super().__init__()
        self.begarda_arkiv: list[str] = []
        self.storlek = 10

    def storlekar(self, ids):
        return dict.fromkeys(ids, self.storlek)

    def arkiv(self, dok):
        self.begarda_arkiv.append(dok)
        sidor = {f"{d}/{s}.rm": data for (d, s), data in self.sidor.items() if d == dok}
        return tar_av({f"{dok}.content": json.dumps(self.innehall[dok]).encode(), **sidor})


@pytest.fixture
def platta():
    return Tidsplatta()


@pytest.fixture
def tjanst(platta, tmp_path):
    return Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)


def test_forsta_bilden_tar_alla_tillatna(tjanst, platta):
    assert tjanst.ogonblicksbild(DAG1)["sparade"] == 2
    assert set(platta.begarda_arkiv) == {FRI, ANDRA}


def test_oforandrat_dokument_hamtas_inte_igen(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    platta.begarda_arkiv.clear()
    assert tjanst.ogonblicksbild(DAG2)["sparade"] == 0
    assert platta.begarda_arkiv == []


def test_andrad_sida_ger_ny_bild(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    platta.stamplar[(FRI, S1)] = "9-9"
    platta.begarda_arkiv.clear()
    assert tjanst.ogonblicksbild(DAG2)["sparade"] == 1
    assert platta.begarda_arkiv == [FRI]


def test_andrad_metadata_ger_ny_bild(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    platta.meta[FRI]["lastModified"] = "999"
    assert tjanst.ogonblicksbild(DAG2)["sparade"] == 1


def test_sparrat_dokument_arkiveras_aldrig(tjanst, platta, tmp_path):
    tjanst.ogonblicksbild(DAG1)
    assert JOBB not in platta.begarda_arkiv
    assert not list(tmp_path.rglob(f"{JOBB}*"))


def test_for_stort_dokument_hoppas_over_och_namns(tjanst, platta):
    platta.storlek = MAX_ARKIV_KB + 1
    svar = tjanst.ogonblicksbild(DAG1)
    assert svar["sparade"] == 0 and sorted(svar["for_stora"]) == ["Idéer", "Inköp"]
    assert platta.begarda_arkiv == []


def test_pdf_filen_sparas_en_gang(tjanst, platta, tmp_path):
    platta.meta[PDF] = meta("Guide")
    platta.innehall[PDF] = content(S1, filtyp="pdf")
    platta.pdfer[PDF] = b"%PDF-falsk"
    tjanst.ogonblicksbild(DAG1)
    platta.meta[PDF]["lastModified"] = "999"
    tjanst.ogonblicksbild(DAG2)
    assert platta.begarda_pdf == [PDF]
    assert (tmp_path / "pdf" / f"{PDF}.pdf").read_bytes() == b"%PDF-falsk"


def test_gammal_sida_visar_gammalt_innehall(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    platta.sidor[(FRI, S1)] = rm_fil(Lager([linje(0, 100, 100, 100), linje(0, 200, 100, 200)]))
    assert tjanst.gammal_sida(FRI, 1, DAG1).bild.streck == 1
    assert tjanst.sida(FRI, 1).bild.streck == 2


def test_senaste_bilden_fore_datumet_galler(tjanst):
    tjanst.ogonblicksbild(DAG1)
    assert tjanst.gammal_sida(FRI, 1, "2026-11-08").bild.streck == 1


def test_datum_fore_forsta_bilden_nekas(tjanst):
    tjanst.ogonblicksbild(DAG1)
    with pytest.raises(Nekad, match="Ingen bild"):
        tjanst.gammal_sida(FRI, 1, "2026-11-06")


def test_raderad_bok_gar_att_lasa(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    del platta.meta[FRI]
    sida = tjanst.gammal_sida(FRI, 1, DAG1)
    assert sida.dokument.namn == "Idéer" and sida.antal_sidor == 2


def test_dokument_som_flyttats_till_sparrad_mapp_nekas(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    platta.meta[FRI]["parent"] = MAPP_JOBB
    with pytest.raises(Nekad):
        tjanst.gammal_sida(FRI, 1, DAG1)


def test_omdopt_sparrmapp_stoppar_historiken(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    del platta.meta[MAPP_JOBB]
    with pytest.raises(Nekad, match="spärrad mapp"):
        tjanst.gammal_sida(FRI, 1, DAG1)


def test_okant_datum_nekas(tjanst):
    tjanst.ogonblicksbild(DAG1)
    with pytest.raises(Nekad, match="Datum"):
        tjanst.gammal_sida(FRI, 1, "../../hemlig")


def test_okant_dokument_nekas(tjanst):
    tjanst.ogonblicksbild(DAG1)
    with pytest.raises(Nekad, match="Ingen bild"):
        tjanst.gammal_sida(JOBB, 1, DAG1)


def test_historik_visar_titel_och_datum(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    platta.stamplar[(FRI, S1)] = "9-9"
    tjanst.ogonblicksbild(DAG2)
    rad = next(r for r in tjanst.historik() if r["id"] == FRI)
    assert rad["namn"] == "Idéer" and rad["datum"] == [DAG1, DAG2]


def test_historik_visar_inte_dokument_som_nu_ar_sparrade(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    platta.meta[FRI]["parent"] = MAPP_JOBB
    assert FRI not in [r["id"] for r in tjanst.historik()]


def test_aterstall_lagger_pdf_i_utkorgen(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    del platta.meta[FRI]
    fil = tjanst.aterstall(FRI, DAG1)
    assert fil.parent == tjanst.utkorg and fil.read_bytes().startswith(b"%PDF")


def test_aterstall_rensar_filnamnet(tjanst, platta):
    platta.meta[FRI]["visibleName"] = 'a/b:c"d'
    tjanst.ogonblicksbild(DAG1)
    assert tjanst.aterstall(FRI, DAG1).parent == tjanst.utkorg


def test_aterstall_av_tomt_dokument_nekas(tjanst, platta):
    del platta.sidor[(FRI, S1)]
    tjanst.ogonblicksbild(DAG1)
    with pytest.raises(Nekad, match="inga skrivna sidor"):
        tjanst.aterstall(FRI, DAG1)


def test_tom_gammal_sida_ger_tom_bild(tjanst):
    tjanst.ogonblicksbild(DAG1)
    assert tjanst.gammal_sida(FRI, 2, DAG1).bild.tom


def test_arkiv_tar_inte_pdf_eller_tumnaglar():
    kommandon = []

    def kor(kommando):
        kommandon.append(kommando)
        return b""
    Platta(kor).arkiv(S2)
    assert f"{S2}.content" in kommandon[0] and "tar cf -" in kommandon[0]
    assert ".pdf" not in kommandon[0] and "thumbnails" not in kommandon[0]


def test_arkiv_nekar_ogiltigt_id():
    with pytest.raises(OgiltigtId):
        Platta(lambda _: b"").arkiv("x; reboot")


def anropa(tjanst, namn, **argument):
    resultat = asyncio.run(bygg_server(tjanst).call_tool(namn, argument))
    return resultat[0] if isinstance(resultat, tuple) else resultat


def test_verktygen_visar_raderat_dokument(tjanst, platta):
    tjanst.ogonblicksbild(DAG1)
    del platta.meta[FRI]
    rader = json.loads(anropa(tjanst, "remarkable_historik")[0].text)
    assert FRI in [r["id"] for r in rader]
    delar = anropa(tjanst, "remarkable_sida", dokument_id=FRI, sida=1, datum=DAG1)
    assert json.loads(delar[-1].text)["namn"] == "Idéer"


def test_verktyget_aterstall_svarar_med_filnamnet(tjanst):
    tjanst.ogonblicksbild(DAG1)
    assert anropa(tjanst, "remarkable_aterstall", dokument_id=FRI, datum=DAG1)[0].text == f"Idéer {DAG1}.pdf"

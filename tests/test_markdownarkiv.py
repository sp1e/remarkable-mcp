"""Markdownarkivet. Fångar att text ur en spärrad mapp exporteras, att två böcker skriver över varandra,
att ett boknamn skriver utanför arkivmappen och att synkverktyg ser ändringar varje natt."""
import os
from datetime import datetime

import pytest

from remarkable_mcp.katalog import Dokument
from remarkable_mcp.markdownarkiv import exportera, markdownmapp, sakert_namn

NU = datetime(2026, 11, 21, 3, 0)
SENARE = datetime(2026, 11, 22, 3, 0)
BOK = "11111111-aaaa-4000-8000-000000000001"
TVILLING = "22222222-bbbb-4000-8000-000000000002"
SPARRAD = "33333333-cccc-4000-8000-000000000003"
S1, S2, S3 = "sida-1", "sida-2", "sida-3"


def content(*sidor):
    """Listans ordning är omvänd mot idx, eftersom plattan sorterar på idx."""
    poster = [{"id": s, "idx": {"value": f"b{'abcdef'[i]}"}} for i, s in enumerate(sidor)]
    return {"fileType": "notebook", "cPages": {"pages": poster[::-1]}}


def bok(id_=BOK, namn="Idéer", mapp="", sidor=(S1, S2, S3)):
    return Dokument(id=id_, namn=namn, mapp=mapp, andrad=100), content(*sidor)


def text(*par):
    return {sida: {"text": innehall, "version": "v1"} for sida, innehall in par}


def test_bok_med_tva_sidor_ger_rubriker_i_sidordning(tmp_path):
    texter = {BOK: text((S3, "Tredje sidan."), (S1, "Första sidan.\nRad två."))}
    (fil,) = exportera(texter, [bok()], tmp_path, NU)
    assert fil == tmp_path / "Idéer.md"
    assert fil.read_text(encoding="utf-8") == (
        "---\n"
        f'remarkable_id: "{BOK}"\n'
        'exporterad: "2026-11-21T03:00:00"\n'
        "---\n\n"
        "# Idéer\n\n"
        "Mapp: Rotmappen · Exporterad 2026-11-21 03.00\n\n"
        "## Sida 1\n\nFörsta sidan.\nRad två.\n\n"
        "## Sida 3\n\nTredje sidan.\n")


def test_sparrat_dokument_exporteras_aldrig(tmp_path):
    texter = {BOK: text((S1, "Fritt.")), SPARRAD: text((S1, "Hemligt kundmöte."))}
    skrivna = exportera(texter, [bok()], tmp_path, NU)
    assert [f.name for f in skrivna] == ["Idéer.md"]
    assert [f.name for f in tmp_path.rglob("*") if f.is_file()] == ["Idéer.md"]
    assert b"Hemligt" not in (tmp_path / "Idéer.md").read_bytes()


def test_sida_som_inte_finns_kvar_i_boken_exporteras_inte(tmp_path):
    texter = {BOK: text((S1, "Kvar."), ("riven-sida", "Borttagen på plattan."))}
    (fil,) = exportera(texter, [bok()], tmp_path, NU)
    assert "Borttagen" not in fil.read_text(encoding="utf-8")


def test_bok_utan_text_ger_ingen_fil(tmp_path):
    assert exportera({BOK: text((S1, "  \n"))}, [bok()], tmp_path, NU) == []
    assert exportera({}, [bok()], tmp_path, NU) == []
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("namn, vantat", [
    ('Plan: A/B\\C*?"<>|', "Plan_ A_B_C______"),
    ("Slutar med punkt. . ", "Slutar med punkt"),
    ("CON", "_CON"),
    ("nul.txt", "_nul.txt"),
    ("com1", "_com1"),
    ("..", "Namnlös"),
    ("", "Namnlös"),
    ("Rad\nbrytning\ttabb", "Rad_brytning_tabb"),
    ("Åsa ö", "Åsa ö"),
])
def test_olagliga_tecken_i_namnet(namn, vantat):
    assert sakert_namn(namn) == vantat


def test_langt_namn_kortas():
    assert len(sakert_namn("x" * 400)) <= 120


def test_boknamn_kan_inte_skriva_utanfor_mappen(tmp_path):
    mapp = tmp_path / "arkiv"
    dokument = [bok(namn="..\\..\\utanför", mapp="../.."), bok(TVILLING, namn="/etc/passwd", mapp="C:")]
    texter = {BOK: text((S1, "a")), TVILLING: text((S1, "b"))}
    skrivna = exportera(texter, dokument, mapp, NU)
    assert len(skrivna) == 2 and all(f.resolve().is_relative_to(mapp.resolve()) for f in skrivna)
    assert [f.name for f in tmp_path.iterdir()] == ["arkiv"]


def test_tva_bocker_med_samma_namn_far_var_sin_fil(tmp_path):
    texter = {BOK: text((S1, "Ena.")), TVILLING: text((S1, "Andra."))}
    skrivna = exportera(texter, [bok(), bok(TVILLING, namn="idéer")], tmp_path, NU)
    assert sorted(f.name for f in skrivna) == ["Idéer 11111111.md", "idéer 22222222.md"]
    assert "Ena." in (tmp_path / "Idéer 11111111.md").read_text(encoding="utf-8")
    assert "Andra." in (tmp_path / "idéer 22222222.md").read_text(encoding="utf-8")


def test_samma_namn_i_olika_mappar_krockar_inte(tmp_path):
    texter = {BOK: text((S1, "Ena.")), TVILLING: text((S1, "Andra."))}
    skrivna = exportera(texter, [bok(), bok(TVILLING, mapp="Privat")], tmp_path, NU)
    assert sorted(skrivna) == [tmp_path / "Idéer.md", tmp_path / "Privat" / "Idéer.md"]


def test_oforandrat_innehall_skrivs_inte_om(tmp_path):
    texter = {BOK: text((S1, "Samma."))}
    (fil,) = exportera(texter, [bok()], tmp_path, NU)
    os.utime(fil, (1_000_000_000, 1_000_000_000))
    fore = fil.read_bytes()
    assert exportera(texter, [bok()], tmp_path, SENARE) == []
    assert fil.read_bytes() == fore and fil.stat().st_mtime == 1_000_000_000


def test_andrad_text_skrivs_om_med_ny_exporttid(tmp_path):
    exportera({BOK: text((S1, "Gammal."))}, [bok()], tmp_path, NU)
    (fil,) = exportera({BOK: text((S1, "Ny."))}, [bok()], tmp_path, SENARE)
    innehall = fil.read_text(encoding="utf-8")
    assert "Ny." in innehall and "Gammal." not in innehall and '"2026-11-22T03:00:00"' in innehall
    assert [f.name for f in tmp_path.iterdir()] == ["Idéer.md"], "temporärfilen ligger kvar"


def test_fil_som_nagon_andrat_for_hand_skrivs_om(tmp_path):
    texter = {BOK: text((S1, "Samma."))}
    (fil,) = exportera(texter, [bok()], tmp_path, NU)
    fil.write_text("inte ett arkivblad", encoding="utf-8")
    assert exportera(texter, [bok()], tmp_path, SENARE) == [fil]


def test_svenska_tecken_bevaras_byte_for_byte(tmp_path):
    (fil,) = exportera({BOK: text((S1, "Räksmörgås på Öland.\r\nÅter i Ängelholm."))},
                       [bok(namn="Åäö-boken")], tmp_path, NU)
    data = fil.read_bytes()
    assert fil.name == "Åäö-boken.md"
    assert not data.startswith(b"\xef\xbb\xbf") and b"\r" not in data
    assert "# Åäö-boken\n".encode("utf-8") in data
    assert "Räksmörgås på Öland.\nÅter i Ängelholm.\n".encode("utf-8") in data


def test_mappvag_blir_undermapp(tmp_path):
    (fil,) = exportera({BOK: text((S1, "Text."))}, [bok(mapp="Privat/Resor: 2026")], tmp_path, NU)
    assert fil == tmp_path / "Privat" / "Resor_ 2026" / "Idéer.md"
    assert "Mapp: Privat/Resor: 2026 · Exporterad" in fil.read_text(encoding="utf-8")


def test_mappen_valjs_med_miljovariabel(tmp_path):
    assert markdownmapp({"REMARKABLE_MARKDOWN": str(tmp_path / "vald")}) == tmp_path / "vald"
    assert markdownmapp({"REMARKABLE_DATA": str(tmp_path)}) == tmp_path / "markdown"

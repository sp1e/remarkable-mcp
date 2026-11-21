"""Riddle 21/11: minne över omstarter, vakten som startar om och dikteringen. Fångar ett glömt samtal,
en Riddle som dör med kabeln och en diktering som skriver bläck på sidan."""
from remarkable_mcp.blacket import Arkiv
from remarkable_mcp.riddle import MINNE, Riddle, Vakt, hall_igang
from test_riddle import FalskPlatta

DRAG = [[(0, 0), (10, 10)]]


def _arkiv(mapp, svar):
    for i, text in enumerate(svar):
        (mapp / f"2026-11-2{i}_100000_000000-fraga.png").write_bytes(b"png")
        (mapp / f"2026-11-2{i}_100000_000000-svar.txt").write_bytes(text.encode("utf-8"))
    return Arkiv(mapp)


def test_arkivet_ger_de_senaste_svaren_aldst_forst(tmp_path):
    assert _arkiv(tmp_path, ["ett", "två", "tre"]).senaste(2) == ["två", "tre"]


def test_tomt_arkiv_ger_tom_historik(tmp_path):
    assert Arkiv(tmp_path / "saknas").senaste(MINNE) == []


def test_fraga_utan_svar_raknas_inte(tmp_path):
    arkiv = _arkiv(tmp_path, ["ett"])
    (tmp_path / "2026-11-29_100000_000000-fraga.png").write_bytes(b"png")
    assert arkiv.senaste(MINNE) == ["ett"]


def test_riddle_minns_svaren_fran_forra_korningen(tmp_path):
    sedda = []
    riddle = Riddle(FalskPlatta(), "bok", None, lambda png, historik: sedda.append(historik) or "Hej.", None,
                    lambda drag: None, arkiv=_arkiv(tmp_path, ["I remember you."]))
    riddle.svara(DRAG, Vakt(), lambda: False)
    assert sedda == [["I remember you."]]


def test_vakten_startar_om_riddle_nar_plattan_kommer_tillbaka():
    nabar = iter([False, False, True, True])
    korningar, sovit = [], []
    varv = iter([True, True, True, True, False])
    hall_igang(lambda: korningar.append(1) or 1, lambda: next(nabar), sovit.append, lambda: next(varv))
    assert len(korningar) == 2 and len(sovit) == 4


def test_diktering_lagger_texten_i_urklippet_och_skriver_inget(tmp_path):
    urklipp, reserv, skrivet = [], [], []
    riddle = Riddle(FalskPlatta(), "bok", None, lambda png, historik: "Hej Anna, vi ses i morgon.",
                    lambda drag, avbryt: skrivet.append(drag) or True, reserv.append, urklipp=urklipp.append)
    assert riddle.svara(DRAG, Vakt(), lambda: False) == "urklipp"
    assert urklipp == ["Hej Anna, vi ses i morgon."] and not reserv and not skrivet


def test_vakten_haller_inte_plattan_vaken(monkeypatch):
    """Riddle som alltid är igång får inte hindra plattan från att somna: då tar batteriet slut."""
    from remarkable_mcp import riddle as modul
    sedda = []
    monkeypatch.setattr(modul, "demonstrom", lambda adress, nyckel, vaken=True: sedda.append(vaken) or iter(()))
    riddle = Riddle(FalskPlatta(), "bok", None, lambda png, historik: "Hej.", None, lambda drag: None)
    modul.lyssna(riddle, "10.11.99.1", "nyckel", demon=True, vaken=False)
    assert sedda == [False]

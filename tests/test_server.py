"""MCP-ytan. Fångar att ett verktyg kan skriva på plattan eller läcker interna fel."""
import asyncio
import json
from pathlib import Path

import pytest
from mcp.server.fastmcp.exceptions import ToolError
from mcp.types import ImageContent, TextContent

from test_tjanst import ANDRA, FRI, JOBB, FalskPlatta
from remarkable_mcp.lager import Textlager
from remarkable_mcp.server import bygg_server, datamapp, las_sparrade, usb_vard, vardar
from remarkable_mcp.tjanst import Anteckningar
from remarkable_mcp.uppladdning import Avvisad


@pytest.fixture
def server(tmp_path):
    return bygg_server(Anteckningar(FalskPlatta(), Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path))


def anropa(server, namn, **argument):
    resultat = asyncio.run(server.call_tool(namn, argument))
    return resultat[0] if isinstance(resultat, tuple) else resultat


def test_verktygslistan(server):
    verktyg = {t.name: t for t in asyncio.run(server.list_tools())}
    assert set(verktyg) == {"remarkable_lista", "remarkable_sok", "remarkable_sida",
                            "remarkable_nytt", "remarkable_spara_text", "remarkable_animera",
                            "remarkable_ladda_upp", "remarkable_historik", "remarkable_aterstall",
                            "remarkable_skarm", "remarkable_film", "remarkable_ren_svg",
                            "remarkable_skicka_artikel", "remarkable_duk_rita", "remarkable_duk_bild",
                            "remarkable_inkorg"}
    for namn in ("remarkable_lista", "remarkable_sok", "remarkable_sida", "remarkable_nytt", "remarkable_historik",
                 "remarkable_skarm", "remarkable_inkorg"):
        assert verktyg[namn].annotations.readOnlyHint is True


def test_sida_ger_bild_och_upplysningar(server):
    delar = anropa(server, "remarkable_sida", dokument_id=FRI, sida=1)
    assert any(isinstance(d, ImageContent) and d.mimeType == "image/png" for d in delar)
    text = next(d for d in delar if isinstance(d, TextContent))
    assert json.loads(text.text)["antal_sidor"] == 2


def test_tom_sida_ger_ingen_bild(server):
    delar = anropa(server, "remarkable_sida", dokument_id=FRI, sida=2)
    assert not any(isinstance(d, ImageContent) for d in delar)
    assert json.loads(delar[0].text)["tom"] is True


def test_sparrat_dokument_ger_tydligt_fel(server):
    with pytest.raises(ToolError, match="finns inte eller är spärrat"):
        anropa(server, "remarkable_sida", dokument_id=JOBB, sida=1)


def test_oforutsett_fel_visar_ingen_intern_detalj(tmp_path):
    class Trasig(FalskPlatta):
        def metadata(self):
            raise RuntimeError("C:/hemlig/sökväg")
    server = bygg_server(Anteckningar(Trasig(), Textlager(tmp_path / "t.json"), set(), tmp_path))
    with pytest.raises(ToolError) as fel:
        anropa(server, "remarkable_lista")
    assert "hemlig" not in str(fel.value)


def test_spara_text_gor_texten_sokbar(server):
    anropa(server, "remarkable_spara_text", dokument_id=ANDRA, sida=1, text="mjölk och kaffe")
    delar = anropa(server, "remarkable_sok", fraga="kaffe")
    assert "mjölk" in delar[0].text


def test_servern_startar_inte_utan_uttaget_spärrval():
    with pytest.raises(SystemExit, match="REMARKABLE_SPARRADE_MAPPAR"):
        las_sparrade({})


@pytest.mark.parametrize("varde", ["", "  ", ","])
def test_tomt_spärrval_stoppar_starten(varde):
    with pytest.raises(SystemExit):
        las_sparrade({"REMARKABLE_SPARRADE_MAPPAR": varde})


def test_bindestreck_stänger_av_spärren_uttryckligen():
    assert las_sparrade({"REMARKABLE_SPARRADE_MAPPAR": "-"}) == set()


def test_spara_text_markeras_som_overskrivande(server):
    verktyg = {t.name: t for t in asyncio.run(server.list_tools())}
    assert verktyg["remarkable_spara_text"].annotations.destructiveHint is True


def test_spärrval_delas_på_komma():
    assert las_sparrade({"REMARKABLE_SPARRADE_MAPPAR": "Jobb, Klubben ,"}) == {"Jobb", "Klubben"}


def test_animera_ger_sokvag(server):
    delar = anropa(server, "remarkable_animera", dokument_id=FRI, sida=1)
    assert delar[0].text.endswith(".svg")


def test_ladda_upp_skickar_filen_vidare(tmp_path):
    uppladdade = []
    server = bygg_server(Anteckningar(FalskPlatta(), Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path),
                         uppladdade.append)
    fil = tmp_path / "utkorg" / "guide.pdf"
    delar = anropa(server, "remarkable_ladda_upp", sokvag=str(fil))
    assert uppladdade == [fil.resolve()] and delar[0].text == "Uppladdad."


def test_ladda_upp_vagrar_fil_utanfor_utkorgen(tmp_path):
    uppladdade = []
    server = bygg_server(Anteckningar(FalskPlatta(), Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path),
                         uppladdade.append)
    with pytest.raises(ToolError, match="utkorgen"):
        anropa(server, "remarkable_ladda_upp", sokvag=str(tmp_path / "budget.pdf"))
    assert uppladdade == []


def test_datamappen_ligger_utanfor_appdata(monkeypatch, tmp_path):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    assert datamapp({}) == tmp_path / ".remarkable-mcp"
    assert datamapp({"REMARKABLE_DATA": "D:/x"}) == Path("D:/x")


def test_avvisad_fil_ger_begripligt_fel(tmp_path):
    def neka(_):
        raise Avvisad("Bara .pdf och .epub går att ladda upp.")
    server = bygg_server(Anteckningar(FalskPlatta(), Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path), neka)
    with pytest.raises(ToolError, match="Bara .pdf"):
        anropa(server, "remarkable_ladda_upp", sokvag="x.exe")


def test_utan_wifi_finns_bara_usb():
    assert vardar({}) == ["10.11.99.1"]


def test_wifi_kommer_efter_usb():
    assert vardar({"REMARKABLE_WLAN_VARD": " 192.168.1.50 "}) == ["10.11.99.1", "192.168.1.50"]


def test_usb_webben_ligger_kvar_pa_usb_adressen():
    assert usb_vard({"REMARKABLE_WLAN_VARD": "192.168.1.50"}) == "10.11.99.1"


def test_film_ger_gif_pa_datorn(server):
    delar = anropa(server, "remarkable_film", dokument_id=FRI, sida=1, format="gif")
    assert delar[0].text.endswith(".gif") and Path(delar[0].text).stat().st_size > 0


def test_film_i_okant_format_nekas(server):
    with pytest.raises(ToolError):
        anropa(server, "remarkable_film", dokument_id=FRI, sida=1, format="avi")


def test_ren_svg_ger_sokvag(server):
    delar = anropa(server, "remarkable_ren_svg", dokument_id=FRI, sida=1)
    assert Path(delar[0].text).read_bytes().startswith(b"<svg")


def test_artikeln_hamnar_pa_plattan(tmp_path):
    uppladdade = []
    pdf = tmp_path / "utkorg" / "Artikel.pdf"
    server = bygg_server(Anteckningar(FalskPlatta(), Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path),
                         uppladdade.append, hamta_artikel=lambda url, utkorg: pdf)
    delar = anropa(server, "remarkable_skicka_artikel", url="https://exempel.se/a")
    assert uppladdade == [pdf] and "Artikel.pdf" in delar[0].text


def test_sparrad_adress_ger_begripligt_fel(tmp_path):
    server = bygg_server(Anteckningar(FalskPlatta(), Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path),
                         lambda fil: None)
    with pytest.raises(ToolError, match="lokal eller privat"):
        anropa(server, "remarkable_skicka_artikel", url="http://127.0.0.1/x")


def _post_i_inkorgen(tmp_path):
    from datetime import datetime
    from test_tjanst import MAPP_TILL, S1, SKICKAD, content, meta
    from rm_fabrik import Lager, linje, rm_fil
    from remarkable_mcp.inkorg import Inkorg
    platta = FalskPlatta()
    platta.meta |= {MAPP_TILL: meta("Till Claude", "CollectionType"), SKICKAD: meta("Att göra", foralder=MAPP_TILL)}
    platta.innehall[SKICKAD] = content(S1)
    platta.sidor[(SKICKAD, S1)] = rm_fil(Lager([linje(0, 100, 100, 100)]))
    tjanst = Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)
    inkorg = Inkorg(tmp_path / "inkorg")
    post = inkorg.ta_emot(tjanst, inkorg.att_skicka(tjanst)[0], lambda png: "köp mjölk", datetime(2026, 11, 22, 12, 30))
    return bygg_server(tjanst), post


def test_inkorgen_listar_skickade_anteckningar(tmp_path):
    server, post = _post_i_inkorgen(tmp_path)
    delar = anropa(server, "remarkable_inkorg")
    assert [p["post"] for p in json.loads(delar[0].text)] == [post["post"]]


def test_inkorgen_ger_avskrift_och_bild_for_en_post(tmp_path):
    server, post = _post_i_inkorgen(tmp_path)
    delar = anropa(server, "remarkable_inkorg", post=post["post"])
    assert "köp mjölk" in next(d.text for d in delar if isinstance(d, TextContent))
    assert any(isinstance(d, ImageContent) for d in delar)


def test_inkorgen_nekar_en_okand_post(tmp_path):
    server, _ = _post_i_inkorgen(tmp_path)
    with pytest.raises(ToolError, match="finns inte i inkorgen"):
        anropa(server, "remarkable_inkorg", post="../t.json")

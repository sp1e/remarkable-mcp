"""Spärr och sidordning. Fångar att jobbanteckningar läcker eller att sidor hamnar fel."""
from remarkable_mcp.katalog import bygg_katalog, pdf_sida, sidor_i_ordning

ROT = ""


def mapp(namn, foralder=ROT):
    return {"type": "CollectionType", "visibleName": namn, "parent": foralder,
            "lastModified": "1793958347267", "createdTime": "1793630658069", "pinned": False}


def dok(namn, foralder=ROT, andrad="1793958347267", **extra):
    return {"type": "DocumentType", "visibleName": namn, "parent": foralder,
            "lastModified": andrad, "createdTime": "1793630658069", "lastOpened": "0",
            "lastOpenedPage": 0, "new": False, "pinned": False, "source": "", **extra}


def namn(katalog):
    return sorted(d.namn for d in katalog.dokument())


def test_dokument_i_rot_och_undermapp_syns_med_mappvag():
    k = bygg_katalog({"p": mapp("Privat"), "e": mapp("Ebocker", "p"),
                      "a": dok("Rot"), "b": dok("Bok", "e")}, {"Jobb"})
    vagar = {d.namn: d.mapp for d in k.dokument()}
    assert vagar == {"Rot": "", "Bok": "Privat/Ebocker"}


def test_sparrad_mapp_doljer_dokument_och_undermappar():
    k = bygg_katalog({"h": mapp("Jobb"), "u": mapp("Kund", "h"), "a": dok("Jobb", "h"),
                      "b": dok("Djupt", "u"), "c": dok("Privat")}, {"Jobb"})
    assert namn(k) == ["Privat"]


def test_sparren_bryr_sig_inte_om_stora_och_sma_bokstaver():
    k = bygg_katalog({"h": mapp("JOBB"), "a": dok("Jobb", "h")}, {"jobb"})
    assert namn(k) == []


def test_papperskorgen_ar_borta_aven_via_mapp():
    k = bygg_katalog({"m": mapp("Gammal", "trash"), "a": dok("Slängd", "trash"),
                      "b": dok("Ock", "m"), "c": dok("Kvar")}, set())
    assert namn(k) == ["Kvar"]


def test_okand_foralder_doljs_eftersom_den_kan_vara_sparrad():
    k = bygg_katalog({"a": dok("Foraldralos", "saknas")}, {"Jobb"})
    assert namn(k) == []


def test_cykel_i_foraldrar_doljs_utan_att_hanga():
    k = bygg_katalog({"x": mapp("X", "y"), "y": mapp("Y", "x"), "a": dok("Fast", "x")}, set())
    assert namn(k) == []


def test_raderat_dokument_doljs():
    k = bygg_katalog({"a": dok("Bort", deleted=True), "b": dok("Kvar")}, set())
    assert namn(k) == ["Kvar"]


def test_hamta_ger_none_for_sparrat_och_okant():
    k = bygg_katalog({"h": mapp("Jobb"), "a": dok("Jobb", "h"), "b": dok("Fri")}, {"Jobb"})
    assert k.hamta("a") is None
    assert k.hamta("finnsinte") is None
    assert k.hamta("b").namn == "Fri"


def test_andrad_blir_heltal_for_jamforelse():
    k = bygg_katalog({"a": dok("Rot", andrad="1793958347267")}, set())
    assert k.hamta("a").andrad == 1793958347267


def sida(id_, idx, **extra):
    return {"id": id_, "idx": {"timestamp": "1:2", "value": idx}, **extra}


def test_sidor_foljer_idx_och_inte_listordningen():
    c = {"cPages": {"pages": [sida("tva", "bb"), sida("ett", "ba"), sida("tre", "bc")]}}
    assert sidor_i_ordning(c) == ["ett", "tva", "tre"]


def test_raderad_sida_raknas_inte():
    c = {"cPages": {"pages": [sida("ett", "ba"), sida("bort", "bb", deleted={"timestamp": "1:9", "value": 1})]}}
    assert sidor_i_ordning(c) == ["ett"]


def test_aldre_format_med_platt_sidlista():
    assert sidor_i_ordning({"pages": ["a", "b"]}) == ["a", "b"]


def test_content_utan_sidor_ger_tom_lista():
    assert sidor_i_ordning({}) == []


def test_pdf_sida_foljer_redir():
    content = {"cPages": {"pages": [{"id": "a", "redir": {"value": 3}}, {"id": "b", "redir": {"value": -1}},
                                    {"id": "c"}]}}
    assert pdf_sida(content, "a") == 3
    assert pdf_sida(content, "b") is None
    assert pdf_sida(content, "c") is None
    assert pdf_sida(content, "okand") is None


def test_pdf_sida_med_gammalt_format_ger_platsen_i_listan():
    assert pdf_sida({"pages": ["a", "b"]}, "b") == 1


def test_pdf_sida_med_trasig_post():
    assert pdf_sida({"cPages": "x"}, "a") is None

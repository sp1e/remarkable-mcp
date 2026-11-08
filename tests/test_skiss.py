"""Skisserna. Fångar drag i appens verktygsfält, skadat format och en skiss som äter upp svaret."""
from math import dist

import pytest

from remarkable_mcp.handstil import MAX_STEG
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.skiss import (
    MARGINAL,
    MAX_RADER,
    MAX_TEXT,
    OgiltigSkiss,
    dela_svar,
    inom_sidan,
    skissens_drag,
)

SIDLED = (MARGINAL - BREDD / 2, BREDD / 2 - MARGINAL)
HOJDLED = (MARGINAL, HOJD - MARGINAL)


def _punkter(drag):
    return [p for d in drag for p in d]


def test_svar_utan_skiss_lamnas_orort():
    assert dela_svar("Tirana ligger mitt i landet.") == ("Tirana ligger mitt i landet.", [])


def test_skissen_skiljs_fran_texten():
    text, rader = dela_svar("Här är pilen.\nSKISS\npil 200 300 400 300\nlinje 200 400 400 400\n")
    assert text == "Här är pilen." and rader == ["pil 200 300 400 300", "linje 200 400 400 400"]


def test_svar_med_bara_skiss_har_tom_text():
    assert dela_svar("SKISS\nlinje 200 300 400 300")[0] == ""


def test_ordet_skiss_mitt_i_en_mening_ar_ingen_skiss():
    svar = "Din SKISS ser bra ut."
    assert dela_svar(svar) == (svar, [])


def test_koordinaterna_raknas_om_till_sidan():
    drag = skissens_drag(["linje 500 500 600 500"])[0]
    assert drag[0] == pytest.approx((0.0, HOJD / 2))
    assert drag[-1] == pytest.approx((0.1 * BREDD, HOJD / 2))


def test_lang_linje_delas_i_korta_steg():
    drag = skissens_drag(["linje 200 300 800 300"])[0]
    assert all(dist(a, b) <= MAX_STEG + 0.01 for a, b in zip(drag, drag[1:]))


def test_flera_punkter_blir_ett_drag():
    assert len(skissens_drag(["linje 200 300 400 300 400 500 200 500 200 300"])) == 1


def test_pil_har_skaft_och_spets():
    skaft, spets = skissens_drag(["pil 200 300 600 300"])
    assert dist(skaft[-1], spets[len(spets) // 2]) < 1
    assert all(x < skaft[-1][0] for x, _ in (spets[0], spets[-1]))


def test_kurva_gar_genom_sina_punkter():
    drag = skissens_drag(["kurva 200 500 500 300 800 500"])[0]
    topp = (0.0, 0.3 * HOJD)
    assert min(dist(p, topp) for p in drag) < 1
    assert len(drag) > 10


def test_text_ger_drag_vid_sin_plats():
    punkter = _punkter(skissens_drag(["text 200 300 Kund"]))
    assert punkter and min(x for x, _ in punkter) >= 0.2 * BREDD - BREDD / 2 - 1
    assert 0.3 * HOJD - 1 <= min(y for _, y in punkter) < 0.3 * HOJD + 100


@pytest.mark.parametrize("rad", [
    "cirkel 500 500 100",
    "linje 200",
    "linje 200 300 400",
    "linje 200 300",
    "pil 200 300 400 300 500 300",
    "kurva 200 300",
    "text 200 300",
    "text 200 Kund",
    "linje 200 300 1001 300",
    "linje -1 300 400 300",
    "linje 200 300 nan 300",
    "linje 200 300 inf 300",
    "linje 2e2 300 400 300",
    "linje 200;300 400 300",
    "LINJE 200 300 400 300",
    "",
])
def test_allt_annat_avvisas(rad):
    with pytest.raises(OgiltigSkiss):
        skissens_drag([rad])


def test_en_trasig_rad_stoppar_hela_skissen():
    with pytest.raises(OgiltigSkiss):
        skissens_drag(["linje 200 300 400 300", "rm -rf"])


def test_for_manga_rader_avvisas():
    with pytest.raises(OgiltigSkiss):
        skissens_drag(["linje 200 300 400 300"] * (MAX_RADER + 1))


def test_for_manga_punkter_avvisas():
    with pytest.raises(OgiltigSkiss):
        skissens_drag(["linje " + " ".join(["200 300"] * 41)])


def test_for_lang_text_avvisas():
    with pytest.raises(OgiltigSkiss):
        skissens_drag(["text 200 300 " + "a" * (MAX_TEXT + 1)])


@pytest.mark.parametrize("rad", [
    "linje 0 0 1000 1000",
    "linje 1000 0 0 1000",
    "pil 0 500 1000 500",
    "pil 500 1000 500 0",
    "kurva 0 0 1000 40 0 1000",
    "text 990 990 Kund",
])
def test_marginalen_galler_alla_former(rad):
    for x, y in _punkter(skissens_drag([rad])):
        assert SIDLED[0] <= x <= SIDLED[1] and HOJDLED[0] <= y <= HOJDLED[1]


def test_inom_sidan_flyttar_in_en_punkt_i_verktygsfaltet():
    assert inom_sidan((-BREDD / 2, 0.0)) == (SIDLED[0], HOJDLED[0])

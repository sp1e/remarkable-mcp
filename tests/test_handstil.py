"""Handstilen. Fångar text utanför sidan, tappade å, ä, ö och svar som inte får plats."""
from math import dist

import pytest

from remarkable_mcp.handstil import MAX_STEG, RADHOJD, drag_for_text, rensa_text, textens_hojd


def _punkter(drag):
    return [p for d in drag for p in d]


def test_text_blir_drag_inom_given_bredd():
    drag = drag_for_text("hej på dig " * 12, 100.0, 200.0, 800.0, max_rader=20)
    xs = [x for x, _ in _punkter(drag)]
    assert min(xs) >= 100.0 and max(xs) <= 900.0


def test_y_vaxer_nerat_och_borjar_vid_angiven_rad():
    ys = [y for _, y in _punkter(drag_for_text("hej", 0.0, 300.0, 800.0, max_rader=1))]
    assert 300.0 <= min(ys) and max(ys) < 300.0 + 2 * RADHOJD


def test_varje_steg_ar_kort_nog_for_en_mjuk_linje():
    for d in drag_for_text("kan", 0.0, 0.0, 800.0, max_rader=1):
        assert all(dist(a, b) <= MAX_STEG + 0.01 for a, b in zip(d, d[1:]))


@pytest.mark.parametrize("bokstav, bas, extra", [("ä", "a", 2), ("ö", "o", 2), ("å", "a", 1), ("Ä", "A", 2), ("Å", "A", 1)])
def test_svenska_bokstaver_far_sina_prickar(bokstav, bas, extra):
    assert len(drag_for_text(bokstav, 0.0, 0.0, 800.0, 1)) == len(drag_for_text(bas, 0.0, 0.0, 800.0, 1)) + extra


def test_prickarna_ligger_over_bokstaven():
    drag = drag_for_text("ä", 0.0, 0.0, 800.0, 1)
    assert max(y for _, y in drag[-1]) < min(y for _, y in drag[0])


def test_for_lang_text_kortas_till_raderna_som_far_plats():
    ett = drag_for_text("ord " * 300, 0.0, 0.0, 400.0, max_rader=2)
    ys = [y for _, y in _punkter(ett)]
    assert max(ys) < 0.0 + 3 * RADHOJD
    assert len(ett) < len(drag_for_text("ord " * 300, 0.0, 0.0, 400.0, max_rader=40))


def test_inga_rader_ger_inga_drag():
    assert drag_for_text("hej", 0.0, 0.0, 400.0, max_rader=0) == []


def test_ett_ord_bredare_an_sidan_ryms_anda():
    xs = [x for x, _ in _punkter(drag_for_text("o" * 200, 0.0, 0.0, 300.0, max_rader=30))]
    assert max(xs) <= 300.0


def test_tecken_utan_glyf_byts_eller_tas_bort():
    assert rensa_text("a—b “c” … \U0001f600") == 'a-b "c" ...'


def test_handstilen_lutar_framat_som_dagbokens_skrivstil():
    """Simon 8/11: handstilen ska likna dagbokens kopparstick. Toppen på ett l ligger långt till höger om foten."""
    punkter = _punkter(drag_for_text("l", 0.0, 0.0, 800.0, 1))
    topp, fot = min(punkter, key=lambda p: p[1]), max(punkter, key=lambda p: p[1])
    assert (topp[0] - fot[0]) / (fot[1] - topp[1]) >= 0.35


def test_nedstrecken_ar_dubbla_som_med_bred_penna():
    assert len(drag_for_text("l", 0.0, 0.0, 800.0, 1)) >= 2


@pytest.mark.parametrize("text", ["jag gick", "Tom Riddle", "fyrar syns"])
def test_lutningen_haller_sig_inom_spalten(text):
    xs = [x for x, _ in _punkter(drag_for_text(text * 6, 100.0, 0.0, 300.0, max_rader=20))]
    assert min(xs) >= 100.0 and max(xs) <= 400.0


@pytest.mark.parametrize("bredd", [200, 600, 1200])
def test_textens_hojd_rymmer_alla_drag(bredd):
    text = "Berat ligger tre timmar söder om Tirana, och gjutna fyrar syns från floden."
    hojd = textens_hojd(text, bredd)
    drag = drag_for_text(text, 0, 0, bredd, 100)
    assert max(y for d in drag for _, y in d) <= hojd < max(y for d in drag for _, y in d) + RADHOJD

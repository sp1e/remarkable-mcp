"""Handflatan som vilar på skärmen medan du skriver får aldrig rensa frågan. Fallen är mätta på plattan 8/11.

Fingrar mot menyn var små (TOUCH_MAJOR 8–12) och kom långt efter strecket. Handflator var stora (25–63), landade
inom en halv sekund efter lyftet eller märktes av skärmen som handflata (MT_TOOL_PALM).
"""
from remarkable_mcp.penna import HANDELSE, Beroringstolk, Kontakt, Pennlage, Penntolk
from remarkable_mcp.riddle import Vakt, _hantera

EV_SYN, EV_ABS = 0, 3
SLOT, STORLEK, VERKTYG, SPAR = 47, 48, 55, 57
HANDFLATA = 2

NERE = Pennlage(x=100, y=200, narvaro=True, nere=True, tryck=2000)
UPPE = Pennlage(x=100, y=200, narvaro=True)
BORTA = Pennlage(x=100, y=200)
LYFT = 0.3
DRAGET = [[(100, 200), (300, 500)]]


def _ram(*poster: tuple[int, int]) -> bytes:
    return b"".join(HANDELSE.pack(0, 0, EV_ABS, kod, varde) for kod, varde in poster) + HANDELSE.pack(0, 0, EV_SYN, 0, 0)


def _ned(spar: int, storlek: int, slot: int = 0, verktyg: int | None = None) -> bytes:
    poster = [(SLOT, slot), (SPAR, spar), *([(VERKTYG, verktyg)] if verktyg is not None else []), (STORLEK, storlek)]
    return _ram(*poster)


def _upp(slot: int = 0) -> bytes:
    return _ram((SLOT, slot), (SPAR, -1))


def _skrivet(vakt: Vakt) -> None:
    vakt.penna(UPPE, 0.0)
    vakt.penna(NERE, 0.1)
    vakt.penna(Pennlage(x=300, y=500, narvaro=True, nere=True, tryck=2000), 0.2)
    vakt.penna(UPPE, LYFT)
    vakt.penna(BORTA, 0.4)


def _vakt_med_fraga() -> Vakt:
    vakt = Vakt()
    vakt.bok(True)
    _skrivet(vakt)
    return vakt


def _beror(vakt: Vakt, data: bytes, nu: float) -> None:
    _hantera(("beroring", data), Penntolk(), vakt, nu)


def test_handflatan_som_landar_efter_lyftet_och_ligger_kvar_rensar_inte():
    """Kontakt 206: landade 0,10 s efter lyftet och låg kvar i 9,7 s. Frågan rensades efter 1,5 s."""
    vakt = _vakt_med_fraga()
    _beror(vakt, _ned(206, 50), LYFT + 0.10)
    _beror(vakt, _ram((STORLEK, 63)), LYFT + 1.6)
    _beror(vakt, _ram((STORLEK, 60)), LYFT + 5.0)
    _beror(vakt, _upp(), LYFT + 9.7)
    assert vakt.redo(100.0) == DRAGET


def test_stor_kontakt_efter_pausen_ar_en_handflata():
    """Kontakt 196: landade 2,09 s efter lyftet, med pennan utom räckhåll och TOUCH_MAJOR 25."""
    vakt = _vakt_med_fraga()
    _beror(vakt, _ned(196, 25), LYFT + 2.09)
    _beror(vakt, _upp(), LYFT + 2.19)
    assert vakt.redo(100.0) == DRAGET


def test_skarmens_handflatemarkering_racker():
    vakt = _vakt_med_fraga()
    _beror(vakt, _ned(196, 12, verktyg=HANDFLATA), LYFT + 2.09)
    _beror(vakt, _upp(), LYFT + 2.19)
    assert vakt.redo(100.0) == DRAGET


def test_kontakten_som_vaxer_till_handflata_ar_en_handflata():
    vakt = _vakt_med_fraga()
    _beror(vakt, _ned(300, 12), LYFT + 3.0)
    _beror(vakt, _ram((STORLEK, 42)), LYFT + 3.2)
    _beror(vakt, _upp(), LYFT + 4.0)
    assert vakt.redo(100.0) == DRAGET


def test_fingret_mot_menyn_parkerar_fragan_och_pdf_rutan_tar_fram_den():
    """Kontakt 212: TOUCH_MAJOR 12, 7,5 s efter lyftet."""
    vakt = _vakt_med_fraga()
    _beror(vakt, _ned(212, 12), LYFT + 7.5)
    _beror(vakt, _upp(), LYFT + 7.6)
    assert vakt.redo(100.0) is None
    vakt.knapp()
    assert vakt.redo(100.1) == DRAGET


def test_fingret_som_ligger_kvar_beslutas_nar_det_slapper():
    vakt = _vakt_med_fraga()
    _beror(vakt, _ned(212, 12), LYFT + 7.5)
    assert vakt._drag == DRAGET
    _beror(vakt, _upp(), LYFT + 8.0)
    assert vakt._drag == []


def test_handflata_och_finger_samtidigt_i_var_sin_slot():
    vakt = _vakt_med_fraga()
    _beror(vakt, _ned(1, 50, slot=0), LYFT + 0.1)
    _beror(vakt, _ned(2, 10, slot=1), LYFT + 4.0)
    _beror(vakt, _upp(slot=1), LYFT + 4.1)
    assert vakt.redo(100.0) is None


def test_tolken_klarar_poster_delade_mellan_lasningar():
    tolk = Beroringstolk()
    data = _ned(7, 30) + _upp()
    kontakter = tolk.mata(data[:30]) + tolk.mata(data[30:])
    assert kontakter == [Kontakt(slot=0, slut=False), Kontakt(slot=0, slut=True, storlek=30)]


def test_tolken_minns_verktyget_per_slot():
    """Skärmen skickar TOOL_TYPE bara när det ändras, så nästa kontakt i samma slot är också handflata."""
    tolk = Beroringstolk()
    tolk.mata(_ned(1, 30, verktyg=HANDFLATA) + _upp())
    assert tolk.mata(_ned(2, 10) + _upp())[-1] == Kontakt(slot=0, slut=True, storlek=10, handflata=True)


def test_nytt_spar_i_upptagen_slot_avslutar_den_gamla_kontakten():
    tolk = Beroringstolk()
    kontakter = tolk.mata(_ned(1, 30) + _ned(2, 10))
    assert kontakter == [Kontakt(0, False), Kontakt(0, True, 30), Kontakt(0, False)]

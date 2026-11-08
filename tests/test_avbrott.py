"""En beröring medan Claude tänker eller skriver avbryter svaret och gör det till PDF, eftersom en meny kan stå öppen.

Handflatan som vilar på skärmen ska inte göra det. Klassningen är densamma som i Vakt (mätt 8/11): en kontakt som
började medan pennan var nere eller inom 1,5 s efter lyftet, som är stor (TOUCH_MAJOR ≥ 20) eller som skärmen märker
som handflata räknas inte. Claudes eget bläck syns också i pennströmmen, så pennans lyft räknas bara utanför svaret.
"""
from remarkable_mcp.penna import BTN_BERORING, EV_KEY, HANDELSE
from remarkable_mcp.riddle import Avbrottsvakt

EV_SYN, EV_ABS = 0, 3
SLOT, STORLEK, VERKTYG, SPAR = 47, 48, 55, 57
HANDFLATA = 2
LYFT = 0.3
TANKER = LYFT + 6.5  # Vakten skickar frågan 6 s efter att pennan lämnat skärmen.


def _ram(*poster: tuple[int, int]) -> bytes:
    return b"".join(HANDELSE.pack(0, 0, EV_ABS, kod, varde) for kod, varde in poster) + HANDELSE.pack(0, 0, EV_SYN, 0, 0)


def _ned(spar: int, storlek: int, slot: int = 0, verktyg: int | None = None) -> bytes:
    return _ram((SLOT, slot), (SPAR, spar), *([(VERKTYG, verktyg)] if verktyg is not None else []), (STORLEK, storlek))


def _upp(slot: int = 0) -> bytes:
    return _ram((SLOT, slot), (SPAR, -1))


def _penna(nere: bool) -> bytes:
    return HANDELSE.pack(0, 0, EV_KEY, BTN_BERORING, int(nere)) + HANDELSE.pack(0, 0, EV_SYN, 0, 0)


def _efter_fragan() -> Avbrottsvakt:
    vakt = Avbrottsvakt()
    vakt.penna(_penna(True), 0.1)
    vakt.penna(_penna(False), LYFT)
    return vakt


def test_vilande_handflata_under_tankandet_avbryter_inte():
    """Handflatan landade under skrivandet, låg kvar i pausen och lyftes medan Claude tänkte."""
    vakt = _efter_fragan()
    assert not vakt.beroring(_ned(206, 12), LYFT + 0.1)
    vakt.svarar(True)
    assert not vakt.beroring(_ram((STORLEK, 15)), TANKER + 1.0)
    assert not vakt.beroring(_upp(), TANKER + 3.0)


def test_handflata_som_landar_medan_pennan_ar_nere_avbryter_inte():
    vakt = Avbrottsvakt()
    vakt.penna(_penna(True), 0.1)
    assert not vakt.beroring(_ned(206, 12), 0.2)
    vakt.penna(_penna(False), LYFT)
    vakt.svarar(True)
    assert not vakt.beroring(_upp(), TANKER + 1.0)


def test_stor_kontakt_under_tankandet_avbryter_inte():
    vakt = _efter_fragan()
    vakt.svarar(True)
    assert not vakt.beroring(_ned(300, 12), TANKER + 1.0)
    assert not vakt.beroring(_ram((STORLEK, 42)), TANKER + 1.2)
    assert not vakt.beroring(_upp(), TANKER + 2.0)


def test_skarmens_handflatemarkering_avbryter_inte():
    vakt = _efter_fragan()
    vakt.svarar(True)
    assert not vakt.beroring(_ned(300, 12, verktyg=HANDFLATA), TANKER + 1.0)
    assert not vakt.beroring(_upp(), TANKER + 1.1)


def test_fingertryck_under_tankandet_avbryter_nar_fingret_slapper():
    """Menyn öppnas av fingertrycket, så svaret kommer som PDF och pennan skriver aldrig i menyn."""
    vakt = _efter_fragan()
    vakt.svarar(True)
    assert not vakt.beroring(_ned(301, 12), TANKER + 1.0)
    assert vakt.beroring(_upp(), TANKER + 1.1)


def test_claudes_eget_black_gor_inte_fingret_till_handflata():
    """Claude skriver drag efter drag. Räknades de lyften skulle varje finger under svaret se ut som en handflata."""
    vakt = _efter_fragan()
    vakt.svarar(True)
    vakt.penna(_penna(True), TANKER + 2.0)
    vakt.penna(_penna(False), TANKER + 2.1)
    assert not vakt.beroring(_ned(302, 12), TANKER + 2.2)
    assert vakt.beroring(_upp(), TANKER + 2.3)


def test_handflatan_i_ett_slot_doljer_inte_fingret_i_ett_annat():
    vakt = _efter_fragan()
    assert not vakt.beroring(_ned(206, 50, slot=0), LYFT + 0.1)
    vakt.svarar(True)
    assert not vakt.beroring(_ned(303, 10, slot=1), TANKER + 1.0)
    assert vakt.beroring(_upp(slot=1), TANKER + 1.1)


def test_poster_delade_mellan_lasningar_tolkas_hela():
    vakt = _efter_fragan()
    vakt.svarar(True)
    data = _ned(304, 12) + _upp()
    assert not vakt.beroring(data[:30], TANKER + 1.0)
    assert vakt.beroring(data[30:], TANKER + 1.1)

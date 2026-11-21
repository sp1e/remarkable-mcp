"""Fingergesterna. Fångar att en vilande handflata ångrar drag, att panorering går åt fel håll och att nyp zoomar in."""
import pytest

from remarkable_mcp.gester import (
    ABS_MT_X,
    ABS_MT_Y,
    ANGRA,
    PANORERA,
    ZOOMA,
    Beroring,
    Fingertolk,
    Gesttolk,
)
from remarkable_mcp.penna import (
    ABS_MT_SLOT,
    ABS_MT_SPAR,
    ABS_MT_STORLEK,
    ABS_MT_VERKTYG,
    EV_ABS,
    EV_SYN,
    HANDELSE,
    MT_VERKTYG_HANDFLATA,
)

FINGER = 10
HANDFLATA = 40


def ner(slot, x, y, storlek=FINGER):
    return Beroring(slot, x, y, False, storlek)


def upp(slot, x=0, y=0):
    return Beroring(slot, x, y, True)


def kor(tolk, steg):
    """Varje steg är (tid, beröring). Alla gester i ordning."""
    return [gest for nu, b in steg for gest in tolk.mata(b, nu)]


def tre_fingrar(start=0.0, slut=0.2):
    return [(start, ner(0, 100, 100)), (start + 0.01, ner(1, 300, 100)), (start + 0.02, ner(2, 500, 100)),
            (slut, upp(0)), (slut + 0.01, upp(1)), (slut + 0.02, upp(2))]


def test_tre_fingrar_kort_ger_angra_en_gang():
    gester = kor(Gesttolk(), tre_fingrar())
    assert [g.typ for g in gester] == [ANGRA]


def test_tre_fingrar_som_ligger_kvar_ger_ingenting():
    assert kor(Gesttolk(), tre_fingrar(slut=2.0)) == []


def test_tva_gester_i_rad_ger_tva_angra():
    tolk = Gesttolk()
    assert len(kor(tolk, tre_fingrar() + tre_fingrar(1.0, 1.2))) == 2


def glid(dx, dy, steg=5):
    ut = [(0.0, ner(0, 100, 500)), (0.01, ner(1, 400, 500))]
    for n in range(1, steg + 1):
        t = 0.02 * n
        ut += [(t, ner(0, 100 + dx * n, 500 + dy * n)), (t, ner(1, 400 + dx * n, 500 + dy * n))]
    return ut + [(1.0, upp(0)), (1.0, upp(1))]


@pytest.mark.parametrize("dx, dy", [(30, 0), (-30, 0), (0, 30), (0, -30)])
def test_tva_fingrar_som_glider_panorerar_at_ratt_hall(dx, dy):
    gester = kor(Gesttolk(), glid(dx, dy))
    assert gester and {g.typ for g in gester} == {PANORERA}
    assert sum(g.dx for g in gester) == pytest.approx(dx * 5)
    assert sum(g.dy for g in gester) == pytest.approx(dy * 5)


def nyp(steg_px):
    """Fingrarna rör sig mot (negativt steg) eller från (positivt) varandra, lika mycket var."""
    ut = [(0.0, ner(0, 300, 500)), (0.01, ner(1, 600, 500))]
    for n in range(1, 6):
        t = 0.02 * n
        ut += [(t, ner(0, 300 - steg_px * n, 500)), (t, ner(1, 600 + steg_px * n, 500))]
    return ut + [(1.0, upp(0)), (1.0, upp(1))]


def test_nyp_zoomar_ut_och_utdrag_zoomar_in():
    ihop = kor(Gesttolk(), nyp(-20))
    isar = kor(Gesttolk(), nyp(20))
    assert ihop and all(g.typ == ZOOMA and g.faktor < 1 for g in ihop)
    assert isar and all(g.typ == ZOOMA and g.faktor > 1 for g in isar)


def test_zoomfaktorerna_ger_tillsammans_hela_andringen():
    faktor = 1.0
    for gest in kor(Gesttolk(), nyp(20)):
        faktor *= gest.faktor
    assert faktor == pytest.approx(500 / 300)


def test_handflata_ger_ingenting():
    stor = [(0.0, ner(0, 100, 100, HANDFLATA)), (0.01, ner(1, 300, 100)), (0.02, ner(2, 500, 100)),
            (0.2, upp(0)), (0.21, upp(1)), (0.22, upp(2))]
    assert kor(Gesttolk(), stor) == []


def test_kontakt_som_vaxer_till_handflata_stoppar_gesten():
    steg = glid(30, 0)
    steg.insert(2, (0.015, ner(1, 400, 500, HANDFLATA)))
    assert kor(Gesttolk(), steg) == []


def test_markt_handflata_ger_ingenting():
    steg = [(0.0, Beroring(0, 100, 100, False, FINGER, handflata=True)), (0.01, ner(1, 300, 100)),
            (0.02, ner(2, 500, 100)), (0.2, upp(0)), (0.21, upp(1)), (0.22, upp(2))]
    assert kor(Gesttolk(), steg) == []


def test_ensamt_finger_ger_ingenting():
    steg = [(0.0, ner(0, 100, 100)), (0.05, ner(0, 300, 400)), (0.1, ner(0, 600, 800)), (0.2, upp(0))]
    assert kor(Gesttolk(), steg) == []


def test_fyra_fingrar_ger_ingenting():
    steg = [(0.0, ner(n, 100 + 150 * n, 100)) for n in range(4)] + [(0.2, upp(n)) for n in range(4)]
    assert kor(Gesttolk(), steg) == []


def test_beroring_medan_pennan_ar_nere_ignoreras():
    tolk = Gesttolk()
    tolk.penna(True, 0.0)
    assert kor(tolk, tre_fingrar(0.1, 0.3)) == []


def test_beroring_strax_efter_pennans_lyft_ignoreras():
    tolk = Gesttolk()
    tolk.penna(True, 0.0)
    tolk.penna(False, 1.0)
    assert kor(tolk, tre_fingrar(1.2, 1.4)) == []
    assert [g.typ for g in kor(tolk, tre_fingrar(5.0, 5.2))] == [ANGRA]


def test_pennan_som_landar_mitt_i_gesten_stoppar_den():
    tolk = Gesttolk()
    steg = glid(30, 0)
    kor(tolk, steg[:4])
    tolk.penna(True, 0.03)
    assert kor(tolk, steg[4:]) == []


def test_tre_fingrar_som_glider_ar_inget_tryck():
    steg = [(0.0, ner(0, 100, 100)), (0.01, ner(1, 300, 100)), (0.02, ner(2, 500, 100)),
            (0.1, ner(0, 100, 400)), (0.1, ner(1, 300, 400)), (0.1, ner(2, 500, 400)),
            (0.2, upp(0)), (0.21, upp(1)), (0.22, upp(2))]
    assert kor(Gesttolk(), steg) == []


def _poster(*poster):
    return b"".join(HANDELSE.pack(0, 0, *post) for post in poster)


def test_fingertolken_laser_lage_ur_skarmens_poster():
    tolk = Fingertolk()
    data = _poster((EV_ABS, ABS_MT_SLOT, 1), (EV_ABS, ABS_MT_SPAR, 7), (EV_ABS, ABS_MT_X, 320),
                   (EV_ABS, ABS_MT_Y, 640), (EV_ABS, ABS_MT_STORLEK, 9), (EV_SYN, 0, 0))
    assert tolk.mata(data) == [Beroring(1, 320, 640, False, 9)]
    flytt = _poster((EV_ABS, ABS_MT_X, 330), (EV_SYN, 0, 0))
    assert tolk.mata(flytt[:10]) == []
    assert tolk.mata(flytt[10:]) == [Beroring(1, 330, 640, False, 9)]
    assert tolk.mata(_poster((EV_ABS, ABS_MT_SPAR, -1), (EV_SYN, 0, 0))) == [Beroring(1, 330, 640, True, 9)]


def test_fingertolken_marker_handflata():
    tolk = Fingertolk()
    data = _poster((EV_ABS, ABS_MT_SLOT, 0), (EV_ABS, ABS_MT_SPAR, 3), (EV_ABS, ABS_MT_VERKTYG, MT_VERKTYG_HANDFLATA),
                   (EV_ABS, ABS_MT_X, 5), (EV_ABS, ABS_MT_Y, 6), (EV_SYN, 0, 0))
    assert tolk.mata(data) == [Beroring(0, 5, 6, False, 0, handflata=True)]

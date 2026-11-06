"""Pennhändelser. Fångar halva poster, fel axel och drag som lämnar pennan nere."""
import pytest

from remarkable_mcp.penna import (
    ABS_AVSTAND,
    ABS_LUTNING_X,
    ABS_TRYCK,
    ABS_X,
    ABS_Y,
    BTN_BERORING,
    BTN_PENNA,
    BTN_SUDD,
    EV_ABS,
    EV_KEY,
    EV_SYN,
    HANDELSE,
    MAX_X,
    MAX_Y,
    Kalibrering,
    Penntolk,
    drag_som_paket,
    kalibrering_ur_par,
    las_kalibrering,
    spara_kalibrering,
)


def post(typ, kod, varde):
    return HANDELSE.pack(1, 2, typ, kod, varde)


def rapport():
    return post(EV_SYN, 0, 0)


def poster(data):
    return [HANDELSE.unpack_from(data, i)[2:] for i in range(0, len(data), HANDELSE.size)]


def test_post_ar_24_byte():
    assert HANDELSE.size == 24


def test_rapport_ger_lage():
    data = post(EV_KEY, BTN_PENNA, 1) + post(EV_ABS, ABS_X, 100) + post(EV_ABS, ABS_Y, 200) + rapport()
    lage = Penntolk().mata(data)[-1]
    assert (lage.x, lage.y, lage.narvaro, lage.nere) == (100, 200, True, False)


def test_inget_lage_fore_rapport():
    assert Penntolk().mata(post(EV_ABS, ABS_X, 100)) == []


def test_halv_post_sparas_till_nasta_lasning():
    tolk = Penntolk()
    data = post(EV_ABS, ABS_X, 100) + rapport()
    assert tolk.mata(data[:30]) == []
    assert tolk.mata(data[30:])[-1].x == 100


def test_beroring_tryck_och_lutning():
    data = (post(EV_KEY, BTN_BERORING, 1) + post(EV_ABS, ABS_TRYCK, 2048) + post(EV_ABS, ABS_LUTNING_X, -4500)
            + post(EV_ABS, ABS_AVSTAND, 0) + rapport())
    lage = Penntolk().mata(data)[-1]
    assert lage.nere and lage.tryck == 2048 and lage.lutning_x == -4500


def test_sudden_markeras():
    assert Penntolk().mata(post(EV_KEY, BTN_SUDD, 1) + rapport())[-1].sudd


def test_lyft_nollstaller_tryck():
    tolk = Penntolk()
    tolk.mata(post(EV_KEY, BTN_BERORING, 1) + post(EV_ABS, ABS_TRYCK, 900) + rapport())
    lage = tolk.mata(post(EV_KEY, BTN_BERORING, 0) + post(EV_ABS, ABS_TRYCK, 0) + rapport())[-1]
    assert not lage.nere and lage.tryck == 0


def test_standardkalibrering_foljer_sidans_horn():
    k = Kalibrering()
    assert k.till_enhet(-702, 0) == (0, 0)
    assert k.till_enhet(702, 1872) == (MAX_X, MAX_Y)


def test_kalibrering_loser_speglade_och_bytta_axlar():
    sida = [(-500, 100), (500, 100), (-500, 1500)]
    enhet = [(9000, 500), (9000, 7000), (1000, 500)]
    k = kalibrering_ur_par(list(zip(sida, enhet)))
    assert k.till_enhet(-500, 100) == (9000, 500)
    assert k.till_enhet(500, 100) == (9000, 7000)
    assert k.till_enhet(-500, 1500) == (1000, 500)


def test_kalibrering_med_punkter_pa_linje_nekas():
    with pytest.raises(ValueError):
        kalibrering_ur_par([((0, 0), (1, 1)), ((1, 1), (2, 2)), ((2, 2), (3, 3))])


def test_kalibrering_overlever_omstart(tmp_path):
    fil = tmp_path / "penna.json"
    spara_kalibrering(fil, Kalibrering(1, 2, 3, 4, 5, 6))
    assert las_kalibrering(fil) == Kalibrering(1, 2, 3, 4, 5, 6)


def test_saknad_kalibrering_ger_none(tmp_path):
    assert las_kalibrering(tmp_path / "saknas.json") is None


def test_drag_borjar_i_luften_och_slutar_lyft():
    alla = poster(b"".join(drag_som_paket([(10, 20), (30, 40)])))
    assert alla[0] == (EV_KEY, BTN_PENNA, 1)
    nere = alla.index((EV_KEY, BTN_BERORING, 1))
    assert (EV_ABS, ABS_X, 10) in alla[:nere]
    assert alla[-1] == (EV_SYN, 0, 0)
    assert (EV_KEY, BTN_BERORING, 0) in alla and (EV_KEY, BTN_PENNA, 0) in alla


def test_varje_paket_avslutas_med_rapport():
    for paket in drag_som_paket([(10, 20), (30, 40), (50, 60)]):
        assert poster(paket)[-1] == (EV_SYN, 0, 0)


def test_drag_tolkas_tillbaka_till_samma_punkter():
    tolk = Penntolk()
    lagen = tolk.mata(b"".join(drag_som_paket([(10, 20), (30, 40), (50, 60)])))
    nere = [(l.x, l.y) for l in lagen if l.nere]
    assert nere[0] == (10, 20) and nere[-1] == (50, 60)
    assert not lagen[-1].nere and not lagen[-1].narvaro


@pytest.mark.parametrize("punkt", [(-1, 10), (10, -1), (MAX_X + 1, 10), (10, MAX_Y + 1)])
def test_drag_utanfor_ytan_nekas(punkt):
    with pytest.raises(ValueError):
        drag_som_paket([(1, 1), punkt])


def test_tomt_drag_ger_inget():
    assert drag_som_paket([]) == []

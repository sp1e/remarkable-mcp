"""Pennhändelser. Fångar halva poster, fel axel och drag som lämnar pennan nere."""
import subprocess

import pytest

from remarkable_mcp.penna import (
    ABS_AVSTAND,
    ABS_LUTNING_X,
    ABS_LUTNING_Y,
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
    MAX_TRYCK,
    MAX_X,
    MAX_Y,
    Kalibrering,
    Penntolk,
    drag_som_paket,
    kalibrering_ur_par,
    las_kalibrering,
    Lutningsvakt,
    Pennskrivare,
    spara_kalibrering,
    sudd_som_paket,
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
    spara_kalibrering(fil, Kalibrering(6.8, 0.0, 4810.0, 0.0, 6.9, 10.0))
    assert las_kalibrering(fil) == Kalibrering(6.8, 0.0, 4810.0, 0.0, 6.9, 10.0)


def test_kalibrering_som_inte_ryms_pa_skrivytan_avvisas(tmp_path):
    fil = tmp_path / "penna.json"
    spara_kalibrering(fil, Kalibrering(1000.0, 0.0, 0.0, 0.0, 1000.0, 0.0))
    with pytest.raises(ValueError):
        las_kalibrering(fil)


@pytest.mark.parametrize("innehall", ["inte json", "{}", '{"xx": "a"}', '{"okand": 1}'])
def test_trasig_kalibrering_avvisas(tmp_path, innehall):
    fil = tmp_path / "penna.json"
    fil.write_text(innehall, encoding="utf-8")
    with pytest.raises(ValueError):
        las_kalibrering(fil)


def test_saknad_kalibrering_ger_none(tmp_path):
    assert las_kalibrering(tmp_path / "saknas.json") is None


def test_injicerade_drag_saknar_lutning():
    vakt = Lutningsvakt()
    assert not any(vakt.mata(p) for p in drag_som_paket([(10, 20), (30, 40)]))


def test_lutning_visar_en_riktig_penna():
    assert Lutningsvakt().mata(post(EV_ABS, ABS_LUTNING_X, 100) + rapport())


def test_lutning_hittas_aven_delad_mellan_block():
    vakt = Lutningsvakt()
    data = rapport() + post(EV_ABS, ABS_LUTNING_Y, 100)
    assert not vakt.mata(data[:30])
    assert vakt.mata(data[30:])


class FalskRor:
    def __init__(self, fel_efter=None):
        self.skrivet = b""
        self.fel_efter = fel_efter
        self.stangd = False

    def write(self, data):
        if self.fel_efter == 0:
            raise BrokenPipeError
        if self.fel_efter:
            self.fel_efter -= 1
        self.skrivet += data

    def flush(self):
        pass

    def close(self):
        self.stangd = True


class FalskProcess:
    def __init__(self, ror, tidsgrans=False):
        self.stdin = ror
        self.tidsgrans = tidsgrans
        self.dodad = False

    def wait(self, timeout=None):
        if self.tidsgrans and not self.dodad:
            raise subprocess.TimeoutExpired("ssh", timeout)

    def kill(self):
        self.dodad = True


def skrivare(monkeypatch, process):
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **k: process)
    return Pennskrivare("v", "n", paus_s=0)


def test_avbrutet_drag_lyfter_pennan(monkeypatch):
    process = FalskProcess(FalskRor())

    def halvt():
        paket = drag_som_paket([(10, 20), (30, 40)])
        yield from paket[:3]
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        with skrivare(monkeypatch, process) as penna:
            penna.spela(halvt())
    assert (EV_KEY, BTN_BERORING, 0) in poster(process.stdin.skrivet)
    assert (EV_KEY, BTN_PENNA, 0) in poster(process.stdin.skrivet)


def test_avbrutet_sudd_lyfter_suddet(monkeypatch):
    """Annars står suddet kvar nere i appen och nästa riktiga penndrag kan sudda."""
    process = FalskProcess(FalskRor())

    def halvt():
        yield from sudd_som_paket([(10, 20), (30, 40)])[:6]
        raise KeyboardInterrupt

    with pytest.raises(KeyboardInterrupt):
        with skrivare(monkeypatch, process) as penna:
            penna.spela(halvt())
    assert (EV_KEY, BTN_SUDD, 0) in poster(process.stdin.skrivet)


def test_fardigt_drag_lyfts_bara_en_gang(monkeypatch):
    process = FalskProcess(FalskRor())
    with skrivare(monkeypatch, process) as penna:
        penna.spela(drag_som_paket([(10, 20), (30, 40)]))
    assert poster(process.stdin.skrivet).count((EV_KEY, BTN_BERORING, 0)) == 1


def test_bruten_anslutning_lamnar_ingen_process_kvar(monkeypatch):
    process = FalskProcess(FalskRor(fel_efter=2), tidsgrans=True)
    with pytest.raises(OSError):
        with skrivare(monkeypatch, process) as penna:
            penna.spela(drag_som_paket([(10, 20), (30, 40)]))
    assert process.dodad and process.stdin.stangd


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


def test_draget_trycker_nastan_fullt():
    """Mätt 8/11: Riddles drag hade tryck 126–198 av 255 och blev tunna. Simons egna låg på 190–228."""
    tolk = Penntolk()
    lagen = tolk.mata(b"".join(drag_som_paket([(10, 20), (30, 40), (50, 60)])))
    tryck = [l.tryck for l in lagen if l.nere]
    assert tryck and min(tryck) >= 0.95 * MAX_TRYCK



def test_suddet_harmar_pennans_baksida():
    """Mätt 8/11: appen suddar bara när pennan först anmäler spetsen och sedan byter till suddet i samma rapport,
    med lutning och stort avstånd under kontakten. Penntolken ska se sudd hela tiden ytan berörs."""
    lagen = Penntolk().mata(b"".join(sudd_som_paket([(10, 20), (30, 40), (50, 60)])))
    nere = [l for l in lagen if l.nere]
    assert nere and all(l.sudd and not l.narvaro for l in nere)
    assert lagen[0].narvaro and not lagen[0].sudd
    assert not lagen[-1].sudd and not lagen[-1].nere and not lagen[-1].narvaro


def _poster(paket):
    return [(t, k, v) for d in paket for _, _, t, k, v in HANDELSE.iter_unpack(d)]


def test_suddet_skickar_lutning_och_stort_avstand():
    poster = _poster(sudd_som_paket([(10, 20), (30, 40)]))
    assert any(t == EV_ABS and k == ABS_LUTNING_X for t, k, _ in poster)
    assert any(t == EV_ABS and k == ABS_AVSTAND and v > 10000 for t, k, v in poster)


def test_varannat_sudd_har_ny_lutning():
    """Kärnan släpper ett ABS-värde som inte ändrats. Samma lutning två gånger i rad nådde aldrig appen och suddade inte."""
    lutning = lambda udda: [v for t, k, v in _poster(sudd_som_paket([(1, 1)], udda=udda)) if k == ABS_LUTNING_X]
    assert lutning(False) != lutning(True)


def test_suddet_utanfor_skrivytan_avvisas():
    with pytest.raises(ValueError):
        sudd_som_paket([(MAX_X + 1, 1)])
    assert sudd_som_paket([]) == []

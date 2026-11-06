"""Riddle. Fångar svar i fel bok, svar efter sidbyte, sudd som fråga, fel konto och en penna som fastnar."""
import json

import pytest

from remarkable_mcp.penna import Kalibrering, Pennlage
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.riddle import (
    BERORING_MARGINAL_S,
    KalibreringMisslyckades,
    FelKonto,
    INGEN_PLATS,
    PAUS_S,
    Riddle,
    Svarsfel,
    Vakt,
    claude_argv,
    kalibrera,
    kontrollera_konto,
    last_svar,
    rita_drag,
    skriv_med_pennan,
    startrad,
)

NERE = Pennlage(x=100, y=200, narvaro=True, nere=True, tryck=2000)
UPPE = Pennlage(x=100, y=200, narvaro=True)
BORTA = Pennlage(x=100, y=200)
SUDD = Pennlage(x=100, y=200, narvaro=True, nere=True, tryck=2000, sudd=True)


def _skrivet_drag(vakt, nu=0.0, sista=BORTA):
    vakt.penna(UPPE, nu)
    vakt.penna(NERE, nu + 0.1)
    vakt.penna(Pennlage(x=300, y=500, narvaro=True, nere=True, tryck=2000), nu + 0.2)
    vakt.penna(UPPE, nu + 0.3)
    vakt.penna(sista, nu + 0.4)


def test_paus_efter_skrivet_ger_draget():
    vakt = Vakt()
    _skrivet_drag(vakt)
    assert vakt.redo(0.4 + PAUS_S - 0.1) is None
    assert vakt.redo(0.4 + PAUS_S + 0.1) == [[(100, 200), (300, 500)]]


def test_pennan_i_luften_ar_ingen_paus():
    vakt = Vakt()
    _skrivet_drag(vakt, sista=UPPE)
    assert vakt.redo(100.0) is None


def test_ingen_fraga_utan_skrivet():
    vakt = Vakt()
    vakt.penna(UPPE, 0.0)
    vakt.penna(BORTA, 0.1)
    assert vakt.redo(100.0) is None


def test_sudd_som_sista_streck_ar_ingen_fraga():
    vakt = Vakt()
    _skrivet_drag(vakt)
    vakt.penna(SUDD, 0.5)
    vakt.penna(BORTA, 0.6)
    assert vakt.redo(100.0) is None


def test_beroring_efter_strecket_avbryter():
    vakt = Vakt()
    _skrivet_drag(vakt)
    vakt.beroring(0.4 + BERORING_MARGINAL_S + 0.1)
    assert vakt.redo(100.0) is None


def test_handflatan_som_slapper_direkt_efter_strecket_avbryter_inte():
    vakt = Vakt()
    _skrivet_drag(vakt)
    vakt.beroring(0.4 + BERORING_MARGINAL_S / 2)
    assert vakt.redo(100.0) is not None


def test_beroring_visar_sidbyte_och_nollstaller_botten():
    vakt = Vakt()
    vakt.notera_botten(900.0)
    _skrivet_drag(vakt)
    vakt.beroring(100.0)
    assert vakt.botten == 0.0


def test_startrad_ligger_under_lagsta_strecket():
    assert startrad(300.0, 0.0) > 300.0


def test_startrad_ligger_under_forra_svaret():
    assert startrad(300.0, 800.0) > 800.0


def test_sida_utan_plats_ger_ingen_rad():
    assert startrad(HOJD - 5.0, 0.0) == INGEN_PLATS


def test_konto_maste_vara_privat(tmp_path):
    fil = tmp_path / "claude.json"
    fil.write_text(json.dumps({"oauthAccount": {"emailAddress": "x@pm.me"}}), encoding="utf-8")
    kontrollera_konto(fil)


@pytest.mark.parametrize("innehall", [{"oauthAccount": {"emailAddress": "x@annat.se"}}, {"oauthAccount": {}}, {}])
def test_annat_konto_nekas(tmp_path, innehall):
    fil = tmp_path / "claude.json"
    fil.write_text(json.dumps(innehall), encoding="utf-8")
    with pytest.raises(FelKonto):
        kontrollera_konto(fil)


def test_saknad_kontofil_nekas(tmp_path):
    with pytest.raises(FelKonto):
        kontrollera_konto(tmp_path / "saknas.json")


def test_claude_startas_utan_verktyg_och_utan_koppling_till_andra_system():
    argv = claude_argv("claude")
    assert argv[argv.index("--tools") + 1] == ""
    assert "--strict-mcp-config" in argv and "--no-session-persistence" in argv
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert "--bare" not in argv and "--dangerously-skip-permissions" not in argv


def test_svaret_tas_ur_sista_resultatraden():
    rader = [json.dumps({"type": "system"}), json.dumps({"type": "result", "subtype": "success", "result": " Hej. "})]
    assert last_svar("\n".join(rader)) == "Hej."


@pytest.mark.parametrize("utdata", ["", "inte json", json.dumps({"type": "result", "subtype": "error", "is_error": True})])
def test_misslyckat_svar_blir_fel(utdata):
    with pytest.raises(Svarsfel):
        last_svar(utdata)


def test_drag_ritas_som_bild():
    bild = rita_drag([[(0.0, 100.0), (100.0, 100.0)]])
    assert bild.size == (BREDD, HOJD)
    assert bild.getpixel((BREDD // 2 + 50, 100)) == 0


class FalskPlatta:
    def __init__(self, oppet="bok"):
        self.oppet = oppet

    def oppet_dokument(self):
        return self.oppet


def _riddle(platta=None, svar="Hej Simon.", skriv=None, reserv=None):
    skrivna: list = []
    return (Riddle(platta or FalskPlatta(), "bok", Kalibrering(), lambda png, historik: svar,
                   skriv or (lambda drag, avbryt: skrivna.extend(drag) or True),
                   reserv or (lambda drag: None)), skrivna)


def test_svaret_skrivs_i_pennans_koordinater_under_fragan():
    riddle, skrivna = _riddle()
    vakt = Vakt()
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], vakt, lambda: False) == "skrivet"
    assert skrivna and all(0 <= x <= 9620 and 3000 < y <= 13000 for d in skrivna for x, y in d)
    assert vakt.botten > 3000 * HOJD / 13000


def test_inget_skrivs_nar_boken_inte_ar_oppen():
    riddle, skrivna = _riddle(FalskPlatta(oppet="annan"))
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False) == "fel bok"
    assert skrivna == []


@pytest.mark.parametrize("oppet", ["annan", None])
def test_handskrift_i_en_annan_bok_nar_aldrig_claude(oppet):
    fragor: list = []
    riddle = Riddle(FalskPlatta(oppet), "bok", Kalibrering(), lambda png, historik: fragor.append(png) or "Hej",
                    lambda drag, avbryt: True, lambda drag: None)
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False) == "fel bok"
    assert fragor == []


def test_boken_kontrolleras_igen_fore_skrivningen():
    class BytesUnderTiden(FalskPlatta):
        svar = iter(["bok", "annan"])

        def oppet_dokument(self):
            return next(self.svar)

    riddle, skrivna = _riddle(BytesUnderTiden())
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False) == "fel bok"
    assert skrivna == []


def test_inget_skrivs_om_simon_ror_skarmen_under_tiden():
    riddle, skrivna = _riddle()
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: True) == "avbrutet"
    assert skrivna == []


def test_den_som_fortsatter_skriva_far_inget_svar_mitt_i_tanken():
    riddle, skrivna = _riddle()
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False, lambda: True) == "fortsätter"
    assert skrivna == []


def test_fragan_ligger_kvar_nar_skribenten_fortsatter():
    vakt = Vakt()
    vakt.lagg_tillbaka([[(1, 1), (2, 2)]], 0.0)
    _skrivet_drag(vakt, nu=1.0)
    assert vakt.redo(1.4 + PAUS_S - 0.1) is None
    assert vakt.redo(1.4 + PAUS_S + 0.1) == [[(1, 1), (2, 2)], [(100, 200), (300, 500)]]


def test_tomt_svar_skriver_inget():
    riddle, skrivna = _riddle(svar="   ")
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False) == "tomt"
    assert skrivna == []


def test_full_sida_gar_till_reserven():
    reserv: list = []
    riddle, skrivna = _riddle(reserv=reserv.append)
    assert riddle.svara([[(4000, 12990), (5000, 12990)]], Vakt(), lambda: False) == "reserv"
    assert skrivna == [] and reserv


def test_utan_kalibrering_gar_svaret_till_reserven():
    reserv: list = []
    riddle = Riddle(FalskPlatta(), "bok", None, lambda png, historik: "Hej.", None, reserv.append)
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False) == "reserv"
    assert reserv


def test_tidigare_svar_foljer_med_nasta_fraga():
    historiker: list = []

    def fraga(png, historik):
        historiker.append(list(historik))
        return "Svar"

    riddle = Riddle(FalskPlatta(), "bok", Kalibrering(), fraga, lambda drag, avbryt: True, lambda drag: None)
    riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False)
    riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False)
    assert historiker == [[], ["Svar"]]


class FalskSkrivare:
    def __init__(self):
        self.spelat = []

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def spela(self, paket):
        self.spelat.append(list(paket))


def test_avbrott_lyfter_mellan_tva_drag_och_aldrig_mitt_i_ett():
    skrivare = FalskSkrivare()
    svar = iter([False, True])
    assert skriv_med_pennan(lambda: skrivare)([[(10, 10), (20, 20)], [(30, 30), (40, 40)]], lambda: next(svar)) is False
    assert len(skrivare.spelat) == 1 and skrivare.spelat[0][-1]


def test_helt_svar_skrivs_till_slut():
    skrivare = FalskSkrivare()
    assert skriv_med_pennan(lambda: skrivare)([[(10, 10), (20, 20)], [(30, 30), (40, 40)]], lambda: False) is True
    assert len(skrivare.spelat) == 2


class Punkt:
    def __init__(self, x, y):
        self.x, self.y = x, y


class Streck:
    def __init__(self, x, y):
        self.punkter, self.dx, self.dy = [Punkt(x, y)], 0.0, 0.0


class FalskBok:
    """Svarar med streck där kalibreringens riktiga avbildning hamnar."""

    def __init__(self, sann: Kalibrering | None, fyra_streck=True):
        self.sann, self.fyra = sann, fyra_streck
        self.anrop = 0

    def streck_pa_sidan(self):
        self.anrop += 1
        if self.anrop == 1:
            return [Streck(0, 0)]
        punkter = [self.sann.fran_enhet(*p) for p in self.markerade]
        return [Streck(0, 0), *[Streck(*p) for p in punkter[:4 if self.fyra else 3]]]


def test_kalibrering_hittar_spegling_och_axelbyte(tmp_path):
    sann = Kalibrering(0.0, 6.9, 100.0, -6.8, 0.0, 12000.0)
    bok = FalskBok(sann)

    def spela(punkter):
        bok.markerade = punkter

    fil = tmp_path / "penna.json"
    kalibrering = kalibrera(bok.streck_pa_sidan, spela, fil, vanta=lambda s: None)
    x, y = kalibrering.till_enhet(*sann.fran_enhet(5000, 6000))
    assert abs(x - 5000) <= 1 and abs(y - 6000) <= 1
    assert fil.exists()


def test_kalibrering_utan_nya_streck_sparar_inget(tmp_path):
    fil = tmp_path / "penna.json"
    with pytest.raises(KalibreringMisslyckades):
        kalibrera(lambda: [Streck(0, 0)], lambda punkter: None, fil, vanta=lambda s: None, forsok=3)
    assert not fil.exists()


def test_kalibrering_med_strecken_i_fel_ordning_sparar_inget(tmp_path):
    sann = Kalibrering()
    bok = FalskBok(sann)
    fel: list = []

    def spela(punkter):
        fel[:] = punkter
        bok.markerade = [punkter[0], punkter[1], punkter[3], punkter[2]]

    fil = tmp_path / "penna.json"
    with pytest.raises(KalibreringMisslyckades):
        kalibrera(bok.streck_pa_sidan, spela, fil, vanta=lambda s: None)
    assert not fil.exists()



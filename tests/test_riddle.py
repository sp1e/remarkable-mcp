"""Riddle. Fångar svar i fel bok, svar efter sidbyte, sudd som fråga, fel konto och en penna som fastnar."""
import io
import json

import pytest
from PIL import Image

from remarkable_mcp.penna import Kalibrering, Pennlage
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.tjanst import Nekad
from remarkable_mcp.riddle import (
    BERORING_MARGINAL_S,
    KalibreringMisslyckades,
    FelKonto,
    INGEN_PLATS,
    PAUS_S,
    Riddle,
    SYSTEM,
    SKISS_MISSLYCKAD,
    SYSTEM_PDF,
    Svarsfel,
    Vakt,
    claude_argv,
    claude_miljo,
    kalibrera,
    kontrollera_konto,
    last_svar,
    rita_drag,
    skriv_med_pennan,
    startrad,
    valj_bok,
)

NERE = Pennlage(x=100, y=200, narvaro=True, nere=True, tryck=2000)
UPPE = Pennlage(x=100, y=200, narvaro=True)
BORTA = Pennlage(x=100, y=200)
SUDD = Pennlage(x=100, y=200, narvaro=True, nere=True, tryck=2000, sudd=True)


def ny_vakt():
    vakt = Vakt()
    vakt.bok(True)
    return vakt


def _skrivet_drag(vakt, nu=0.0, sista=BORTA):
    vakt.penna(UPPE, nu)
    vakt.penna(NERE, nu + 0.1)
    vakt.penna(Pennlage(x=300, y=500, narvaro=True, nere=True, tryck=2000), nu + 0.2)
    vakt.penna(UPPE, nu + 0.3)
    vakt.penna(sista, nu + 0.4)


def test_paus_efter_skrivet_ger_draget():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    assert vakt.redo(0.4 + PAUS_S - 0.1) is None
    assert vakt.redo(0.4 + PAUS_S + 0.1) == [[(100, 200), (300, 500)]]


def test_streck_i_en_annan_bok_samlas_aldrig():
    vakt = Vakt()
    _skrivet_drag(vakt)
    vakt.bok(True)
    assert vakt.redo(100.0) is None


def test_bok_som_lamnas_tar_fragan_med_sig():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    vakt.bok(False)
    vakt.bok(True)
    assert vakt.redo(100.0) is None


def test_drag_som_borjade_i_en_annan_bok_foljer_inte_med():
    vakt = Vakt()
    vakt.penna(NERE, 0.0)
    vakt.bok(True)
    vakt.penna(Pennlage(x=300, y=500, narvaro=True, nere=True, tryck=2000), 0.1)
    vakt.penna(BORTA, 0.2)
    assert vakt.redo(100.0) is None


def test_pennan_i_luften_ar_ingen_paus():
    vakt = ny_vakt()
    _skrivet_drag(vakt, sista=UPPE)
    assert vakt.redo(100.0) is None


def test_ingen_fraga_utan_skrivet():
    vakt = ny_vakt()
    vakt.penna(UPPE, 0.0)
    vakt.penna(BORTA, 0.1)
    assert vakt.redo(100.0) is None


def test_sudd_som_sista_streck_ar_ingen_fraga():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    vakt.penna(SUDD, 0.5)
    vakt.penna(BORTA, 0.6)
    assert vakt.redo(100.0) is None


def test_beroring_efter_strecket_avbryter():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    vakt.beroring(0.4 + BERORING_MARGINAL_S + 0.1)
    assert vakt.redo(100.0) is None


def test_handflatan_som_slapper_direkt_efter_strecket_avbryter_inte():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    vakt.beroring(0.4 + BERORING_MARGINAL_S / 2)
    assert vakt.redo(100.0) is not None


def test_beroring_visar_sidbyte_och_nollstaller_botten():
    vakt = ny_vakt()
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


PRIVAT = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "email": "x@pm.me"}


def test_privat_konto_godkanns():
    kontrollera_konto(json.dumps(PRIVAT))


@pytest.mark.parametrize("andring", [
    {"email": "x@annat.se"}, {"email": ""}, {"authMethod": "console"}, {"apiProvider": "bedrock"}, {"loggedIn": False}])
def test_annat_konto_nekas(andring):
    with pytest.raises(FelKonto):
        kontrollera_konto(json.dumps({**PRIVAT, **andring}))


@pytest.mark.parametrize("utdata", ["", "inte json", "[]"])
def test_oklart_kontosvar_nekas(utdata):
    with pytest.raises(FelKonto):
        kontrollera_konto(utdata)


def test_claude_far_varken_nycklar_eller_anvandarens_minne():
    miljo = claude_miljo({"PATH": "p", "ANTHROPIC_API_KEY": "n", "CLAUDE_CODE_OAUTH_TOKEN": "n",
                          "ANTHROPIC_AUTH_TOKEN": "n", "ANTHROPIC_BASE_URL": "n"})
    assert miljo["PATH"] == "p" and not any(k.startswith("ANTHROPIC") or k.endswith("TOKEN") for k in miljo)
    assert miljo["CLAUDE_CODE_DISABLE_CLAUDE_MDS"] == "1" and miljo["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"


def test_claude_startas_utan_verktyg_och_utan_koppling_till_andra_system():
    argv = claude_argv("claude")
    assert argv[argv.index("--tools") + 1] == ""
    assert {"--strict-mcp-config", "--no-session-persistence", "--disable-slash-commands"} <= set(argv)
    assert argv[argv.index("--setting-sources") + 1] == "project"
    assert "--bare" not in argv and "--dangerously-skip-permissions" not in argv


def test_svaret_tas_ur_sista_resultatraden():
    rader = [json.dumps({"type": "system"}), json.dumps({"type": "result", "subtype": "success", "result": " Hej. "})]
    assert last_svar("\n".join(rader)) == "Hej."


@pytest.mark.parametrize("utdata", ["", "inte json", json.dumps({"type": "result", "subtype": "error", "is_error": True})])
def test_misslyckat_svar_blir_fel(utdata):
    with pytest.raises(Svarsfel):
        last_svar(utdata)


def test_boken_valjs_pa_namn():
    assert valj_bok([{"id": "a", "namn": "Annan"}, {"id": "b", "namn": "Riddle"}]) == "b"


@pytest.mark.parametrize("lista", [[], [{"id": "a", "namn": "Riddle"}, {"id": "b", "namn": "Riddle"}]])
def test_saknad_eller_dubblerad_bok_nekas(lista):
    with pytest.raises(Nekad):
        valj_bok(lista)


def test_drag_ritas_som_bild():
    bild = rita_drag([[(0.0, 100.0), (100.0, 100.0)]])
    assert bild.size == (BREDD, HOJD)
    assert bild.getpixel((BREDD // 2 + 50, 100)) == 0


class FalskPlatta:
    def __init__(self, oppet="bok"):
        self.oppet = oppet

    def oppet_dokument(self):
        return self.oppet

    def orientering(self):
        return "Portrait"


class UppOchNed(FalskPlatta):
    def orientering(self):
        return "InvertedPortrait"


def test_upp_och_ned_hamnar_svaret_under_fragan_som_du_ser_den():
    """Mätt 7/11: plattan vrider bilden efter sensorn, men pennans koordinater följer panelen."""
    riddle, skrivna = _riddle(UppOchNed())
    assert riddle.svara([[(4000, 10000), (5000, 10000)]], ny_vakt(), lambda: False) == "skrivet"
    assert skrivna and all(y < 10000 for d in skrivna for _, y in d)


def test_upp_och_ned_far_claude_fragan_ratt_vand():
    bilder: list = []
    riddle = Riddle(UppOchNed(), "bok", Kalibrering(), lambda png, historik: bilder.append(png) or "Hej",
                    lambda drag, avbryt: True, lambda drag: None)
    riddle.svara([[(4000, 10000), (5000, 10000)]], ny_vakt(), lambda: False)
    bild = Image.open(io.BytesIO(bilder[0])).convert("L")
    rader = [y for y in range(HOJD) if bild.crop((0, y, BREDD, y + 1)).getextrema()[0] < 100]
    assert rader and max(rader) < HOJD / 2


def test_liggande_platta_far_inget_svar():
    class Liggande(FalskPlatta):
        def orientering(self):
            return "Landscape"

    fragor: list = []
    riddle = Riddle(Liggande(), "bok", Kalibrering(), lambda png, historik: fragor.append(png) or "Hej",
                    lambda drag, avbryt: True, lambda drag: None)
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "liggande"
    assert fragor == []


def _riddle(platta=None, svar="Hej Simon.", skriv=None, reserv=None):
    skrivna: list = []
    return (Riddle(platta or FalskPlatta(), "bok", Kalibrering(), lambda png, historik: svar,
                   skriv or (lambda drag, avbryt: skrivna.extend(drag) or True),
                   reserv or (lambda drag: None)), skrivna)


def test_svaret_skrivs_i_pennans_koordinater_under_fragan():
    riddle, skrivna = _riddle()
    vakt = ny_vakt()
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], vakt, lambda: False) == "skrivet"
    assert skrivna and all(0 <= x <= 9620 and 3000 < y <= 13000 for d in skrivna for x, y in d)
    assert vakt.botten > 3000 * HOJD / 13000


def test_svaret_borjar_utanfor_appens_verktygsfalt():
    """Mätt 7/11: drag som börjar närmare vänsterkanten än 113 bildpunkter tas av verktygsfältet och ritas aldrig."""
    riddle, skrivna = _riddle(svar="Tirana är huvudstaden i Albanien och ligger mitt i landet. " * 3)
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "skrivet"
    kalibrering = Kalibrering()
    assert min(kalibrering.fran_enhet(*d[0])[0] for d in skrivna) >= 150 - BREDD / 2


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


def test_beroring_medan_claude_tanker_ger_svaret_som_pdf():
    """Mätt 8/11: Simon öppnade menyn medan Claude tänkte och svaret kastades. Pennan skriver aldrig när någon rör
    skärmen, så svaret kommer som PDF i stället."""
    reserv: list = []
    riddle, skrivna = _riddle(reserv=reserv.append)
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: True) == "reserv"
    assert skrivna == [] and reserv


def test_svar_via_ai_rutan_kommer_som_pdf():
    """Menyn kan stå öppen efter trycket, och pennan får aldrig skriva i systemets meny."""
    reserv: list = []
    riddle, skrivna = _riddle(reserv=reserv.append)
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False, som_pdf=True) == "reserv"
    assert skrivna == [] and reserv


def test_menyns_beroring_parkerar_fragan_och_ai_trycket_skickar_den():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    vakt.beroring(0.4 + BERORING_MARGINAL_S + 1.0)
    assert vakt.redo(100.0) is None
    vakt.knapp()
    assert vakt.redo(100.1) == [[(100, 200), (300, 500)]]
    assert vakt.via_knapp


def test_svar_efter_pausen_ar_inte_via_knapp():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    assert vakt.redo(100.0)
    assert not vakt.via_knapp


def test_nytt_streck_efter_beroringen_slapper_den_parkerade_fragan():
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    vakt.beroring(10.0)
    vakt.penna(UPPE, 20.0)
    vakt.penna(Pennlage(x=700, y=800, narvaro=True, nere=True, tryck=2000), 20.1)
    vakt.penna(BORTA, 20.2)
    vakt.knapp()
    assert vakt.redo(20.3) == [[(700, 800)]]


@pytest.mark.parametrize("rensa", ["sudd", "bok"])
def test_sudd_och_lamnad_bok_rensar_aven_den_parkerade_fragan(rensa):
    vakt = ny_vakt()
    _skrivet_drag(vakt)
    vakt.beroring(10.0)
    if rensa == "sudd":
        vakt.penna(SUDD, 11.0)
        vakt.penna(BORTA, 11.1)
    else:
        vakt.bok(False)
        vakt.bok(True)
    vakt.knapp()
    assert vakt.redo(100.0) is None


def test_den_som_fortsatter_skriva_far_inget_svar_mitt_i_tanken():
    riddle, skrivna = _riddle()
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False, lambda: True) == "fortsätter"
    assert skrivna == []


def test_fragan_ligger_kvar_nar_skribenten_fortsatter():
    vakt = ny_vakt()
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
    sann = Kalibrering(0.0, 5.14, 0.0, -9.26, 0.0, 6500.0)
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




def _skissriddle(svar, **andra):
    return _riddle(svar=svar, **andra)


def test_skissen_ritas_med_pennan_utanfor_verktygsfaltet():
    riddle, skrivna = _skissriddle("Här är pilen.\nSKISS\npil 0 500 1000 500")
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "skrivet"
    kalibrering = Kalibrering()
    assert skrivna and all(abs(kalibrering.fran_enhet(*p)[0]) <= BREDD / 2 - 150 for d in skrivna for p in d)


def test_skissen_syns_inte_som_text():
    historik: list = []
    riddle = Riddle(FalskPlatta(), "bok", Kalibrering(),
                    lambda png, tidigare: historik.append(list(tidigare)) or "Pilen.\nSKISS\nlinje 200 300 400 300",
                    lambda drag, avbryt: True, lambda drag: None)
    riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False)
    riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False)
    assert historik[1] == ["Pilen."]


def test_skiss_utan_text_ritas():
    riddle, skrivna = _skissriddle("SKISS\nlinje 200 300 400 300")
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "skrivet"
    assert skrivna


def test_skiss_utan_text_kraver_ingen_plats_for_text():
    riddle, skrivna = _skissriddle("SKISS\nlinje 200 300 400 300")
    assert riddle.svara([[(4000, 12990), (5000, 12990)]], Vakt(), lambda: False) == "skrivet"
    assert skrivna


def test_trasig_skiss_stoppar_inte_svaret_och_sags_i_svaret():
    fore = _skissriddle("Här är pilen.")
    fore[0].svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False)
    riddle, skrivna = _skissriddle("Här är pilen.\nSKISS\nrm -rf /")
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "skrivet"
    assert len(skrivna) > len(fore[1])


def test_enbart_trasig_skiss_ger_en_mening():
    riddle, skrivna = _skissriddle("SKISS\nrm -rf /")
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "skrivet"
    assert skrivna


def test_reserven_far_skissen():
    reserv: list = []
    riddle, skrivna = _skissriddle("Text.\nSKISS\nlinje 200 300 400 300", reserv=reserv.append)
    assert riddle.svara([[(4000, 12990), (5000, 12990)]], Vakt(), lambda: False) == "reserv"
    utan: list = []
    _skissriddle("Text.", reserv=utan.append)[0].svara([[(4000, 12990), (5000, 12990)]], Vakt(), lambda: False)
    assert skrivna == [] and len(reserv[0]) > len(utan[0])


def test_lang_text_kapar_inte_skissen():
    riddle, skrivna = _skissriddle("a " * 400 + "\nSKISS\nlinje 200 300 400 300")
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "skrivet"
    kalibrering = Kalibrering()
    assert any(abs(kalibrering.fran_enhet(*d[0])[1] - 0.3 * HOJD) < 2 for d in skrivna)


def test_svar_som_bara_ar_tecken_handstilen_saknar_kraschar_inte():
    riddle, _ = _riddle(svar="🙂")
    assert riddle.svara([[(4000, 3000), (5000, 3000)]], ny_vakt(), lambda: False) == "skrivet"


def test_system_beskriver_ritformatet():
    assert "SKISS" in SYSTEM and "1000" in SYSTEM


@pytest.mark.parametrize("system", [SYSTEM, SYSTEM_PDF], ids=["bok", "pdf"])
def test_svaret_ar_alltid_pa_brittisk_engelska(system):
    """Simon 8/11 (senare samma dag): Riddle svarar alltid på brittisk engelska, också på en fråga på svenska."""
    assert "Svara alltid på brittisk engelska" in system
    assert "också när handskriften är på svenska" in system
    assert "samma språk som" not in system
    assert "svara på svenska" not in system


@pytest.mark.parametrize("system", [SYSTEM, SYSTEM_PDF], ids=["bok", "pdf"])
def test_riddle_skriver_som_dagboken_i_boken(system):
    """Simon 8/11: Riddle ska spegla Tom Riddles dagbok i Hemligheternas kammare så långt det går."""
    assert "Tom Marvolo Riddle" in system
    assert "1943" in system
    assert "artig, lugn och vältalig" in system
    assert "presentera dig som Tom Riddle" in system


@pytest.mark.parametrize("system", [SYSTEM, SYSTEM_PDF], ids=["bok", "pdf"])
def test_rollen_andrar_aldrig_sakinnehallet(system):
    """Bokens Riddle manipulerar skribenten. Dagboken lånar bara tonen: fakta stämmer och den ber aldrig om hemligheter."""
    assert "Rollen gäller tonen och aldrig sakinnehållet" in system
    assert "aldrig efter lösenord" in system
    assert "Claude i Riddles roll" in system


def test_misslyckad_skiss_meddelas_pa_engelska():
    """Meddelandet hamnar i svaret på sidan och ska ha samma språk som svaret."""
    assert SKISS_MISSLYCKAD == "I could not draw the sketch."


def test_rutnatet_finns_bara_i_bilden_till_claude():
    bilder: list = []
    reserv: list = []
    riddle = Riddle(FalskPlatta(), "bok", None, lambda png, historik: bilder.append(png) or "Hej.", None, reserv.append)
    riddle.svara([[(4000, 3000), (5000, 3000)]], Vakt(), lambda: False)
    bild = Image.open(io.BytesIO(bilder[0]))
    assert bild.getpixel((int(BREDD * 0.1), int(HOJD * 0.95))) < 255
    assert rita_drag(reserv[0]).getpixel((int(BREDD * 0.1), int(HOJD * 0.95))) == 255

"""Bläcket sjunker in, som i Tom Riddles dagbok (Simon 8/11).

Frågan suddas när den skickas, svaret skrivs där frågan stod och sjunker in med nästa fråga. Fångar en fråga som
försvinner utan kopia, ett svar som aldrig suddas, sudd utanför skrivytan och eget sudd som räknas som en ny penna.
"""
import math

from remarkable_mcp.blacket import Arkiv, forlangd, skriv_med_suddet
from remarkable_mcp.penna import Kalibrering, Penntolk
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.riddle import EKO_S, Riddle, Vakt

FRAGA = [[(4000, 3000), (5000, 3000)], [(4200, 3400), (4800, 3400)]]


class Platta:
    def oppet_dokument(self):
        return "bok"

    def orientering(self):
        return "Portrait"


class Logg:
    def __init__(self, svar="Good evening. Who are you?", sudd_ok=True):
        self.handelser: list[tuple] = []
        self.svar = svar
        self.sudd_ok = sudd_ok

    def fraga(self, png, historik):
        self.handelser.append(("fraga",))
        return self.svar

    def skriv(self, drag, avbryt):
        self.handelser.append(("skriv", drag))
        return True

    def sudda(self, drag, avbryt):
        self.handelser.append(("sudda", drag))
        return self.sudd_ok

    def reserv(self, drag):
        self.handelser.append(("reserv",))

    def av(self, slag):
        return [h for h in self.handelser if h[0] == slag]


def _riddle(logg, arkiv=None):
    return Riddle(Platta(), "bok", Kalibrering(), logg.fraga, logg.skriv, logg.reserv,
                  sudda=lambda drag, avbryt: logg.sudda(drag, avbryt), arkiv=arkiv)


def _vakt():
    vakt = Vakt()
    vakt.bok(True)
    return vakt


def _nara(drag, punkt, tolerans=40):
    return any(math.dist(p, punkt) <= tolerans for d in drag for p in d)


def test_fragan_sjunker_in_innan_claude_svarar():
    logg = Logg()
    assert _riddle(logg).svara(FRAGA, _vakt(), lambda: False) == "skrivet"
    slag = [h[0] for h in logg.handelser]
    assert slag.index("sudda") < slag.index("fraga") < slag.index("skriv")
    suddat = logg.av("sudda")[0][1]
    assert all(_nara(suddat, p) for d in FRAGA for p in d)


def test_forra_svaret_sjunker_in_med_nasta_fraga():
    logg = Logg()
    riddle, vakt = _riddle(logg), _vakt()
    riddle.svara(FRAGA, vakt, lambda: False)
    skrivet = logg.av("skriv")[0][1]
    riddle.svara([[(3000, 9000), (3500, 9000)]], vakt, lambda: False)
    andra = logg.av("sudda")[1][1]
    assert all(_nara(andra, p) for d in skrivet for p in d)
    assert _nara(andra, (3000, 9000))


def test_svaret_borjar_dar_fragan_stod():
    logg = Logg()
    _riddle(logg).svara(FRAGA, _vakt(), lambda: False)
    topp = min(y for d in logg.av("skriv")[0][1] for _, y in d)
    assert 2800 <= topp <= 3400


def test_svar_som_lamnar_sidan_suddas_aldrig():
    """Svaret som kom som PDF står inte på sidan, så nästa fråga suddar bara sig själv."""
    logg = Logg()
    riddle, vakt = _riddle(logg), _vakt()
    riddle.svara(FRAGA, vakt, lambda: False, som_pdf=True)
    riddle.svara([[(3000, 9000), (3500, 9000)]], vakt, lambda: False)
    andra = logg.av("sudda")[1][1]
    assert not _nara(andra, (4500, 3000), tolerans=200)


def test_fragan_arkiveras_innan_den_sjunker_och_svaret_efter(tmp_path):
    logg = Logg()
    arkiv = Arkiv(tmp_path)
    _riddle(logg, arkiv).svara(FRAGA, _vakt(), lambda: False)
    bilder, texter = sorted(tmp_path.glob("*-fraga.png")), sorted(tmp_path.glob("*-svar.txt"))
    assert len(bilder) == 1 and bilder[0].read_bytes().startswith(b"\x89PNG")
    assert [t.read_text(encoding="utf-8") for t in texter] == ["Good evening. Who are you?"]


def test_avbrutet_sudd_ger_svaret_som_pdf():
    """Ett finger som stoppar suddet kan ha öppnat en meny, och pennan skriver aldrig i en meny."""
    logg = Logg()
    avbrott = {"ja": False}

    def sudda(drag, avbryt):
        avbrott["ja"] = True
        return False

    riddle = Riddle(Platta(), "bok", Kalibrering(), logg.fraga, logg.skriv, logg.reserv, sudda=sudda)
    assert riddle.svara(FRAGA, _vakt(), lambda: avbrott["ja"]) == "reserv"
    assert not logg.av("skriv")


def test_eget_sudd_gor_riddle_tyst_tills_ekot_har_kommit(monkeypatch):
    """Suddet har lutning och rör pennan. Ekot får varken avbryta svaret eller räknas som att skribenten fortsätter."""
    monkeypatch.setattr("remarkable_mcp.riddle.time.monotonic", lambda: 100.0)
    logg = Logg()
    under: list[bool] = []
    riddle = _riddle(logg)
    logg.sudda = lambda drag, avbryt: under.append(riddle.tyst(50.0)) or True
    riddle.svara(FRAGA, _vakt(), lambda: False)
    assert under == [True]
    assert riddle.tyst(100.0 + EKO_S - 0.1) and not riddle.tyst(100.0 + EKO_S + 0.1)


def test_utan_sudd_skrivs_svaret_under_fragan_som_forut():
    logg = Logg()
    riddle = Riddle(Platta(), "bok", Kalibrering(), logg.fraga, logg.skriv, logg.reserv)
    riddle.svara(FRAGA, _vakt(), lambda: False)
    assert not logg.av("sudda")
    assert min(y for d in logg.av("skriv")[0][1] for _, y in d) > 3400


def test_forlangd_nar_forbi_andarna():
    """Utan förlängningen blev en prick kvar vid streckets ände (mätt 8/11)."""
    drag = forlangd([(0.0, 100.0), (0.0, 200.0)])
    assert drag[0][1] < 100 and drag[-1][1] > 200


def test_forlangd_prick_blir_ett_kort_streck():
    drag = forlangd([(10.0, 10.0)])
    assert len(drag) >= 2 and drag[0] != drag[-1]


def test_forlangd_stannar_pa_sidan():
    drag = forlangd([(BREDD / 2 - 1, HOJD - 1), (BREDD / 2, HOJD)])
    assert all(-BREDD / 2 <= x <= BREDD / 2 and 0 <= y <= HOJD for x, y in drag)


class Penna:
    def __init__(self):
        self.paket: list[bytes] = []

    def spela(self, paket):
        self.paket.extend(paket)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None


def test_suddet_vaxlar_lutning_mellan_drag_och_anrop():
    penna = Penna()
    sudda = skriv_med_suddet(lambda: penna)
    assert sudda([[(10, 10), (20, 20)]], lambda: False)
    assert sudda([[(30, 30), (40, 40)]], lambda: False)
    lagen = Penntolk().mata(b"".join(penna.paket))
    assert all(l.sudd for l in lagen if l.nere)
    from remarkable_mcp.penna import ABS_LUTNING_X, HANDELSE
    lutning = [v for d in penna.paket for _, _, t, k, v in HANDELSE.iter_unpack(d) if k == ABS_LUTNING_X]
    assert len(lutning) == 2 and lutning[0] != lutning[1]


def test_suddet_stannar_vid_avbrott():
    penna = Penna()
    assert not skriv_med_suddet(lambda: penna)([[(10, 10)], [(20, 20)]], lambda: True)
    assert not penna.paket

"""Textlagret delas av alla sessioner som har MCP-servern. Fångar en sparad text som en annan session skriver över."""
import threading

from remarkable_mcp.lager import Textlager


def test_samtidig_sparning_tappar_ingen_text(tmp_path):
    """Session A har läst filen och väntar. Session B sparar under tiden. Utan lås skriver A sedan över B:s text."""
    fil = tmp_path / "texter.json"
    a, b = Textlager(fil), Textlager(fil)
    b_klar = threading.Event()
    las = a._las

    def langsam_lasning():
        data = las()
        b_klar.wait(timeout=0.5)
        return data

    a._las = langsam_lasning
    trad = threading.Thread(target=a.spara, args=("dok-a", "s1", "från A", "v1"))
    trad.start()

    def spara_b():
        b.spara("dok-b", "s1", "från B", "v1")
        b_klar.set()

    tb = threading.Thread(target=spara_b)
    tb.start()
    trad.join(5)
    tb.join(5)
    alla = Textlager(fil).alla()
    assert alla["dok-a"]["s1"]["text"] == "från A"
    assert alla["dok-b"]["s1"]["text"] == "från B"


def test_sparning_vantar_ut_en_lasare_som_har_filen_oppen(tmp_path):
    """Mätt 8/11: på Windows nekas os.replace medan en annan process har filen öppen, och sparningen kraschade."""
    fil = tmp_path / "texter.json"
    Textlager(fil).spara("dok", "s1", "först", "v1")
    oppen = open(fil, encoding="utf-8")
    threading.Timer(0.3, oppen.close).start()
    Textlager(fil).spara("dok", "s2", "sedan", "v1")
    assert set(Textlager(fil).alla()["dok"]) == {"s1", "s2"}


def test_tom_lagring_ger_tom_ordbok(tmp_path):
    assert Textlager(tmp_path / "saknas.json").alla() == {}

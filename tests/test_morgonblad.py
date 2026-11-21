"""Morgonbladet. Fångar fel klockslag ur kalendern, upprepningar på fel dag, ett blad som uteblir när en källa
är nere och en kalenderlänk som läcker ut i loggen."""
import logging
from datetime import date, datetime

import pypdfium2
import pytest

from remarkable_mcp.morgonblad import (
    Handelse,
    Vader,
    bygg,
    dagens_handelser,
    kor,
    rader,
    tolka_vader,
    vader_url,
)

DAG = date(2026, 11, 21)  # en lördag
NU = datetime(2026, 11, 21, 6, 30)
LANK = "https://kalender.example/hemlig-nyckel-4711/basic.ics"
LAGE = {
    "sessioner": [{"id": "a", "kort": "S1-NG"}, {"id": "b", "kort": "PX-L8"}],
    "droidrapporter": {"a": {"tid": "2026-11-21T05:51:00+01:00", "text": "Hemlig rapporttext"}},
    "rapport": {"forslag": [{"id": "f1", "rubrik": "Merga PR 3"}, {"id": "f2", "rubrik": "Besvarat"}]},
    "beslut": {"f2": {}},
}
VADERSVAR = {"daily": {"time": ["2026-11-21"], "temperature_2m_min": [-2.4], "temperature_2m_max": [3.6],
                       "precipitation_sum": [1.25], "weather_code": [71]}}


def ics(*block: str) -> str:
    return "\r\n".join(["BEGIN:VCALENDAR", "VERSION:2.0", *block, "END:VCALENDAR", ""])


def handelse(*rader_: str) -> str:
    return "\r\n".join(["BEGIN:VEVENT", *rader_, "END:VEVENT"])


def tider(text: str, dag: date = DAG) -> list[tuple[str, str]]:
    return [(h.tid, h.titel) for h in dagens_handelser(text, dag)]


def texter(rader_) -> list[str]:
    return [text for _, text in rader_]


def test_heldag_lokal_utc_och_tzid_ger_lokala_tider_i_ordning():
    text = ics(
        handelse("DTSTART;TZID=Europe/Stockholm:20261121T150000", "DTEND;TZID=Europe/Stockholm:20261121T160000",
                 "SUMMARY:Fika"),
        handelse("DTSTART:20261121T120000Z", "DTEND:20261121T123000Z", "SUMMARY:Samtal"),
        handelse("DTSTART:20261121T090000", "DTEND:20261121T100000", "SUMMARY:Frukost", "LOCATION:Köket"),
        handelse("DTSTART;VALUE=DATE:20261121", "DTEND;VALUE=DATE:20261122", "SUMMARY:Farmor fyller år"),
    )
    assert tider(text) == [("Heldag", "Farmor fyller år"), ("09.00–10.00", "Frukost"),
                           ("13.00–13.30", "Samtal"), ("15.00–16.00", "Fika")]
    assert dagens_handelser(text, DAG)[1].plats == "Köket"


def test_utc_blir_sommartid_i_juli():
    text = ics(handelse("DTSTART:20260701T080000Z", "DTEND:20260701T090000Z", "SUMMARY:Möte"))
    assert tider(text, date(2026, 7, 1)) == [("10.00–11.00", "Möte")]


def test_windows_namn_pa_tidszonen_tolkas():
    text = ics(handelse("DTSTART;TZID=W. Europe Standard Time:20261121T080000", "SUMMARY:Outlook"))
    assert tider(text) == [("08.00", "Outlook")]


def test_vikta_rader_och_escape():
    text = ics(handelse("DTSTART:20261121T090000", "SUMMARY:Lång ti", " tel med\\, komma\\noch ny rad",
                        "LOCATION:Storgatan 1\\; Åmål"))
    (h,) = dagens_handelser(text, DAG)
    assert h.titel == "Lång titel med, komma och ny rad"
    assert h.plats == "Storgatan 1; Åmål"


def test_handelse_en_annan_dag_syns_inte():
    text = ics(handelse("DTSTART:20261122T090000", "SUMMARY:I morgon"),
               handelse("DTSTART;VALUE=DATE:20261120", "DTEND;VALUE=DATE:20261121", "SUMMARY:I går"),
               handelse("DTSTART:20261120T220000", "DTEND:20261121T000000", "SUMMARY:Slutar vid midnatt"))
    assert tider(text) == []


def test_flerdagars_heldag_syns_alla_dagar():
    text = ics(handelse("DTSTART;VALUE=DATE:20261120", "DTEND;VALUE=DATE:20261123", "SUMMARY:Resa"))
    assert tider(text) == [("Heldag", "Resa")]
    assert tider(text, date(2026, 11, 23)) == []


VECKOVIS = ics(handelse(
    "DTSTART;TZID=Europe/Stockholm:20261102T180000", "DTEND;TZID=Europe/Stockholm:20261102T190000",
    "RRULE:FREQ=WEEKLY;BYDAY=MO,SA;UNTIL=20261128T225959Z",
    "EXDATE;TZID=Europe/Stockholm:20261114T180000", "SUMMARY:Träning"))


def test_veckovis_med_byday_traffar_ratt_veckodag():
    assert tider(VECKOVIS) == [("18.00–19.00", "Träning")]
    assert tider(VECKOVIS, date(2026, 11, 23)) == [("18.00–19.00", "Träning")]
    assert tider(VECKOVIS, date(2026, 11, 22)) == []


def test_veckovis_respekterar_until_och_exdate():
    assert tider(VECKOVIS, date(2026, 11, 14)) == []
    assert tider(VECKOVIS, date(2026, 11, 28)) == [("18.00–19.00", "Träning")]
    assert tider(VECKOVIS, date(2026, 11, 30)) == []
    assert tider(VECKOVIS, date(2026, 10, 31)) == []


def test_varannan_vecka_hoppar_over_mellanveckan():
    text = ics(handelse("DTSTART:20261107T100000", "RRULE:FREQ=WEEKLY;INTERVAL=2", "SUMMARY:Städning"))
    assert tider(text) == [("10.00", "Städning")]
    assert tider(text, date(2026, 11, 14)) == []


def test_daglig_med_count_och_interval():
    tre = ics(handelse("DTSTART:20261119T070000", "RRULE:FREQ=DAILY;COUNT=3", "SUMMARY:Medicin"))
    assert tider(tre) == [("07.00", "Medicin")]
    assert tider(tre, date(2026, 11, 22)) == []
    varannan = ics(handelse("DTSTART:20261119T070000", "RRULE:FREQ=DAILY;INTERVAL=2", "SUMMARY:Löpning"))
    assert tider(varannan) == [("07.00", "Löpning")]
    assert tider(varannan, date(2026, 11, 20)) == []


def test_manadsvis_och_arsvis():
    text = ics(handelse("DTSTART:20261021T120000", "RRULE:FREQ=MONTHLY", "SUMMARY:Hyra"),
               handelse("DTSTART;VALUE=DATE:20201121", "RRULE:FREQ=YEARLY", "SUMMARY:Årsdag"),
               handelse("DTSTART:20261031T120000", "RRULE:FREQ=MONTHLY", "SUMMARY:Den 31:a"))
    assert tider(text) == [("Heldag", "Årsdag"), ("12.00", "Hyra")]


def test_flyttad_forekomst_visas_inte_pa_sin_gamla_tid():
    text = ics(handelse("UID:u1", "DTSTART:20261119T070000", "RRULE:FREQ=DAILY", "SUMMARY:Stå upp"),
               handelse("UID:u1", "RECURRENCE-ID:20261121T070000", "DTSTART:20261121T093000", "SUMMARY:Sovmorgon"))
    assert tider(text) == [("09.30", "Sovmorgon")]


def test_regel_utan_stod_hoppas_over_med_varning(caplog):
    text = ics(handelse("DTSTART:20261121T100000", "RRULE:FREQ=MONTHLY;BYDAY=3SA", "SUMMARY:Tredje lördagen"),
               handelse("DTSTART:20261121T110000", "SUMMARY:Vanlig"))
    with caplog.at_level(logging.WARNING):
        assert tider(text) == [("11.00", "Vanlig")]
    assert "Tredje lördagen" not in caplog.text and caplog.records


def test_trasiga_rader_kraschar_inte(caplog):
    text = ics("SKRÄP UTAN KOLON",
               handelse("DTSTART:inte-ett-datum", "SUMMARY:Trasig"),
               handelse("SUMMARY:Saknar start"),
               handelse("DTSTART;TZID=Mars/Olympus:20261121T100000", "SUMMARY:Okänd zon"),
               "BEGIN:VEVENT\r\nDTSTART:20261121T080000\r\nSUMMARY:Oavslutad",
               handelse("DTSTART:20261121T110000", "SUMMARY:Hel",
                        "BEGIN:VALARM", "TRIGGER:-PT15M", "SUMMARY:Larm", "END:VALARM"))
    with caplog.at_level(logging.WARNING):
        assert tider(text) == [("11.00", "Hel")]
    assert tider("inte en kalender alls") == []


def test_raderna_har_rubrik_kalender_lage_och_vader():
    lista = [Handelse("Frukost", "Köket", datetime(2026, 11, 21, 9), datetime(2026, 11, 21, 10), False)]
    ut = texter(rader(DAG, lista, LAGE, Vader(-2.4, 3.6, 1.3, 71)))
    assert ut[0] == "Lördag 21 november"
    assert "09.00–10.00  Frukost (Köket)" in ut
    assert "1 beslut väntar" in ut
    assert "S1-NG  senast 05.51" in ut and "PX-L8  ingen rapport" in ut
    assert "Lätt snöfall" in ut and "−2 till 4 °C, nederbörd 1,3 mm" in ut
    assert not any("Hemlig rapporttext" in rad or "Merga PR 3" in rad for rad in ut)


def test_hogst_tio_handelser_sedan_antal_till():
    lista = [Handelse(f"Möte {i}", "", datetime(2026, 11, 21, 8, i), datetime(2026, 11, 21, 8, i), False)
             for i in range(13)]
    ut = texter(rader(DAG, lista, None, None))
    assert sum(rad.endswith(tuple(f"Möte {i}" for i in range(13))) for rad in ut) == 10
    assert "+ 3 till" in ut


def test_tom_kalender_sags_rakt_ut():
    assert "Inget i kalendern i dag" in texter(rader(DAG, [], None, None))
    assert "Kalendern gick inte att läsa" in texter(rader(DAG, None, None, None))


def test_pdf_har_en_sida_med_plattans_matt(caplog):
    lista = [Handelse(f"Möte {i} med en mycket lång titel som inte får plats på en rad " * 2, "Rum",
                      datetime(2026, 11, 21, 8, i), datetime(2026, 11, 21, 9, i), False) for i in range(15)]
    fullt = {**LAGE, "sessioner": [{"id": str(i), "kort": f"D-{i}"} for i in range(14)]}
    with caplog.at_level(logging.WARNING):
        pdf = bygg(DAG, lista, fullt, Vader(1.0, 2.0, 0.0, 3))
    dokument = pypdfium2.PdfDocument(pdf)
    bredd, hojd = dokument[0].get_size()
    assert len(dokument) == 1 and abs(bredd / hojd - 1404 / 1872) < 0.01
    bild = dokument[0].render(scale=1404 / bredd).to_pil()
    assert abs(bild.width - 1404) <= 1 and abs(bild.height - 1872) <= 1
    assert bild.convert("L").getextrema()[0] < 60, "sidan är tom"
    assert "plats" not in caplog.text


def test_vader_tolkas_och_trasigt_svar_ger_inget():
    assert tolka_vader(VADERSVAR, DAG) == Vader(-2.4, 3.6, 1.25, 71)
    assert tolka_vader(VADERSVAR, date(2026, 11, 22)) is None
    assert tolka_vader({"daily": {"time": ["2026-11-21"]}}, DAG) is None
    assert tolka_vader({"error": True}, DAG) is None


def test_vaderlanken_tar_bara_tal():
    assert "latitude=59.33" in vader_url("59.33", "18.07") and "longitude=18.07" in vader_url("59.33", "18.07")
    assert vader_url("59,33", "18.07") is None
    assert vader_url("59.33&x=1", "18.07") is None
    assert vader_url("95", "18") is None


class Kallor:
    """Injicerad hämtning. Inget test rör nätet."""

    def __init__(self, kalender=None, vader=VADERSVAR, lage=LAGE, kalenderfel=None):
        self.kalender = kalender if kalender is not None else ics(
            handelse("DTSTART:20261121T090000", "SUMMARY:Frukost"))
        self.vader, self._lage, self.kalenderfel = vader, lage, kalenderfel
        self.hamtade: list[str] = []
        self.uppladdade: list = []

    def hamta(self, url: str) -> bytes:
        import json
        self.hamtade.append(url)
        if "open-meteo" in url:
            return json.dumps(self.vader).encode("utf-8")
        if self.kalenderfel is not None:
            raise self.kalenderfel
        return self.kalender.encode("utf-8")

    def lage(self) -> dict:
        if isinstance(self._lage, Exception):
            raise self._lage
        return self._lage


@pytest.fixture
def miljo(tmp_path):
    return {"REMARKABLE_DATA": str(tmp_path), "REMARKABLE_ICS": LANK,
            "REMARKABLE_LAT": "59.33", "REMARKABLE_LON": "18.07"}


def kor_med(kallor: Kallor, miljo: dict, monkeypatch) -> list[str]:
    """Kör och svarar med bladets rader, som fångas på vägen till ritningen."""
    import remarkable_mcp.morgonblad as modul
    fangade: list = []
    akta = modul.rader

    def fanga(*argument):
        fangade.append(akta(*argument))
        return fangade[-1]

    monkeypatch.setattr(modul, "rader", fanga)
    kallor.fil = kor(miljo, NU, kallor.hamta, kallor.lage, kallor.uppladdade.append)
    return texter(fangade[-1])


def test_kor_lagger_bladet_i_utkorgen_och_pa_plattan(miljo, tmp_path, monkeypatch):
    kallor = Kallor()
    ut = kor_med(kallor, miljo, monkeypatch)
    assert kallor.fil == tmp_path / "utkorg" / "Morgonblad 2026-11-21.pdf"
    assert kallor.fil.read_bytes().startswith(b"%PDF") and kallor.uppladdade == [kallor.fil]
    assert "09.00  Frukost" in ut and "Lätt snöfall" in ut and "1 beslut väntar" in ut


def test_hk47_nere_ger_blad_anda(miljo, monkeypatch):
    kallor = Kallor(lage=ConnectionRefusedError("nej"))
    ut = kor_med(kallor, miljo, monkeypatch)
    assert "HK-47 svarar inte" in ut and kallor.fil.is_file()


def test_saknad_vaderposition_ger_blad_utan_vader(miljo, monkeypatch):
    del miljo["REMARKABLE_LAT"]
    kallor = Kallor()
    ut = kor_med(kallor, miljo, monkeypatch)
    assert "Väder" not in ut and kallor.fil.is_file()
    assert not any("open-meteo" in url for url in kallor.hamtade)


def test_webcal_hamtas_som_https(miljo, monkeypatch):
    miljo["REMARKABLE_ICS"] = LANK.replace("https://", "webcal://")
    kallor = Kallor()
    kor_med(kallor, miljo, monkeypatch)
    assert LANK in kallor.hamtade


@pytest.mark.parametrize("fel", [OSError(f"kunde inte nå {LANK}"), ValueError(f"unknown url type: {LANK}")])
def test_kalenderlanken_hamnar_aldrig_i_logg_eller_blad(fel, miljo, monkeypatch, caplog, capsys):
    kallor = Kallor(kalenderfel=fel)
    with caplog.at_level(logging.DEBUG):
        ut = kor_med(kallor, miljo, monkeypatch)
    utskrift = capsys.readouterr()
    for text in (caplog.text, "\n".join(ut), utskrift.out, utskrift.err,
                 *(str(post.exc_info) for post in caplog.records)):
        assert "hemlig-nyckel" not in text and "kalender.example" not in text
    assert "Kalendern gick inte att läsa" in ut and kallor.fil.is_file()


def test_trasigt_vadersvar_ger_blad_utan_vader(miljo, monkeypatch):
    kallor = Kallor(vader={"error": True})
    ut = kor_med(kallor, miljo, monkeypatch)
    assert "Väder" not in ut and kallor.fil.is_file()


def test_hamtningen_skickar_egen_user_agent(monkeypatch):
    """Fångar 403: Cloudflare (sp1e-flödet) nekar urllibs standardnamn Python-urllib."""
    import urllib.request

    from remarkable_mcp import morgonblad

    skickat = {}

    class Svar:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, n):
            return b"BEGIN:VCALENDAR"

    def urlopen(begaran, timeout):
        skickat["ua"] = begaran.get_header("User-agent")
        return Svar()

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    morgonblad.hamta_https("https://example.org/k.ics")
    assert skickat["ua"] and not skickat["ua"].startswith("Python-urllib")

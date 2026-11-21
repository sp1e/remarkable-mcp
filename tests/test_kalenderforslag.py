"""Handskrivna kalenderrader. Fångar fel dag, fel tid och en rad utan datum som blir en händelse."""
from datetime import date, time

from remarkable_mcp.kalenderforslag import forslag_ur_text, som_ics, tolka

LORDAG = date(2026, 11, 21)


def test_veckodag_med_klockslag():
    f = tolka("tors 14 tandläkare", LORDAG)
    assert (f.datum, f.tid, f.titel) == (date(2026, 11, 26), time(14, 0), "tandläkare")


def test_veckodag_i_dag_betyder_nasta_vecka():
    assert tolka("lördag frisör", LORDAG).datum == date(2026, 11, 28)


def test_datum_med_snedstreck_och_kl():
    f = tolka("3/12 kl 15.30 möte med Anna", LORDAG)
    assert (f.datum, f.tid, f.titel) == (date(2026, 12, 3), time(15, 30), "möte med Anna")


def test_passerat_datum_hamnar_nasta_ar():
    assert tolka("5/1 nyårsmiddag", LORDAG).datum == date(2027, 1, 5)


def test_manadsnamn():
    assert tolka("14 dec julbord", LORDAG).datum == date(2026, 12, 14)


def test_i_morgon_utan_tid_blir_heldag():
    f = tolka("i morgon handla", LORDAG)
    assert (f.datum, f.tid, f.titel) == (date(2026, 11, 22), None, "handla")


def test_rad_utan_dag_ar_ingen_handelse():
    assert tolka("köp mjölk", LORDAG) is None


def test_omojligt_datum_ar_ingen_handelse():
    assert tolka("31/2 fest", LORDAG) is None
    assert tolka("tors 25 möte", LORDAG).tid is None


def test_rad_utan_titel_ar_ingen_handelse():
    assert tolka("tors 14", LORDAG) is None


def test_flera_rader_ger_bara_de_med_dag():
    text = "tors 14 tandläkare\nköp mjölk\nfre 9 gym"
    assert [f.titel for f in forslag_ur_text(text, LORDAG)] == ["tandläkare", "gym"]


def test_ics_har_tid_och_titel():
    ics = som_ics([tolka("tors 14 tandläkare", LORDAG)])
    assert "DTSTART;TZID=Europe/Stockholm:20261126T140000" in ics
    assert "SUMMARY:tandläkare" in ics and ics.startswith("BEGIN:VCALENDAR")


def test_ics_heldag_och_skyddade_tecken():
    ics = som_ics([tolka("i morgon handla; mat, dryck", LORDAG)])
    assert "DTSTART;VALUE=DATE:20261122" in ics and r"SUMMARY:handla\; mat\, dryck" in ics


def test_kommandot_ger_forslag_med_hela_datumet():
    from remarkable_mcp.kommandon import kor
    svar = kor(["kalender"], None, None, "i morgon 9 gym\nköp mjölk")
    assert len(svar) == 1 and svar[0]["tid"] == "09:00" and svar[0]["titel"] == "gym"


def test_ics_kommandot_skriver_en_fil(tmp_path):
    from remarkable_mcp.kommandon import kor
    svar = kor(["kalender-ics"], None, None, "i morgon 9 gym", tmp_path)
    assert svar["antal"] == 1 and "SUMMARY:gym" in open(svar["fil"], encoding="utf-8").read()

from datetime import date

from remarkable_mcp.kalender import aftnar, ar_rod, helgdagar, namn_pa_dagen, nyckel_vecka, paskdagen, sidor


def test_paskdagen():
    assert paskdagen(2026) == date(2026, 4, 5)
    assert paskdagen(2027) == date(2027, 3, 28)


def test_helgdagar_2027():
    assert helgdagar(2027) == {
        date(2027, 1, 1): "Nyårsdagen", date(2027, 1, 6): "Trettondedag jul",
        date(2027, 3, 26): "Långfredagen", date(2027, 3, 28): "Påskdagen", date(2027, 3, 29): "Annandag påsk",
        date(2027, 5, 1): "Första maj", date(2027, 5, 6): "Kristi himmelsfärds dag", date(2027, 5, 16): "Pingstdagen",
        date(2027, 6, 6): "Sveriges nationaldag", date(2027, 6, 26): "Midsommardagen",
        date(2027, 11, 6): "Alla helgons dag", date(2027, 12, 25): "Juldagen", date(2027, 12, 26): "Annandag jul"}


def test_midsommar_och_alla_helgon_2026():
    assert helgdagar(2026)[date(2026, 6, 20)] == "Midsommardagen"
    assert helgdagar(2026)[date(2026, 10, 31)] == "Alla helgons dag"


def test_aftnar():
    assert aftnar(2027) == {date(2027, 6, 25): "Midsommarafton", date(2027, 12, 24): "Julafton",
                            date(2027, 12, 31): "Nyårsafton"}


def test_ar_rod_och_namn():
    assert ar_rod(date(2026, 11, 29))          # söndag
    assert ar_rod(date(2026, 12, 25))          # juldagen, fredag
    assert not ar_rod(date(2026, 12, 24))      # julafton är vardag
    assert namn_pa_dagen(date(2026, 12, 24)) == "Julafton"
    assert namn_pa_dagen(date(2026, 11, 24)) is None


def test_sidantal_och_ordning():
    s = sidor()
    assert len(s) == 477
    assert [x.slag for x in s].count("manad") == 14 and [x.slag for x in s].count("vecka") == 58
    assert [x.slag for x in s].count("dag") == 404
    assert s[0].nyckel == "oversikt" and s[1].nyckel == "manad-2026-11" and s[14].nyckel == "manad-2027-12"
    assert s[15].nyckel == "vecka-2026-48" and s[72].nyckel == "vecka-2027-52"
    assert s[73].nyckel == "dag-2026-11-23" and s[-1].nyckel == "dag-2027-12-31"
    assert len({x.nyckel for x in s}) == 477


def test_veckan_over_arsskiftet():
    assert nyckel_vecka(date(2027, 1, 3)) == "vecka-2026-53"
    assert nyckel_vecka(date(2027, 1, 4)) == "vecka-2027-01"
    vecka = next(x for x in sidor() if x.nyckel == "vecka-2026-53")
    assert vecka.forsta == date(2026, 12, 28)

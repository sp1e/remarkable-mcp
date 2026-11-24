"""Kalenderns innehåll: svenska röda dagar, aftnar och vilka sidor kalendern har.

Perioden är 23 november 2026 till och med 31 december 2027. Veckorna följer ISO 8601 med måndag först.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

START = date(2026, 11, 23)
SLUT = date(2027, 12, 31)

MANADER = ("januari", "februari", "mars", "april", "maj", "juni",
           "juli", "augusti", "september", "oktober", "november", "december")
VECKODAGAR = ("Måndag", "Tisdag", "Onsdag", "Torsdag", "Fredag", "Lördag", "Söndag")

_LORDAG = 5
_SONDAG = 6


def paskdagen(ar: int) -> date:
    """Påskdagen enligt den anonyma gregorianska algoritmen."""
    a, b, c = ar % 19, ar // 100, ar % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    manad, dag = divmod(h + l - 7 * m + 114, 31)
    return date(ar, manad, dag + 1)


def _lordagen_fran(start: date) -> date:
    """Första lördagen från och med `start`."""
    return start + timedelta(days=(_LORDAG - start.weekday()) % 7)


def helgdagar(ar: int) -> dict[date, str]:
    pask = paskdagen(ar)
    pingst = pask + timedelta(days=49)
    return {
        date(ar, 1, 1): "Nyårsdagen",
        date(ar, 1, 6): "Trettondedag jul",
        pask - timedelta(days=2): "Långfredagen",
        pask: "Påskdagen",
        pask + timedelta(days=1): "Annandag påsk",
        date(ar, 5, 1): "Första maj",
        pask + timedelta(days=39): "Kristi himmelsfärds dag",
        pingst: "Pingstdagen",
        date(ar, 6, 6): "Sveriges nationaldag",
        _lordagen_fran(date(ar, 6, 20)): "Midsommardagen",
        _lordagen_fran(date(ar, 10, 31)): "Alla helgons dag",
        date(ar, 12, 25): "Juldagen",
        date(ar, 12, 26): "Annandag jul",
    }


def aftnar(ar: int) -> dict[date, str]:
    return {
        _lordagen_fran(date(ar, 6, 20)) - timedelta(days=1): "Midsommarafton",
        date(ar, 12, 24): "Julafton",
        date(ar, 12, 31): "Nyårsafton",
    }


def namn_pa_dagen(d: date) -> str | None:
    """Helgdagens namn, annars aftonens, annars None."""
    return helgdagar(d.year).get(d) or aftnar(d.year).get(d)


def ar_rod(d: date) -> bool:
    """Söndagar och helgdagar. Aftnarna är vardagar."""
    return d.weekday() == _SONDAG or d in helgdagar(d.year)


@dataclass(frozen=True)
class Sida:
    """En sida i kalendern. `forsta` är START för översikten, den 1:a för månaden,
    måndagen för veckan och dagen för dagsidan."""

    nyckel: str
    slag: str
    forsta: date


def nyckel_dag(d: date) -> str:
    return f"dag-{d:%Y-%m-%d}"


def nyckel_vecka(d: date) -> str:
    """ISO-år och ISO-vecka för dagen `d`."""
    ar, vecka, _ = d.isocalendar()
    return f"vecka-{ar}-{vecka:02d}"


def nyckel_manad(ar: int, manad: int) -> str:
    return f"manad-{ar}-{manad:02d}"


def _manader(start: date, slut: date) -> list[Sida]:
    ut, ar, manad = [], start.year, start.month
    while (ar, manad) <= (slut.year, slut.month):
        ut.append(Sida(nyckel_manad(ar, manad), "manad", date(ar, manad, 1)))
        ar, manad = (ar + 1, 1) if manad == 12 else (ar, manad + 1)
    return ut


def _veckor(start: date, slut: date) -> list[Sida]:
    mandag, sista = start - timedelta(days=start.weekday()), slut - timedelta(days=slut.weekday())
    ut = []
    while mandag <= sista:
        ut.append(Sida(nyckel_vecka(mandag), "vecka", mandag))
        mandag += timedelta(days=7)
    return ut


def _dagar(start: date, slut: date) -> list[Sida]:
    return [Sida(nyckel_dag(start + timedelta(days=n)), "dag", start + timedelta(days=n))
            for n in range((slut - start).days + 1)]


def sidor(start: date = START, slut: date = SLUT) -> list[Sida]:
    """Översikten, månaderna, veckorna och dagarna i den ordningen."""
    return [Sida("oversikt", "oversikt", start), *_manader(start, slut), *_veckor(start, slut), *_dagar(start, slut)]

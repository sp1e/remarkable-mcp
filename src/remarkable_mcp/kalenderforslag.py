"""Handskrivna rader som "tors 14 tandläkare" blir förslag på kalenderhändelser.

Tolkningen är ren kod. Förslagen visas för användaren med hela datumet innan något hamnar i en kalender,
och det som godkänns skrivs som en ICS-fil att importera. Ingen kalender ändras härifrån.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone

VECKODAGAR = ("mån", "tis", "ons", "tor", "fre", "lör", "sön")
MANADER = ("jan", "feb", "mar", "apr", "maj", "jun", "jul", "aug", "sep", "okt", "nov", "dec")
DAG = re.compile(r"(?i)^(måndag|tisdag|onsdag|torsdag|fredag|lördag|söndag|mån|tis|ons|tors|tor|fre|lör|sön)\b\.?\s*")
RELATIV = re.compile(r"(?i)^(i\s?dag|i\s?morgon)\b\s*")
SIFFERDATUM = re.compile(r"^(\d{1,2})/(\d{1,2})\b\s*")
NAMNDATUM = re.compile(r"(?i)^(\d{1,2})\s+(jan|feb|mar|apr|maj|jun|jul|aug|sep|okt|nov|dec)[a-zåäö]*\b\.?\s*")
KLOCKA = re.compile(r"(?i)^(?:kl\.?\s*)?(\d{1,2})(?:[:.](\d{2}))?\b\s*")
MED_KL = re.compile(r"(?i)^kl\.?\s*\d|^\d{1,2}[:.]\d{2}\b")
TIMME = timedelta(hours=1)


@dataclass(frozen=True)
class Forslag:
    datum: date
    tid: time | None
    titel: str


def _kommande(ar: int, manad: int, dag: int, idag: date) -> date | None:
    """Ett datum utan år är nästa gång det inträffar."""
    for kandidat in (ar, ar + 1):
        try:
            datum = date(kandidat, manad, dag)
        except ValueError:
            return None
        if datum >= idag:
            return datum
    return None


def _datum(rad: str, idag: date) -> tuple[date | None, str, bool]:
    """Datumet, resten av raden och om en bar siffra efteråt får läsas som klockslag."""
    if treff := DAG.match(rad):
        steg = (VECKODAGAR.index(treff[1].lower()[:3]) - idag.weekday() - 1) % 7 + 1
        return idag + timedelta(days=steg), rad[treff.end():], True
    if treff := RELATIV.match(rad):
        return idag + timedelta(days="morgon" in treff[1].lower()), rad[treff.end():], True
    if treff := SIFFERDATUM.match(rad):
        return _kommande(idag.year, int(treff[2]), int(treff[1]), idag), rad[treff.end():], False
    if treff := NAMNDATUM.match(rad):
        manad = MANADER.index(treff[2].lower()) + 1
        return _kommande(idag.year, manad, int(treff[1]), idag), rad[treff.end():], False
    return None, rad, False


def _tid(rest: str, bar_siffra: bool) -> tuple[time | None, str]:
    treff = KLOCKA.match(rest)
    if not treff or not (bar_siffra or MED_KL.match(rest)):
        return None, rest
    timme, minut = int(treff[1]), int(treff[2] or 0)
    if timme > 23 or minut > 59:
        return None, rest
    return time(timme, minut), rest[treff.end():]


def tolka(rad: str, idag: date) -> Forslag | None:
    datum, rest, bar_siffra = _datum(rad.strip(), idag)
    if datum is None:
        return None
    tid, titel = _tid(rest, bar_siffra)
    titel = titel.strip(" -–:")
    if not titel or titel.isdigit():
        return None
    return Forslag(datum, tid, titel)


def forslag_ur_text(text: str, idag: date) -> list[Forslag]:
    return [f for f in (tolka(rad, idag) for rad in text.splitlines()) if f]


def _skyddad(text: str) -> str:
    return text.replace("\\", "\\\\").replace(";", r"\;").replace(",", r"\,")


def som_ics(forslag: list[Forslag], nu: datetime | None = None) -> str:
    """En kalenderfil att importera. Händelser med tid blir en timme långa."""
    stampel = (nu or datetime.now(timezone.utc)).strftime("%Y%m%dT%H%M%SZ")
    rader = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//remarkable-mcp//kalenderforslag//SV"]
    for nummer, f in enumerate(forslag):
        rader += ["BEGIN:VEVENT", f"UID:{stampel}-{nummer}@remarkable-mcp", f"DTSTAMP:{stampel}"]
        if f.tid is None:
            rader += [f"DTSTART;VALUE=DATE:{f.datum:%Y%m%d}", f"DTEND;VALUE=DATE:{f.datum + timedelta(days=1):%Y%m%d}"]
        else:
            start = datetime.combine(f.datum, f.tid)
            rader += [f"DTSTART;TZID=Europe/Stockholm:{start:%Y%m%dT%H%M%S}",
                      f"DTEND;TZID=Europe/Stockholm:{start + TIMME:%Y%m%dT%H%M%S}"]
        rader += [f"SUMMARY:{_skyddad(f.titel)}", "END:VEVENT"]
    return "\r\n".join([*rader, "END:VCALENDAR", ""])

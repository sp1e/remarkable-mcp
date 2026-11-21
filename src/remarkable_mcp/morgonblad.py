"""remarkable-morgonblad: dagens blad som PDF på plattan.

En sida med datum, dagens kalender, läget i HK-47 och väderprognosen. Varje källa får falla utan att bladet
uteblir. Kalenderlänken är hemlig, så fel vid hämtningen loggas bara med feltypen och aldrig med adressen.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import sys
import urllib.parse
import urllib.request
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone, tzinfo
from pathlib import Path
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw

from remarkable_mcp.beslutsblad import DPI, HkKlient, _typsnitt
from remarkable_mcp.panel import sammanfatta
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.server import datamapp
from remarkable_mcp.uppladdning import Avvisad, ladda_upp
from remarkable_mcp.viloskarm import HK47_PRIVAT

TIDSZON = "Europe/Stockholm"
MELLANEUROPA = {"Europe/Stockholm", "Europe/Oslo", "Europe/Copenhagen", "Europe/Berlin", "Europe/Paris",
                "Europe/Amsterdam", "Europe/Madrid", "Europe/Rome", "Europe/Vienna", "Europe/Zurich",
                "Europe/Brussels", "Europe/Prague", "Europe/Warsaw", "Europe/Budapest", "CET"}
WINDOWSZONER = {"W. Europe Standard Time": "Europe/Stockholm", "Romance Standard Time": "Europe/Paris",
                "Central Europe Standard Time": "Europe/Prague", "Central European Standard Time": "Europe/Warsaw",
                "GMT Standard Time": "Europe/London", "FLE Standard Time": "Europe/Helsinki",
                "Eastern Standard Time": "America/New_York", "Pacific Standard Time": "America/Los_Angeles"}
VECKODAGAR = ("Måndag", "Tisdag", "Onsdag", "Torsdag", "Fredag", "Lördag", "Söndag")
MANADER = ("januari", "februari", "mars", "april", "maj", "juni", "juli", "augusti", "september", "oktober",
           "november", "december")
BYDAY = ("MO", "TU", "WE", "TH", "FR", "SA", "SU")
REGELDELAR = {"FREQ", "INTERVAL", "UNTIL", "COUNT", "BYDAY", "WKST", "BYMONTHDAY", "BYMONTH"}
VARAKTIGHET = re.compile(r"P(?:(\d+)W)?(?:(\d+)D)?(?:T(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?)?")
ESCAPE = re.compile(r"\\(.)")
MAX_STEG = 50_000
MAX_HANDELSER = 10
MAX_DROIDER = 7
MAX_SVAR = 5 * 1024 * 1024
VADERTJANST = "https://api.open-meteo.com/v1/forecast"
VADERKODER = {0: "Klart", 1: "Mest klart", 2: "Halvklart", 3: "Mulet", 45: "Dimma", 48: "Dimma med rimfrost",
              51: "Lätt duggregn", 53: "Duggregn", 55: "Tätt duggregn", 56: "Underkylt duggregn",
              57: "Tätt underkylt duggregn", 61: "Lätt regn", 63: "Regn", 65: "Kraftigt regn",
              66: "Underkylt regn", 67: "Kraftigt underkylt regn", 71: "Lätt snöfall", 73: "Snöfall",
              75: "Kraftigt snöfall", 77: "Kornsnö", 80: "Lätta regnskurar", 81: "Regnskurar",
              82: "Kraftiga regnskurar", 85: "Snöbyar", 86: "Kraftiga snöbyar", 95: "Åska",
              96: "Åska med hagel", 99: "Åska med kraftigt hagel"}
KANT = 90
STILAR = {"rubrik": (92, 150), "avsnitt": (54, 104), "rad": (40, 56)}  # typsnittsstorlek och radhöjd

logg = logging.getLogger(__name__)


class Ostodd(Exception):
    """Kalenderposten använder något bladet inte kan räkna på. Posten hoppas över."""


def _sista_sondag(ar: int, manad: int) -> datetime:
    sista = datetime(ar, manad, 31)
    return sista - timedelta(days=(sista.weekday() + 1) % 7)


class _Mellaneuropa(tzinfo):
    """CET och CEST enligt EU-regeln. Windows saknar tidszonsdata när paketet tzdata inte är installerat."""

    def dst(self, dt: datetime | None) -> timedelta:
        if dt is None:
            return timedelta(0)
        naiv = dt.replace(tzinfo=None)
        start = _sista_sondag(naiv.year, 3).replace(hour=2)
        slut = _sista_sondag(naiv.year, 10).replace(hour=3)
        dubbel_timme = slut - timedelta(hours=1) <= naiv < slut and dt.fold
        return timedelta(hours=1) if start <= naiv < slut and not dubbel_timme else timedelta(0)

    def utcoffset(self, dt: datetime | None) -> timedelta:
        return timedelta(hours=1) + self.dst(dt)

    def tzname(self, dt: datetime | None) -> str:
        return "CEST" if self.dst(dt) else "CET"

    def fromutc(self, dt: datetime) -> datetime:
        utc = dt.replace(tzinfo=None)
        sommar = _sista_sondag(utc.year, 3).replace(hour=1) <= utc < _sista_sondag(utc.year, 10).replace(hour=1)
        return dt + timedelta(hours=2 if sommar else 1)


def _zon(namn: str) -> tzinfo:
    namn = WINDOWSZONER.get(namn, namn)
    try:
        return ZoneInfo(namn)
    except (KeyError, ValueError, OSError) as fel:
        if namn in MELLANEUROPA:
            return _Mellaneuropa()
        if namn.upper() in ("UTC", "ETC/UTC", "GMT"):
            return timezone.utc
        raise Ostodd("okänd tidszon") from fel


def _lokal(tid: datetime) -> datetime:
    return tid.astimezone(_zon(TIDSZON)).replace(tzinfo=None)


@dataclass(frozen=True)
class Handelse:
    """En förekomst i dag, med lokala klockslag."""
    titel: str
    plats: str
    start: datetime
    slut: datetime
    heldag: bool

    @property
    def tid(self) -> str:
        if self.heldag:
            return "Heldag"
        return f"{self.start:%H.%M}–{self.slut:%H.%M}" if self.slut > self.start else f"{self.start:%H.%M}"


@dataclass(frozen=True)
class Vader:
    lagst: float
    hogst: float
    nederbord: float
    kod: int


@dataclass(frozen=True)
class _Regel:
    frekvens: str
    steg: int
    antal: int | None
    till: datetime | None
    dagar: tuple[int, ...]


@dataclass(frozen=True)
class _Serie:
    titel: str
    plats: str
    start: datetime
    langd: timedelta
    heldag: bool
    regel: _Regel | None
    undantag: frozenset[datetime]
    uid: str
    ersatter: datetime | None


Rad = tuple[str, dict[str, str], str]


def _vik_upp(text: str) -> list[str]:
    """En rad som börjar med blanksteg fortsätter raden före."""
    rader: list[str] = []
    for rad in text.replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        if rad[:1] in (" ", "\t") and rader:
            rader[-1] += rad[1:]
        elif rad.strip():
            rader.append(rad)
    return rader


def _dela(rad: str) -> Rad | None:
    """Namn, parametrar och värde. Kolon inom citattecken hör till parametern."""
    i_citat = False
    for plats, tecken in enumerate(rad):
        if tecken == '"':
            i_citat = not i_citat
        elif tecken == ":" and not i_citat:
            namn, *parametrar = rad[:plats].split(";")
            par = (p.partition("=") for p in parametrar)
            return namn.strip().upper(), {k.strip().upper(): v.strip('"') for k, _, v in par}, rad[plats + 1:]
    return None


def _block(text: str) -> list[list[Rad]]:
    """Raderna i varje VEVENT. Larm och annat som ligger inuti en händelse räknas inte."""
    ut: list[list[Rad]] = []
    aktuell: list[Rad] | None = None
    djup = 0
    for rad in _vik_upp(text):
        delad = _dela(rad)
        if delad is None:
            logg.warning("Hoppar över en kalenderrad utan kolon.")
        elif delad[0] == "BEGIN" and delad[2].strip().upper() == "VEVENT":
            if aktuell is not None:
                logg.warning("Hoppar över en kalenderhändelse som aldrig avslutas.")
            aktuell, djup = [], 0
        elif delad[0] == "BEGIN" and aktuell is not None:
            djup += 1
        elif delad[0] == "END" and aktuell is not None and djup:
            djup -= 1
        elif delad[0] == "END" and aktuell is not None:
            ut.append(aktuell)
            aktuell = None
        elif aktuell is not None and not djup:
            aktuell.append(delad)
    if aktuell is not None:
        logg.warning("Hoppar över en kalenderhändelse som aldrig avslutas.")
    return ut


def _text(varde: str) -> str:
    """Tar bort escape-tecknen. En radbrytning blir ett blanksteg, eftersom bladet har en rad per händelse."""
    return " ".join(ESCAPE.sub(lambda t: "\n" if t.group(1) in "nN" else t.group(1), varde).split())


def _tid(varde: str, parametrar: Mapping[str, str]) -> tuple[datetime, bool]:
    """Lokal tid utan tidszon, och om värdet är ett helt datum."""
    varde = varde.strip()
    if parametrar.get("VALUE", "").upper() == "DATE" or len(varde) == 8:
        return datetime.strptime(varde, "%Y%m%d"), True
    naiv = datetime.strptime(varde.rstrip("Zz"), "%Y%m%dT%H%M%S")
    if varde[-1] in "Zz":
        return _lokal(naiv.replace(tzinfo=timezone.utc)), False
    if "TZID" in parametrar:
        return _lokal(naiv.replace(tzinfo=_zon(parametrar["TZID"]))), False
    return naiv, False


def _varaktighet(varde: str) -> timedelta:
    traff = VARAKTIGHET.fullmatch(varde.strip().upper())
    if traff is None or not any(traff.groups()):
        raise Ostodd("okänd varaktighet")
    veckor, dagar, timmar, minuter, sekunder = (int(v or 0) for v in traff.groups())
    return timedelta(weeks=veckor, days=dagar, hours=timmar, minutes=minuter, seconds=sekunder)


def _regel(varde: str, start: datetime) -> _Regel:
    """Det bladet inte kan räkna på ger Ostodd, hellre än en händelse på fel dag."""
    delar = dict(d.split("=", 1) for d in varde.strip().upper().split(";") if "=" in d)
    frekvens = delar.get("FREQ", "")
    dagar = tuple(d for d in delar.get("BYDAY", "").split(",") if d)
    till = _tid(delar["UNTIL"], {}) if "UNTIL" in delar else None
    steg = int(delar.get("INTERVAL", "1"))
    hinder = (
        set(delar) - REGELDELAR, frekvens not in ("DAILY", "WEEKLY", "MONTHLY", "YEARLY"), steg < 1,
        dagar and frekvens != "WEEKLY", any(d not in BYDAY for d in dagar),
        frekvens == "WEEKLY" and steg > 1 and delar.get("WKST", "MO") != "MO",
        "BYMONTHDAY" in delar and (frekvens in ("DAILY", "WEEKLY") or delar["BYMONTHDAY"] != str(start.day)),
        "BYMONTH" in delar and (frekvens != "YEARLY" or delar["BYMONTH"] != str(start.month)),
    )
    if any(hinder):
        raise Ostodd("upprepningsregel utan stöd")
    return _Regel(frekvens, steg, int(delar["COUNT"]) if "COUNT" in delar else None,
                  till[0] + timedelta(days=1, microseconds=-1) if till and till[1] else till and till[0],
                  tuple(sorted(BYDAY.index(d) for d in dagar)))


def _serie(block: list[Rad]) -> _Serie | None:
    """None för en inställd händelse. ValueError och Ostodd för en post som inte går att tolka."""
    falt = {namn: (par, varde) for namn, par, varde in reversed(block)}
    if falt.get("STATUS", ({}, ""))[1].strip().upper() == "CANCELLED":
        return None
    if "DTSTART" not in falt:
        raise ValueError("DTSTART saknas")
    start, heldag = _tid(falt["DTSTART"][1], falt["DTSTART"][0])
    if "DTEND" in falt:
        langd = _tid(falt["DTEND"][1], falt["DTEND"][0])[0] - start
    elif "DURATION" in falt:
        langd = _varaktighet(falt["DURATION"][1])
    else:
        langd = timedelta(days=1) if heldag else timedelta(0)
    undantag = frozenset(_tid(v, par)[0] for namn, par, varde in block if namn == "EXDATE"
                         for v in varde.split(",") if v.strip())
    ersatter = _tid(falt["RECURRENCE-ID"][1], falt["RECURRENCE-ID"][0])[0] if "RECURRENCE-ID" in falt else None
    regel = _regel(falt["RRULE"][1], start) if "RRULE" in falt else None
    return _Serie(_text(falt.get("SUMMARY", ({}, ""))[1]) or "(utan titel)", _text(falt.get("LOCATION", ({}, ""))[1]),
                  start, max(langd, timedelta(0)), heldag, regel, undantag, falt.get("UID", ({}, ""))[1].strip(),
                  ersatter)


def _manadssteg(start: datetime, manader: int) -> Iterator[datetime]:
    """Samma dag i månaden. Månader som saknar dagen hoppas över, som i kalenderprogrammen."""
    nr = 0
    while True:
        index = start.month - 1 + nr * manader
        try:
            yield start.replace(year=start.year + index // 12, month=index % 12 + 1)
        except ValueError:
            pass
        nr += 1


def _kandidater(start: datetime, regel: _Regel) -> Iterator[datetime]:
    """Starttider i stigande ordning, utan slut. Den som läser avgör när det räcker."""
    if regel.frekvens in ("MONTHLY", "YEARLY"):
        yield from _manadssteg(start, regel.steg * (12 if regel.frekvens == "YEARLY" else 1))
    dagar = (regel.dagar or (start.weekday(),)) if regel.frekvens == "WEEKLY" else (0,)
    grund = start - timedelta(days=start.weekday()) if regel.frekvens == "WEEKLY" else start
    period = timedelta(weeks=regel.steg) if regel.frekvens == "WEEKLY" else timedelta(days=regel.steg)
    nr = 0
    while True:
        for dag in dagar:
            kandidat = grund + nr * period + timedelta(days=dag)
            if kandidat >= start:
                yield kandidat
        nr += 1


def _starter(serie: _Serie, dag_slut: datetime) -> Iterator[datetime]:
    """Seriens starttider fram till dagens slut. COUNT räknar också de förekomster som EXDATE tar bort."""
    if serie.regel is None:
        if serie.start < dag_slut:
            yield serie.start
        return
    for nr, kandidat in enumerate(_kandidater(serie.start, serie.regel)):
        if nr >= MAX_STEG:
            logg.warning("En upprepad kalenderhändelse har för många förekomster och räknades inte klart.")
            return
        if (kandidat >= dag_slut or (serie.regel.antal is not None and nr >= serie.regel.antal)
                or (serie.regel.till is not None and kandidat > serie.regel.till)):
            return
        if kandidat not in serie.undantag:
            yield kandidat


def _serier(ics: str) -> list[_Serie]:
    ut: list[_Serie] = []
    for block in _block(ics):
        try:
            serie = _serie(block)
        except (ValueError, Ostodd) as fel:
            logg.warning("Hoppar över en kalenderhändelse: %s.", fel if isinstance(fel, Ostodd) else "trasig post")
            continue
        if serie is not None:
            ut.append(serie)
    return ut


def dagens_handelser(ics: str, dag: date) -> list[Handelse]:
    """Händelser som pågår någon gång under dagen, heldagar först och sedan i tidsordning."""
    borjan = datetime.combine(dag, time())
    slut = borjan + timedelta(days=1)
    serier = _serier(ics)
    flyttade = {(s.uid, s.ersatter) for s in serier if s.ersatter is not None}
    ut: list[Handelse] = []
    for serie in serier:
        for start in _starter(serie, slut):
            pagar = start >= borjan or start + serie.langd > borjan
            if pagar and not (serie.regel is not None and (serie.uid, start) in flyttade):
                ut.append(Handelse(serie.titel, serie.plats, start, start + serie.langd, serie.heldag))
    return sorted(ut, key=lambda h: (not h.heldag, h.start if not h.heldag else borjan, h.titel))


def vader_url(latitud: str, longitud: str) -> str | None:
    """None när positionen inte är två rimliga tal. Värdena kommer ur miljön och hamnar i en adress."""
    try:
        lat, lon = float(latitud), float(longitud)
    except ValueError:
        return None
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return None
    fraga = urllib.parse.urlencode({
        "latitude": f"{lat:.4f}".rstrip("0").rstrip("."), "longitude": f"{lon:.4f}".rstrip("0").rstrip("."),
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum,weather_code",
        "timezone": TIDSZON, "forecast_days": 2})
    return f"{VADERTJANST}?{fraga}"


def tolka_vader(svar: object, dag: date) -> Vader | None:
    """Dagens rad ur Open-Meteos svar, eller None när svaret inte har den."""
    try:
        daglig = svar["daily"]
        plats = daglig["time"].index(dag.isoformat())
        lagst, hogst, nederbord, kod = (daglig[falt][plats] for falt in (
            "temperature_2m_min", "temperature_2m_max", "precipitation_sum", "weather_code"))
        return Vader(float(lagst), float(hogst), float(nederbord or 0), int(kod))
    except (KeyError, IndexError, TypeError, ValueError, AttributeError) as fel:
        logg.warning("Vädersvaret gick inte att tolka: %s.", type(fel).__name__)
        return None


def _grader(varde: float) -> str:
    return str(round(varde)).replace("-", "−")


def _lagesrader(lage: Mapping | None, datum: date) -> list[str]:
    """Antal och tider. Förslagens rubriker och rapporternas text stannar på datorn."""
    if lage is None:
        return ["HK-47 svarar inte"]
    panel = sammanfatta(lage, datetime.combine(datum, time()))
    droider = [f"{d['namn']}  senast {d['senast']}" if d["senast"] else f"{d['namn']}  ingen rapport"
               for d in panel["droider"]]
    visade = droider if len(droider) <= MAX_DROIDER else droider[:MAX_DROIDER - 1]
    rest = [f"+ {len(droider) - len(visade)} till"] if len(droider) > len(visade) else []
    nod = ["Nödläge: reservdroiderna är väckta"] if panel["nodlage"] else []
    return [f"{len(panel['vantar'])} beslut väntar", *nod, *visade, *rest]


def _kalenderrader(handelser: list[Handelse] | None) -> list[str]:
    if handelser is None:
        return ["Kalendern gick inte att läsa"]
    if not handelser:
        return ["Inget i kalendern i dag"]
    ut = [f"{h.tid}  {h.titel}" + (f" ({h.plats})" if h.plats else "") for h in handelser[:MAX_HANDELSER]]
    return ut + ([f"+ {len(handelser) - MAX_HANDELSER} till"] if len(handelser) > MAX_HANDELSER else [])


def rader(datum: date, handelser: list[Handelse] | None, lage: Mapping | None,
          vader: Vader | None) -> list[tuple[str, str]]:
    """Bladets rader som stil och text, uppifrån och ned. Utan väder finns ingen väderdel."""
    ut = [("rubrik", f"{VECKODAGAR[datum.weekday()]} {datum.day} {MANADER[datum.month - 1]}"),
          ("avsnitt", "Kalender"), *(("rad", text) for text in _kalenderrader(handelser)),
          ("avsnitt", "HK-47"), *(("rad", text) for text in _lagesrader(lage, datum))]
    if vader is not None:
        nederbord = f"{vader.nederbord:.1f}".replace(".", ",")
        ut += [("avsnitt", "Väder"), ("rad", VADERKODER.get(vader.kod, f"Väderkod {vader.kod}")),
               ("rad", f"{_grader(vader.lagst)} till {_grader(vader.hogst)} °C, nederbörd {nederbord} mm")]
    return ut


def _kapa(rita: ImageDraw.ImageDraw, text: str, typsnitt, bredd: int) -> str:
    if rita.textlength(text, font=typsnitt) <= bredd:
        return text
    while text and rita.textlength(text.rstrip() + "…", font=typsnitt) > bredd:
        text = text[:-1]
    return text.rstrip() + "…"


def bygg(datum: date, handelser: list[Handelse] | None, lage: Mapping | None, vader: Vader | None) -> bytes:
    """PDF med en sida i plattans mått. None betyder att källan inte svarade, för väder att delen utgår."""
    bild = Image.new("L", (BREDD, HOJD), 255)
    rita = ImageDraw.Draw(bild)
    y = KANT
    for stil, text in rader(datum, handelser, lage, vader):
        storlek, hojd = STILAR[stil]
        if y + hojd > HOJD - KANT // 2:
            logg.warning("Allt får inte plats på morgonbladet. Resten utgår.")
            break
        typsnitt = _typsnitt(storlek)
        if stil == "avsnitt":
            rita.line((KANT, y + 28, BREDD - KANT, y + 28), fill=0, width=3)
            y += 40
            hojd -= 40
        rita.text((KANT, y), _kapa(rita, text, typsnitt, BREDD - 2 * KANT), font=typsnitt, fill=0)
        y += hojd
    ut = io.BytesIO()
    bild.save(ut, format="PDF", resolution=DPI)
    return ut.getvalue()


def hamta_https(url: str) -> bytes:
    """Felen härifrån kan innehålla adressen. Den som anropar får bara logga feltypen."""
    if not url.lower().startswith("https://"):
        raise ValueError("Bara https hämtas.")
    # Cloudflare nekar urllibs standardnamn Python-urllib med 403 (sp1e-flödet, mätt 21/11).
    begaran = urllib.request.Request(url, headers={"User-Agent": "remarkable-mcp/1.0"})
    with urllib.request.urlopen(begaran, timeout=30) as svar:
        return svar.read(MAX_SVAR)


def _hamta_kalender(miljo: Mapping[str, str], dag: date, hamta: Callable[[str], bytes]) -> list[Handelse] | None:
    lank = miljo.get("REMARKABLE_ICS", "").strip()
    if not lank:
        logg.warning("REMARKABLE_ICS är inte satt. Bladet byggs utan kalender.")
        return None
    if lank.lower().startswith("webcal://"):
        lank = "https://" + lank[len("webcal://"):]
    try:
        return dagens_handelser(hamta(lank).decode("utf-8", errors="replace"), dag)
    except (OSError, ValueError) as fel:
        logg.warning("Kalendern gick inte att hämta: %s.", type(fel).__name__)
        return None


def _hamta_vader(miljo: Mapping[str, str], dag: date, hamta: Callable[[str], bytes]) -> Vader | None:
    url = vader_url(miljo.get("REMARKABLE_LAT", ""), miljo.get("REMARKABLE_LON", ""))
    if url is None:
        return None
    try:
        return tolka_vader(json.loads(hamta(url).decode("utf-8")), dag)
    except (OSError, ValueError) as fel:
        logg.warning("Vädret gick inte att hämta: %s.", type(fel).__name__)
        return None


def _hamta_lage(hamta_lage: Callable[[], Mapping]) -> Mapping | None:
    try:
        lage = hamta_lage()
    except (OSError, ValueError) as fel:
        logg.warning("HK-47 svarar inte: %s.", type(fel).__name__)
        return None
    return lage if isinstance(lage, Mapping) else None


def kor(miljo: Mapping[str, str], nu: datetime, hamta: Callable[[str], bytes],
        hamta_lage: Callable[[], Mapping], lagg_pa_plattan: Callable[[Path], None]) -> Path:
    """Hämtar, bygger, skriver bladet i utkorgen och lägger det på plattan.

    Svarar inte plattan ligger filen kvar i utkorgen och felet går vidare.
    """
    dag = nu.date()
    pdf = bygg(dag, _hamta_kalender(miljo, dag, hamta), _hamta_lage(hamta_lage), _hamta_vader(miljo, dag, hamta))
    fil = datamapp(miljo) / "utkorg" / f"Morgonblad {dag:%Y-%m-%d}.pdf"
    fil.parent.mkdir(parents=True, exist_ok=True)
    fil.write_bytes(pdf)
    lagg_pa_plattan(fil)
    return fil


def main() -> int:
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    miljo = os.environ
    klient = HkKlient(miljo.get("REMARKABLE_HK47", HK47_PRIVAT))
    try:
        fil = kor(miljo, datetime.now(_zon(TIDSZON)), hamta_https, klient.lage, ladda_upp)
        print(json.dumps({"fil": str(fil), "pa_plattan": True}, ensure_ascii=False))
    except (PlattanSvararInte, Avvisad, OSError) as fel:
        print(str(fel), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

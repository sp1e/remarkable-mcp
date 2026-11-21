"""Gör en webbartikel till en PDF i plattans sidformat, så att den går att läsa utan skärm."""
from __future__ import annotations

import ipaddress
import logging
import re
import socket
import urllib.error
import urllib.request
from bisect import bisect_right
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import lru_cache
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urljoin, urlsplit

from PIL import Image, ImageDraw, ImageFont

from remarkable_mcp.rendering import BREDD, HOJD

MAX_BYTE = 5 * 1024 * 1024
TIDSGRANS_S = 20
MAX_HOPP = 5
OMDIRIGERING = {301, 302, 303, 307, 308}
AGENT = "Mozilla/5.0 (compatible; artikel-till-lasplatta)"
HOPPA = {"script", "style", "nav", "header", "footer", "aside", "form", "noscript", "template"}
OMRADEN = ("article", "main")
NIVA = {"p": 0, "li": 0, "h1": 1, "h2": 2, "h3": 3}
PUNKT = "• "
PUNKTER_PER_TUM = 226
MARGINAL_PX = 110
STORLEK = {0: 34, 1: 64, 2: 48, 3: 40}
RADAVSTAND = 1.4
STYCKELUFT = 0.6
MAX_SIDOR = 400
JPEG_KVALITET = 90
TYPSNITT = (r"C:\Windows\Fonts\georgia.ttf", r"C:\Windows\Fonts\times.ttf", "DejaVuSerif.ttf", "DejaVuSans.ttf")
MAX_NAMN = 80
FORBJUDNA_TECKEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVERADE = {"CON", "PRN", "AUX", "NUL", *(f"COM{n}" for n in range(1, 10)), *(f"LPT{n}" for n in range(1, 10))}
RESERVNAMN = "artikel"

logg = logging.getLogger(__name__)


class ArtikelFel(Exception):
    """Artikeln gick inte att hämta eller göra om. Meddelandet är skrivet för att visas för användaren."""


class SparradAdress(ArtikelFel):
    """Adressen pekar in i det egna nätet, dit servern inte ska hämta åt någon."""


class IngenBrodtext(ArtikelFel):
    """Sidan har ingen text att läsa, till exempel för att den byggs av skript."""


@dataclass(frozen=True)
class Stycke:
    """Nivå 0 är brödtext, 1–3 är rubriker."""
    text: str
    niva: int = 0


@dataclass(frozen=True)
class Artikel:
    rubrik: str
    stycken: tuple[Stycke, ...]


class _IngenOmdirigering(urllib.request.HTTPRedirectHandler):
    """Varje hopp ska kontrolleras mot spärren, så urllib får inte följa dem själv."""

    def redirect_request(self, *_argument, **_flaggor):
        return None


def _oppna(url: str, tidsgrans: float):
    oppnare = urllib.request.build_opener(_IngenOmdirigering)
    begaran = urllib.request.Request(url, headers={"User-Agent": AGENT, "Accept": "text/html,application/xhtml+xml"})
    try:
        return oppnare.open(begaran, timeout=tidsgrans)
    except urllib.error.HTTPError as svar:
        return svar


def _sla_upp(vard: str) -> list[str]:
    try:
        return [post[4][0] for post in socket.getaddrinfo(vard, None)]
    except OSError as fel:
        raise ArtikelFel("Adressen gick inte att slå upp.") from fel


def _kontrollera(url: str, sla_upp: Callable[[str], list[str]]) -> None:
    """Nekar allt som inte är en publik webbadress. Varje adress bakom namnet räknas, inte bara den första."""
    try:
        delar = urlsplit(url)
        vard = delar.hostname
    except ValueError:
        vard = None
    if vard is None or delar.scheme not in ("http", "https"):
        raise ArtikelFel("Bara adresser som börjar med http:// eller https:// går att hämta.")
    try:
        adresser = [ipaddress.ip_address(vard)]
    except ValueError:
        adresser = [ipaddress.ip_address(text.split("%")[0]) for text in sla_upp(vard)]
    for adress in adresser:
        adress = getattr(adress, "ipv4_mapped", None) or adress
        if not adress.is_global or adress.is_multicast:
            raise SparradAdress("Adressen pekar på en lokal eller privat maskin och hämtas inte.")
    if not adresser:
        raise SparradAdress("Adressen gick inte att slå upp.")


def _begar(url: str, oppna: Callable, tidsgrans: float) -> tuple[int, object, bytes]:
    try:
        svar = oppna(url, tidsgrans)
        try:
            return svar.status, svar.headers, svar.read(MAX_BYTE + 1)
        finally:
            svar.close()
    except (urllib.error.URLError, OSError) as fel:
        logg.warning("Hämtningen av artikeln misslyckades: %s", type(fel).__name__)
        raise ArtikelFel("Sidan gick inte att hämta. Kontrollera adressen och nätet.") from fel


def _avkoda(data: bytes, typ: str) -> str:
    """Teckenkodningen ur svarshuvudet, annars ur sidans egen meta-tagg, annars UTF-8."""
    for kalla in (typ, data[:2048].decode("ascii", "replace")):
        traff = re.search(r"charset\s*=\s*[\"']?([\w.:-]+)", kalla, re.IGNORECASE)
        if traff:
            try:
                return data.decode(traff.group(1), "replace")
            except LookupError:
                logg.warning("Okänd teckenkodning på sidan: %s", traff.group(1))
    return data.decode("utf-8", "replace")


def hamta(url: str, oppna: Callable = _oppna, sla_upp: Callable[[str], list[str]] = _sla_upp,
          tidsgrans: float = TIDSGRANS_S) -> str:
    """Sidans HTML. Varje omdirigering kontrolleras på nytt, så att en publik adress inte kan peka vidare inåt."""
    for _ in range(MAX_HOPP + 1):
        _kontrollera(url, sla_upp)
        status, huvuden, data = _begar(url, oppna, tidsgrans)
        if status in OMDIRIGERING and huvuden.get("Location"):
            url = urljoin(url, huvuden.get("Location"))
            continue
        if status != 200:
            raise ArtikelFel(f"Sidan svarade med status {status}.")
        if len(data) > MAX_BYTE:
            raise ArtikelFel(f"Sidan är större än {MAX_BYTE // (1024 * 1024)} MB.")
        typ = huvuden.get("Content-Type") or ""
        if typ and "html" not in typ.lower() and not typ.lower().startswith("text/"):
            raise ArtikelFel("Adressen leder inte till en webbsida med text.")
        return _avkoda(data, typ)
    raise ArtikelFel("Sidan skickar vidare i för många omdirigeringar.")


class _Lasare(HTMLParser):
    """Samlar textblock och minns om de låg i <article> eller <main>. Entiteter avkodas av HTMLParser."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.block: list[tuple[str, str, frozenset[str]]] = []
        self.titel = ""
        self._hoppar = 0
        self._djup = dict.fromkeys(OMRADEN, 0)
        self._tagg: str | None = None
        self._text: list[str] = []
        self._i_titel = False

    def spola(self) -> None:
        text = " ".join("".join(self._text).split())
        if self._tagg and text:
            self.block.append((self._tagg, text, frozenset(o for o in OMRADEN if self._djup[o])))
        self._tagg, self._text = None, []

    def handle_starttag(self, tag, attrs):
        if tag in HOPPA or tag in OMRADEN or tag in NIVA:
            self.spola()
        if tag in HOPPA:
            self._hoppar += 1
        elif tag in OMRADEN:
            self._djup[tag] += 1
        elif tag in NIVA:
            self._tagg = tag
        elif tag == "br":
            self._text.append(" ")
        elif tag == "title" and not self.titel:
            self._i_titel = True

    def handle_endtag(self, tag):
        if tag in HOPPA:
            self._hoppar = max(0, self._hoppar - 1)
        elif tag in OMRADEN:
            self.spola()
            self._djup[tag] = max(0, self._djup[tag] - 1)
        elif tag in NIVA:
            self.spola()
        elif tag == "title":
            self._i_titel = False

    def handle_data(self, data):
        if self._i_titel:
            self.titel += data
        elif self._tagg and not self._hoppar:
            self._text.append(data)


def _har_brodtext(block: list[tuple[str, str, frozenset[str]]]) -> bool:
    return any(NIVA[tagg] == 0 for tagg, _, _ in block)


def utdrag(html: str) -> Artikel:
    """Rubrik och brödtext. <article> går före <main>, som går före hela sidan."""
    lasare = _Lasare()
    lasare.feed(html)
    lasare.close()
    lasare.spola()
    urval = [[b for b in lasare.block if omrade in b[2]] for omrade in OMRADEN] + [lasare.block]
    valda = next((block for block in urval if _har_brodtext(block)), None)
    if valda is None:
        raise IngenBrodtext("Sidan har ingen brödtext att läsa. Den kan kräva inloggning eller byggas av skript.")
    rubriker = [text for tagg, text, _ in valda + lasare.block if tagg == "h1"]
    rubrik = rubriker[0] if rubriker else " ".join(lasare.titel.split()) or RESERVNAMN.capitalize()
    stycken = [Stycke(PUNKT + text if tagg == "li" else text, NIVA[tagg]) for tagg, text, _ in valda]
    if Stycke(rubrik, 1) in stycken:
        stycken.remove(Stycke(rubrik, 1))
    return Artikel(rubrik, tuple(stycken))


@lru_cache(maxsize=None)
def _typsnitt(storlek: int) -> ImageFont.ImageFont | ImageFont.FreeTypeFont:
    """Ett typsnitt med å, ä och ö. Windows egna först, sedan det Pillow kan hitta, sist Pillows inbyggda."""
    for namn in TYPSNITT:
        try:
            return ImageFont.truetype(namn, storlek)
        except OSError:
            continue
    logg.warning("Inget av typsnitten %s hittades, Pillows inbyggda används.", ", ".join(TYPSNITT))
    return ImageFont.load_default(storlek)


def _bryt(text: str, typsnitt, bredd: int) -> Iterator[str]:
    """Rader som ryms på bredden. Ord som är bredare än raden delas, hellre än att de ritas utanför sidan."""
    rad = ""
    for ord_ in text.split():
        while typsnitt.getlength(ord_) > bredd:
            if rad:
                yield rad
                rad = ""
            ryms = max(1, bisect_right(range(1, len(ord_) + 1), bredd, key=lambda n: typsnitt.getlength(ord_[:n])))
            yield ord_[:ryms]
            ord_ = ord_[ryms:]
        forslag = f"{rad} {ord_}".strip()
        if rad and typsnitt.getlength(forslag) > bredd:
            yield rad
            forslag = ord_
        rad = forslag
    if rad:
        yield rad


def _rader(artikel: Artikel) -> Iterator[tuple[int, str, bool]]:
    """Storlek, text och om raden inleder ett stycke."""
    for stycke in (Stycke(artikel.rubrik, 1), *artikel.stycken):
        storlek = STORLEK.get(stycke.niva, STORLEK[0])
        for nummer, rad in enumerate(_bryt(stycke.text, _typsnitt(storlek), BREDD - 2 * MARGINAL_PX)):
            yield storlek, rad, nummer == 0


def _sidor(artikel: Artikel) -> list[Image.Image]:
    sidor: list[Image.Image] = []
    rita = None
    y = HOJD
    for storlek, rad, forst in _rader(artikel):
        hojd = round(storlek * RADAVSTAND)
        if forst and y > MARGINAL_PX:
            y += round(storlek * STYCKELUFT)
        if y + hojd > HOJD - MARGINAL_PX:
            if len(sidor) == MAX_SIDOR:
                raise ArtikelFel(f"Artikeln blir längre än {MAX_SIDOR} sidor.")
            sidor.append(Image.new("L", (BREDD, HOJD), 255))
            rita = ImageDraw.Draw(sidor[-1])
            y = MARGINAL_PX
        rita.text((MARGINAL_PX, y), rad, font=_typsnitt(storlek), fill=0)
        y += hojd
    return sidor


def som_pdf(artikel: Artikel, fil: Path) -> None:
    """En gråskalebild per sida. Pillow packar dem som JPEG; hög kvalitet håller kanterna rena runt texten."""
    sidor = _sidor(artikel)
    if not sidor:
        raise IngenBrodtext("Artikeln har ingen text att sätta på sidan.")
    sidor[0].save(Path(fil), format="PDF", save_all=True, append_images=sidor[1:], resolution=PUNKTER_PER_TUM,
                  quality=JPEG_KVALITET)


def _filnamn(rubrik: str) -> str:
    """Ett namn Windows godtar. Å, ä och ö är tillåtna i filnamn och får stå kvar."""
    namn = " ".join(FORBJUDNA_TECKEN.sub(" ", rubrik).split())[:MAX_NAMN].strip(" .")
    if namn.split(".")[0].upper() in RESERVERADE:
        namn = f"_{namn}"
    return f"{namn or RESERVNAMN}.pdf"


def skicka(url: str, utkorg: Path, oppna: Callable = _oppna, sla_upp: Callable[[str], list[str]] = _sla_upp,
           tidsgrans: float = TIDSGRANS_S) -> Path:
    """Hämtar artikeln och lägger den som PDF i utkorgen, färdig att ladda upp till plattan."""
    artikel = utdrag(hamta(url, oppna, sla_upp, tidsgrans))
    utkorg = Path(utkorg)
    utkorg.mkdir(parents=True, exist_ok=True)
    fil = utkorg / _filnamn(artikel.rubrik)
    som_pdf(artikel, fil)
    return fil

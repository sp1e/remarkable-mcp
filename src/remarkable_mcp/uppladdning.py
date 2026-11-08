"""Lägger en PDF eller EPUB på plattan via USB-webben, den väg plattan själv erbjuder."""
from __future__ import annotations

import logging
import urllib.error
import urllib.request
import uuid
from pathlib import Path

from remarkable_mcp.platta import PlattanSvararInte

TYPER = {".pdf": "application/pdf", ".epub": "application/epub+zip"}
MAX_UPPLADDNING = 100 * 1024 * 1024
TIDSGRANS_S = 180
HJALP = ("USB-webben svarar inte. Uppladdning kräver kabel, också när plattan nås över Wi-Fi. Slå på webben "
         "under Settings > Storage > USB web interface och kontrollera att plattan är vaken och ansluten med USB.")

logg = logging.getLogger(__name__)


class Avvisad(Exception):
    """Filen får inte laddas upp. Meddelandet är skrivet för att visas för användaren."""


def _sakert_namn(namn: str) -> str:
    return namn.replace('"', "'").replace("\r", "").replace("\n", "")


def _multipart(namn: str, typ: str, data: bytes) -> tuple[str, bytes]:
    grans = uuid.uuid4().hex
    rubrik = (f'--{grans}\r\nContent-Disposition: form-data; name="file"; filename="{_sakert_namn(namn)}"\r\n'
              f"Content-Type: {typ}\r\n\r\n")
    return grans, rubrik.encode("utf-8") + data + f"\r\n--{grans}--\r\n".encode()


def _kontrollera(fil: Path) -> str:
    typ = TYPER.get(fil.suffix.lower())
    if typ is None:
        raise Avvisad("Bara .pdf och .epub går att ladda upp.")
    if not fil.is_file():
        raise Avvisad("Filen finns inte.")
    if fil.stat().st_size > MAX_UPPLADDNING:
        raise Avvisad("Filen är större än 100 MiB.")
    return typ


def i_utkorgen(sokvag: str, utkorg: Path) -> Path:
    """Filen i utkorgen. Nätverkssökvägar avvisas innan filsystemet rörs, så att inget mejlar iväg inloggningen."""
    if sokvag.replace("/", "\\").startswith("\\\\"):
        raise Avvisad("Nätverkssökvägar går inte att ladda upp.")
    rot = Path(utkorg).resolve()
    fil = (rot / sokvag).resolve()
    if fil == rot or not fil.is_relative_to(rot):
        raise Avvisad(f"Filen måste ligga i utkorgen: {rot}")
    return fil


def ladda_upp(fil: Path, vard: str = "10.11.99.1", tidsgrans: float = TIDSGRANS_S) -> None:
    """Listar rotmappen först: plattan lägger filen i den mapp som listades senast."""
    fil = Path(fil)
    typ = _kontrollera(fil)
    grans, kropp = _multipart(fil.name, typ, fil.read_bytes())
    bas = f"http://{vard}"
    oppnare = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    begaran = urllib.request.Request(f"{bas}/upload", data=kropp, method="POST", headers={
        "Content-Type": f"multipart/form-data; boundary={grans}", "Origin": bas, "Referer": f"{bas}/"})
    try:
        with oppnare.open(f"{bas}/documents/", timeout=tidsgrans) as svar:
            svar.read()
        with oppnare.open(begaran, timeout=tidsgrans) as svar:
            svar.read()
    except (urllib.error.URLError, OSError) as fel:
        logg.warning("Uppladdning till %s misslyckades: %s", vard, type(fel).__name__)
        raise PlattanSvararInte(HJALP) from fel

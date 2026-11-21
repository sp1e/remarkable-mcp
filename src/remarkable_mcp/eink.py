"""Plattan som e-ink-skärm för datorn: ett fönster i Windows visas som stillbild på plattan.

Datorn fångar fönstret, skalar det till plattans mått och serverar det på 127.0.0.1. Plattans app når servern bara
genom en omvänd ssh-tunnel, så bilden lämnar aldrig datorn utom genom tunneln till plattan. Servern svarar bara på
GET /version och GET /skarm.png. Plattan frågar efter versionen och hämtar bilden först när den är ny, och en ny
version kommer bara när fönstret synbart ändrats. Fönstret fångas när plattan frågar, aldrig i bakgrunden.
"""
from __future__ import annotations

import argparse
import hashlib
import io
import logging
import os
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit

from PIL import Image, ImageChops

from remarkable_mcp.panel import tunnel_argv as _panelens_tunnel_argv
from remarkable_mcp.panel import tunnelvakt

ADRESS = "127.0.0.1"
PORT = 4751
PLATTA = (1404, 1872)
MAX_FORSTORING = 2.0     # ett litet fönster blir suddigt om det dras ut mer än så
GRANIVAER = 16           # plattan visar inte fler, och få nivåer ger en liten PNG
JAMFOR = (64, 86)        # miniatyren som avgör om fönstret ändrats
PIXELTROSKEL = 6         # så många gråsteg (av 255) måste en miniatyrpunkt flytta sig för att räknas
ANDEL_ANDRAD = 0.0015    # andel av miniatyrens punkter som måste ha ändrats: 9 av 5 504, en markör ger högst 4
FANGST_PAUS_S = 1.0      # fönstret fångas högst så här ofta

Ram = tuple[int, int, int, int]
logg = logging.getLogger(__name__)


class FonsterSaknas(Exception):
    """Inget synligt fönster har den sökta texten i titeln."""


def _ram(user32, dwm, hwnd) -> Ram:
    """DWM ger ramen utan den osynliga kant som GetWindowRect räknar med i Windows 10 och 11."""
    from ctypes import byref, sizeof, wintypes

    rekt = wintypes.RECT()
    if dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, byref(rekt), sizeof(rekt)) != 0:
        user32.GetWindowRect(wintypes.HWND(hwnd), byref(rekt))
    return rekt.left, rekt.top, rekt.right, rekt.bottom


def _dolt(dwm, hwnd) -> bool:
    """Fönster på ett annat virtuellt skrivbord räknas som synliga av IsWindowVisible men är dolda av DWM."""
    from ctypes import byref, sizeof, wintypes

    dold = wintypes.DWORD()
    return dwm.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, byref(dold), sizeof(dold)) == 0 and dold.value != 0


def _lista_fonster() -> list[tuple[str, Ram]]:
    """Synliga toppfönster med titel, överst först: EnumWindows går i Z-ordning."""
    import ctypes
    from ctypes import wintypes

    user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
    funna: list[tuple[str, Ram]] = []

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def besok(hwnd, _):
        handtag = wintypes.HWND(hwnd)
        if user32.IsWindowVisible(handtag) and not user32.IsIconic(handtag) and not _dolt(dwm, hwnd):
            langd = user32.GetWindowTextLengthW(handtag)
            if langd:
                titel = ctypes.create_unicode_buffer(langd + 1)
                user32.GetWindowTextW(handtag, titel, langd + 1)
                funna.append((titel.value, _ram(user32, dwm, hwnd)))
        return True

    user32.EnumWindows(besok, 0)
    return funna


def _grabba(ram: Ram) -> Image.Image:
    from PIL import ImageGrab

    return ImageGrab.grab(bbox=ram, all_screens=True)


def _dpi_medveten() -> None:
    """Utan detta får processen skalade koordinater på en skärm med 125 eller 150 % och fångar fel yta."""
    import ctypes

    if not ctypes.windll.user32.SetProcessDpiAwarenessContext(ctypes.c_void_p(-4)):
        logg.warning("DPI-läget gick inte att sätta. På en skalad skärm kan fel yta fångas.")


def fanga_fonster(titel_del: str, lista: Callable[[], list[tuple[str, Ram]]] = _lista_fonster,
                  grabba: Callable[[Ram], Image.Image] = _grabba) -> Image.Image:
    """Fångar det översta synliga fönstret vars titel innehåller texten, oavsett skiftläge."""
    sokt = titel_del.casefold()
    for titel, ram in lista():
        if sokt in titel.casefold() and ram[2] > ram[0] and ram[3] > ram[1]:
            return grabba(ram)
    raise FonsterSaknas(f"Hittar inget synligt fönster med ”{titel_del}” i titeln.")


def for_plattan(bild: Image.Image, liggande: bool = False) -> bytes:
    """PNG i gråskala som ryms på plattan. Skalningen görs här så att plattan slipper räkna.

    En bild som är mindre än plattan förstoras till plattans mått, men högst MAX_FORSTORING gånger.
    """
    gra = bild.convert("L")
    if liggande:
        gra = gra.rotate(90, expand=True)
    faktor = min(PLATTA[0] / gra.width, PLATTA[1] / gra.height, MAX_FORSTORING)
    matt = (max(1, round(gra.width * faktor)), max(1, round(gra.height * faktor)))
    if matt != gra.size:
        gra = gra.resize(matt, Image.LANCZOS)
    steg = 256 // GRANIVAER
    palett = Image.frombytes("P", gra.size, gra.point(lambda v: v // steg).tobytes())
    palett.putpalette([niva * 255 // (GRANIVAER - 1) for niva in range(GRANIVAER) for _ in "rgb"])
    ut = io.BytesIO()
    palett.save(ut, "PNG", optimize=True, bits=4)
    return ut.getvalue()


def _miniatyr(bild: Image.Image) -> Image.Image:
    return bild.convert("L").resize(JAMFOR, Image.BOX)


def _andrad(visad: Image.Image, ny: Image.Image) -> bool:
    """En blinkande markör flyttar för få miniatyrpunkter för att nå tröskeln, en ny textrad når den."""
    skillnad = ImageChops.difference(visad, ny).point(lambda v: 255 if v >= PIXELTROSKEL else 0)
    return skillnad.histogram()[255] >= ANDEL_ANDRAD * JAMFOR[0] * JAMFOR[1]


class Bildkalla:
    """Senaste bild och dess hash. Fångar bara när någon frågar, och högst en gång per FANGST_PAUS_S.

    Jämförelsen görs mot den bild plattan redan visar, så små ändringar som växer når till slut fram.
    """

    def __init__(self, fanga: Callable[[], Image.Image], liggande: bool = False,
                 klocka: Callable[[], float] = time.monotonic) -> None:
        self._fanga, self._liggande, self._klocka = fanga, liggande, klocka
        self._las = threading.Lock()
        self._senast: float | None = None
        self._fel: Exception | None = None
        self._visad: Image.Image | None = None
        self._matt: tuple[int, int] | None = None
        self._png = b""
        self._hash = ""

    def _uppdatera(self) -> None:
        nu = self._klocka()
        if self._senast is not None and nu - self._senast < FANGST_PAUS_S:
            return
        self._senast = nu
        try:
            bild = self._fanga()
        except (FonsterSaknas, OSError) as fel:
            self._fel = fel
            return
        self._fel = None
        miniatyr = _miniatyr(bild)
        if self._visad is None or bild.size != self._matt or _andrad(self._visad, miniatyr):
            self._png = for_plattan(bild, self._liggande)
            self._hash = hashlib.sha256(self._png).hexdigest()[:12]
            self._visad, self._matt = miniatyr, bild.size

    def version(self) -> str:
        """Kort hash av bilden. Det är den här frågan som får fönstret att fångas på nytt."""
        with self._las:
            self._uppdatera()
            if self._fel is not None:
                raise self._fel
            return self._hash

    def bild(self) -> bytes:
        """Bilden som hör till senaste versionen. Fångar bara om ingen bild finns än."""
        with self._las:
            if not self._png:
                self._uppdatera()
            if self._fel is not None:
                raise self._fel
            return self._png


def bygg_hanterare(kalla: Bildkalla) -> type[BaseHTTPRequestHandler]:
    """Host-kontrollen stoppar en annan webbplats som pekar sitt namn på 127.0.0.1."""

    class Hanterare(BaseHTTPRequestHandler):
        def _svara(self, kod: int, typ: str, data: bytes) -> None:
            self.send_response(kod)
            self.send_header("Content-Type", typ)
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _text(self, kod: int, text: str) -> None:
            self._svara(kod, "text/plain; charset=utf-8", text.encode("utf-8"))

        def _neka(self) -> None:
            self.send_response(405)
            self.send_header("Allow", "GET")
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_POST = do_PUT = do_DELETE = do_PATCH = _neka

        def _fonster(self, vag: str) -> None:
            try:
                if vag == "/version":
                    self._text(200, kalla.version())
                else:
                    self._svara(200, "image/png", kalla.bild())
            except FonsterSaknas as fel:
                self._text(503, str(fel))
            except OSError as fel:
                logg.warning("Fönstret gick inte att fånga: %s", fel)
                self._text(503, "Skärmen går inte att fånga just nu, så fönstret visas inte.")

        def do_GET(self) -> None:
            port = self.server.server_port
            vag = urlsplit(self.path).path
            if self.headers.get("Host") not in (f"{ADRESS}:{port}", f"localhost:{port}"):
                self._text(403, "Fel adress.")
            elif vag in ("/version", "/skarm.png"):
                self._fonster(vag)
            else:
                self._text(404, "Finns inte.")

        def log_message(self, format: str, *args) -> None:
            logg.debug(format, *args)

    return Hanterare


def tunnel_argv(vard: str, nyckel: str, ssh: str) -> list[str]:
    """Panelens tunnel med den här serverns port, så att ssh-flaggorna bara står på ett ställe."""
    argv = _panelens_tunnel_argv(vard, nyckel, ssh)
    argv[argv.index("-R") + 1] = f"{ADRESS}:{PORT}:{ADRESS}:{PORT}"
    return argv


def main() -> int:
    from remarkable_mcp.server import ssh_nyckel, vard

    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    val = argparse.ArgumentParser(description="Visar ett fönster på datorn som stillbild på plattan.")
    val.add_argument("--fonster", required=True, metavar="TEXT", help="Text som finns i fönstrets titel.")
    val.add_argument("--liggande", action="store_true", help="Rotera 90° så att ett brett fönster fyller plattan.")
    val.add_argument("--utan-tunnel", action="store_true", help="Kör bara servern, till exempel mot emulatorn.")
    argument = val.parse_args()
    miljo = os.environ
    _dpi_medveten()
    kalla = Bildkalla(lambda: fanga_fonster(argument.fonster), argument.liggande)
    server = ThreadingHTTPServer((ADRESS, PORT), bygg_hanterare(kalla))
    stopp = threading.Event()
    tunnlar: list[subprocess.Popen] = []

    def starta() -> subprocess.Popen:
        argv = tunnel_argv(vard(miljo), ssh_nyckel(miljo), miljo.get("REMARKABLE_SSH", "ssh"))
        tunnlar[:] = [subprocess.Popen(argv, stdin=subprocess.DEVNULL)]
        return tunnlar[-1]

    if not argument.utan_tunnel:
        threading.Thread(target=tunnelvakt, args=(starta, stopp, 10), daemon=True).start()
    print(f"Fönstret ”{argument.fonster}” visas på http://{ADRESS}:{PORT}/skarm.png"
          + ("" if argument.utan_tunnel else ", också på plattan när den är vaken."), flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stopp.set()
        server.server_close()
        if tunnlar:
            tunnlar[-1].kill()
            tunnlar[-1].wait()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

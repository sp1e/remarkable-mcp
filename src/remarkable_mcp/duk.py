"""Färgduken: det du ritar på plattan visas live i färg i en lokal sida på datorn.

Plattan är svartvit, så färgen finns bara här. Pennans händelser läses över SSH och blir drag med tryck som
linjebredd. Sidan följer duken över Server-Sent Events. Servern lyssnar bara på den egna datorn, och varje
ändring kräver sidans token, så att en annan webbplats inte kan styra duken.
"""
from __future__ import annotations

import argparse
import hmac
import io
import json
import logging
import os
import queue
import re
import secrets
import sys
import threading
import time
import webbrowser
import xml.etree.ElementTree as ET
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from math import hypot, isfinite
from pathlib import Path

from PIL import Image, ImageDraw

from remarkable_mcp.demon import demonstrom, matning
from remarkable_mcp.dukklient import skriv_kontakt
from remarkable_mcp.gester import ANGRA, PANORERA, ZOOMA, Fingertolk, Gest, Gesttolk
from remarkable_mcp.palett import FARGER, Val, palett_pdf, ruta_vid
from remarkable_mcp.penna import ENHET_BERORING, MAX_TRYCK, Kalibrering, Pennlage, Penntolk, las_kalibrering, strom
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import BREDD, HOJD
from remarkable_mcp.skiss import skissens_drag
from remarkable_mcp.server import bygg_tjanst, datamapp, ssh_nyckel, vard
from remarkable_mcp.tjanst import Nekad
from remarkable_mcp.uppladdning import Avvisad, ladda_upp

ADRESS = "127.0.0.1"
PORT = 8765
TOKENHUVUD = "X-Fargduk"
SIDFIL = Path(__file__).with_name("duk_sida.html")
LAGER = ("claude", "du")  # Ritordning: Claudes skiss ligger under det du ritar.
START_FARG = FARGER[0][1]
START_BREDD = 8.0
MIN_BREDD, MAX_BREDD = 1.0, 80.0
BREDDSTEG = 2.0
MIN_LINJE = 1.0
CLAUDE_FARG = "#0a9396"
CLAUDE_BREDD = 4.0
SUDD_RADIE = 12.0
MAX_KO = 20000
MAX_KROPP = 1000
MAX_SLASK = 1_000_000
VANTA_S = 1.0
PULS_S = 15.0
HEX = re.compile(r"#[0-9a-fA-F]{6}")
SVG_NS = "http://www.w3.org/2000/svg"
VITT = (255, 255, 255)
SKYDD = ("default-src 'none'; img-src 'self' blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
         "connect-src 'self'")
Punkt = tuple[float, float]

logg = logging.getLogger(__name__)


@dataclass
class Drag:
    """Ett drag i sidans koordinater: x från sidans mitt, y nedåt, tryck från 0 till 1."""
    id: int
    lager: str
    farg: str
    bredd: float
    punkter: list[tuple[float, float, float]] = field(default_factory=list)

    def som_json(self) -> dict:
        return {"id": self.id, "lager": self.lager, "farg": self.farg, "bredd": self.bredd,
                "punkter": [list(p) for p in self.punkter]}


def linjebredd(bredd: float, tryck: float) -> float:
    """Samma regel i sidan och i exporten. Golvet gör att ett lätt drag ändå syns."""
    return max(MIN_LINJE, bredd * tryck)


def _punkt_stracka(p: Punkt, a: Punkt, b: Punkt) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    langd2 = dx * dx + dy * dy
    t = 0.0 if langd2 == 0 else min(1.0, max(0.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / langd2))
    return hypot(p[0] - a[0] - t * dx, p[1] - a[1] - t * dy)


def _skar(a: Punkt, b: Punkt, c: Punkt, d: Punkt) -> bool:
    def sida(p: Punkt, q: Punkt, r: Punkt) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    return sida(a, b, c) * sida(a, b, d) < 0 and sida(c, d, a) * sida(c, d, b) < 0


def _avstand(a: Punkt, b: Punkt, c: Punkt, d: Punkt) -> float:
    """Kortaste avståndet mellan sträckorna a–b och c–d."""
    if _skar(a, b, c, d):
        return 0.0
    return min(_punkt_stracka(a, c, d), _punkt_stracka(b, c, d), _punkt_stracka(c, a, b), _punkt_stracka(d, a, b))


def _korsar(drag: Drag, a: Punkt, b: Punkt) -> bool:
    punkter = [p[:2] for p in drag.punkter]
    grans = SUDD_RADIE + drag.bredd / 2
    return any(_avstand(a, b, c, d) <= grans for c, d in zip(punkter, punkter[1:] or punkter))


class Duk:
    """Dukens läge, utan I/O. Pennan, sidan och gesterna kommer från var sin tråd, därav låset."""

    def __init__(self, kalibrering: Kalibrering | None = None,
                 palett: Callable[[float, float], Val | None] | None = None, gestskala: float = 1.0):
        self._kalibrering = kalibrering or Kalibrering()
        self._palett = palett
        self._gestskala = gestskala
        self._las = threading.RLock()
        self._koer: list[queue.Queue] = []
        self._drag: dict[int, Drag] = {}
        self._historik: list[tuple[str, list[Drag]]] = []
        self._framtid: list[tuple[str, list[Drag]]] = []
        self._synligt = dict.fromkeys(LAGER, True)
        self._farg, self._bredd = START_FARG, START_BREDD
        self._suddlage = False
        self._nasta_id = 1
        self._sedd = False
        self._nere = False
        self._typ = ""  # Det pågående nedslaget: drag, sudd eller val.
        self._pagaende: Drag | None = None
        self._suddpunkt: Punkt = (0.0, 0.0)
        self._suddade: list[Drag] = []

    @property
    def farg(self) -> str:
        return self._farg

    @property
    def bredd(self) -> float:
        return self._bredd

    # Prenumeranter

    def prenumerera(self) -> queue.Queue:
        """En kö per webbläsare. Hela läget ligger först, så sidan aldrig bygger på en halv bild."""
        with self._las:
            ko: queue.Queue = queue.Queue(MAX_KO)
            ko.put_nowait(self.lage())
            self._koer.append(ko)
            return ko

    def avsluta(self, ko: queue.Queue) -> None:
        with self._las:
            if ko in self._koer:
                self._koer.remove(ko)

    def prenumererar(self, ko: queue.Queue) -> bool:
        with self._las:
            return ko in self._koer

    def prenumeranter(self) -> int:
        with self._las:
            return len(self._koer)

    def _skicka(self, handelse: dict) -> None:
        for ko in list(self._koer):
            try:
                ko.put_nowait(handelse)
            except queue.Full:
                logg.warning("En webbläsare läser inte händelserna och kopplas från.")
                self._koer.remove(ko)

    def lage(self) -> dict:
        with self._las:
            return {"typ": "lage", "farg": self._farg, "bredd": self._bredd, "sudd": self._suddlage,
                    "sedd": self._sedd, "lager": dict(self._synligt),
                    "drag": [self._drag[i].som_json() for i in sorted(self._drag)]}

    # Pennan

    def mata(self, lage: Pennlage) -> None:
        with self._las:
            if not self._sedd:
                self._sedd = True
                self._skicka({"typ": "kontakt"})
            if not lage.nere:
                self._lyft()
                return
            x, y = self._kalibrering.fran_enhet(lage.x, lage.y)
            tryck = min(1.0, max(0.0, lage.tryck / MAX_TRYCK))
            if not self._nere:
                self._nedslag(x, y, tryck, lage.sudd)
            elif self._typ == "drag":
                self._punkt(x, y, tryck)
            elif self._typ == "sudd":
                self._sudda((x, y))

    def _nedslag(self, x: float, y: float, tryck: float, sudd: bool) -> None:
        """Ett nedslag i en palettruta är ett val och blir aldrig ett drag, hur pennan än rör sig sedan."""
        self._nere = True
        val = self._palett(x, y) if self._palett and not sudd else None
        if val is not None:
            self._typ = "val"
            self._gor_val(val)
        elif sudd or self._suddlage:
            self._typ = "sudd"
            self._suddpunkt = (x, y)
            self._sudda((x, y))
        else:
            self._typ = "drag"
            self._pagaende = self._nytt_drag("du", self._farg, self._bredd, [(x, y, tryck)])
            self._skicka({"typ": "start", "drag": self._pagaende.som_json()})

    def _nytt_drag(self, lager: str, farg: str, bredd: float, punkter: list) -> Drag:
        drag = Drag(self._nasta_id, lager, farg, bredd, punkter)
        self._nasta_id += 1
        self._drag[drag.id] = drag
        return drag

    def _punkt(self, x: float, y: float, tryck: float) -> None:
        drag = self._pagaende
        if drag.punkter[-1] == (x, y, tryck):
            return
        drag.punkter.append((x, y, tryck))
        self._skicka({"typ": "punkt", "id": drag.id, "punkt": [x, y, tryck]})

    def _sudda(self, punkt: Punkt) -> None:
        """Pennans baksida tar bort hela drag som den korsar, bara i ditt eget lager."""
        traffade = [d for d in self._drag.values() if d.lager == "du" and _korsar(d, self._suddpunkt, punkt)]
        self._suddpunkt = punkt
        if traffade:
            self._suddade.extend(traffade)
            self._ta_bort(traffade)

    def _lyft(self) -> None:
        if not self._nere:
            return
        self._avsluta_nedslag()
        self._nere = False
        self._typ = ""

    def _avsluta_nedslag(self) -> None:
        """Gör det pågående draget eller suddet till ett steg i historiken."""
        if self._typ == "drag" and self._pagaende is not None:
            self._skicka({"typ": "slut", "id": self._pagaende.id})
            self._nytt_steg("till", [self._pagaende])
        elif self._typ == "sudd" and self._suddade:
            self._nytt_steg("bort", self._suddade)
        self._pagaende = None
        self._suddade = []
        if self._nere:
            self._typ = "val"  # Resten av nedslaget ritar inget, till exempel efter ångra mitt i ett drag.

    def _nytt_steg(self, typ: str, drag: list[Drag]) -> None:
        self._historik.append((typ, drag))
        self._framtid.clear()

    def tappad(self) -> None:
        """Strömmen från plattan bröts. Ett drag som pågick avslutas, så att det går att ångra."""
        with self._las:
            self._lyft()
            self._sedd = False
            self._skicka({"typ": "tappad"})

    # Val

    def _gor_val(self, val: Val) -> None:
        if val.typ == "farg":
            self.valj_farg(val.varde)
        elif val.typ == "sudd":
            self._suddlage = True
            self._skicka({"typ": "sudd", "pa": True})
        elif val.typ == "angra":
            self.angra()
        elif val.typ in ("tjockare", "tunnare"):
            self.valj_bredd(self._bredd + (BREDDSTEG if val.typ == "tjockare" else -BREDDSTEG))
        else:
            logg.warning("Okänt val i paletten: %s", val.typ)

    def valj_farg(self, farg: str) -> None:
        """Bara #rrggbb, eftersom färgen skrivs rakt in i sidan och i SVG-filen. Ett färgval stänger suddet."""
        if not isinstance(farg, str) or not HEX.fullmatch(farg):
            raise ValueError("Färgen ska skrivas som #rrggbb.")
        with self._las:
            self._farg = farg.lower()
            self._suddlage = False
            self._skicka({"typ": "farg", "farg": self._farg})

    def valj_bredd(self, bredd: float) -> None:
        if isinstance(bredd, bool) or not isinstance(bredd, (int, float)) or not isfinite(bredd):
            raise ValueError("Bredden ska vara ett tal.")
        with self._las:
            self._bredd = min(MAX_BREDD, max(MIN_BREDD, bredd))
            self._skicka({"typ": "bredd", "bredd": self._bredd})

    # Historik och lager

    def _ta_bort(self, drag: list[Drag]) -> None:
        for d in drag:
            self._drag.pop(d.id, None)
        self._skicka({"typ": "bort", "id": [d.id for d in drag]})

    def _lagg_ater(self, drag: list[Drag]) -> None:
        for d in drag:
            self._drag[d.id] = d
        self._skicka({"typ": "ater", "drag": [d.som_json() for d in drag]})

    def angra(self) -> bool:
        """Tar tillbaka det senaste steget i ditt lager: ett drag, ett sudd eller en rensning."""
        with self._las:
            self._avsluta_nedslag()
            if not self._historik:
                return False
            typ, drag = self._historik.pop()
            (self._ta_bort if typ == "till" else self._lagg_ater)(drag)
            self._framtid.append((typ, drag))
            return True

    def gor_om(self) -> bool:
        with self._las:
            self._avsluta_nedslag()
            if not self._framtid:
                return False
            typ, drag = self._framtid.pop()
            (self._lagg_ater if typ == "till" else self._ta_bort)(drag)
            self._historik.append((typ, drag))
            return True

    def _kant_lager(self, lager: str) -> None:
        if lager not in LAGER:
            raise ValueError("Lagret finns inte.")

    def rensa(self, lager: str = "du") -> None:
        """Tömmer ett lager. Ditt eget går att ångra. Claudes skiss ligger utanför historiken."""
        self._kant_lager(lager)
        with self._las:
            self._avsluta_nedslag()
            drag = [d for d in self._drag.values() if d.lager == lager]
            if not drag:
                return
            self._ta_bort(drag)
            if lager == "du":
                self._nytt_steg("bort", drag)

    def visa_lager(self, lager: str, synligt: bool) -> None:
        self._kant_lager(lager)
        if not isinstance(synligt, bool):
            raise ValueError("Synligt ska vara sant eller falskt.")
        with self._las:
            self._synligt[lager] = synligt
            self._skicka({"typ": "lager", "lager": lager, "synligt": synligt})

    def lagg_till_drag(self, lager: str, punkter: Sequence[Punkt], farg: str, bredd: float,
                       tryck: float = 1.0) -> None:
        """Ett färdigt drag utanför historiken, så att ångra bara rör det du själv ritat."""
        self._kant_lager(lager)
        with self._las:
            drag = self._nytt_drag(lager, farg, bredd, [(float(x), float(y), tryck) for x, y in punkter])
            self._skicka({"typ": "ater", "drag": [drag.som_json()]})

    def gest(self, gest: Gest) -> None:
        """Vyn ägs av sidan. Duken skickar bara ändringen vidare, i sidans enheter."""
        if gest.typ == ANGRA:
            self.angra()
        elif gest.typ == PANORERA:
            self._vy(gest.dx * self._gestskala, gest.dy * self._gestskala, 1.0)
        elif gest.typ == ZOOMA:
            self._vy(0.0, 0.0, gest.faktor)

    def _vy(self, dx: float, dy: float, faktor: float) -> None:
        with self._las:
            self._skicka({"typ": "vy", "dx": dx, "dy": dy, "faktor": faktor})


def lagg_till_skiss(duk: Duk, former: Iterable[Sequence[Punkt]]) -> int:
    """Lägger dragen från skiss.skissens_drag i Claudes lager. Returnerar antalet drag."""
    antal = 0
    for punkter in former:
        if punkter:
            duk.lagg_till_drag("claude", punkter, CLAUDE_FARG, CLAUDE_BREDD)
            antal += 1
    return antal


# Export


def _synliga(duk: Duk) -> list[dict]:
    lage = duk.lage()
    return [d for lager in LAGER if lage["lager"][lager] for d in lage["drag"] if d["lager"] == lager]


def _strackor(drag: dict) -> list[tuple[Punkt, Punkt, float]]:
    """Varje sträcka med sin bredd, i bildpunkter från sidans övre vänstra hörn."""
    punkter = [(x + BREDD / 2, y, tryck) for x, y, tryck in drag["punkter"]]
    return [((ax, ay), (bx, by), linjebredd(drag["bredd"], (at + bt) / 2))
            for (ax, ay, at), (bx, by, bt) in zip(punkter, punkter[1:] or punkter)]


def som_svg(duk: Duk) -> str:
    """Synliga lager som SVG. Varje sträcka är en egen linje, eftersom bredden följer trycket."""
    rot = ET.Element("svg", {"xmlns": SVG_NS, "viewBox": f"0 0 {BREDD} {HOJD}", "width": str(BREDD),
                             "height": str(HOJD), "fill": "none", "stroke-linecap": "round"})
    for drag in _synliga(duk):
        grupp = ET.SubElement(rot, "g", {"stroke": drag["farg"], "data-lager": drag["lager"]})
        for (ax, ay), (bx, by), bredd in _strackor(drag):
            ET.SubElement(grupp, "line", {"x1": f"{ax:.1f}", "y1": f"{ay:.1f}", "x2": f"{bx:.1f}",
                                          "y2": f"{by:.1f}", "stroke-width": f"{bredd:.2f}"})
    return ET.tostring(rot, encoding="unicode")


def som_png(duk: Duk) -> bytes:
    """Synliga lager på vit botten, i plattans storlek. Rundlar i varje punkt ger rundade ändar och skarvar."""
    bild = Image.new("RGB", (BREDD, HOJD), VITT)
    rita = ImageDraw.Draw(bild)
    for drag in _synliga(duk):
        for (ax, ay), (bx, by), bredd in _strackor(drag):
            radie = bredd / 2
            rita.line([(ax, ay), (bx, by)], fill=drag["farg"], width=max(1, round(bredd)))
            for x, y in ((ax, ay), (bx, by)):
                rita.ellipse((x - radie, y - radie, x + radie, y + radie), fill=drag["farg"])
    ut = io.BytesIO()
    bild.save(ut, format="PNG", optimize=True)
    return ut.getvalue()


# Servern


def sida(token: str) -> bytes:
    """Sidan med sitt token och paletten inskrivna. Värdena skrivs som JSON, så de kan inte bryta sig ur skriptet."""
    def js(varde) -> str:
        return json.dumps(varde, ensure_ascii=False).replace("</", "<\\/")

    text = SIDFIL.read_bytes().decode("utf-8")
    for marke, varde in (("@TOKEN@", token), ("@HUVUD@", TOKENHUVUD), ("@FARGER@", [list(f) for f in FARGER]),
                         ("@BREDD@", BREDD), ("@HOJD@", HOJD), ("@CLAUDE@", CLAUDE_FARG)):
        text = text.replace(marke, js(varde))
    return text.encode("utf-8")


def _skiss(duk: Duk, kropp: dict) -> int:
    """Claudes former. En enda ogiltig rad stoppar hela skissen, så att inget halvt hamnar på duken."""
    rader = kropp.get("rader")
    if not isinstance(rader, list) or not all(isinstance(rad, str) for rad in rader):
        raise ValueError("rader ska vara en lista med text.")
    return lagg_till_skiss(duk, skissens_drag(rader))


ATGARDER: dict[str, Callable[[Duk, dict], object]] = {
    "/skiss": _skiss,
    "/farg": lambda duk, kropp: duk.valj_farg(kropp.get("farg")),
    "/bredd": lambda duk, kropp: duk.valj_bredd(kropp.get("bredd")),
    "/angra": lambda duk, kropp: duk.angra(),
    "/gor-om": lambda duk, kropp: duk.gor_om(),
    "/rensa": lambda duk, kropp: duk.rensa(kropp.get("lager", "du")),
    "/lager": lambda duk, kropp: duk.visa_lager(kropp.get("lager"), kropp.get("synligt")),
}


class Dukserver(ThreadingHTTPServer):
    """Händelseströmmarna lever tills webbläsaren stänger. Flaggan låter dem sluta när servern stängs."""
    daemon_threads = True

    def __init__(self, *argument, **nyckelord):
        super().__init__(*argument, **nyckelord)
        self.stannar = threading.Event()

    def shutdown(self) -> None:
        self.stannar.set()
        super().shutdown()


def bygg_hanterare(duk: Duk, token: str,
                   hamta_skarm: Callable[[], bytes] | None) -> type[BaseHTTPRequestHandler]:
    """Host-kontrollen stoppar en annan webbplats som pekar sitt namn på 127.0.0.1. Token stoppar dess POST."""
    hemlig = token.encode("utf-8")
    sidan = sida(token)

    class Hanterare(BaseHTTPRequestHandler):
        def _huvud(self, kod: int, typ: str, langd: int | None = None) -> None:
            self.send_response(kod)
            self.send_header("Content-Type", typ)
            if langd is not None:
                self.send_header("Content-Length", str(langd))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", SKYDD)
            self.end_headers()

        def _svara(self, kod: int, typ: str, data: bytes) -> None:
            self._huvud(kod, typ, len(data))
            self.wfile.write(data)

        def _text(self, kod: int, text: str) -> None:
            self._svara(kod, "text/plain; charset=utf-8", text.encode("utf-8"))

        def _ratt_host(self) -> bool:
            port = self.server.server_port
            return self.headers.get("Host") in (f"{ADRESS}:{port}", f"localhost:{port}")

        def _bakgrund(self) -> None:
            if hamta_skarm is None:
                self._svara(204, "image/png", b"")
                return
            try:
                data = hamta_skarm()
            except Nekad as fel:
                self._text(403, str(fel))
            except PlattanSvararInte as fel:
                self._text(503, str(fel))
            except Exception:
                logg.exception("Skärmbilden gick inte att hämta")
                self._text(500, "Något gick fel i servern.")
            else:
                self._svara(200, "image/png", data)

        def _handelser(self) -> None:
            self._huvud(200, "text/event-stream; charset=utf-8")
            ko = duk.prenumerera()
            tyst = 0.0
            try:
                while not self.server.stannar.is_set() and duk.prenumererar(ko):
                    try:
                        rad = b"data: " + json.dumps(ko.get(timeout=VANTA_S)).encode("utf-8") + b"\n\n"
                    except queue.Empty:
                        tyst += VANTA_S
                        if tyst < PULS_S:
                            continue
                        rad = b": puls\n\n"
                    tyst = 0.0
                    self.wfile.write(rad)
            except OSError as fel:
                logg.debug("Webbläsaren stängde händelseströmmen: %s", fel)
            finally:
                duk.avsluta(ko)

        def do_GET(self) -> None:
            if not self._ratt_host():
                self._text(403, "Fel adress.")
            elif self.path == "/":
                self._svara(200, "text/html; charset=utf-8", sidan)
            elif self.path == "/handelser":
                self._handelser()
            elif self.path == "/lage":
                self._svara(200, "application/json; charset=utf-8", json.dumps(duk.lage()).encode("utf-8"))
            elif self.path == "/export.svg":
                self._svara(200, "image/svg+xml; charset=utf-8", som_svg(duk).encode("utf-8"))
            elif self.path == "/export.png":
                self._svara(200, "image/png", som_png(duk))
            elif self.path.split("?")[0] == "/bakgrund.png":
                self._bakgrund()
            else:
                self._text(404, "Finns inte.")

        def _ra_kropp(self) -> bytes | None:
            """Kroppen läses också när svaret blir nej, annars bryter Windows anslutningen före svaret.

            None när längden saknar mening eller är större än en åtgärd behöver."""
            try:
                langd = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            if not 0 <= langd <= MAX_SLASK:
                return None
            data = self.rfile.read(langd)
            return data if langd <= MAX_KROPP else None

        def _utfor(self, ra: bytes) -> None:
            try:
                kropp = json.loads(ra.decode("utf-8") or "{}")
                if not isinstance(kropp, dict):
                    raise ValueError("Kroppen ska vara ett JSON-objekt.")
                ATGARDER[self.path](duk, kropp)
            except ValueError as fel:
                self._text(400, str(fel))
            else:
                self._svara(204, "text/plain; charset=utf-8", b"")

        def do_POST(self) -> None:
            ra = self._ra_kropp()
            if not self._ratt_host():
                self._text(403, "Fel adress.")
            elif not hmac.compare_digest((self.headers.get(TOKENHUVUD) or "").encode("utf-8"), hemlig):
                self._text(403, "Fel token.")
            elif self.path not in ATGARDER:
                self._text(404, "Finns inte.")
            elif ra is None:
                self._text(413, "För lång kropp.")
            else:
                self._utfor(ra)

        def log_message(self, format: str, *args) -> None:
            return

    return Hanterare


def bygg_server(duk: Duk, port: int = PORT, hamta_skarm: Callable[[], bytes] | None = None,
                token: str | None = None) -> Dukserver:
    """Servern binder bara till den egna datorn. Utan angivet token slumpas ett nytt för varje start."""
    return Dukserver((ADRESS, port), bygg_hanterare(duk, token or secrets.token_urlsafe(32), hamta_skarm))


# Plattan


def _penna(duk: Duk, gester: Gesttolk, tolk: Penntolk, data: bytes, klocka: Callable[[], float]) -> None:
    for lage in tolk.mata(data):
        duk.mata(lage)
        gester.penna(lage.nere, klocka())


def _beroring(duk: Duk, gester: Gesttolk, tolk: Fingertolk, data: bytes, klocka: Callable[[], float]) -> None:
    for beroring in tolk.mata(data):
        for gest in gester.mata(beroring, klocka()):
            duk.gest(gest)


def mata_penna(duk: Duk, gester: Gesttolk, block: Iterable[bytes],
               klocka: Callable[[], float] = time.monotonic) -> None:
    """Pennans råa block till duken, tills strömmen tar slut. Gesttolken får veta när pennan är nere."""
    tolk = Penntolk()
    try:
        for data in block:
            _penna(duk, gester, tolk, data, klocka)
    finally:
        duk.tappad()


def mata_beroring(duk: Duk, gester: Gesttolk, block: Iterable[bytes],
                  klocka: Callable[[], float] = time.monotonic) -> None:
    tolk = Fingertolk()
    for data in block:
        _beroring(duk, gester, tolk, data, klocka)


class _Slask:
    """matning lägger varje ram i en kö åt Riddle. Duken läser via återanropen och kastar köns poster."""

    def put(self, _post) -> None:
        return


def mata_demon(duk: Duk, gester: Gesttolk, block: Iterable[bytes],
               klocka: Callable[[], float] = time.monotonic) -> None:
    """Demonens enda uppkoppling bär både penna och beröring."""
    penntolk, fingertolk = Penntolk(), Fingertolk()
    try:
        matning(block, "", _Slask(), lambda data: _penna(duk, gester, penntolk, data, klocka),
                lambda data: _beroring(duk, gester, fingertolk, data, klocka))
    finally:
        duk.tappad()


def lyssna(duk: Duk, adress: str, nyckel: str, demon: bool = False, ensam: bool = False) -> None:
    """Läser plattan tills anslutningen bryts. Utan demon går penna och beröring i var sin ssh.

    Med ensam tar demonen pennan och beröringen, så att plattans app varken ritar eller bläddrar."""
    gester = Gesttolk()
    if demon or ensam:
        mata_demon(duk, gester, demonstrom(adress, nyckel, grab=ensam))
        return
    threading.Thread(target=mata_beroring, args=(duk, gester, strom(adress, nyckel, ENHET_BERORING)),
                     daemon=True).start()
    mata_penna(duk, gester, strom(adress, nyckel))


def kor(server: Dukserver, las_plattan: Callable[[], None],
        oppna: Callable[[str], object] = webbrowser.open) -> int:
    """Servern i egen tråd och plattan i den här. Returnerar när strömmen från plattan tar slut."""
    adress = f"http://{ADRESS}:{server.server_port}/"
    threading.Thread(target=server.serve_forever, daemon=True).start()
    print(adress, flush=True)
    oppna(adress)
    try:
        las_plattan()
    except KeyboardInterrupt:
        return 0
    finally:
        server.shutdown()
        server.server_close()
    print("Anslutningen till plattan bröts.", file=sys.stderr)
    return 1


def _lagg_upp_paletten(miljo: Mapping[str, str]) -> int:
    fil = palett_pdf(datamapp(miljo) / "utkorg" / "Palett.pdf")
    try:
        ladda_upp(fil)
    except (Avvisad, OSError) as fel:
        print(f"Paletten ligger i {fil} men kom inte till plattan: {fel}", file=sys.stderr)
        return 1
    print("Palett.pdf ligger på plattan. Öppna den och starta färgduken.")
    return 0


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    val = argparse.ArgumentParser(description="Färgduken: rita på plattan och se dragen i färg på datorn.")
    val.add_argument("--port", type=int, default=PORT)
    val.add_argument("--demon", action="store_true", help="läs penna och beröring genom AB13-demonen")
    val.add_argument("--ensam", action="store_true",
                     help="demonen tar pennan ensam, så att plattan inte ritar; kräver remarkable-demon installera")
    val.add_argument("--palett", action="store_true", help="lägg palettremsan på plattan som PDF och avsluta")
    argument = val.parse_args()
    miljo = os.environ
    if argument.palett:
        return _lagg_upp_paletten(miljo)
    try:
        kalibrering = las_kalibrering(datamapp(miljo) / "penna.json")
    except ValueError as fel:
        print(f"Kalibreringen går inte att läsa: {fel}", file=sys.stderr)
        return 1
    duk = Duk(kalibrering, ruta_vid)
    token = secrets.token_urlsafe(32)
    try:
        server = bygg_server(duk, argument.port, bygg_tjanst(miljo).skarm, token)
    except OSError as fel:
        print(f"Porten {argument.port} går inte att öppna: {fel}", file=sys.stderr)
        return 1
    kontakt = skriv_kontakt(datamapp(miljo), server.server_port, token)
    try:
        return _kor_duken(server, duk, miljo, argument)
    finally:
        kontakt.unlink(missing_ok=True)


def _kor_duken(server: Dukserver, duk: Duk, miljo: Mapping[str, str], argument: argparse.Namespace) -> int:
    return kor(server, lambda: lyssna(duk, vard(miljo), ssh_nyckel(miljo), argument.demon, argument.ensam))


if __name__ == "__main__":
    raise SystemExit(main())

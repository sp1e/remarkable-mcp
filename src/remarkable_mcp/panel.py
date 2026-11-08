"""HK-47-panelen (idé 11): droidflottan på plattan, bara läsning.

Plattan får aldrig en tunnel direkt till HK-47, eftersom HK-47 tar emot order och beslut med POST. Datorn kör i
stället en egen läsproxy som bara svarar på GET /panel.json, och ssh öppnar en omvänd tunnel till den. Panelen
visar droidernas namn, senaste rapporttid, rubrikerna på väntande förslag, nästa runda, förbrukning och nödläge.
Rapporternas och chattens text följer aldrig med.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import subprocess
import sys
import threading
from collections.abc import Callable, Mapping
from datetime import datetime
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from remarkable_mcp.beslutsblad import HkKlient
from remarkable_mcp.platta import USB_VARD
from remarkable_mcp.viloskarm import HK47_PRIVAT, _klocka

ADRESS = "127.0.0.1"
PORT = 4750
VAG = "/panel.json"
MAX_RUBRIK = 120

logg = logging.getLogger(__name__)


def _kapa(text: str) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= MAX_RUBRIK else text[:MAX_RUBRIK - 1].rstrip() + "…"


def sammanfatta(lage: Mapping, nu: datetime) -> dict:
    rapporter = lage.get("droidrapporter") or {}
    droider = [{"namn": str(s.get("kort") or s.get("namn") or "?"),
                "senast": _klocka((rapporter.get(s.get("id")) or {}).get("tid"))}
               for s in lage.get("sessioner") or []]
    besvarade = set(lage.get("beslut") or {}) | set(lage.get("utskick") or {})
    vantar = [_kapa(f.get("rubrik", "")) for f in (lage.get("rapport") or {}).get("forslag") or []
              if f.get("id") not in besvarade]
    procent = ((lage.get("forbrukning") or {}).get("vecka") or {}).get("procent_anvant")
    return {
        "droider": droider,
        "vantar": vantar,
        "nasta_runda": _klocka(lage.get("nasta_runda")),
        "forbrukning": procent if isinstance(procent, int) else None,
        "nodlage": (lage.get("nodlage") or {}).get("lage", "av") != "av",
        "tid": f"{nu:%H.%M}",
    }


def bygg_hanterare(hamta_lage: Callable[[], Mapping]) -> type[BaseHTTPRequestHandler]:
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

        def do_GET(self) -> None:
            port = self.server.server_port
            if self.headers.get("Host") not in (f"{ADRESS}:{port}", f"localhost:{port}"):
                self._text(403, "Fel adress.")
            elif self.path != VAG:
                self._text(404, "Finns inte.")
            else:
                try:
                    panel = sammanfatta(hamta_lage(), datetime.now().astimezone())
                except (OSError, ValueError) as fel:
                    logg.warning("HK-47 svarar inte: %s", fel)
                    self._text(503, "HK-47 svarar inte.")
                else:
                    self._svara(200, "application/json; charset=utf-8",
                                json.dumps(panel, ensure_ascii=False).encode("utf-8"))

        def log_message(self, format: str, *args) -> None:
            logg.debug(format, *args)

    return Hanterare


def tunnel_argv(vard: str, nyckel: str, ssh: str) -> list[str]:
    """Omvänd tunnel: plattans 127.0.0.1:PORT leder till proxyn på datorn och ingen annanstans."""
    return [ssh, "-F", "none", "-N", "-i", nyckel, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=2",
            "-o", "StrictHostKeyChecking=accept-new", "-o", f"HostKeyAlias={USB_VARD}",
            "-R", f"{ADRESS}:{PORT}:{ADRESS}:{PORT}", f"root@{vard}"]


def tunnelvakt(starta: Callable[[], subprocess.Popen], stopp: threading.Event, paus_s: float) -> None:
    """Tunneln dör när plattan somnar. Vakten startar en ny tills stopp sätts."""
    while not stopp.is_set():
        tunnel = starta()
        kod = tunnel.wait()
        if not stopp.is_set():
            logg.warning("Tunneln till plattan föll (kod %s). Försöker igen om %s s.", kod, paus_s)
        stopp.wait(paus_s)


def main() -> int:
    from remarkable_mcp.server import ssh_nyckel, vard

    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    val = argparse.ArgumentParser(description="HK-47-panelen: läsproxy på datorn och omvänd tunnel till plattan.")
    val.add_argument("--utan-tunnel", action="store_true", help="Kör bara proxyn, till exempel mot emulatorn.")
    argument = val.parse_args()
    miljo = os.environ
    klient = HkKlient(miljo.get("REMARKABLE_HK47", HK47_PRIVAT))
    server = ThreadingHTTPServer((ADRESS, PORT), bygg_hanterare(klient.lage))
    stopp = threading.Event()
    tunnlar: list[subprocess.Popen] = []

    def starta() -> subprocess.Popen:
        argv = tunnel_argv(vard(miljo), ssh_nyckel(miljo), miljo.get("REMARKABLE_SSH", "ssh"))
        tunnlar[:] = [subprocess.Popen(argv, stdin=subprocess.DEVNULL)]
        return tunnlar[-1]

    if not argument.utan_tunnel:
        threading.Thread(target=tunnelvakt, args=(starta, stopp, 10), daemon=True).start()
    print(f"Panelen svarar på http://{ADRESS}:{PORT}{VAG}"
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

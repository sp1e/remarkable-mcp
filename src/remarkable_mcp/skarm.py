"""Skärmen som bild och en lokal sida som följer den. Bilden lämnar aldrig datorn."""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.server import bygg_tjanst, datamapp
from remarkable_mcp.tjanst import Nekad, bgra_till_png  # noqa: F401

ADRESS = "127.0.0.1"
PORT = 4749
TAKT_S = 3.0
SIDA = """<!doctype html>
<html lang="sv">
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Plattans skärm</title>
<style>
body { margin: 0; background: #f4f3ef; color: #222; font: 16px system-ui, sans-serif; text-align: center; }
img { max-height: 92vh; max-width: 100%; background: #fff; box-shadow: 0 0 0 1px #0002; }
p { min-height: 1.4em; margin: .6em 1em; }
</style>
<p id="besked" role="status">Hämtar skärmen …</p>
<img id="bild" alt="Plattans skärm">
<script>
const bild = document.getElementById("bild"), besked = document.getElementById("besked");
async function hamta() {
  try {
    const svar = await fetch("/bild.png", {cache: "no-store"});
    if (svar.ok) {
      URL.revokeObjectURL(bild.src);
      bild.src = URL.createObjectURL(await svar.blob());
      besked.textContent = "Uppdaterad " + new Date().toLocaleTimeString("sv-SE");
    } else {
      besked.textContent = await svar.text();
    }
  } catch {
    besked.textContent = "Tappade kontakten med datorns server.";
  }
  setTimeout(hamta, @TAKT@);
}
hamta();
</script>
</html>
"""

logg = logging.getLogger(__name__)


def bygg_hanterare(hamta: Callable[[], bytes], takt_s: float) -> type[BaseHTTPRequestHandler]:
    """Host-kontrollen stoppar en annan webbplats som pekar sitt namn på 127.0.0.1."""
    sida = SIDA.replace("@TAKT@", str(round(takt_s * 1000))).encode("utf-8")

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

        def _bild(self) -> None:
            try:
                data = hamta()
            except Nekad as fel:
                self._text(403, str(fel))
            except PlattanSvararInte as fel:
                self._text(503, str(fel))
            except Exception:
                logg.exception("Skärmbilden gick inte att hämta")
                self._text(500, "Något gick fel i servern.")
            else:
                self._svara(200, "image/png", data)

        def do_GET(self) -> None:
            port = self.server.server_port
            if self.headers.get("Host") not in (f"{ADRESS}:{port}", f"localhost:{port}"):
                self._text(403, "Fel adress.")
            elif self.path == "/":
                self._svara(200, "text/html; charset=utf-8", sida)
            elif self.path == "/bild.png":
                self._bild()
            else:
                self._text(404, "Finns inte.")

        def log_message(self, format: str, *args) -> None:
            return

    return Hanterare


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    val = argparse.ArgumentParser(description="Visar det plattans skärm visar just nu.")
    val.add_argument("--live", action="store_true", help="lokal sida som följer skärmen")
    val.add_argument("--takt", type=float, default=TAKT_S, help="sekunder mellan bilderna på sidan")
    val.add_argument("--port", type=int, default=PORT)
    val.add_argument("--ut", type=Path, help="fil för bilden")
    argument = val.parse_args()
    if argument.takt <= 0:
        val.error("--takt måste vara större än 0.")
    miljo = os.environ
    tjanst = bygg_tjanst(miljo)
    if argument.live:
        server = HTTPServer((ADRESS, argument.port), bygg_hanterare(tjanst.skarm, argument.takt))
        print(f"http://{ADRESS}:{argument.port}/", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        return 0
    ut = argument.ut or datamapp(miljo) / "skarm.png"
    try:
        data = tjanst.skarm()
    except (Nekad, PlattanSvararInte) as fel:
        print(fel, file=sys.stderr)
        return 1
    ut.parent.mkdir(parents=True, exist_ok=True)
    ut.write_bytes(data)
    print(json.dumps({"bild": str(ut), "byte": len(data)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

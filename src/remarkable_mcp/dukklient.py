"""MCP-serverns väg till färgduken: användarens Claude ritar i sitt eget lager och ser målningen.

Färgduken kör i ett eget program och skriver sin port och sitt token i datamappen. Filen ligger i
användarens hemmapp och försvinner när duken stängs.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

from remarkable_mcp.tjanst import Nekad

KONTAKT = "duk.json"
TOKENHUVUD = "X-Fargduk"
TIDSGRANS_S = 10
INTE_IGANG = "Färgduken är inte igång. Starta den med remarkable-fargduk."


def skriv_kontakt(data: Path, port: int, token: str) -> Path:
    data.mkdir(parents=True, exist_ok=True)
    fil = data / KONTAKT
    fil.write_bytes(json.dumps({"port": port, "token": token}).encode("utf-8"))
    return fil


def _kontakt(data: Path) -> tuple[int, str]:
    try:
        post = json.loads((data / KONTAKT).read_bytes().decode("utf-8"))
        return int(post["port"]), str(post["token"])
    except (OSError, ValueError, KeyError, TypeError) as fel:
        raise Nekad(INTE_IGANG) from fel


def _anropa(data: Path, vag: str, kropp: dict | None = None) -> bytes:
    port, token = _kontakt(data)
    begaran = urllib.request.Request(
        f"http://127.0.0.1:{port}{vag}", method="POST" if kropp is not None else "GET",
        data=json.dumps(kropp).encode("utf-8") if kropp is not None else None, headers={TOKENHUVUD: token})
    oppnare = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with oppnare.open(begaran, timeout=TIDSGRANS_S) as svar:
            return svar.read()
    except urllib.error.HTTPError as fel:
        raise Nekad(f"Färgduken tog inte emot skissen: {fel.read().decode('utf-8', 'replace')[:200]}") from fel
    except OSError as fel:
        raise Nekad(INTE_IGANG) from fel


def rita(data: Path, former: str) -> int:
    """En form per rad i skissformatet. Returnerar antalet rader som skickades."""
    rader = [rad.strip() for rad in former.splitlines() if rad.strip()]
    if not rader:
        raise Nekad("Skissen är tom.")
    _anropa(data, "/skiss", {"rader": rader})
    return len(rader)


def bild(data: Path) -> bytes:
    return _anropa(data, "/export.png")

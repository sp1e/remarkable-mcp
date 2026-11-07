"""remarkable-blad: det HK-47:s runda kör. Svarar med JSON på utdata.

  skapa              lägger obesvarade förslag på plattan som beslutsblad
  las                läser kryssen och för över tydliga beslut
  aktiva             förslag som väntar på ett blad och måste ligga kvar i rapporten
  order              olästa sidor i boken Till HK-47, som PNG-filer
  order-klar <sida>  sparar tolkningen, som läses från standard in
"""
from __future__ import annotations

import json
import logging
import os
import sys
import urllib.error
from datetime import date
from pathlib import Path

from remarkable_mcp.beslutsblad import Beslutsblad, HkKlient
from remarkable_mcp.orderbok import Orderbok
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import OlasbarSida
from remarkable_mcp.server import bygg_tjanst, datamapp
from remarkable_mcp.tjanst import Nekad
from remarkable_mcp.uppladdning import Avvisad, ladda_upp


def kor(argument: list[str], blad: Beslutsblad, bok: Orderbok, standard_in: str = "") -> object:
    match argument:
        case ["skapa"]:
            return blad.skapa()
        case ["las"]:
            return blad.las()
        case ["aktiva"]:
            return blad.aktiva()
        case ["order"]:
            return bok.nya()
        case ["order-klar", sida] if sida.isdecimal():
            bok.klar(int(sida), standard_in)
            return {"sparat": int(sida)}
    raise Nekad(__doc__)


def main() -> int:
    for strom in (sys.stdin, sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("rmscene").setLevel(logging.ERROR)
    argument = sys.argv[1:]
    data = datamapp(os.environ)
    tjanst = bygg_tjanst(os.environ)
    blad = Beslutsblad(tjanst, data / "beslutsblad", HkKlient(), ladda_upp)
    bok = Orderbok(tjanst, Path(data) / "order")
    text = sys.stdin.read() if argument[:1] == ["order-klar"] else ""
    try:
        print(json.dumps(kor(argument, blad, bok, text), ensure_ascii=False))
    except (Nekad, PlattanSvararInte, OlasbarSida, Avvisad, urllib.error.URLError, OSError) as fel:
        print(str(fel), file=sys.stderr)
        return 1
    return 0


def tidsmaskin() -> int:
    """remarkable-tidsmaskin: sparar dagens bild av de dokument som ändrats."""
    sys.stdout.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("rmscene").setLevel(logging.ERROR)
    try:
        print(json.dumps(bygg_tjanst(os.environ).ogonblicksbild(date.today().isoformat()), ensure_ascii=False))
    except (Nekad, PlattanSvararInte, OSError) as fel:
        print(str(fel), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

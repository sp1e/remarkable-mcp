"""remarkable-blad: det HK-47:s runda kör. Svarar med JSON på utdata.

  skapa              lägger obesvarade förslag på plattan som beslutsblad
  las                läser kryssen och för över tydliga beslut
  aktiva             förslag som väntar på ett blad och måste ligga kvar i rapporten
  order              olästa sidor i boken Till HK-47, som PNG-filer
  order-klar <sida>  sparar tolkningen, som läses från standard in
  kalender           tolkar rader som "tors 14 tandläkare" från standard in till förslag på kalenderhändelser
  kalender-ics       skriver godkända rader från standard in som en ICS-fil att importera
"""
from __future__ import annotations

import json
import logging
import os
import sys
import urllib.error
from datetime import date, datetime
from pathlib import Path

from remarkable_mcp.beslutsblad import Beslutsblad, HkKlient
from remarkable_mcp.kalenderforslag import forslag_ur_text, som_ics
from remarkable_mcp.orderbok import Orderbok
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import OlasbarSida
from remarkable_mcp.server import bygg_tjanst, datamapp
from remarkable_mcp.tjanst import Nekad
from remarkable_mcp.uppladdning import Avvisad, ladda_upp


def _kalender(text: str, idag: date) -> list[dict]:
    return [{"datum": f.datum.isoformat(), "tid": f.tid.strftime("%H:%M") if f.tid else None, "titel": f.titel}
            for f in forslag_ur_text(text, idag)]


def _kalender_ics(text: str, idag: date, mapp: Path) -> dict:
    forslag = forslag_ur_text(text, idag)
    if not forslag:
        raise Nekad("Ingen rad gick att tolka som en kalenderhändelse.")
    mapp.mkdir(parents=True, exist_ok=True)
    fil = mapp / f"kalender-{datetime.now():%Y-%m-%d_%H%M%S}.ics"
    fil.write_bytes(som_ics(forslag).encode("utf-8"))
    return {"fil": str(fil), "antal": len(forslag)}


def kor(argument: list[str], blad: Beslutsblad, bok: Orderbok, standard_in: str = "",
        kalendermapp: Path | None = None) -> object:
    match argument:
        case ["kalender"]:
            return _kalender(standard_in, date.today())
        case ["kalender-ics"] if kalendermapp is not None:
            return _kalender_ics(standard_in, date.today(), kalendermapp)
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
    text = sys.stdin.read() if argument[:1] in (["order-klar"], ["kalender"], ["kalender-ics"]) else ""
    try:
        print(json.dumps(kor(argument, blad, bok, text, Path(data) / "kalender"), ensure_ascii=False))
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

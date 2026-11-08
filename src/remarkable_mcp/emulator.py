"""Emulatorn (idé 9) på Windows: renxida/paper-pure behöver en lagning för att starta med ssh.

Git på Windows utan symlänkrätt checkar ut länkarna i emu/docker/units/*.wants som textfiler med målet som innehåll.
boot.sh kopierar dem till /run/systemd/system, och systemd hoppar över en .wants-post som inte är en länk. Då startar
varken dropbear (ssh), rmemud eller nätet. `laga` lägger in ett steg i boot.sh som gör om textfilerna till länkar vid
varje start, så lagningen följer med när emulatorn byggs om. Ändringen ligger bara i den lokala utcheckningen.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ANKARE = "cp -a $F/units/. /run/systemd/system/"
MARKE = "# remarkable-mcp: Windows-utcheckningen gör .wants-länkarna till textfiler; gör om dem till länkar."
LAGNING = ('for f in /run/systemd/system/*.wants/*; do [ -f "$f" ] && [ ! -L "$f" ] || continue; '
           't=$(cat "$f"); rm -f "$f"; ln -s "$t" "$f"; done')
BOOT = Path("emu") / "docker" / "boot.sh"


def laga_boot(text: str) -> str:
    if "\r\n" in text:
        raise ValueError("boot.sh har CRLF. Checka ut med core.autocrlf=false först.")
    if MARKE in text:
        return text
    rader = text.split("\n")
    if ANKARE not in rader:
        raise ValueError(f"Hittar inte raden '{ANKARE}' i boot.sh. Har paper-pure ändrats?")
    i = rader.index(ANKARE)
    return "\n".join([*rader[:i + 1], MARKE, LAGNING, *rader[i + 1:]])


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    val = argparse.ArgumentParser(description="Lagar emulatorn i renxida/paper-pure för Windows.")
    val.add_argument("kommando", choices=["laga"])
    val.add_argument("rot", type=Path, help="Mappen där paper-pure är utcheckat.")
    argument = val.parse_args()
    fil = argument.rot / BOOT
    try:
        text = fil.read_bytes().decode("utf-8")
        ny = laga_boot(text)
    except (OSError, ValueError) as fel:
        print(fel, file=sys.stderr)
        return 1
    if ny == text:
        print(f"{fil} är redan lagad.")
    else:
        fil.write_bytes(ny.encode("utf-8"))
        print(f"{fil} är lagad. Bygg om med: node bin/ppemu rebuild")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

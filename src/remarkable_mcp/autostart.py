"""remarkable-xovi-autostart: plattan startar Xovi själv efter en omstart, med tre spärrar.

Spärrarna står i xovi/ab13-autostart.sh: provad version, spärrfil och kraschvakt. Enheten ab13-xovi.service läggs i
rotfilsystemets /etc, eftersom /etc på plattan är ett överlager i RAM som töms vid omstart. Rotfilsystemet görs
skrivbart bara under installationen och lämnas alltid skrivskyddat, också när ett steg fallerar.

Kommandon: installera, ta-bort, status och slapp (tar bort spärren efter att kraschvakten slagit till).
"""
from __future__ import annotations

import argparse
import os
import subprocess
import sys
from pathlib import Path

from remarkable_mcp.platta import ssh_argv
from remarkable_mcp.server import ssh_nyckel, vard

MAPP = Path(__file__).resolve().parents[2] / "xovi"
SKRIPT = MAPP / "ab13-autostart.sh"
ENHET = MAPP / "ab13-xovi.service"
PROVAD = "3.29.1.0"
XOVI = "/home/root/xovi"
SKRIPT_PLATTA = f"{XOVI}/ab13-autostart.sh"
SPARR = f"{XOVI}/ingen-autostart"
PROVADE = f"{XOVI}/provade"
FORSOK = f"{XOVI}/autostart-forsok"
ROT = "/tmp/ab13rot"
NAMN = "ab13-xovi.service"
SYSTEM = f"{ROT}/etc/systemd/system"
VILL = f"{SYSTEM}/multi-user.target.wants"


def lf(data: bytes) -> bytes:
    """Windows-utcheckningen kan ge CRLF, och /bin/sh på plattan läser då \\r som en del av kommandot."""
    return data.replace(b"\r\n", b"\n")


def _pa_rotfilsystemet(steg: str) -> str:
    return (f"set -e; mount -o remount,rw /; trap 'umount {ROT} 2>/dev/null; sync; for i in 1 2 3 4 5; do "
            f"mount -o remount,ro / && break; sleep 1; done' EXIT; "
            f"mkdir -p {ROT}; mount --bind / {ROT}; {steg}")


INSTALLERA_SKRIPT = (f"cat > {SKRIPT_PLATTA}.ny && sh -n {SKRIPT_PLATTA}.ny && chmod 755 {SKRIPT_PLATTA}.ny && "
                     f"mv {SKRIPT_PLATTA}.ny {SKRIPT_PLATTA} && sync")
INSTALLERA_ENHET = _pa_rotfilsystemet(f"mkdir -p {VILL}; cat > {SYSTEM}/{NAMN}; ln -sf ../{NAMN} {VILL}/{NAMN}; "
                                      f"sync; ls -l {SYSTEM}/{NAMN} {VILL}/{NAMN}")
TA_BORT = _pa_rotfilsystemet(f"rm -f {SYSTEM}/{NAMN} {VILL}/{NAMN}; rm -f {SKRIPT_PLATTA}; sync")
SLAPP = f"rm -f {SPARR} {FORSOK}"
STATUS = (f"mkdir -p {ROT}; mount --bind / {ROT}; [ -f {SYSTEM}/{NAMN} ] && echo enhet=ja || echo enhet=nej; "
          f"[ -L {VILL}/{NAMN} ] && echo aktiverad=ja || echo aktiverad=nej; umount {ROT}; "
          f"[ -f {SKRIPT_PLATTA} ] && echo skript=ja || echo skript=nej; "
          f"[ -f {SPARR} ] && echo \"sparr=$(head -n 1 {SPARR})\"; "
          f"grep ' / ' /proc/mounts | cut -d' ' -f4 | cut -d, -f1 | sed 's/^/rot=/'; "
          f"journalctl -b -u {NAMN} --no-pager -o cat 2>/dev/null | tail -n 5; exit 0")
GODKANN = ("p=$(pidof xochitl | cut -d' ' -f1); "
           "tr '\\0' '\\n' < /proc/$p/environ | grep -q '^LD_PRELOAD=.*xovi\\.so' && systemctl is-active -q xochitl && "
           "[ \"$(systemctl show -p NRestarts --value xochitl)\" = 0 ] || { echo 'Xovi kör inte stabilt just nu.' >&2; "
           "exit 1; }; v=$(. /etc/os-release; echo \"$IMG_VERSION\"); "
           f"grep -qxF \"$v\" {PROVADE} 2>/dev/null || echo \"$v\" >> {PROVADE}; sync; echo \"$v\"")
GODKANDA = f"cat {PROVADE} 2>/dev/null; exit 0"
ROT_SKRIVSKYDDAT ="grep ' / ' /proc/mounts | cut -d' ' -f4 | cut -d, -f1"


def _kor(adress: str, nyckel: str, kommando: str, indata: bytes = b"") -> str:
    ut = subprocess.run(ssh_argv(adress, nyckel, kommando), input=indata, capture_output=True, timeout=120,
                        check=False)
    if ut.returncode != 0:
        fel = ut.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"Kommandot på plattan gav slutkod {ut.returncode}: {fel}")
    return ut.stdout.decode("utf-8", "replace")


def _kontrollera_skrivskydd(adress: str, nyckel: str) -> None:
    lage = _kor(adress, nyckel, ROT_SKRIVSKYDDAT).strip()
    if lage != "ro":
        raise RuntimeError(f"Rotfilsystemet är {lage!r} och inte skrivskyddat (mätt 8/11: 'mount point is busy' utan "
                           "synlig skrivare). Starta om plattan: den monterar rotfilsystemet skrivskyddat vid uppstart.")


def installera(adress: str, nyckel: str) -> str:
    try:
        _kor(adress, nyckel, INSTALLERA_SKRIPT, lf(SKRIPT.read_bytes()))
        listning = _kor(adress, nyckel, INSTALLERA_ENHET, lf(ENHET.read_bytes()))
    finally:
        _kontrollera_skrivskydd(adress, nyckel)
    return listning


def ta_bort(adress: str, nyckel: str) -> None:
    try:
        _kor(adress, nyckel, TA_BORT)
    finally:
        _kontrollera_skrivskydd(adress, nyckel)


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    val = argparse.ArgumentParser(description="Låt plattan starta Xovi själv efter en omstart, med spärrar.")
    val.add_argument("kommando", choices=["installera", "ta-bort", "status", "slapp", "godkann"])
    argument = val.parse_args()
    miljo = os.environ
    try:
        adress, nyckel = vard(miljo), ssh_nyckel(miljo)
        if argument.kommando == "installera":
            print(installera(adress, nyckel).strip())
            versioner = sorted({PROVAD, *_kor(adress, nyckel, GODKANDA).split()})
            print(f"Klart. Plattan startar Xovi själv efter nästa omstart, bara på {', '.join(versioner)}. "
                  "Rotfilsystemet är skrivskyddat igen.")
        elif argument.kommando == "ta-bort":
            ta_bort(adress, nyckel)
            print("Autostarten är borttagen. Rotfilsystemet är skrivskyddat igen.")
        elif argument.kommando == "godkann":
            version = _kor(adress, nyckel, GODKANN).strip()
            print(f"OS {version} är godkänt: Xovi kör stabilt på det, och autostarten släpper fram versionen.")
        elif argument.kommando == "status":
            print(_kor(adress, nyckel, STATUS).strip())
        else:
            _kor(adress, nyckel, SLAPP)
            print("Spärren är borttagen. Xovi startar igen vid nästa omstart.")
    except (OSError, ValueError, RuntimeError, subprocess.SubprocessError) as fel:
        print(fel, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

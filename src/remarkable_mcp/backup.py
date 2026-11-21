"""remarkable-backup: en kopia av plattans egna filer på datorn innan något ändras på plattan.

Kopian tar Xovi, demonen och dokumenten. Dokument i spärrade mappar filtreras bort på plattan och når aldrig
datorn. Hemligheterna (.config med enhetens nycklar, .ssh) följer inte med. Inget skrivs till plattan.
"""
from __future__ import annotations

import hashlib
import os
import subprocess
import sys
import tarfile
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from remarkable_mcp.katalog import dokument_i_sparrad_mapp
from remarkable_mcp.platta import Platta, PlattanSvararInte, _giltigt, ssh_argv
from remarkable_mcp.server import datamapp, las_sparrade, ssh_nyckel, vard, vardar

HEM = "/home/root"
KALLOR = "xovi ab13 .local/share/remarkable/xochitl"
TIDSGRANS_S = 900
BLOCK = 1 << 20


class BackupMisslyckades(Exception):
    """Backupen är inte hel. Meddelandet är skrivet för att visas för användaren."""


@dataclass(frozen=True)
class Kvitto:
    fil: Path
    antal: int
    byte: int
    sha256: str


def fillista(sparrade: set[str]) -> str:
    """Kommandot som listar filerna på plattan. Spärrade dokument faller bort redan där."""
    lista = f"cd {HEM} && find {KALLOR} -type f 2>/dev/null"
    if not sparrade:
        return lista
    filter_ = " ".join(f"-e {_giltigt(i)}" for i in sorted(sparrade))
    return f"{lista} | grep -v -F {filter_}"


def tarkommando(sparrade: set[str]) -> str:
    return f"{fillista(sparrade)} | tar cf - -T -"


def kontrollera(fil: Path, vantat_antal: int, sparrade: set[str]) -> Kvitto:
    """Läser tillbaka filen från disken: hela arkivet, rätt antal filer och inget spärrat."""
    summa = hashlib.sha256()
    with open(fil, "rb") as strom:
        while block := strom.read(BLOCK):
            summa.update(block)
    try:
        with tarfile.open(fil, mode="r:") as arkiv:
            namn = [post.name for post in arkiv if post.isfile()]
    except (tarfile.TarError, OSError) as fel:
        raise BackupMisslyckades(f"Backupen {fil} går inte att läsa: {type(fel).__name__}.") from fel
    if len(namn) != vantat_antal:
        raise BackupMisslyckades(f"Backupen {fil} har {len(namn)} filer, plattan har {vantat_antal}.")
    lackta = [n for n in namn if any(i in n for i in sparrade)]
    if lackta:
        raise BackupMisslyckades(f"Backupen {fil} innehåller {len(lackta)} filer ur spärrade mappar.")
    return Kvitto(fil, len(namn), fil.stat().st_size, summa.hexdigest())


def _kor(adress: str, nyckel: str, kommando: str, ut) -> None:
    try:
        svar = subprocess.run(ssh_argv(adress, nyckel, kommando), stdin=subprocess.DEVNULL, stdout=ut,
                              stderr=subprocess.PIPE, timeout=TIDSGRANS_S)
    except (OSError, subprocess.TimeoutExpired) as fel:
        raise BackupMisslyckades(f"Plattan svarade inte: {type(fel).__name__}.") from fel
    if svar.returncode != 0:
        raise BackupMisslyckades(f"Plattan avbröt backupen med kod {svar.returncode}.")


def ta_backup(miljo, nu: datetime) -> Kvitto:
    adress, nyckel = vard(miljo), ssh_nyckel(miljo)
    metadata = Platta.over_ssh(vardar(miljo), nyckel).metadata()
    sparrade = dokument_i_sparrad_mapp(metadata, las_sparrade(miljo))
    mapp = datamapp(miljo) / "backup" / nu.strftime("%Y-%m-%d_%H%M")
    mapp.mkdir(parents=True, exist_ok=True)
    rakning = subprocess.run(ssh_argv(adress, nyckel, f"{fillista(sparrade)} | wc -l"), stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=TIDSGRANS_S)
    if rakning.returncode != 0:
        raise BackupMisslyckades("Plattan kunde inte räkna filerna.")
    fil = mapp / "platta.tar"
    with open(fil, "wb") as ut:
        _kor(adress, nyckel, tarkommando(sparrade), ut)
    kvitto = kontrollera(fil, int(rakning.stdout.strip()), sparrade)
    (mapp / "platta.sha256").write_bytes(f"{kvitto.sha256}  platta.tar\n".encode("utf-8"))
    return kvitto


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    try:
        kvitto = ta_backup(os.environ, datetime.now())
    except (BackupMisslyckades, PlattanSvararInte, ValueError) as fel:
        print(fel, file=sys.stderr)
        return 1
    print(f"Backupen är kontrollerad: {kvitto.antal} filer, {kvitto.byte / 1e6:.1f} MB, {kvitto.fil}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

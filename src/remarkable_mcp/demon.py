"""AB13-demonen, datorns sida. Demonen på platten skickar penna, beröring och öppen bok över en enda uppkoppling.

Källan ligger i mappen demon. Den går bara att köra efter `remarkable-demon installera`, och Riddle använder den bara
med flaggan --demon, eftersom vägen med två cat-processer är den som är mätt på platten.
"""
from __future__ import annotations

import argparse
import logging
import os
import queue
import re
import shutil
import struct
import subprocess
import sys
from collections.abc import Callable, Iterable, Iterator, Mapping
from pathlib import Path

from remarkable_mcp.platta import PENNLOGG, UUID, Platta, PlattanSvararInte, ssh_argv
from remarkable_mcp.server import bygg_tjanst, datamapp, ssh_nyckel, vard

MAPP = "/home/root/ab13"
BIN = f"{MAPP}/ab13"
TYP_PENNA, TYP_BEROERING, TYP_BOK, TYP_KNAPP = 1, 2, 3, 4
HUVUD = struct.Struct("<BH")
LASBLOCK = 4096
TAK_S = 12 * 3600
SERVERKOLL_S = 5
KALLA = Path(__file__).resolve().parents[2] / "demon"
GO_RESERV = Path.home() / ".local" / "go1.27.3" / "go" / "bin" / "go.exe"

logg = logging.getLogger(__name__)


class Ramtolk:
    """Gör byteströmmen till ramar. En ram kan vara delad mellan två läsningar."""

    def __init__(self):
        self._rest = b""

    def mata(self, data: bytes) -> list[tuple[int, bytes]]:
        data = self._rest + data
        ramar: list[tuple[int, bytes]] = []
        while len(data) >= HUVUD.size:
            typ, langd = HUVUD.unpack_from(data)
            if len(data) < HUVUD.size + langd:
                break
            ramar.append((typ, data[HUVUD.size:HUVUD.size + langd]))
            data = data[HUVUD.size + langd:]
        self._rest = data
        return ramar


def matning(block: Iterable[bytes], bok_id: str, koa: queue.Queue,
            vid_penna: Callable[[bytes], None], vid_beroring: Callable[[bytes], None]) -> None:
    """Lägger demonens ramar i Riddles kö. Allt annat än rätt bok räknas som fel bok."""
    tolk = Ramtolk()
    try:
        for data in block:
            for typ, innehall in tolk.mata(data):
                if typ == TYP_PENNA:
                    vid_penna(innehall)
                    koa.put(("penna", innehall))
                elif typ == TYP_BEROERING:
                    vid_beroring(innehall)
                    koa.put(("beroring", innehall))
                elif typ == TYP_BOK:
                    koa.put(("bok", b"1" if innehall == bok_id.encode("ascii") else b""))
                elif typ == TYP_KNAPP:
                    koa.put(("knapp", b""))
    except OSError as fel:
        logg.warning("Demonens ström bröts: %s", fel)
    koa.put(("slut", b""))


def lyssnakommando(vaken: bool, grab: bool) -> str:
    """Med grab tar demonen pennan ensam, och plattans app ritar inte. Demonen släpper låset när den dör."""
    return f"{BIN} lyssna" + (" --vaken" if vaken else "") + (" --grab" if grab else "")


def pennblock(block: Iterable[bytes]) -> Iterator[bytes]:
    """Pennans händelser ur demonens ström, för den som bara vill ha pennan."""
    tolk = Ramtolk()
    for data in block:
        for typ, innehall in tolk.mata(data):
            if typ == TYP_PENNA:
                yield innehall


def demonstrom(adress: str, nyckel: str, vaken: bool = True, grab: bool = False) -> Iterator[bytes]:
    """Demonen lever så länge uppkopplingen gör det: skrivfelet avslutar den när ssh försvinner."""
    argv = ssh_argv(adress, nyckel, lyssnakommando(vaken, grab))
    argv[1:1] = ["-o", f"ServerAliveInterval={SERVERKOLL_S}", "-o", "ServerAliveCountMax=2"]
    process = subprocess.Popen(argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    try:
        while data := process.stdout.read1(LASBLOCK):
            yield data
    finally:
        process.kill()
        process.wait()


def miljo_for_bygge(miljo: Mapping[str, str]) -> dict[str, str]:
    return {**miljo, "GOOS": "linux", "GOARCH": "arm64", "CGO_ENABLED": "0", "GOTELEMETRY": "off"}


def bygg_argv(go: str, ut: str) -> list[str]:
    return [go, "build", "-trimpath", "-ldflags", "-s -w", "-o", ut, "."]


def hitta_go(miljo: Mapping[str, str]) -> str:
    go = miljo.get("REMARKABLE_GO") or shutil.which("go") or (str(GO_RESERV) if GO_RESERV.exists() else None)
    if go is None:
        raise FileNotFoundError("Hittar inte go. Sätt REMARKABLE_GO till sökvägen.")
    return go


def bygg(data: Path, miljo: Mapping[str, str]) -> Path:
    ut = data / "ab13" / "ab13"
    ut.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(bygg_argv(hitta_go(miljo), str(ut)), cwd=KALLA, env=miljo_for_bygge(miljo), check=True)
    return ut


def installera(binar: Path, adress: str, nyckel: str) -> None:
    """Lägger binären i /home. Inget startas, och rot-partitionen rörs inte."""
    kommando = f"mkdir -p {MAPP} && cat > {BIN}.ny && chmod 755 {BIN}.ny && mv {BIN}.ny {BIN}"
    subprocess.run(ssh_argv(adress, nyckel, kommando), input=binar.read_bytes(), capture_output=True, check=True,
                   timeout=120)


def start_pennlogg(kor: Callable[[str], bytes], tillatna: Iterable[str]) -> None:
    """Loggar bara i de här dokumenten. systemd-run lämnar ingen tjänst kvar när demonen slutat."""
    ids = list(tillatna)
    if not ids or not all(UUID.fullmatch(i) for i in ids):
        raise ValueError("Pennloggen kräver minst ett giltigt dokument-id.")
    rader = "\\n".join(ids)
    kor(f"mkdir -p {PENNLOGG} && printf '{rader}\\n' > {MAPP}/tillatna.txt && "
        f"systemd-run --collect --unit=ab13-pennlogg {BIN} pennlogg --tak-s {TAK_S} "
        f"--tillatna {MAPP}/tillatna.txt --mapp {PENNLOGG}")


def stoppa(kor: Callable[[str], bytes]) -> None:
    """Plattan har killall men inte pkill. Lever demonen kvar efteråt säger vi det i stället för att tiga."""
    kvar = kor("systemctl stop ab13-pennlogg 2>/dev/null; killall ab13 2>/dev/null; sleep 1; pidof ab13; exit 0")
    if kvar.strip():
        raise RuntimeError(f"AB13 lever kvar på plattan (pid {kvar.decode('ascii', 'replace').strip()}).")


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    val = argparse.ArgumentParser(description="Bygg, installera och styr AB13-demonen på plattan.")
    val.add_argument("kommando", choices=["bygg", "installera", "pennlogg", "stoppa"])
    argument = val.parse_args()
    miljo = os.environ
    data, adress, nyckel = datamapp(miljo), vard(miljo), ssh_nyckel(miljo)
    try:
        if argument.kommando == "bygg":
            print(bygg(data, miljo))
        elif argument.kommando == "installera":
            installera(bygg(data, miljo), adress, nyckel)
            print(f"Demonen ligger i {BIN}. Den startas av remarkable-riddle --demon.")
        elif argument.kommando == "pennlogg":
            ids = [dokument.id for dokument, _ in bygg_tjanst(miljo).tillatna_med_content()]
            start_pennlogg(Platta.over_ssh(adress, nyckel).kommando, ids)
            print(f"Pennloggen kör i högst {TAK_S // 3600} timmar, i {len(ids)} tillåtna dokument.")
        else:
            stoppa(Platta.over_ssh(adress, nyckel).kommando)
            print("Stoppad.")
    except (PlattanSvararInte, OSError, ValueError, subprocess.SubprocessError) as fel:
        print(fel, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

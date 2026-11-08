"""remarkable-redo: kontrollerar steg 1–3 i plattprovet innan du skriver i Riddle.

1. Xovi är laddat i plattans app och knappens fil är samma version som xovi/fragaClaude.qmd i repot.
2. Demonen på plattan är version 2 eller senare, alltså den som hittar pennan och beröringen efter namn.
3. remarkable-riddle --demon är igång, vilket syns på plattan som en process `ab13 lyssna`.

Skriptet läser bara. För varje steg skriver det OK, eller vad som saknas och vilket kommando som rättar det.
Slutkod 0 när alla tre är OK, 1 när något saknas och 2 när plattan inte svarar.
"""
from __future__ import annotations

import hashlib
import os
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from pathlib import Path

from remarkable_mcp.demon import BIN
from remarkable_mcp.platta import SSH_PORT, Platta, PlattanSvararInte, ssh_port
from remarkable_mcp.server import ssh_nyckel, vard

XOVI = "/home/root/xovi"
KNAPP = f"{XOVI}/exthome/qt-resource-rebuilder/fragaClaude.qmd"
QMD = Path(__file__).resolve().parents[2] / "xovi" / "fragaClaude.qmd"
DEMON_VERSION = 2
FAKTA = f"""p=$(pidof xochitl | cut -d' ' -f1)
[ -n "$p" ] && echo "preload=$(tr '\\0' '\\n' < /proc/$p/environ | grep '^LD_PRELOAD=' | cut -d= -f2-)"
[ -x {XOVI}/start ] && echo start=ja
[ -f {XOVI}/ingen-autostart ] && echo "sparr=$(head -n 1 {XOVI}/ingen-autostart)"
[ -f {KNAPP} ] && echo "knapp=$(md5sum < {KNAPP} | cut -d' ' -f1)"
[ -x {BIN} ] && echo "demon=$({BIN} version 2>/dev/null || echo gammal)"
for d in $(pidof ab13); do echo "process=$(tr '\\0' ' ' < /proc/$d/cmdline)"; done
exit 0"""
INSTALLERA = "remarkable-demon installera"
RIDDLE = "remarkable-riddle --demon"

Fakta = Mapping[str, list[str]]


@dataclass(frozen=True)
class Steg:
    nummer: int
    namn: str
    ok: bool
    besked: str
    rattelse: str = ""


def las_fakta(text: str) -> dict[str, list[str]]:
    fakta: dict[str, list[str]] = {}
    for rad in text.splitlines():
        nyckel, likhet, varde = rad.partition("=")
        if likhet:
            fakta.setdefault(nyckel.strip(), []).append(varde.strip())
    return fakta


def _forsta(fakta: Fakta, nyckel: str) -> str:
    return (fakta.get(nyckel) or [""])[0]


def ssh_rad(adress: str, port: int, nyckel: str, kommando: str) -> str:
    """Kommandot som Simon klistrar in i PowerShell på datorn."""
    return " ".join(["ssh", "-i", f'"{nyckel}"', *([] if port == SSH_PORT else ["-p", str(port)]),
                     f"root@{adress}", kommando])


def _lyssnar(fakta: Fakta) -> bool:
    """Plattan visar `…/ab13 lyssna`. Emulatorn kör binären genom qemu och visar `qemu-aarch64 …/ab13 …/ab13 lyssna`."""
    for rad in fakta.get("process", []):
        delar = rad.split()
        if any(a.endswith("ab13") and b == "lyssna" for a, b in zip(delar, delar[1:])):
            return True
    return False


def scp_rad(adress: str, port: int, nyckel: str, lokal: str, fjarr: str) -> str:
    """Kopieringskommandot som Simon klistrar in i PowerShell. scp tar porten med stort P."""
    return " ".join(["scp", "-i", f'"{nyckel}"', *([] if port == SSH_PORT else ["-P", str(port)]),
                     f'"{lokal}"', f"root@{adress}:{fjarr}"])


def _scp_standard(lokal: str, fjarr: str) -> str:
    return scp_rad("10.11.99.1", SSH_PORT, "<nyckel>", lokal, fjarr)


def kontrollera_xovi(fakta: Fakta, ssh: Callable[[str], str],
                     scp: Callable[[str, str], str] = _scp_standard) -> Steg:
    if _forsta(fakta, "start") != "ja":
        return Steg(1, "Xovi", False, f"Xovi är inte installerat i {XOVI}.",
                    "Installera Xovi enligt README, avsnittet Xovi på plattan.")
    if "xovi.so" not in _forsta(fakta, "preload") and _forsta(fakta, "sparr"):
        return Steg(1, "Xovi", False, f"Autostarten stoppade Xovi: {_forsta(fakta, 'sparr')}.",
                    f"remarkable-xovi-autostart slapp, sedan {ssh(f'{XOVI}/start')}  (plattan låses, lås upp den "
                    "efteråt)")
    if "xovi.so" not in _forsta(fakta, "preload"):
        return Steg(1, "Xovi", False, "Xovi är installerat, men appen körs utan Xovi. Plattan har startats om.",
                    f"{ssh(f'{XOVI}/start')}  (plattan låses, lås upp den efteråt)")
    knapp = _forsta(fakta, "knapp")
    lagg_dit = f"lägg xovi/fragaClaude.qmd i {KNAPP.rsplit('/', 1)[0]}/ och kör sedan {ssh(f'{XOVI}/start')}"
    if not knapp:
        return Steg(1, "Xovi", False, f"Xovi körs, men knappens fil {KNAPP} saknas.", lagg_dit)
    if knapp != hashlib.md5(QMD.read_bytes()).hexdigest():
        return Steg(1, "Xovi", False, f"Knappens fil på plattan är en annan version än {QMD.name} i repot.",
                    f"{scp(str(QMD), KNAPP)}, sedan {ssh(f'{XOVI}/start')}  (plattan låses, lås upp den efteråt)")
    return Steg(1, "Xovi", True, "Xovi är laddat i appen och knappens fil är samma version som i repot.")


def kontrollera_demon(fakta: Fakta) -> Steg:
    rad = _forsta(fakta, "demon")
    if not rad:
        return Steg(2, "demonen", False, f"Demonen saknas i {BIN}.", INSTALLERA)
    delar = rad.split()
    version = int(delar[1]) if len(delar) == 2 and delar[0] == "ab13" and delar[1].isdigit() else 0
    if version < DEMON_VERSION:
        besked = f"Demonen på plattan är äldre än version {DEMON_VERSION} och saknar namnsökningen."
        if _lyssnar(fakta):
            besked += f" Den gamla demonen lyssnar just nu: starta om {RIDDLE} efter installationen."
        return Steg(2, "demonen", False, besked, INSTALLERA)
    return Steg(2, "demonen", True, f"Demonen är version {version}, med namnsökningen.")


def kontrollera_riddle(fakta: Fakta) -> Steg:
    if _lyssnar(fakta):
        return Steg(3, "Riddle", True, f"ab13 lyssna körs på plattan, alltså är {RIDDLE} kopplad.")
    return Steg(3, "Riddle", False, f"Ingen ab13 lyssna körs på plattan, så {RIDDLE} är inte igång.",
                f"{RIDDLE}  (i ett eget fönster som får stå öppet under provet)")


def kontrollera(fakta: Fakta, ssh: Callable[[str], str],
                scp: Callable[[str, str], str] = _scp_standard) -> list[Steg]:
    return [kontrollera_xovi(fakta, ssh, scp), kontrollera_demon(fakta), kontrollera_riddle(fakta)]


def rapport(steg: list[Steg]) -> tuple[str, int]:
    rader = []
    for s in steg:
        rader.append(f"Steg {s.nummer}, {s.namn}: {'OK' if s.ok else 'SAKNAS'}. {s.besked}")
        if not s.ok:
            rader.append(f"    Rätta med: {s.rattelse}")
    klara = all(s.ok for s in steg)
    rader.append("Alla tre stegen är klara. Skriv frågan i Riddle. Svar med bläck: lägg ned pennan i 6 sekunder "
                 "eller sudda i nedre högra hörnet. Svar som ny PDF: tryck på rutan PDF i snabbmenyn." if klara
                 else "Rätta stegen ovan i ordning och kör remarkable-redo igen.")
    return "\n".join(rader), 0 if klara else 1


def kor(kommando: Callable[[str], bytes], ssh: Callable[[str], str],
        scp: Callable[[str, str], str] = _scp_standard) -> tuple[str, int]:
    try:
        text = kommando(FAKTA).decode("utf-8", "replace")
    except PlattanSvararInte as fel:
        return f"{fel} Väck plattan, kontrollera USB-kabeln och kör remarkable-redo igen.", 2
    return rapport(kontrollera(las_fakta(text), ssh, scp))


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    miljo = os.environ
    try:
        adress, nyckel, port = vard(miljo), ssh_nyckel(miljo), ssh_port()
    except ValueError as fel:
        print(fel, file=sys.stderr)
        return 2
    text, kod = kor(Platta.over_ssh(adress, nyckel).kommando, lambda k: ssh_rad(adress, port, nyckel, k),
                    lambda lokal, fjarr: scp_rad(adress, port, nyckel, lokal, fjarr))
    print(text)
    return kod


if __name__ == "__main__":
    raise SystemExit(main())

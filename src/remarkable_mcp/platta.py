"""Skrivskyddad åtkomst till plattan över SSH.

All kontakt går genom läsmetoderna här. Inget kommando kan ändra något på plattan,
och id:n valideras som UUID innan de når ett kommando.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import socket
import subprocess
import tarfile
import zlib
from collections.abc import Callable, Iterable, Sequence

MAPP = "/home/root/.local/share/remarkable/xochitl"
PENNLOGG = "/home/root/ab13/pennlogg"
USB_VARD = "10.11.99.1"
SSH_PORT = 22
KONTAKT_S = 1.5
TIDSGRANS_S = 120
UUID = re.compile(r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
FILNAMN = re.compile(rf"(?:\./)?({UUID.pattern})\.(metadata|content)")
SIDFIL = re.compile(rf"\./({UUID.pattern})/({UUID.pattern})\.rm (\d+) (\d+)")
LOGGHANDELSE = re.compile(rf"Opening document in unlocked mode: (?P<oppnad>{UUID.pattern})"
                          rf"|worker on (?P<stangd>{UUID.pattern}) now exiting"
                          r"|lock changed: (?P<last>true|false)")
LOGGRADER = 2000
MAX_FILER_PER_ANROP = 200
MAX_FILSTORLEK = 16 * 1024 * 1024
BLOCK = 1024 * 1024
MAX_SIDFIL = 32 * BLOCK
MAX_PDF = 128 * BLOCK
SKARM_BREDD, SKARM_HOJD = 1404, 1872
STAENDE, UPP_OCH_NED = "Portrait", "InvertedPortrait"
ORIENTERING = re.compile(r"Setting new orientation (\w+)")
SKARM_BYTE = SKARM_BREDD * SKARM_HOJD * 4
SKARM_HOPP = 64
MALLOC_HUVUD = 16
MMAPPAD = 2
SIDA_BYTE = 4096
MAPS_RAD = re.compile(r"([0-9a-f]+)-([0-9a-f]+) (\S+) \S+ \S+ \S+\s*(.*)")
SEKTION = re.compile(r"^@@ (\S+)\s*$\n?", re.MULTILINE)
DU_RAD = re.compile(rf"(\d+)\s+({UUID.pattern})(?:\..*)?")
FAKTA = r"""p=$(pidof xochitl | cut -d' ' -f1)
echo '@@ os'; sed -n 's/^IMG_VERSION=//p' /etc/os-release
echo '@@ bygge'; cat /etc/version 2>/dev/null
echo '@@ app'; echo "$p"
echo '@@ journal'; journalctl -b -n 1 -o cat --no-pager 2>/dev/null | wc -l
echo '@@ logg'; journalctl -b "_PID=$p" -o cat --no-pager -n 2000 2>/dev/null | grep -E 'Opening document in|now exiting|lock changed' | tail -n 50
echo '@@ stat'; stat -c '%n %s %Y' @MAPP@
echo '@@ dd'; dd if=/etc/os-release bs=16 count=2 2>/dev/null | wc -c
echo '@@ enheter'; cat /sys/class/input/event2/device/name /sys/class/input/event3/device/name
echo '@@ verktyg'; for v in tar dd stat find journalctl pidof grep; do command -v $v >/dev/null && echo $v; done
echo '@@ program'; for v in systemd-run rm-ssh-over-wlan rsync wget evtest du ip; do command -v $v; done
echo '@@ maps'; cat "/proc/$p/maps"
echo '@@ viloskarm'; find /usr/share/remarkable -maxdepth 3 -type f -name '*.png'
echo '@@ uppdatering'; grep -i -E '^[a-z]*update[a-z]*=' /home/root/.config/remarkable/xochitl.conf 2>/dev/null; systemctl is-enabled update-engine swupdate 2>&1
echo '@@ somn'; ls /sys/power; cat /sys/power/state /sys/power/mem_sleep /sys/power/wake_lock 2>/dev/null; systemctl list-units --type=service --state=running --no-pager --plain --no-legend | cut -d' ' -f1
echo '@@ nat'; ip -4 -o addr show 2>/dev/null; netstat -ltn 2>/dev/null
echo '@@ wlan'; f=$(command -v rm-ssh-over-wlan) && head -n 60 "$f"
echo '@@ disk'; df -k / /home; free -m
echo '@@ demon'; command -v systemd-run; grep ' /home ' /proc/mounts; ls -l /sys/power/wake_lock 2>&1
exit 0""".replace("@MAPP@", MAPP)

logg = logging.getLogger(__name__)


class PlattanSvararInte(Exception):
    """Plattan gav inget användbart svar. Meddelandet är skrivet för att visas för användaren."""


class OgiltigtId(ValueError):
    pass


def _giltigt(id_: str) -> str:
    if not UUID.fullmatch(id_):
        raise OgiltigtId("Ogiltigt id")
    return id_


def _i_omgangar(poster: list[str]) -> Iterable[str]:
    for start in range(0, len(poster), MAX_FILER_PER_ANROP):
        yield " ".join(poster[start:start + MAX_FILER_PER_ANROP])


def ssh_port() -> int:
    """REMARKABLE_SSH_PORT pekar ut emulatorn (2222). Plattan själv svarar alltid på 22."""
    text = os.environ.get("REMARKABLE_SSH_PORT", "").strip()
    if not text:
        return SSH_PORT
    if not text.isdigit() or not 0 < int(text) < 65536:
        raise ValueError(f"REMARKABLE_SSH_PORT ska vara ett portnummer, inte {text!r}.")
    return int(text)


def ssh_argv(vard: str, nyckel: str, kommando: str) -> list[str]:
    """HostKeyAlias: varje adress prövas mot nyckeln från USB, så att en annan enhet på nätet nekas.

    En annan port är en annan enhet, emulatorn, och får en egen post i known_hosts.
    """
    port = ssh_port()
    alias = USB_VARD if port == SSH_PORT else f"{vard}:{port}"
    return [os.environ.get("REMARKABLE_SSH", "ssh"), "-F", "none", "-i", nyckel, "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes",
            "-o", "ConnectTimeout=6", "-o", "StrictHostKeyChecking=accept-new",
            *([] if port == SSH_PORT else ["-p", str(port)]),
            "-o", f"HostKeyAlias={alias}", f"root@{vard}", kommando]


def svarar(vard: str) -> bool:
    try:
        with socket.create_connection((vard, ssh_port()), timeout=KONTAKT_S):
            return True
    except OSError:
        return False


def valj_vard(vardar: Sequence[str], kontakt: Callable[[str], bool] = svarar) -> str:
    """Första adressen som svarar. Svarar ingen blir det den första, så att felet blir plattans vanliga."""
    if len(vardar) == 1:
        return vardar[0]
    return next((vard for vard in vardar if kontakt(vard)), vardar[0])


def skarmomrade(rader: Iterable[str]) -> tuple[int, int]:
    """Området direkt efter sista DRM-bufferten. DRM-buffertarna är panelens drivdata och går inte att läsa."""
    rader = [rad.rstrip() for rad in rader]
    sista = max((i for i, rad in enumerate(rader) if rad.endswith("/dev/dri/card0")), default=None)
    treff = MAPS_RAD.fullmatch(rader[sista + 1]) if sista is not None and sista + 1 < len(rader) else None
    if treff is None or treff[3] != "rw-p" or treff[4]:
        raise PlattanSvararInte("Hittar inte skärmbilden i appens minne.")
    return int(treff[1], 16), int(treff[2], 16)


class Platta:
    def __init__(self, kor: Callable[[str], bytes]):
        self._kor = kor

    @classmethod
    def over_ssh(cls, vard: str | Sequence[str], nyckel: str, kontakt: Callable[[str], bool] = svarar) -> "Platta":
        """Adressen väljs vid varje anrop, eftersom kabeln kan komma och gå medan servern kör."""
        vardar = [vard] if isinstance(vard, str) else list(vard)

        def kor(kommando: str) -> bytes:
            aktuell = valj_vard(vardar, kontakt)
            try:
                return subprocess.run(ssh_argv(aktuell, nyckel, kommando), capture_output=True,
                                      stdin=subprocess.DEVNULL, check=True,
                                      timeout=TIDSGRANS_S).stdout
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired, OSError) as fel:
                logg.warning("SSH mot %s misslyckades: %s", aktuell, type(fel).__name__)
                raise PlattanSvararInte(
                    "Kunde inte nå plattan. Kontrollera att den är vaken och nås över USB eller Wi-Fi."
                ) from fel
        return cls(kor)

    def metadata(self) -> dict[str, dict]:
        return self._las_tar(f"cd {MAPP} && tar cf - ./*.metadata")

    def content(self, dokument_ids: Iterable[str]) -> dict[str, dict]:
        """Dokumentens .content. Dokument utan fil saknas i svaret."""
        filer = [f"{_giltigt(i)}.content" for i in dokument_ids]
        ut: dict[str, dict] = {}
        for omgang in _i_omgangar(filer):
            ut |= self._las_tar(f'cd {MAPP} || exit 1; set --; for f in {omgang}; do '
                                f'if [ -f "$f" ]; then set -- "$@" "$f"; fi; done; '
                                f'if [ $# -gt 0 ]; then tar cf - "$@"; fi')
        return ut

    def sida(self, dokument_id: str, sida_id: str) -> bytes:
        """Sidans .rm-fil. Tom när sidan aldrig har skrivits på."""
        vag = f"{MAPP}/{_giltigt(dokument_id)}/{_giltigt(sida_id)}.rm"
        data = self._kor(f"if [ -f {vag} ]; then dd if={vag} bs={BLOCK} count={MAX_SIDFIL // BLOCK + 1}; fi")
        if len(data) > MAX_SIDFIL:
            raise PlattanSvararInte("Sidan är för stor för att hämtas.")
        return data

    def pdf(self, dokument_id: str) -> bytes:
        """Dokumentets PDF-fil. Tom när filen saknas."""
        vag = f"{MAPP}/{_giltigt(dokument_id)}.pdf"
        data = self._kor(f"if [ -f {vag} ]; then dd if={vag} bs={BLOCK} count={MAX_PDF // BLOCK + 1}; fi")
        if len(data) > MAX_PDF:
            raise PlattanSvararInte("PDF-filen är för stor för att hämtas.")
        return data

    def arkiv(self, dokument_id: str) -> bytes:
        """Dokumentets sidor och beskrivningsfiler som tar. PDF-filen och tumnaglarna följer inte med."""
        d = _giltigt(dokument_id)
        return self._kor(f'cd {MAPP} || exit 1; set --; for f in {d} {d}.metadata {d}.content {d}.pagedata; do '
                         f'if [ -e "$f" ]; then set -- "$@" "$f"; fi; done; '
                         f'if [ $# -gt 0 ]; then tar cf - "$@"; fi')

    def skrivna_sidor(self, dokument_ids: Iterable[str]) -> dict[tuple[str, str], str]:
        """Stämpel (storlek-ändringstid) för varje sida med en .rm-fil i de angivna dokumenten."""
        ids = [_giltigt(i) for i in dokument_ids]
        tillatna = set(ids)
        ut: dict[tuple[str, str], str] = {}
        for omgang in _i_omgangar(ids):
            svar = self._kor(f'cd {MAPP} || exit 1; for d in {omgang}; do if [ -d "$d" ]; then '
                             f'find "./$d" -maxdepth 1 -name \'*.rm\' -exec stat -c \'%n %s %Y\' {{}} +; fi; done')
            treffar = (SIDFIL.fullmatch(rad.strip()) for rad in svar.decode("utf-8", "replace").splitlines())
            ut |= {(t[1], t[2]): f"{t[3]}-{t[4]}" for t in treffar if t and t[1] in tillatna}
        return ut

    def oppet_dokument(self) -> str | None:
        """Dokumentet som appen visar enligt sin egen logg. None bakom låsskärmen och när inget är öppet."""
        svar = self._kor(f"p=$(pidof xochitl) && journalctl -b _PID=$p -o cat --no-pager -n {LOGGRADER} 2>/dev/null "
                         "| grep -E 'Opening document in|now exiting|lock changed'").decode("utf-8", "replace")
        oppet: str | None = None
        last = False
        for handelse in LOGGHANDELSE.finditer(svar):
            if handelse["oppnad"]:
                oppet = handelse["oppnad"]
            elif handelse["last"]:
                last = handelse["last"] == "true"
            elif handelse["stangd"] == oppet:
                oppet = None
        return None if last else oppet

    def orientering(self) -> str:
        """Hur appen vänder bilden. Plattan vrider sig efter sensorn och loggar varje byte."""
        svar = self._kor("p=$(pidof xochitl) && journalctl -b _PID=$p -o cat --no-pager 2>/dev/null "
                         "| grep 'Setting new orientation' | tail -n 1").decode("utf-8", "replace")
        lagen = ORIENTERING.findall(svar)
        return lagen[-1] if lagen else STAENDE

    def _minne(self, pid: int, adress: int, antal: int, packa: bool = False) -> bytes:
        forsta = adress // SIDA_BYTE
        sidor = (adress % SIDA_BYTE + antal + SIDA_BYTE - 1) // SIDA_BYTE
        data = self._kor(f"dd if=/proc/{pid}/mem bs={SIDA_BYTE} skip={forsta} count={sidor} 2>/dev/null"
                         + (" | gzip -1" if packa else ""))
        if packa:
            try:
                data = zlib.decompressobj(31).decompress(data, sidor * SIDA_BYTE)
            except zlib.error as fel:
                raise PlattanSvararInte("Skärmbilden kom inte fram hel.") from fel
        return data[adress % SIDA_BYTE:adress % SIDA_BYTE + antal]

    def _skarmplats(self) -> tuple[int, int]:
        rader = self._kor("p=$(pidof xochitl | cut -d' ' -f1) && echo $p && grep -A1 /dev/dri/card0 /proc/$p/maps"
                          ).decode("utf-8", "replace").splitlines()
        if not rader or not rader[0].isdigit():
            raise PlattanSvararInte("Hittar inte plattans app.")
        pid = int(rader[0])
        adress, slut = skarmomrade(rader[1:])
        for _ in range(SKARM_HOPP):
            huvud = self._minne(pid, adress, MALLOC_HUVUD)
            if len(huvud) < MALLOC_HUVUD:
                break
            falt = int.from_bytes(huvud[8:], "little")
            storlek = falt & ~7
            if storlek >= SKARM_BYTE + MALLOC_HUVUD:
                if adress + MALLOC_HUVUD + SKARM_BYTE > slut:
                    break
                return pid, adress + MALLOC_HUVUD
            if storlek < MALLOC_HUVUD or adress + storlek + MALLOC_HUVUD > slut:
                break
            adress += storlek
            if falt & MMAPPAD:  # Mätt 8/11: ett mmappat block slutar 16 byte före sidgränsen där nästa börjar.
                adress = -(-adress // SIDA_BYTE) * SIDA_BYTE
        raise PlattanSvararInte("Hittar inte skärmbilden i appens minne.")

    def skarmadress(self) -> int:
        """Var bilden ligger. Läser inga bildpunkter, så plattprovet kan använda den vid varje öppen bok."""
        return self._skarmplats()[1]

    def skarm(self) -> bytes:
        """Skärmen som BGRA, 1404 x 1872, ur appens eget minne. Läser bara. Spärren ligger i tjanst.py."""
        pid, adress = self._skarmplats()
        data = self._minne(pid, adress, SKARM_BYTE, packa=True)
        if len(data) != SKARM_BYTE:
            raise PlattanSvararInte("Skärmbilden kom inte fram hel.")
        return data

    def kommando(self, kommando: str) -> bytes:
        return self._kor(kommando)

    def pennlogg(self, dokument_id: str) -> list[dict]:
        """Dragens tider i ett dokument. Trasiga rader hoppas över, så att ett avbrutet skriv inte stoppar läsningen."""
        fil = f"{PENNLOGG}/{_giltigt(dokument_id)}.jsonl"
        data = self._kor(f"[ -f {fil} ] && dd if={fil} bs={BLOCK} count=8 2>/dev/null; exit 0")
        ut: list[dict] = []
        for rad in data.decode("utf-8", "replace").splitlines():
            try:
                post = json.loads(rad)
            except ValueError:
                continue
            if isinstance(post, dict) and all(isinstance(post.get(n), int) for n in ("t0", "t1", "x", "y", "n")):
                ut.append(post)
        return ut

    def os_version(self) -> str:
        return self._kor("sed -n 's/^IMG_VERSION=//p' /etc/os-release").decode("utf-8", "replace").strip().strip('"')

    def fakta(self) -> dict[str, str]:
        """Plattfakta för plattprovet, sektion för sektion. Skriptet läser bara."""
        delar = SEKTION.split(self._kor(FAKTA).decode("utf-8", "replace"))
        return {namn: text.strip() for namn, text in zip(delar[1::2], delar[2::2])}

    def storlekar(self, dokument_ids: Iterable[str]) -> dict[str, int]:
        """Kibibyte per dokument: sidmappen och dokumentets filer."""
        ids = [_giltigt(i) for i in dokument_ids]
        ut = dict.fromkeys(ids, 0)
        for omgang in _i_omgangar(ids):
            svar = self._kor(f'cd {MAPP} || exit 1; for d in {omgang}; do du -sk "$d" "$d".* 2>/dev/null; done; exit 0')
            for treff in map(DU_RAD.fullmatch, svar.decode("utf-8", "replace").splitlines()):
                if treff and treff[2] in ut:
                    ut[treff[2]] += int(treff[1])
        return ut

    def _las_tar(self, kommando: str) -> dict[str, dict]:
        data = self._kor(kommando)
        if not data:
            return {}
        ut: dict[str, dict] = {}
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:") as arkiv:
            for post in arkiv:
                treff = FILNAMN.fullmatch(post.name)
                strom = arkiv.extractfile(post) if treff and post.isfile() else None
                if strom is None:
                    continue
                if post.size > MAX_FILSTORLEK:
                    logg.warning("Hoppar över %s: %d byte", post.name, post.size)
                    continue
                try:
                    varde = json.loads(strom.read().decode("utf-8"))
                except (ValueError, RecursionError) as fel:
                    logg.warning("Hoppar över %s: %s", post.name, type(fel).__name__)
                    continue
                if isinstance(varde, dict):
                    ut[treff[1]] = varde
                else:
                    logg.warning("Hoppar över %s: inget JSON-objekt", post.name)
        return ut

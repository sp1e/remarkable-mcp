"""Plattprovet: kontrollerar plattfakta som koden bygger på och säger vilken funktion ett fel slår ut.

Allt utom --skriv läser bara. Spärrade dokument öppnas aldrig: spärren prövas mot metadata och listan.
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass
from datetime import date
from functools import partial
from pathlib import Path

from remarkable_mcp.katalog import dokument_i_sparrad_mapp, pdf_sida, sidor_i_ordning
from remarkable_mcp.lager import Textlager
from remarkable_mcp.penna import Pennskrivare, drag_som_paket, las_kalibrering
from remarkable_mcp.platta import LOGGHANDELSE, Platta, PlattanSvararInte
from remarkable_mcp.rendering import HOJD, OlasbarSida, las_streck
from remarkable_mcp.riddle import KAL_FORSOK, KAL_MARKE, KAL_VANTA_S, MARGINAL, valj_bok
from remarkable_mcp.server import datamapp, las_sparrade, ssh_nyckel, usb_vard, vard, vardar
from remarkable_mcp.tjanst import Anteckningar, Nekad

TESTAD_OS = "3.30.0.108"
TESTADE_OS = ("3.29.1.0", TESTAD_OS)  # 3.30.0.108 mätt 21/11: alla åtta funktioner ok.
RM_VERSION = 6
RM_HUVUD = re.compile(rb"reMarkable \.lines file, version=(\d+)")
DD_BYTE = 32
STAT_RAD = re.compile(r"\S+ \d+ \d+")
PENNENHETER = ["Elan marker input", "Elan touch input"]
VERKTYG = ("tar", "dd", "stat", "find", "journalctl", "pidof", "grep")
PROVDOKUMENT = 5
PROVSIDFILER = 8
WEBB_S = 5.0
OK, VARNING, FEL = "ok", "varning", "fel"
LASNING, SPARREN, ANDRADE, PDF, RIDDLE, RITPLATTA, UPPLADDNING, SKARMEN = (
    "Läsning", "Spärren", "Ändrade sidor", "PDF-sidor", "Riddle", "Ritplattan", "Uppladdning", "Skärmen")
FUNKTIONER = (LASNING, SPARREN, ANDRADE, PDF, RIDDLE, RITPLATTA, UPPLADDNING, SKARMEN)

logg = logging.getLogger(__name__)


@dataclass(frozen=True)
class Utfall:
    kontroll: str
    status: str
    besked: str
    funktioner: tuple[str, ...] = ()


def _fakta(fakta: Mapping[str, str], namn: str) -> str:
    return fakta.get(namn, "").strip()


def kontrollera_os(fakta: Mapping[str, str]) -> Utfall:
    version = _fakta(fakta, "os").strip('"')
    if not version:
        return Utfall("OS", VARNING, "OS-versionen går inte att läsa.")
    if version not in TESTADE_OS:
        return Utfall("OS", VARNING, f"OS {version} är inte testat. Koden är mätt på {TESTAD_OS}.")
    return Utfall("OS", OK, f"OS {version}.")


def kontrollera_logg(fakta: Mapping[str, str]) -> Utfall:
    if not _fakta(fakta, "app"):
        return Utfall("Öppen bok", FEL, "Appen xochitl körs inte, så boken går inte att avgöra.", (RIDDLE,))
    if _fakta(fakta, "journal") in ("", "0"):
        return Utfall("Öppen bok", FEL, "Journalen är tom, så boken går inte att avgöra.", (RIDDLE,))
    oppnade = [r for r in _fakta(fakta, "logg").splitlines() if "Opening document in" in r]
    if not oppnade:
        return Utfall("Öppen bok", VARNING, "Ingen bok är öppnad sedan start. Öppna en bok och kör provet igen.",
                      (RIDDLE,))
    if not any(LOGGHANDELSE.search(r) for r in oppnade):
        return Utfall("Öppen bok", FEL, "Boken går inte att avgöra: appens logg har ändrat form.", (RIDDLE,))
    return Utfall("Öppen bok", OK, "Appens logg visar öppen bok.", (RIDDLE,))


def kontrollera_stat(fakta: Mapping[str, str]) -> Utfall:
    if STAT_RAD.fullmatch(_fakta(fakta, "stat")):
        return Utfall("stat", OK, "stat -c svarar som väntat.", (ANDRADE,))
    return Utfall("stat", FEL, "Ändrade sidor går inte att se: stat -c svarar på ett nytt sätt.", (ANDRADE,))


def kontrollera_dd(fakta: Mapping[str, str]) -> Utfall:
    if _fakta(fakta, "dd") == str(DD_BYTE):
        return Utfall("dd", OK, "dd läser med tak.", (LASNING, PDF))
    return Utfall("dd", FEL, "Sidor går inte att hämta: dd svarar på ett nytt sätt.", (LASNING, PDF))


def kontrollera_enheter(fakta: Mapping[str, str]) -> Utfall:
    if _fakta(fakta, "enheter").splitlines() == PENNENHETER:
        return Utfall("Pennenheter", OK, "Penna och pekskärm ligger på event2 och event3.", (RIDDLE, RITPLATTA))
    return Utfall("Pennenheter", FEL, "Pennan går inte att läsa: enheterna event2 och event3 har bytt namn eller plats.",
                  (RIDDLE, RITPLATTA))


def kontrollera_verktyg(fakta: Mapping[str, str]) -> Utfall:
    saknas = sorted(set(VERKTYG) - set(_fakta(fakta, "verktyg").split()))
    if saknas:
        return Utfall("Verktyg", FEL, f"Plattan saknar {', '.join(saknas)}.", (LASNING, ANDRADE, RIDDLE))
    return Utfall("Verktyg", OK, "Plattans kommandon finns.", (LASNING,))


def kontrollera_metadata(metadata: Mapping[str, dict]) -> Utfall:
    """Saknas parent hamnar ett dokument i roten, utanför en spärrad mapp. Därför är det ett fel i spärren."""
    for post in metadata.values():
        hel = isinstance(post, dict) and "type" in post and (
            post["type"] not in ("DocumentType", "CollectionType") or {"parent", "visibleName"} <= set(post))
        if not hel:
            return Utfall("Metadata", FEL, "Metadataformatet har ändrats, så spärren går inte att lita på.", (SPARREN,))
    return Utfall("Metadata", OK, "Metadata har väntade fält.", (SPARREN,))


def kontrollera_sparren(metadata: Mapping[str, dict], synliga: Iterable[str], sparrade: set[str]) -> Utfall:
    if not sparrade:
        return Utfall("Spärr", VARNING, "Ingen mapp är spärrad.", (SPARREN,))
    lackor = dokument_i_sparrad_mapp(metadata, sparrade) & set(synliga)
    if lackor:
        return Utfall("Spärr", FEL, f"{len(lackor)} spärrade dokument syns i listan.", (SPARREN,))
    return Utfall("Spärr", OK, "Inget spärrat dokument syns.", (SPARREN,))


def kontrollera_rm(sidfiler: list[bytes]) -> Utfall:
    if not sidfiler:
        return Utfall(".rm", VARNING, "Ingen skriven sida att prova.", (LASNING,))
    for data in sidfiler:
        treff = RM_HUVUD.match(data)
        if treff is None or int(treff[1]) != RM_VERSION:
            version = treff[1].decode() if treff else "okänd"
            return Utfall(".rm", FEL, f"Sidorna har format {version}. Koden läser format {RM_VERSION}.", (LASNING,))
        try:
            las_streck(data)
        except OlasbarSida:
            return Utfall(".rm", FEL, "En sida går inte att tolka.", (LASNING,))
    return Utfall(".rm", OK, f"{len(sidfiler)} sidor i format {RM_VERSION} gick att läsa.", (LASNING,))


def kontrollera_pdf(contents: list[dict]) -> Utfall:
    if not contents:
        return Utfall("redir", VARNING, "Ingen PDF att prova.", (PDF,))
    if any(pdf_sida(c, s) is not None for c in contents for s in sidor_i_ordning(c)):
        return Utfall("redir", OK, "PDF-sidorna har redir.", (PDF,))
    return Utfall("redir", FEL, "PDF-sidan går inte att lägga under pennan: redir saknas.", (PDF,))


def kontrollera_skarm(adress: Callable[[], int]) -> Utfall:
    try:
        adress()
    except PlattanSvararInte as fel:
        return Utfall("Skärmbild", FEL, str(fel), (SKARMEN,))
    return Utfall("Skärmbild", OK, "Bilden ligger där koden letar.", (SKARMEN,))


def kontrollera_webb(svarar: Callable[[], bool]) -> Utfall:
    if svarar():
        return Utfall("USB-webben", OK, "USB-webben svarar.", (UPPLADDNING,))
    return Utfall("USB-webben", VARNING, "USB-webben svarar inte. Slå på den under Settings > Storage.", (UPPLADDNING,))


def kontrollera_lasning(tjanst: Anteckningar, alla: bool, forlopp: Callable[[str], None] = lambda _: None) -> Utfall:
    lasta = trasiga = 0
    poster = tjanst.lista()[:None if alla else PROVDOKUMENT]
    for plats, post in enumerate(poster, 1):
        sidor = post["sidor"] if alla else min(post["sidor"], 1)
        forlopp(f"Dokument {plats} av {len(poster)}: {sidor} sidor")
        for nummer in range(1, sidor + 1):
            try:
                tjanst.sida(post["id"], nummer)
                lasta += 1
            except (OlasbarSida, Nekad) as fel:
                logg.warning("Sidan gick inte att läsa: %s sida %d: %s", post["id"], nummer, fel)
                trasiga += 1
    if trasiga:
        return Utfall("Sidor", FEL, f"{trasiga} sidor gick inte att läsa, {lasta} gick.", (LASNING,))
    return Utfall("Sidor", OK, f"{lasta} sidor gick att läsa.", (LASNING,))


def webb_svarar(adress: str) -> bool:
    oppnare = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with oppnare.open(f"http://{adress}/documents/", timeout=WEBB_S) as svar:
            svar.read()
        return True
    except (urllib.error.URLError, OSError) as fel:
        logg.info("USB-webben svarar inte: %s", type(fel).__name__)
        return False


def helt_prov(platta: Platta, tjanst: Anteckningar, sparrade: set[str], webb: Callable[[], bool],
              alla: bool = False, forlopp: Callable[[str], None] = lambda _: None) -> tuple[list[Utfall], dict]:
    """Utfallen plus mätpaketet för de plattfakta idéerna behöver."""
    fakta = platta.fakta()
    metadata = platta.metadata()
    utfall = [check(fakta) for check in (kontrollera_os, kontrollera_logg, kontrollera_stat, kontrollera_dd,
                                         kontrollera_enheter, kontrollera_verktyg)]
    utfall += [kontrollera_webb(webb), kontrollera_metadata(metadata), kontrollera_skarm(platta.skarmadress)]
    matning = {namn: varde for namn, varde in fakta.items() if namn != "logg"}
    try:
        poster = tjanst.tillatna_med_content()
    except Nekad as fel:
        return [*utfall, Utfall("Spärr", FEL, str(fel), (SPARREN, LASNING, ANDRADE, PDF, RIDDLE))], matning
    utfall += [kontrollera_sparren(metadata, [d.id for d, _ in poster], sparrade),
               kontrollera_rm(tjanst.skrivna_sidfiler(PROVSIDFILER)),
               kontrollera_pdf([c for _, c in poster if c.get("fileType") == "pdf"]),
               kontrollera_lasning(tjanst, alla, forlopp)]
    storlekar = platta.storlekar(d.id for d, _ in poster)
    matning["storlek_kb"] = {"dokument": len(storlekar), "summa": sum(storlekar.values()),
                             "storsta": max(storlekar.values(), default=0)}
    return utfall, matning


def per_funktion(utfall: Iterable[Utfall]) -> dict[str, list[str]]:
    """Fel och varningar per funktion. En tom lista betyder att funktionen klarade provet."""
    samlat: dict[str, list[str]] = {namn: [] for namn in FUNKTIONER}
    for post in utfall:
        if post.status != OK:
            for funktion in post.funktioner:
                samlat[funktion].append(post.besked)
    return samlat


def huvudstatus(utfall: Iterable[Utfall]) -> int:
    return 1 if any(u.status == FEL for u in utfall) else 0


def _skriv_lage(fil: Path, version: str, dag: str) -> None:
    fil.parent.mkdir(parents=True, exist_ok=True)
    fil.write_text(json.dumps({"os": version, "datum": dag}), encoding="utf-8")


def _las_lage(fil: Path) -> dict:
    return json.loads(fil.read_text(encoding="utf-8")) if fil.exists() else {}


def runda(platta, helt: Callable[[], list[Utfall]], fil: Path, dag: str) -> list[str]:
    """Rader till HK-47. Tom lista när inget är nytt. Hela provet körs en gång per dag eller vid nytt OS."""
    forra = _las_lage(fil)
    version = platta.os_version()
    if forra.get("os") == version and forra.get("datum") == dag:
        return []
    rader = [f"Plattan har nytt OS: {forra['os']} blev {version}."] if forra.get("os") not in (None, version) else []
    rader += [f"{funktion}: {besked}" for post in helt() if post.status == FEL
              for funktion, besked in ((f, post.besked) for f in post.funktioner[:1])]
    _skriv_lage(fil, version, dag)
    return rader


def skrivprov(oppen: Callable[[], bool], stamplar: Callable[[], dict], rita: Callable[[], None],
              vanta: Callable[[float], None] = time.sleep, forsok: int = KAL_FORSOK) -> Utfall:
    """Ritar ett märke och väntar in att sidans fil ändras. Vägrar utan öppen Riddle."""
    if not oppen():
        return Utfall("Skrivning", FEL, "Öppna boken Riddle och kör provet igen.")
    fore = stamplar()
    rita()
    for _ in range(forsok):
        if stamplar() != fore:
            return Utfall("Skrivning", OK, "Märket är ritat och sparat.", (RIDDLE,))
        vanta(KAL_VANTA_S)
    return Utfall("Skrivning", FEL, "Märket syns inte i sidans fil efter två minuter.", (RIDDLE,))


def _rita_marke(skrivare: Callable, kalibrering) -> None:
    x, y = kalibrering.till_enhet(0.0, HOJD - 2 * MARGINAL)
    with skrivare() as penna:
        penna.spela(drag_som_paket([(x, y), (x + KAL_MARKE, y), (x + KAL_MARKE, y + KAL_MARKE)]))


def _skriv(platta: Platta, tjanst: Anteckningar, fil: Path, skrivare: Callable) -> int:
    kalibrering = las_kalibrering(fil)
    if kalibrering is None:
        print("Kör remarkable-riddle kalibrera först.", file=sys.stderr)
        return 1
    bok_id = valj_bok(tjanst.lista())
    utfall = skrivprov(lambda: platta.oppet_dokument() == bok_id, lambda: platta.skrivna_sidor([bok_id]),
                       partial(_rita_marke, skrivare, kalibrering))
    print(f"{utfall.kontroll}: {utfall.besked}")
    return huvudstatus([utfall])


def _skriv_ut(utfall: list[Utfall], matning: dict, mapp: Path) -> None:
    mapp.mkdir(parents=True, exist_ok=True)
    fil = mapp / "matning.json"
    fil.write_text(json.dumps(matning, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"Plattprovet: {next(u.besked for u in utfall if u.kontroll == 'OS')}")
    for funktion, besked in per_funktion(utfall).items():
        print(f"{funktion}: {' '.join(besked) or 'ok'}")
    print(f"Mätpaket: {fil}")


def main() -> int:
    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("rmscene").setLevel(logging.ERROR)
    val = argparse.ArgumentParser(description="Kontrollera plattfakta som koden bygger på.")
    val.add_argument("--alla", action="store_true", help="läs alla sidor i stället för ett urval")
    val.add_argument("--runda", action="store_true", help="skriv bara ut nytt OS och fel, en gång per dag")
    val.add_argument("--skriv", action="store_true", help="rita ett märke i den öppna boken Riddle")
    argument = val.parse_args()
    miljo = os.environ
    data, adress, nyckel = datamapp(miljo), vard(miljo), ssh_nyckel(miljo)
    sparrade = las_sparrade(miljo)
    platta = Platta.over_ssh(vardar(miljo), nyckel)
    tjanst = Anteckningar(platta, Textlager(data / "prov" / "texter.json"), sparrade, data)
    webb = partial(webb_svarar, usb_vard(miljo))
    try:
        if argument.skriv:
            return _skriv(platta, tjanst, data / "penna.json", partial(Pennskrivare, adress, nyckel))
        if argument.runda:
            rader = runda(platta, lambda: helt_prov(platta, tjanst, sparrade, webb)[0], data / "prov" / "lage.json",
                          date.today().isoformat())
            print("\n".join(rader), end="\n" if rader else "")
            return 0
        utfall, matning = helt_prov(platta, tjanst, sparrade, webb, argument.alla,
                                    partial(print, file=sys.stderr, flush=True))
        _skriv_ut(utfall, matning, data / "prov")
        _skriv_lage(data / "prov" / "lage.json", platta.os_version(), date.today().isoformat())
        return huvudstatus(utfall)
    except PlattanSvararInte as fel:
        print(fel, file=sys.stderr)
        return 2
    except (Nekad, ValueError) as fel:
        print(fel, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())

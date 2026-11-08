"""Viloskärmen som tavla: bilden som plattan visar när den somnar.

Appen läser /usr/share/remarkable/suspended.png (mätt på 3.29.1.0, 1404 x 1872 RGBA). Rot-partitionen är skrivskyddad,
så tavlan läggs i /home och monteras över systembilden med mount --bind. Monteringen försvinner vid omstart och
körs bara av Simon själv. Bilden syns för alla som ser plattan: den visar planens rader och antal ur HK-47, aldrig
förslagens text.
"""
from __future__ import annotations

import argparse
import io
import json
import os
import subprocess
import sys
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path

from PIL import Image, ImageDraw

from remarkable_mcp.beslutsblad import HkKlient, _typsnitt
from remarkable_mcp.demon import MAPP
from remarkable_mcp.platta import Platta, PlattanSvararInte, ssh_argv
from remarkable_mcp.rendering import BREDD, HOJD

SYSTEMBILD = "/usr/share/remarkable/suspended.png"
EGEN = f"{MAPP}/suspended.png"
HK47_PRIVAT = "http://127.0.0.1:4748"
PLANFIL = "viloskarm.json"
KANT = 110
RUBRIK, RAD, FOT = 96, 56, 36
RADAVSTAND = 1.45


@dataclass(frozen=True)
class Tavla:
    rubrik: str
    rader: list[str]
    fot: str


def _radbryt(rita: ImageDraw.ImageDraw, text: str, typsnitt, bredd: int) -> list[str]:
    rader, aktuell = [], ""
    for ord_ in text.split():
        prov = f"{aktuell} {ord_}".strip()
        if aktuell and rita.textlength(prov, font=typsnitt) > bredd:
            rader.append(aktuell)
            aktuell = ord_
        else:
            aktuell = prov
    return [*rader, aktuell] if aktuell else rader


def rita(tavla: Tavla) -> Image.Image:
    """Svart text på vitt. Rader som inte får plats före foten tas inte med."""
    bild = Image.new("RGBA", (BREDD, HOJD), (255, 255, 255, 255))
    pensel = ImageDraw.Draw(bild)
    bredd = BREDD - 2 * KANT
    y = 260
    for rad in _radbryt(pensel, tavla.rubrik, _typsnitt(RUBRIK), bredd):
        pensel.text((KANT, y), rad, font=_typsnitt(RUBRIK), fill="black")
        y += int(RUBRIK * 1.25)
    y += RAD
    golv = HOJD - 200
    for text in tavla.rader:
        for rad in _radbryt(pensel, text, _typsnitt(RAD), bredd):
            if y + RAD > golv:
                break
            pensel.text((KANT, y), rad, font=_typsnitt(RAD), fill="black")
            y += int(RAD * RADAVSTAND)
        y += RAD // 2
    if tavla.fot:
        pensel.text((KANT, HOJD - 140), tavla.fot, font=_typsnitt(FOT), fill=(90, 90, 90, 255))
    return bild


def tavla_for_dag(plan: Mapping, dag: date) -> Tavla | None:
    post = plan.get(dag.isoformat())
    if not isinstance(post, dict) or not isinstance(post.get("rader"), list):
        return None
    rader = [str(r) for r in post["rader"]]
    return Tavla(str(post.get("rubrik", "")) or f"{dag:%d/%m}", rader, str(post.get("fot", "")))


def _klocka(iso: str | None) -> str | None:
    try:
        return datetime.fromisoformat(iso).strftime("%H.%M") if iso else None
    except ValueError:
        return None


def tavla_ur_lage(lage: Mapping, nu: datetime) -> Tavla:
    """Bara antal och tider. Förslagens rubriker och rapporternas text kan nämna vad som helst."""
    besvarade = set(lage.get("beslut") or {}) | set(lage.get("utskick") or {})
    forslag = (lage.get("rapport") or {}).get("forslag") or []
    vantar = sum(1 for f in forslag if f.get("id") not in besvarade)
    rader = [f"{len(lage.get('sessioner') or [])} droider i tjänst", f"{vantar} förslag väntar på dig"]
    if (runda := _klocka(lage.get("nasta_runda"))) is not None:
        rader.append(f"Nästa runda {runda}")
    procent = ((lage.get("forbrukning") or {}).get("vecka") or {}).get("procent_anvant")
    if isinstance(procent, int):
        rader.append(f"Veckans förbrukning {procent} %")
    if (lage.get("nodlage") or {}).get("lage", "av") != "av":
        rader.append("Nödläge: reservdroiderna är väckta")
    return Tavla("HK-47", rader, f"Läget {nu:%d/%m %H.%M}")


def valj_tavla(plan: Mapping, hamta_lage: Callable[[], dict], nu: datetime) -> Tavla:
    """Dagens plan går först, sedan HK-47. Svarar ingen av dem blir det en tavla med datumet."""
    if (dag := tavla_for_dag(plan, nu.date())) is not None:
        return dag
    try:
        return tavla_ur_lage(hamta_lage(), nu)
    except (OSError, ValueError):
        return Tavla(f"{nu:%d/%m}", ["Plattan sover."], f"Ritad {nu:%H.%M}")


def las_plan(fil: Path) -> dict:
    if not fil.exists():
        return {}
    try:
        plan = json.loads(fil.read_text(encoding="utf-8"))
    except ValueError as fel:
        raise ValueError(f"{fil} går inte att läsa som JSON: {fel}") from fel
    if not isinstance(plan, dict):
        raise ValueError(f"{fil} ska vara ett objekt med datum som nycklar.")
    return plan


def uppladdning_kommando() -> str:
    """Skriver över samma fil. Med mv byts inoden, och monteringen visar då den gamla bilden."""
    return f"mkdir -p {MAPP} && cat > {EGEN}.ny && cat {EGEN}.ny > {EGEN}"


def montera_kommando() -> str:
    return (f"[ -s {EGEN} ] || {{ echo 'Ladda upp tavlan först.'; exit 1; }}; "
            f"grep -q ' {SYSTEMBILD} ' /proc/mounts || mount --bind {EGEN} {SYSTEMBILD}")


def avmontera_kommando() -> str:
    return f"grep -q ' {SYSTEMBILD} ' /proc/mounts && umount {SYSTEMBILD}; exit 0"


def ladda_upp(png: bytes, adress: str, nyckel: str) -> None:
    subprocess.run(ssh_argv(adress, nyckel, uppladdning_kommando()), input=png, capture_output=True, check=True,
                   timeout=120)


def main() -> int:
    from remarkable_mcp.server import datamapp, ssh_nyckel, vard

    for ut in (sys.stdout, sys.stderr):
        ut.reconfigure(encoding="utf-8")
    val = argparse.ArgumentParser(description="Viloskärmen som tavla: dagens plan eller läget i HK-47.")
    val.add_argument("kommando", choices=["rita", "uppdatera", "montera", "avmontera"])
    argument = val.parse_args()
    miljo = os.environ
    data = datamapp(miljo)
    try:
        if argument.kommando in ("rita", "uppdatera"):
            klient = HkKlient(miljo.get("REMARKABLE_HK47", HK47_PRIVAT))
            tavla = valj_tavla(las_plan(data / PLANFIL), klient.lage, datetime.now().astimezone())
            png = io.BytesIO()
            rita(tavla).save(png, format="PNG")
            lokal = data / "viloskarm" / "suspended.png"
            lokal.parent.mkdir(parents=True, exist_ok=True)
            lokal.write_bytes(png.getvalue())
            print(lokal)
            if argument.kommando == "uppdatera":
                ladda_upp(png.getvalue(), vard(miljo), ssh_nyckel(miljo))
                print(f"Tavlan ligger i {EGEN}. Den syns när plattan somnar om den är monterad.")
        else:
            kor = Platta.over_ssh(vard(miljo), ssh_nyckel(miljo)).kommando
            kor(montera_kommando() if argument.kommando == "montera" else avmontera_kommando())
            print("Monterad. Den försvinner vid omstart." if argument.kommando == "montera" else "Avmonterad.")
    except (PlattanSvararInte, OSError, ValueError, subprocess.SubprocessError) as fel:
        print(fel, file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

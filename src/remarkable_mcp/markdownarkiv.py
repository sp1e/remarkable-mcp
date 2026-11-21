"""remarkable-markdown: den sparade texten som Markdown, en fil per bok.

Bara böcker som katalogen släpper igenom exporteras. Text som ligger kvar i lagret från en spärrad eller
raderad bok lämnas orörd. Filerna skrivs bara om när innehållet ändrats, så att ett synkverktyg inte ser
nya filer varje natt. Inget tas bort: en omdöpt bok lämnar sin gamla fil kvar.
"""
from __future__ import annotations

import json
import logging
import os
import re
import sys
import tempfile
from collections import Counter
from collections.abc import Iterable, Mapping
from datetime import datetime
from pathlib import Path

from remarkable_mcp.katalog import Dokument, sidor_i_ordning
from remarkable_mcp.lager import Textlager, _byt_ut
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.server import bygg_tjanst, datamapp
from remarkable_mcp.tjanst import Nekad

MAX_NAMN = 120
NAMNLOS = "Namnlös"
OLAGLIGA = re.compile(r'[\\/:*?"<>|\x00-\x1f\x7f]')
RESERVERADE = {"CON", "PRN", "AUX", "NUL", *(f"{namn}{nr}" for namn in ("COM", "LPT") for nr in range(1, 10))}
EXPORTRAD = re.compile(r'^exporterad: "([^"\n]*)"$', re.MULTILINE)

logg = logging.getLogger(__name__)


def markdownmapp(miljo: Mapping[str, str]) -> Path:
    return Path(miljo.get("REMARKABLE_MARKDOWN") or datamapp(miljo) / "markdown")


def sakert_namn(namn: str) -> str:
    """Ett namn som Windows tar emot och som inte kan peka ut ur arkivmappen."""
    rent = OLAGLIGA.sub("_", namn)[:MAX_NAMN].strip(" ").rstrip(". ")
    if not rent:
        return NAMNLOS
    return f"_{rent}" if rent.split(".")[0].strip().upper() in RESERVERADE else rent


def _undermapp(mapp: str) -> Path:
    return Path(*(sakert_namn(del_) for del_ in mapp.split("/") if del_))


def _filer(dokument: list[Dokument]) -> dict[str, Path]:
    """Relativ fil per bok. Böcker som krockar får början av sitt id i namnet, oavsett vilken som kom först."""
    platser = {d.id: (_undermapp(d.mapp), sakert_namn(d.namn)) for d in dokument}
    antal = Counter((str(mapp).casefold(), namn.casefold()) for mapp, namn in platser.values())
    ut: dict[str, Path] = {}
    for d in dokument:
        mapp, namn = platser[d.id]
        if antal[(str(mapp).casefold(), namn.casefold())] > 1:
            namn = f"{namn} {sakert_namn(d.id[:8])}"
        ut[d.id] = mapp / f"{namn}.md"
    return ut


def _sidor(texter: Mapping, sidor: list[str]) -> list[tuple[int, str]]:
    """Sidnummer och text för sidor som finns kvar i boken och har text."""
    ut = []
    for nummer, sida_id in enumerate(sidor, start=1):
        post = texter.get(sida_id)
        text = post.get("text") if isinstance(post, dict) else None
        if isinstance(text, str) and text.strip():
            ut.append((nummer, text.replace("\r\n", "\n").replace("\r", "\n").strip("\n")))
    return ut


def _innehall(dokument: Dokument, sidor: list[tuple[int, str]], exporterad: datetime) -> bytes:
    stycken = [
        f"---\nremarkable_id: {json.dumps(dokument.id)}\n"
        f'exporterad: "{exporterad.isoformat(timespec="seconds")}"\n---',
        f"# {' '.join(dokument.namn.split()) or NAMNLOS}",
        f"Mapp: {dokument.mapp or 'Rotmappen'} · Exporterad {exporterad:%Y-%m-%d %H.%M}",
    ]
    for nummer, text in sidor:
        stycken += [f"## Sida {nummer}", text]
    return ("\n\n".join(stycken) + "\n").encode("utf-8")


def _oforandrad(fil: Path, dokument: Dokument, sidor: list[tuple[int, str]]) -> bool:
    """Jämför med filen på disk, ritad med filens egen exporttid. Då räknas bara innehållet."""
    if not fil.is_file():
        return False
    gammal = fil.read_bytes()
    traff = EXPORTRAD.search(gammal.decode("utf-8", errors="replace"))
    try:
        tid = datetime.fromisoformat(traff.group(1)) if traff else None
    except ValueError:
        return False
    return tid is not None and _innehall(dokument, sidor, tid) == gammal


def _skriv(fil: Path, data: bytes) -> None:
    """Temporärfil och byte, så att ett synkverktyg aldrig läser en halv fil."""
    fil.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=fil.parent, suffix=".tmp")
    with os.fdopen(fd, "wb") as ut:
        ut.write(data)
    _byt_ut(tmp, fil)


def exportera(texter: Mapping[str, Mapping], katalog: Iterable[tuple[Dokument, dict]], mapp: Path,
              nu: datetime) -> list[Path]:
    """Skriver en .md per tillåten bok med text och svarar med de filer som skrevs.

    Katalogen är dokument och content från tjänstens tillatna_med_content. Lagret slås bara upp på de id:n
    som står där, så text från en spärrad bok kommer aldrig med.
    """
    bocker = list(katalog)
    rot = Path(mapp).resolve()
    filer = _filer([d for d, _ in bocker])
    skrivna: list[Path] = []
    for dokument, content in bocker:
        sidor = _sidor(texter.get(dokument.id) or {}, sidor_i_ordning(content))
        if not sidor:
            continue
        fil = (rot / filer[dokument.id]).resolve()
        if not fil.is_relative_to(rot):
            logg.warning("Hoppar över %s: filen skulle hamna utanför arkivmappen.", dokument.id)
            continue
        if _oforandrad(fil, dokument, sidor):
            continue
        _skriv(fil, _innehall(dokument, sidor, nu))
        skrivna.append(Path(mapp) / filer[dokument.id])
    return skrivna


def main() -> int:
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING)
    logging.getLogger("rmscene").setLevel(logging.ERROR)
    miljo = os.environ
    mapp = markdownmapp(miljo)
    try:
        katalog = bygg_tjanst(miljo).tillatna_med_content()
        texter = Textlager(datamapp(miljo) / "texter.json").alla()
        skrivna = exportera(texter, katalog, mapp, datetime.now())
        print(json.dumps({"mapp": str(mapp), "skrivna": [str(f) for f in skrivna]}, ensure_ascii=False))
    except (Nekad, PlattanSvararInte, OSError, ValueError) as fel:
        print(str(fel), file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Tidsmaskinen: en bild per dag av dokument som ändrats, sparad på datorn.

Spärrade dokument kommer aldrig hit, och inget skrivs till plattan.
Data: <mapp>/index.json och <mapp>/<datum>/<dokument_id>.tar.
"""
from __future__ import annotations

import json
import os
import re
import tarfile
import tempfile
from dataclasses import dataclass
from pathlib import Path

from remarkable_mcp.katalog import Dokument, sidor_i_ordning

MAX_ARKIV_KB = 256 * 1024
DATUM = re.compile(r"\d{4}-\d{2}-\d{2}")


def _skriv_atomiskt(fil: Path, data: bytes) -> None:
    fil.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=fil.parent, suffix=".tmp")
    with os.fdopen(fd, "wb") as ut:
        ut.write(data)
    os.replace(tmp, fil)


@dataclass(frozen=True)
class Arkiv:
    """Ett dokument som det såg ut en viss dag. Filer läses en och en, och inget packas upp på disken."""
    fil: Path
    dokument: Dokument
    datum: str

    def _las(self, namn: str) -> bytes | None:
        with tarfile.open(self.fil, "r:") as arkiv:
            try:
                strom = arkiv.extractfile(namn)
            except KeyError:
                return None
            return strom.read() if strom else None

    def content(self) -> dict:
        data = self._las(f"{self.dokument.id}.content")
        return json.loads(data) if data else {}

    def sidor(self) -> list[str]:
        return sidor_i_ordning(self.content())

    def sida(self, sida_id: str) -> bytes:
        return self._las(f"{self.dokument.id}/{sida_id}.rm") or b""


class Tidsmaskin:
    def __init__(self, mapp: Path):
        self._mapp = Path(mapp)
        self._indexfil = self._mapp / "index.json"

    def _index(self) -> dict[str, dict]:
        return json.loads(self._indexfil.read_text(encoding="utf-8")) if self._indexfil.exists() else {}

    def stampel(self, dokument_id: str) -> str | None:
        return self._index().get(dokument_id, {}).get("stampel")

    def spara(self, dokument: Dokument, datum: str, stampel: str, data: bytes) -> None:
        """En andra bild samma dag ersätter den första, så att varje dag har sitt slutläge."""
        _skriv_atomiskt(self._mapp / datum / f"{dokument.id}.tar", data)
        index = self._index()
        post = index.setdefault(dokument.id, {"datum": []})
        post |= {"namn": dokument.namn, "mapp": dokument.mapp, "stampel": stampel,
                 "datum": sorted({*post["datum"], datum})}
        _skriv_atomiskt(self._indexfil, json.dumps(index, ensure_ascii=False, indent=1).encode("utf-8"))

    def historik(self) -> list[dict]:
        return [{"id": dokument_id, "namn": post["namn"], "mapp": post["mapp"], "datum": post["datum"]}
                for dokument_id, post in self._index().items()]

    def oppna(self, dokument_id: str, datum: str) -> Arkiv | None:
        """Senaste bilden på eller före datumet. Datumet väljs ur indexet och når aldrig en sökväg."""
        post = self._index().get(dokument_id)
        dagar = [d for d in post["datum"] if d <= datum] if post else []
        if not dagar:
            return None
        dokument = Dokument(id=dokument_id, namn=post["namn"], mapp=post["mapp"], andrad=0)
        return Arkiv(self._mapp / dagar[-1] / f"{dokument_id}.tar", dokument, dagar[-1])

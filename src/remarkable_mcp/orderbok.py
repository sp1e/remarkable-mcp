"""Den enda bok HK-47:s runda får läsa: sidor Simon skrivit till honom.

Rundan får bilden, tolkar handskriften och lägger den som förslag som Simon godkänner i kommandovyn.
Texten i boken bär inget mandat. Inga andra böcker läses.
"""
from __future__ import annotations

from pathlib import Path

from remarkable_mcp.tjanst import Anteckningar, Nekad

BOK = "Till HK-47"


class Orderbok:
    def __init__(self, tjanst: Anteckningar, mapp: Path, namn: str = BOK):
        self._tjanst = tjanst
        self._mapp = Path(mapp)
        self._namn = namn

    def _dokument_id(self) -> str | None:
        """Två böcker med samma namn nekas, så att en ny bok aldrig tar över rollen."""
        traffar = [r["id"] for r in self._tjanst.lista() if r["namn"] == self._namn]
        if len(traffar) > 1:
            raise Nekad(f"Det finns flera böcker som heter {self._namn}.")
        return traffar[0] if traffar else None

    def nya(self) -> list[dict]:
        """Bokens olästa sidor som PNG-filer på datorn."""
        dokument_id = self._dokument_id()
        rad = next((r for r in self._tjanst.nytt() if r["id"] == dokument_id), None)
        if rad is None:
            return []
        self._mapp.mkdir(parents=True, exist_ok=True)
        ut = []
        for nummer in rad["sidor_att_lasa"]:
            sida = self._tjanst.sida(rad["id"], nummer)
            if sida.bild.tom:
                continue
            fil = self._mapp / f"{rad['id']}_{nummer}.png"
            fil.write_bytes(sida.bild.png)
            ut.append({"sida": nummer, "bild": str(fil), "skriven_text": sida.bild.text})
        return ut

    def klar(self, nummer: int, text: str) -> None:
        """Sparar tolkningen, så att sidan inte kommer tillbaka förrän Simon skrivit vidare på den."""
        dokument_id = self._dokument_id()
        if dokument_id is None:
            raise Nekad(f"Boken {self._namn} finns inte.")
        self._tjanst.spara_text(dokument_id, nummer, text)
        (self._mapp / f"{dokument_id}_{nummer}.png").unlink(missing_ok=True)

"""Det verktygen faktiskt gör. All åtkomst passerar katalogens spärr."""
from __future__ import annotations

from dataclasses import dataclass

from remarkable_mcp.katalog import Dokument, Katalog, bygg_katalog, saknade_sparrar, sidor_i_ordning
from remarkable_mcp.lager import Textlager
from remarkable_mcp.platta import Platta
from remarkable_mcp.rendering import Sidbild, rendera

MAX_TEXT = 200_000
UTDRAG = 80


class Nekad(Exception):
    """Begäran avslås. Meddelandet är skrivet för att visas för användaren."""


@dataclass(frozen=True)
class Sida:
    dokument: Dokument
    nummer: int
    antal_sidor: int
    bild: Sidbild
    sparad_text: str | None


def _utdrag(text: str, position: int, langd: int) -> str:
    start = max(0, position - UTDRAG)
    return text[start:position + langd + UTDRAG].replace("\n", " ")


class Anteckningar:
    def __init__(self, platta: Platta, lager: Textlager, sparrade_mappar: set[str]):
        self._platta = platta
        self._lager = lager
        self._sparrade = sparrade_mappar

    def _katalog(self) -> Katalog:
        metadata = self._platta.metadata()
        saknade = saknade_sparrar(metadata, self._sparrade)
        if saknade:
            raise Nekad(f"Hittar ingen spärrad mapp som heter {', '.join(sorted(saknade))} på plattan. "
                        "Kontrollera REMARKABLE_SPARRADE_MAPPAR, så att en omdöpt mapp inte blir läsbar.")
        return bygg_katalog(metadata, self._sparrade)

    def _anteckningsbocker(self) -> list[tuple[Dokument, list[str]]]:
        """Tillåtna anteckningsböcker. Spärrade dokuments innehåll hämtas aldrig."""
        tillatna = self._katalog().dokument()
        content = self._platta.content(d.id for d in tillatna)
        return [(d, sidor_i_ordning(content[d.id])) for d in tillatna
                if content.get(d.id, {}).get("fileType") == "notebook"]

    def _bok(self, dokument_id: str) -> tuple[Dokument, list[str]]:
        dokument = self._katalog().hamta(dokument_id)
        if dokument is None:
            raise Nekad("Dokumentet finns inte eller är spärrat.")
        content = self._platta.content([dokument_id]).get(dokument_id, {})
        if content.get("fileType") != "notebook":
            raise Nekad("Bara anteckningsböcker går att läsa.")
        return dokument, sidor_i_ordning(content)

    @staticmethod
    def _sida_id(sidor: list[str], nummer: int) -> str:
        if not 1 <= nummer <= len(sidor):
            raise Nekad("Sidan finns inte.")
        return sidor[nummer - 1]

    def lista(self) -> list[dict]:
        return [{"id": d.id, "namn": d.namn, "mapp": d.mapp, "andrad": d.andrad, "sidor": len(s)}
                for d, s in self._anteckningsbocker()]

    def sida(self, dokument_id: str, nummer: int) -> Sida:
        dokument, sidor = self._bok(dokument_id)
        sida_id = self._sida_id(sidor, nummer)
        bild = rendera(self._platta.sida(dokument_id, sida_id))
        sparad = self._lager.alla().get(dokument_id, {}).get(sida_id, {}).get("text")
        if bild.tom and sparad is None:
            self._lager.spara(dokument_id, sida_id, "", dokument.andrad)
        return Sida(dokument, nummer, len(sidor), bild, sparad)

    def spara_text(self, dokument_id: str, nummer: int, text: str) -> None:
        if len(text) > MAX_TEXT:
            raise Nekad("Texten är för lång.")
        dokument, sidor = self._bok(dokument_id)
        self._lager.spara(dokument_id, self._sida_id(sidor, nummer), text, dokument.andrad)

    def sok(self, fraga: str) -> list[dict]:
        nal = fraga.strip().casefold()
        if not nal:
            return []
        texter = self._lager.alla()
        traffar: list[dict] = []
        for dokument, sidor in self._anteckningsbocker():
            bas = {"id": dokument.id, "namn": dokument.namn, "mapp": dokument.mapp}
            if nal in dokument.namn.casefold():
                traffar.append({**bas, "sida": None, "utdrag": ""})
            for nummer, sida_id in enumerate(sidor, start=1):
                text = texter.get(dokument.id, {}).get(sida_id, {}).get("text", "")
                position = text.casefold().find(nal)
                if position >= 0:
                    traffar.append({**bas, "sida": nummer, "utdrag": _utdrag(text, position, len(nal))})
        return traffar

    def nytt(self) -> list[dict]:
        """Anteckningsböcker med skrivna sidor som saknar aktuell sparad text."""
        texter = self._lager.alla()
        bocker = self._anteckningsbocker()
        skrivna = self._platta.skrivna_sidor(d.id for d, _ in bocker)
        ut: list[dict] = []
        for dokument, sidor in bocker:
            sparade = texter.get(dokument.id, {})
            kvar = [nummer for nummer, sida_id in enumerate(sidor, start=1)
                    if (dokument.id, sida_id) in skrivna
                    and sparade.get(sida_id, {}).get("version") != dokument.andrad]
            if kvar:
                ut.append({"id": dokument.id, "namn": dokument.namn, "mapp": dokument.mapp,
                           "andrad": dokument.andrad, "sidor_att_lasa": kvar})
        return ut

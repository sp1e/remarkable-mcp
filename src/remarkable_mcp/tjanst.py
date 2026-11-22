"""Det verktygen faktiskt gör. All åtkomst passerar katalogens spärr."""
from __future__ import annotations

import hashlib
import io
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

from remarkable_mcp.animering import animerad_svg, tider_for_strecken
from remarkable_mcp.film import som_gif, som_mp4
from remarkable_mcp.katalog import (Dokument, Katalog, _nyckel, bygg_katalog, dokument_i_sparrad_mapp, pdf_sida,
                                    saknade_sparrar, sidor_i_ordning)
from remarkable_mcp.lager import Textlager
from remarkable_mcp.pdfsidor import pdfsida
from remarkable_mcp.penna import las_kalibrering
from remarkable_mcp.platta import SKARM_BREDD, SKARM_HOJD, UPP_OCH_NED, Platta
from remarkable_mcp.rensvg import ren_svg
from remarkable_mcp.rendering import Bakgrund, OlasbarSida, Sidbild, Streck, las_streck, rendera
from remarkable_mcp.tidsmaskin import DATUM, MAX_ARKIV_KB, Arkiv, Tidsmaskin

MAX_TEXT = 200_000
UTDRAG = 80
FILTYPER = {"notebook", "pdf"}
OGILTIGA_FILTECKEN = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
MAX_FILNAMN = 80
PDF_DPI = 226
INGEN_BILD = "Ingen bild finns för det dokumentet och datumet."

logg = logging.getLogger(__name__)


SKARM_NEKAD = "Skärmen visas bara medan en tillåten bok är öppen."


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


VRIDNING = {UPP_OCH_NED: Image.Transpose.ROTATE_180, "Landscape": Image.Transpose.ROTATE_90,
            "InvertedLandscape": Image.Transpose.ROTATE_270}


def bgra_till_png(data: bytes, orientering: str = "Portrait") -> bytes:
    """Panelens bild vriden som du håller plattan. Liggande lägen är omätta."""
    bild = Image.frombuffer("RGBA", (SKARM_BREDD, SKARM_HOJD), data, "raw", "BGRA", 0, 1).convert("RGB")
    if orientering in VRIDNING:
        bild = bild.transpose(VRIDNING[orientering])
    ut = io.BytesIO()
    bild.save(ut, "PNG", compress_level=1)
    return ut.getvalue()


class Anteckningar:
    def __init__(self, platta: Platta, lager: Textlager, sparrade_mappar: set[str], data: Path):
        self._platta = platta
        self._lager = lager
        self._sparrade = sparrade_mappar
        self._data = Path(data)
        self._tid = Tidsmaskin(self._data / "tidsmaskin")

    @property
    def data(self) -> Path:
        return self._data

    @property
    def utkorg(self) -> Path:
        return self._data / "utkorg"

    def _metadata(self) -> dict[str, dict]:
        metadata = self._platta.metadata()
        saknade = saknade_sparrar(metadata, self._sparrade)
        if saknade:
            raise Nekad(f"Hittar ingen spärrad mapp som heter {', '.join(sorted(saknade))} på plattan. "
                        "Kontrollera REMARKABLE_SPARRADE_MAPPAR, så att en omdöpt mapp inte blir läsbar.")
        return metadata

    def _katalog(self) -> Katalog:
        return bygg_katalog(self._metadata(), self._sparrade)

    def tillatna_med_content(self) -> list[tuple[Dokument, dict]]:
        """Tillåtna anteckningsböcker och PDF:er. Spärrade dokuments innehåll hämtas aldrig."""
        tillatna = self._katalog().dokument()
        content = self._platta.content(d.id for d in tillatna)
        return [(d, content[d.id]) for d in tillatna if content.get(d.id, {}).get("fileType") in FILTYPER]

    def _anteckningsbocker(self) -> list[tuple[Dokument, list[str]]]:
        return [(d, sidor_i_ordning(c)) for d, c in self.tillatna_med_content()]

    def skrivna_sidfiler(self, antal: int) -> list[bytes]:
        """Råa .rm-filer för de senast sparade sidorna i tillåtna dokument."""
        skrivna = self._platta.skrivna_sidor(d.id for d, _ in self._anteckningsbocker())
        nyast = sorted(skrivna, key=lambda sida: int(skrivna[sida].rpartition("-")[2]), reverse=True)
        return [self._platta.sida(dokument_id, sida_id) for dokument_id, sida_id in nyast[:antal]]

    def _bok(self, dokument_id: str) -> tuple[Dokument, list[str], dict]:
        dokument = self._katalog().hamta(dokument_id)
        if dokument is None:
            raise Nekad("Dokumentet finns inte eller är spärrat.")
        content = self._platta.content([dokument_id]).get(dokument_id, {})
        if content.get("fileType") not in FILTYPER:
            raise Nekad("Bara anteckningsböcker och PDF:er går att läsa.")
        return dokument, sidor_i_ordning(content), content

    def _tillaten_oppen(self) -> str:
        oppen = self._platta.oppet_dokument()
        if oppen is None or self._katalog().hamta(oppen) is None:
            raise Nekad(SKARM_NEKAD)
        return oppen

    def skarm(self) -> bytes:
        """Boken kontrolleras före och efter läsningen. Biblioteket räknas som fel bok, eftersom det visar spärrade namn."""
        oppen = self._tillaten_oppen()
        bild = self._platta.skarm()
        if self._tillaten_oppen() != oppen:
            raise Nekad(SKARM_NEKAD)
        return bgra_till_png(bild, self._platta.orientering())

    def _stampel(self, dokument_id: str, sida_id: str) -> str | None:
        return self._platta.skrivna_sidor([dokument_id]).get((dokument_id, sida_id))

    def _pdf(self, dokument_id: str) -> bytes:
        """PDF-filen ändras aldrig på plattan, så den hämtas en gång."""
        fil = self._data / "pdf" / f"{dokument_id}.pdf"
        if fil.exists():
            return fil.read_bytes()
        data = self._platta.pdf(dokument_id)
        if not data:
            raise OlasbarSida("PDF-filen saknas på plattan.")
        fil.parent.mkdir(parents=True, exist_ok=True)
        fil.write_bytes(data)
        return data

    def _bakgrund(self, dokument_id: str, content: dict, sida_id: str) -> Bakgrund | None:
        index = pdf_sida(content, sida_id) if content.get("fileType") == "pdf" else None
        return None if index is None else pdfsida(self._pdf(dokument_id), index)

    @staticmethod
    def _sida_id(sidor: list[str], nummer: int) -> str:
        if not 1 <= nummer <= len(sidor):
            raise Nekad("Sidan finns inte.")
        return sidor[nummer - 1]

    def lista(self) -> list[dict]:
        return [{"id": d.id, "namn": d.namn, "mapp": d.mapp, "andrad": d.andrad, "sidor": len(s)}
                for d, s in self._anteckningsbocker()]

    def sida(self, dokument_id: str, nummer: int) -> Sida:
        dokument, sidor, content = self._bok(dokument_id)
        sida_id = self._sida_id(sidor, nummer)
        bild = rendera(self._platta.sida(dokument_id, sida_id), self._bakgrund(dokument_id, content, sida_id))
        sparad = self._lager.alla().get(dokument_id, {}).get(sida_id, {}).get("text")
        stampel = self._stampel(dokument_id, sida_id)
        if bild.tom and sparad is None and stampel:
            self._lager.spara(dokument_id, sida_id, "", stampel)
        return Sida(dokument, nummer, len(sidor), bild, sparad)

    def i_mappen(self, namn: str) -> list[Dokument]:
        """Tillåtna dokument i mappen och dess undermappar. Läser bara metadata, så den räcker för en tät bevakning."""
        mal = _nyckel(namn)
        return [d for d in self._katalog().dokument() if d.mapp and _nyckel(d.mapp.split("/")[0]) == mal]

    def sidor(self, dokument_id: str, tak: int = 30) -> list[tuple[Sida, str | None]]:
        """Dokumentets sidor i ordning, med sparad text bara när den gäller sidans nuvarande version."""
        dokument, sidor, content = self._bok(dokument_id)
        texter = self._lager.alla().get(dokument_id, {})
        stamplar = self._platta.skrivna_sidor([dokument_id])
        ut: list[tuple[Sida, str | None]] = []
        for nummer, sida_id in enumerate(sidor[:tak], start=1):
            bild = rendera(self._platta.sida(dokument_id, sida_id), self._bakgrund(dokument_id, content, sida_id))
            sparad = texter.get(sida_id, {})
            stampel = stamplar.get((dokument_id, sida_id))
            aktuell = sparad.get("text") if stampel and sparad.get("version") == stampel else None
            ut.append((Sida(dokument, nummer, len(sidor), bild, sparad.get("text")), aktuell))
        return ut

    def spara_texter(self, dokument_id: str, texter: dict[int, str]) -> None:
        """Som spara_text för flera sidor, med en enda hämtning av dokumentet."""
        _, sidor, _ = self._bok(dokument_id)
        stamplar = self._platta.skrivna_sidor([dokument_id])
        for nummer, text in texter.items():
            if len(text) > MAX_TEXT:
                raise Nekad("Texten är för lång.")
            sida_id = self._sida_id(sidor, nummer)
            self._lager.spara(dokument_id, sida_id, text, stamplar.get((dokument_id, sida_id), ""))

    def streck(self, dokument_id: str, nummer: int) -> list[Streck]:
        """Sidans synliga streck i skrivordning."""
        _, sidor, _ = self._bok(dokument_id)
        return las_streck(self._platta.sida(dokument_id, self._sida_id(sidor, nummer)))[1]

    def animera(self, dokument_id: str, nummer: int, sekunder: float) -> Path:
        """Skriver sidan som animerad SVG i datamappen och ger filens sökväg."""
        streck = self.streck(dokument_id, nummer)
        if not streck:
            raise Nekad("Sidan har inga streck att animera.")
        fil = self._data / "animationer" / f"{dokument_id}_{nummer}.svg"
        fil.parent.mkdir(parents=True, exist_ok=True)
        fil.write_text(animerad_svg(streck, sekunder, self._tider(dokument_id, streck)), encoding="utf-8")
        return fil

    def film(self, dokument_id: str, nummer: int, format_: str, sekunder: float) -> Path:
        """Skriver sidan som film i datamappen och ger filens sökväg."""
        if format_ not in ("mp4", "gif"):
            raise Nekad("Formatet ska vara mp4 eller gif.")
        streck = self.streck(dokument_id, nummer)
        if not streck:
            raise Nekad("Sidan har inga streck att filma.")
        fil = self._data / "filmer" / f"{dokument_id}_{nummer}.{format_}"
        fil.parent.mkdir(parents=True, exist_ok=True)
        (som_mp4 if format_ == "mp4" else som_gif)(streck, fil, sekunder)
        return fil

    def ren_svg(self, dokument_id: str, nummer: int) -> Path:
        """Skriver sidan som SVG med uträtade former i datamappen och ger filens sökväg."""
        streck = self.streck(dokument_id, nummer)
        if not streck:
            raise Nekad("Sidan har inga streck att exportera.")
        fil = self._data / "svg" / f"{dokument_id}_{nummer}.svg"
        fil.parent.mkdir(parents=True, exist_ok=True)
        fil.write_bytes(ren_svg(streck).encode("utf-8"))
        return fil

    def _tider(self, dokument_id: str, streck: list[Streck]) -> list[tuple[int, int]] | None:
        """Din egen takt om demonens pennlogg täcker sidan. Annars växer strecken jämnt."""
        kalibrering = las_kalibrering(self._data / "penna.json")
        logg = self._platta.pennlogg(dokument_id) if kalibrering else []
        return tider_for_strecken(streck, logg, kalibrering) if logg else None

    def spara_text(self, dokument_id: str, nummer: int, text: str) -> None:
        if len(text) > MAX_TEXT:
            raise Nekad("Texten är för lång.")
        _, sidor, _ = self._bok(dokument_id)
        sida_id = self._sida_id(sidor, nummer)
        self._lager.spara(dokument_id, sida_id, text, self._stampel(dokument_id, sida_id) or "")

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

    def ogonblicksbild(self, datum: str) -> dict:
        """Sparar tillåtna dokument som ändrats sedan förra bilden. Spärrade dokument nås aldrig."""
        poster = self.tillatna_med_content()
        skrivna = self._platta.skrivna_sidor(d.id for d, _ in poster)
        storlekar = self._platta.storlekar(d.id for d, _ in poster)
        sparade, for_stora = 0, []
        for dokument, content in poster:
            sidor = sorted(f"{s}={v}" for (d, s), v in skrivna.items() if d == dokument.id)
            stampel = hashlib.sha256(f"{dokument.andrad}|{sidor}".encode()).hexdigest()
            if self._tid.stampel(dokument.id) == stampel:
                continue
            if storlekar.get(dokument.id, 0) > MAX_ARKIV_KB:
                for_stora.append(dokument.namn)
                continue
            self._spara_pdf(dokument.id, content)
            self._tid.spara(dokument, datum, stampel, self._platta.arkiv(dokument.id))
            sparade += 1
        return {"sparade": sparade, "for_stora": for_stora}

    def _spara_pdf(self, dokument_id: str, content: dict) -> None:
        if content.get("fileType") == "pdf":
            try:
                self._pdf(dokument_id)
            except OlasbarSida as fel:
                logg.warning("Bilden av %s saknar PDF-filen: %s", dokument_id, fel)

    def _arkiv(self, dokument_id: str, datum: str) -> Arkiv:
        """Dagens spärr gäller gamla bilder. Ett raderat dokument går att läsa, ett spärrat aldrig."""
        if not DATUM.fullmatch(datum):
            raise Nekad("Datum skrivs ÅÅÅÅ-MM-DD.")
        arkiv = None
        if dokument_id not in dokument_i_sparrad_mapp(self._metadata(), self._sparrade):
            arkiv = self._tid.oppna(dokument_id, datum)
        if arkiv is None:
            raise Nekad(INGEN_BILD)
        return arkiv

    def _gammal_bild(self, arkiv: Arkiv, sida_id: str) -> Sidbild:
        return rendera(arkiv.sida(sida_id), self._bakgrund(arkiv.dokument.id, arkiv.content(), sida_id))

    def gammal_sida(self, dokument_id: str, nummer: int, datum: str) -> Sida:
        arkiv = self._arkiv(dokument_id, datum)
        sidor = arkiv.sidor()
        return Sida(arkiv.dokument, nummer, len(sidor), self._gammal_bild(arkiv, self._sida_id(sidor, nummer)), None)

    def historik(self) -> list[dict]:
        """Dokument med sparade bilder, också raderade. Det som nu ligger i en spärrad mapp visas inte."""
        sparrade = dokument_i_sparrad_mapp(self._metadata(), self._sparrade)
        return [rad for rad in self._tid.historik() if rad["id"] not in sparrade]

    def aterstall(self, dokument_id: str, datum: str) -> Path:
        """Lägger dokumentet som det såg ut den dagen som PDF i utkorgen. Inget skrivs till plattan."""
        arkiv = self._arkiv(dokument_id, datum)
        bilder = [Image.open(io.BytesIO(b.png)).convert("RGB")
                  for b in (self._gammal_bild(arkiv, s) for s in arkiv.sidor()) if not b.tom]
        if not bilder:
            raise Nekad("Dokumentet har inga skrivna sidor den dagen.")
        namn = OGILTIGA_FILTECKEN.sub("_", arkiv.dokument.namn)[:MAX_FILNAMN]
        fil = self.utkorg / f"{namn} {arkiv.datum}.pdf"
        fil.parent.mkdir(parents=True, exist_ok=True)
        bilder[0].save(fil, format="PDF", save_all=True, append_images=bilder[1:], resolution=PDF_DPI)
        return fil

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
                    and sparade.get(sida_id, {}).get("version") != skrivna[(dokument.id, sida_id)]]
            if kvar:
                ut.append({"id": dokument.id, "namn": dokument.namn, "mapp": dokument.mapp,
                           "andrad": dokument.andrad, "sidor_att_lasa": kvar})
        return ut

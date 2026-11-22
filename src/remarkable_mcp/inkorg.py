"""remarkable-inkorg: anteckningar du skickar från plattan till Claude på datorn.

  remarkable-inkorg            hämtar det som ligger i mappen nu och avslutar
  remarkable-inkorg --vakta    bevakar mappen så länge datorn är igång, över kabel eller Wi-Fi, och kör de
                               dagliga jobben (morgonbladet och avskriften) när plattan svarar

Lägg en anteckningsbok i mappen Till Claude på plattan. Sidorna hamnar som bilder i ~/.remarkable-mcp/inkorg,
din lokala Claude skriver av dem, och remarkable_inkorg i MCP-servern läser dem. Ändrar du boken skickas den
igen. Plattan ändras aldrig: boken ligger kvar i mappen, och inkorgen håller själv reda på vad den har tagit emot.
"""
from __future__ import annotations

import json
import logging
import os
import sys
import time
import urllib.request
from collections.abc import Callable, Mapping
from datetime import datetime
from pathlib import Path

from remarkable_mcp.katalog import Dokument
from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import OlasbarSida
from remarkable_mcp.tjanst import MAX_FILNAMN, OGILTIGA_FILTECKEN, Anteckningar, Nekad

MAPP = "Till Claude"
MAX_SIDOR = 30
MAX_BILDER = 10  # Det verktyget visar på en gång. Resten finns kvar som filer.
RUNDA_S = 15.0
VANTA_PLATTA_S = 30.0
EJ_AVSKRIVEN = "[Kunde inte skrivas av. Bilden ligger bredvid som {fil}.]"
HK47 = "http://127.0.0.1:4748"
DROID = "ReMark- AB13"

logg = logging.getLogger(__name__)

SkrivAv = Callable[[bytes], str]


def meddelande(post: dict) -> str:
    sidor = "1 sida" if post["sidor"] == 1 else f"{post['sidor']} sidor"
    return (f"Plattan skickade «{post['titel']}»: {sidor}, {post['avskrivna']} avskrivna. "
            "Läs med remarkable_inkorg.")


class Inkorg:
    def __init__(self, rot: Path):
        self.rot = Path(rot)
        self._tillstand = self.rot / "mottaget.json"

    def _mottaget(self) -> dict[str, int]:
        try:
            data = json.loads(self._tillstand.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as fel:
            logg.warning("Kunde inte läsa %s (%s). Allt i mappen skickas igen.", self._tillstand, fel)
            return {}
        return {k: v for k, v in data.items() if isinstance(v, int)} if isinstance(data, dict) else {}

    def _markera(self, dokument: Dokument) -> None:
        mottaget = self._mottaget() | {dokument.id: dokument.andrad}
        self.rot.mkdir(parents=True, exist_ok=True)
        tillfallig = self._tillstand.with_suffix(".tmp")
        tillfallig.write_text(json.dumps(mottaget, ensure_ascii=False, indent=1), encoding="utf-8")
        tillfallig.replace(self._tillstand)

    def att_skicka(self, tjanst: Anteckningar) -> list[Dokument]:
        mottaget = self._mottaget()
        return [d for d in tjanst.i_mappen(MAPP) if mottaget.get(d.id) != d.andrad]

    def ta_emot(self, tjanst: Anteckningar, dokument: Dokument, skriv_av: SkrivAv | None,
                nu: datetime) -> dict | None:
        """None för en bok utan skrivna sidor: den väntar i mappen tills du skrivit något."""
        skrivna = [(sida, aktuell) for sida, aktuell in tjanst.sidor(dokument.id, MAX_SIDOR) if not sida.bild.tom]
        if not skrivna:
            return None
        titel = OGILTIGA_FILTECKEN.sub("_", dokument.namn)[:MAX_FILNAMN]
        mapp = self.rot / f"{nu:%Y-%m-%d %H%M%S} {titel}"
        mapp.mkdir(parents=True, exist_ok=True)
        avsnitt, nya_texter, sidor, avskrivna = [], {}, 0, 0
        for sida, aktuell in skrivna:
            fil = f"sida-{sida.nummer:02d}.png"
            (mapp / fil).write_bytes(sida.bild.png)
            sidor += 1
            text = aktuell if aktuell is not None else self._skriv_av(skriv_av, sida.bild.png, dokument, sida.nummer)
            if text is not None and aktuell is None:
                nya_texter[sida.nummer] = text
            avskrivna += text is not None
            avsnitt.append(f"## Sida {sida.nummer}\n\n{text if text is not None else EJ_AVSKRIVEN.format(fil=fil)}")
        if nya_texter:
            tjanst.spara_texter(dokument.id, nya_texter)
        post = {"post": mapp.name, "titel": dokument.namn, "mottagen": f"{nu:%Y-%m-%d %H:%M}",
                "sidor": sidor, "avskrivna": avskrivna}
        rubrik = f"# {dokument.namn}\n\nSkickad från plattan {post['mottagen']}."
        (mapp / "anteckning.md").write_text("\n\n".join([rubrik, *avsnitt]) + "\n", encoding="utf-8")
        (mapp / "post.json").write_text(json.dumps(post | {"dokument_id": dokument.id}, ensure_ascii=False),
                                        encoding="utf-8")
        self._markera(dokument)
        return post

    @staticmethod
    def _skriv_av(skriv_av: SkrivAv | None, png: bytes, dokument: Dokument, nummer: int) -> str | None:
        if skriv_av is None:
            return None
        try:
            text = skriv_av(png).strip()
        except Exception as fel:  # Bilden räcker; ett avskriftsfel får aldrig tappa sidan.
            logg.warning("Sida %d i %s kunde inte skrivas av: %s", nummer, dokument.id, fel)
            return None
        return text or None

    def lista(self) -> list[dict]:
        if not self.rot.is_dir():
            return []
        poster = []
        for mapp in self.rot.iterdir():
            try:
                post = json.loads((mapp / "post.json").read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
            if isinstance(post, dict) and post.get("post") == mapp.name:
                poster.append({k: post.get(k) for k in ("post", "titel", "mottagen", "sidor", "avskrivna")})
        return sorted(poster, key=lambda p: p["post"], reverse=True)

    def las(self, post: str) -> tuple[str, list[bytes]]:
        """Bara en post som listan visar går att läsa, så att namnet aldrig kan peka ut ur inkorgen."""
        if post not in {p["post"] for p in self.lista()}:
            raise Nekad("Posten finns inte i inkorgen. remarkable_inkorg utan post listar dem.")
        mapp = self.rot / post
        bilder = [f.read_bytes() for f in sorted(mapp.glob("sida-*.png"))[:MAX_BILDER]]
        return (mapp / "anteckning.md").read_text(encoding="utf-8"), bilder


class Vakt:
    """Tar emot en bok först när den varit oförändrad i en runda, så att den inte skickas medan du skriver."""

    def __init__(self, inkorg: Inkorg, tjanst: Anteckningar, skriv_av: SkrivAv | None,
                 meddela: Callable[[str], None], efter_runda: Callable[[datetime], object] | None = None):
        self._inkorg, self._tjanst, self._skriv_av, self._meddela = inkorg, tjanst, skriv_av, meddela
        self._efter_runda = efter_runda  # De dagliga jobben, som bara körs när plattan svarade.
        self._forra: dict[str, int] = {}
        self._tomma: dict[str, int] = {}  # Tomma böcker läses igen först när de ändrats.

    def runda(self, nu: datetime) -> list[dict]:
        kandidater = [d for d in self._inkorg.att_skicka(self._tjanst) if self._tomma.get(d.id) != d.andrad]
        stilla = [d for d in kandidater if self._forra.get(d.id) == d.andrad]
        self._forra = {d.id: d.andrad for d in kandidater}
        mottagna = []
        for dokument in stilla:
            post = self._inkorg.ta_emot(self._tjanst, dokument, self._skriv_av, nu)
            self._forra.pop(dokument.id, None)
            if post is None:
                self._tomma[dokument.id] = dokument.andrad
                continue
            self._tomma.pop(dokument.id, None)
            mottagna.append(post)
            try:
                self._meddela(meddelande(post))
            except Exception as fel:  # Posten ligger redan i inkorgen; meddelandet är en extra.
                logg.warning("Meddelandet om %s gick inte fram: %s", post["post"], fel)
        if self._efter_runda is not None:
            self._efter_runda(nu)
        return mottagna


def meddela_hk47(bas: str, droid: str = DROID) -> Callable[[str], None]:
    def meddela(text: str) -> None:
        data = json.dumps({"droid": droid, "text": text}, ensure_ascii=False).encode("utf-8")
        begaran = urllib.request.Request(f"{bas.rstrip('/')}/api/droidrapport", data=data, method="POST",
                                         headers={"Content-Type": "application/json; charset=utf-8", "X-HK47": "1"})
        with urllib.request.urlopen(begaran, timeout=10):
            pass
    return meddela


def lokal_avskrivare(data: Path) -> SkrivAv:
    """Användarens egen Claude, som i Riddles diktering."""
    from remarkable_mcp.riddle import SYSTEM_DIKTERA, fraga_claude
    fraga = fraga_claude(data / "inkorg-claude", SYSTEM_DIKTERA)
    return lambda png: fraga(png, [])


def _meddelare(miljo: Mapping[str, str]) -> Callable[[str], None]:
    bas = miljo.get("REMARKABLE_INKORG_HK47", "").strip()
    if not bas:
        return lambda text: print(text, flush=True)
    hk47 = meddela_hk47(bas, miljo.get("REMARKABLE_INKORG_DROID", DROID))

    def bada(text: str) -> None:
        print(text, flush=True)
        hk47(text)
    return bada


def main() -> int:
    from remarkable_mcp.server import bygg_tjanst, datamapp
    for strom in (sys.stdout, sys.stderr):
        strom.reconfigure(encoding="utf-8")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    logging.getLogger("rmscene").setLevel(logging.ERROR)
    argument = sys.argv[1:]
    if argument not in ([], ["--vakta"]):
        print(__doc__, file=sys.stderr)
        return 1
    tjanst = bygg_tjanst(os.environ)
    inkorg = Inkorg(datamapp(os.environ) / "inkorg")
    if not argument:
        vakt = Vakt(inkorg, tjanst, lokal_avskrivare(tjanst.data), _meddelare(os.environ))
        try:
            vakt.runda(datetime.now())  # En körning väntar inte på en andra runda.
            vakt.runda(datetime.now())
        except (Nekad, PlattanSvararInte, OlasbarSida, OSError) as fel:
            print(str(fel), file=sys.stderr)
            return 1
        return 0
    from remarkable_mcp.dagligt import Dagligt, standardjobb
    from remarkable_mcp.transkribering import lokal_avskrivare as avskrift_claude
    dagligt = Dagligt(datamapp(os.environ) / "dagligt.json",
                      standardjobb(os.environ, tjanst, avskrift_claude(tjanst.data)))
    vakt = Vakt(inkorg, tjanst, lokal_avskrivare(tjanst.data), _meddelare(os.environ), efter_runda=dagligt.runda)
    while True:
        try:
            vakt.runda(datetime.now())
            time.sleep(RUNDA_S)
        except (PlattanSvararInte, OSError) as fel:
            logg.info("Plattan svarar inte (%s). Försöker igen om %.0f s.", type(fel).__name__, VANTA_PLATTA_S)
            time.sleep(VANTA_PLATTA_S)
        except (Nekad, OlasbarSida) as fel:
            logg.warning("Inkorgen hoppade över en runda: %s", fel)
            time.sleep(RUNDA_S)
        except Exception:  # Vakten startas bara vid inloggning, så ett okänt fel får inte stoppa den.
            logg.exception("Oväntat fel i inkorgens runda. Försöker igen om %.0f s.", VANTA_PLATTA_S)
            time.sleep(VANTA_PLATTA_S)


if __name__ == "__main__":
    raise SystemExit(main())

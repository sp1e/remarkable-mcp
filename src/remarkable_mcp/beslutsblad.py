"""HK-47:s förslag som ifyllbart blad på plattan, och kryssen tillbaka till kommandovyn.

Bladet är en PDF där en bildpunkt motsvarar en enhet i plattans .rm-filer, så kod kan läsa kryssen.
Bara exakt ett tydligt kryss utan annat bläck på raden blir ett beslut. Resten går till Simon.
"""
from __future__ import annotations

import io
import json
import logging
import os
import re
import tempfile
import urllib.error
import urllib.request
from collections import Counter
from collections.abc import Callable
from datetime import datetime, timedelta
from math import dist
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.rendering import BREDD, HOJD, Streck
from remarkable_mcp.tjanst import Anteckningar

DPI = 226
MARGINAL = 70
TOPP = 170
RADHOJD = 420
RADER_PER_SIDA = 4
ORDER_RADER = 3
MIN_BLACK = 25.0
SPILL = 30
VILA_S = 120
MAX_ALDER = timedelta(days=7)
VANTANDE = {"ny", "tolka"}
TYPSNITT = ("segoeui.ttf", "arial.ttf")
HK47 = "http://127.0.0.1:4747"
GILTIGT_ID = re.compile(r"[A-Za-z0-9_-]{1,64}")
Ruta = tuple[int, int, int, int]

logg = logging.getLogger(__name__)


class HkFel(Exception):
    """Kommandovyn sa nej till beslutet, till exempel att förslaget redan är besvarat."""


class HkKlient:
    def __init__(self, bas: str = HK47):
        self._bas = bas
        self._oppnare = urllib.request.build_opener(urllib.request.ProxyHandler({}))

    def lage(self) -> dict:
        with self._oppnare.open(f"{self._bas}/api/lage", timeout=15) as svar:
            return json.loads(svar.read().decode("utf-8"))

    def besluta(self, forslag_id: str, val: str) -> None:
        data = json.dumps({"forslag": forslag_id, "beslut": val}).encode("utf-8")
        begaran = urllib.request.Request(f"{self._bas}/api/beslut", data=data, method="POST", headers={
            "Content-Type": "application/json; charset=utf-8", "X-HK47": "1"})
        try:
            with self._oppnare.open(begaran, timeout=15) as svar:
                svar.read()
        except urllib.error.HTTPError as fel:
            try:
                orsak = json.loads(fel.read().decode("utf-8")).get("fel", fel.reason)
            except ValueError:
                orsak = fel.reason
            raise HkFel(str(orsak)) from fel


def bladets_namn(nu: datetime) -> str:
    return f"HK-47 beslut {nu:%Y-%m-%d %H%M}"


def _typsnitt(storlek: int) -> ImageFont.FreeTypeFont:
    for namn in TYPSNITT:
        try:
            return ImageFont.truetype(namn, storlek)
        except OSError:
            logg.debug("Typsnittet %s saknas", namn)
    raise OSError("Hittar inget typsnitt med å, ä och ö.")


def _radbryt(rita: ImageDraw.ImageDraw, text: str, typsnitt, bredd: int, max_rader: int) -> list[str]:
    rader: list[str] = []
    aktuell = ""
    for ord_ in text.split():
        prov = f"{aktuell} {ord_}".strip()
        if rita.textlength(prov, font=typsnitt) <= bredd:
            aktuell = prov
            continue
        rader.append(aktuell)
        aktuell = ord_
    rader.append(aktuell)
    if len(rader) > max_rader:
        rader = rader[:max_rader]
        rader[-1] = rader[-1].rstrip(".,; ") + " …"
    return rader


def _rutor(y: int) -> dict[str, Ruta]:
    return {"yta": (MARGINAL, y, BREDD - MARGINAL, y + RADHOJD - 20),
            "ja": (MARGINAL, y + 250, MARGINAL + 120, y + 370),
            "nej": (MARGINAL + 230, y + 250, MARGINAL + 350, y + 370),
            "fritext": (MARGINAL + 490, y + 250, BREDD - MARGINAL, y + 380)}


def _rita_rad(rita: ImageDraw.ImageDraw, forslag: dict, rutor: dict[str, Ruta]) -> None:
    x, y = rutor["yta"][:2]
    rubrik, liten = _typsnitt(36), _typsnitt(26)
    for nr, rad in enumerate(_radbryt(rita, str(forslag.get("rubrik", "")), rubrik, BREDD - 2 * MARGINAL, 2)):
        rita.text((x, y + nr * 46), rad, font=rubrik, fill=0)
    motivering = _radbryt(rita, str(forslag.get("motivering") or ""), liten, BREDD - 2 * MARGINAL, 1)
    rita.text((x, y + 102), motivering[0], font=liten, fill=90)
    order = _radbryt(rita, str(forslag.get("order") or ""), liten, BREDD - 2 * MARGINAL, ORDER_RADER)
    for nr, rad in enumerate(order):
        rita.text((x, y + 142 + nr * 34), rad, font=liten, fill=0)
    for namn, etikett in (("ja", "Ja"), ("nej", "Nej")):
        ruta = rutor[namn]
        rita.rectangle(ruta, outline=0, width=4)
        rita.text((ruta[2] + 16, ruta[1] + 36), etikett, font=rubrik, fill=0)
    rita.rectangle(rutor["fritext"], outline=120, width=2)
    rita.text((rutor["fritext"][0] + 12, rutor["fritext"][1] + 6), "Eget svar", font=liten, fill=150)


def far_sta_pa_blad(forslag: dict) -> bool:
    """Handskrivna förslag avgörs i kommandovyn. Id:t blir ett filnamn, så det måste vara ofarligt."""
    id_ = forslag.get("id")
    return not forslag.get("handskrift") and isinstance(id_, str) and GILTIGT_ID.fullmatch(id_) is not None


def bygg_blad(forslag: list[dict]) -> tuple[bytes, list[dict]]:
    """PDF:en och raderna med rutornas lägen, i bildpunkter på sidan."""
    sidor = [forslag[i:i + RADER_PER_SIDA] for i in range(0, len(forslag), RADER_PER_SIDA)]
    bilder: list[Image.Image] = []
    rader: list[dict] = []
    for sidnummer, poster in enumerate(sidor, start=1):
        bild = Image.new("L", (BREDD, HOJD), 255)
        rita = ImageDraw.Draw(bild)
        rita.text((MARGINAL, 70), "Kryssa Ja eller Nej. Skriv i Eget svar om du vill ändra.", font=_typsnitt(32), fill=0)
        for nr, post in enumerate(poster):
            rutor = _rutor(TOPP + nr * RADHOJD)
            _rita_rad(rita, post, rutor)
            rader.append({**rutor, "forslag": post, "sida": sidnummer, "status": "ny"})
        bilder.append(bild)
    ut = io.BytesIO()
    bilder[0].save(ut, format="PDF", save_all=True, append_images=bilder[1:], resolution=DPI)
    return ut.getvalue(), rader


def _black(streck: list[Streck], ruta: Ruta, spill: int = 0) -> float:
    """Streckad längd inom rutan, i bildpunkter."""
    x0, y0, x1, y1 = ruta

    def inne(p: tuple[float, float]) -> bool:
        return x0 - spill <= p[0] <= x1 + spill and y0 - spill <= p[1] <= y1 + spill

    langd = 0.0
    for s in streck:
        punkter = [(p.x + s.dx + BREDD / 2, p.y + s.dy) for p in s.punkter]
        langd += sum(dist(a, b) for a, b in zip(punkter, punkter[1:]) if inne(a) and inne(b))
    return langd


def tolka_rad(streck: list[Streck], rad: dict) -> str:
    """ja, nej, obesvarad eller tolka. Tveksamt bläck blir alltid tolka."""
    yta = _black(streck, rad["yta"])
    if yta < MIN_BLACK:
        return "obesvarad"
    kryss = [namn for namn in ("ja", "nej") if _black(streck, rad[namn]) >= MIN_BLACK]
    if len(kryss) != 1 or _black(streck, rad["fritext"]) >= MIN_BLACK:
        return "tolka"
    return kryss[0] if yta - _black(streck, rad[kryss[0]], SPILL) < MIN_BLACK else "tolka"


class Beslutsblad:
    """Varje blad har en sidofil på datorn. Bara blad med sidofil läses, så ett blad på plattan kan inte låtsas."""

    def __init__(self, tjanst: Anteckningar, mapp: Path, hk, lagg_pa_plattan: Callable[[Path], None],
                 klocka: Callable[[], datetime] = datetime.now):
        self._tjanst = tjanst
        self._mapp = Path(mapp)
        self._hk = hk
        self._lagg_pa_plattan = lagg_pa_plattan
        self._klocka = klocka

    def _spara(self, fil: Path, blad: dict) -> None:
        fd, tmp = tempfile.mkstemp(dir=self._mapp, suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as ut:
            json.dump(blad, ut, ensure_ascii=False, indent=1)
        os.replace(tmp, fil)

    def _aktiva_blad(self) -> list[tuple[Path, dict]]:
        ut = []
        for fil in sorted(self._mapp.glob("*.json")):
            blad = json.loads(fil.read_text(encoding="utf-8"))
            farskt = self._klocka() - datetime.fromisoformat(blad["skapad"]) < MAX_ALDER
            if farskt and any(r["status"] in VANTANDE for r in blad["rader"]):
                ut.append((fil, blad))
        return ut

    def aktiva(self) -> list[dict]:
        """Förslag som väntar på ett blad. De måste ligga kvar i rapporten för att kunna besvaras."""
        return [r["forslag"] for _, blad in self._aktiva_blad() for r in blad["rader"] if r["status"] in VANTANDE]

    def skapa(self) -> dict:
        lage = self._hk.lage()
        rapport = lage.get("rapport") or {}
        besvarade = lage.get("beslut") or {}
        pa_blad = {f.get("id") for f in self.aktiva()}
        forslag = [f for f in rapport.get("forslag") or []
                   if far_sta_pa_blad(f) and f["id"] not in besvarade and f["id"] not in pa_blad]
        if not forslag:
            return {"namn": None, "forslag": []}
        namn = bladets_namn(self._klocka())
        pdf, rader = bygg_blad(forslag)
        self._mapp.mkdir(parents=True, exist_ok=True)
        fil = self._mapp / f"{namn}.pdf"
        fil.write_bytes(pdf)
        self._lagg_pa_plattan(fil)
        self._spara(fil.with_suffix(".json"), {"namn": namn, "skapad": self._klocka().isoformat(), "rader": rader})
        return {"namn": namn, "forslag": [f["id"] for f in forslag]}

    def las(self) -> dict:
        ut: dict[str, list] = {"skickade": [], "att_tolka": [], "kunde_inte": []}
        aktiva = self._aktiva_blad() if self._mapp.is_dir() else []
        if not aktiva:
            return ut
        lista = self._tjanst.lista()
        antal = Counter(r["namn"] for r in lista)
        dokument = {r["namn"]: r for r in lista if antal[r["namn"]] == 1}
        grans_ms = (self._klocka().timestamp() - VILA_S) * 1000
        for fil, blad in aktiva:
            rad = dokument.get(blad["namn"]) if any(r["status"] == "ny" for r in blad["rader"]) else None
            if rad is not None and rad["andrad"] <= grans_ms:
                self._las_blad(fil, blad, rad["id"], ut)
        return ut

    def _las_blad(self, fil: Path, blad: dict, dokument_id: str, ut: dict[str, list]) -> None:
        streck_per_sida = {nr: self._tjanst.streck(dokument_id, nr) for nr in {r["sida"] for r in blad["rader"]}}
        for rad in blad["rader"]:
            if rad["status"] != "ny":
                continue
            svar = tolka_rad(streck_per_sida[rad["sida"]], rad)
            if svar != "obesvarad":
                self._hantera(rad, svar, dokument_id, ut)
                self._spara(fil, blad)

    def _ordern_galler(self, forslag: dict) -> bool:
        """Ett ja gäller ordern som stod på bladet, och rapporten kan ha bytts sedan dess."""
        aktuella = (self._hk.lage().get("rapport") or {}).get("forslag") or []
        nu = next((f for f in aktuella if f.get("id") == forslag["id"]), None)
        return nu is not None and all(nu.get(falt) == forslag.get(falt) for falt in ("order", "session"))

    def _hantera(self, rad: dict, svar: str, dokument_id: str, ut: dict[str, list]) -> None:
        forslag = rad["forslag"]
        bas = {"forslag": forslag["id"], "rubrik": forslag.get("rubrik")}
        if svar == "tolka":
            rad["status"] = "tolka"
            bild = self._mapp / f"{forslag['id']}.png"
            bild.write_bytes(self._tjanst.sida(dokument_id, rad["sida"]).bild.png)
            ut["att_tolka"].append({**bas, "sida": rad["sida"], "bild": str(bild)})
            return
        if svar == "ja" and not self._ordern_galler(forslag):
            rad["status"] = "kunde_inte"
            ut["kunde_inte"].append({**bas, "orsak": "Ordern har ändrats sedan bladet skrevs."})
            return
        val = "godkand" if svar == "ja" else "avslagen"
        try:
            self._hk.besluta(forslag["id"], val)
        except HkFel as fel:
            rad["status"] = "kunde_inte"
            ut["kunde_inte"].append({**bas, "orsak": str(fel)})
            return
        rad["status"] = "skickad"
        ut["skickade"].append({"forslag": forslag["id"], "beslut": val, "rubrik": forslag.get("rubrik")})


__all__ = ["Beslutsblad", "HkFel", "HkKlient", "PlattanSvararInte", "bladets_namn", "bygg_blad", "tolka_rad"]

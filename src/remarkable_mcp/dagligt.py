"""Dagliga jobb som inkorgens vakt kör första gången plattan svarar: morgonbladet och avskriften.

Ett schema på klockslag missar när datorn är avstängd eller plattan sover. Vakten ser plattan så fort den vaknar,
så jobben körs då i stället. Varje jobb markeras i en fil när det lyckats, så det körs en gång även om vakten
startas om. Ett jobb som misslyckas vilar en stund och försöker sedan igen.
"""
from __future__ import annotations

import json
import logging
import socket
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path

logg = logging.getLogger(__name__)

MORGON_FRAN = 5  # Morgonbladet gäller dagen, så det byggs tidigast klockan fem.
AVSKRIFT_VARJE = timedelta(hours=20)
VILA_EFTER_FEL = timedelta(minutes=10)


@dataclass(frozen=True)
class Jobb:
    namn: str
    dags: Callable[[datetime, datetime | None], bool]  # nu och senaste lyckade körning
    kor: Callable[[datetime], object]


def morgon_dags(nu: datetime, senast: datetime | None) -> bool:
    return nu.hour >= MORGON_FRAN and (senast is None or senast.date() < nu.date())


def avskrift_dags(nu: datetime, senast: datetime | None) -> bool:
    return senast is None or nu - senast >= AVSKRIFT_VARJE


class Dagligt:
    def __init__(self, fil: Path, jobb: list[Jobb]):
        self._fil = Path(fil)
        self._jobb = jobb
        self._vilar_till: dict[str, datetime] = {}

    def _senast(self) -> dict[str, datetime]:
        try:
            data = json.loads(self._fil.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return {}
        except (OSError, ValueError) as fel:
            logg.warning("Kunde inte läsa %s (%s). Jobben körs som om de aldrig körts.", self._fil, fel)
            return {}
        ut = {}
        for namn, varde in (data.items() if isinstance(data, dict) else []):
            try:
                ut[namn] = datetime.fromisoformat(varde)
            except (TypeError, ValueError):
                continue
        return ut

    def _markera(self, namn: str, nu: datetime) -> None:
        senast = {k: v.isoformat(timespec="seconds") for k, v in self._senast().items()}
        senast[namn] = nu.isoformat(timespec="seconds")
        self._fil.parent.mkdir(parents=True, exist_ok=True)
        tillfallig = self._fil.with_suffix(".tmp")
        tillfallig.write_text(json.dumps(senast, ensure_ascii=False, indent=1), encoding="utf-8")
        tillfallig.replace(self._fil)

    def runda(self, nu: datetime) -> list[str]:
        """Kör de jobb som är dags och svarar med namnen på dem som lyckades."""
        senast, klara = self._senast(), []
        for jobb in self._jobb:
            if nu < self._vilar_till.get(jobb.namn, datetime.min) or not jobb.dags(nu, senast.get(jobb.namn)):
                continue
            try:
                jobb.kor(nu)
            except Exception as fel:  # Ett dagligt jobb får aldrig stoppa inkorgen.
                logg.warning("%s misslyckades (%s: %s). Nytt försök om %d min.", jobb.namn, type(fel).__name__,
                             fel, VILA_EFTER_FEL.seconds // 60)
                self._vilar_till[jobb.namn] = nu + VILA_EFTER_FEL
                continue
            self._markera(jobb.namn, nu)
            klara.append(jobb.namn)
        return klara


def usb_webben_svarar(vard: str = "10.11.99.1", port: int = 80, tidsgrans: float = 1.0) -> bool:
    try:
        with socket.create_connection((vard, port), timeout=tidsgrans):
            return True
    except OSError:
        return False


def standardjobb(miljo: Mapping[str, str], tjanst, skriv_av: Callable[[bytes], str]) -> list[Jobb]:
    """Morgonbladet laddas upp via USB-webben och väntar därför på kabeln. Avskriften går över kabel eller Wi-Fi."""
    from remarkable_mcp.lager import Textlager
    from remarkable_mcp.markdownarkiv import exportera, markdownmapp
    from remarkable_mcp.server import datamapp
    from remarkable_mcp.transkribering import transkribera

    def morgonblad(nu: datetime) -> None:
        from remarkable_mcp import morgonblad as blad
        klient = blad.HkKlient(miljo.get("REMARKABLE_HK47", blad.HK47_PRIVAT))
        fil = blad.kor(miljo, datetime.now(blad._zon(blad.TIDSZON)), blad.hamta_https, klient.lage, blad.ladda_upp)
        print(f"Morgonbladet ligger på plattan: {fil.name}", flush=True)

    def avskrift(nu: datetime) -> None:
        data = datamapp(miljo)
        sparade = transkribera(tjanst, skriv_av, data / "transkribering")
        skrivna = exportera(Textlager(data / "texter.json").alla(), tjanst.tillatna_med_content(),
                            markdownmapp(miljo), nu)
        print(f"Avskriften sparade {sparade} sidor och skrev {len(skrivna)} Markdown-filer.", flush=True)

    def morgon_och_kabel(nu: datetime, senast: datetime | None) -> bool:
        return morgon_dags(nu, senast) and usb_webben_svarar()

    return [Jobb("morgonblad", morgon_och_kabel, morgonblad), Jobb("avskrift", avskrift_dags, avskrift)]

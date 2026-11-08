"""Tolkar plattans metadata och avgör vilka dokument Claude får se."""
from __future__ import annotations

import logging
import unicodedata
from dataclasses import dataclass

ROT = ""
PAPPERSKORG = "trash"
MAX_TITEL = 200

logg = logging.getLogger(__name__)


@dataclass(frozen=True)
class Dokument:
    id: str
    namn: str
    mapp: str
    andrad: int


class Katalog:
    def __init__(self, tillatna: dict[str, Dokument]):
        self._tillatna = tillatna

    def dokument(self) -> list[Dokument]:
        return sorted(self._tillatna.values(), key=lambda d: d.andrad, reverse=True)

    def hamta(self, dokument_id: str) -> Dokument | None:
        return self._tillatna.get(dokument_id)


def _nyckel(namn: str) -> str:
    """Jämförelseform där blanksteg, osynliga tecken, accenter och teckenbredd inte räknas."""
    isar = unicodedata.normalize("NFKD", namn)
    return "".join(t for t in isar if unicodedata.category(t) not in {"Cf", "Mn"}).strip().casefold()


def _mappvag(foralder: object, metadata: dict[str, dict], sparrade: set[str]) -> str | None:
    """Mappvägen, eller None när dokumentet inte får visas.

    Okänd förälder, cykler och trasiga poster ger None: de går inte att bevisa fria från en spärrad mapp.
    """
    delar: list[str] = []
    besokta: set[str] = set()
    aktuell = foralder
    while aktuell != ROT:
        if (not isinstance(aktuell, str) or aktuell == PAPPERSKORG
                or aktuell in besokta or aktuell not in metadata):
            return None
        besokta.add(aktuell)
        post = metadata[aktuell]
        namn = post.get("visibleName") if isinstance(post, dict) else None
        if not isinstance(namn, str) or post.get("deleted") or _nyckel(namn) in sparrade:
            return None
        delar.append(namn[:MAX_TITEL])
        aktuell = post.get("parent", ROT)
    return "/".join(reversed(delar))


def _andrad(post: dict) -> int:
    try:
        return int(post.get("lastModified") or 0)
    except (TypeError, ValueError):
        return 0


def bygg_katalog(metadata: dict[str, dict], sparrade_mappar: set[str]) -> Katalog:
    sparrade = {_nyckel(namn) for namn in sparrade_mappar}
    tillatna: dict[str, Dokument] = {}
    for dokument_id, post in metadata.items():
        if not isinstance(post, dict) or not isinstance(post.get("visibleName"), str):
            logg.warning("Hoppar över trasig metadata: %s", dokument_id)
            continue
        if post.get("type") != "DocumentType" or post.get("deleted"):
            continue
        mapp = _mappvag(post.get("parent", ROT), metadata, sparrade)
        if mapp is None:
            continue
        tillatna[dokument_id] = Dokument(id=dokument_id, namn=post["visibleName"][:MAX_TITEL],
                                         mapp=mapp, andrad=_andrad(post))
    return Katalog(tillatna)


def saknade_sparrar(metadata: dict[str, dict], sparrade_mappar: set[str]) -> set[str]:
    """Spärrnamn utan motsvarande mapp på plattan. En omdöpt mapp skulle annars bli läsbar."""
    mappar = {_nyckel(post["visibleName"]) for post in metadata.values()
              if isinstance(post, dict) and post.get("type") == "CollectionType"
              and not post.get("deleted") and isinstance(post.get("visibleName"), str)}
    return {namn for namn in sparrade_mappar if _nyckel(namn) not in mappar}


def dokument_i_sparrad_mapp(metadata: dict[str, dict], sparrade_mappar: set[str]) -> set[str]:
    """Dokument med en spärrad mapp i sin mappväg. Plattprovet jämför dem med det som faktiskt syns."""
    sparrade = {_nyckel(namn) for namn in sparrade_mappar}
    ut: set[str] = set()
    for dokument_id, post in metadata.items():
        if not isinstance(post, dict) or post.get("type") != "DocumentType":
            continue
        besokta: set[str] = set()
        aktuell = post.get("parent")
        while isinstance(aktuell, str) and isinstance(metadata.get(aktuell), dict) and aktuell not in besokta:
            besokta.add(aktuell)
            namn = metadata[aktuell].get("visibleName")
            if isinstance(namn, str) and _nyckel(namn) in sparrade:
                ut.add(dokument_id)
                break
            aktuell = metadata[aktuell].get("parent")
    return ut


def _varde(sida: dict, falt: str) -> object:
    post = sida.get(falt)
    return post.get("value") if isinstance(post, dict) else None


def pdf_sida(content: dict, sida_id: str) -> int | None:
    """Sidans plats i PDF-filen. None för anteckningssidor som lagts in på plattan."""
    c_pages = content.get("cPages")
    c_sidor = c_pages.get("pages") if isinstance(c_pages, dict) else None
    if isinstance(c_sidor, list):
        post = next((s for s in c_sidor if isinstance(s, dict) and s.get("id") == sida_id), None)
        index = _varde(post, "redir") if post else None
        return index if isinstance(index, int) and index >= 0 else None
    gamla = content.get("pages")
    return gamla.index(sida_id) if isinstance(gamla, list) and sida_id in gamla else None


def sidor_i_ordning(content: dict) -> list[str]:
    """Sid-id:n i läsordning. Plattan sorterar på idx, inte på listans ordning."""
    c_pages = content.get("cPages")
    c_sidor = c_pages.get("pages") if isinstance(c_pages, dict) else None
    if not isinstance(c_sidor, list):
        gamla = content.get("pages")
        return [s for s in gamla if isinstance(s, str)] if isinstance(gamla, list) else []
    kvar = [s for s in c_sidor if isinstance(s, dict) and isinstance(s.get("id"), str)
            and isinstance(_varde(s, "idx"), str) and not _varde(s, "deleted")]
    return [s["id"] for s in sorted(kvar, key=lambda s: _varde(s, "idx"))]

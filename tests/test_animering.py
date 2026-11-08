"""Animationen. Fångar skript i filen, streck i fel ordning och fel längd."""
import re
import xml.etree.ElementTree as ET

from rm_fabrik import Lager, linje, rm_fil
from remarkable_mcp.animering import MAX_SEKUNDER, animerad_svg
from remarkable_mcp.rendering import las_streck

NS = "{http://www.w3.org/2000/svg}"


def streck(*linjer):
    return las_streck(rm_fil(Lager(list(linjer))))[1]


def tider(svg):
    return [(float(v), float(f)) for v, f in re.findall(r"animation-duration:([\d.]+)s;animation-delay:([\d.]+)s", svg)]


def test_svg_ar_giltig_och_saknar_skript():
    rot = ET.fromstring(animerad_svg(streck(linje(0, 100, 100, 100))))
    assert rot.tag == f"{NS}svg" and not rot.findall(f".//{NS}script")


def test_ett_animerat_spar_per_streck():
    rot = ET.fromstring(animerad_svg(streck(linje(0, 1, 90, 1), linje(0, 2, 90, 2), linje(0, 3, 90, 3))))
    banor = rot.findall(f"{NS}path")
    assert len(banor) == 3 and all(b.get("pathLength") == "1" for b in banor)


def test_strecken_borjar_i_ordning():
    start = [f for _, f in tider(animerad_svg(streck(linje(0, 1, 90, 1), linje(0, 2, 90, 2))))]
    assert start[0] == 0 and start[1] > 0


def test_langre_streck_tar_langre_tid():
    (kort, _), (lang, _) = tider(animerad_svg(streck(linje(0, 1, 10, 1), linje(0, 2, 500, 2))))
    assert lang > kort * 5


def test_begard_langd_halls():
    v, f = tider(animerad_svg(streck(linje(0, 1, 90, 1), linje(0, 2, 90, 2)), 10))[-1]
    assert 8 < v + f <= 10


def test_orimlig_langd_begransas():
    v, f = tider(animerad_svg(streck(linje(0, 1, 90, 1)), 99999))[-1]
    assert v + f <= MAX_SEKUNDER


def test_prick_utan_rorelse_ger_bana():
    assert "h.01" in animerad_svg(streck(linje(5, 5, 5, 5)))


def test_tom_sida_ger_giltig_svg():
    ET.fromstring(animerad_svg([]))

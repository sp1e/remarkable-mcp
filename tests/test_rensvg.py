"""Rena SVG:er. Fångar krokiga streck som rätas ut, öppna bågar som blir cirklar och ogiltig XML."""
import xml.etree.ElementTree as ET
from math import cos, pi, sin
from random import Random

import pytest
from rmscene import scene_items as si

from rm_fabrik import linje
from remarkable_mcp.rendering import BREDD, HOJD, Streck
from remarkable_mcp.rensvg import Cirkel, Linje, Rektangel, kann_igen, ren_svg

NS = "{http://www.w3.org/2000/svg}"


def cirkel(cx, cy, r, brus=0.03, varv=1.0, steg=80, fro=1):
    slump = Random(fro)
    return [(cx + r * (1 + slump.uniform(-brus, brus)) * cos(2 * pi * varv * i / steg),
             cy + r * (1 + slump.uniform(-brus, brus)) * sin(2 * pi * varv * i / steg)) for i in range(steg + 1)]


def rektangel(x, y, b, h, brus=3.0, fro=1):
    slump = Random(fro)
    horn = [(x, y), (x + b, y), (x + b, y + h), (x, y + h), (x, y)]
    return [(ax + (bx - ax) * i / 25 + slump.uniform(-brus, brus),
             ay + (by - ay) * i / 25 + slump.uniform(-brus, brus))
            for (ax, ay), (bx, by) in zip(horn, horn[1:]) for i in range(26)]


def vag():
    return [(4 * i, 1400 + 40 * sin(i / 8)) for i in range(101)]


def som_streck(punkter, farg=si.PenColor.BLACK):
    rad = si.Line(color=farg, tool=si.Pen.FINELINER_1, points=[si.Point(x, y, 0, 0, 16, 100) for x, y in punkter],
                  thickness_scale=2.0, starting_length=0.0)
    return Streck(rad, tuple(rad.points), 0.0, 0.0)


def test_nastan_rak_linje_blir_linje():
    slump = Random(2)
    form = kann_igen([(10 + 4 * i, 20 + 2 * i + slump.uniform(-3, 3)) for i in range(101)])
    assert isinstance(form, Linje)
    assert form.x1 == pytest.approx(10, abs=4) and form.y1 == pytest.approx(20, abs=4)
    assert form.x2 == pytest.approx(410, abs=4) and form.y2 == pytest.approx(220, abs=4)


def test_krokig_linje_blir_inte_linje():
    assert kann_igen(vag()) is None


def test_handritad_cirkel_blir_cirkel_med_ratt_mitt_och_radie():
    form = kann_igen(cirkel(300, 500, 120))
    assert isinstance(form, Cirkel)
    assert form.cx == pytest.approx(300, abs=6) and form.cy == pytest.approx(500, abs=6)
    assert form.r == pytest.approx(120, rel=0.05)


def test_ojamnt_ritad_cirkel_far_anda_ratt_mitt():
    """Pennan går fortare på ena halvan, så punkterna ligger tätare på den andra."""
    vinklar = [pi * i / 10 for i in range(10)] + [pi + pi * i / 90 for i in range(91)]
    form = kann_igen([(300 + 100 * cos(v), 500 + 100 * sin(v)) for v in vinklar])
    assert isinstance(form, Cirkel) and form.cx == pytest.approx(300, abs=4) and form.cy == pytest.approx(500, abs=4)


@pytest.mark.parametrize("varv", [0.25, 0.5, 0.75])
def test_oppen_bage_blir_inte_cirkel(varv):
    assert kann_igen(cirkel(300, 500, 120, varv=varv)) is None


def test_ritad_rektangel_blir_rektangel():
    form = kann_igen(rektangel(100, 200, 300, 150))
    assert isinstance(form, Rektangel)
    assert (form.x, form.y) == pytest.approx((100, 200), abs=4)
    assert (form.bredd, form.hojd) == pytest.approx((300, 150), abs=8)


def test_kvadrat_blir_inte_cirkel_och_cirkel_inte_rektangel():
    assert isinstance(kann_igen(rektangel(0, 0, 200, 200)), Rektangel)
    assert isinstance(kann_igen(cirkel(0, 0, 100, brus=0.0)), Cirkel)


@pytest.mark.parametrize("punkter", [[], [(5, 5)], [(5, 5), (5, 5)], [(5, 5), (6, 5), (5, 6), (5, 5)]])
def test_prick_och_kladd_lamnas_orort(punkter):
    assert kann_igen(punkter) is None


def test_slingrig_sluten_bana_ar_ingen_form():
    stjarna = [(300 + (100 if i % 2 else 40) * cos(pi * i / 5), 300 + (100 if i % 2 else 40) * sin(pi * i / 5))
               for i in range(11)]
    assert kann_igen(stjarna) is None


def test_svg_ar_giltig_och_har_ratt_element():
    rak = linje(0, 100, 400, 100)
    streck = [Streck(rak, tuple(rak.points), 0.0, 0.0), som_streck(cirkel(0, 600, 100)),
              som_streck(rektangel(-300, 900, 250, 120)), som_streck(vag())]
    rot = ET.fromstring(ren_svg(streck))
    assert rot.tag == f"{NS}svg" and rot.get("viewBox") == f"0 0 {BREDD} {HOJD}"
    assert not rot.findall(f".//{NS}script")
    assert [len(rot.findall(f"{NS}{tagg}")) for tagg in ("line", "circle", "path")] == [1, 1, 1]
    assert len(rot.findall(f"{NS}rect")) == 2  # bakgrunden och den ritade
    ring = rot.find(f"{NS}circle")
    assert float(ring.get("cx")) == pytest.approx(BREDD / 2, abs=6)
    assert float(ring.get("r")) == pytest.approx(100, rel=0.05)
    assert all(e.get("fill") == "none" and e.get("stroke") == "#000000" for e in list(rot)[1:])


def test_formen_behaller_streckets_farg_och_forskjutning():
    rak = linje(0, 100, 400, 100, farg=si.PenColor.RED)
    spar = ET.fromstring(ren_svg([Streck(rak, tuple(rak.points), 10.0, 20.0)])).find(f"{NS}line")
    assert spar.get("stroke") == "#b33e39"
    assert (float(spar.get("x1")), float(spar.get("y1"))) == (BREDD / 2 + 10, 120.0)


def test_tom_sida_ger_giltig_svg():
    assert ET.fromstring(ren_svg([])).tag == f"{NS}svg"

from datetime import date, datetime, timezone

import pytest
from PIL import Image

from remarkable_mcp.viloskarm import (
    EGEN,
    SYSTEMBILD,
    Tavla,
    avmontera_kommando,
    las_plan,
    montera_kommando,
    rita,
    tavla_for_dag,
    tavla_ur_lage,
    uppladdning_kommando,
    valj_tavla,
)

NU = datetime(2026, 11, 7, 13, 16, tzinfo=timezone.utc)


def lage(**andra):
    grund = {
        "nasta_runda": "2026-11-07T14:08:23+01:00",
        "nodlage": {"lage": "av"},
        "forbrukning": {"vecka": {"procent_anvant": 26}},
        "sessioner": [{"kort": "S1-NG"}, {"kort": "PX-L8"}],
        "rapport": {"forslag": [{"id": "a", "rubrik": "Hemligt namn"}, {"id": "b", "rubrik": "x"},
                                {"id": "c", "rubrik": "y"}]},
        "beslut": {"a": {}},
        "utskick": {"b": {}},
    }
    return {**grund, **andra}


def test_bilden_har_plattans_storlek():
    bild = rita(Tavla("Tirana", ["10.00 House of Leaves"], "Uppdaterad 13.16"))
    assert bild.size == (1404, 1872)


def test_tavlan_syns_som_svart_text_pa_vitt():
    bild = rita(Tavla("Tirana", ["10.00 House of Leaves"], "")).convert("L")
    assert bild.getpixel((5, 5)) == 255 and bild.getextrema()[0] < 60


def test_for_lang_rad_bryts_och_hamnar_inom_bilden():
    bild = rita(Tavla("Plan", ["ord " * 80], "")).convert("L")
    hogerkant = bild.crop((1404 - 40, 0, 1404, 1872))
    assert hogerkant.getextrema()[0] == 255


def test_dagens_plan_valjs_ur_planfilen():
    plan = {"2026-11-27": {"rubrik": "Tirana", "rader": ["Pazari i Ri"]}}
    assert tavla_for_dag(plan, date(2026, 11, 27)).rader == ["Pazari i Ri"]
    assert tavla_for_dag(plan, date(2026, 11, 28)) is None


def test_trasig_plan_for_dagen_ger_ingen_tavla():
    assert tavla_for_dag({"2026-11-27": {"rader": "inte en lista"}}, date(2026, 11, 27)) is None


def test_hk47_tavlan_raknar_bara_och_visar_ingen_fritext():
    tavla = tavla_ur_lage(lage(), NU)
    text = " ".join([tavla.rubrik, *tavla.rader, tavla.fot])
    assert "Hemligt namn" not in text
    assert "1 förslag väntar" in text and "2 droider" in text and "14.08" in text and "26 %" in text


def test_nodlaget_syns_pa_tavlan():
    tavla = tavla_ur_lage(lage(nodlage={"lage": "på"}), NU)
    assert any("Nödläge" in rad for rad in tavla.rader)


def test_dagens_plan_gar_fore_hk47():
    plan = {"2026-11-07": {"rubrik": "Resa", "rader": ["Tåget 09.12"]}}
    assert valj_tavla(plan, lambda: lage(), NU).rubrik == "Resa"


def test_utan_plan_och_utan_hk47_blir_det_en_enkel_tavla():
    def nere():
        raise OSError("connection refused")
    tavla = valj_tavla({}, nere, NU)
    assert tavla.rader and "HK-47" not in tavla.rubrik


def test_planfilen_saknas_ger_tom_plan(tmp_path):
    assert las_plan(tmp_path / "saknas.json") == {}


def test_trasig_planfil_sags_med_filnamnet(tmp_path):
    fil = tmp_path / "viloskarm.json"
    fil.write_text("{inte json", encoding="utf-8")
    with pytest.raises(ValueError, match="viloskarm.json"):
        las_plan(fil)


def test_uppladdningen_skriver_over_samma_fil_sa_att_monteringen_haller():
    kommando = uppladdning_kommando()
    assert f"> {EGEN}" in kommando and "mv " not in kommando and EGEN.startswith("/home/")


def test_monteringen_lagger_egen_bild_over_systembilden_och_skriver_inte_roten():
    kommando = montera_kommando()
    assert f"mount --bind {EGEN} {SYSTEMBILD}" in kommando
    assert "/proc/mounts" in kommando and "remount" not in kommando and "fstab" not in kommando


def test_avmonteringen_tar_bort_bara_var_montering():
    assert avmontera_kommando().count(f"umount {SYSTEMBILD}") == 1


def test_bilden_sparas_som_png_med_samma_lage_som_systembilden(tmp_path):
    fil = tmp_path / "suspended.png"
    rita(Tavla("x", ["y"], "")).save(fil)
    assert Image.open(fil).mode == "RGBA"

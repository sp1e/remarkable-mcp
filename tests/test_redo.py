"""remarkable-redo: steg 1–3 i plattprovet. Varje steg ska säga OK eller vad som saknas och vilket kommando som rättar det."""
import hashlib
import re
from pathlib import Path

import pytest

from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.redo import (
    DEMON_VERSION,
    KNAPP,
    kontrollera,
    kontrollera_demon,
    kontrollera_riddle,
    kontrollera_xovi,
    las_fakta,
    rapport,
    ssh_rad,
)

QMD = Path(__file__).resolve().parents[1] / "xovi" / "fragaClaude.qmd"
KLAR = f"""preload=/home/root/xovi/xovi.so
start=ja
knapp={hashlib.md5(QMD.read_bytes()).hexdigest()}
demon=ab13 2
process=/home/root/ab13/ab13 lyssna --vaken
"""


def ssh(kommando: str) -> str:
    return f"ssh root@10.11.99.1 {kommando}"


def test_faktan_blir_listor_per_nyckel():
    fakta = las_fakta("process=a\nprocess=b\nstart=ja\nskräp utan likhetstecken\n")
    assert fakta == {"process": ["a", "b"], "start": ["ja"]}


def test_klar_platta_ger_ok_i_alla_tre_steg():
    steg = kontrollera(las_fakta(KLAR), ssh)
    assert [s.ok for s in steg] == [True, True, True]
    assert [s.nummer for s in steg] == [1, 2, 3]


def test_xovi_saknas_helt():
    steg = kontrollera_xovi(las_fakta("demon=ab13 2\n"), ssh)
    assert not steg.ok
    assert "inte installerat" in steg.besked
    assert "README" in steg.rattelse


def test_xovi_installerat_men_inte_startat_efter_omstart():
    steg = kontrollera_xovi(las_fakta("preload=\nstart=ja\nknapp=ja\n"), ssh)
    assert not steg.ok
    assert steg.rattelse.startswith("ssh root@10.11.99.1 /home/root/xovi/start")


def test_annan_preload_ar_inte_xovi():
    steg = kontrollera_xovi(las_fakta("preload=/usr/lib/annat.so\nstart=ja\nknapp=ja\n"), ssh)
    assert not steg.ok


def test_knappens_fil_saknas():
    steg = kontrollera_xovi(las_fakta("preload=/home/root/xovi/xovi.so\nstart=ja\n"), ssh)
    assert not steg.ok
    assert KNAPP in steg.besked
    assert "fragaClaude.qmd" in steg.rattelse


def test_gammal_knappfil_flaggas_med_kopieringskommandot():
    """Mätt 8/11: plattans fragaClaude.qmd var en annan version än repots, och redo gav ändå OK."""
    steg = kontrollera_xovi(las_fakta("preload=/home/root/xovi/xovi.so\nstart=ja\nknapp=860be2df\n"), ssh)
    assert not steg.ok
    assert "annan version" in steg.besked
    assert "scp" in steg.rattelse and "/home/root/xovi/start" in steg.rattelse


def test_kraschvaktens_sparr_visas_med_kommandot_som_slapper_den():
    rad = "preload=\nstart=ja\nsparr=2026-11-08 14:50:00 appen körde inte stabilt med Xovi efter 30 s\n"
    steg = kontrollera_xovi(las_fakta(rad), ssh)
    assert not steg.ok
    assert "appen körde inte stabilt" in steg.besked
    assert steg.rattelse.startswith("remarkable-xovi-autostart slapp")


def test_rutan_i_menyn_heter_pdf():
    """Simon 8/11: rutan ger alltid PDF, och det ska stå på den. Bläck får du med pennan."""
    assert 'text: "PDF"' in QMD.read_text(encoding="utf-8")


def test_klar_rapport_sager_hur_man_far_black_och_pdf():
    text, _ = rapport(kontrollera(las_fakta(KLAR), ssh))
    sista = text.splitlines()[-1]
    assert "PDF" in sista and "bläck" in sista


def test_demonen_saknas():
    steg = kontrollera_demon(las_fakta(""))
    assert not steg.ok
    assert steg.rattelse == "remarkable-demon installera"


def test_gammal_demon_utan_versionskommando_flaggas():
    steg = kontrollera_demon(las_fakta("demon=gammal\n"))
    assert not steg.ok
    assert "namnsökningen" in steg.besked
    assert steg.rattelse == "remarkable-demon installera"


def test_lagre_version_flaggas():
    steg = kontrollera_demon(las_fakta(f"demon=ab13 {DEMON_VERSION - 1}\n"))
    assert not steg.ok


def test_ny_demon_medan_gammal_lyssnar_kraver_omstart_av_riddle():
    steg = kontrollera_demon(las_fakta("demon=gammal\nprocess=/home/root/ab13/ab13 lyssna --vaken \n"))
    assert "remarkable-riddle --demon" in steg.besked


def test_riddle_utan_demon_flaggas():
    steg = kontrollera_riddle(las_fakta("demon=ab13 2\n"))
    assert not steg.ok
    assert steg.rattelse.startswith("remarkable-riddle --demon")


def test_pennloggen_ar_inte_riddle():
    steg = kontrollera_riddle(las_fakta("process=/home/root/ab13/ab13 pennlogg --tak-s 43200 \n"))
    assert not steg.ok


def test_rapporten_skriver_ok_och_rattelse():
    steg = kontrollera(las_fakta(KLAR.split("demon=")[0]), ssh)
    text, kod = rapport(steg)
    assert kod == 1
    assert "Steg 1, Xovi: OK" in text
    assert "Steg 2, demonen: SAKNAS" in text
    assert "Rätta med: remarkable-demon installera" in text
    assert "Steg 3, Riddle: SAKNAS" in text


def test_rapporten_ger_noll_nar_allt_ar_ok():
    _, kod = rapport(kontrollera(las_fakta(KLAR), ssh))
    assert kod == 0


def test_ssh_raden_tar_med_port_och_nyckel_for_emulatorn():
    assert ssh_rad("127.0.0.1", 2222, "C:\\nyckel", "/home/root/xovi/start") == \
        'ssh -i "C:\\nyckel" -p 2222 root@127.0.0.1 /home/root/xovi/start'
    assert ssh_rad("10.11.99.1", 22, "C:\\nyckel", "x") == 'ssh -i "C:\\nyckel" root@10.11.99.1 x'


def test_kravet_foljer_demonens_version_i_go_kallan():
    kalla = (Path(__file__).resolve().parents[1] / "demon" / "ab13.go").read_text(encoding="utf-8")
    traff = re.search(r"^const version = (\d+)$", kalla, re.MULTILINE)
    assert traff is not None
    assert int(traff[1]) == DEMON_VERSION


def test_plattan_svarar_inte_ger_kod_2(monkeypatch):
    from remarkable_mcp import redo

    def tyst(_kommando):
        raise PlattanSvararInte("Kunde inte nå plattan.")
    text, kod = redo.kor(tyst, ssh)
    assert kod == 2
    assert "Kunde inte nå plattan" in text


def test_emulatorns_qemu_rad_raknas_som_lyssnande():
    rad = "process=/usr/bin/qemu-aarch64 /home/root/ab13/ab13 /home/root/ab13/ab13 lyssna --vaken \n"
    assert kontrollera_riddle(las_fakta(rad)).ok

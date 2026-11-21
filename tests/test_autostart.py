"""remarkable-xovi-autostart: plattan startar Xovi själv efter en omstart, med tre spärrar.

Spärrarna: Xovi startar bara på den provade versionen, aldrig när spärrfilen finns, och kraschvakten återställer
originalet och sätter spärren om appen inte kör stabilt med Xovi. Ett avbrutet försök sätter också spärren.
Skriptet körs här i bash med låtsade systemkommandon; på plattan kör /bin/sh samma skript.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from remarkable_mcp.autostart import (
    ENHET,
    INSTALLERA_ENHET,
    INSTALLERA_SKRIPT,
    PROVAD,
    SKRIPT,
    SLAPP,
    TA_BORT,
    lf,
)

BASH = Path(os.environ.get("LOCALAPPDATA", "")) / "Programs" / "Git-snabb" / "bin" / "bash.exe"
if not BASH.exists():
    BASH = Path(shutil.which("bash") or "saknas")
behover_bash = pytest.mark.skipif(not BASH.exists(), reason="bash saknas")


def _posix(sokvag: Path) -> str:
    text = str(sokvag).replace("\\", "/")
    return f"/{text[0].lower()}{text[2:]}" if len(text) > 1 and text[1] == ":" else text


STUBBAR = {
    "pidof": 'echo "$PIDOF"',
    "systemctl": 'echo "systemctl $*" >> "$LOGG"\n'
                 'case "$1" in is-active) exit "${AKTIV:-0}";; show) echo "${OMSTARTER:-0}";; esac',
    "umount": 'echo "umount $*" >> "$LOGG"',
    "sleep": 'echo "sleep $*" >> "$LOGG"',
    "sync": ":",
}


def _kor(tmp_path: Path, version: str = PROVAD, preload: str = "/home/root/xovi/xovi.so", aktiv: int = 0,
         omstarter: int = 0, pid: str = "123", sparr: bool = False, forsok: bool = False) -> tuple[str, str, Path]:
    xovi, binar, proc = tmp_path / "xovi", tmp_path / "bin", tmp_path / "proc" / "123"
    for mapp in (xovi, binar, proc):
        mapp.mkdir(parents=True, exist_ok=True)
    logg = tmp_path / "logg.txt"
    logg.write_text("", encoding="utf-8")
    (xovi / "start").write_bytes(b'#!/bin/sh\necho "start" >> "$LOGG"\n')
    for namn, kropp in STUBBAR.items():
        (binar / namn).write_bytes(f"#!/bin/sh\n{kropp}\n".encode())
    (tmp_path / "os-release").write_bytes(f'NAME="reMarkable"\nIMG_VERSION="{version}"\n'.encode())
    (proc / "environ").write_bytes(f"HOME=/home/root\0LD_PRELOAD={preload}\0".encode())
    if sparr:
        (xovi / "ingen-autostart").write_text("satt för hand\n", encoding="utf-8")
    if forsok:
        (xovi / "autostart-forsok").write_text("förra\n", encoding="utf-8")
    skript = tmp_path / "ab13-autostart.sh"
    skript.write_bytes(lf(SKRIPT.read_bytes()))
    miljo = {**os.environ, "AB13_XOVI": _posix(xovi), "AB13_OS_RELEASE": _posix(tmp_path / "os-release"),
             "AB13_PROC": _posix(tmp_path / "proc"), "LOGG": _posix(logg), "PIDOF": pid, "AKTIV": str(aktiv),
             "OMSTARTER": str(omstarter)}
    kommando = f'export PATH="{_posix(binar)}:$PATH"; chmod +x "{_posix(xovi / "start")}" {_posix(binar)}/*; ' \
               f'sh "{_posix(skript)}"'
    ut = subprocess.run([str(BASH), "-c", kommando], env=miljo, capture_output=True, timeout=60, check=False)
    return ut.stdout.decode("utf-8", "replace"), logg.read_text(encoding="utf-8"), xovi


@behover_bash
def test_provad_version_och_stabil_app_ger_xovi_utan_spar(tmp_path):
    utskrift, logg, xovi = _kor(tmp_path)
    assert "start" in logg.splitlines()
    assert "Xovi körs" in utskrift
    assert not (xovi / "ingen-autostart").exists()
    assert not (xovi / "autostart-forsok").exists()
    assert "restart xochitl" not in logg


@behover_bash
def test_annan_version_startar_inte_xovi(tmp_path):
    """Efter en OS-uppdatering kan Xovis tillägg vara fel för appen. Då ska originalet få starta orört."""
    utskrift, logg, _ = _kor(tmp_path, version="3.30.0.0")
    assert "start" not in logg.splitlines()
    assert PROVAD in utskrift


@behover_bash
def test_sparrfilen_stoppar_starten(tmp_path):
    _, logg, _ = _kor(tmp_path, sparr=True)
    assert "start" not in logg.splitlines()


@behover_bash
def test_avbrutet_forsok_satter_sparren_och_startar_inte(tmp_path):
    """Plattan startade om mitt i förra försöket. Det kan vara en krasch, så nästa uppstart får originalet."""
    _, logg, xovi = _kor(tmp_path, forsok=True)
    assert "start" not in logg.splitlines()
    assert (xovi / "ingen-autostart").exists()
    assert not (xovi / "autostart-forsok").exists()


@pytest.mark.parametrize("fall", [{"preload": ""}, {"aktiv": 3}, {"omstarter": 2}, {"pid": ""}])
@behover_bash
def test_kraschvakten_aterstaller_originalet_och_satter_sparren(tmp_path, fall):
    utskrift, logg, xovi = _kor(tmp_path, **fall)
    rader = logg.splitlines()
    assert any(r.startswith("umount") and "xochitl.service.d" in r for r in rader)
    assert rader.index("systemctl daemon-reload") < rader.index("systemctl restart xochitl")
    assert "systemctl reset-failed xochitl" in rader
    assert (xovi / "ingen-autostart").exists()
    assert not (xovi / "autostart-forsok").exists()
    assert "originalet" in utskrift


@behover_bash
def test_kraschvakten_vantar_innan_den_bedomer(tmp_path):
    _, logg, _ = _kor(tmp_path)
    rader = logg.splitlines()
    assert rader.index("start") < rader.index("sleep 30")


def test_enheten_hoppar_over_vid_sparr_och_vantar_pa_home_och_appen():
    text = ENHET.read_text(encoding="utf-8")
    assert "ConditionPathExists=!/home/root/xovi/ingen-autostart" in text
    assert "RequiresMountsFor=/home/root/xovi" in text  # home.mount skapas av fstab-generatorn vid uppstart.
    assert "After=xochitl.service" in text
    assert "WantedBy=multi-user.target" in text
    assert "ExecStart=/bin/sh /home/root/xovi/ab13-autostart.sh" in text


def test_filerna_till_plattan_far_unix_radslut():
    assert lf(b"a\r\nb\r\n") == b"a\nb\n"
    assert b"\r" not in lf(SKRIPT.read_bytes()) and b"\r" not in lf(ENHET.read_bytes())


def test_installationen_lamnar_rotfilsystemet_skrivskyddat_aven_vid_fel():
    assert INSTALLERA_ENHET.startswith("set -e; mount -o remount,rw /;")
    trap = INSTALLERA_ENHET.split("trap '")[1].split("' EXIT")[0]
    assert trap.index("umount") < trap.index("mount -o remount,ro /")
    assert INSTALLERA_ENHET.index("trap") < INSTALLERA_ENHET.index("cat >")


def test_installationen_skriver_i_rotfilsystemets_etc_och_inte_i_overlagret():
    """/etc är ett överlager i RAM och töms vid omstart. Rotfilsystemets /etc nås genom en bindning av /."""
    assert "mount --bind / /tmp/ab13rot" in INSTALLERA_ENHET
    assert "cat > /tmp/ab13rot/etc/systemd/system/ab13-xovi.service" in INSTALLERA_ENHET
    assert "/tmp/ab13rot/etc/systemd/system/multi-user.target.wants/ab13-xovi.service" in INSTALLERA_ENHET


def test_skriptet_syntaxkontrolleras_pa_plattan_innan_det_ersatter_det_gamla():
    assert INSTALLERA_SKRIPT.index("sh -n") < INSTALLERA_SKRIPT.index("mv ")


def test_ta_bort_tar_enheten_ur_rotfilsystemet_och_lamnar_det_skrivskyddat():
    assert "rm -f /tmp/ab13rot/etc/systemd/system/ab13-xovi.service" in TA_BORT
    assert "mount -o remount,ro /" in TA_BORT


def test_slapp_tar_bort_sparren_och_forsoket():
    assert SLAPP == "rm -f /home/root/xovi/ingen-autostart /home/root/xovi/autostart-forsok"


@behover_bash
def test_version_som_godkants_pa_plattan_startar_xovi(tmp_path):
    """OS-vakten: efter ett nytt OS räcker det att godkänna versionen. Skriptet behöver inte bytas."""
    (tmp_path / "xovi").mkdir()
    (tmp_path / "xovi" / "provade").write_bytes(b"3.30.0.108\n")
    _, logg, _ = _kor(tmp_path, version="3.30.0.108")
    assert "start" in logg.splitlines()


@behover_bash
def test_version_utanfor_listan_startar_inte(tmp_path):
    (tmp_path / "xovi").mkdir()
    (tmp_path / "xovi" / "provade").write_bytes(b"3.30.0.108\n")
    _, logg, _ = _kor(tmp_path, version="3.31.0.1")
    assert "start" not in logg.splitlines()


@behover_bash
def test_del_av_en_version_racker_inte(tmp_path):
    (tmp_path / "xovi").mkdir()
    (tmp_path / "xovi" / "provade").write_bytes(b"3.30.0.108\n")
    _, logg, _ = _kor(tmp_path, version="3.30.0.1")
    assert "start" not in logg.splitlines()


def test_godkannandet_kraver_att_xovi_kor_stabilt_just_nu():
    from remarkable_mcp.autostart import GODKANN, PROVADE
    assert "xovi\\.so" in GODKANN and "NRestarts" in GODKANN and "is-active" in GODKANN
    assert GODKANN.index("exit 1") < GODKANN.index(f">> {PROVADE}")


def test_klartexten_efter_installationen_namner_godkanda_versioner(monkeypatch, capsys):
    """Fångar att utskriften sa "bara på 3.29.1.0" fast 3.30 var godkänt i filen provade."""
    import remarkable_mcp.autostart as a
    monkeypatch.setattr(a, "vard", lambda m: "10.11.99.1")
    monkeypatch.setattr(a, "ssh_nyckel", lambda m: "nyckel")
    monkeypatch.setattr(a, "installera", lambda adress, nyckel: "")
    monkeypatch.setattr(a, "_kor", lambda adress, nyckel, kommando, indata=b"": "3.29.1.0\n3.30.0.108\n")
    monkeypatch.setattr("sys.argv", ["remarkable-xovi-autostart", "installera"])
    assert a.main() == 0
    ut = capsys.readouterr().out
    assert "3.30.0.108" in ut and "3.29.1.0" in ut

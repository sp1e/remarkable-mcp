"""AppLoad-appen för HK-47-panelen: den ska bara läsa, och bara från läsproxyn."""
import json
import re
from pathlib import Path

from remarkable_mcp.panel import PORT, VAG

APP = Path(__file__).resolve().parents[1] / "appload" / "hk47-panel"


def test_manifestet_pekar_pa_filen_i_qrc():
    manifest = json.loads((APP / "manifest.json").read_text(encoding="utf-8"))
    assert {"id", "name", "entry", "loadsBackend"} <= set(manifest)
    assert manifest["loadsBackend"] is False
    qrc = (APP / "application.qrc").read_text(encoding="utf-8")
    assert f"<file>{manifest['entry'].lstrip('/')}</file>" in qrc


def test_panelen_bara_laser_fran_proxyn():
    qml = (APP / "ui" / "panel.qml").read_text(encoding="utf-8")
    assert re.findall(r'\.open\("(\w+)"', qml) == ["GET"]
    assert f'"http://127.0.0.1:{PORT}{VAG}"' in qml
    assert "4747" not in qml and "4748" not in qml


def test_rotfilen_har_det_appload_kraver():
    qml = (APP / "ui" / "panel.qml").read_text(encoding="utf-8")
    assert "signal close" in qml and "function unloading()" in qml

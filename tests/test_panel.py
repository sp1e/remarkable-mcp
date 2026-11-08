import http.client
import json
import threading
from datetime import datetime, timezone
from http.server import HTTPServer

import pytest

from remarkable_mcp.panel import PORT, bygg_hanterare, sammanfatta, tunnel_argv

NU = datetime(2026, 11, 7, 13, 30, tzinfo=timezone.utc)
A, B = "local_aaaa", "local_bbbb"


def lage(**andra):
    grund = {
        "nasta_runda": "2026-11-07T14:08:23+01:00",
        "nodlage": {"lage": "av"},
        "forbrukning": {"vecka": {"procent_anvant": 26}},
        "sessioner": [{"id": A, "kort": "S1-NG"}, {"id": B, "kort": "PX-L8"}],
        "droidrapporter": {A: {"tid": "2026-11-07T12:51:00+01:00", "text": "Hemlig rapporttext"}},
        "rapport": {"forslag": [{"id": "f1", "rubrik": "Merga PR 3"}, {"id": "f2", "rubrik": "Besvarat"}],
                    "sessioner": {}},
        "beslut": {"f2": {}},
        "utskick": {},
        "chatt": [{"text": "privat chatt"}],
    }
    return {**grund, **andra}


def test_panelen_visar_droider_och_senaste_rapport():
    panel = sammanfatta(lage(), NU)
    assert panel["droider"] == [{"namn": "S1-NG", "senast": "12.51"}, {"namn": "PX-L8", "senast": None}]


def test_panelen_visar_bara_vantande_forslag():
    assert sammanfatta(lage(), NU)["vantar"] == ["Merga PR 3"]


def test_panelen_tar_inte_med_rapporttext_eller_chatt():
    text = json.dumps(sammanfatta(lage(), NU), ensure_ascii=False)
    assert "Hemlig rapporttext" not in text and "privat chatt" not in text


def test_lang_rubrik_kortas():
    lang = lage(rapport={"forslag": [{"id": "x", "rubrik": "ord " * 60}]})
    assert len(sammanfatta(lang, NU)["vantar"][0]) <= 120


@pytest.fixture
def server():
    tillstand = {"lage": lage}
    srv = HTTPServer(("127.0.0.1", 0), bygg_hanterare(lambda: tillstand["lage"]()))
    trad = threading.Thread(target=srv.serve_forever, daemon=True)
    trad.start()
    yield srv, tillstand
    srv.shutdown()
    srv.server_close()


def _fraga(srv, metod="GET", vag="/panel.json", host=None):
    port = srv.server_port
    k = http.client.HTTPConnection("127.0.0.1", port, timeout=5)
    k.putrequest(metod, vag, skip_host=True)
    k.putheader("Host", host or f"127.0.0.1:{port}")
    k.putheader("Content-Length", "0")
    k.endheaders()
    svar = k.getresponse()
    return svar.status, svar.read()


def test_panel_json_svarar(server):
    status, data = _fraga(server[0])
    assert status == 200 and json.loads(data)["vantar"] == ["Merga PR 3"]


@pytest.mark.parametrize("metod", ["POST", "PUT", "DELETE"])
def test_bara_lasning_ar_tillaten(server, metod):
    assert _fraga(server[0], metod=metod)[0] == 405


def test_annan_vag_finns_inte(server):
    assert _fraga(server[0], vag="/api/lage")[0] == 404


def test_fel_host_nekas(server):
    assert _fraga(server[0], host="evil.example:80")[0] == 403


def test_hk47_nere_ger_503(server):
    def nere():
        raise OSError("connection refused")
    server[1]["lage"] = nere
    assert _fraga(server[0])[0] == 503


def test_tunneln_ar_omvand_och_bara_till_proxyn():
    argv = tunnel_argv("10.11.99.1", "nyckel", "ssh")
    rad = " ".join(argv)
    assert f"-R 127.0.0.1:{PORT}:127.0.0.1:{PORT}" in rad and "-N" in argv
    assert "4748" not in rad and "ExitOnForwardFailure=yes" in rad


class Tunnel:
    def __init__(self, stopp, sista):
        self.stopp, self.sista = stopp, sista

    def wait(self):
        if self.sista:
            self.stopp.set()
        return 255

    def kill(self):
        pass


def test_tunneln_startas_om_nar_plattan_somnat():
    from remarkable_mcp.panel import tunnelvakt
    stopp = threading.Event()
    starter = []

    def starta():
        starter.append(1)
        return Tunnel(stopp, sista=len(starter) >= 3)

    tunnelvakt(starta, stopp, paus_s=0)
    assert len(starter) == 3


def test_tunnelvakten_slutar_nar_den_stoppas():
    from remarkable_mcp.panel import tunnelvakt
    stopp = threading.Event()
    stopp.set()
    tunnelvakt(lambda: pytest.fail("startade"), stopp, paus_s=0)

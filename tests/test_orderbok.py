"""Orderboken och rundans kommandon. Fångar att rundan når andra böcker eller att en sida läses två gånger."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from rm_fabrik import Lager, linje, rm_fil
from test_tjanst import ANDRA, FRI, S1, FalskPlatta, content, meta
from remarkable_mcp.beslutsblad import HkFel, HkKlient
from remarkable_mcp.kommandon import kor
from remarkable_mcp.lager import Textlager
from remarkable_mcp.orderbok import Orderbok
from remarkable_mcp.tjanst import Anteckningar, Nekad

BOK = "b0b0b0b0-0000-4000-8000-000000000001"


@pytest.fixture
def platta():
    p = FalskPlatta()
    p.meta[BOK] = meta("Till HK-47")
    p.innehall[BOK] = content(S1)
    p.sidor[(BOK, S1)] = rm_fil(Lager([linje(0, 100, 100, 100)]))
    return p


@pytest.fixture
def tjanst(platta, tmp_path):
    return Anteckningar(platta, Textlager(tmp_path / "t.json"), {"Jobb"}, tmp_path)


@pytest.fixture
def bok(tjanst, tmp_path):
    return Orderbok(tjanst, tmp_path / "order")


@pytest.mark.parametrize("anrop", [lambda b: b.nya(), lambda b: b.klar(1, "text")])
def test_tva_bocker_med_samma_namn_nekas(bok, platta, anrop):
    annan = "b0b0b0b0-0000-4000-8000-000000000002"
    platta.meta[annan] = meta("Till HK-47")
    platta.innehall[annan] = content(S1)
    with pytest.raises(Nekad):
        anrop(bok)


def test_ny_sida_ger_bildfil(bok):
    nya = bok.nya()
    assert [n["sida"] for n in nya] == [1]
    with open(nya[0]["bild"], "rb") as fil:
        assert fil.read(4) == b"\x89PNG"


def test_andra_bocker_lases_aldrig(bok, platta):
    bok.nya()
    assert {d for d, _ in platta.begarda_sidor} == {BOK}


def test_klar_sida_kommer_inte_tillbaka(bok):
    bok.nya()
    bok.klar(1, "Kolla Fleet")
    assert bok.nya() == []


def test_klar_tar_bort_bildfilen(bok, tmp_path):
    fil = bok.nya()[0]["bild"]
    bok.klar(1, "text")
    assert not (tmp_path / "order" / fil).exists()


def test_sida_som_skrivs_vidare_kommer_tillbaka(bok, platta):
    bok.nya()
    bok.klar(1, "text")
    platta.stamplar[(BOK, S1)] = "2-2"
    assert [n["sida"] for n in bok.nya()] == [1]


def test_saknad_bok_ger_tom_lista(platta, tjanst, tmp_path):
    del platta.meta[BOK]
    assert Orderbok(tjanst, tmp_path / "o").nya() == []


def test_klar_utan_bok_nekas(platta, tjanst, tmp_path):
    del platta.meta[BOK]
    with pytest.raises(Nekad):
        Orderbok(tjanst, tmp_path / "o").klar(1, "text")


def test_bok_i_sparrad_mapp_lases_inte(platta, bok):
    platta.meta[BOK] = meta("Till HK-47", foralder="6842d250-e2cb-4533-ace3-71a5e7bb60e4")
    assert bok.nya() == [] and (BOK, S1) not in platta.begarda_sidor


class FalskBlad:
    def skapa(self):
        return {"namn": "x"}

    def las(self):
        return {"skickade": []}

    def aktiva(self):
        return []


def test_kommandon_valjer_ratt_atgard(bok):
    assert kor(["skapa"], FalskBlad(), bok) == {"namn": "x"}
    assert kor(["las"], FalskBlad(), bok) == {"skickade": []}
    assert kor(["aktiva"], FalskBlad(), bok) == []


def test_order_klar_tar_texten_fran_standard_in(bok, tjanst):
    bok.nya()
    assert kor(["order-klar", "1"], FalskBlad(), bok, "Kolla Fleet") == {"sparat": 1}
    assert tjanst.sok("Kolla Fleet")[0]["sida"] == 1


@pytest.mark.parametrize("argument", [[], ["okant"], ["order-klar"], ["order-klar", "x"]])
def test_okant_kommando_nekas(argument, bok):
    with pytest.raises(Nekad):
        kor(argument, FalskBlad(), bok)


class FalskKommandovy(BaseHTTPRequestHandler):
    def log_message(self, *argument):
        pass

    def _svara(self, kod, kropp):
        data = json.dumps(kropp, ensure_ascii=False).encode("utf-8")
        self.send_response(kod)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self._svara(200, {"rapport": {"forslag": [{"id": "f-1"}]}, "beslut": {}})

    def do_POST(self):
        kropp = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.fangade.append((self.headers["X-HK47"], kropp))
        if kropp["forslag"] == "besvarat":
            return self._svara(409, {"fel": "Förslaget är redan besvarat."})
        return self._svara(200, {})


@pytest.fixture
def kommandovy():
    server = HTTPServer(("127.0.0.1", 0), FalskKommandovy)
    server.fangade = []
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server
    server.shutdown()
    server.server_close()


def test_klienten_laser_laget(kommandovy):
    assert HkKlient(f"http://127.0.0.1:{kommandovy.server_port}").lage()["rapport"]["forslag"] == [{"id": "f-1"}]


def test_klienten_skickar_beslut_med_huvud(kommandovy):
    HkKlient(f"http://127.0.0.1:{kommandovy.server_port}").besluta("f-1", "godkand")
    assert kommandovy.fangade == [("1", {"forslag": "f-1", "beslut": "godkand"})]


def test_nej_fran_kommandovyn_blir_hkfel(kommandovy):
    with pytest.raises(HkFel, match="redan besvarat"):
        HkKlient(f"http://127.0.0.1:{kommandovy.server_port}").besluta("besvarat", "godkand")


def test_otillganglig_kommandovy_ger_inte_hkfel():
    with pytest.raises(OSError):
        HkKlient("http://127.0.0.1:9").besluta("f-1", "godkand")

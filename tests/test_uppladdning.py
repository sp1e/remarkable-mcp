"""Uppladdningen. Fångar fel filtyp, skadat filnamn och begärningar i fel ordning."""
import threading
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from remarkable_mcp.platta import PlattanSvararInte
from remarkable_mcp.uppladdning import MAX_UPPLADDNING, Avvisad, _sakert_namn, i_utkorgen, ladda_upp


def test_fil_i_utkorgen_godkanns(tmp_path):
    (tmp_path / "guide.pdf").write_bytes(b"%PDF")
    assert i_utkorgen(str(tmp_path / "guide.pdf"), tmp_path) == (tmp_path / "guide.pdf").resolve()


def test_bara_filnamnet_letas_i_utkorgen(tmp_path):
    (tmp_path / "guide.pdf").write_bytes(b"%PDF")
    assert i_utkorgen("guide.pdf", tmp_path) == (tmp_path / "guide.pdf").resolve()


@pytest.mark.parametrize("sokvag", ["..\\hemlig.pdf", "../hemlig.pdf", "C:\\Windows\\win.ini.pdf"])
def test_fil_utanfor_utkorgen_avvisas(tmp_path, sokvag):
    with pytest.raises(Avvisad, match="utkorgen"):
        i_utkorgen(sokvag, tmp_path / "ut")


@pytest.mark.parametrize("sokvag", ["\\\\angripare\\delad\\x.pdf", "//angripare/delad/x.pdf", "\\\\?\\UNC\\a\\b\\x.pdf"])
def test_natverkssokvag_ror_aldrig_filsystemet(tmp_path, sokvag, monkeypatch):
    def forbjudet(*_):
        raise AssertionError("filsystemet rördes")
    monkeypatch.setattr("pathlib.Path.resolve", forbjudet)
    with pytest.raises(Avvisad, match="Nätverk"):
        i_utkorgen(sokvag, tmp_path)


class FalskUsbwebb(BaseHTTPRequestHandler):
    def log_message(self, *argument):
        pass

    def do_GET(self):
        self.server.begaran.append(("GET", self.path, {}, b""))
        self.send_response(self.server.svar_get)
        self.send_header("Content-Length", "2")
        self.end_headers()
        self.wfile.write(b"[]")

    def do_POST(self):
        kropp = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.begaran.append(("POST", self.path, dict(self.headers), kropp))
        self.send_response(self.server.svar_post)
        self.send_header("Content-Length", "0")
        self.end_headers()


@pytest.fixture
def usbwebb():
    server = HTTPServer(("127.0.0.1", 0), FalskUsbwebb)
    server.begaran = []
    server.svar_get = 200
    server.svar_post = 201
    trad = threading.Thread(target=server.serve_forever, daemon=True)
    trad.start()
    yield server
    server.shutdown()
    server.server_close()


def vard(server):
    return f"127.0.0.1:{server.server_port}"


@pytest.fixture
def pdf(tmp_path):
    fil = tmp_path / "Albanien åäö.pdf"
    fil.write_bytes(b"%PDF-1.7 innehall")
    return fil


def del_i(begaran):
    _, _, huvud, kropp = begaran
    meddelande = BytesParser(policy=default).parsebytes(
        f"Content-Type: {huvud['Content-Type']}\r\n\r\n".encode() + kropp)
    return next(meddelande.iter_parts())


def test_mappen_valjs_fore_uppladdning(usbwebb, pdf):
    ladda_upp(pdf, vard(usbwebb))
    assert [(b[0], b[1]) for b in usbwebb.begaran] == [("GET", "/documents/"), ("POST", "/upload")]


def test_filen_gar_i_faltet_file_med_namn_och_typ(usbwebb, pdf):
    ladda_upp(pdf, vard(usbwebb))
    falt = del_i(usbwebb.begaran[1])
    assert falt.get_param("name", header="content-disposition") == "file"
    assert 'filename="Albanien åäö.pdf"'.encode("utf-8") in usbwebb.begaran[1][3]
    assert falt.get_content_type() == "application/pdf"
    assert falt.get_content() == b"%PDF-1.7 innehall"


def test_origin_och_referer_pekar_pa_plattan(usbwebb, pdf):
    ladda_upp(pdf, vard(usbwebb))
    huvud = usbwebb.begaran[1][2]
    assert huvud["Origin"] == f"http://{vard(usbwebb)}"
    assert huvud["Referer"] == f"http://{vard(usbwebb)}/"


def test_citattecken_och_radbrytning_bryter_inte_rubriken():
    assert _sakert_namn('a"b\r\n.pdf') == "a'b.pdf"


def test_epub_far_ratt_typ(usbwebb, tmp_path):
    fil = tmp_path / "bok.EPUB"
    fil.write_bytes(b"PK")
    ladda_upp(fil, vard(usbwebb))
    assert del_i(usbwebb.begaran[1]).get_content_type() == "application/epub+zip"


@pytest.mark.parametrize("namn", ["virus.exe", "anteckning.rm", "utan_andelse", "sida.pdf.txt"])
def test_andra_filtyper_nekas(usbwebb, tmp_path, namn):
    fil = tmp_path / namn
    fil.write_bytes(b"x")
    with pytest.raises(Avvisad):
        ladda_upp(fil, vard(usbwebb))
    assert usbwebb.begaran == []


def test_saknad_fil_nekas(usbwebb, tmp_path):
    with pytest.raises(Avvisad):
        ladda_upp(tmp_path / "saknas.pdf", vard(usbwebb))


def test_for_stor_fil_nekas(usbwebb, tmp_path):
    fil = tmp_path / "stor.pdf"
    with fil.open("wb") as ut:
        ut.truncate(MAX_UPPLADDNING + 1)
    with pytest.raises(Avvisad):
        ladda_upp(fil, vard(usbwebb))
    assert usbwebb.begaran == []


def test_avslagen_usbwebb_ger_instruktion(pdf):
    with pytest.raises(PlattanSvararInte, match="USB web interface"):
        ladda_upp(pdf, "127.0.0.1:9", tidsgrans=1)


def test_felsvar_fran_plattan_ger_fel(usbwebb, pdf):
    usbwebb.svar_post = 500
    with pytest.raises(PlattanSvararInte):
        ladda_upp(pdf, vard(usbwebb))

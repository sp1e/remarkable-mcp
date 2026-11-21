"""Artikeln till plattan. Fångar hämtning från lokala nätet, menyer i brödtexten, fel sidformat och ogiltiga filnamn."""
import io

import pypdfium2
import pytest

from remarkable_mcp.artikel import (
    MAX_BYTE,
    PUNKTER_PER_TUM,
    Artikel,
    ArtikelFel,
    IngenBrodtext,
    SparradAdress,
    Stycke,
    hamta,
    skicka,
    som_pdf,
    utdrag,
)
from remarkable_mcp.rendering import BREDD, HOJD

SIDA = """<html><head><title>Sajten | Nyheter</title><style>p{color:red}</style></head><body>
<nav><ul><li>Meny Hem</li><li>Meny Kontakt</li></ul></nav>
<header><p>Sidhuvud</p></header>
<article><h1>Sj&ouml;n fr&ouml;s &amp; isen bar</h1>
<p>F&#246;rsta   stycket
med radbrott.</p><script>var spion = "skript";</script>
<h2>Mellanrubrik</h2><ul><li>En punkt</li></ul>
<aside><p>Annons</p></aside><form><p>Prenumerera</p></form></article>
<footer><p>Sidfot</p></footer></body></html>"""


class Svar:
    def __init__(self, kropp=b"", status=200, huvuden=None):
        self.status = status
        self.headers = {"Content-Type": "text/html; charset=utf-8", **(huvuden or {})}
        self._kropp = io.BytesIO(kropp)

    def read(self, antal=-1):
        return self._kropp.read(antal)

    def close(self):
        pass


def publik(_vard):
    return ["93.184.216.34"]


def forbjudet(*_):
    raise AssertionError("nätet rördes")


def natet(*svar):
    """Falskt nät som ger svaren i tur och ordning och minns vilka adresser som begärdes."""
    ko = list(svar)
    begarda = []

    def oppna(url, _tidsgrans):
        begarda.append(url)
        return ko.pop(0)
    return oppna, begarda


@pytest.mark.parametrize("url", ["http://127.0.0.1/", "http://10.0.0.5/x", "http://169.254.169.254/latest",
                                 "http://localhost/", "http://[::1]/", "https://192.168.1.1/",
                                 "http://[::ffff:127.0.0.1]/", "http://0.0.0.0/"])
def test_lokal_adress_nekas_innan_natet_rors(url):
    with pytest.raises(SparradAdress):
        hamta(url, oppna=forbjudet)


def test_namn_som_pekar_pa_privat_adress_nekas():
    with pytest.raises(SparradAdress):
        hamta("http://oskyldig.example/", oppna=forbjudet, sla_upp=lambda _: ["93.184.216.34", "10.1.2.3"])


@pytest.mark.parametrize("url", ["file:///C:/Windows/win.ini", "ftp://example.com/a", "javascript:alert(1)",
                                 "example.com"])
def test_annat_schema_an_http_nekas(url):
    with pytest.raises(ArtikelFel, match="http"):
        hamta(url, oppna=forbjudet, sla_upp=publik)


def test_omdirigering_till_lokal_adress_foljs_inte():
    oppna, begarda = natet(Svar(status=302, huvuden={"Location": "http://127.0.0.1/admin"}))
    with pytest.raises(SparradAdress):
        hamta("http://example.com/a", oppna=oppna, sla_upp=publik)
    assert begarda == ["http://example.com/a"]


def test_omdirigering_till_publik_adress_foljs():
    oppna, begarda = natet(Svar(status=301, huvuden={"Location": "/ny"}), Svar("<p>Hej</p>".encode()))
    assert hamta("http://example.com/a", oppna=oppna, sla_upp=publik) == "<p>Hej</p>"
    assert begarda == ["http://example.com/a", "http://example.com/ny"]


def test_andlos_omdirigering_bryts():
    oppna, _ = natet(*(Svar(status=302, huvuden={"Location": "/igen"}) for _ in range(20)))
    with pytest.raises(ArtikelFel, match="omdirigering"):
        hamta("http://example.com/", oppna=oppna, sla_upp=publik)


def test_for_stor_sida_nekas():
    oppna, _ = natet(Svar(b"x" * (MAX_BYTE + 1)))
    with pytest.raises(ArtikelFel, match="större"):
        hamta("http://example.com/", oppna=oppna, sla_upp=publik)


def test_felstatus_ger_fel():
    oppna, _ = natet(Svar(b"borta", status=404))
    with pytest.raises(ArtikelFel, match="404"):
        hamta("http://example.com/", oppna=oppna, sla_upp=publik)


def test_natfel_blir_eget_undantag():
    def trasigt(*_):
        raise OSError("ingen väg")
    with pytest.raises(ArtikelFel, match="hämta"):
        hamta("http://example.com/", oppna=trasigt, sla_upp=publik)


def test_teckenkodning_ur_svarshuvudet():
    oppna, _ = natet(Svar("<p>Räksmörgås</p>".encode("latin-1"),
                          huvuden={"Content-Type": "text/html; charset=ISO-8859-1"}))
    assert "Räksmörgås" in hamta("http://example.com/", oppna=oppna, sla_upp=publik)


def test_utdraget_tar_artikeln_och_avkodar_entiteter():
    artikel = utdrag(SIDA)
    assert artikel.rubrik == "Sjön frös & isen bar"
    assert artikel.stycken == (Stycke("Första stycket med radbrott."), Stycke("Mellanrubrik", 2),
                               Stycke("• En punkt"))


def test_meny_och_skript_foljer_inte_med():
    text = " ".join(s.text for s in utdrag(SIDA).stycken)
    for skrap in ("Meny", "spion", "Sidhuvud", "Sidfot", "Annons", "Prenumerera", "color"):
        assert skrap not in text


def test_utan_article_tas_main_och_sedan_body():
    assert utdrag("<body><p>Utanför</p><main><p>Innanför</p></main></body>").stycken == (Stycke("Innanför"),)
    assert utdrag("<body><h1>Rubrik</h1><p>Bara body</p></body>") == Artikel("Rubrik", (Stycke("Bara body"),))


def test_rubrik_ur_title_nar_h1_saknas():
    assert utdrag("<title> Titeln </title><body><p>Text</p></body>").rubrik == "Titeln"


@pytest.mark.parametrize("html", ["", "<body><nav><p>Bara meny</p></nav></body>",
                                  "<body><h1>Bara rubrik</h1></body>",
                                  "<body><div>Text utan stycke</div><script>x</script></body>"])
def test_sida_utan_brodtext_ger_fel(html):
    with pytest.raises(IngenBrodtext):
        utdrag(html)


def lang_artikel():
    stycke = "Det här är en mening med å, ä och ö som fyller ut raden ordentligt. " * 12
    return Artikel("Överraskande många sidor", tuple(Stycke(stycke) for _ in range(12)))


def test_pdf_far_plattans_sidformat_och_flera_sidor(tmp_path):
    fil = tmp_path / "a.pdf"
    som_pdf(lang_artikel(), fil)
    pdf = pypdfium2.PdfDocument(fil)
    try:
        assert len(pdf) > 1
        for sida in pdf:
            bredd, hojd = sida.get_size()
            assert round(bredd * PUNKTER_PER_TUM / 72) == BREDD and round(hojd * PUNKTER_PER_TUM / 72) == HOJD
    finally:
        pdf.close()


def test_pdf_har_text_pa_sidan_och_tom_marginal(tmp_path):
    fil = tmp_path / "a.pdf"
    som_pdf(Artikel("Åäö", (Stycke("Kort text."), Stycke("Ettväldigtlångtordutanmellanslag" * 20))), fil)
    pdf = pypdfium2.PdfDocument(fil)
    try:
        bild = pdf[0].render(scale=PUNKTER_PER_TUM / 72).to_pil().convert("L")
    finally:
        pdf.close()
    assert bild.width == BREDD and abs(bild.height - HOJD) <= 1 and bild.getextrema()[0] < 80
    kant = 40
    for ruta in ((0, 0, kant, HOJD), (BREDD - kant, 0, BREDD, HOJD), (0, 0, BREDD, kant),
                 (0, HOJD - kant, BREDD, HOJD)):
        assert bild.crop(ruta).getextrema()[0] > 200


@pytest.mark.parametrize("rubrik, vantat", [("Åka räls: öppet/stängt?", "Åka räls öppet stängt.pdf"),
                                           ('<>:"/\\|?*', "artikel.pdf"), ("CON", "_CON.pdf"),
                                           ("..\\..\\ond", "ond.pdf")])
def test_rubriken_blir_ett_giltigt_filnamn(tmp_path, rubrik, vantat):
    oppna, _ = natet(Svar(f"<article><h1>{rubrik.replace('<', '&lt;')}</h1><p>Text</p></article>".encode()))
    fil = skicka("https://example.com/a", tmp_path / "ut", oppna=oppna, sla_upp=publik)
    assert fil == tmp_path / "ut" / vantat and fil.read_bytes().startswith(b"%PDF")


def test_langt_filnamn_kortas(tmp_path):
    oppna, _ = natet(Svar(f"<h1>{'ö' * 400}</h1><p>Text</p>".encode()))
    fil = skicka("https://example.com/a", tmp_path, oppna=oppna, sla_upp=publik)
    assert len(fil.name) <= 100 and fil.is_file()

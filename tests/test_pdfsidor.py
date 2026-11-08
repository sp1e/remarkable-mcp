"""PDF-sidan. Fångar att strecken hamnar fel på en PDF som är smalare eller bredare än skärmen."""
import io

import pypdfium2
import pytest

from remarkable_mcp.pdfsidor import pdfsida
from remarkable_mcp.rendering import MAX_RITYTA, OlasbarSida


def tom_pdf(bredd: float, hojd: float) -> bytes:
    dokument = pypdfium2.PdfDocument.new()
    dokument.new_page(bredd, hojd)
    ut = io.BytesIO()
    dokument.save(ut)
    dokument.close()
    return ut.getvalue()


def test_ytan_ar_uppmatt_i_rm_enheter():
    """Mätt på platten: en sida på 1620 x 2160 punkter är 5085 x 6780 enheter."""
    sida = pdfsida(tom_pdf(1620, 2160), 0)
    assert (sida.bredd, sida.hojd) == pytest.approx((5085, 6780))


def test_en_bildpunkt_motsvarar_en_enhet_nar_sidan_ryms():
    sida = pdfsida(tom_pdf(595, 842), 0)
    assert sida.bild.size == (pytest.approx(sida.bredd, abs=1), pytest.approx(sida.hojd, abs=1))


def test_jattesida_renderas_under_taket():
    sida = pdfsida(tom_pdf(14400, 14400), 0)
    assert sida.bredd == pytest.approx(45200)
    assert max(sida.bild.size) <= MAX_RITYTA + 1


def test_trasig_pdf_ger_begripligt_fel():
    with pytest.raises(OlasbarSida):
        pdfsida(b"inte en pdf", 0)

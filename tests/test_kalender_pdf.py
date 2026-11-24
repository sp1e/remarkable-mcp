import ctypes
from datetime import date

import pypdfium2 as pdfium
import pypdfium2.raw as raw

from remarkable_mcp import kalender_pdf
from remarkable_mcp.kalender import sidor
from remarkable_mcp.kalender_pdf import bygg_pdf, bygg_provfil, kor


def lankar(pdf: bytes):
    """Per sida: länkarnas rektangel i punkt och målsidans index (-1 om målet saknas)."""
    dok = pdfium.PdfDocument(pdf)
    ut = []
    for i in range(len(dok)):
        sida = dok[i]  # referensen håller sidan vid liv medan pdfium läser den
        pos, lank, rad = ctypes.c_int(0), raw.FPDF_LINK(), []
        while raw.FPDFLink_Enumerate(sida.raw, ctypes.byref(pos), ctypes.byref(lank)):
            rekt = raw.FS_RECTF()
            raw.FPDFLink_GetAnnotRect(lank, ctypes.byref(rekt))
            mal = raw.FPDFLink_GetDest(dok.raw, lank) or raw.FPDFAction_GetDest(dok.raw, raw.FPDFLink_GetAction(lank))
            rad.append(((rekt.left, rekt.bottom, rekt.right, rekt.top),
                        raw.FPDFDest_GetDestPageIndex(dok.raw, mal) if mal else -1))
        ut.append(rad)
    return ut


def test_provfilen_har_tre_sidor_som_lankar_till_varandra():
    pdf = bygg_provfil()
    assert len(pdfium.PdfDocument(pdf)) == 3
    mal = [sorted(m for _, m in sida) for sida in lankar(pdf)]
    assert mal == [[1, 2], [0], [0]]
    bredd, hojd = pdfium.PdfDocument(pdf)[0].get_size()
    assert (round(bredd, 1), round(hojd, 1)) == (447.3, 596.4)


PLAN = sidor()
INDEX = {s.nyckel: i for i, s in enumerate(PLAN)}
PDF = bygg_pdf(PLAN)          # byggs en gång för hela filen
LANKAR = lankar(PDF)


def px(pt):
    return pt * 226 / 72


def mal(nyckel):
    return {PLAN[m].nyckel for _, m in LANKAR[INDEX[nyckel]] if m >= 0}


def dagar(nyckel):
    return {n for n in mal(nyckel) if n.startswith("dag-")}


def test_sidor_och_storlek():
    dok = pdfium.PdfDocument(PDF)
    assert len(dok) == 477
    assert tuple(round(v, 1) for v in dok[100].get_size()) == (447.3, 596.4)


def test_varje_lank_traffar_en_sida():
    assert all(0 <= m < 477 for sida in LANKAR for _, m in sida)


def test_flikarna_finns_pa_varje_sida():
    flikar = {INDEX["oversikt"]} | {INDEX[s.nyckel] for s in PLAN if s.slag == "manad"}
    assert all(flikar <= {m for _, m in sida} for sida in LANKAR)


def test_manadssidan_leder_bara_till_sina_dagar_i_perioden():
    assert dagar("manad-2026-11") == {f"dag-2026-11-{d}" for d in range(23, 31)}
    assert dagar("manad-2026-12") == {f"dag-2026-12-{d:02d}" for d in range(1, 32)}   # 1–3 jan grå, utan länk


def test_oversikten_leder_till_varje_dag():
    assert len(dagar("oversikt")) == 404


def test_ingen_lank_under_verktygsfaltet_och_inga_for_sma():
    for i, sida in enumerate(LANKAR):
        for (x0, y0, x1, y1), _ in sida:
            assert px(x0) >= 113
            if PLAN[i].slag != "oversikt" or px(x0) >= 1404 - 90:   # översiktens småmånader undantagna
                assert px(x1 - x0) >= 89 and px(y1 - y0) >= 89


def test_a_a_o_gar_att_lasa():
    text = pdfium.PdfDocument(PDF)[INDEX["manad-2027-01"]].get_textpage().get_text_range()
    assert "Trettondedag jul" in text and "Nyårsdagen" in text


def test_reservtypsnittet(monkeypatch):
    monkeypatch.setattr(kalender_pdf, "TYPSNITT", (("C:/finns/inte.ttf", "C:/finns/inte-fet.ttf"),) + kalender_pdf.TYPSNITT[-1:])
    pdf = bygg_pdf(sidor(date(2026, 12, 24), date(2026, 12, 26)))
    dok = pdfium.PdfDocument(pdf)
    manad, oversikt = dok[1].get_textpage().get_text_range(), dok[0].get_textpage().get_text_range()
    assert "Julafton" in manad and "Måndag" in manad and "Lördag" in manad
    assert "Fet siffra är söndag" in oversikt
    assert b"Vera" in pdf


def test_filen_ar_liten():
    assert len(PDF) < 5 * 1024 * 1024


def veckor(nyckel):
    return {n for n in mal(nyckel) if n.startswith("vecka-")}


def test_dagsidan_navigerar():
    assert dagar("dag-2027-06-25") == {"dag-2027-06-24", "dag-2027-06-26"}
    assert veckor("dag-2027-06-25") == {"vecka-2027-25"}


def test_kanterna_saknar_foregaende_och_nasta():
    assert dagar("dag-2026-11-23") == {"dag-2026-11-24"}
    assert dagar("dag-2027-12-31") == {"dag-2027-12-30"}
    assert veckor("vecka-2026-48") == {"vecka-2026-49"}
    assert veckor("vecka-2027-52") == {"vecka-2027-51"}


def test_veckan_over_arsskiftet_leder_till_januaridagarna():
    assert dagar("vecka-2026-53") == {f"dag-2026-12-{d}" for d in range(28, 32)} | {f"dag-2027-01-0{d}" for d in (1, 2, 3)}


def test_sista_veckan_visar_2028_utan_lank():
    assert dagar("vecka-2027-52") == {f"dag-2027-12-{d}" for d in range(27, 32)}


def test_dagsidans_text():
    text = pdfium.PdfDocument(PDF)[INDEX["dag-2026-11-23"]].get_textpage().get_text_range()
    assert "Måndag 23 november" in text and "vecka 48" in text and "Att göra" in text
    julen = pdfium.PdfDocument(PDF)[INDEX["dag-2026-12-24"]].get_textpage().get_text_range()
    assert "Julafton" in julen


def test_kor_skriver_kalendern_i_utkorgen(tmp_path):
    fil = kor({"REMARKABLE_DATA": str(tmp_path)}, None)
    assert fil == tmp_path / "utkorg" / "Kalender 2026–2027.pdf"
    assert len(pdfium.PdfDocument(fil.read_bytes())) == 477


def test_kor_laddar_upp_nar_det_ombeds(tmp_path):
    uppladdade = []
    kor({"REMARKABLE_DATA": str(tmp_path)}, uppladdade.append)
    assert [f.name for f in uppladdade] == ["Kalender 2026–2027.pdf"]


def test_manadsrutan_lankar_bara_datumremsan():
    """Pennan ska kunna skriva i rutan utan att följa länken: bara remsan med datumet leder till dagen."""
    for s in PLAN:
        if s.slag != "manad":
            continue
        for (x0, y0, x1, y1), m in LANKAR[INDEX[s.nyckel]]:
            if PLAN[m].slag == "dag":
                assert 89 <= px(y1 - y0) <= 100, (s.nyckel, PLAN[m].nyckel, px(y1 - y0))


def test_flikarna_ligger_under_stangknappen():
    """Plattans stängknapp sitter i övre högra hörnet: ett tryck vid y 56 stängde dokumentet i emulatorn."""
    for i, sida in enumerate(LANKAR):
        for (x0, y0, x1, y1), _ in sida:
            if px(x0) >= 1314 - 1:
                assert 1872 - px(y1) >= 140, (PLAN[i].nyckel, 1872 - px(y1))

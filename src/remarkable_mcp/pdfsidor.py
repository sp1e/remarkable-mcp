"""Ritar en PDF-sida i .rm-filens enheter, så att handskriften hamnar rätt ovanpå."""
from __future__ import annotations

import pypdfium2

from remarkable_mcp.rendering import MAX_RITYTA, Bakgrund, OlasbarSida

ENHETER_PER_PUNKT = 226 / 72  # Mätt på platten: 1620 x 2160 punkter ger 5085 x 6780 enheter.


def pdfsida(pdf: bytes, index: int) -> Bakgrund:
    """Sidan och dess yta. Bilden får längsta sida högst MAX_RITYTA, så att en jättesida inte fyller minnet."""
    try:
        dokument = pypdfium2.PdfDocument(pdf)
        try:
            sida = dokument[index]
            bredd, hojd = sida.get_size()
            skala = min(ENHETER_PER_PUNKT, MAX_RITYTA / max(bredd, hojd))
            bild = sida.render(scale=skala).to_pil().convert("RGB")
            return Bakgrund(bild, bredd * ENHETER_PER_PUNKT, hojd * ENHETER_PER_PUNKT)
        finally:
            dokument.close()
    except (pypdfium2.PdfiumError, IndexError, ValueError, ZeroDivisionError) as fel:
        raise OlasbarSida("PDF-sidan gick inte att tolka.") from fel

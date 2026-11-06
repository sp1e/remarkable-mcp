"""Ritar en PDF-sida i plattans skala, så att handskriften hamnar rätt ovanpå."""
from __future__ import annotations

import pypdfium2
from PIL import Image

from remarkable_mcp.rendering import BREDD, HOJD, OlasbarSida


def pdfsida(pdf: bytes, index: int) -> Image.Image:
    """Sidan anpassad till skärmen, som plattan visar den. En bildpunkt motsvarar en enhet i .rm-filen."""
    try:
        dokument = pypdfium2.PdfDocument(pdf)
        try:
            sida = dokument[index]
            bredd, hojd = sida.get_size()
            return sida.render(scale=min(BREDD / bredd, HOJD / hojd)).to_pil().convert("RGB")
        finally:
            dokument.close()
    except (pypdfium2.PdfiumError, IndexError, ValueError, ZeroDivisionError) as fel:
        raise OlasbarSida("PDF-sidan gick inte att tolka.") from fel

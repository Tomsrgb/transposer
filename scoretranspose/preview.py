"""Picture of the user's original PDF, shown next to the transposed score for comparison."""
from __future__ import annotations

import io
import threading
from typing import Optional

from .pdf_import import PdfSource

_LOCK = threading.Lock()   # PDFium is not thread-safe


def rasterize_first_page(source: PdfSource, scale: float = 1.6) -> Optional[bytes]:
    """PNG of page 1 of the PDF, or None if it cannot be drawn (the comparison then degrades)."""
    try:
        import pypdfium2 as pdfium

        if hasattr(source, "seek"):
            source.seek(0)
        with _LOCK:
            document = pdfium.PdfDocument(source)
            try:
                image = document[0].render(scale=scale).to_pil()
            finally:
                document.close()
        out = io.BytesIO()
        image.save(out, "PNG")
        return out.getvalue()
    except Exception:
        return None

"""Picture of the user's original PDF, shown next to the transposed score for comparison."""
from __future__ import annotations

import io
import threading
from contextlib import closing
from typing import Iterable, List, Optional

from .pdf_import import PdfSource

_LOCK = threading.Lock()   # PDFium is not thread-safe


def rasterize_first_page(source: PdfSource, scale: float = 1.6) -> Optional[bytes]:
    """PNG of page 1 of the PDF, or None if it cannot be drawn."""
    pages = rasterize_pages(source, [0], scale)
    return pages[0] if pages else None


def rasterize_pages(source: PdfSource, indices: Iterable[int], scale: float = 1.6) -> List[bytes]:
    """Render selected PDF pages for comparison using zero-based page indices."""
    try:
        import pypdfium2 as pdfium

        if hasattr(source, "seek"):
            source.seek(0)
        with _LOCK, closing(pdfium.PdfDocument(source)) as document:
            pages = []
            for index in indices:
                with closing(document[index]) as page, closing(page.render(scale=scale)) as bitmap:
                    out = io.BytesIO()
                    bitmap.to_pil().save(out, "PNG")
                    pages.append(out.getvalue())
            return pages
    except Exception:
        return []

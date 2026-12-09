"""Render MusicXML to PDF + SVG pages (Verovio engraves SVG, cairosvg turns it into PDF pages)."""
from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import List

from .layout import LayoutOptions

A4_PT = (595, 842)


@dataclass
class Rendered:
    pdf: bytes
    svg_pages: List[str]   # same pages as SVG, used for the on-screen preview
_LOCK = threading.Lock()   # Verovio keeps global state: render one score at a time


def _new_toolkit():
    """A Verovio toolkit whose fonts load from any thread (the web server renders in worker threads;
    with the default resource lookup Verovio only finds its fonts in the main thread)."""
    import verovio

    toolkit = verovio.toolkit(False)
    toolkit.setResourcePath(str(Path(verovio.__file__).parent / "data"))
    return toolkit


def render_score(musicxml: str, layout: LayoutOptions = LayoutOptions()) -> Rendered:
    import cairosvg
    from pypdf import PdfReader, PdfWriter

    with _LOCK:
        toolkit = _new_toolkit()
        toolkit.setOptions({
            "pageWidth": 2100, "pageHeight": 2970, "scale": layout.scale, "breaks": "encoded",
            "header": "auto", "footer": "none", "lyricSize": 4.2,
            "pageMarginLeft": 120, "pageMarginRight": 120, "pageMarginTop": 100, "pageMarginBottom": 100,
        })
        if not toolkit.loadData(musicxml):
            raise RuntimeError("The score could not be engraved.")
        svg_pages = [toolkit.renderToSVG(p) for p in range(1, toolkit.getPageCount() + 1)]

    writer = PdfWriter()
    for svg in svg_pages:
        buf = io.BytesIO()
        cairosvg.svg2pdf(bytestring=svg.encode(), write_to=buf,
                         output_width=A4_PT[0] / .75, output_height=A4_PT[1] / .75)
        buf.seek(0)
        writer.add_page(PdfReader(buf).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return Rendered(pdf=out.getvalue(), svg_pages=svg_pages)

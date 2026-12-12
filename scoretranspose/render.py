"""Render MusicXML to SVG pages and PDF (Verovio engraves SVG, cairosvg turns it into PDF pages)."""
from __future__ import annotations

import io
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional
from xml.dom.minidom import parseString

from .layout import DEFAULT_LAYOUT, LayoutOptions

A4_PT = (595, 842)
_PAGE_MARGIN_TOP = 100  # Verovio page options use tenths of a millimeter at A4.
_SVG_UNITS_PER_LAYOUT_UNIT = 10
_LOCK = threading.Lock()   # Verovio keeps global state: engrave one score at a time


@dataclass
class Rendered:
    pdf: bytes
    svg_pages: List[str]   # same pages as SVG, used for the on-screen preview


def _new_toolkit():
    """A Verovio toolkit whose fonts load from any thread (the web server renders in worker threads;
    with the default resource lookup Verovio only finds its fonts in the main thread)."""
    import verovio

    toolkit = verovio.toolkit(False)
    toolkit.setResourcePath(str(Path(verovio.__file__).parent / "data"))
    return toolkit


def _set_title_size(mei: str, points: int) -> Optional[str]:
    # Verovio imports MusicXML credits into the MEI header without their font sizes.
    with parseString(mei) as document:
        titles = document.getElementsByTagName("title")
        headers = document.getElementsByTagName("pgHead")
        if not titles or not titles[0].firstChild or not headers:
            return None
        title = titles[0].firstChild.nodeValue
        for line in headers[0].getElementsByTagName("rend"):
            if line.getAttribute("halign") == "center" and line.firstChild and line.firstChild.nodeValue == title:
                line.setAttribute("fontsize", f"{points}pt")
                return document.toxml()
    return None


def _keep_credits_in_place(svg: str, extra_top_margin: int) -> str:
    # Undo the page translation for the side-aligned lyricist and composer text.
    offset = -extra_top_margin * _SVG_UNITS_PER_LAYOUT_UNIT
    with parseString(svg) as document:
        for header in document.getElementsByTagName("g"):
            if header.getAttribute("class") != "pgHead":
                continue
            for text in header.getElementsByTagName("text"):
                spans = text.getElementsByTagName("tspan")
                if spans and spans[0].getAttribute("text-anchor") in ("start", "end"):
                    transform = text.getAttribute("transform")
                    text.setAttribute("transform", f"translate(0, {offset}) {transform}".rstrip())
        return document.toxml()


def _engraving_options(layout: LayoutOptions, *, repaginate: bool) -> dict:
    custom_spacing = (
        layout.extra_title_gap != DEFAULT_LAYOUT.extra_title_gap
        or layout.extra_top_margin != DEFAULT_LAYOUT.extra_top_margin
        or layout.system_spacing != DEFAULT_LAYOUT.system_spacing
    )
    # Keep the original system breaks and let Verovio paginate customized layouts.
    breaks = "line" if repaginate or custom_spacing or layout.title_size is not None else "encoded"
    return {
        "pageWidth": 2100, "pageHeight": 2970, "scale": layout.scale, "breaks": breaks,
        "header": "auto", "footer": "none", "lyricSize": 4.2,
        "bottomMarginHeader": 2 + 2 * layout.extra_title_gap,
        "spacingSystem": 2 * layout.system_spacing,
        "pageMarginLeft": 120, "pageMarginRight": 120, "pageMarginBottom": 100,
        "pageMarginTop": _PAGE_MARGIN_TOP + 10 * layout.extra_top_margin,
    }


def engrave(musicxml: str, layout: LayoutOptions = DEFAULT_LAYOUT, *,
            multi_staff: bool = False, repaginate: bool = False) -> List[str]:
    """MusicXML -> one SVG string per page."""
    options = _engraving_options(layout, repaginate=repaginate)
    if multi_staff:
        options["spacingStaff"] = 8
    with _LOCK:
        toolkit = _new_toolkit()
        toolkit.setOptions(options)
        if not toolkit.loadData(musicxml):
            raise RuntimeError("The score could not be engraved.")
        if layout.title_size is not None:
            mei = _set_title_size(toolkit.getMEI(), layout.title_size)
            if mei is not None and not toolkit.loadData(mei):
                raise RuntimeError("The score could not be engraved with the chosen title size.")
        pages = [toolkit.renderToSVG(p) for p in range(1, toolkit.getPageCount() + 1)]
    extra_top_margin = options["pageMarginTop"] - _PAGE_MARGIN_TOP
    if extra_top_margin:
        return [_keep_credits_in_place(page, extra_top_margin) for page in pages]
    return pages


def svg_pages_to_pdf(svg_pages: List[str], page_size: Optional[tuple] = A4_PT) -> bytes:
    import cairosvg
    from pypdf import PdfReader, PdfWriter

    writer = PdfWriter()
    dimensions = {} if page_size is None else {
        "output_width": page_size[0] / .75, "output_height": page_size[1] / .75,
    }
    for svg in svg_pages:
        buf = io.BytesIO()
        cairosvg.svg2pdf(bytestring=svg.encode(), write_to=buf, **dimensions)
        buf.seek(0)
        writer.add_page(PdfReader(buf).pages[0])
    out = io.BytesIO()
    writer.write(out)
    return out.getvalue()


def render_score(musicxml: str, layout: LayoutOptions = DEFAULT_LAYOUT) -> Rendered:
    pages = engrave(musicxml, layout)
    return Rendered(pdf=svg_pages_to_pdf(pages), svg_pages=pages)

"""Verovio engraving options and page adjustments."""
from __future__ import annotations

from typing import Optional
from xml.dom.minidom import parseString

from .layout import DEFAULT_LAYOUT, LayoutOptions

_PAGE_MARGIN_TOP = 100
_SVG_UNITS_PER_LAYOUT_UNIT = 10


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

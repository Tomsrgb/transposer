"""Import and transpose text-based chord sheets while preserving word positions."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Iterator, List, Match, Optional
from xml.etree import ElementTree as XML

import pdfplumber
from pdfplumber.utils import cluster_objects

from .music import LETTERS, LETTER_PC
from .pdf_import import PdfSource, ScoreImportError
from .preview import rasterize_pages
from .render import svg_pages_to_pdf

_NOTE = r"[A-G](?:#{1,2}|b{1,2})?"
_QUALITY = r"(?:maj|min|dim|aug|sus|add|no|m|M|ø|°|[0-9()+#b−-])*"
_CHORD = re.compile(rf"(?P<root>{_NOTE})(?P<quality>{_QUALITY})(?:/(?P<bass>{_NOTE}))?")
_MARKERS = {"|", "||", "|:", ":|", "N.C."}
_SHARP_NAMES = "C C# D D# E F F# G G# A A# B".split()
_FLAT_NAMES = "C Db D Eb E F Gb G Ab A Bb B".split()


@dataclass
class ChordSheetExport:
    pdf: bytes
    preview_svgs: List[str]
    source_pngs: List[bytes]
    chord_count: int


@dataclass(frozen=True, eq=False)
class _Word:
    text: str
    x: float
    right: float
    top: float
    bottom: float
    size: float
    font: str
    color: str
    chord: Optional[Match[str]]


def _transpose_symbol(text: str, chord: Match[str], shift: int, prefer: str) -> str:
    if not shift:
        return text
    notes = chord["root"] + (chord["bass"] or "")
    use_flats = prefer == "flats" or (prefer == "auto" and "b" in notes)
    names = _FLAT_NAMES if use_flats else _SHARP_NAMES
    use_unicode = "♯" in text or "♭" in text

    def shift_note(note):
        pitch = LETTER_PC[LETTERS.index(note[0])] + note.count("#") - note.count("b")
        shifted = names[(pitch + shift) % 12]
        return shifted.replace("#", "♯").replace("b", "♭") if use_unicode else shifted

    quality = text[len(chord["root"]):].split("/")[0]
    bass = f"/{shift_note(chord['bass'])}" if chord["bass"] else ""
    return shift_note(chord["root"]) + quality + bass


def _chord_runs(row: List[_Word]) -> Iterator[List[_Word]]:
    """Split mixed rows at gutters so lyrics in another column don't mask a chord row."""
    words = sorted((word for word in row if word.text not in _MARKERS), key=lambda word: word.x)
    if words and all(word.chord for word in words):
        yield words
        return

    section: List[_Word] = []
    for word in words:
        if section and word.x - section[-1].right > word.size * 2:
            if all(item.chord for item in section):
                yield section
            section = []
        section.append(word)
    if section and all(word.chord for word in section):
        yield section


def _chord_words(words: List[_Word]) -> Iterator[_Word]:
    """Find rows of chord symbols with nearby lyrics directly underneath."""
    by_style = defaultdict(list)
    for word in words:
        by_style[word.font, round(word.size, 1), word.color].append(word)
    lyrics = [word for word in words if word.chord is None and word.text not in _MARKERS]
    for styled_words in by_style.values():
        for row in cluster_objects(styled_words, lambda word: word.top, tolerance=1):
            for candidates in _chord_runs(row):
                if any(
                    word.size * .5 < lyric.top - word.top <= word.size * 2.5
                    and abs(lyric.x - word.x) <= word.size * 4
                    for word in candidates
                    for lyric in lyrics
                ):
                    yield from candidates


def _color(value):
    if isinstance(value, (int, float)):
        value = (value,) * 3
    if isinstance(value, tuple) and len(value) == 3:
        return "#" + "".join(f"{round(channel * 255):02x}" for channel in value)
    return "#000000"


def _read_words(page: pdfplumber.page.Page) -> List[_Word]:
    words = []
    for item in page.extract_words(extra_attrs=["fontname", "size", "non_stroking_color"]):
        text = item["text"]
        words.append(_Word(
            text, item["x0"], item["x1"], item["top"], item["bottom"], item["size"],
            item["fontname"], _color(item["non_stroking_color"]),
            _CHORD.fullmatch(text.replace("♯", "#").replace("♭", "b")),
        ))
    return words


def _render_page(width: float, height: float, words: List[_Word], replacements: Dict[_Word, str]) -> str:
    import cairocffi as cairo

    context = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
    svg = XML.Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": f"{width}pt", "height": f"{height}pt",
        "viewBox": f"0 0 {width} {height}",
    })
    XML.SubElement(svg, "rect", {"width": "100%", "height": "100%", "fill": "white"})
    for word in words:
        x = word.x
        size = word.size
        baseline = word.bottom - size * .21
        font = word.font.lower()
        bold = "bold" in font
        italic = "italic" in font or "oblique" in font
        family = "Liberation Sans"
        weight = "bold" if bold else "normal"
        slant = "italic" if italic else "normal"
        text = replacements.get(word, word.text)
        attributes = {
            "x": f"{x:g}", "y": f"{baseline:g}", "font-size": f"{size:g}",
            "font-family": family, "font-weight": weight, "font-style": slant,
            "fill": word.color,
        }
        if text != word.text:
            # Keep the chord at its source anchor if the new spelling is wider.
            context.select_font_face(
                family, cairo.FONT_SLANT_ITALIC if italic else cairo.FONT_SLANT_NORMAL,
                cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL,
            )
            context.set_font_size(size)
            advance = context.text_extents(text)[4]
            right = min(
                (other.x - 2 for other in words if other.x > x and abs(other.top - word.top) <= 2),
                default=width - 8,
            )
            available = max(word.right, right) - x
            if advance > available:
                attributes["transform"] = f"translate({x:g},0) scale({available / advance:g},1)"
                attributes["x"] = "0"
        XML.SubElement(svg, "text", attributes).text = text
    return XML.tostring(svg, encoding="unicode")


def convert_chord_sheet(source: PdfSource, semitones: int, prefer: str = "auto") -> ChordSheetExport:
    """Read positioned text and return a PDF and previews for the chord-sheet workflow."""
    try:
        document = pdfplumber.open(source)
    except Exception as exc:
        raise ScoreImportError("This file could not be read as a PDF.") from exc

    pages = []
    indices = []
    count = 0
    with document:
        for index, page in enumerate(document.pages):
            words = _read_words(page)
            if not words:
                continue
            replacements = {
                word: _transpose_symbol(word.text, word.chord, semitones, prefer)
                for word in _chord_words(words) if word.chord is not None
            }
            count += len(replacements)
            pages.append(_render_page(page.width, page.height, words, replacements))
            indices.append(index)
    if not count:
        raise ScoreImportError(
            "No chord rows found. Choose a text PDF with chords on separate lines above the lyrics."
        )
    return ChordSheetExport(svg_pages_to_pdf(pages, page_size=None), pages, rasterize_pages(source, indices), count)

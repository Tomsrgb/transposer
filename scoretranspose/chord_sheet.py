"""Import and transpose text-based chord sheets while preserving word positions."""
from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Iterator, List, Match, Optional, Set, Tuple
from xml.etree import ElementTree as XML

import pdfplumber
from pdfplumber.utils import cluster_objects

from .layout import ChordSheetLayout, default_subtitle
from .music import LETTERS, LETTER_PC, chromatic_note_name, validate_capo_fret
from .pdf_import import PdfSource, ScoreImportError
from .preview import rasterize_pages
from .render import svg_pages_to_pdf

_NOTE = r"[A-G](?:#{1,2}|b{1,2})?"
_QUALITY = r"(?:maj|min|dim|aug|sus|add|no|m|M|ø|°|[0-9()+#b−-])*"
_CHORD = re.compile(rf"(?P<root>{_NOTE})(?P<quality>{_QUALITY})(?:/(?P<bass>{_NOTE}))?")
_MARKERS = {"|", "||", "|:", ":|", "N.C."}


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

    @property
    def baseline(self) -> float:
        return self.bottom - self.size * .21

    @property
    def style(self) -> Tuple[str, float, str]:
        return self.font, round(self.size, 1), self.color


@dataclass(frozen=True)
class _RenderedWord:
    text: str
    size: float
    color: str
    capo_suffix: str = ""


def _transpose_symbol(text: str, chord: Match[str], shift: int, prefer: str, *, respell: bool = False) -> str:
    if not shift and not respell:
        return text
    notes = chord["root"] + (chord["bass"] or "")
    use_flats = prefer == "flats" or (prefer == "auto" and "b" in notes)
    use_unicode = "♯" in text or "♭" in text

    def shift_note(note):
        pitch = LETTER_PC[LETTERS.index(note[0])] + note.count("#") - note.count("b")
        shifted = chromatic_note_name(pitch + shift, use_flats)
        return shifted.replace("#", "♯").replace("b", "♭") if use_unicode else shifted

    quality = text[len(chord["root"]):].split("/")[0]
    bass = f"/{shift_note(chord['bass'])}" if chord["bass"] else ""
    return shift_note(chord["root"]) + quality + bass


def _split_at_gutters(words: List[_Word]) -> Iterator[List[_Word]]:
    section: List[_Word] = []
    for word in sorted(words, key=lambda word: word.x):
        if section and word.x - section[-1].right > word.size * 2:
            yield section
            section = []
        section.append(word)
    if section:
        yield section


def _chord_runs(row: List[_Word]) -> Iterator[List[_Word]]:
    """Split mixed rows at gutters so lyrics in another column don't mask a chord row."""
    words = [word for word in row if word.text not in _MARKERS]
    if words and all(word.chord for word in words):
        yield words
        return
    yield from (section for section in _split_at_gutters(words) if all(word.chord for word in section))


def _detect_text(words: List[_Word]) -> Tuple[Set[_Word], Set[_Word]]:
    """Find chords and the lyric words that confirm their position above the text."""
    by_style = defaultdict(list)
    for word in words:
        by_style[word.style].append(word)
    lyrics = [word for word in words if word.chord is None and word.text not in _MARKERS]
    chords = set()
    anchors = set()
    for styled_words in by_style.values():
        for row in cluster_objects(styled_words, lambda word: word.top, tolerance=1):
            for candidates in _chord_runs(row):
                nearby = set()
                for word in candidates:
                    nearest = min(
                        (lyric for lyric in lyrics
                         if word.size * .5 < lyric.top - word.top <= word.size * 2.5
                         and abs(lyric.x - word.x) <= word.size * 4),
                        key=lambda lyric: (lyric.top - word.top, abs(lyric.x - word.x)),
                        default=None,
                    )
                    if nearest is not None:
                        nearby.add(nearest)
                if nearby:
                    anchors.update(nearby)
                    chords.update(candidates)
    return chords, anchors


def _lyric_words(words: List[_Word], chords: Set[_Word], anchors: Set[_Word]) -> Set[_Word]:
    """Include anchored lyric lines and nearby continuations in the same column."""
    text = [word for word in words if word not in chords and word.text not in _MARKERS]
    lines = [
        line for row in cluster_objects(text, lambda word: word.baseline, tolerance=1)
        for line in _split_at_gutters(row)
    ]
    lyric_styles = {word.style for word in anchors}
    lyric_lines = [line for line in lines if anchors.intersection(line)]
    continuations = [
        line for line in lines
        if not anchors.intersection(line) and any(word.style in lyric_styles for word in line)
    ]
    # A lyric line without chords can continue a nearby line. Follow consecutive lines down the page.
    for line in continuations:
        start = line[0]
        if any(
            1 < start.baseline - previous[0].baseline <= start.size * 2
            and start.x < previous[-1].right and previous[0].x < line[-1].right
            for previous in lyric_lines
        ):
            lyric_lines.append(line)
    return {word for line in lyric_lines for word in line}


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


def _baselines(words: Dict[_Word, _RenderedWord]) -> Dict[_Word, float]:
    """Move rows down where larger text needs clearance within the same column."""
    if all(rendered.size <= word.size for word, rendered in words.items()):
        return {word: word.baseline for word in words}
    positions: Dict[_Word, float] = {}
    for row in cluster_objects(words, lambda word: word.baseline, tolerance=1):
        offset = 0.0
        for word in row:
            size = words[word].size
            for previous, baseline in positions.items():
                if word.x >= previous.right or previous.x >= word.right:
                    continue
                previous_size = words[previous].size
                if size <= word.size and previous_size <= previous.size and baseline == previous.baseline:
                    continue
                clearance = baseline + previous_size * .21 + size * .79 + 1
                offset = max(offset, clearance - word.baseline)
        positions.update((word, word.baseline + offset) for word in row)
    return positions


def _render_page(width: float, height: float, words: Dict[_Word, _RenderedWord], *,
                 subtitle: str, capo_fret: int, capo_color: Optional[str]) -> str:
    import cairocffi as cairo

    context = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
    baselines = _baselines(words)
    bottom_margin = max(0, height - max(word.bottom for word in words))
    first_shape = next((rendered for rendered in words.values() if rendered.capo_suffix), None)
    labels = [(subtitle, "#000000")] if subtitle else []
    if first_shape is not None:
        labels.append((f"Guitar capo {capo_fret}", capo_color or first_shape.color))
    family = "Liberation Sans"
    label_size = 11
    label_y = 17
    label_step = 15
    top_offset = 0
    if labels:
        top = min(baselines[word] - rendered.size * .79 for word, rendered in words.items())
        header_bottom = label_y + (len(labels) - 1) * label_step + 8
        top_offset = max(0, header_bottom - top)
    height = max(height, max(baselines[word] + rendered.size * .21 for word, rendered in words.items())
                 + bottom_margin + top_offset)
    svg = XML.Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": f"{width}pt", "height": f"{height}pt",
        "viewBox": f"0 0 {width} {height}",
    })
    XML.SubElement(svg, "rect", {"width": "100%", "height": "100%", "fill": "white"})
    if labels:
        context.select_font_face(family, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_BOLD)
        context.set_font_size(label_size)
        label_width = max(context.text_extents(text)[4] for text, _ in labels)
        label_x = max(0, min(min(word.x for word in words), width - label_width - 8))
        for index, (text, color) in enumerate(labels):
            XML.SubElement(svg, "text", {
                "x": f"{label_x:g}", "y": str(label_y + index * label_step),
                "font-size": str(label_size), "font-family": family, "font-weight": "bold", "fill": color,
            }).text = text
    for word, rendered in words.items():
        x = word.x
        size = rendered.size
        baseline = baselines[word] + top_offset
        font = word.font.lower()
        bold = "bold" in font
        italic = "italic" in font or "oblique" in font
        weight = "bold" if bold else "normal"
        slant = "italic" if italic else "normal"
        combined = rendered.text + rendered.capo_suffix
        attributes = {
            "x": f"{x:g}", "y": f"{baseline:g}", "font-size": f"{size:g}",
            "font-family": family, "font-weight": weight, "font-style": slant,
            "fill": rendered.color,
        }
        if combined != word.text or size != word.size:
            # Fit resized text to its source anchor without covering the next word.
            context.select_font_face(
                family, cairo.FONT_SLANT_ITALIC if italic else cairo.FONT_SLANT_NORMAL,
                cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL,
            )
            context.set_font_size(size)
            advance = context.text_extents(combined)[4]
            gap = max(2, size * .22) if size != word.size else 2
            right = min(
                (other.x - gap for other in words if other.x > x and abs(other.top - word.top) <= 2),
                default=width - 8,
            )
            fit_to_gap = size != word.size or bool(rendered.capo_suffix)
            available = max(1, right - x) if fit_to_gap else max(word.right, right) - x
            if advance > available:
                attributes["transform"] = f"translate({x:g},0) scale({available / advance:g},1)"
                attributes["x"] = "0"
        element = XML.SubElement(svg, "text", attributes)
        if rendered.capo_suffix and capo_color:
            element.text = rendered.text
            XML.SubElement(element, "tspan", {"fill": capo_color}).text = rendered.capo_suffix
        else:
            element.text = combined
    return XML.tostring(svg, encoding="unicode")


def convert_chord_sheet(source: PdfSource, semitones: int, prefer: str = "auto",
                        layout: ChordSheetLayout = ChordSheetLayout(), *,
                        capo_fret: int = 0, capo_prefer: Optional[str] = None) -> ChordSheetExport:
    """Read positioned text and return a PDF and previews for the chord-sheet workflow."""
    validate_capo_fret(capo_fret)
    try:
        document = pdfplumber.open(source)
    except Exception as exc:
        raise ScoreImportError("This file could not be read as a PDF.") from exc

    pages = []
    indices = []
    count = 0
    subtitle = default_subtitle(semitones)
    capo_shift = semitones - capo_fret % 12
    capo_spelling = capo_prefer or prefer
    respell_capo = capo_prefer in ("sharps", "flats")
    with document:
        for index, page in enumerate(document.pages):
            words = _read_words(page)
            if not words:
                continue
            chords, anchors = _detect_text(words)
            lyrics = _lyric_words(words, chords, anchors) if layout.lyric_color or layout.lyric_size else set()
            rendered = {}
            for word in words:
                if word in chords and word.chord is not None:
                    text = _transpose_symbol(word.text, word.chord, semitones, prefer)
                    capo_suffix = ""
                    if capo_fret:
                        shape = _transpose_symbol(word.text, word.chord, capo_shift, capo_spelling, respell=respell_capo)
                        capo_suffix = f" ({shape})"
                    rendered[word] = _RenderedWord(
                        text, layout.chord_size or word.size, layout.chord_color or word.color, capo_suffix,
                    )
                    count += 1
                elif word in lyrics:
                    rendered[word] = _RenderedWord(
                        word.text, layout.lyric_size or word.size, layout.lyric_color or word.color,
                    )
                else:
                    rendered[word] = _RenderedWord(word.text, word.size, word.color)
            pages.append(_render_page(page.width, page.height, rendered, subtitle=subtitle,
                                      capo_fret=capo_fret, capo_color=layout.capo_chord_color))
            indices.append(index)
    if not count:
        raise ScoreImportError(
            "No chord rows found. Choose a text PDF with chords on separate lines above the lyrics."
        )
    return ChordSheetExport(svg_pages_to_pdf(pages, page_size=None), pages, rasterize_pages(source, indices), count)

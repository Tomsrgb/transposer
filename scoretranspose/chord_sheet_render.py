"""Render the same positioned chart as an SVG or an editable Word document."""
from __future__ import annotations

from dataclasses import dataclass, replace
from io import BytesIO
from typing import Iterator, List, Optional, Sequence, Tuple
from xml.etree import ElementTree as XML

from pdfplumber.utils import cluster_objects

SVG_FONT = "Liberation Sans"


@dataclass(frozen=True)
class TextRun:
    text: str
    color: str


@dataclass(frozen=True)
class PlacedText:
    x: float
    y: float
    size: float
    advance: float
    runs: Tuple[TextRun, ...]
    bold: bool = False
    italic: bool = False
    horizontal_scale: float = 1
    source_right: Optional[float] = None
    is_chord: bool = False

    @property
    def right(self) -> float:
        return self.x + self.advance if self.source_right is None else self.source_right


@dataclass(frozen=True)
class ChordSheetPage:
    width: float
    height: float
    words: Sequence[PlacedText]
    heading_count: int = 0


def render_svg(page: ChordSheetPage) -> str:
    width, height = page.width, page.height
    svg = XML.Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": f"{width}pt", "height": f"{height}pt",
        "viewBox": f"0 0 {width} {height}",
    })
    XML.SubElement(svg, "rect", {"width": "100%", "height": "100%", "fill": "white"})
    for word in page.words:
        attributes = {
            "x": f"{word.x:g}", "y": f"{word.y:g}", "font-size": f"{word.size:g}",
            "font-family": SVG_FONT, "font-weight": "bold" if word.bold else "normal",
            "font-style": "italic" if word.italic else "normal", "fill": word.runs[0].color,
        }
        if word.horizontal_scale != 1:
            attributes["transform"] = f"translate({word.x:g},0) scale({word.horizontal_scale:g},1)"
            attributes["x"] = "0"
        element = XML.SubElement(svg, "text", attributes)
        element.text = word.runs[0].text
        for run in word.runs[1:]:
            XML.SubElement(element, "tspan", {"fill": run.color}).text = run.text
    return XML.tostring(svg, encoding="unicode")


_COLUMN_GUTTER = 18  # points of clear space between columns


def _wide_gaps(words: Sequence[PlacedText]) -> Iterator[Tuple[float, float]]:
    right_edge = 0.0
    for index, word in enumerate(sorted(words, key=lambda word: word.x)):
        if index and word.x - right_edge >= _COLUMN_GUTTER:
            yield right_edge, word.x
        right_edge = max(right_edge, word.right)


def _column_break(rows: Sequence[Sequence[PlacedText]]) -> Optional[float]:
    # Lyrics give better evidence for columns than the wide gaps between chord symbols.
    first_chord = next((i for i, row in enumerate(rows) if any(word.is_chord for word in row)), 0)
    body = rows[first_chord:]
    prose_rows = [[word for word in row if not word.is_chord] for row in body]
    candidates = [(end - start, (start + end) / 2)
                  for start, end in _wide_gaps([word for row in prose_rows for word in row])]
    for _, cut in sorted(candidates, reverse=True):
        left = [row for row in body if any(word.x < cut and not word.is_chord for word in row)]
        right = [row for row in body if any(word.x >= cut and not word.is_chord for word in row)]
        left_chord = any(word.x < cut and word.is_chord for row in body for word in row)
        right_chord = any(word.x >= cut and word.is_chord for row in body for word in row)
        if (len(left) > 1 or left_chord) and (len(right) > 1 or right_chord):
            return cut

    # A full-width line can cross the gutter. Look for a shared gap in the other lyric rows.
    half_gutter = _COLUMN_GUTTER / 2
    gaps = [(start + half_gutter, end - half_gutter)
            for row in prose_rows for start, end in _wide_gaps(row)]
    candidate_cuts = {cut for start, end in gaps for cut in (start, (start + end) / 2, end)}
    support, cut = max(((sum(start <= x <= end for start, end in gaps), x) for x in candidate_cuts),
                       default=(0, 0))
    return cut if support >= 2 else None


def _column_blocks(rows: Sequence[List[PlacedText]], cut: float) -> Iterator[Tuple[List[List[PlacedText]], bool]]:
    left, right = [], []
    for row in rows:
        left_words = [word for word in row if word.x < cut]
        right_words = [word for word in row if word.x >= cut]
        # A title or other line running across the gutter belongs on its own.
        left_edge = max((word.right for word in left_words), default=0)
        right_edge = min((word.x for word in right_words), default=float("inf"))
        if left_words and not any(word.is_chord for word in row) and (
            left_edge > cut or right_edge - left_edge < _COLUMN_GUTTER
        ):
            if left:
                yield left, False
            if right:
                yield right, True
            yield [row], False
            left, right = [], []
        else:
            if left_words:
                left.append(left_words)
            if right_words:
                right.append(right_words)
    if left:
        yield left, False
    if right:
        yield right, True


def _docx_rows(page: ChordSheetPage) -> Iterator[List[PlacedText]]:
    yield from [[word] for word in page.words[:page.heading_count]]
    rows = cluster_objects(page.words[page.heading_count:], lambda word: word.y, tolerance=1)
    cut = _column_break(rows)
    if cut is None:
        yield from rows
        return

    left_margin = min(word.x for row in rows for word in row)
    previous_row: List[PlacedText] = []
    for block, is_right in _column_blocks(rows, cut):
        dx = left_margin - min(word.x for row in block for word in row) if is_right else 0
        dy = 0.0
        if previous_row:
            line_gap = 1.8 * max(word.size for word in (*previous_row, *block[0]))
            dy = max(word.y for word in previous_row) + line_gap - min(word.y for word in block[0])
        for row in block:
            previous_row = [replace(word, x=word.x + dx, y=word.y + dy) for word in row]
            yield previous_row


def render_docx(pages: Sequence[ChordSheetPage], *, flatten_columns: bool = True) -> bytes:
    """Write one column of editable chord and lyric lines."""
    from docx import Document
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    from docx.shared import Pt, RGBColor

    document = Document()
    section = document.sections[0]
    width = max(page.width for page in pages)
    height = max(page.height for page in pages)
    # Word limits page dimensions to 22 inches.
    scale = min(1, (22 * 72) / max(width, height))
    section.page_width, section.page_height = Pt(width * scale), Pt(height * scale)
    section.left_margin = section.right_margin = section.top_margin = section.bottom_margin = Pt(0)
    document.styles["Normal"].font.name = "Arial"

    for page_index, page in enumerate(pages):
        previous_bottom = 0.0
        rows = _docx_rows(page) if flatten_columns else cluster_objects(page.words, lambda word: word.y, tolerance=1)
        for row_index, row in enumerate(rows):
            paragraph = document.add_paragraph()
            formatting = paragraph.paragraph_format
            formatting.page_break_before = page_index > 0 and row_index == 0
            if any(word.is_chord for word in row):
                formatting.keep_with_next = True
            formatting.space_after = Pt(0)
            line_height = max(word.size for word in row) * 1.1 * scale
            top = min(word.y for word in row) * scale - line_height * .8
            formatting.line_spacing = Pt(line_height)
            formatting.space_before = Pt(max(0, top - previous_bottom))
            previous_bottom = max(top, previous_bottom) + line_height
            paragraph_end = 0.0
            for word_index, word in enumerate(sorted(row, key=lambda word: word.x)):
                gap = word.x - paragraph_end
                if gap > (word.size * .35 if word_index else .05):
                    formatting.tab_stops.add_tab_stop(Pt(word.x * scale))
                    paragraph.add_run("\t")
                elif word_index:
                    paragraph.add_run(" ")
                for part in word.runs:
                    run = paragraph.add_run(part.text)
                    run.bold, run.italic = word.bold, word.italic
                    run.font.size = Pt(max(1, word.size * scale))
                    run.font.color.rgb = RGBColor.from_string(part.color.removeprefix("#").upper())
                    if word.horizontal_scale < 1:
                        # Keep longer capo symbols within their source spacing in Word.
                        spacing = OxmlElement("w:w")
                        spacing.set(qn("w:val"), str(max(1, round(word.horizontal_scale * 100))))
                        run._element.get_or_add_rPr().insert_element_before(spacing, "w:sz")
                paragraph_end = word.x + word.advance

    output = BytesIO()
    document.save(output)
    return output.getvalue()

"""Build an editable chord-and-lyrics document from the transposed score."""
from __future__ import annotations

import sys
from collections import defaultdict
from dataclasses import replace
from itertools import groupby
from typing import Dict, Iterator, List, Optional, Sequence, Tuple

try:
    import cairocffi as cairo
except OSError as exc:
    if sys.platform == "win32":
        raise RuntimeError(
            "Cairo could not be loaded. Install 64-bit Cairo with MSYS2 UCRT64 and set "
            "CAIROCFFI_DLL_DIRECTORIES to its ucrt64\\bin directory before running Score Transposer. "
            "See the Windows setup in README.md."
        ) from exc
    raise

from .chord_sheet_render import SVG_FONT, ChordSheetPage, PlacedText, TextRun, render_docx
from .layout import LayoutOptions
from .model import Chord, Lyric, Measure, Score
from .music import format_chord, staff_capo_transposer

_PAGE_WIDTH, _PAGE_HEIGHT = 595, 842
_MARGIN = 36
_BODY_SIZE = 12
_BLACK = "#000000"
_Onset = Tuple[int, int]  # measure index within the system, then divisions from its start


def _lyric_words(syllables: Dict[_Onset, Lyric]) -> Iterator[Tuple[_Onset, str]]:
    """Join linked syllables into editable words anchored at their first onset."""
    start = None
    text = ""
    for onset, lyric in sorted(syllables.items()):
        if start is not None and lyric.syllabic in ("single", "begin"):
            yield start, text
            start, text = None, ""
        if start is None:
            start = onset
        text += lyric.text
        if lyric.syllabic in ("single", "end"):
            yield start, text
            start, text = None, ""
    if start is not None:
        yield start, text


def _system_text(measures: Sequence[Measure], *, capo_fret: int, prefer: int,
                 capo_prefer: Optional[int], chord_color: str,
                 capo_color: str) -> Dict[_Onset, Dict[int, Tuple[TextRun, ...]]]:
    chords: Dict[_Onset, Dict[Chord, Optional[Chord]]] = defaultdict(dict)
    lyrics: Dict[Tuple[int, int], Dict[_Onset, Lyric]] = defaultdict(dict)
    for index, measure in enumerate(measures):
        capo = staff_capo_transposer(measure.key_fifths, capo_fret, prefer, capo_prefer)
        for change in measure.chord_changes:
            chords[index, change.offset][change.chord] = capo(change.chord) if capo else None
        for staff, events in enumerate(measure.staves):
            offset = 0
            for event in events:
                for chord in event.chords:
                    chords[index, offset][chord] = capo(chord) if capo else None
                for verse, lyric in event.lyrics.items():
                    lyrics[staff, verse][index, offset] = lyric
                offset += event.duration

    text: Dict[_Onset, Dict[int, Tuple[TextRun, ...]]] = defaultdict(dict)
    for onset, changes in chords.items():
        runs = []
        for chord, shape in changes.items():
            if runs:
                runs.append(TextRun(" · ", chord_color))
            runs.append(TextRun(format_chord(chord), chord_color))
            if shape is not None:
                runs.append(TextRun(f" ({format_chord(shape)})", capo_color))
        text[onset][0] = tuple(runs)
    seen = set()
    for row, lane in enumerate(sorted(lyrics), start=1):
        words = tuple(_lyric_words(lyrics[lane]))
        if words in seen:
            continue
        seen.add(words)
        for onset, word in words:
            text[onset][row] = (TextRun(word, _BLACK),)
    return text


def _chart_lines(
    context: cairo.Context, text: Dict[_Onset, Dict[int, Tuple[TextRun, ...]]],
) -> Iterator[Dict[int, List[PlacedText]]]:
    """Align simultaneous entries and wrap the chord and lyric rows together."""
    lines: Dict[int, List[PlacedText]] = defaultdict(list)
    x = _MARGIN
    for onset in sorted(text):
        entries = []
        for row, runs in text[onset].items():
            context.select_font_face(SVG_FONT, cairo.FONT_SLANT_NORMAL,
                                     cairo.FONT_WEIGHT_BOLD if row == 0 else cairo.FONT_WEIGHT_NORMAL)
            context.set_font_size(_BODY_SIZE)
            advance = context.text_extents("".join(run.text for run in runs))[4]
            entries.append((row, runs, advance))
        for row, _, _ in entries:
            if lines.get(row):
                previous = lines[row][-1]
                x = max(x, previous.x + previous.advance + (8 if row == 0 else 4))
        if lines and x + max(advance for _, _, advance in entries) > _PAGE_WIDTH - _MARGIN:
            yield lines
            lines = defaultdict(list)
            x = _MARGIN
        for row, runs, advance in entries:
            available = _PAGE_WIDTH - _MARGIN - x
            scale = available / advance if advance > available else 1
            lines[row].append(PlacedText(x, 0, _BODY_SIZE, advance * scale, runs,
                                         bold=row == 0, horizontal_scale=scale, is_chord=row == 0))
    if lines:
        yield lines


def render_staff_docx(score: Score, layout: LayoutOptions, *, capo_fret: int,
                      prefer: int, capo_prefer: Optional[int]) -> Optional[bytes]:
    chord_color = layout.chord_color or _BLACK
    capo_color = layout.capo_chord_color or chord_color
    context = cairo.Context(cairo.ImageSurface(cairo.FORMAT_ARGB32, 1, 1))
    headings = [(score.title, layout.title_size or 22, _BLACK),
                (score.subtitle, layout.subtitle_size, _BLACK)]
    if capo_fret:
        headings.append((f"Guitar capo {capo_fret}", layout.subtitle_size, capo_color))

    placed = []
    y = _MARGIN
    for text, size, color in headings:
        if text:
            placed.append(PlacedText(_MARGIN, y, size, 0, (TextRun(text, color),), bold=True))
            y += size + 4

    heading_count = len(placed)
    if heading_count:
        y += 8
    for _, measures in groupby(score.measures, key=lambda measure: measure.system):
        text = _system_text(list(measures), capo_fret=capo_fret, prefer=prefer, capo_prefer=capo_prefer,
                            chord_color=chord_color, capo_color=capo_color)
        for lines in _chart_lines(context, text):
            for row in sorted(lines):
                placed.extend(replace(word, y=y) for word in lines[row])
                y += 15
            y += 9

    if len(placed) == heading_count:
        return None
    return render_docx([ChordSheetPage(_PAGE_WIDTH, _PAGE_HEIGHT, placed)], flatten_columns=False)

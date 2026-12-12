"""Import a MuseScore-exported *vector* PDF into a `Score`.

MuseScore draws notes as music-font glyphs at exact coordinates, so no image recognition is
needed: staff lines, bar lines, stems, beams and glyphs are read from the PDF drawing commands.
This is the only module that knows about the PDF; its output is the plain `Score` model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import BinaryIO, Dict, Iterator, List, Optional, Set, Tuple, Union

import pdfplumber
from pdfplumber.utils import extract_words

from .diagnostics import Diagnostic
from .model import Chord, ChordChange, Event, Lyric, Measure, Pitch, Score, StaffMark
from .music import key_alter, parse_chord

PdfSource = Union[str, BinaryIO]

# --- MuseScore (MScoreRegular) glyph codes -------------------------------------------------
NOTEHEADS = {"\ue12d": 8, "\ue12c": 16, "\ue12b": 32}
RESTS = {"\ue109": 4, "\ue107": 8}
CLEFS = {"\ue19e": "G", "\ue19c": "F"}
ACCIDENTALS = {"\ue10e": 1, "\ue113": 0, "\ue114": -1}
AUG_DOT, REPEAT_DOTS = "\ue127", "\ue043"
FLAGS = {"\ue190", "\ue194"}
RHYTHMIC_GLYPHS = NOTEHEADS.keys() | RESTS.keys()

# PDF Architect omitted the "ti" ligature from the Unicode maps of these embedded subsets.
_UNMAPPED_LIGATURES = {
    ("QKBAAA+CalibriLightRegular", "(cid:66)"): "ti",
    ("QFBAAA+CalibriLightRegular", "(cid:38)"): "ti",
}


class ScoreImportError(ValueError):
    """The PDF could not be imported (message is user-facing)."""

    def __init__(self, message: str, *, code: Optional[str] = None, **values: Union[str, int, None]):
        super().__init__(message)
        self.diagnostic = Diagnostic(code, message, values) if code else None


# ===========================================================================================
# Reading the page
# ===========================================================================================
@dataclass
class _Staff:
    top: float
    bottom: float
    left: float
    right: float
    clef: str
    clef_right: float
    glyphs: List[dict] = field(default_factory=list)

    @property
    def space(self) -> float:
        return (self.bottom - self.top) / 4

    def distance(self, y: float) -> float:
        return abs(y - (self.top + self.bottom) / 2)


@dataclass
class _Page:
    glyphs: List[dict]
    systems: List[List[_Staff]]
    vlines: List[dict]
    stems: List[dict]
    beams: List[dict]
    arcs: List[Tuple[Tuple[float, float], Tuple[float, float]]]
    words: List[dict]
    hyphens: List[dict]
    header_words: List[dict]
    text_boxes: List[dict]


def _read_systems(glyphs: List[dict], lines: List[dict], vlines: List[dict]) -> List[List[_Staff]]:
    rows: Dict[float, List[dict]] = {}
    for line in lines:
        rows.setdefault(round(line["top"], 2), []).append(line)
    staves = []
    for glyph in sorted((g for g in glyphs if g["text"] in CLEFS), key=lambda g: g["y"]):
        y, x = glyph["y"], glyph["x0"]
        clef = CLEFS[glyph["text"]]
        anchor = 3 if clef == "G" else 1
        nearby = {row: segments for row, segments in rows.items()
                  if abs(row - y) < 26 and any(l["x0"] <= x <= l["x1"] for l in segments)}
        anchors = [row for row in nearby if abs(row - y) < .3]
        for line in anchors:
            spacing = sorted(row - line for row in nearby if 2 < row - line < 8)
            for space in spacing:
                top = line - anchor * space
                expected = [top + i * space for i in range(5)]
                if all(any(abs(row - target) < .2 for row in nearby) for target in expected):
                    segments = [l for row, items in rows.items() if abs(row - top) < .2 for l in items]
                    staves.append(_Staff(top, expected[-1], min(l["x0"] for l in segments),
                                         max(l["x1"] for l in segments), clef, glyph["x1"]))
                    break
            else:
                continue
            break
    systems: List[List[_Staff]] = []
    for staff in staves:
        if systems:
            first = systems[-1][0]
            connected = any(abs(l["x0"] - first.left) < 1
                            and abs(l["top"] - first.top) < 1
                            and l["bottom"] >= staff.bottom - 1 for l in vlines)
            if connected:
                systems[-1].append(staff)
                continue
        systems.append([staff])
    return systems


def _read_page(page) -> _Page:
    text_page = page.filter(lambda o: "MScore" not in o.get("fontname", "")).dedupe_chars()
    chars = [dict(c, text=_UNMAPPED_LIGATURES.get((c["fontname"], c["text"]), c["text"]))
             for c in text_page.chars]
    glyphs = [dict(c, y=page.height - c["matrix"][5])
              for c in page.chars if "MScore" in c["fontname"]]
    lines = [l for l in page.lines if l["height"] < .1]
    vlines = [l for l in page.lines if l["width"] < .1]
    systems = _read_systems(glyphs, [l for l in lines if l["width"] > 24], vlines)
    if not systems:
        raise ScoreImportError(
            f"No supported music staves found on page {page.page_number}. "
            "Choose a vector PDF exported from MuseScore.",
            code="no_supported_staves", page=page.page_number,
        )
    staves = [staff for system in systems for staff in system]
    for glyph in glyphs:
        staff = min(staves, key=lambda staff: staff.distance(glyph["y"]))
        if staff.left <= glyph["x0"] <= staff.right and staff.distance(glyph["y"]) < 5 * staff.space:
            staff.glyphs.append(glyph)
    return _Page(
        glyphs=glyphs,
        systems=systems,
        vlines=vlines,
        stems=[l for l in vlines if l.get("linewidth", 1) < .7 and l["height"] > 8],
        beams=[shape for shape in page.rects + page.curves
               if shape["fill"] and 1 < shape["height"] < 12 and shape["width"] > 3
               and all(command[0] in {"m", "l", "h"} for command in shape["path"])],
        arcs=[(path[0][1], path[1][-1]) for curve in page.curves if curve["fill"]
              for path in [curve["path"]] if len(path) == 4 and
              [part[0] for part in path] == ["m", "c", "c", "h"]],
        words=extract_words(chars, x_tolerance=1.5),
        hyphens=[l for l in lines if 2 < l["width"] < 5.5],
        header_words=text_page.extract_words(),
        text_boxes=[shape for shape in page.rects + page.curves if shape["stroke"] and not shape["fill"]
                    and 8 < shape["width"] < 24 and 8 < shape["height"] < 28],
    )


# ===========================================================================================
# One system (= one line of music) at a time
# ===========================================================================================
@dataclass
class _Raw:
    """A note or rest as found on the page, before it becomes a model Event."""
    x: float
    base: int                       # note value (model units)
    is_rest: bool = False
    dotted: bool = False
    letter: int = 0
    octave: int = 4
    y: float = 0.0
    right: float = 0.0
    alter: int = 0
    tie_start: bool = False
    tie_stop: bool = False
    shapes: List[int] = field(default_factory=list)  # ids of the beams touching its stem
    chords: List[Chord] = field(default_factory=list)
    lyrics: Dict[int, Lyric] = field(default_factory=dict)

    @property
    def duration(self) -> int:
        return self.base * 3 // 2 if self.dotted else self.base


@dataclass
class _Span:
    lo: float
    hi: float
    repeat_start: bool
    repeat_end: bool


def _repeat_dots(pg: _Page, staff: _Staff) -> List[dict]:
    middle = (staff.top + staff.bottom) / 2
    upper = [g for g in pg.glyphs if g["text"] == AUG_DOT
             and abs(g["y"] - middle + staff.space / 2) < .2]
    lower = [g for g in pg.glyphs if g["text"] == AUG_DOT
             and abs(g["y"] - middle - staff.space / 2) < .2]
    return [g for g in upper + lower if any(
        other is not g and abs(other["x0"] - g["x0"]) < .1
        and abs(abs(other["y"] - g["y"]) - staff.space) < .2
        for other in upper + lower)]


def _bar_spans(pg: _Page, staff: _Staff) -> List[_Span]:
    """Read measure boundaries shared by the staves in a system."""
    lines = sorted(l["x0"] for l in pg.vlines
                   if abs(l["top"] - staff.top) < .7 and l["bottom"] >= staff.bottom - .7
                   and l["x0"] > staff.left + 1)
    clusters: List[List[float]] = []
    for x in lines:
        if clusters and x - clusters[-1][-1] < 8:
            clusters[-1].append(x)
        else:
            clusters.append([x])
    dots = [g["x0"] for g in pg.glyphs
            if g["text"] == REPEAT_DOTS and staff.distance(g["y"]) < staff.space]
    dots += [g["x0"] for g in _repeat_dots(pg, staff)]
    spans, start, pending_open = [], staff.left, False
    for cluster in clusters:
        lo, hi = cluster[0], cluster[-1]
        closes = any(lo - 16 < d < lo for d in dots)
        opens = any(hi < d < hi + 16 for d in dots)
        at_start = not spans and opens and not any(
            g["text"] in RHYTHMIC_GLYPHS and staff.left < g["x0"] < lo
            and staff.distance(g["y"]) < 4 * staff.space for g in pg.glyphs)
        if lo > staff.clef_right and not at_start:
            spans.append(_Span(start, lo, pending_open, closes))
        start, pending_open = hi, opens
    if staff.right - start > 8:
        spans.append(_Span(start, staff.right, pending_open, False))
    return spans


def _find_stem(pg: _Page, note: dict, space: float):
    x, y = note["x0"], note["y"]
    for stem in pg.stems:
        down = abs(stem["x0"] - x) < 1
        up = abs(stem["x0"] - note["x1"]) < 1
        if (down and abs(stem["top"] - y) < space / 2
                or up and abs(stem["bottom"] - y) < space / 2):
            return stem, down
    return None, False


def _beam_distance(beam: dict, x: float, y: float) -> float:
    if not beam["x0"] - .5 <= x <= beam["x1"] + .5:
        return float("inf")
    # Use the edges at the stem's x, including when the beam slopes.
    intersections = [y0 + (y1 - y0) * (x - x0) / (x1 - x0)
                     for (x0, y0), (x1, y1) in zip(beam["pts"], beam["pts"][1:])
                     if x0 != x1 and min(x0, x1) - .5 <= x <= max(x0, x1) + .5]
    if not intersections:
        return float("inf")
    return max(0, min(intersections) - y, y - max(intersections))


def _collect_raw(pg: _Page, staff: _Staff, glyphs: List[dict]) -> List[_Raw]:
    flags = [g for g in glyphs if g["text"] in FLAGS]
    repeat_dots = _repeat_dots(pg, staff)
    dots = [g for g in glyphs if g["text"] == AUG_DOT and g not in repeat_dots]
    notes = sorted([g for g in glyphs if g["text"] in RHYTHMIC_GLYPHS],
                   key=lambda g: g["x0"])
    raws = []
    bottom_pitch = 30 if staff.clef == "G" else 18  # E4 or G2, in diatonic steps
    for index, g in enumerate(notes):
        x, y = g["x0"], g["y"]
        next_x = notes[index + 1]["x0"] if index + 1 < len(notes) else staff.right
        dotted = any(x + 2 < d["x0"] < min(x + 14, next_x)
                     and abs(d["y"] - y) < .6 * staff.space for d in dots)
        if g["text"] in RESTS:
            raws.append(_Raw(x=x, base=RESTS[g["text"]], is_rest=True, dotted=dotted))
            continue
        base = NOTEHEADS[g["text"]]
        shapes = []
        if base == 8:
            stem, down = _find_stem(pg, g, staff.space)
            if stem:
                tip = stem["bottom"] if down else stem["top"]
                distances = sorted((_beam_distance(b, stem["x0"], tip), i)
                                   for i, b in enumerate(pg.beams))
                shapes = [i for distance, i in distances if distance <= staff.space * .85][:2]
                flagged = any(abs(f["x0"] - stem["x0"]) < 1
                              and abs(f["y"] - tip) < 1 for f in flags)
                base = 8 // 2 ** (len(shapes) or int(flagged))
        octave, letter = divmod(bottom_pitch + round((staff.bottom - y) * 2 / staff.space), 7)
        raws.append(_Raw(x=x, base=base, dotted=dotted, letter=letter,
                         octave=octave, y=y, right=g["x1"], shapes=shapes))
    return raws


def _resolve_accidentals(bar: List[_Raw], fifths: int, accidentals: List[dict]) -> None:
    state: Dict[Tuple[int, int], int] = {}
    for note in (r for r in bar if not r.is_rest):
        for glyph in accidentals:
            if 2 < note.x - glyph["x0"] < 12 and abs(glyph["y"] - note.y) < 1.2:
                state[(note.letter, note.octave)] = ACCIDENTALS[glyph["text"]]
        note.alter = state.get((note.letter, note.octave), key_alter(note.letter, fifths))


def _attach_ties(pg: _Page, notes: List[_Raw], space: float) -> None:
    for left, right in zip(notes, notes[1:]):
        if left.is_rest or right.is_rest or (left.letter, left.octave) != (right.letter, right.octave):
            continue
        if any(abs(x0 - left.right) < space and abs(x1 - right.x) < space / 2
               and abs(y0 - left.y) < space and abs(y1 - right.y) < space
               for (x0, y0), (x1, y1) in pg.arcs):
            right.alter = left.alter
            left.tie_start = right.tie_stop = True


def _chord_words(pg: _Page, staff: _Staff, multi_staff: bool) -> Iterator[Tuple[dict, Chord]]:
    max_gap = 3.5 * staff.space if multi_staff else 30
    for w in pg.words:
        if 0 < staff.top - w["bottom"] < max_gap:
            chord = parse_chord(w["text"])
            if chord:
                yield w, chord


def _read_chord_changes(span: _Span, bars: List[List[_Raw]],
                        chord_words: List[List[Tuple[dict, Chord]]]) -> Tuple[ChordChange, ...]:
    onsets = []
    for bar in bars:
        offset = 0
        for note in bar:
            onsets.append((note.x, offset))
            offset += note.duration
    changes = []
    for staff, words in enumerate(chord_words, start=1):
        for word, chord in words:
            x = word["x0"]
            if span.lo < x + 3 < span.hi and onsets:
                _, offset = min(onsets, key=lambda onset: abs(onset[0] - x))
                changes.append(ChordChange(staff, offset, chord))
    return tuple(sorted(changes, key=lambda change: change.offset))


def _align(syllable_x: List[float], note_x: List[float]) -> List[int]:
    """Monotonic one-to-one assignment of syllables to notes minimising the total distance.
    Returns, per syllable, the index of its note (or None)."""
    s, h, inf = len(syllable_x), len(note_x), 1e18
    dp = [[0.0] * (h + 1)] + [[inf] * (h + 1) for _ in range(s)]
    for i in range(1, s + 1):
        for j in range(1, h + 1):
            dp[i][j] = min(dp[i][j - 1], dp[i - 1][j - 1] + abs(syllable_x[i - 1] - note_x[j - 1]))
    result, j = [None] * s, h
    for i in range(s, 0, -1):
        while j > 0 and dp[i][j] == dp[i][j - 1]:
            j -= 1
        if j == 0 or dp[i][j] >= inf:
            break
        result[i - 1], j = j - 1, j - 1
    return result


def _attach_lyrics(pg: _Page, staff: _Staff, notes: List[_Raw], chord_word_ids: Set[int]) -> None:
    rows: Dict[int, List[dict]] = {}
    left = min((n.x for n in notes), default=staff.right) - 4
    for w in pg.words:
        if (staff.bottom + 6 < w["top"] < staff.bottom + 27
                and w["x1"] > left
                and id(w) not in chord_word_ids
                and not w["text"].isdigit()):
            rows.setdefault(round(w["top"]), []).append(w)
    for verse, (_, row) in enumerate(sorted(rows.items()), start=1):
        row.sort(key=lambda w: w["x0"])
        hy = [h for h in pg.hyphens if abs(h["top"] - (row[0]["top"] + 6)) < 3]
        linked = [any(row[i]["x1"] - 1.5 <= h["x0"] and h["x1"] <= row[i + 1]["x0"] + 1.5 for h in hy)
                  for i in range(len(row) - 1)]
        targets = _align([(w["x0"] + w["x1"]) / 2 for w in row], [n.x + 3.1 for n in notes])
        for i, (word, j) in enumerate(zip(row, targets)):
            if j is None or abs((word["x0"] + word["x1"]) / 2 - (notes[j].x + 3.1)) > 2.5 * staff.space:
                continue
            after, before = i < len(linked) and linked[i], i > 0 and linked[i - 1]
            kind = "middle" if before and after else "begin" if after else "end" if before else "single"
            notes[j].lyrics[verse] = Lyric(word["text"], kind)


def _beam_markers(bar: List[_Raw]) -> List[Tuple[Tuple[int, str], ...]]:
    """MusicXML-style beam markers per event, from which beam shapes each stem touches."""
    def linked(a, b, level):
        return (a is not None and b is not None and not a.is_rest and not b.is_rest
                and len(a.shapes) >= level and len(b.shapes) >= level
                and a.shapes[level - 1] == b.shapes[level - 1])

    out = []
    for i, r in enumerate(bar):
        prev = bar[i - 1] if i > 0 else None
        nxt = bar[i + 1] if i + 1 < len(bar) else None
        markers = []
        if r.base < 8 and not r.is_rest:
            for level in range(1, len(r.shapes) + 1):
                p, n = linked(prev, r, level), linked(r, nxt, level)
                if p and n:
                    markers.append((level, "continue"))
                elif n:
                    markers.append((level, "begin"))
                elif p:
                    markers.append((level, "end"))
                elif level > 1:
                    markers.append((level, "backward hook" if linked(prev, r, 1) else "forward hook"))
        out.append(tuple(markers))
    return out


def _read_staff(pg: _Page, staff: _Staff, spans: List[_Span],
                chord_word_ids: Set[int]) -> Tuple[int, List[List[_Raw]]]:
    glyphs = staff.glyphs
    first_note = min((g["x0"] for g in glyphs if g["text"] in RHYTHMIC_GLYPHS),
                     default=staff.right)
    accidentals = [g for g in glyphs if g["text"] in ACCIDENTALS]
    signature = []
    signature_end = staff.clef_right
    for glyph in sorted(accidentals, key=lambda g: g["x0"]):
        if signature_end - .5 < glyph["x0"] < min(first_note, signature_end + staff.space * 1.2):
            signature.append(glyph)
            signature_end = glyph["x1"]
    fifths = sum(ACCIDENTALS[g["text"]] for g in signature)
    accidentals = [g for g in accidentals if g not in signature]
    raws = _collect_raw(pg, staff, glyphs)
    bars = []
    for span in spans:
        bar = [r for r in raws if span.lo < r.x < span.hi]
        _resolve_accidentals(bar, fifths, accidentals)
        bars.append(bar)
    _attach_ties(pg, raws, staff.space)
    _attach_lyrics(pg, staff, [r for r in raws if not r.is_rest], chord_word_ids)
    return fifths, bars


def _read_staff_marks(pg: _Page, staves: List[_Staff]) -> Tuple[StaffMark, ...]:
    marks = []
    for number, staff in enumerate(staves, start=1):
        for box in pg.text_boxes:
            if not (staff.bottom < box["top"] < staff.bottom + 3 * staff.space
                    and staff.left < box["x0"] < staff.left + 9 * staff.space):
                continue
            text = " ".join(w["text"] for w in pg.words if box["x0"] <= w["x0"]
                            and w["x1"] <= box["x1"] and box["top"] <= w["top"]
                            and w["bottom"] <= box["bottom"])
            if text:
                marks.append(StaffMark(number, text, boxed=True))
        # Left-aligned voice labels precede the clef or the first chord.
        first_note = min((g["x0"] for g in staff.glyphs if g["text"] in RHYTHMIC_GLYPHS),
                         default=staff.right)
        words = [w for w in pg.words if -1 < staff.top - w["bottom"] < staff.space * 2
                 and staff.left <= w["x0"] < first_note + 5 * staff.space
                 and not w["text"].isdigit() and not parse_chord(w["text"])]
        label = next((w for w in words if w["x0"] < staff.clef_right + staff.space), None)
        if label:
            text = " ".join(w["text"] for w in words if abs(w["top"] - label["top"]) < 1)
            marks.append(StaffMark(number, text))
    return tuple(marks)


def _events(bar: List[_Raw], prefix: str) -> List[Event]:
    return [
        Event(id=f"{prefix}e{i}", value=r.base, dotted=r.dotted,
              pitch=None if r.is_rest else Pitch(r.letter, r.alter, r.octave),
              chords=r.chords, lyrics=r.lyrics, beams=markers, tie_start=r.tie_start, tie_stop=r.tie_stop)
        for i, (r, markers) in enumerate(zip(bar, _beam_markers(bar)), start=1)
    ]


def import_score(source: PdfSource) -> Score:
    """Read a MuseScore vector PDF (path or file object) into a Score."""
    try:
        pdf = pdfplumber.open(source)
    except Exception as exc:
        raise ScoreImportError("This file could not be read as a PDF.", code="unreadable_pdf") from exc
    with pdf:
        if not pdf.pages:
            raise ScoreImportError("The PDF has no pages.", code="no_pages")
        score = Score(source_pages=len(pdf.pages))
        system_number = 0
        previous_staff_count = 0
        section_bar = 0
        for page_index, page in enumerate(pdf.pages):
            pg = _read_page(page)
            multi_staff = any(len(system) > 1 for system in pg.systems)
            chord_words = [[list(_chord_words(pg, staff, multi_staff)) for staff in system]
                           for system in pg.systems]
            chord_word_ids = {id(word) for system in chord_words for staff in system for word, _ in staff}
            if page_index == 0:
                _read_header(score, pg)
            for system_index, staves in enumerate(pg.systems):
                spans = _bar_spans(pg, staves[0])
                clefs = tuple(staff.clef for staff in staves)
                starts_section = len(clefs) != previous_staff_count
                if starts_section:
                    section_bar = 0
                previous_staff_count = len(clefs)
                words = chord_words[system_index]
                staff_bars = [_read_staff(pg, staff, spans, chord_word_ids) for staff in staves]
                for k, span in enumerate(spans):
                    section_bar += 1
                    bars = [bars[k] for _, bars in staff_bars]
                    changes = _read_chord_changes(span, bars, words)
                    if len(staves) == 1:
                        offset = 0
                        for raw in bars[0]:
                            raw.chords.extend(change.chord for change in changes if change.offset == offset)
                            offset += raw.duration
                        changes = ()
                    prefix = f"m{len(score.measures) + 1}"
                    events = [_events(bar, f"{prefix}s{i}" if i > 1 else prefix)
                              for i, bar in enumerate(bars, start=1)]
                    score.measures.append(Measure(
                        number=section_bar, system=system_number, key_fifths=staff_bars[0][0],
                        events=events[0], other_staves=tuple(events[1:]), clefs=clefs,
                        starts_system=k == 0, starts_page=page_index > 0 and system_index == k == 0,
                        repeat_start=span.repeat_start, repeat_end=span.repeat_end, chord_changes=changes,
                        section_title=_section_title(pg) if starts_section and system_index == k == 0 else "",
                        staff_marks=_read_staff_marks(pg, staves) if len(staves) > 1 and k == 0 else ()))
                system_number += 1
    if not score.notes:
        raise ScoreImportError("No notes were found in this PDF. Is it a MuseScore export?", code="no_notes")
    return score


def _read_header(score: Score, pg: _Page) -> None:
    words = pg.header_words
    title = [w for w in words if w["top"] < 45]
    largest = max((w["bottom"] - w["top"] for w in title), default=0)
    score.title = " ".join(w["text"] for w in title if w["bottom"] - w["top"] >= largest - 1)
    labelled = next((w for w in words if w["text"] == "Musique" and w["top"] < 85), None)
    if labelled:
        score.composer = " ".join(w["text"] for w in words if w["x0"] < 160
                                  and abs(w["top"] - labelled["top"]) < 1
                                  and w["x0"] > labelled["x1"] and w["text"] != ":")
        score.lyricist = " ".join(w["text"] for w in words if w["x0"] < 160
                                  and labelled["top"] - 25 < w["top"] < labelled["top"] - 1
                                  and w["text"] not in {"Texte", ":"})
    else:
        score.lyricist = " ".join(w["text"] for w in words if 55 < w["top"] < 80 and w["x0"] < 300)
        score.composer = " ".join(w["text"] for w in words if 55 < w["top"] < 80 and w["x0"] >= 300)


def _section_title(pg: _Page) -> str:
    for word in pg.header_words:
        if 45 < word["top"] < pg.systems[0][0].top - 30 and word["text"].startswith("("):
            row = [w["text"] for w in pg.header_words if abs(w["top"] - word["top"]) < 1]
            return " ".join(row)
    return ""

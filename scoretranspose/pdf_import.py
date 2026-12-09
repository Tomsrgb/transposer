"""Import a MuseScore-exported *vector* PDF into a `Score`.

MuseScore draws notes as music-font glyphs at exact coordinates, so no image recognition is
needed: staff lines, bar lines, stems, beams and glyphs are read from the PDF drawing commands.
This is the only module that knows about the PDF; its output is the plain `Score` model.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import BinaryIO, Dict, List, Tuple, Union

import pdfplumber

from .model import Chord, Event, Lyric, Measure, Pitch, Score
from .music import SHARP_ORDER, parse_chord

PdfSource = Union[str, BinaryIO]

# --- MuseScore (MScoreRegular) glyph codes -------------------------------------------------
NOTEHEAD, SHARP, NATURAL = "\ue12d", "\ue10e", "\ue113"
EIGHTH_REST, AUG_DOT, REPEAT_DOTS = "\ue109", "\ue127", "\ue043"
FLAGS = {"\ue190", "\ue194"}  # eighth flag, stem up / stem down

GLYPH_CENTER = 19.0      # distance from a glyph's `top` to its vertical centre (20pt music font)
STAFF_SPACE_HALF = 2.5   # one diatonic step = half a staff space, in PDF points


class ScoreImportError(ValueError):
    """The PDF could not be read as a MuseScore vector score (message is user-facing)."""


# ===========================================================================================
# Reading the page
# ===========================================================================================
@dataclass
class _Staff:
    top: float
    bottom: float

    def near(self, g: dict, up: float = 45, down: float = 45) -> bool:
        return self.top - up < g["top"] + GLYPH_CENTER < self.bottom + down


@dataclass
class _Page:
    glyphs: List[dict]
    staves: List[_Staff]
    x_min: float
    x_max: float
    vlines: List[dict]
    stems: List[dict]
    beams: List[dict]
    words: List[dict]
    hyphens: List[dict]
    header_words: List[dict]


def _bbox(o: dict) -> dict:
    return {"x0": o["x0"], "x1": o["x1"], "top": o["top"], "bottom": o["bottom"]}


def _read_page(source: PdfSource) -> _Page:
    try:
        pdf = pdfplumber.open(source)
    except Exception as exc:  # pdfminer raises several unrelated exception types
        raise ScoreImportError("This file could not be read as a PDF.") from exc
    with pdf:
        if not pdf.pages:
            raise ScoreImportError("The PDF has no pages.")
        page = pdf.pages[0]
        text_page = page.filter(lambda o: o.get("object_type") != "char"
                                or "MScore" not in o.get("fontname", ""))
        glyphs = [c for c in page.chars if "MScore" in c["fontname"]]

        hlines = [l for l in page.lines if abs(l["top"] - l["bottom"]) < .1 and l["x1"] - l["x0"] > 100]
        ys = sorted({round(l["top"], 1) for l in hlines})
        if not ys or len(ys) % 5:
            raise ScoreImportError(
                "No music staves found. This tool reads vector PDFs exported from MuseScore, "
                "not scans or photos.")
        staves = [_Staff(ys[i], ys[i + 4]) for i in range(0, len(ys), 5)]

        vlines = [l for l in page.lines if abs(l["x0"] - l["x1"]) < .1]
        return _Page(
            glyphs=glyphs,
            staves=staves,
            x_min=min(l["x0"] for l in hlines),
            x_max=max(l["x1"] for l in hlines),
            vlines=vlines,
            stems=[{"x": l["x0"], "top": l["top"], "bottom": l["bottom"]} for l in vlines
                   if l.get("linewidth", 1) < .7 and l["bottom"] - l["top"] > 8],
            beams=[_bbox(r) for r in page.rects if r["height"] < 4 and r["width"] > 2]
                  + [_bbox(c) for c in page.curves if c["height"] < 10 and c["width"] > 3],
            words=text_page.extract_words(x_tolerance=1.5),
            hyphens=[l for l in page.lines
                     if abs(l["top"] - l["bottom"]) < .1 and 3 < l["x1"] - l["x0"] < 5.5],
            header_words=text_page.extract_words(),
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
    head_top: float = 0.0
    alter: int = 0
    shapes: List[int] = field(default_factory=list)  # ids of the beams touching its stem
    chords: List[Chord] = field(default_factory=list)
    lyrics: Dict[int, Lyric] = field(default_factory=dict)


@dataclass
class _Span:
    lo: float
    hi: float
    repeat_start: bool
    repeat_end: bool


def _key_fifths(pg: _Page, staff: _Staff) -> int:
    return sum(1 for g in pg.glyphs if g["text"] == SHARP and g["x0"] < 62 and staff.near(g, 30, 5))


def _bar_spans(pg: _Page, staff: _Staff) -> List[_Span]:
    """Split a system into bars using the bar lines (thin/thick lines are clustered; repeat
    dots next to a cluster tell whether it opens or closes a repeat)."""
    lines = sorted((l["x0"], l.get("linewidth", 1)) for l in pg.vlines
                   if abs(l["top"] - staff.top) < .7 and abs(l["bottom"] - staff.bottom) < .7)
    clusters: List[dict] = []
    for x, w in lines:
        if clusters and x - clusters[-1]["hi"] < 9:
            clusters[-1]["hi"] = x
        else:
            clusters.append({"lo": x, "hi": x})
    dots = [g["x0"] for g in pg.glyphs if g["text"] == REPEAT_DOTS and staff.near(g, 0, 10)]
    spans, start, pending_open = [], pg.x_min, False
    for c in clusters:
        near = [d for d in dots if c["lo"] - 16 < d < c["hi"] + 16]
        closes = any(d < c["lo"] for d in near)
        opens = any(d > c["hi"] for d in near)
        spans.append(_Span(start, c["lo"], pending_open, closes))
        start, pending_open = c["hi"], opens
    return spans


def _find_stem(pg: _Page, cx: float, cy: float):
    for s in pg.stems:
        on_side = abs(s["x"] - (cx + .4)) < 1 or abs(s["x"] - (cx + 6.3)) < 1.2
        if on_side and s["top"] - 2.5 <= cy <= s["bottom"] + 2.5:
            return s, abs(s["x"] - (cx + .4)) < 1   # (stem, points_down)
    return None, False


def _collect_raw(pg: _Page, staff: _Staff) -> List[_Raw]:
    flags = [g for g in pg.glyphs if g["text"] in FLAGS]
    aug_dots = [g for g in pg.glyphs if g["text"] == AUG_DOT]
    raws: List[_Raw] = []
    for g in (g for g in pg.glyphs if g["text"] == NOTEHEAD and staff.near(g)):
        cx, cy = g["x0"], g["top"] + GLYPH_CENTER
        stem, down = _find_stem(pg, cx, cy)
        shapes: List[int] = []
        flagged = False
        if stem:
            tip = stem["bottom"] if down else stem["top"]
            near_tip = sorted(
                (max(0, b["top"] - tip, tip - b["bottom"]), id(b)) for b in pg.beams
                if b["x0"] - 1 <= stem["x"] <= b["x1"] + 1)
            shapes = [bid for dist, bid in near_tip if dist <= 4.5]
            flagged = any(abs(f["x0"] - stem["x"]) < 3 and abs(f["top"] + GLYPH_CENTER - tip) < 4
                          for f in flags)
        n_beams = len(shapes) or (1 if flagged else 0)
        steps = round((staff.bottom - cy) / STAFF_SPACE_HALF)      # diatonic steps above E4
        raws.append(_Raw(
            x=cx, base={0: 8, 1: 4, 2: 2}.get(n_beams, 2),
            dotted=any(3 < d["x0"] - cx < 14 and abs(d["top"] - g["top"]) < 4 for d in aug_dots),
            letter=(2 + steps) % 7, octave=4 + (steps + 2) // 7, head_top=g["top"], shapes=shapes))
    for g in pg.glyphs:
        if g["text"] == EIGHTH_REST and staff.top - 25 < g["top"] < staff.top + 5:
            raws.append(_Raw(x=g["x0"], base=4, is_rest=True))
    return sorted(raws, key=lambda r: r.x)


def _resolve_accidentals(bar: List[_Raw], fifths: int, accidentals: List[Tuple[dict, int]]) -> None:
    """Pitch alteration = key signature, overridden by accidentals drawn earlier in the bar."""
    state: Dict[Tuple[int, int], int] = {}
    for r in (r for r in bar if not r.is_rest):
        for glyph, value in accidentals:
            if 3 < r.x - glyph["x0"] < 14 and abs(glyph["top"] - r.head_top) < 2.5:
                state[(r.letter, r.octave)] = value
        r.alter = state.get((r.letter, r.octave), 1 if r.letter in SHARP_ORDER[:fifths] else 0)


def _attach_chords(pg: _Page, staff: _Staff, bars: List[Tuple[_Span, List[_Raw]]]) -> None:
    for w in pg.words:
        if not 0 < staff.top - w["bottom"] < 30:
            continue
        chord = parse_chord(w["text"])
        bar = next((b for span, b in bars if span.lo < w["x0"] + 3 < span.hi), None)
        if chord and bar:
            min(bar, key=lambda r: abs(r.x - w["x0"])).chords.append(chord)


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


def _attach_lyrics(pg: _Page, staff: _Staff, notes: List[_Raw]) -> None:
    rows: Dict[int, List[dict]] = {}
    for w in pg.words:
        if staff.bottom + 6 < w["top"] < staff.bottom + 34:
            rows.setdefault(round(w["top"]), []).append(w)
    for verse, (_, row) in enumerate(sorted(rows.items()), start=1):
        row.sort(key=lambda w: w["x0"])
        hy = [h for h in pg.hyphens if abs(h["top"] - (row[0]["top"] + 6)) < 3]
        linked = [any(row[i]["x1"] - 1.5 <= h["x0"] and h["x1"] <= row[i + 1]["x0"] + 1.5 for h in hy)
                  for i in range(len(row) - 1)]
        targets = _align([(w["x0"] + w["x1"]) / 2 for w in row], [n.x + 3.1 for n in notes])
        for i, (word, j) in enumerate(zip(row, targets)):
            if j is None:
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


def _read_system(pg: _Page, staff: _Staff) -> Tuple[int, List[Tuple[_Span, List[_Raw]]]]:
    fifths = _key_fifths(pg, staff)
    raws = _collect_raw(pg, staff)
    glyphs = [g for g in pg.glyphs if g["x0"] > 62 and staff.near(g, 40, 40)]
    accidentals = [(g, 1) for g in glyphs if g["text"] == SHARP] + \
                  [(g, 0) for g in glyphs if g["text"] == NATURAL]
    bars = []
    for span in _bar_spans(pg, staff):
        bar = [r for r in raws if span.lo < r.x + 3 < span.hi]
        _resolve_accidentals(bar, fifths, accidentals)
        bars.append((span, bar))
    _attach_chords(pg, staff, bars)
    _attach_lyrics(pg, staff, [r for r in raws if not r.is_rest])
    return fifths, bars


# ===========================================================================================
def import_score(source: PdfSource) -> Score:
    """Read a MuseScore vector PDF (path or file object) into a Score. Raises ScoreImportError."""
    pg = _read_page(source)
    score = Score(
        title=" ".join(w["text"] for w in pg.header_words if w["top"] < 45),
        lyricist=" ".join(w["text"] for w in pg.header_words if 55 < w["top"] < 80 and w["x0"] < 300),
        composer=" ".join(w["text"] for w in pg.header_words if 55 < w["top"] < 80 and w["x0"] >= 300),
    )
    for system, staff in enumerate(pg.staves):
        fifths, bars = _read_system(pg, staff)
        for k, (span, bar) in enumerate(bars):
            number = len(score.measures) + 1
            markers = _beam_markers(bar)
            events = [Event(
                id=f"m{number}e{i + 1}", value=r.base, dotted=r.dotted,
                pitch=None if r.is_rest else Pitch(r.letter, r.alter, r.octave),
                chords=r.chords, lyrics=r.lyrics, beams=markers[i]) for i, r in enumerate(bar)]
            score.measures.append(Measure(
                number=number, system=system, key_fifths=fifths, events=events,
                starts_system=k == 0, repeat_start=span.repeat_start, repeat_end=span.repeat_end))
    if not score.notes:
        raise ScoreImportError("No notes were found in this PDF. Is it a MuseScore export?")
    return score

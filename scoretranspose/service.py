"""Use-case layer: the one function the CLI and the web app both call."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import List, Optional, Tuple

from .layout import DEFAULT_SYSTEM_SPACING, LayoutOptions
from .model import DIVISIONS, Score
from .musicxml import score_to_musicxml
from .pdf_import import PdfSource, import_score
from .preview import rasterize_first_page
from .render import engrave, render_score
from .transpose import PREFER_AUTO, PREFER_FLATS, PREFER_SHARPS, transpose_score

MIN_SEMITONES, MAX_SEMITONES = -11, 11


@dataclass
class Summary:
    bars: int
    notes: int
    semitones: int
    key_changes: List[Tuple[int, int]]   # (before, after) key signature in order; +n sharps / -n flats
    warnings: List[str] = field(default_factory=list)


@dataclass
class ConversionResult:
    pdf: bytes
    musicxml: str
    preview_svgs: List[str]                 # the transposed score, one SVG per page
    original_svgs: List[str]                # the original score as read, re-engraved without transposition
    source_png: Optional[bytes]             # picture of the user's own PDF (None if it could not be drawn)
    summary: Summary


def bar_warnings(score: Score) -> List[str]:
    """A bar that does not add up usually means a rhythm was misread: tell the user."""
    expected = score.beats * DIVISIONS * 4 // score.beat_type
    return [f"Bar {m.number} adds up to {sum(e.duration for e in m.events) / DIVISIONS:g} beats "
            f"(expected {expected / DIVISIONS:g}): please check it."
            for m in score.measures if sum(e.duration for e in m.events) != expected]


def key_changes(before: Score, after: Score) -> List[Tuple[int, int]]:
    pairs: List[Tuple[int, int]] = []
    for a, b in zip(before.measures, after.measures):
        if not pairs or pairs[-1] != (a.key_fifths, b.key_fifths):
            pairs.append((a.key_fifths, b.key_fifths))
    return pairs


def preference_warnings(result: Score, prefer: int) -> List[str]:
    """Tell the user when the sharps/flats preference could not be honoured."""
    fifths = [m.key_fifths for m in result.measures]
    if prefer == PREFER_FLATS and any(f > 0 for f in fifths):
        return ["Flat key signatures are not possible for this shift (they would need more than 7 flats), "
                "so sharps were used."]
    if prefer == PREFER_SHARPS and any(f < 0 for f in fifths):
        return ["Sharp key signatures are not possible for this shift (they would need more than 7 sharps), "
                "so flats were used."]
    return []


def default_subtitle(semitones: int) -> str:
    if not semitones:
        return ""
    return f"Transposed {semitones:+d} semitone{'s' if abs(semitones) != 1 else ''}"


def convert(source: PdfSource, semitones: int, prefer: int = PREFER_AUTO,
            layout: LayoutOptions = LayoutOptions(), subtitle: Optional[str] = None) -> ConversionResult:
    """PDF -> transposed PDF + MusicXML.  subtitle=None writes an automatic one, "" writes none."""
    if not MIN_SEMITONES <= semitones <= MAX_SEMITONES:
        raise ValueError(f"semitones must be between {MIN_SEMITONES} and {MAX_SEMITONES}")
    original = import_score(source)
    result = transpose_score(original, semitones, prefer)
    result = replace(result, subtitle=default_subtitle(semitones) if subtitle is None else subtitle)
    xml = score_to_musicxml(result, layout)
    rendered = render_score(xml, layout)
    # Same engraving without transposition: if it matches the user's PDF, the PDF was read correctly.
    original_layout = replace(layout, title_size=None, extra_title_gap=0, system_spacing=DEFAULT_SYSTEM_SPACING)
    original_xml = score_to_musicxml(replace(original, subtitle=""), original_layout)
    return ConversionResult(
        pdf=rendered.pdf, musicxml=xml, preview_svgs=rendered.svg_pages,
        original_svgs=engrave(original_xml, original_layout), source_png=rasterize_first_page(source),
        summary=Summary(bars=len(result.measures), notes=len(result.notes), semitones=semitones,
                        key_changes=key_changes(original, result), warnings=preference_warnings(result, prefer) + bar_warnings(original)),
    )

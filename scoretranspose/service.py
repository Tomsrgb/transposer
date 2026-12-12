"""Use-case layer: the one function the CLI and the web app both call."""
from __future__ import annotations

from dataclasses import dataclass, field, replace
from functools import partial
from itertools import groupby
from typing import Callable, List, Optional, Tuple

from .diagnostics import Diagnostic
from .layout import DEFAULT_LAYOUT, LayoutOptions, default_subtitle
from .model import DIVISIONS, Score
from .music import validate_capo_fret
from .musicxml import score_to_musicxml
from .pdf_import import PdfSource, import_score
from .preview import rasterize_pages
from .render import engrave, svg_pages_to_pdf
from .staff_docx import render_staff_docx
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
    source_pngs: List[bytes]
    summary: Summary
    docx: Optional[bytes] = None
    warning_details: List[Diagnostic] = field(default_factory=list)

    @property
    def source_png(self) -> Optional[bytes]:
        return self.source_pngs[0] if self.source_pngs else None


def bar_warnings(score: Score) -> List[str]:
    """A bar that does not add up usually means a rhythm was misread: tell the user."""
    return [warning.message for warning in _bar_diagnostics(score)]


def _bar_diagnostics(score: Score) -> List[Diagnostic]:
    expected = score.beats * DIVISIONS * 4 // score.beat_type
    warnings = []
    for measure in score.measures:
        for staff, events in enumerate(measure.staves, start=1):
            duration = sum(e.duration for e in events)
            if duration != expected:
                location = f"Bar {measure.number}"
                if len(measure.staves) > 1:
                    location += f", staff {staff}"
                actual_beats, expected_beats = f"{duration / DIVISIONS:g}", f"{expected / DIVISIONS:g}"
                warnings.append(Diagnostic(
                    "bar_duration",
                    f"{location} adds up to {actual_beats} beats (expected {expected_beats}): please check it.",
                    {"bar": measure.number, "staff": staff if len(measure.staves) > 1 else None,
                     "duration": actual_beats, "expected": expected_beats},
                ))
    return warnings


def key_changes(before: Score, after: Score) -> List[Tuple[int, int]]:
    pairs: List[Tuple[int, int]] = []
    for a, b in zip(before.measures, after.measures):
        if not pairs or pairs[-1] != (a.key_fifths, b.key_fifths):
            pairs.append((a.key_fifths, b.key_fifths))
    return pairs


def preference_warnings(result: Score, prefer: int) -> List[str]:
    """Tell the user when the sharps/flats preference could not be honoured."""
    return [warning.message for warning in _preference_diagnostics(result, prefer)]


def _preference_diagnostics(result: Score, prefer: int) -> List[Diagnostic]:
    fifths = [m.key_fifths for m in result.measures]
    if prefer == PREFER_FLATS and any(f > 0 for f in fifths):
        return [Diagnostic("too_many_flats", "Flat key signatures are not possible for this shift "
                           "(they would need more than 7 flats), so sharps were used.")]
    if prefer == PREFER_SHARPS and any(f < 0 for f in fifths):
        return [Diagnostic("too_many_sharps", "Sharp key signatures are not possible for this shift "
                           "(they would need more than 7 sharps), so flats were used.")]
    return []


def _engrave_sections(score: Score, layout: LayoutOptions,
                      serialize: Callable[[Score, LayoutOptions], str] = score_to_musicxml, *,
                      repaginate: bool = False) -> List[str]:
    # Verovio fixes the staff count at the beginning of each engraving.
    pages = []
    for staff_count, measures in groupby(score.measures, key=lambda m: len(m.clefs)):
        first, *rest = measures
        subtitle = " · ".join(filter(None, (first.section_title, score.subtitle)))
        section = replace(score, subtitle=subtitle, measures=[replace(first, section_title=""), *rest])
        pages.extend(engrave(serialize(section, layout), layout, multi_staff=staff_count > 1, repaginate=repaginate))
    return pages


def convert(source: PdfSource, semitones: int, prefer: int = PREFER_AUTO,
            layout: LayoutOptions = DEFAULT_LAYOUT, subtitle: Optional[str] = None, *,
            capo_fret: int = 0, capo_prefer: Optional[int] = None) -> ConversionResult:
    """PDF -> transposed PDF + MusicXML.  subtitle=None writes an automatic one, "" writes none."""
    if not MIN_SEMITONES <= semitones <= MAX_SEMITONES:
        raise ValueError(f"semitones must be between {MIN_SEMITONES} and {MAX_SEMITONES}")
    validate_capo_fret(capo_fret)
    original = import_score(source)
    result = transpose_score(original, semitones, prefer)
    result = replace(result, subtitle=default_subtitle(semitones) if subtitle is None else subtitle)
    serialize = partial(score_to_musicxml, capo_fret=capo_fret, prefer=prefer, capo_prefer=capo_prefer)
    xml = serialize(result, layout)
    preview = _engrave_sections(result, layout, serialize, repaginate=bool(capo_fret))
    original_layout = layout.for_original_preview()
    warnings = _preference_diagnostics(result, prefer) + _bar_diagnostics(original)
    return ConversionResult(
        pdf=svg_pages_to_pdf(preview), musicxml=xml, preview_svgs=preview,
        original_svgs=_engrave_sections(original, original_layout),
        source_pngs=rasterize_pages(source, range(original.source_pages)),
        summary=Summary(bars=len(result.measures), notes=len(result.notes), semitones=semitones,
                        key_changes=key_changes(original, result), warnings=[warning.message for warning in warnings]),
        docx=render_staff_docx(result, layout, capo_fret=capo_fret, prefer=prefer, capo_prefer=capo_prefer),
        warning_details=warnings,
    )

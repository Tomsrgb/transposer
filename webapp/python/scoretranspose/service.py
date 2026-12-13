"""Score diagnostics and grouping for browser engraving."""
from __future__ import annotations

from dataclasses import replace
from itertools import groupby
from typing import List, Tuple

from .diagnostics import Diagnostic
from .model import DIVISIONS, Score
from .transpose import PREFER_FLATS, PREFER_SHARPS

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


def _preference_diagnostics(result: Score, prefer: int) -> List[Diagnostic]:
    fifths = [m.key_fifths for m in result.measures]
    if prefer == PREFER_FLATS and any(f > 0 for f in fifths):
        return [Diagnostic("too_many_flats", "Flat key signatures are not possible for this shift "
                           "(they would need more than 7 flats), so sharps were used.")]
    if prefer == PREFER_SHARPS and any(f < 0 for f in fifths):
        return [Diagnostic("too_many_sharps", "Sharp key signatures are not possible for this shift "
                           "(they would need more than 7 sharps), so flats were used.")]
    return []


def engraving_sections(score: Score):
    # Verovio fixes the staff count at the beginning of each engraving.
    for staff_count, measures in groupby(score.measures, key=lambda m: len(m.clefs)):
        first, *rest = measures
        subtitle = " · ".join(filter(None, (first.section_title, score.subtitle)))
        section = replace(score, subtitle=subtitle, measures=[replace(first, section_title=""), *rest])
        yield section, staff_count

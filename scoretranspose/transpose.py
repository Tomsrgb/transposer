"""Transposition of a Score (pure function: returns a new Score, the input is not modified)."""
from __future__ import annotations

from dataclasses import replace

from .model import Score
from .music import choose_dfifths, transpose_chord, transpose_pitch

PREFER_AUTO, PREFER_SHARPS, PREFER_FLATS = 0, 1, -1


def transpose_score(score: Score, semitones: int, prefer: int = PREFER_AUTO) -> Score:
    """Transpose every note, chord and key signature by `semitones`.

    One consistent shift along the circle of fifths is applied to everything, so notes, chords and
    key signatures always agree, including across key changes.
    """
    dfifths = choose_dfifths(score.key_signatures(), semitones, prefer)
    measures = []
    for m in score.measures:
        events = [
            replace(
                e,
                pitch=None if e.pitch is None else transpose_pitch(e.pitch, semitones, dfifths),
                chords=[transpose_chord(c, semitones, dfifths) for c in e.chords],
            )
            for e in m.events
        ]
        measures.append(replace(m, key_fifths=m.key_fifths + dfifths, events=events))
    return replace(score, measures=measures)

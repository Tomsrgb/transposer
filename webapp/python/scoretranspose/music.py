"""Pure music-theory helpers (no I/O). Everything here is unit-tested."""
from __future__ import annotations

import re
from functools import partial
from typing import Callable, Iterable, Optional

from .model import Chord, Pitch

LETTERS = "CDEFGAB"
LETTER_PC = [0, 2, 4, 5, 7, 9, 11]
FR_NAMES = ["Do", "Ré", "Mi", "Fa", "Sol", "La", "Si"]
FR_INDEX = {"do": 0, "re": 1, "mi": 2, "fa": 3, "sol": 4, "la": 5, "si": 6}
SHARP_ORDER = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B, as letter indexes
FLAT_ORDER = [6, 2, 5, 1, 4, 0, 3]   # B E A D G C F
MAX_CAPO_FRET = 12
_SHARP_NAMES = "C C# D D# E F F# G G# A A# B".split()
_FLAT_NAMES = "C Db D Eb E F Gb G Ab A Bb B".split()

_CHORD_RE = re.compile(
    r"^(do|r[eé]|mi|fa|sol|la|si)(#|b)?(.*?)(?:/(do|r[eé]|mi|fa|sol|la|si)(#|b)?)?$", re.I)


def key_alter(letter: int, fifths: int) -> int:
    """Alteration a key signature applies to a letter (+1, -1 or 0)."""
    if fifths > 0 and letter in SHARP_ORDER[:fifths]:
        return 1
    if fifths < 0 and letter in FLAT_ORDER[:-fifths]:
        return -1
    return 0


def validate_capo_fret(fret: int) -> None:
    if not isinstance(fret, int) or not 0 <= fret <= MAX_CAPO_FRET:
        raise ValueError(f"capo_fret must be an integer between 0 and {MAX_CAPO_FRET}")


def choose_dfifths(key_signatures: Iterable[int], semitones: int, prefer: int = 0) -> int:
    """Shift along the circle of fifths that realises `semitones` with the simplest key signatures.

    Moving up one semitone = +7 fifths (mod 12), so candidates are 7*semitones + 12*k.
    prefer: +1 favours sharps, -1 favours flats, 0 picks the smallest shift.
    """
    keys = set(key_signatures) or {0}
    best = None
    for k in range(-4, 5):
        d = 7 * semitones + 12 * k
        worst = max(abs(f + d) for f in keys)
        rank = (worst > 7, worst, -d * prefer if prefer else abs(d), -d)
        if best is None or rank < best[0]:
            best = (rank, d)
    return best[1]


def transpose_pitch(p: Pitch, semitones: int, dfifths: int) -> Pitch:
    """Transpose and re-spell. The letter moves by 4 steps per fifth, the alter makes up the rest."""
    letter = (p.letter + 4 * dfifths) % 7
    midi = 12 * (p.octave + 1) + LETTER_PC[p.letter] + p.alter + semitones
    octave = round((midi - LETTER_PC[letter]) / 12) - 1
    return Pitch(letter, midi - (12 * (octave + 1) + LETTER_PC[letter]), octave)


def transpose_chord(c: Chord, semitones: int, dfifths: int) -> Chord:
    root = transpose_pitch(Pitch(c.root, c.root_alter, 4), semitones, dfifths)
    bass = None
    if c.bass is not None:
        bass = transpose_pitch(Pitch(c.bass, c.bass_alter, 4), semitones, dfifths)
    return Chord(root.letter, root.alter, c.quality,
                 None if bass is None else bass.letter, 0 if bass is None else bass.alter)


def chromatic_note_name(pitch: int, flats: bool) -> str:
    return (_FLAT_NAMES if flats else _SHARP_NAMES)[pitch % 12]


def transpose_chord_chromatically(chord: Chord, semitones: int, flats: bool) -> Chord:
    def shift(letter: int, alter: int) -> tuple[int, int]:
        name = chromatic_note_name(LETTER_PC[letter] + alter + semitones, flats)
        return LETTERS.index(name[0]), name.count("#") - name.count("b")

    root, root_alter = shift(chord.root, chord.root_alter)
    bass, bass_alter = (None, 0) if chord.bass is None else shift(chord.bass, chord.bass_alter)
    return Chord(root, root_alter, chord.quality, bass, bass_alter)


def staff_capo_transposer(key_fifths: int, fret: int, prefer: int,
                          capo_prefer: Optional[int]) -> Optional[Callable[[Chord], Chord]]:
    if not fret:
        return None
    # Use the equivalent shift within half an octave when spelling chord shapes.
    shift = (6 - fret) % 12 - 6
    if capo_prefer:
        return partial(transpose_chord_chromatically, semitones=shift, flats=capo_prefer < 0)
    dfifths = choose_dfifths((key_fifths,), shift, prefer if capo_prefer is None else 0)
    return partial(transpose_chord, semitones=shift, dfifths=dfifths)


def parse_chord(text: str) -> Optional[Chord]:
    """Parse French chord notation ('Lam', 'Rém', 'Si7/La', 'Fa#'). None if not a chord."""
    m = _CHORD_RE.match(text)
    if not m:
        return None
    root, acc, quality, bass, bass_acc = m.groups()
    idx = lambda name: FR_INDEX[name.lower().replace("é", "e")]
    alt = lambda a: {"#": 1, "b": -1}.get(a or "", 0)
    return Chord(idx(root), alt(acc), quality, None if not bass else idx(bass), alt(bass_acc))


def format_chord(c: Chord) -> str:
    def note(letter: int, alter: int) -> str:
        return FR_NAMES[letter] + "#" * alter + "b" * -alter

    text = note(c.root, c.root_alter) + c.quality
    if c.bass is not None:
        text += "/" + note(c.bass, c.bass_alter)
    return text

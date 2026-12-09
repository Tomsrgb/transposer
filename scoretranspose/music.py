"""Pure music-theory helpers (no I/O). Everything here is unit-tested."""
from __future__ import annotations

import re
from typing import Iterable, Optional

from .model import Chord, Pitch

LETTERS = "CDEFGAB"
LETTER_PC = [0, 2, 4, 5, 7, 9, 11]
FR_NAMES = ["Do", "Ré", "Mi", "Fa", "Sol", "La", "Si"]
FR_INDEX = {"do": 0, "re": 1, "mi": 2, "fa": 3, "sol": 4, "la": 5, "si": 6}
SHARP_ORDER = [3, 0, 4, 1, 5, 2, 6]  # F C G D A E B, as letter indexes
FLAT_ORDER = [6, 2, 5, 1, 4, 0, 3]   # B E A D G C F
ACC_TEXT = {0: "", 1: "#", 2: "##", -1: "b", -2: "bb"}

_CHORD_RE = re.compile(
    r"^(do|r[eé]|mi|fa|sol|la|si)(#|b)?(.*?)(?:/(do|r[eé]|mi|fa|sol|la|si)(#|b)?)?$", re.I)


def key_alter(letter: int, fifths: int) -> int:
    """Alteration a key signature applies to a letter (+1, -1 or 0)."""
    if fifths > 0 and letter in SHARP_ORDER[:fifths]:
        return 1
    if fifths < 0 and letter in FLAT_ORDER[:-fifths]:
        return -1
    return 0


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
    text = FR_NAMES[c.root] + ACC_TEXT[c.root_alter] + c.quality
    if c.bass is not None:
        text += "/" + FR_NAMES[c.bass] + ACC_TEXT[c.bass_alter]
    return text

"""Unit tests for the pure music-theory helpers."""
import pytest

from scoretranspose.model import Chord, Pitch
from scoretranspose.music import (choose_dfifths, format_chord, key_alter, parse_chord,
                                  transpose_chord, transpose_pitch)

C, D, E, F, G, A, B = range(7)


def test_transpose_up_a_tone_keeps_letters_consistent():
    d = choose_dfifths([0], 2)
    assert d == 2                                              # C major -> D major: 2 sharps
    assert transpose_pitch(Pitch(A, 0, 4), 2, d) == Pitch(B, 0, 4)
    assert transpose_pitch(Pitch(F, 1, 4), 2, d) == Pitch(G, 1, 4)   # F# -> G#
    assert transpose_pitch(Pitch(B, 0, 4), 2, d) == Pitch(C, 1, 5)   # B4 -> C#5 (octave changes)


def test_octave_boundaries():
    assert transpose_pitch(Pitch(C, 0, 4), -1, choose_dfifths([0], -1)) == Pitch(B, 0, 3)


def test_key_signature_simplest_choice():
    assert choose_dfifths([0, 1], 2) == 2                      # 0,1 sharps -> 2,3 sharps
    assert choose_dfifths([0], 1) == -5                        # C -> Db major (5 flats) beats C# (7 sharps)
    assert choose_dfifths([0], 0) == 0


def test_sharps_or_flats_preference_only_breaks_ties():
    assert choose_dfifths([0], 6, prefer=1) == 6               # C -> F# major (6 sharps)
    assert choose_dfifths([0], 6, prefer=-1) == -6             # C -> Gb major (6 flats)


def test_key_alter():
    assert key_alter(F, 1) == 1 and key_alter(C, 1) == 0
    assert key_alter(B, -1) == -1 and key_alter(E, -1) == 0


@pytest.mark.parametrize("text,expected", [
    ("Lam", Chord(A, 0, "m")), ("Rém", Chord(D, 0, "m")), ("Fa#", Chord(F, 1, "")),
    ("si7", Chord(B, 0, "7")), ("Si7/La", Chord(B, 0, "7", A, 0)), ("Sol7", Chord(G, 0, "7")),
])
def test_parse_chord(text, expected):
    assert parse_chord(text) == expected


@pytest.mark.parametrize("text", ["tin", "couleur", "No", ""])
def test_parse_chord_rejects_lyrics(text):
    assert parse_chord(text) is None


def test_transpose_and_format_chords():
    d = choose_dfifths([0], 2)
    assert format_chord(transpose_chord(parse_chord("Lam"), 2, d)) == "Sim"
    assert format_chord(transpose_chord(parse_chord("Si7/La"), 2, d)) == "Do#7/Si"
    assert format_chord(transpose_chord(parse_chord("Rém"), 2, d)) == "Mim"

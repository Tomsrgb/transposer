"""Notation-level data model.

This is the single "document" every other module works on:

    PDF --(pdf_import)--> Score --(transpose)--> Score --(musicxml)--> MusicXML --(render)--> PDF

Nothing here knows about PDFs, MusicXML or the web. Keeping it that way is what makes a
future editor possible: an edit is just a change to a Score (every Event has a stable id).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

# MusicXML "divisions" per quarter note. Chosen so that sixteenth, eighth, quarter and their
# dotted versions are all whole numbers: 16th=2, 8th=4, quarter=8, dotted 16th=3, ...
DIVISIONS = 8

NOTE_TYPE_BY_VALUE = {2: "16th", 4: "eighth", 8: "quarter", 16: "half", 32: "whole"}


@dataclass(frozen=True)
class Pitch:
    """Spelled pitch. letter: 0..6 for C D E F G A B. alter: semitones (+1 sharp, -1 flat)."""
    letter: int
    alter: int
    octave: int


@dataclass(frozen=True)
class Chord:
    """Chord symbol: root (+ quality text such as 'm', '7', '9') and optional bass note."""
    root: int
    root_alter: int = 0
    quality: str = ""
    bass: Optional[int] = None
    bass_alter: int = 0


@dataclass(frozen=True)
class ChordChange:
    staff: int
    offset: int
    chord: Chord


@dataclass(frozen=True)
class StaffMark:
    staff: int
    text: str
    boxed: bool = False


@dataclass(frozen=True)
class Lyric:
    text: str
    syllabic: str  # "single" | "begin" | "middle" | "end"


@dataclass
class Event:
    """A note (pitch is set) or a rest (pitch is None)."""
    id: str
    value: int                      # note value in DIVISIONS (8 = quarter, 4 = eighth, ...)
    dotted: bool = False
    pitch: Optional[Pitch] = None
    chords: List[Chord] = field(default_factory=list)       # chord symbols shown above it
    lyrics: Dict[int, Lyric] = field(default_factory=dict)  # verse number -> lyric
    beams: Tuple[Tuple[int, str], ...] = ()                 # (level, "begin"|"continue"|"end"|...)
    tie_start: bool = False
    tie_stop: bool = False

    @property
    def is_rest(self) -> bool:
        return self.pitch is None

    @property
    def duration(self) -> int:
        return self.value * 3 // 2 if self.dotted else self.value


@dataclass
class Measure:
    number: int
    system: int                     # index of the system (line) it belongs to in the source
    key_fifths: int                 # key signature: +n sharps, -n flats
    events: List[Event] = field(default_factory=list)
    starts_system: bool = False
    repeat_start: bool = False
    repeat_end: bool = False
    starts_page: bool = False
    clefs: Tuple[str, ...] = ("G",)
    other_staves: Tuple[List[Event], ...] = ()
    chord_changes: Tuple[ChordChange, ...] = ()
    section_title: str = ""
    staff_marks: Tuple[StaffMark, ...] = ()

    @property
    def staves(self) -> Tuple[List[Event], ...]:
        return (self.events, *self.other_staves)


@dataclass
class Score:
    title: str = ""
    subtitle: str = ""
    lyricist: str = ""
    composer: str = ""
    beats: int = 4
    beat_type: int = 4
    measures: List[Measure] = field(default_factory=list)
    source_pages: int = 1

    @property
    def notes(self) -> List[Event]:
        return [e for m in self.measures for staff in m.staves for e in staff if not e.is_rest]

    def key_signatures(self) -> List[int]:
        return sorted({m.key_fifths for m in self.measures})

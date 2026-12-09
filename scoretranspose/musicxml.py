"""Serialise a Score to MusicXML (the format MuseScore, Verovio and most editors read)."""
from __future__ import annotations

from typing import List
from xml.sax.saxutils import escape, quoteattr

from .layout import DEFAULT_LAYOUT, LayoutOptions
from .model import DIVISIONS, NOTE_TYPE_BY_VALUE, Event, Measure, Score
from .music import LETTERS, format_chord, key_alter

_ACCIDENTAL = {0: "natural", 1: "sharp", 2: "double-sharp", -1: "flat", -2: "flat-flat"}
_DEFAULT_TITLE_SIZE = 22


def score_to_musicxml(score: Score, layout: LayoutOptions = DEFAULT_LAYOUT) -> str:
    out: List[str] = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<!DOCTYPE score-partwise PUBLIC "-//Recordare//DTD MusicXML 3.1 Partwise//EN" '
        '"http://www.musicxml.org/dtds/partwise.dtd">',
        '<score-partwise version="3.1">',
        f"<work><work-title>{escape(score.title)}</work-title></work>",
        "<identification>"
        f'<creator type="lyricist">{escape(score.lyricist)}</creator>'
        f'<creator type="composer">{escape(score.composer)}</creator></identification>',
    ]
    title_size = _DEFAULT_TITLE_SIZE if layout.title_size is None else layout.title_size
    credits = [("title", score.title, "center", title_size),
               ("subtitle", score.subtitle, "center", layout.subtitle_size),
               ("lyricist", score.lyricist, "left", layout.credit_size),
               ("composer", score.composer, "right", layout.credit_size)]
    for kind, text, justify, size in credits:
        if text:
            out.append(
                f'<credit page="1"><credit-type>{kind}</credit-type>'
                f'<credit-words justify="{justify}" valign="top" font-size="{size}">'
                f"{escape(text)}</credit-words></credit>")
    out += ['<part-list><score-part id="P1"><part-name></part-name></score-part></part-list>',
            '<part id="P1">']

    previous_key = None
    chord_color = f" color={quoteattr(layout.chord_color.upper())}" if layout.chord_color else ""
    for measure in score.measures:
        out += _measure_xml(score, measure, first=measure.number == 1, previous_key=previous_key,
                            chord_color=chord_color)
        previous_key = measure.key_fifths
    out += ["</part>", "</score-partwise>"]
    return "\n".join(out)


def _measure_xml(score: Score, m: Measure, first: bool, previous_key, chord_color: str) -> List[str]:
    out = [f'<measure number="{m.number}">']
    if m.starts_system and not first:
        out.append('<print new-system="yes"/>')
    attrs = f"<divisions>{DIVISIONS}</divisions>" if first else ""
    if m.key_fifths != previous_key:
        attrs += f"<key><fifths>{m.key_fifths}</fifths></key>"
    if first:
        symbol = ' symbol="common"' if (score.beats, score.beat_type) == (4, 4) else ""
        attrs += (f"<time{symbol}><beats>{score.beats}</beats><beat-type>{score.beat_type}</beat-type></time>"
                  "<clef><sign>G</sign><line>2</line></clef>")
    if attrs:
        out.append(f"<attributes>{attrs}</attributes>")
    if m.repeat_start:
        out.append('<barline location="left"><bar-style>heavy-light</bar-style>'
                   '<repeat direction="forward"/></barline>')

    shown = {}  # (letter, octave) -> alteration already in force in this bar
    for e in m.events:
        for chord in e.chords:
            out.append('<direction placement="above"><direction-type>'
                       f'<words font-weight="bold"{chord_color}>{escape(format_chord(chord))}</words>'
                       "</direction-type></direction>")
        out.append(f"<note>{_note_body(e, m.key_fifths, shown)}</note>")

    if m.repeat_end:
        out.append('<barline location="right"><bar-style>light-heavy</bar-style>'
                   '<repeat direction="backward"/></barline>')
    out.append("</measure>")
    return out


def _note_body(e: Event, key_fifths: int, shown: dict) -> str:
    kind = NOTE_TYPE_BY_VALUE[e.value]
    if e.is_rest:
        return f"<rest/><duration>{e.duration}</duration><type>{kind}</type>"
    p = e.pitch
    alter = f"<alter>{p.alter}</alter>" if p.alter else ""
    in_force = shown.get((p.letter, p.octave), key_alter(p.letter, key_fifths))
    accidental = f"<accidental>{_ACCIDENTAL[p.alter]}</accidental>" if p.alter != in_force else ""
    shown[(p.letter, p.octave)] = p.alter
    beams = "".join(f'<beam number="{level}">{state}</beam>' for level, state in e.beams)
    lyrics = "".join(
        f'<lyric number="{verse}"><syllabic>{ly.syllabic}</syllabic><text>{escape(ly.text)}</text></lyric>'
        for verse, ly in sorted(e.lyrics.items()))
    return (f"<pitch><step>{LETTERS[p.letter]}</step>{alter}<octave>{p.octave}</octave></pitch>"
            f"<duration>{e.duration}</duration><type>{kind}</type>"
            + ("<dot/>" if e.dotted else "") + accidental + beams + lyrics)

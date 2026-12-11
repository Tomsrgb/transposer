"""Serialise a Score to MusicXML (the format MuseScore, Verovio and most editors read)."""
from __future__ import annotations

from functools import partial
from typing import Callable, List, Optional, Tuple
from xml.sax.saxutils import escape, quoteattr

from .layout import DEFAULT_LAYOUT, LayoutOptions
from .model import DIVISIONS, NOTE_TYPE_BY_VALUE, Chord, Event, Measure, Score
from .music import (
    LETTERS, choose_dfifths, format_chord, key_alter, transpose_chord, transpose_chord_chromatically,
    validate_capo_fret,
)

_ACCIDENTAL = {0: "natural", 1: "sharp", 2: "double-sharp", -1: "flat", -2: "flat-flat"}
_DEFAULT_TITLE_SIZE = 22


def score_to_musicxml(score: Score, layout: LayoutOptions = DEFAULT_LAYOUT, *,
                      capo_fret: int = 0, prefer: int = 0, capo_prefer: Optional[int] = None) -> str:
    validate_capo_fret(capo_fret)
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
    chord_color = _color_attribute(layout.chord_color)
    capo_color = _color_attribute(layout.capo_chord_color) or chord_color
    capo_label = f"Guitar capo {capo_fret} (upper chords)" if capo_fret else ""
    subtitle = score.subtitle
    if not capo_color:
        subtitle = " · ".join(filter(None, (subtitle, capo_label)))
        capo_label = ""
    credits = [("title", score.title, "center", title_size, ""),
               ("subtitle", subtitle, "center", layout.subtitle_size, ""),
               ("subtitle", capo_label, "center", layout.subtitle_size, capo_color),
               ("lyricist", score.lyricist, "left", layout.credit_size, ""),
               ("composer", score.composer, "right", layout.credit_size, "")]
    for kind, text, justify, size, color in credits:
        if text:
            out.append(
                f'<credit page="1"><credit-type>{kind}</credit-type>'
                f'<credit-words justify="{justify}" valign="top" font-size="{size}"{color}>'
                f"{escape(text)}</credit-words></credit>")
    out += ['<part-list><score-part id="P1"><part-name></part-name></score-part></part-list>',
            '<part id="P1">']

    previous_key = None
    full_clefs = max((m.clefs for m in score.measures), key=len, default=("G",))
    previous_clefs = ()
    # Use the equivalent shift within half an octave when spelling chord shapes.
    capo_shift = (6 - capo_fret) % 12 - 6
    write_chord = partial(_chord_xml, color=chord_color, capo_color=capo_color)
    if capo_fret and capo_prefer:
        capo = partial(transpose_chord_chromatically, semitones=capo_shift, flats=capo_prefer < 0)
        write_chord = partial(write_chord, capo=capo)
    auto_prefer = prefer if capo_prefer is None else 0
    for index, measure in enumerate(score.measures):
        measure_chord = write_chord
        if capo_fret and not capo_prefer:
            dfifths = choose_dfifths((measure.key_fifths,), capo_shift, auto_prefer)
            capo = partial(transpose_chord, semitones=capo_shift, dfifths=dfifths)
            measure_chord = partial(write_chord, capo=capo)
        out += _measure_xml(score, measure, first=index == 0, previous_key=previous_key,
                            previous_clefs=previous_clefs, full_clefs=full_clefs,
                            write_chord=measure_chord)
        previous_key = measure.key_fifths
        previous_clefs = measure.clefs
    out += ["</part>", "</score-partwise>"]
    return "\n".join(out)


def _color_attribute(color: Optional[str]) -> str:
    return f" color={quoteattr(color.upper())}" if color else ""


def _measure_xml(score: Score, m: Measure, first: bool, previous_key: Optional[int],
                 previous_clefs: Tuple[str, ...], full_clefs: Tuple[str, ...],
                 write_chord: Callable[[Chord, str, int], str]) -> List[str]:
    out = [f'<measure number="{m.number}">']
    staff_count = len(full_clefs)
    multi_staff = staff_count > 1
    # Keep the lead and lower voices on the same staff numbers when a section adds upper voices.
    active = (1, *range(staff_count - len(m.clefs) + 2, staff_count + 1))
    if m.starts_page and not first:
        out.append('<print new-page="yes"/>')
    elif m.starts_system and not first:
        out.append('<print new-system="yes"/>')
    attrs = f"<divisions>{DIVISIONS}</divisions>" if first else ""
    if m.key_fifths != previous_key:
        attrs += f"<key><fifths>{m.key_fifths}</fifths></key>"
    if first:
        symbol = ' symbol="common"' if (score.beats, score.beat_type) == (4, 4) else ""
        attrs += f"<time{symbol}><beats>{score.beats}</beats><beat-type>{score.beat_type}</beat-type></time>"
        if multi_staff:
            attrs += f"<staves>{staff_count}</staves>"
    if m.clefs != previous_clefs:
        clefs = dict(zip(active, m.clefs))
        for staff, default_clef in enumerate(full_clefs, start=1):
            clef = clefs.get(staff, default_clef)
            number = f' number="{staff}"' if multi_staff else ""
            line = 4 if clef == "F" else 2
            attrs += f"<clef{number}><sign>{clef}</sign><line>{line}</line></clef>"
        if staff_count != len(m.clefs) or previous_clefs and len(previous_clefs) != len(m.clefs):
            for staff in range(1, staff_count + 1):
                visible = "yes" if staff in active else "no"
                attrs += f'<staff-details number="{staff}" print-object="{visible}"/>'
    if attrs:
        out.append(f"<attributes>{attrs}</attributes>")
    if m.repeat_start:
        out.append('<barline location="left"><bar-style>heavy-light</bar-style>'
                   '<repeat direction="forward"/></barline>')

    if m.section_title:
        out.append('<direction placement="above"><direction-type>'
                   f'<words>{escape(m.section_title)}</words></direction-type></direction>')
    for mark in m.staff_marks:
        placement = "below" if mark.boxed else "above"
        enclosure = ' enclosure="rectangle"' if mark.boxed else ""
        staff_tag = f"<staff>{active[mark.staff - 1]}</staff>" if multi_staff else ""
        out.append(f'<direction placement="{placement}"><direction-type>'
                   f'<words{enclosure}>{escape(mark.text)}</words></direction-type>{staff_tag}</direction>')
    for change in m.chord_changes:
        staff_tag = f"<staff>{active[change.staff - 1]}</staff>" if multi_staff else ""
        out.append(write_chord(change.chord, staff_tag, change.offset))

    previous_duration = 0
    for staff, events in zip(active, m.staves):
        if previous_duration:
            out.append(f"<backup><duration>{previous_duration}</duration></backup>")
        shown = {}  # (letter, octave) -> alteration already in force on this staff
        staff_tag = f"<staff>{staff}</staff>" if multi_staff else ""
        for e in events:
            for chord in e.chords:
                out.append(write_chord(chord, staff_tag, 0))
            out.append(f"<note>{_note_body(e, m.key_fifths, shown, staff_tag)}</note>")
        previous_duration = sum(e.duration for e in events)

    if m.repeat_end:
        out.append('<barline location="right"><bar-style>light-heavy</bar-style>'
                   '<repeat direction="backward"/></barline>')
    out.append("</measure>")
    return out


def _chord_xml(chord: Chord, staff: str, offset: int, *, color: str,
               capo: Optional[Callable[[Chord], Chord]] = None, capo_color: str = "") -> str:
    words = escape(format_chord(chord))
    shape_words = ""
    position = ""
    if capo is not None:
        # The shared height aligns the pairs across the system. The newline keeps each pair together.
        position = ' default-y="30"'
        shape = escape(format_chord(capo(chord)))
        if capo_color != color:
            shape_words = f'<words font-weight="bold"{capo_color}{position}>{shape}</words>'
            words = f"\n{words}"
            position = ""
        else:
            words = f"{shape}\n{words}"
    offset_tag = f"<offset>{offset}</offset>" if offset else ""
    return ('<direction placement="above"><direction-type>'
            f'{shape_words}<words font-weight="bold"{color}{position}>{words}</words>'
            f"</direction-type>{offset_tag}{staff}</direction>")


def _note_body(e: Event, key_fifths: int, shown: dict, staff_tag: str) -> str:
    kind = NOTE_TYPE_BY_VALUE[e.value]
    dot = "<dot/>" if e.dotted else ""
    if e.is_rest:
        return f"<rest/><duration>{e.duration}</duration><type>{kind}</type>{dot}{staff_tag}"
    p = e.pitch
    alter = f"<alter>{p.alter}</alter>" if p.alter else ""
    in_force = shown.get((p.letter, p.octave), key_alter(p.letter, key_fifths))
    accidental = f"<accidental>{_ACCIDENTAL[p.alter]}</accidental>" if p.alter != in_force else ""
    shown[(p.letter, p.octave)] = p.alter
    beams = "".join(f'<beam number="{level}">{state}</beam>' for level, state in e.beams)
    lyrics = "".join(
        f'<lyric number="{verse}"><syllabic>{ly.syllabic}</syllabic><text>{escape(ly.text)}</text></lyric>'
        for verse, ly in sorted(e.lyrics.items()))
    ties = (["stop"] if e.tie_stop else []) + (["start"] if e.tie_start else [])
    tie_tags = "".join(f'<tie type="{kind}"/>' for kind in ties)
    notations = ("<notations>" + "".join(f'<tied type="{kind}"/>' for kind in ties)
                 + "</notations>") if ties else ""
    return (f"<pitch><step>{LETTERS[p.letter]}</step>{alter}<octave>{p.octave}</octave></pitch>"
            f"<duration>{e.duration}</duration>{tie_tags}<type>{kind}</type>"
            + dot + accidental + staff_tag + beams + notations + lyrics)

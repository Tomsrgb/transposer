"""Serialise a Score to MusicXML (the format MuseScore, Verovio and most editors read)."""
from __future__ import annotations

from typing import List, Optional, Tuple
from xml.sax.saxutils import escape, quoteattr

from .layout import DEFAULT_LAYOUT, LayoutOptions
from .model import DIVISIONS, NOTE_TYPE_BY_VALUE, Chord, Event, Measure, Score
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
    full_clefs = max((m.clefs for m in score.measures), key=len, default=("G",))
    previous_clefs = ()
    chord_color = f" color={quoteattr(layout.chord_color.upper())}" if layout.chord_color else ""
    for index, measure in enumerate(score.measures):
        out += _measure_xml(score, measure, first=index == 0, previous_key=previous_key,
                            previous_clefs=previous_clefs, full_clefs=full_clefs,
                            chord_color=chord_color)
        previous_key = measure.key_fifths
        previous_clefs = measure.clefs
    out += ["</part>", "</score-partwise>"]
    return "\n".join(out)


def _measure_xml(score: Score, m: Measure, first: bool, previous_key: Optional[int],
                 previous_clefs: Tuple[str, ...], full_clefs: Tuple[str, ...], chord_color: str) -> List[str]:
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
        offset = f"<offset>{change.offset}</offset>" if change.offset else ""
        staff_tag = f"<staff>{active[change.staff - 1]}</staff>" if multi_staff else ""
        out.append(_chord_xml(change.chord, chord_color, staff_tag, offset))

    previous_duration = 0
    for staff, events in zip(active, m.staves):
        if previous_duration:
            out.append(f"<backup><duration>{previous_duration}</duration></backup>")
        shown = {}  # (letter, octave) -> alteration already in force on this staff
        staff_tag = f"<staff>{staff}</staff>" if multi_staff else ""
        for e in events:
            for chord in e.chords:
                out.append(_chord_xml(chord, chord_color, staff_tag))
            out.append(f"<note>{_note_body(e, m.key_fifths, shown, staff_tag)}</note>")
        previous_duration = sum(e.duration for e in events)

    if m.repeat_end:
        out.append('<barline location="right"><bar-style>light-heavy</bar-style>'
                   '<repeat direction="backward"/></barline>')
    out.append("</measure>")
    return out


def _chord_xml(chord: Chord, color: str, staff: str, offset: str = "") -> str:
    return ('<direction placement="above"><direction-type>'
            f'<words font-weight="bold"{color}>{escape(format_chord(chord))}</words>'
            f"</direction-type>{offset}{staff}</direction>")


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

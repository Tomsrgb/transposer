"""End-to-end tests on generated and sample scores."""
from io import BytesIO
from xml.etree import ElementTree

import pytest

from scoretranspose.chord_sheet import convert_chord_sheet
from scoretranspose.cli import main
from scoretranspose.layout import DEFAULT_LAYOUT
from scoretranspose.model import Chord, ChordChange, Event, Lyric, Measure, Pitch, Score
from scoretranspose.musicxml import score_to_musicxml
from scoretranspose.pdf_import import ScoreImportError, import_score
from scoretranspose.service import bar_warnings, convert
from scoretranspose.staff_docx import render_staff_docx
from scoretranspose.transpose import transpose_score


@pytest.fixture(scope="module")
def score(sample_pdf):
    return import_score(sample_pdf)


def test_import_structure(score):
    assert score.title == "Noël des enfants du monde"
    assert (len(score.measures), len(score.notes)) == (18, 111)
    assert score.key_signatures() == [0, 1]
    assert bar_warnings(score) == []                      # every bar adds up to 4 beats


def test_import_first_bar(score):
    pitches = [(e.pitch.letter, e.pitch.alter, e.pitch.octave) for e in score.measures[0].events]
    assert pitches == [(5, 0, 4), (5, 0, 4), (0, 0, 5), (5, 0, 4), (6, 0, 4), (5, 0, 4), (4, 0, 4)]  # A A C A B A G
    assert [c for e in score.measures[0].events for c in e.chords][0].root == 5     # Lam
    assert score.measures[0].events[0].lyrics == {}       # the first bar has no lyrics


def test_repeats_and_lyrics(score):
    assert [m.number for m in score.measures if m.repeat_start] == [3]
    assert [m.number for m in score.measures if m.repeat_end] == [18]
    first_lyrics = [e.lyrics[1].text for m in score.measures[:3] for e in m.events if 1 in e.lyrics]
    assert first_lyrics[:4] == ["En", "fant", "de", "Pa"]


def test_transposition_roundtrip_is_lossless(score):
    back = transpose_score(transpose_score(score, 5), -5)
    assert score_to_musicxml(back) == score_to_musicxml(score)


def test_transposition_does_not_modify_input(score):
    before = score_to_musicxml(score)
    transpose_score(score, 3)
    assert score_to_musicxml(score) == before


def test_last_bar_accidental(score):
    up = transpose_score(score, 2)
    last = [e.pitch for e in up.measures[-1].events if e.pitch]
    assert Pitch(4, 1, 4) in last                         # the F# of the original becomes G#
    assert up.key_signatures() == [2, 3]
    assert "<accidental>sharp</accidental>" in score_to_musicxml(up)


def test_convert_produces_a_pdf(sample_pdf):
    with sample_pdf.open("rb") as f:
        result = convert(f, 2)
    assert result.pdf.startswith(b"%PDF")
    assert result.summary.key_changes == [(1, 3), (0, 2)]   # 1 sharp -> 3 sharps, then C -> 2 sharps
    assert len(result.preview_svgs) == 1 and result.preview_svgs[0].lstrip().startswith("<svg")
    assert len(result.original_svgs) == 1 and result.original_svgs != result.preview_svgs
    assert result.source_png.startswith(b"\x89PNG")
    assert "Transposed" not in result.original_svgs[0]            # the original side has no subtitle
    assert "Transposed +2 semitones" in result.musicxml


def test_unhonourable_preference_is_reported(sample_pdf):
    with sample_pdf.open("rb") as f:
        result = convert(f, -3, prefer=-1)      # flats preferred, but the first section would need 8 flats
    assert any("Flat key signatures are not possible" in w for w in result.summary.warnings)
    assert [warning.code for warning in result.warning_details] == ["too_many_flats"]
    assert [warning.message for warning in result.warning_details] == result.summary.warnings
    with sample_pdf.open("rb") as f:
        assert convert(f, 1, prefer=-1).summary.warnings == []     # +1: flats work (4 and 5 flats)


def test_import_rejects_non_music_pdfs(tmp_path):
    from reportlab.pdfgen import canvas
    path = tmp_path / "text.pdf"
    c = canvas.Canvas(str(path)); c.drawString(100, 700, "Hello"); c.save()
    with pytest.raises(ScoreImportError):
        import_score(str(path))
    bogus = tmp_path / "bogus.pdf"
    bogus.write_bytes(b"not a pdf")
    with pytest.raises(ScoreImportError):
        import_score(str(bogus))


def test_rendering_works_from_a_worker_thread(staff_pdf):
    """The web server converts in worker threads; Verovio must find its fonts there too."""
    from concurrent.futures import ThreadPoolExecutor
    with ThreadPoolExecutor(1) as pool, staff_pdf.open("rb") as f:
        assert pool.submit(convert, f, 2).result().pdf.startswith(b"%PDF")


def test_cli_conversion_with_generated_pdf(staff_pdf):
    musicxml = staff_pdf.with_suffix(".musicxml")
    assert main([str(staff_pdf), "-s", "2", "--musicxml", str(musicxml)]) == 0
    assert staff_pdf.with_name("Test score_transposed.pdf").read_bytes().startswith(b"%PDF")
    assert "Transposed +2 semitones" in musicxml.read_text(encoding="utf-8")


@pytest.mark.parametrize("export", [convert, convert_chord_sheet])
def test_python_exports_reject_fractional_capo_frets(export):
    with pytest.raises(ValueError, match="capo_fret must be an integer"):
        export(BytesIO(), 0, capo_fret=2.5)


def test_staff_docx_keeps_chord_changes_and_alternate_lyrics():
    from docx import Document

    first = Event("first", 16, pitch=Pitch(0, 0, 4), chords=[Chord(0)],
                  lyrics={1: Lyric("Hel", "begin"), 2: Lyric("Safe", "single")})
    second = Event("second", 16, pitch=Pitch(4, 0, 4),
                   lyrics={1: Lyric("lo", "end"), 2: Lyric("home", "single")})
    measure = Measure(1, 0, 0, [first, second],
                      chord_changes=(ChordChange(1, 0, Chord(0)), ChordChange(1, 16, Chord(4, bass=6))))
    score = Score(measures=[measure])
    word = render_staff_docx(score, DEFAULT_LAYOUT, capo_fret=0, prefer=0, capo_prefer=None)
    paragraphs = [" ".join(p.text.split()) for p in Document(BytesIO(word)).paragraphs]
    assert paragraphs == ["Do Sol/Si", "Hello", "Safe home"]
    assert render_staff_docx(Score(), DEFAULT_LAYOUT, capo_fret=0, prefer=0, capo_prefer=None) is None


def test_multistaff_export_keeps_bass_and_chord_onsets():
    melody = Event("melody", 32, pitch=Pitch(1, 0, 4))
    bass = Event("bass", 32, pitch=Pitch(6, -1, 2))
    first = Measure(1, 0, -1, [melody])
    second = Measure(1, 1, -1, [melody], starts_page=True, clefs=("G", "F"),
                     other_staves=([bass],), chord_changes=(ChordChange(1, 16, Chord(5, quality="7")),))
    score = transpose_score(Score(measures=[first, second]), 2)
    assert score.notes[-1].pitch == Pitch(0, 0, 3)
    assert bar_warnings(score) == []

    measures = ElementTree.fromstring(score_to_musicxml(score)).findall("part/measure")
    assert measures[0].findtext("attributes/staves") == "2"
    assert measures[0].find("attributes/staff-details[@number='2']").get("print-object") == "no"
    assert measures[1].find("attributes/staff-details[@number='2']").get("print-object") == "yes"
    assert measures[1].find("print").get("new-page") == "yes"
    assert measures[1].findtext("backup/duration") == "32"
    assert measures[1].findtext("direction/offset") == "16"
    assert measures[1].findtext("direction/direction-type/words") == "Si7"
    assert [note.findtext("staff") for note in measures[1].findall("note")] == ["1", "2"]

    capo_measure = ElementTree.fromstring(score_to_musicxml(score, capo_fret=2)).findall("part/measure")[1]
    chord = capo_measure.find("direction")
    assert chord.findtext("direction-type/words") == "La7\nSi7"
    assert chord.findtext("offset") == "16"
    assert chord.findtext("staff") == "1"

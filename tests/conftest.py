from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NumberObject
from reportlab.pdfgen import canvas


@pytest.fixture(scope="module")
def sample_pdf():
    path = Path(__file__).parent / "data" / "noel_des_enfants_du_monde.pdf"
    if not path.is_file():
        pytest.skip("Optional MuseScore fixture is missing. See the README testing instructions.")
    return path


@pytest.fixture
def staff_pdf(tmp_path):
    """A one-bar vector PDF with the font name and glyph map the importer expects."""
    drawing = BytesIO()
    page = canvas.Canvas(drawing, pagesize=(400, 400))
    page.drawString(60, 370, "Test score")
    page.drawString(60, 332, "Test lyricist")
    page.drawRightString(380, 332, "Test composer")
    for y in range(284, 301, 4):
        page.line(60, y, 340, y)
    page.line(340, 284, 340, 300)
    page.drawString(110, 312, "Do")
    page.drawString(110, 264, "Hello")
    page.setFont("Courier", 9)
    page.drawString(66, 288, "G")
    page.drawString(110, 292, "W")
    page.save()

    drawing.seek(0)
    writer = PdfWriter(clone_from=drawing)
    fonts = writer.pages[0]["/Resources"]["/Font"]
    music_font = next(ref.get_object() for ref in fonts.values() if ref.get_object()["/BaseFont"] == "/Courier")
    font_name = NameObject("/MScoreTest")
    music_font[NameObject("/BaseFont")] = font_name
    music_font[NameObject("/FontDescriptor")] = DictionaryObject({
        NameObject("/FontName"): font_name,
        NameObject("/FontBBox"): ArrayObject(NumberObject(n) for n in (0, -200, 600, 800)),
    })
    music_font[NameObject("/Encoding")] = DictionaryObject({
        NameObject("/BaseEncoding"): NameObject("/WinAnsiEncoding"),
        NameObject("/Differences"): ArrayObject([
            NumberObject(ord("G")), NameObject("/uniE19E"),  # treble clef
            NumberObject(ord("W")), NameObject("/uniE12B"),  # whole note
        ]),
    })
    path = tmp_path / "Test score.pdf"
    writer.write(path)
    return path

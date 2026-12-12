"""Tests of the HTTP API."""
from html.parser import HTMLParser
from io import BytesIO
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

from scoretranspose.web.app import app

client = TestClient(app)


def post(content, semitones="2", accidentals="auto", name="score.pdf", **settings):
    return client.post("/api/convert", files={"file": (name, content, "application/pdf")},
                       data={"semitones": semitones, "accidentals": accidentals, **settings})


def pdf_fill_colors(page):
    return {tuple(round(channel * 255) for channel in operands)
            for operands, op in page.get_contents().operations if op == b"rg"}


def test_index_and_static_files():
    page = client.get("/")
    assert "Score Transposer" in page.text
    assert 'id="dl-docx" class="button" href="#" hidden' in page.text
    assert '<span class="beta-badge" data-i18n>BETA</span>' in page.text
    assert '<select id="language">' in page.text
    assert '<option value="fr" lang="fr">Français</option>' in page.text
    assert page.headers["cache-control"] == "no-cache"
    assert client.get("/static/app.js").status_code == 200
    assert client.get("/static/i18n.js").status_code == 200


def test_staff_conversion_with_generated_pdf(staff_pdf):
    response = post(staff_pdf.read_bytes(), name="Test score.pdf")
    assert response.status_code == 200, response.text
    result = response.json()
    assert result["summary"]["bars"] == result["summary"]["notes"] == 1
    assert result["summary"]["warnings"] == []
    assert client.get(result["pdf_url"]).content.startswith(b"%PDF")
    assert b"<step>C</step>" in client.get(result["musicxml_url"]).content
    assert client.get(result["docx_url"]).content.startswith(b"PK")
    assert client.get(result["previews"]["source"][0]).content.startswith(b"\x89PNG")
    assert b"<svg" in client.get(result["previews"]["transposed"][0]).content


def test_extra_top_margin_moves_the_exported_title_without_moving_the_credits(staff_pdf):
    content = staff_pdf.read_bytes()
    baseline = post(content)
    expanded = post(content, extra_top_margin="15")
    assert baseline.status_code == expanded.status_code == 200

    def preview_margin(result, kind):
        svg = ElementTree.fromstring(client.get(result["previews"][kind][0]).content)
        margin = svg.find('.//{*}g[@class="page-margin"]')
        return margin.attrib["transform"]

    def pdf_header_positions(result):
        pdf = PdfReader(BytesIO(client.get(result["pdf_url"]).content))
        positions = {}

        def record_header(text, transform, matrix, *_):
            for label in ("Test score", "Test lyricist", "Test composer"):
                if label in text:
                    positions[label] = matrix[4] * transform[1] + matrix[5] * transform[3] + transform[5]

        pdf.pages[0].extract_text(visitor_text=record_header)
        return positions

    default, custom = baseline.json(), expanded.json()
    assert preview_margin(custom, "transposed") != preview_margin(default, "transposed")
    assert preview_margin(custom, "original") == preview_margin(default, "original")
    default_positions, custom_positions = pdf_header_positions(default), pdf_header_positions(custom)
    assert default_positions["Test score"] - custom_positions["Test score"] == pytest.approx(15 * 72 / 25.4, abs=0.1)
    for credit in ("Test lyricist", "Test composer"):
        assert custom_positions[credit] == pytest.approx(default_positions[credit], abs=0.1)


def test_export_fields_match_the_api_constraints():
    class ExportInputs(HTMLParser):
        def __init__(self):
            super().__init__()
            self.fields = {}
            self.color_fields = set()
            self.fieldsets = []
            self.in_transposition = False
            self.capo_field = None
            self.capo_accidentals = False

        def handle_starttag(self, tag, attrs):
            attributes = dict(attrs)
            if tag == "section":
                self.in_transposition = attributes.get("id") == "transposition"
            if self.in_transposition and tag == "input" and attributes.get("name") == "capo_fret":
                self.capo_field = attributes
            if self.in_transposition and tag == "select" and attributes.get("name") == "capo_accidentals":
                self.capo_accidentals = True
            if tag == "fieldset":
                self.fieldsets.append(attributes.get("id"))
            in_staff_settings = "export-settings" in self.fieldsets
            if in_staff_settings and tag == "input" and attributes.get("type") == "number":
                self.fields[attributes["name"]] = attributes
            if in_staff_settings and "data-color-field" in attributes:
                self.color_fields.add(attributes["data-color-field"])

        def handle_endtag(self, tag):
            if tag == "fieldset":
                self.fieldsets.pop()
            if tag == "section":
                self.in_transposition = False

    html = ExportInputs()
    html.feed(client.get("/").text)
    spec = client.get("/openapi.json").json()
    body = spec["paths"]["/api/convert"]["post"]["requestBody"]
    schema_name = body["content"]["multipart/form-data"]["schema"]["$ref"].rsplit("/", 1)[-1]
    properties = spec["components"]["schemas"][schema_name]["properties"]
    transposition_fields = {"semitones", "accidentals", "capo_fret", "capo_accidentals"}
    assert set(html.fields) | html.color_fields == set(properties) - {"file"} - transposition_fields
    assert html.capo_field is not None
    assert html.capo_accidentals
    for name, field in {**html.fields, "capo_fret": html.capo_field}.items():
        schema = properties[name]
        bounds = next(item for item in schema.get("anyOf", [schema]) if item["type"] == "integer")
        assert int(field["min"]) == bounds["minimum"]
        assert int(field["max"]) == bounds["maximum"]
        assert field.get("value", "") == str(schema.get("default", ""))


def test_convert_and_download(sample_pdf):
    from docx import Document

    r = post(sample_pdf.read_bytes(), "2", name="Noël des enfants.pdf", title_size="")
    assert r.status_code == 200, r.text
    body = r.json()
    docx = client.get(body["docx_url"])
    assert docx.status_code == 200
    assert ".docx" in docx.headers["content-disposition"]
    score_doc = Document(BytesIO(docx.content))
    paragraphs = [" ".join(paragraph.text.split()) for paragraph in score_doc.paragraphs]
    assert "Transposed +2 semitones" in paragraphs
    assert any("Enfant de Palestine" in paragraph for paragraph in paragraphs)
    assert any("Sim" in paragraph and "Fa#m" in paragraph for paragraph in paragraphs)
    assert not score_doc.inline_shapes
    assert body["summary"]["bars"] == 18 and body["summary"]["warnings"] == []
    pdf = client.get(body["pdf_url"] + "?download=true")
    assert pdf.content.startswith(b"%PDF")
    assert "attachment" in pdf.headers["content-disposition"] and "plus2" in pdf.headers["content-disposition"]
    assert "inline" in client.get(body["pdf_url"]).headers["content-disposition"]
    assert client.get(body["musicxml_url"]).text.startswith("<?xml")
    assert body["summary"]["key_changes"] == [[1, 3], [0, 2]]
    previews = body["previews"]
    assert client.get(previews["transposed"][0]).headers["content-type"] == "image/svg+xml"
    assert client.get(previews["original"][0]).headers["content-type"] == "image/svg+xml"
    source = client.get(previews["source"][0])
    assert source.headers["content-type"] == "image/png" and source.content.startswith(b"\x89PNG")
    assert client.get(f"/api/jobs/{body['id']}/preview/transposed/9").status_code == 404
    assert client.get(f"/api/jobs/{body['id']}/preview/other/1").status_code == 404


def test_chord_sheet_export_keeps_lyrics_and_has_its_own_downloads():
    from docx import Document
    from reportlab.pdfgen import canvas

    source = BytesIO()
    chart = canvas.Canvas(source)
    chart.setFont("Helvetica", 12)
    chart.drawString(45, 785, "Verse")
    chart.setFont("Helvetica-Bold", 13)
    chart.drawString(45, 740, "Em       C2       G/B")
    chart.drawString(320, 740, "D       C")
    chart.setFont("Helvetica", 12)
    chart.drawString(45, 722, "Walk past the river")
    chart.drawString(45, 704, "Unaccompanied words")
    chart.drawString(320, 722, "Come into the light")
    # The left chord row shares a baseline and font with a lyric in the right column.
    chart.drawString(45, 685, "Am      D")
    chart.drawString(320, 685, "A song stays in this column")
    chart.drawString(45, 667, "Voices across the river")
    chart.drawString(320, 667, "The lyrics continue here")
    footer = "This note applies to both verses wherever they appear on the page."
    chart.drawString(45, 610, footer)
    chart.showPage()
    chart.showPage()
    chart.save()

    original_file = {"file": ("chart.pdf", source.getvalue(), "application/pdf")}
    response = client.post("/api/convert/chord-sheet", files=original_file, data={"semitones": "2"})
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["chords"] == 7
    assert body["musicxml_url"] is None
    assert client.get(f"/api/jobs/{body['id']}/musicxml").status_code == 404
    for kind in ("source", "transposed"):
        assert len(body["previews"][kind]) == 1
        assert client.get(body["previews"][kind][0]).status_code == 200
    pdf = PdfReader(BytesIO(client.get(body["pdf_url"]).content))
    assert len(pdf.pages) == 1
    text = pdf.pages[0].extract_text()
    for expected in ("Transposed +2 semitones", "F#m", "D2", "A/C#", "Bm", "Walk past the river", "Come into the light",
                     "A song stays in this column"):
        assert expected in text
    rejected_staff = post(source.getvalue())
    assert rejected_staff.status_code == 422
    rejection = rejected_staff.json()
    assert rejection["detail"].startswith("No supported music staves found on page 1.")
    assert rejection["diagnostic"]["code"] == "no_supported_staves"
    assert rejection["diagnostic"]["values"] == {"page": 1}

    styled = client.post(
        "/api/convert/chord-sheet", files=original_file,
        data={"semitones": "2", "chord_size": "24", "chord_color": "#5600aa",
              "lyric_size": "22", "lyric_color": "#006633"},
    )
    assert styled.status_code == 200, styled.text
    styled_body = styled.json()
    svg = ElementTree.fromstring(client.get(styled_body["previews"]["transposed"][0]).content)
    words = {element.text: element.attrib for element in svg.findall("{*}text")}
    assert (words["F#m"]["font-size"], words["F#m"]["fill"]) == ("24", "#5600aa")
    assert (words["Walk"]["font-size"], words["Walk"]["fill"]) == ("22", "#006633")
    assert (words["Verse"]["font-size"], words["Verse"]["fill"]) == ("12", "#000000")
    assert (words["Unaccompanied"]["font-size"], words["Unaccompanied"]["fill"]) == ("22", "#006633")
    assert float(words["Walk"]["y"]) - float(words["F#m"]["y"]) > 18
    styled_pdf = PdfReader(BytesIO(client.get(styled_body["pdf_url"]).content))
    assert "F#m" in styled_pdf.pages[0].extract_text()
    styled_doc = Document(BytesIO(client.get(styled_body["docx_url"]).content))
    runs = [run for paragraph in styled_doc.paragraphs for run in paragraph.runs]
    chord = next(run for run in runs if run.text == "F#m")
    lyric = next(run for run in runs if run.text == "Walk")
    assert (chord.font.size.pt, str(chord.font.color.rgb)) == (24, "5600AA")
    assert (lyric.font.size.pt, str(lyric.font.color.rgb)) == (22, "006633")

    capo = client.post("/api/convert/chord-sheet", files=original_file,
                       data={"semitones": "2", "capo_fret": "2", "chord_color": "#5600aa",
                             "capo_chord_color": "#006633"})
    assert capo.status_code == 200, capo.text
    capo_body = capo.json()
    assert capo_body["summary"]["chords"] == body["summary"]["chords"]
    capo_pdf = PdfReader(BytesIO(client.get(capo_body["pdf_url"]).content))
    capo_text = capo_pdf.pages[0].extract_text()
    for expected in ("Guitar capo 2", "F#m (Em)", "A/C# (G/B)", "Walk past the river"):
        assert expected in capo_text
    capo_svg = ElementTree.fromstring(client.get(capo_body["previews"]["transposed"][0]).content)
    texts = {element.text: element for element in capo_svg.findall("{*}text")}
    assert texts["F#m"].get("fill") == "#5600aa"
    shape = texts["F#m"].find("{*}tspan")
    assert (shape.text, shape.get("fill")) == (" (Em)", "#006633")
    assert texts["Guitar capo 2"].get("fill") == "#006633"
    assert float(texts["Transposed +2 semitones"].get("y")) < float(texts["Guitar capo 2"].get("y"))
    assert {(86, 0, 170), (0, 102, 51)} <= pdf_fill_colors(capo_pdf.pages[0])
    doc = client.get(capo_body["docx_url"])
    assert doc.status_code == 200
    assert doc.headers["content-type"] == "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    assert doc.headers["content-disposition"] == 'attachment; filename="chart_plus2.docx"'
    chart_doc = Document(BytesIO(doc.content))
    paragraphs = [paragraph.text for paragraph in chart_doc.paragraphs]
    assert any("Transposed +2 semitones" in text for text in paragraphs)
    assert any("Walk past the river" in text for text in paragraphs)
    assert any("F#m (Em)" in text and "A/C# (G/B)" in text and "\t" in text for text in paragraphs)
    left_lyric = next(paragraph for paragraph in chart_doc.paragraphs if "Walk past the river" in paragraph.text)
    right_lyric = next(paragraph for paragraph in chart_doc.paragraphs if "Come into the light" in paragraph.text)
    assert left_lyric.text.strip() == "Walk past the river"
    assert right_lyric.text.strip() == "Come into the light"
    assert left_lyric.paragraph_format.tab_stops[0].position == right_lyric.paragraph_format.tab_stops[0].position
    reading_order = [text.strip() for text in paragraphs]
    assert reading_order.index("Voices across the river") < reading_order.index("Come into the light")
    assert reading_order[-1] == footer
    runs = [run for paragraph in chart_doc.paragraphs for run in paragraph.runs]
    assert next(str(run.font.color.rgb) for run in runs if run.text == "F#m") == "5600AA"
    assert next(str(run.font.color.rgb) for run in runs if run.text == " (Em)") == "006633"
    assert next(str(run.font.color.rgb) for run in runs if run.text == "Guitar capo 2") == "006633"

    flats = client.post("/api/convert/chord-sheet", files=original_file,
                        data={"semitones": "2", "accidentals": "sharps", "capo_fret": "3",
                              "capo_accidentals": "flats"})
    assert flats.status_code == 200, flats.text
    flats_pdf = PdfReader(BytesIO(client.get(flats.json()["pdf_url"]).content))
    assert "A/C# (Gb/Bb)" in flats_pdf.pages[0].extract_text()

    rejected = client.post("/api/convert/chord-sheet", files=original_file,
                           data={"semitones": "2", "chord_color": "red", "lyric_size": "25", "capo_fret": "13"})
    assert rejected.status_code == 422
    assert {error["loc"][-1] for error in rejected.json()["detail"]} == {"chord_color", "lyric_size", "capo_fret"}


def test_chord_sheet_docx_stacks_columns_with_staggered_rows():
    from docx import Document
    from reportlab.pdfgen import canvas

    source = BytesIO()
    chart = canvas.Canvas(source, pagesize=(500, 350))
    chart.drawCentredString(250, 325, "The River Song")
    chart.drawString(35, 285, "Em        G")
    chart.drawString(35, 267, "Walk toward the river")
    chart.drawString(35, 244, "Watch the light")
    chart.drawString(290, 276, "D         C")
    chart.drawString(290, 258, "Sing across the valley")
    chart.drawString(290, 235, "Voices in the night")
    chart.save()

    response = client.post("/api/convert/chord-sheet",
                           files={"file": ("chart.pdf", source.getvalue(), "application/pdf")},
                           data={"semitones": "0"})
    assert response.status_code == 200, response.text
    doc = Document(BytesIO(client.get(response.json()["docx_url"]).content))
    assert [paragraph.text.strip().replace("\t", " ") for paragraph in doc.paragraphs] == [
        "The River Song", "Em G", "Walk toward the river", "Watch the light",
        "D C", "Sing across the valley", "Voices in the night",
    ]


@pytest.mark.parametrize("shift,label", [("-1", "Transposed -1 semitone"), ("0", "")])
def test_chord_sheet_transposition_label_on_multiple_pages(shift, label):
    from docx import Document
    from reportlab.pdfgen import canvas

    source = BytesIO()
    chart = canvas.Canvas(source, pagesize=(400, 250))
    chart.drawString(30, 236, "Em")
    chart.drawString(30, 218, "Follow the river")
    chart.showPage()
    chart.drawString(30, 236, "Lyrics continue here")
    chart.save()

    response = client.post("/api/convert/chord-sheet",
                           files={"file": ("chart.pdf", source.getvalue(), "application/pdf")},
                           data={"semitones": shift})
    assert response.status_code == 200, response.text
    result = response.json()
    pdf = PdfReader(BytesIO(client.get(result["pdf_url"]).content))
    assert len(pdf.pages) == 2
    doc = Document(BytesIO(client.get(result["docx_url"]).content))
    assert sum(bool(paragraph.paragraph_format.page_break_before) for paragraph in doc.paragraphs) == 1
    assert any("Lyrics continue here" in paragraph.text for paragraph in doc.paragraphs)
    for page, url in zip(pdf.pages, result["previews"]["transposed"]):
        texts = ElementTree.fromstring(client.get(url).content).findall("{*}text")
        if label:
            assert label in page.extract_text()
            assert texts[0].text == label
            assert float(texts[1].get("y")) - float(texts[0].get("y")) > 12
        else:
            assert "Transposed" not in page.extract_text()
            assert all(not element.text.startswith("Transposed") for element in texts)


def test_staff_export_places_capo_shapes_above_the_sounding_chords(sample_pdf):
    response = post(sample_pdf.read_bytes(), semitones="2", capo_fret="2")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["key_changes"] == [[1, 3], [0, 2]]
    xml = ElementTree.fromstring(client.get(body["musicxml_url"]).text)
    chords = [words.text for words in xml.findall(".//direction/direction-type/words")]
    assert "Mim\nFa#m" in chords

    preview = ElementTree.fromstring(client.get(body["previews"]["transposed"][0]).content)
    first_system = preview.find('.//{*}g[@class="system"]')
    pairs = first_system.findall('.//{*}g[@class="dir"]/{*}text')
    assert len({pair.get("y") for pair in pairs}) == 1
    first = pairs[0]
    shape, sounding = first.findall('.//{*}tspan[@class="text"]')
    assert shape.find("{*}tspan").text == "Lam"
    assert sounding.find("{*}tspan").text == "Sim"
    assert first.get("x") == sounding.get("x")
    assert int(first.get("y")) < int(sounding.get("y"))
    assert "Guitar capo" not in client.get(body["previews"]["original"][0]).text

    pdf = PdfReader(BytesIO(client.get(body["pdf_url"]).content))
    pdf_text = pdf.pages[0].extract_text()
    assert "Guitar capo 2 (upper chords)" in pdf_text
    assert "Mim" in pdf_text and "Fa#m" in pdf_text


def test_staff_capo_spelling_is_independent_of_the_score_preference(sample_pdf):
    response = post(sample_pdf.read_bytes(), semitones="2", accidentals="sharps",
                    capo_fret="1", capo_accidentals="flats")
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["summary"]["key_changes"] == [[1, 3], [0, 2]]
    xml = ElementTree.fromstring(client.get(body["musicxml_url"]).text)
    assert xml.findtext(".//direction/direction-type/words") == "Sibm\nSim"
    pdf = PdfReader(BytesIO(client.get(body["pdf_url"]).content))
    assert "Sibm" in pdf.pages[0].extract_text()


def test_staff_capo_color_applies_to_the_upper_chords_and_fret_indication(sample_pdf):
    from docx import Document

    response = post(sample_pdf.read_bytes(), capo_fret="2", chord_color="#842b64",
                    capo_chord_color="#006633", title_size="22")
    assert response.status_code == 200, response.text
    body = response.json()
    xml = ElementTree.fromstring(client.get(body["musicxml_url"]).content)
    words = xml.findall(".//direction/direction-type/words")
    assert [(word.text.strip(), word.get("color")) for word in words[:2]] == [
        ("Lam", "#006633"), ("Sim", "#842B64"),
    ]
    preview = ElementTree.fromstring(client.get(body["previews"]["transposed"][0]).content)
    first_system = preview.find('.//{*}g[@class="system"]')
    pairs = first_system.findall('.//{*}g[@class="dir"]/{*}text')
    assert len({pair.get("y") for pair in pairs}) == 1
    shape, sounding = pairs[0].findall('{*}tspan[@class="rend"]')
    assert (shape.get("fill"), sounding.get("fill")) == ("#006633", "#842B64")
    lower_line = sounding.find('{*}tspan[@y]')
    assert int(lower_line.get("y")) > int(pairs[0].get("y"))
    header = preview.find('.//{*}g[@class="pgHead"]')
    assert any("Guitar capo 2" in "".join(span.itertext()) for span in header.findall('.//{*}tspan[@fill="#006633"]'))
    pdf = PdfReader(BytesIO(client.get(body["pdf_url"]).content))
    assert "Guitar capo 2" in pdf.pages[0].extract_text()
    assert {(132, 43, 100), (0, 102, 51)} <= pdf_fill_colors(pdf.pages[0])
    doc = Document(BytesIO(client.get(body["docx_url"]).content))
    runs = [run for paragraph in doc.paragraphs for run in paragraph.runs]
    assert any("Sim (Lam)" in paragraph.text for paragraph in doc.paragraphs)
    for text, color in (("Sim", "842B64"), (" (Lam)", "006633"), ("Guitar capo 2", "006633")):
        assert next(str(run.font.color.rgb) for run in runs if run.text == text) == color


def test_export_settings_change_the_rendered_title_and_staff_position(sample_pdf):
    content = sample_pdf.read_bytes()
    baseline = post(content, title_size="14", extra_title_gap="0")
    resized = post(content, title_size="26", extra_title_gap="0")
    customized = post(content, title_size="26", extra_title_gap="5")
    assert baseline.status_code == resized.status_code == customized.status_code == 200

    def preview_metrics(response, kind="transposed"):
        url = response.json()["previews"][kind][0]
        svg = ElementTree.fromstring(client.get(url).content)
        title = next(span for span in svg.iterfind(".//{*}tspan") if span.text == "Noël des enfants du monde")
        staff_line = svg.find('.//{*}g[@class="staff"]/{*}path')
        return int(title.attrib["font-size"].removesuffix("px")), int(staff_line.attrib["d"].split()[1])

    baseline_size, _ = preview_metrics(baseline)
    resized_size, resized_staff_y = preview_metrics(resized)
    custom_size, custom_staff_y = preview_metrics(customized)
    assert custom_size == resized_size > baseline_size
    assert custom_staff_y > resized_staff_y
    assert preview_metrics(customized, "original") == preview_metrics(baseline, "original")
    body = customized.json()
    assert client.get(body["pdf_url"]).content.startswith(b"%PDF")
    musicxml = ElementTree.fromstring(client.get(body["musicxml_url"]).content)
    assert musicxml.find("credit/credit-words").attrib["font-size"] == "26"


def test_staff_chord_color_reaches_the_pdf_preview_and_musicxml(sample_pdf):
    response = post(sample_pdf.read_bytes(), chord_color="#842b64", title_size="20")
    assert response.status_code == 200, response.text
    body = response.json()
    xml = ElementTree.fromstring(client.get(body["musicxml_url"]).content)
    chords = xml.findall(".//direction/direction-type/words")
    assert chords and all(chord.get("color") == "#842B64" for chord in chords)
    assert all("color" not in lyric.attrib for lyric in xml.findall(".//lyric"))

    preview = ElementTree.fromstring(client.get(body["previews"]["transposed"][0]).content)
    assert len(preview.findall('.//{*}g[@class="dir"]//{*}tspan[@fill="#842B64"]')) == len(chords)
    original = client.get(body["previews"]["original"][0]).text
    assert "#842B64" not in original

    pdf = PdfReader(BytesIO(client.get(body["pdf_url"]).content))
    assert (132, 43, 100) in pdf_fill_colors(pdf.pages[0])


def test_system_spacing_increases_the_gap_and_paginates_the_export(sample_pdf):
    content = sample_pdf.read_bytes()
    baseline = post(content, title_size="26")
    expanded = post(content, title_size="26", system_spacing="24")
    assert baseline.status_code == expanded.status_code == 200

    def systems_on_page(url):
        svg = ElementTree.fromstring(client.get(url).content)
        return svg.findall('.//{*}g[@class="system"]')

    def first_gap(systems):
        positions = [
            int(system.find('.//{*}g[@class="staff"]/{*}path').attrib["d"].split()[1])
            for system in systems[:2]
        ]
        return positions[1] - positions[0]

    def measure_counts(systems):
        return [len(system.findall('.//{*}g[@class="measure"]')) for system in systems]

    baseline_systems = systems_on_page(baseline.json()["previews"]["transposed"][0])
    pages = expanded.json()["previews"]["transposed"]
    assert len(pages) > 1
    expanded_systems = [system for url in pages for system in systems_on_page(url)]
    assert first_gap(expanded_systems) > first_gap(baseline_systems)
    assert measure_counts(expanded_systems) == measure_counts(baseline_systems)
    pdf = client.get(expanded.json()["pdf_url"])
    assert len(PdfReader(BytesIO(pdf.content)).pages) == len(pages)


@pytest.mark.parametrize("kwargs,status", [
    ({"semitones": "12"}, 422), ({"semitones": "-12"}, 422), ({"accidentals": "weird"}, 422),
    ({"title_size": "37"}, 422), ({"extra_title_gap": "-1"}, 422),
    ({"extra_top_margin": "-1"}, 422), ({"extra_top_margin": "31"}, 422),
    ({"system_spacing": "-1"}, 422), ({"system_spacing": "25"}, 422),
    ({"capo_fret": "-1"}, 422), ({"capo_fret": "2.5"}, 422),
    ({"capo_accidentals": "invalid"}, 422),
    ({"capo_chord_color": "green"}, 422),
])
def test_validation(staff_pdf, kwargs, status):
    assert post(staff_pdf.read_bytes(), **kwargs).status_code == status


def test_rejects_non_pdf_and_non_score():
    invalid = post(b"hello")
    assert invalid.status_code == 422
    assert invalid.json()["detail"] == "Please choose a PDF file."
    assert invalid.json()["diagnostic"]["code"] == "invalid_pdf"
    r = post(b"%PDF-1.4 broken")
    assert r.status_code == 422 and r.json()["detail"]
    assert r.json()["diagnostic"]["code"] == "unreadable_pdf"


def test_unknown_job_is_404_and_path_traversal_is_blocked():
    assert client.get("/api/jobs/" + "0" * 32 + "/pdf").status_code == 404
    assert client.get("/api/jobs/..%2F..%2Fetc/pdf").status_code == 404

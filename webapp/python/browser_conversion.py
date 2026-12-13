"""Worker adapter for the shared conversion algorithms."""

from dataclasses import asdict, replace
from functools import partial
import json

import pdfplumber
from pdfplumber.utils.exceptions import PdfminerException
from pdfminer.pdfdocument import PDFPasswordIncorrect
from pdfminer.pdfexceptions import PDFException

from scoretranspose.chord_sheet import layout_chord_sheet, read_chord_sheet
from scoretranspose.chord_sheet_render import render_docx
from scoretranspose.layout import DEFAULT_LAYOUT, ChordSheetLayout, LayoutOptions, default_subtitle
from scoretranspose.musicxml import score_to_musicxml
from scoretranspose.pdf_import import ScoreImportError, read_score
from scoretranspose.render import _engraving_options, _keep_credits_in_place, _set_title_size
from scoretranspose.service import _bar_diagnostics, _preference_diagnostics, engraving_sections, key_changes
from scoretranspose.staff_docx import render_staff_docx
from scoretranspose.transpose import PREFER_AUTO, PREFER_FLATS, PREFER_SHARPS, transpose_score

PREFER = {"auto": PREFER_AUTO, "sharps": PREFER_SHARPS, "flats": PREFER_FLATS}
MAX_PAGES = 100


class BrowserConversion:
    def __init__(self, measure_text):
        self.measure_text = measure_text
        self.reset()

    def reset(self):
        self.models = {}
        self.detected = None

    def run(self, command, options_json):
        try:
            options = json.loads(options_json)
            mode = self._read(options["mode"])
            if command == "inspect":
                return json.dumps({"mode": mode})
            return json.dumps(self._convert(mode, options))
        except ScoreImportError as error:
            return json.dumps({"error": asdict(error.diagnostic)})

    def _read(self, mode):
        if mode == "auto" and self.detected:
            return self.detected
        if mode in self.models:
            return mode
        try:
            with pdfplumber.open("/source.pdf") as pdf:
                pages = len(pdf.pages)
                if pages == 0:
                    raise ScoreImportError("The PDF has no pages.", code="no_pages")
                if pages > MAX_PAGES:
                    raise ScoreImportError("This PDF has too many pages.", code="page_limit", max=MAX_PAGES)
                if mode == "auto":
                    mode, model = self._detect(pdf)
                    self.detected = mode
                else:
                    model = self._read_as(pdf, mode)
        except ScoreImportError:
            raise
        except (PdfminerException, PDFException, TypeError, ValueError, OSError, KeyError, IndexError) as error:
            cause = error.args[0] if isinstance(error, PdfminerException) and error.args else error
            if isinstance(cause, PDFPasswordIncorrect):
                raise ScoreImportError("Choose a PDF that opens without a password.", code="password_pdf") from error
            raise ScoreImportError("This file could not be read as a PDF.", code="unreadable_pdf") from error
        self.models[mode] = model
        return mode

    def _read_as(self, pdf, mode):
        if mode in self.models:
            return self.models[mode]
        if mode == "score":
            return read_score(pdf)
        return read_chord_sheet(pdf)

    def _detect(self, pdf):
        try:
            return "score", self._read_as(pdf, "score")
        except ScoreImportError as staff_error:
            if staff_error.diagnostic.code not in ("no_supported_staves", "no_notes"):
                raise
            try:
                return "chord-sheet", self._read_as(pdf, "chord-sheet")
            except ScoreImportError as chart_error:
                if staff_error.diagnostic.values.get("page", 1) > 1:
                    raise staff_error from chart_error
                raise ScoreImportError(
                    "Choose a vector MuseScore PDF or a text PDF with chords on separate lines above lyrics.",
                    code="unsupported_pdf",
                ) from chart_error

    def _convert(self, mode, options):
        shift = options["semitones"]
        prefer = options["accidentals"]
        capo_fret = options["capo_fret"]
        capo_prefer = options["capo_accidentals"]
        settings = options["layout"]
        if mode == "chord-sheet":
            chart = self.models[mode]
            pages = layout_chord_sheet(chart, shift, prefer, ChordSheetLayout(**settings),
                                       capo_fret=capo_fret, capo_prefer=capo_prefer,
                                       measure_text=self.measure_text)
            self._write_docx(render_docx(pages))
            return {
                "mode": mode, "indices": chart.indices, "pages": [asdict(page) for page in pages],
                "summary": {"chords": chart.chord_count, "semitones": shift}, "docx": True,
            }

        original = self.models[mode]
        result = replace(transpose_score(original, shift, PREFER[prefer]), subtitle=default_subtitle(shift))
        layout = LayoutOptions(**settings)
        capo = {"capo_fret": capo_fret, "prefer": PREFER[prefer], "capo_prefer": PREFER[capo_prefer]}
        serialize = partial(score_to_musicxml, **capo)
        docx = render_staff_docx(result, layout, measure_text=self.measure_text, **capo)
        self._write_docx(docx)
        diagnostics = _preference_diagnostics(result, PREFER[prefer]) + _bar_diagnostics(original)
        return {
            "mode": mode,
            "xml": serialize(result, layout),
            "transposed": self._sections(result, layout, serialize, bool(capo_fret)),
            "original": self._sections(original, DEFAULT_LAYOUT.for_original_preview(), score_to_musicxml, False),
            "title_size": layout.title_size,
            "extra_top_margin": layout.extra_top_margin,
            "indices": list(range(original.source_pages)),
            "docx": docx is not None,
            "summary": {
                "bars": len(result.measures), "notes": len(result.notes), "semitones": shift,
                "key_changes": key_changes(original, result),
                "warning_details": [asdict(diagnostic) for diagnostic in diagnostics],
            },
        }

    @staticmethod
    def _sections(score, layout, serialize, repaginate):
        sections = []
        for section, staff_count in engraving_sections(score):
            options = _engraving_options(layout, repaginate=repaginate)
            if staff_count > 1:
                options["spacingStaff"] = 8
            sections.append({"xml": serialize(section, layout), "options": options})
        return sections

    @staticmethod
    def _write_docx(content):
        if content is not None:
            with open("/result.docx", "wb") as output:
                output.write(content)

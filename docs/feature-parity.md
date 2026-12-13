# Browser features and reference tests

| Area | Browser implementation | Verification and differences |
| --- | --- | --- |
| PDF import | Picker, keyboard activation and drop, automatic detection and manual override, multi-page staff scores, variable staff counts and multiple chart sections | Uses pdfplumber with separate staff and chart importers. Generated two-page staff PDF and three-page chart with an empty page. An optional real MuseScore export exercises different embedded glyphs and drawing operators. |
| Score notation | Existing treble/bass and 4/4 handling, pitches, accidentals, measures, supported rests, whole through sixteenth notes, beams, dots, ties, repeats, lyrics and harmony | Uses the geometry-based reader and score model. Browser tests compare pitch, duration, key, harmony, lyric, page and staff structure. Existing reference limits still apply to scans, unsupported music fonts, multi-voice staves, slurs, tuplets and other meters. |
| Transposition | −11 to +11 semitones with +2 default, key spelling and bar warnings, capo 0–12 with independent spelling, and slash chords | Preserves the original theory and diagnostics. WebAssembly tests cover enharmonic choices, pitch, solfège and slash-chord parsing; browser tests match representative outputs against native Python. |
| Chart appearance | Chords above lyrics, anchors and gutters, sections, blank-page filtering, original text colors and type styles, independent size and color overrides | The worker handles detection, layout and Word column flattening. Browser PDFs use DejaVu Sans in the supported styles. Text outside the bundled font's glyph coverage may be missing or substituted. |
| Preview | Original PDF, rebuilt original for staff, and transposed pages; responsive comparison and live updates after the first conversion | Staff previews use Verovio SVG. PDF.js draws original and transposed chart pages lazily. |
| PDF exports | A4 staff notation with vector glyph paths and selectable text; page-sized chart PDFs with selectable text | Staff and chart PDF text, vector operators and rendered page content are exercised in browser tests. Font metrics and PDF producer metadata differ between renderers. |
| MusicXML and DOCX | Staff MusicXML and editable chords and lyrics for both modes when available; preserved control defaults and filename suffixes | The worker generates both formats. Tests compare XML structure and DOCX package text against Python-generated references. Staff music notation remains in MusicXML and PDF. |
| Safety limits | Local in-memory processing, 20 MB and 100 pages per document, engine deadline, actionable import messages | Production tests exercise invalid and unsupported files, offline processing and network requests consisting of static same-origin GETs. PDFs requiring passwords are unsupported. |
| Deployment and offline | Static build under a GitHub Pages subpath; opt-in offline assets and installable manifest | Tests serve the built site at a repository subpath. Actual GitHub deployment and native mobile installation are outside local verification. |

The tests use checked-in reference data from the original Python app. To test an additional
real MuseScore export, place the optional PDF at `webapp/tests/data/noel_des_enfants_du_monde.pdf`.
The Chromium project runs that case when the file is present. Set `MUSESCORE_REFERENCE_XML` to a
reference +2 MusicXML export to compare the entire extracted score.

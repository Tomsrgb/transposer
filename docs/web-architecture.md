# Standalone browser architecture

The browser app lives in `webapp/`. Vite builds its HTML, JavaScript, WebAssembly packages
and static resources. The Python conversion modules in `webapp/python/` run in Pyodide
inside the browser worker.

| Role | Dependency and decision |
| --- | --- |
| Staff and chart extraction | Pyodide 314.0.8 (MPL-2.0) runs pdfplumber 0.11.10 and pdfminer.six 20260107. The interpreter reads embedded font names, mappings, paths, strokes and coordinates for the existing MuseScore heuristics. It also preserves pdfplumber's per-word geometry, font and color for charts. |
| Music, layout and editable files | Python handles score and chord transposition, capo, diagnostics, MusicXML, chord-sheet layout and DOCX generation. Python-docx 1.2.0 (MIT) uses Pyodide's lxml wheel. jsPDF supplies text metrics to the layout functions. |
| Original previews | PDF.js 6.5.438 legacy distribution (Apache-2.0) draws visible original pages to bounded canvases. It has its own worker and bundled CMaps, font data and decoders. Positioned text alone could lose glyph identity and drawing information that the MuseScore importer needs. |
| Staff engraving | Verovio 6.4.1 (LGPL-3.0) runs in the conversion worker, using the score layout settings. The application loads the upstream WASM module when first needed and ships it separately. |
| Vector PDFs | jsPDF 4.2.1 and svg2pdf.js 2.9.0 (MIT) create selectable chart text and convert the engraved SVG paths and text to A4. Staff PDF conversion uses the browser DOM when the user downloads it and yields between pages. DejaVu Sans supplies the PDF's text glyphs and metrics for four styles. |
| Build and verification | Vite 6 builds JavaScript modules and the conversion worker with a relative base. Node prepares and verifies Python wheels by SHA-256. Playwright covers Chromium, Firefox and WebKit using a static server. |

The prototype read a local MuseScore export on both native Python and WebAssembly and recovered the
same 18 bars, 111 notes and title. The integrated browser suite compares the printed pitches,
durations, key signatures, staff counts, chords and lyrics against native results, including a
portable two-page multi-staff PDF. The optional local MuseScore PDF provides real embedded glyphs
and beams for an additional comparison. The test suite keeps the earlier native outputs as
reference data.
[Pyodide compatibility](https://pyodide.org/en/stable/usage/wasm-constraints.html) · [Verovio release](https://github.com/rism-digital/verovio/releases/tag/version-6.4.1) · [PDF.js browser builds](https://github.com/mozilla/pdf.js/wiki/Frequently-Asked-Questions) · [svg2pdf.js releases](https://github.com/yWorks/svg2pdf.js/releases)

## Data flow

1. The browser transfers a locally selected file's bytes to a dedicated worker. It validates the
   PDF signature and size, opens the document with pdfplumber, and caches the extracted model in
   worker memory. Automatic detection tries staff notation, then chart detection when appropriate.
2. Repeated conversions reuse the model and initialized engines. Python returns MusicXML with
   section-aware Verovio options, or a positioned chart with typography and capo runs. The worker
   also produces the DOCX and chart PDF.
3. The page shows local object URLs for engraved SVG previews and downloads. PDF.js lazily paints
   original and chart preview pages. A staff PDF download converts the same engraved pages to vector
   PDF. The exported notation remains vector-based, even when original or chart previews use PNGs.
4. Replacing a document frees its previews, model and worker file. A worker deadline bounds stalled
   conversions. Export and image URLs are revoked when their owning result is replaced.

The first visit loads the UI, and the first PDF loads the Python engine and wheels. PDF.js preview
assets and Verovio load when used. The production directory is about 44 MB uncompressed, including
about 25 MB for Python and wheels and about 7 MB each for Verovio and PDF.js resources. Delivery
compression and cached assets affect transfer sizes. The added WASM footprint preserves the existing
geometry-based parser and its tested musical behavior.

## Privacy and offline use

The conversion worker reads only the same-origin application runtime assets. PDF.js receives
bytes via its data API. The form never posts file data, and the static page sets a Content Security
Policy for scripts, forms and connections. Staff preview SVG is generated from the shared model,
shown in an image context, and filtered before PDF export. Document bytes, previews and generated
exports live in memory until replaced or downloaded.

Offline use is opt-in. The service worker caches an exact, revisioned list of build assets only,
with per-site scope. A replacement cache activates after pages using the old worker close. An
interrupted install removes its partial cache so the active release can keep serving. Browser
storage eviction can remove the offline copy.

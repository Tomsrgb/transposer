# Score Transposer

Transpose a score exported from MuseScore or a text PDF with chords above lyrics.
Bands often find scores online that are not in the right key: load the PDF, pick the transposition, press a button.

## Quick start

Run these commands from the repository folder.

### Linux

Install Python 3.9 or newer, its virtual environment support, and Cairo. On Debian or Ubuntu:

```bash
sudo apt install python3-venv libcairo2
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e ".[web]"
scoretranspose-web
```

### Windows 10 (1809 or newer) or Windows 11

Install the x86-64 versions of [Python 3.12](https://www.python.org/downloads/windows/) and [MSYS2](https://www.msys2.org/).
Open **MSYS2 UCRT64** from the Start menu and run `pacman -Syu`. If the update asks you to close the
terminal, reopen **MSYS2 UCRT64** and run the update again. Then install the
[Cairo runtime](https://packages.msys2.org/packages/mingw-w64-ucrt-x86_64-cairo).

```bash
pacman -S --needed mingw-w64-ucrt-x86_64-cairo
```

Open **PowerShell** in the repository folder and run these commands.

```powershell
py -3.12 -m venv .venv
& .\.venv\Scripts\python.exe -m pip install -e ".[web]"
& .\.venv\Scripts\scoretranspose-web.exe
```

The app and CLI automatically look for Cairo in `C:\msys64\ucrt64\bin`. If you installed MSYS2
elsewhere, set `$env:CAIROCFFI_DLL_DIRECTORIES = 'D:\msys64\ucrt64\bin'` with your actual path
before starting either command in each new PowerShell session. You can skip virtual environment activation.

### Windows downloads

For sharing with someone who uses x64 Windows, send **ScoreTransposerSetup.exe** or **ScoreTransposer.exe**.
The installer adds a **Score Transposer** shortcut to the Start menu. The portable executable opens the same
app directly. Both include Python and the required libraries. Keep the console window open while you use
the app in your browser. Close the console or press **Ctrl+C** there to quit.

To make the downloads on Windows, install 64-bit Python 3.12 and the MSYS2 Cairo package from the Windows
instructions above, plus [Inno Setup](https://jrsoftware.org/inno-setup/downloads) 6.3 or newer. From the repository
folder in PowerShell, run:

```powershell
powershell -NoProfile -ExecutionPolicy RemoteSigned -File .\packaging\windows\build.ps1
```

The build writes both executables to `dist/`. Use `-PortableOnly` to build just the portable app without Inno Setup.
If you installed MSYS2 somewhere else, pass `-CairoDirectory 'D:\msys64\ucrt64\bin'` with your actual path.

You can also run **Build Windows downloads** from your repository’s **Actions** tab on GitHub.
After the workflow installs and tests the app, download the **ScoreTransposer-Windows-x64** artifact from the run.
The build produces unsigned executables.

### Using the app

Open <http://127.0.0.1:8000> if the browser did not open automatically. Press **Ctrl+C** in the terminal to stop the server.

1. **Score**: drop the PDF (or click to choose it), then choose **Staff notation (MuseScore)** or
   **Chord sheet (chords above lyrics)**.
2. **Transposition**: use − / + (one step = one semitone; 2 = one tone up) and optionally prefer sharps or flats.
   Use the **Capo** stepper to select a fret from 1 to 12, or use 0 for no capo.
   The capo chord spelling can use sharps or flats independently of the score settings.
   Staff scores show the shapes above the sounding chords and mark the fret near the title. Chord sheets
   show the shape in parentheses, such as `F#m (Em)` for capo 2.
3. In **PDF settings**, use **Spacing**, **Text settings**, and **Chord settings** to format the export, then
   create the PDF. Spacing controls are available for staff notation. The result shows the new key signature, download buttons
   (PDF, MusicXML and an editable chord-and-lyrics DOCX) and a **side-by-side comparison** for staff scores:
   - left: your original PDF (or, with the drop-down, the original *as read by the tool*, rebuilt without transposition);
   - right: the transposed score, with the same bars on each line so you can check line by line.

   If "as read by the tool" matches your PDF, the PDF was read correctly and the transposed version can be trusted.

   Both PDF formats have separate **Chord color** and **Capo chord color** settings. The capo fret indication
   follows the capo chord color.

   Chord sheets produce a selectable-text PDF that shows the semitone shift at the top of each page when transposed.
   The app shows previews of the source and transposed chart. The importer looks
   for rows of letter-name chord symbols (`Em`, `C2`, `G/B`) above the lyrics. The output keeps the source
   word positions and skips blank pages. Chord-sheet export settings let you override chord and lyric colors and
   font sizes independently. Click a color swatch, pick a custom color, or keep the original. Larger text can increase
   the row spacing and page height.
   In both modes, use **Download Doc** for an editable, single-column `.docx` with the transposed chords,
   lyrics, and capo annotations. Staff notation is omitted from this download.
   Upload it to Google Drive and open it with Google Docs to edit it.

To transpose from the command line on Linux, run the following in the activated environment.

```bash
scoretranspose score.pdf -s 2 --capo 2 -o score_plus2.pdf --musicxml score_plus2.musicxml
```

On Windows, use the same PowerShell session with Cairo configured.

```powershell
& .\.venv\Scripts\scoretranspose.exe score.pdf -s 2 --capo 2 -o score_plus2.pdf --musicxml score_plus2.musicxml
```

## Development and tests

Use the setup for your platform above, then install the test dependencies and run pytest.

```bash
python -m pip install -e ".[dev,web]"
python -m pytest -ra
```

```powershell
& .\.venv\Scripts\python.exe -m pip install -e ".[dev,web]"
& .\.venv\Scripts\python.exe -m pytest -ra
```

GitHub Actions runs the tests on Linux and Windows. The default suite generates PDFs for both conversion modes.
To also run the tests for the original sample score, place a copy of the vector PDF at
`tests/data/noel_des_enfants_du_monde.pdf`. Pytest reports those cases as skipped when the file is absent.

## Architecture

One document model in the middle; every other module reads or writes it and nothing else.

```
PDF ──pdf_import──▶ Score ──transpose──▶ Score ──musicxml──▶ MusicXML ──render──▶ PDF + SVG preview
                      ▲                                                    
                      └── (future) editor: change notes, lyrics, layout options and re-render
```

| Module | Responsibility | Knows about |
|---|---|---|
| `model.py` | `Score`, `Measure`, `Event` (note or rest, with stable `id`), `Chord`, `Lyric` | nothing else |
| `music.py` | Spelling and transposition maths, chord parsing/formatting | model |
| `pdf_import.py` | MuseScore vector PDF → `Score` (the only module that knows the PDF) | model, music |
| `transpose.py` | `Score` → new `Score` (pure function, input untouched) | model, music |
| `preview.py` | Picture of the user's original PDF (PDFium) for the comparison | pdf_import |
| `layout.py` | `LayoutOptions` (title/subtitle/credit sizes, header and system spacing, scale) | nothing |
| `musicxml.py` | `Score` → MusicXML | model, layout |
| `render.py` | MusicXML → SVG pages (`engrave`) and PDF (Verovio + cairosvg) | layout |
| `service.py` | `convert(pdf, semitones, ...)`: the one use case, shared by CLI and web | all of the above |
| `cli.py`, `web/app.py` | Thin adapters (command line, HTTP) | service |
| `web/static/` | Plain HTML/CSS/JS front end, no build step | HTTP API |

Decisions that keep the door open for editing:

- **The `Score` is the document, not the PDF.** The PDF is read once. Editing a note or a lyric later means changing the `Score` (events have stable ids such as `m3e2`) and rendering again.
- **Layout is separate from content.** Define engraving defaults in `LayoutOptions` and apply them in the MusicXML writer or renderer. To expose a numeric setting on the web, declare its form field in `_export_layout` and add the matching named HTML input. The browser submits named inputs automatically, and the web tests check that their limits and defaults match the API. The rebuilt original uses `LayoutOptions.for_original_preview()`.
- **MusicXML is the exchange format.** The download already lets you open the transposed score in MuseScore for any manual change.
- **Pure functions and a thin service layer.** No global state except Verovio's render lock, so everything is easy to test.

HTTP API (used by the page, usable from scripts):

Both conversion endpoints accept the optional multipart fields `capo_fret` (0–12, default 0),
`capo_chord_color` (`#RRGGBB`), and `capo_accidentals` (`auto`, `sharps` or `flats`).
If `capo_accidentals` is omitted, capo spelling follows
the score preference.

| Endpoint | Description |
|---|---|
| `POST /api/convert` | multipart: `file` (PDF), `semitones` (-11..11), `accidentals` (`auto`/`sharps`/`flats`), optional `title_size` (8–36 pt), optional `extra_top_margin` (0–30 mm added to each page's top margin, default 0, with lyricist and composer credits staying in place), optional `extra_title_gap` (0–11 staff spaces), optional `system_spacing` (0–24 staff spaces, default 2), optional `chord_color` (`#RRGGBB`). Spacing settings apply to the PDF and transposed preview. Returns JSON with summary, preview and download URLs. |
| `POST /api/convert/chord-sheet` | multipart: `file` (text PDF), `semitones` (-11..11), `accidentals` (`auto`/`sharps`/`flats`), optional `chord_color` and `lyric_color` (`#RRGGBB`), optional `chord_size` and `lyric_size` (8–24 pt) → JSON with chord count, preview, PDF and DOCX download URLs |
| `GET /api/jobs/{id}/pdf` | the PDF (`?download=true` to force a download) |
| `GET /api/jobs/{id}/musicxml` | the MusicXML |
| `GET /api/jobs/{id}/docx` | the editable chord-and-lyrics DOCX |
| `GET /api/jobs/{id}/preview/{kind}/{n}` | comparison pages: `kind` = `source` (PNG of your PDF), `original` (SVG, re-engraved without transposition) or `transposed` (SVG) |

Results (including your uploaded score's picture) are kept in the system temp folder for one hour, then deleted.

Staff conversions include `summary.warning_details` alongside `summary.warnings`. Conversion errors can include a `diagnostic` alongside `detail`. Each diagnostic provides a `code`, an English `message`, and `values` for use in a localized message.

## Limitations

- Staff notation input: **vector PDFs exported from MuseScore**. Chord sheets require selectable text
  and chords on separate lines above lyrics. Scans, photos, and chords embedded inline with lyrics require a different importer.
- Staff scores can span several pages and use multiple staves connected by a system barline. The importer
  reads one melodic line per staff in 4/4, with treble and bass clefs, sharps, flats, naturals, notes from
  sixteenths through whole notes, quarter and eighth rests, and ties it can match to adjacent notes.
  Other meters, simultaneous voices on the same staff, slurs, and tuplets are outside the supported notation.
- Chord qualities are kept as written; only roots and bass notes are transposed.
- The layout is rebuilt, not copied: it looks like the original, but spacing and fonts differ slightly.
- Always proofread the result against the original. Staves that do not add up to 4 beats in a bar are reported in the result.
- The web server is meant for local use: it has no login.

## Roadmap

1. Subtitle text and size settings in the page.
2. More notation in the importer (all note values and rests, ties, flats, other time signatures, several pages).
3. Highlight differences between the two sides and synchronise scrolling.
4. Optional in-browser rendering (Verovio WebAssembly) for an instant preview while changing the transposition.
5. Light editing (notes, lyrics) on top of the `Score` model; heavy editing via the MusicXML export in MuseScore.

# Score Transposer

Transpose a score exported from MuseScore or a text PDF with chords above lyrics.
Bands often find scores online that are not in the right key: load the PDF, pick the transposition, press a button.

## Use the app

Score Transposer runs in current Chrome, Edge, Firefox and Safari on desktop and mobile. Once
the repository owner enables GitHub Pages and the workflow deploys, open
`https://<owner>.github.io/<repository>/`. The deployed link also appears under
**Actions → Browser app and GitHub Pages**.

Drop a PDF or choose one from your device. The app detects supported MuseScore vector scores and
selectable-text chord sheets with chords above lyrics. You can also select either type manually.
Choose the shift, chord spelling, capo and layout, then create the result to compare the pages and
download the PDF, MusicXML (staff scores) or editable Word document (chords and lyrics).

The app reads PDFs and generates exports on your device. It requires no account or installed
software. Only application assets are fetched from the site. **Enable offline use** saves those
assets (about 44 MB) so you can reload and convert while offline. Uploaded scores and generated
files stay out of that cache.

See the [supported notation and file limits](#limitations).

## Development

Install Node.js 22.13 or newer on Linux, Windows or macOS. These commands work in a shell or in
PowerShell from the repository root. The build fetches pinned dependencies and emits static files
in `webapp/dist/`.

```sh
cd webapp
npm ci
npm run dev
```

Use the local URL printed by Vite. To build, preview or test the Pages version:

```sh
npm run build
npm run preview
npm test
npx playwright install chromium firefox webkit
npm run test:browser
```

Run the test commands in a separate terminal from the preview server. On Linux, add
`--with-deps` when installing Playwright browsers if the system libraries are missing.
The Playwright suite serves the production build under a repository subpath and exercises
the application with static assets only. See [deployment](docs/github-pages.md),
[architecture](docs/web-architecture.md) and [feature parity](docs/feature-parity.md).

## Limitations

- Staff input requires a vector PDF exported from MuseScore. The importer reads one melodic line
  per staff in 4/4, using treble or bass clef. It supports sharps, flats and naturals, whole through
  sixteenth notes, quarter and eighth rests, and ties it can match to adjacent notes. Other meters,
  simultaneous voices on one staff, slurs and tuplets fall outside the supported notation.
- Chord sheets require selectable text, with chord symbols on separate lines above lyrics.
  Scans, photos and password-protected PDFs require a different source.
- The app accepts PDFs up to 20 MB and 100 pages. PDF export uses bundled fonts and can differ from
  the source in spacing and font appearance. Compare the rebuilt score with the original before use.
- DOCX contains editable chords and lyrics. For staff notation, use PDF or MusicXML.

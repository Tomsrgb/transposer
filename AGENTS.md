# Repository Guidelines

## Project structure

- `webapp/` is the standalone GitHub Pages application. Its HTML entry point is
  `webapp/index.html`. Browser UI, workers, previews and vector PDF exports live in `webapp/src/`.
- `webapp/python/` contains the conversion code that runs in Pyodide. Keep PDF geometry
  in the importers, transposition in the score model and theory modules, and browser
  orchestration in `browser_conversion.py`.
- `webapp/tests/` contains portable fixtures, regression references and browser tests.
  `.github/workflows/deploy-pages.yml` builds, tests and deploys the static site.

## Development and testing

Run `npm ci`, `npm run dev`, `npm run build` and `npm test` from `webapp/`.
Use `npm run test:browser` after building. See the README for Playwright setup.
Keep runtime resources same-origin and use relative asset paths for GitHub Pages project sites.
Process PDFs locally. The service worker may cache application assets only.

Use four-space indentation for Python and two spaces for HTML, CSS and JavaScript.
Keep form names, defaults and limits aligned with the worker settings. Use generated documents
for portable tests. The optional MuseScore PDF in `webapp/tests/data/` is Git-ignored.

## Commits and pull requests

Use short, descriptive commit subjects. In pull requests, summarize the change, report the checks
you ran, link related issues and include screenshots for visible UI changes.

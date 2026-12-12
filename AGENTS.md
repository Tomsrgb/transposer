# Repository Guidelines

## Project Structure

- `scoretranspose/` contains the Python package. The staff pipeline imports MuseScore PDFs in `pdf_import.py`, transposes the `Score` model, and writes MusicXML in `musicxml.py` for rendering in `render.py`. Keep conversion orchestration in `service.py` and entry-point logic in `cli.py` and `web/app.py`.
- `chord_sheet.py` and `chord_sheet_render.py` handle text PDFs with chords above lyrics. `staff_docx.py` handles DOCX export for staff scores.
- `scoretranspose/web/static/` contains the plain HTML, CSS, and JavaScript served by FastAPI. Tests live in `tests/`, and `examples/` contains a sample MusicXML export.

## Development Commands

- Follow the [Linux and Windows setup in README.md](README.md#quick-start), including the native Cairo dependency. Install `".[dev,web]"` with the virtual environment's Python.
- `scoretranspose-web` starts the local web app at `http://127.0.0.1:8000`. The frontend has no build step.
- `scoretranspose score.pdf -s 2 -o score_plus2.pdf` runs the CLI and transposes a score up two semitones.

## Coding Style

Use four spaces for Python and two for HTML, CSS, and JavaScript blocks. Follow existing naming patterns such as `transpose_score` for Python functions, `LayoutOptions` for classes, `setupStepper` for JavaScript functions, and `capo-fret` for HTML IDs. Keep export form names, defaults, and limits aligned with the FastAPI fields. The repository has no configured formatter or linter.

## Linux and Windows Support

Maintain both operating systems for the CLI, web app, and all export formats. Use `pathlib` and `tempfile` for files, close file handles before renaming or removing files, and use explicit UTF-8 for text artifacts. Keep setup commands and native dependencies documented for both platforms. Check both jobs in the GitHub Actions matrix for changes to startup, filesystem behavior, or rendering.

## Testing

Run `python -m pytest -ra` with the virtual environment's Python, or target `tests/test_music.py` for music-theory unit tests. Name test files `test_*.py` and test functions `test_*`. Use generated PDFs for portable tests. The optional Git-ignored sample at `tests/data/noel_des_enfants_du_monde.pdf` enables additional pipeline and web tests. No coverage threshold is configured.

## Commits and Pull Requests

Use short, descriptive commit subjects, following examples like “Support files with multiple sheets.” In pull requests, summarize the change, report which checks you ran, link any related issue, and include screenshots for visible UI changes.

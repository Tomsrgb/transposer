"""Local web app: upload a MuseScore PDF, pick a transposition, get a new PDF.

    scoretranspose-web          # then open http://127.0.0.1:8000
"""
from __future__ import annotations

import asyncio
import io
import json
import logging
import re
import shutil
import tempfile
import time
import uuid
import webbrowser
from dataclasses import asdict
from pathlib import Path
from typing import Literal, Optional, Sequence, Union

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..chord_sheet import convert_chord_sheet
from ..diagnostics import Diagnostic
from ..layout import DEFAULT_LAYOUT, ChordSheetLayout, LayoutOptions
from ..music import MAX_CAPO_FRET
from ..pdf_import import ScoreImportError
from ..service import MAX_SEMITONES, MIN_SEMITONES, convert
from ..transpose import PREFER_AUTO, PREFER_FLATS, PREFER_SHARPS

log = logging.getLogger("scoretranspose.web")

STATIC_DIR = Path(__file__).parent / "static"
JOBS_DIR = Path(tempfile.gettempdir()) / "scoretranspose-jobs"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
JOB_TTL_SECONDS = 3600
PREFER = {"auto": PREFER_AUTO, "sharps": PREFER_SHARPS, "flats": PREFER_FLATS}
Accidentals = Literal["auto", "sharps", "flats"]
_JOB_ID = re.compile(r"^[0-9a-f]{32}$")
PREVIEW_KINDS = {
    "transposed": ("svg", "image/svg+xml"),
    "original": ("svg", "image/svg+xml"),
    "source": ("png", "image/png"),
}

app = FastAPI(title="Score Transposer")


# --- job storage: one temp folder per conversion, deleted after an hour ---------------------
def _purge_old_jobs() -> None:
    if not JOBS_DIR.exists():
        return
    for d in JOBS_DIR.iterdir():
        try:
            if d.is_dir() and time.time() - d.stat().st_mtime > JOB_TTL_SECONDS:
                shutil.rmtree(d, ignore_errors=True)
        except FileNotFoundError:
            continue


def _job_dir(job_id: str) -> Path:
    if not _JOB_ID.match(job_id) or not (JOBS_DIR / job_id).is_dir():
        raise HTTPException(404, "This result does not exist (any more). Please convert again.")
    return JOBS_DIR / job_id


def _download_name(original: Optional[str], semitones: int) -> str:
    stem = re.sub(r"[^\w\-]+", "_", Path(original or "score").stem).strip("_") or "score"
    return f"{stem}_{'plus' if semitones >= 0 else 'minus'}{abs(semitones)}"


# --- API ------------------------------------------------------------------------------------
_HEX_COLOR = r"^#[0-9a-fA-F]{6}$"


class _ConversionError(HTTPException):
    def __init__(self, status_code: int, code: str, message: str, **values: Union[str, int, None]):
        super().__init__(status_code, message)
        self.diagnostic = Diagnostic(code, message, values)


def _error_response(status_code: int, detail: str, diagnostic: Optional[Diagnostic]) -> JSONResponse:
    body = {"detail": detail}
    if diagnostic is not None:
        body["diagnostic"] = asdict(diagnostic)
    return JSONResponse(status_code=status_code, content=body)


@app.exception_handler(_ConversionError)
async def _handle_conversion_error(_, exc: _ConversionError):
    return _error_response(exc.status_code, exc.detail, exc.diagnostic)


@app.exception_handler(ScoreImportError)
async def _handle_import_error(_, exc: ScoreImportError):
    return _error_response(422, str(exc), exc.diagnostic)


def _export_layout(
    title_size: Optional[int] = Form(DEFAULT_LAYOUT.title_size, ge=8, le=36),
    extra_top_margin: int = Form(DEFAULT_LAYOUT.extra_top_margin, ge=0, le=30),
    extra_title_gap: int = Form(DEFAULT_LAYOUT.extra_title_gap, ge=0, le=11),
    system_spacing: int = Form(DEFAULT_LAYOUT.system_spacing, ge=0, le=24),
    chord_color: Optional[str] = Form(DEFAULT_LAYOUT.chord_color, pattern=_HEX_COLOR),
    capo_chord_color: Optional[str] = Form(DEFAULT_LAYOUT.capo_chord_color, pattern=_HEX_COLOR),
) -> LayoutOptions:
    return LayoutOptions(
        title_size=title_size,
        extra_top_margin=extra_top_margin,
        extra_title_gap=extra_title_gap,
        system_spacing=system_spacing,
        chord_color=chord_color,
        capo_chord_color=capo_chord_color,
    )


def _chord_sheet_layout(
    chord_color: Optional[str] = Form(None, pattern=_HEX_COLOR),
    chord_size: Optional[int] = Form(None, ge=8, le=24),
    lyric_color: Optional[str] = Form(None, pattern=_HEX_COLOR),
    lyric_size: Optional[int] = Form(None, ge=8, le=24),
    capo_chord_color: Optional[str] = Form(None, pattern=_HEX_COLOR),
) -> ChordSheetLayout:
    return ChordSheetLayout(chord_color=chord_color, chord_size=chord_size,
                            lyric_color=lyric_color, lyric_size=lyric_size, capo_chord_color=capo_chord_color)


def _uploaded_pdf(file: UploadFile, semitones: int, accidentals: str) -> io.BytesIO:
    if not MIN_SEMITONES <= semitones <= MAX_SEMITONES:
        raise _ConversionError(
            422, "shift_range", f"The transposition must be between {MIN_SEMITONES} and {MAX_SEMITONES} semitones.",
            min=MIN_SEMITONES, max=MAX_SEMITONES,
        )
    if accidentals not in PREFER:
        raise _ConversionError(422, "invalid_accidentals", "accidentals must be auto, sharps or flats.")
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise _ConversionError(413, "upload_too_large", "This file is too large (20 MB maximum).")
    if not data.startswith(b"%PDF"):
        raise _ConversionError(422, "invalid_pdf", "Please choose a PDF file.")
    return io.BytesIO(data)


def _save_job(filename: Optional[str], semitones: int, summary: dict, pdf: bytes,
              transposed: Sequence[str], source: Sequence[bytes], *,
              original: Sequence[str] = (), musicxml: Optional[str] = None,
              docx: Optional[bytes] = None) -> dict:
    _purge_old_jobs()
    job_id = uuid.uuid4().hex
    JOBS_DIR.mkdir(parents=True, exist_ok=True)
    previews = {}
    with tempfile.TemporaryDirectory(prefix=".pending-", dir=JOBS_DIR) as directory:
        folder = Path(directory)
        (folder / "score.pdf").write_bytes(pdf)
        if musicxml is not None:
            (folder / "score.musicxml").write_text(musicxml, encoding="utf-8")
        if docx is not None:
            (folder / "score.docx").write_bytes(docx)
        for kind, pages in (("transposed", transposed), ("original", original), ("source", source)):
            previews[kind] = []
            extension, _ = PREVIEW_KINDS[kind]
            for n, page in enumerate(pages, start=1):
                path = folder / f"{kind}-{n}.{extension}"
                path.write_bytes(page.encode("utf-8") if isinstance(page, str) else page)
                previews[kind].append(f"/api/jobs/{job_id}/preview/{kind}/{n}")
        (folder / "meta.json").write_text(json.dumps({"name": _download_name(filename, semitones)}))
        folder.rename(JOBS_DIR / job_id)

    return {
        "id": job_id,
        "summary": summary,
        "pdf_url": f"/api/jobs/{job_id}/pdf",
        "previews": previews,
        "musicxml_url": f"/api/jobs/{job_id}/musicxml" if musicxml is not None else None,
        "docx_url": f"/api/jobs/{job_id}/docx" if docx is not None else None,
    }


@app.post("/api/convert")
def convert_endpoint(file: UploadFile = File(...), semitones: int = Form(...),
                     accidentals: str = Form("auto"), capo_fret: int = Form(0, ge=0, le=MAX_CAPO_FRET),
                     capo_accidentals: Optional[Accidentals] = Form(None),
                     layout: LayoutOptions = Depends(_export_layout)):
    source = _uploaded_pdf(file, semitones, accidentals)
    try:
        result = convert(source, semitones, PREFER[accidentals], layout=layout, capo_fret=capo_fret,
                         capo_prefer=PREFER.get(capo_accidentals))
    except ScoreImportError:
        raise
    except Exception:
        log.exception("conversion failed")
        raise _ConversionError(500, "score_conversion_failed", "The conversion failed unexpectedly. Please try another PDF.")
    summary = asdict(result.summary)
    summary["warning_details"] = [asdict(warning) for warning in result.warning_details]
    return _save_job(file.filename, semitones, summary, result.pdf, result.preview_svgs,
                     result.source_pngs, original=result.original_svgs,
                     musicxml=result.musicxml, docx=result.docx)


@app.post("/api/convert/chord-sheet")
def convert_chord_sheet_endpoint(file: UploadFile = File(...), semitones: int = Form(...),
                                 accidentals: str = Form("auto"),
                                 capo_fret: int = Form(0, ge=0, le=MAX_CAPO_FRET),
                                 capo_accidentals: Optional[Accidentals] = Form(None),
                                 layout: ChordSheetLayout = Depends(_chord_sheet_layout)):
    source = _uploaded_pdf(file, semitones, accidentals)
    try:
        result = convert_chord_sheet(source, semitones, accidentals, layout=layout, capo_fret=capo_fret,
                                     capo_prefer=capo_accidentals)
    except ScoreImportError:
        raise
    except Exception:
        log.exception("chord sheet conversion failed")
        raise _ConversionError(500, "sheet_conversion_failed", "The chord sheet could not be converted. Please try another PDF.")
    summary = {"chords": result.chord_count, "semitones": semitones, "warnings": []}
    return _save_job(file.filename, semitones, summary, result.pdf, result.preview_svgs,
                     result.source_pngs, docx=result.docx)


@app.get("/api/jobs/{job_id}/pdf")
def get_pdf(job_id: str, download: bool = False):
    folder = _job_dir(job_id)
    name = json.loads((folder / "meta.json").read_text())["name"]
    return FileResponse(folder / "score.pdf", media_type="application/pdf", filename=f"{name}.pdf",
                        content_disposition_type="attachment" if download else "inline")


@app.get("/api/jobs/{job_id}/musicxml")
def get_musicxml(job_id: str):
    return _download_job_file(job_id, "musicxml", "application/vnd.recordare.musicxml+xml", "MusicXML")


@app.get("/api/jobs/{job_id}/docx")
def get_docx(job_id: str):
    return _download_job_file(
        job_id, "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "Word export",
    )


def _download_job_file(job_id: str, extension: str, media_type: str, label: str) -> FileResponse:
    folder = _job_dir(job_id)
    path = folder / f"score.{extension}"
    if not path.is_file():
        raise HTTPException(404, f"{label} is unavailable for this export.")
    name = json.loads((folder / "meta.json").read_text())["name"]
    return FileResponse(path, media_type=media_type, filename=f"{name}.{extension}")


@app.get("/api/jobs/{job_id}/preview/{kind}/{page}")
def get_preview(job_id: str, kind: str, page: int):
    if kind not in PREVIEW_KINDS:
        raise HTTPException(404, "No such preview.")
    extension, media_type = PREVIEW_KINDS[kind]
    path = _job_dir(job_id) / f"{kind}-{page}.{extension}"
    if not path.is_file():
        raise HTTPException(404, "No such page.")
    return FileResponse(path, media_type=media_type)


@app.get("/")
def index():
    return FileResponse(STATIC_DIR / "index.html", headers={"Cache-Control": "no-cache"})


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# --- entry point ----------------------------------------------------------------------------
def run(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> None:
    import uvicorn

    class LocalServer(uvicorn.Server):
        async def startup(self, sockets=None) -> None:
            await super().startup(sockets=sockets)
            if self.started and open_browser:
                active_port = self.servers[0].sockets[0].getsockname()[1]
                url_host = f"[{host}]" if ":" in host else host
                version = (STATIC_DIR / "index.html").stat().st_mtime_ns
                url = f"http://{url_host}:{active_port}/?v={version}"
                asyncio.get_running_loop().run_in_executor(None, webbrowser.open, url)

    LocalServer(uvicorn.Config(app, host=host, port=port)).run()


if __name__ == "__main__":
    run()

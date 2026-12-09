"""Local web app: upload a MuseScore PDF, pick a transposition, get a new PDF.

    scoretranspose-web          # then open http://127.0.0.1:8000
"""
from __future__ import annotations

import io
import json
import logging
import re
import shutil
import tempfile
import time
import uuid
import webbrowser
from pathlib import Path
from typing import Optional

from fastapi import Depends, FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from ..layout import DEFAULT_LAYOUT, LayoutOptions
from ..pdf_import import ScoreImportError
from ..service import MAX_SEMITONES, MIN_SEMITONES, convert
from ..transpose import PREFER_AUTO, PREFER_FLATS, PREFER_SHARPS

log = logging.getLogger("scoretranspose.web")

STATIC_DIR = Path(__file__).parent / "static"
JOBS_DIR = Path(tempfile.gettempdir()) / "scoretranspose-jobs"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
JOB_TTL_SECONDS = 3600
PREFER = {"auto": PREFER_AUTO, "sharps": PREFER_SHARPS, "flats": PREFER_FLATS}
_JOB_ID = re.compile(r"^[0-9a-f]{32}$")

app = FastAPI(title="Score Transposer")


# --- job storage: one temp folder per conversion, deleted after an hour ---------------------
def _purge_old_jobs() -> None:
    if not JOBS_DIR.exists():
        return
    for d in JOBS_DIR.iterdir():
        if d.is_dir() and time.time() - d.stat().st_mtime > JOB_TTL_SECONDS:
            shutil.rmtree(d, ignore_errors=True)


def _job_dir(job_id: str) -> Path:
    if not _JOB_ID.match(job_id) or not (JOBS_DIR / job_id).is_dir():
        raise HTTPException(404, "This result does not exist (any more). Please convert again.")
    return JOBS_DIR / job_id


def _download_name(original: str, semitones: int) -> str:
    stem = re.sub(r"[^\w\-]+", "_", Path(original or "score").stem).strip("_") or "score"
    return f"{stem}_{'plus' if semitones >= 0 else 'minus'}{abs(semitones)}"


# --- API ------------------------------------------------------------------------------------
def _export_layout(
    title_size: Optional[int] = Form(DEFAULT_LAYOUT.title_size, ge=8, le=36),
    extra_title_gap: int = Form(DEFAULT_LAYOUT.extra_title_gap, ge=0, le=11),
    system_spacing: int = Form(DEFAULT_LAYOUT.system_spacing, ge=0, le=24),
) -> LayoutOptions:
    return LayoutOptions(title_size=title_size, extra_title_gap=extra_title_gap, system_spacing=system_spacing)


@app.post("/api/convert")
def convert_endpoint(file: UploadFile = File(...), semitones: int = Form(...),
                     accidentals: str = Form("auto"), layout: LayoutOptions = Depends(_export_layout)):
    if not MIN_SEMITONES <= semitones <= MAX_SEMITONES:
        raise HTTPException(422, f"The transposition must be between {MIN_SEMITONES} and {MAX_SEMITONES} semitones.")
    if accidentals not in PREFER:
        raise HTTPException(422, "accidentals must be auto, sharps or flats.")
    data = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(data) > MAX_UPLOAD_BYTES:
        raise HTTPException(413, "This file is too large (20 MB maximum).")
    if not data.startswith(b"%PDF"):
        raise HTTPException(422, "Please choose a PDF file.")

    try:
        result = convert(io.BytesIO(data), semitones, PREFER[accidentals], layout=layout)
    except ScoreImportError as exc:
        raise HTTPException(422, str(exc))
    except Exception:
        log.exception("conversion failed")
        raise HTTPException(500, "The conversion failed unexpectedly. Please try another PDF.")

    _purge_old_jobs()
    job_id = uuid.uuid4().hex
    folder = JOBS_DIR / job_id
    folder.mkdir(parents=True)
    (folder / "score.pdf").write_bytes(result.pdf)
    (folder / "score.musicxml").write_text(result.musicxml, encoding="utf-8")
    for n, svg in enumerate(result.preview_svgs, start=1):
        (folder / f"transposed-{n}.svg").write_text(svg, encoding="utf-8")
    for n, svg in enumerate(result.original_svgs, start=1):
        (folder / f"original-{n}.svg").write_text(svg, encoding="utf-8")
    if result.source_png:
        (folder / "source-1.png").write_bytes(result.source_png)
    (folder / "meta.json").write_text(json.dumps({"name": _download_name(file.filename, semitones)}))

    s = result.summary
    return {
        "id": job_id,
        "summary": {"bars": s.bars, "notes": s.notes, "semitones": s.semitones,
                    "key_changes": s.key_changes, "warnings": s.warnings},
        "pdf_url": f"/api/jobs/{job_id}/pdf",
        "previews": {
            "transposed": [f"/api/jobs/{job_id}/preview/transposed/{n}" for n in range(1, len(result.preview_svgs) + 1)],
            "original": [f"/api/jobs/{job_id}/preview/original/{n}" for n in range(1, len(result.original_svgs) + 1)],
            "source": [f"/api/jobs/{job_id}/preview/source/1"] if result.source_png else [],
        },
        "musicxml_url": f"/api/jobs/{job_id}/musicxml",
    }


@app.get("/api/jobs/{job_id}/pdf")
def get_pdf(job_id: str, download: bool = False):
    folder = _job_dir(job_id)
    name = json.loads((folder / "meta.json").read_text())["name"]
    return FileResponse(folder / "score.pdf", media_type="application/pdf", filename=f"{name}.pdf",
                        content_disposition_type="attachment" if download else "inline")


@app.get("/api/jobs/{job_id}/musicxml")
def get_musicxml(job_id: str):
    folder = _job_dir(job_id)
    name = json.loads((folder / "meta.json").read_text())["name"]
    return FileResponse(folder / "score.musicxml", media_type="application/vnd.recordare.musicxml+xml",
                        filename=f"{name}.musicxml")


# kind -> (file extension, media type): "transposed" and "original" are SVG engravings, "source" is
# a picture of the uploaded PDF.
PREVIEW_KINDS = {"transposed": ("svg", "image/svg+xml"), "original": ("svg", "image/svg+xml"),
                 "source": ("png", "image/png")}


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
    return FileResponse(STATIC_DIR / "index.html")


app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")


# --- entry point ----------------------------------------------------------------------------
def run(host: str = "127.0.0.1", port: int = 8000, open_browser: bool = True) -> None:
    import uvicorn
    if open_browser:
        webbrowser.open(f"http://{host}:{port}")
    uvicorn.run(app, host=host, port=port)


if __name__ == "__main__":
    run()

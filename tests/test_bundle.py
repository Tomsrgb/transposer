"""Exercise the packaged executable when SCORETRANSPOSE_TEST_BUNDLE is set."""
import os
import re
import signal
import subprocess
import time
from pathlib import Path

import httpx
import pytest


@pytest.mark.skipif(not os.environ.get("SCORETRANSPOSE_TEST_BUNDLE"), reason="No packaged executable selected.")
def test_bundled_app_converts_a_staff_pdf(staff_pdf, tmp_path):
    executable = Path(os.environ["SCORETRANSPOSE_TEST_BUNDLE"]).resolve(strict=True)
    log_path = tmp_path / "server.log"
    env = os.environ.copy()
    env.pop("PYTHONPATH", None)
    env.pop("CAIROCFFI_DLL_DIRECTORIES", None)
    is_windows = os.name == "nt"
    with log_path.open("wb") as log:
        server = subprocess.Popen(
            [str(executable), "--port", "0", "--no-browser"],
            cwd=tmp_path, env=env, stdout=log, stderr=subprocess.STDOUT,
            creationflags=subprocess.CREATE_NEW_PROCESS_GROUP if is_windows else 0,
        )
    try:
        url = _server_url(server, log_path)
        with httpx.Client(base_url=url, timeout=30, trust_env=False) as client:
            index = client.get("/")
            assert index.status_code == 200 and "Score Transposer" in index.text
            for asset in ("style.css", "app.js", "i18n.js"):
                assert client.get(f"/static/{asset}").status_code == 200
            response = client.post(
                "/api/convert", data={"semitones": "2", "extra_top_margin": "10"},
                files={"file": (staff_pdf.name, staff_pdf.read_bytes(), "application/pdf")},
            )
            assert response.status_code == 200, log_path.read_text(encoding="utf-8", errors="replace")
            result = response.json()
            assert result["summary"]["notes"] == 1
            assert client.get(result["pdf_url"]).content.startswith(b"%PDF")
            assert b"<step>C</step>" in client.get(result["musicxml_url"]).content
            assert client.get(result["docx_url"]).content.startswith(b"PK")
            assert client.get(result["previews"]["source"][0]).content.startswith(b"\x89PNG")
            assert b"Test score" in client.get(result["previews"]["transposed"][0]).content
    finally:
        if server.poll() is None:
            try:
                if is_windows:
                    server.send_signal(signal.CTRL_BREAK_EVENT)
                else:
                    server.terminate()
                server.wait(timeout=10)
            except (OSError, subprocess.TimeoutExpired):
                if is_windows:
                    subprocess.run(["taskkill", "/PID", str(server.pid), "/T", "/F"], check=False)
                else:
                    server.kill()
                server.wait(timeout=10)


def _server_url(server, log_path):
    deadline = time.monotonic() + 60
    while server.poll() is None and time.monotonic() < deadline:
        log = log_path.read_text(encoding="utf-8", errors="replace")
        match = re.search(r"Uvicorn running on (http://127\.0\.0\.1:\d+)", log)
        if match:
            return match[1]
        time.sleep(0.2)
    pytest.fail(log_path.read_text(encoding="utf-8", errors="replace") or "The bundled server did not start.")

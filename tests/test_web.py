"""Tests of the HTTP API."""
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from scoretranspose.web.app import app

SAMPLE = Path(__file__).parent / "data" / "noel_des_enfants_du_monde.pdf"
client = TestClient(app)


def post(content, semitones="2", accidentals="auto", name="score.pdf"):
    return client.post("/api/convert", files={"file": (name, content, "application/pdf")},
                       data={"semitones": semitones, "accidentals": accidentals})


def test_index_and_static_files():
    assert "Score Transposer" in client.get("/").text
    assert client.get("/static/app.js").status_code == 200


def test_convert_and_download():
    r = post(SAMPLE.read_bytes(), "2", name="Noël des enfants.pdf")
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["summary"]["bars"] == 18 and body["summary"]["warnings"] == []
    pdf = client.get(body["pdf_url"] + "?download=true")
    assert pdf.content.startswith(b"%PDF")
    assert "attachment" in pdf.headers["content-disposition"] and "plus2" in pdf.headers["content-disposition"]
    assert "inline" in client.get(body["pdf_url"]).headers["content-disposition"]
    assert client.get(body["musicxml_url"]).text.startswith("<?xml")
    assert body["summary"]["key_changes"] == [[1, 3], [0, 2]]
    previews = body["previews"]
    assert client.get(previews["transposed"][0]).headers["content-type"] == "image/svg+xml"
    assert client.get(previews["original"][0]).headers["content-type"] == "image/svg+xml"
    source = client.get(previews["source"][0])
    assert source.headers["content-type"] == "image/png" and source.content.startswith(b"\x89PNG")
    assert client.get(f"/api/jobs/{body['id']}/preview/transposed/9").status_code == 404
    assert client.get(f"/api/jobs/{body['id']}/preview/other/1").status_code == 404


@pytest.mark.parametrize("kwargs,status", [
    ({"semitones": "12"}, 422), ({"semitones": "-12"}, 422), ({"accidentals": "weird"}, 422),
])
def test_validation(kwargs, status):
    assert post(SAMPLE.read_bytes(), **kwargs).status_code == status


def test_rejects_non_pdf_and_non_score():
    assert post(b"hello").status_code == 422
    r = post(b"%PDF-1.4 broken")
    assert r.status_code == 422 and r.json()["detail"]


def test_unknown_job_is_404_and_path_traversal_is_blocked():
    assert client.get("/api/jobs/" + "0" * 32 + "/pdf").status_code == 404
    assert client.get("/api/jobs/..%2F..%2Fetc/pdf").status_code == 404

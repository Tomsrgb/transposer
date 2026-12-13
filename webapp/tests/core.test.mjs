import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { test } from "node:test";
import { fileURLToPath, pathToFileURL } from "node:url";
import { conversionSettings, downloadName, validatePdf } from "../src/settings.js";
import { loadPythonRuntime } from "../src/python.js";
import { staffFixture, chordFixture } from "./fixtures.mjs";

test("normalizes matching form settings and rejects invalid values", () => {
  const staff = conversionSettings("score", { semitones: "-11", capo_fret: "12", title_size: "28", chord_color: "#2b5fd9" });
  assert.equal(staff.semitones, -11);
  assert.equal(staff.capo_fret, 12);
  assert.equal(staff.layout.title_size, 28);
  assert.equal(staff.layout.system_spacing, 2);
  assert.equal(staff.layout.chord_color, "#2b5fd9");
  assert.equal(conversionSettings("chord-sheet", { title_size: "999" }).layout.title_size, undefined);
  for (const input of [{ semitones: "12" }, { capo_fret: "1.5" }, { accidentals: "sharp" }, { chord_color: "blue" }]) {
    assert.throws(() => conversionSettings("score", input), (e) => e.diagnostic.code === "invalid_settings");
  }
});

test("validates PDF signature, size, and export naming", () => {
  assert.doesNotThrow(() => validatePdf(staffFixture()));
  assert.throws(() => validatePdf(Buffer.from("not a PDF")), (e) => e.diagnostic.code === "invalid_pdf");
  assert.throws(() => validatePdf(new Uint8Array(20 * 1024 * 1024 + 1)), (e) => e.diagnostic.code === "upload_too_large");
  assert.equal(downloadName("Été: test.pdf", -3), "Été_test_minus3");
  assert.equal(downloadName("score.pdf", 0), "score_plus0");
});

test("the WebAssembly runtime preserves music theory, glyph extraction and MusicXML", async () => {
  const python = await loadPythonRuntime({
    assets: fileURLToPath(new URL("../public/runtime/", import.meta.url)).replaceAll("\\", "/"),
    read: (path) => readFile(path),
    importModule: (path) => import(pathToFileURL(path).href),
  });
  python.FS.writeFile("/staff.pdf", staffFixture());
  python.FS.writeFile("/chords.pdf", chordFixture());
  const reference = JSON.parse(python.runPython(`
import json
import pdfplumber
from scoretranspose.chord_sheet import _CHORD, _transpose_symbol, read_chord_sheet
from scoretranspose.model import Pitch
from scoretranspose.music import choose_dfifths, format_chord, parse_chord, transpose_pitch
from scoretranspose.musicxml import score_to_musicxml
from scoretranspose.pdf_import import read_score
from scoretranspose.transpose import transpose_score

with pdfplumber.open("/staff.pdf") as document:
    score = read_score(document)
with pdfplumber.open("/chords.pdf") as document:
    chart = read_chord_sheet(document)
cases = {
    "enharmonic": [choose_dfifths([0], 6, prefer) for prefer in (1, -1)],
    "pitch": list(vars(transpose_pitch(Pitch(6, 0, 4), 2, 2)).values()),
    "solfege": format_chord(parse_chord("Si7/La")),
    "slash": _transpose_symbol("F#m/C#", _CHORD.fullmatch("F#m/C#"), 2, "flats"),
    "pages": chart.indices,
    "chords": chart.chord_count,
    "original": [len(score.measures), len(score.notes), score.source_pages],
    "xml": score_to_musicxml(transpose_score(score, 2)),
}
json.dumps(cases)
`));

  assert.deepEqual(reference.enharmonic, [6, -6]);
  assert.deepEqual(reference.pitch, [0, 1, 5]);
  assert.equal(reference.solfege, "Si7/La");
  assert.equal(reference.slash, "Abm/Eb");
  assert.deepEqual(reference.pages, [0, 2]);
  assert.equal(reference.chords, 4);
  assert.deepEqual(reference.original, [2, 6, 2]);
  assert.match(reference.xml, /<fifths>3<\/fifths>/);
  assert.match(reference.xml, /<staves>2<\/staves>/);
  assert.match(reference.xml, /<text>Été<\/text>/);
});

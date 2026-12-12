// Plain JavaScript on purpose: no build step for the MVP.
const $ = (id) => document.getElementById(id);
const fileInput = $("file"), drop = $("drop"), createBtn = $("create");
const inputMethod = $("input-method"), exportSettings = $("export-settings");
const chordSheetSettings = $("chord-sheet-settings");
let chosenFile = null;
let converting = false;

// ---- 1. choose a file ------------------------------------------------------------------
function setFile(file) {
  chosenFile = file;
  $("result").hidden = true;
  $("drop-text").textContent = file ? file.name : "Drop a PDF here, or click to choose one";
  drop.classList.toggle("has-file", !!file);
  createBtn.disabled = converting || !file;
}
fileInput.addEventListener("change", () => setFile(fileInput.files[0] || null));
drop.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); fileInput.click(); } });
["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("over"); }));
["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("over"); }));
drop.addEventListener("drop", (e) => { const f = e.dataTransfer.files[0]; if (f) setFile(f); });

// ---- 2. transposition ------------------------------------------------------------------
function setupStepper(input, describe) {
  const label = $(input.getAttribute("aria-describedby"));
  const min = Number(input.min);
  const max = Number(input.max);
  const clamp = (value) => Math.max(min, Math.min(max, value));
  const readValue = () => clamp(Math.trunc(input.valueAsNumber || 0));
  const updateLabel = () => { label.textContent = describe(readValue()); };
  const setValue = (value) => {
    input.value = clamp(value);
    updateLabel();
  };
  for (const button of input.parentElement.querySelectorAll("[data-step]")) {
    button.addEventListener("click", () => setValue(readValue() + Number(button.dataset.step)));
  }
  input.addEventListener("input", updateLabel);
  input.addEventListener("change", () => setValue(readValue()));
  updateLabel();
}
function describeShift(n) {
  if (n === 0) return "No change";
  const dir = n > 0 ? "up" : "down", a = Math.abs(n);
  const tones = a % 2 === 0 ? `${a / 2} tone${a === 2 ? "" : "s"}` : `${a} semitone${a === 1 ? "" : "s"}`;
  return `${tones} ${dir}`;
}
setupStepper($("semitones"), describeShift);
setupStepper($("capo-fret"), (fret) => fret === 0 ? "No capo" : `Fret ${fret}`);

// ---- 3. create -------------------------------------------------------------------------
function describeKey(fifths) {
  if (fifths === 0) return "no sharps or flats";
  const n = Math.abs(fifths);
  return `${n} ${fifths > 0 ? "sharp" : "flat"}${n === 1 ? "" : "s"}`;
}
// key_changes = [[before, after], ...] in score order (more than one entry = the score modulates)
const describeKeyChanges = (pairs) =>
  pairs.map(([a, b]) => `${describeKey(a)} → ${describeKey(b)}`).join(", then ");

function setStatus(html, isError = false) {
  $("status").innerHTML = html;
  $("status").classList.toggle("error", isError);
}
const escapeHtml = (s) => s.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

for (const range of document.querySelectorAll(".export-settings [data-unit]")) {
  const input = range.previousElementSibling;
  range.textContent = `${input.min}–${input.max} ${range.dataset.unit}`;
}
const colorPalettes = document.querySelectorAll("[data-color-field]");
for (const palette of colorPalettes) {
  const picker = $(palette.dataset.colorPicker);
  const options = $("color-presets").content.cloneNode(true);
  for (const radio of options.querySelectorAll('input[type="radio"]')) {
    radio.name = palette.id;
    const swatch = radio.nextElementSibling;
    if (swatch.classList.contains("color-swatch")) swatch.style.backgroundColor = radio.value;
    if (!radio.value && palette.dataset.defaultLabel) swatch.textContent = palette.dataset.defaultLabel;
  }
  picker.before(options);
  const refreshColor = () => {
    picker.hidden = palette.querySelector("input:checked")?.value !== "custom";
  };
  palette.addEventListener("change", refreshColor);
  refreshColor();
}

function refreshInputMethod() {
  const chart = inputMethod.value === "chord-sheet";
  $("result").hidden = true;
  setStatus("");
  exportSettings.hidden = chart;
  exportSettings.disabled = chart;
  chordSheetSettings.hidden = !chart;
  chordSheetSettings.disabled = !chart;
  $("accidentals-label").textContent = chart ? "Chord spelling" : "Key signatures";
  createBtn.textContent = chart ? "Create the transposed chord sheet" : "Create the transposed score";
}
inputMethod.addEventListener("change", refreshInputMethod);
refreshInputMethod();

$("conversion-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!chosenFile || converting) return;
  const file = chosenFile;
  const form = new FormData(event.currentTarget);
  if (!form.get("semitones")) form.set("semitones", "0");
  form.set("file", file);
  const chart = inputMethod.value === "chord-sheet";
  const endpoint = chart ? "/api/convert/chord-sheet" : "/api/convert";
  for (const palette of colorPalettes) {
    const choice = form.get(palette.id);
    form.delete(palette.id);
    if (choice) {
      const color = choice === "custom" ? $(palette.dataset.colorPicker).value : choice;
      form.set(palette.dataset.colorField, color);
    }
  }

  converting = true;
  createBtn.disabled = true;
  inputMethod.disabled = true;
  $("result").hidden = true;
  setStatus('<span class="spinner"></span>Transposing the PDF… this takes a few seconds.');
  try {
    const response = await fetch(endpoint, { method: "POST", body: form });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = Array.isArray(body.detail) ? body.detail.map((error) => error.msg).join(". ") : body.detail;
      throw new Error(detail || `Error ${response.status}`);
    }
    if (file === chosenFile) showResult(body, chart);
    setStatus("");
  } catch (err) {
    const message = file === chosenFile ? escapeHtml(err.message || "Something went wrong.") : "";
    setStatus(message, Boolean(message));
  } finally {
    converting = false;
    inputMethod.disabled = false;
    createBtn.disabled = !chosenFile;
  }
});

let previews = null;
function showPages(containerId, urls, label) {
  $(containerId).replaceChildren(...urls.map((url, i) => {
    const img = document.createElement("img");
    img.src = url;
    img.alt = `${label}, page ${i + 1}`;
    return img;
  }));
}
$("left-view").addEventListener("change", (e) => showPages("left-pages", previews[e.target.value], "Original score"));

function showResult(r, chart) {
  const s = r.summary;
  const summary = chart
    ? [`${s.chords} chord${s.chords === 1 ? "" : "s"} detected · ${describeShift(s.semitones)}`]
    : [
      `${s.bars} bars, ${s.notes} notes, shifted ${describeShift(s.semitones).toLowerCase()}`,
      `Key signature: ${describeKeyChanges(s.key_changes)}`,
    ];
  $("summary").innerHTML = summary.map((t) => `<li>${escapeHtml(t)}</li>`).join("");
  $("warnings").innerHTML = s.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("");
  $("dl-pdf").href = `${r.pdf_url}?download=true`;
  $("dl-xml").hidden = !r.musicxml_url;
  $("dl-xml").href = r.musicxml_url || "#";
  $("dl-docx").hidden = !r.docx_url;
  $("dl-docx").href = r.docx_url || "#";
  previews = r.previews;
  $("right-title").textContent = `Transposed (${describeShift(s.semitones).toLowerCase()})`;
  const leftView = $("left-view");
  leftView.querySelector('option[value="source"]').disabled = previews.source.length === 0;
  leftView.querySelector('option[value="original"]').hidden = previews.original.length === 0;
  $("rebuilt-preview-hint").hidden = previews.original.length === 0;
  leftView.value = previews.source.length ? "source" : "original";
  showPages("left-pages", previews[leftView.value], "Original score");
  showPages("right-pages", previews.transposed, "Transposed score");
  $("result").hidden = false;
  $("result").scrollIntoView({ behavior: "smooth", block: "start" });
}

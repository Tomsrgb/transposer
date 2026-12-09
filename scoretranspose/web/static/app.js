// Plain JavaScript on purpose: no build step for the MVP.
const $ = (id) => document.getElementById(id);
const fileInput = $("file"), drop = $("drop"), semitones = $("semitones"), createBtn = $("create");
let chosenFile = null;
let converting = false;

// ---- 1. choose a file ------------------------------------------------------------------
function setFile(file) {
  chosenFile = file;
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
function clampSemitones() {
  const v = Math.max(-11, Math.min(11, parseInt(semitones.value, 10) || 0));
  semitones.value = v;
  return v;
}
function describeShift(n) {
  if (n === 0) return "No change";
  const dir = n > 0 ? "up" : "down", a = Math.abs(n);
  const tones = a % 2 === 0 ? `${a / 2} tone${a === 2 ? "" : "s"}` : `${a} semitone${a === 1 ? "" : "s"}`;
  return `${tones} ${dir}`;
}
function refreshLabel() { $("semitones-label").textContent = describeShift(clampSemitones()); }
$("minus").addEventListener("click", () => { semitones.value = clampSemitones() - 1; refreshLabel(); });
$("plus").addEventListener("click", () => { semitones.value = clampSemitones() + 1; refreshLabel(); });
semitones.addEventListener("input", refreshLabel);
refreshLabel();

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

for (const range of $("export-settings").querySelectorAll("[data-unit]")) {
  const input = range.previousElementSibling;
  range.textContent = `${input.min}–${input.max} ${range.dataset.unit}`;
}

$("conversion-form").addEventListener("submit", async (event) => {
  event.preventDefault();
  if (!chosenFile || converting) return;
  clampSemitones();
  const form = new FormData(event.currentTarget);
  form.set("file", chosenFile);

  converting = true;
  createBtn.disabled = true;
  $("result").hidden = true;
  setStatus('<span class="spinner"></span>Creating the score… this takes a few seconds.');
  try {
    const response = await fetch("/api/convert", { method: "POST", body: form });
    const body = await response.json().catch(() => ({}));
    if (!response.ok) {
      const detail = Array.isArray(body.detail) ? body.detail.map((error) => error.msg).join(". ") : body.detail;
      throw new Error(detail || `Error ${response.status}`);
    }
    showResult(body);
    setStatus("");
  } catch (err) {
    setStatus(escapeHtml(err.message || "Something went wrong."), true);
  } finally {
    converting = false;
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

function showResult(r) {
  const s = r.summary;
  $("summary").innerHTML = [
    `${s.bars} bars, ${s.notes} notes, shifted ${describeShift(s.semitones).toLowerCase()}`,
    `Key signature: ${describeKeyChanges(s.key_changes)}`,
  ].map((t) => `<li>${escapeHtml(t)}</li>`).join("");
  $("warnings").innerHTML = s.warnings.map((w) => `<li>${escapeHtml(w)}</li>`).join("");
  $("dl-pdf").href = `${r.pdf_url}?download=true`;
  $("dl-xml").href = r.musicxml_url;
  previews = r.previews;
  $("right-title").textContent = `Transposed (${describeShift(s.semitones).toLowerCase()})`;
  const leftView = $("left-view");
  leftView.querySelector('option[value="source"]').disabled = previews.source.length === 0;
  leftView.value = previews.source.length ? "source" : "original";
  showPages("left-pages", previews[leftView.value], "Original score");
  showPages("right-pages", previews.transposed, "Transposed score");
  $("result").hidden = false;
  $("result").scrollIntoView({ behavior: "smooth", block: "start" });
}

// Plain JavaScript on purpose: no build step for the MVP.
const $ = (id) => document.getElementById(id);
const fileInput = $("file"), drop = $("drop"), createBtn = $("create");
const inputMethod = $("input-method"), exportSettings = $("export-settings");
const chordSheetSettings = $("chord-sheet-settings");
const languagePicker = $("language");
let chosenFile = null;
let converting = false;

// ---- 1. choose a file ------------------------------------------------------------------
function setFile(file) {
  chosenFile = file;
  $("result").hidden = true;
  if (!converting) setStatus();
  refreshFileLabel();
  drop.classList.toggle("has-file", !!file);
  createBtn.disabled = converting || !file;
}
function refreshFileLabel() {
  $("drop-text").textContent = chosenFile ? chosenFile.name : t("Drop a PDF here, or click to choose one");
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
  return updateLabel;
}
function describeShift(n) {
  if (n === 0) return t("No change");
  const semitones = Math.abs(n);
  const interval = semitones % 2 === 0
    ? counted(semitones / 2, "{count} tone", "{count} tones")
    : counted(semitones, "{count} semitone", "{count} semitones");
  return t(n > 0 ? "{interval} up" : "{interval} down", { interval });
}
const refreshShift = setupStepper($("semitones"), describeShift);
const refreshCapo = setupStepper($("capo-fret"), (fret) => fret === 0 ? t("No capo") : t("Fret {fret}", { fret }));

// ---- 3. create -------------------------------------------------------------------------
function describeKey(fifths) {
  if (fifths === 0) return t("no sharps or flats");
  return fifths > 0
    ? counted(fifths, "{count} sharp", "{count} sharps")
    : counted(-fifths, "{count} flat", "{count} flats");
}
// key_changes = [[before, after], ...] in score order (more than one entry = the score modulates)
const describeKeyChanges = (pairs) =>
  pairs.map(([a, b]) => `${describeKey(a)} → ${describeKey(b)}`).join(t(", then "));

let currentStatus = null;
function setStatus(kind, describe) {
  currentStatus = kind ? { kind, describe } : null;
  refreshStatus();
}
function refreshStatus() {
  $("status-message").textContent = currentStatus?.describe() ?? "";
  $("status").classList.toggle("error", currentStatus?.kind === "error");
  $("status-spinner").hidden = currentStatus?.kind !== "busy";
}

function refreshRanges() {
  for (const range of document.querySelectorAll(".export-settings [data-unit]")) {
    const input = range.previousElementSibling;
    range.textContent = `${input.min}–${input.max} ${t(range.dataset.unit)}`;
  }
}
const colorPalettes = document.querySelectorAll("[data-color-field]");
for (const palette of colorPalettes) {
  const picker = $(palette.dataset.colorPicker);
  const options = $("color-presets").content.cloneNode(true);
  for (const radio of options.querySelectorAll('input[type="radio"]')) {
    radio.name = palette.id;
    const swatch = radio.nextElementSibling;
    if (swatch.classList.contains("color-swatch")) swatch.style.backgroundColor = radio.value;
    if (!radio.value && palette.dataset.defaultMessage) swatch.textContent = palette.dataset.defaultMessage;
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
  setStatus();
  exportSettings.hidden = chart;
  exportSettings.disabled = chart;
  chordSheetSettings.hidden = !chart;
  chordSheetSettings.disabled = !chart;
  refreshInputMethodLabels();
}
function refreshInputMethodLabels() {
  const chart = inputMethod.value === "chord-sheet";
  $("accidentals-label").textContent = t(chart ? "Chord spelling" : "Key signatures");
  createBtn.textContent = t(chart ? "Create the transposed chord sheet" : "Create the transposed score");
}
inputMethod.addEventListener("change", refreshInputMethod);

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
  setStatus("busy", () => t("Transposing the PDF… this takes a few seconds."));
  try {
    const response = await fetch(endpoint, { method: "POST", body: form });
    const body = await response.json().catch(() => ({}));
    if (file !== chosenFile) return;
    if (!response.ok) {
      setStatus("error", () => describeError(body, response.status));
    } else {
      showResult(body);
      setStatus();
    }
  } catch {
    if (file === chosenFile) {
      setStatus("error", () => t("Something went wrong."));
    }
  } finally {
    if (file !== chosenFile) setStatus();
    converting = false;
    inputMethod.disabled = false;
    createBtn.disabled = !chosenFile;
  }
});

function describeError({ detail, diagnostic }, httpStatus) {
  if (diagnostic) return translateDiagnostic(diagnostic);
  if (typeof detail === "string") return detail;
  if (Array.isArray(detail) && detail.length) {
    return language === "fr"
      ? t("Please check the conversion settings and try again.")
      : detail.map((error) => error.msg).join(". ");
  }
  return t("Error {status}", { status: httpStatus });
}

let result = null;
function showPages(containerId, urls) {
  $(containerId).replaceChildren(...urls.map((url) => {
    const img = document.createElement("img");
    img.src = url;
    return img;
  }));
}
$("left-view").addEventListener("change", (e) => {
  showPages("left-pages", result.previews[e.target.value]);
  refreshPageLabels("left-pages", "Original score");
});

function refreshPageLabels(containerId, label) {
  Array.from($(containerId).children).forEach((img, i) => {
    img.alt = `${t(label)}, page ${i + 1}`;
  });
}
function showList(id, entries) {
  $(id).replaceChildren(...entries.map((text) => {
    const item = document.createElement("li");
    item.textContent = text;
    return item;
  }));
}
function refreshResultText() {
  const s = result.summary;
  const shift = describeShift(s.semitones);
  const summary = "chords" in s
    ? [`${counted(s.chords, "{count} chord detected", "{count} chords detected")} · ${shift}`]
    : [
      `${counted(s.bars, "{count} bar", "{count} bars")}, ${counted(s.notes, "{count} note", "{count} notes")} · ${shift}`,
      t("Key signature: {changes}", { changes: describeKeyChanges(s.key_changes) }),
    ];
  showList("summary", summary);
  showList("warnings", s.warning_details ? s.warning_details.map(translateDiagnostic) : s.warnings);
  $("right-title").textContent = t("Transposed ({shift})", { shift: shift.toLocaleLowerCase(language) });
  refreshPageLabels("left-pages", "Original score");
  refreshPageLabels("right-pages", "Transposed score");
}

function showResult(r) {
  result = r;
  $("dl-pdf").href = `${r.pdf_url}?download=true`;
  $("dl-xml").hidden = !r.musicxml_url;
  $("dl-xml").href = r.musicxml_url || "#";
  $("dl-docx").hidden = !r.docx_url;
  $("dl-docx").href = r.docx_url || "#";
  const previews = r.previews;
  const leftView = $("left-view");
  leftView.querySelector('option[value="source"]').disabled = previews.source.length === 0;
  leftView.querySelector('option[value="original"]').hidden = previews.original.length === 0;
  $("rebuilt-preview-hint").hidden = previews.original.length === 0;
  leftView.value = previews.source.length ? "source" : "original";
  showPages("left-pages", previews[leftView.value]);
  showPages("right-pages", previews.transposed);
  refreshResultText();
  $("result").hidden = false;
  $("result").scrollIntoView({ behavior: "smooth", block: "start" });
}

const refreshStaticText = bindStaticTranslations();
function applyLanguage(value) {
  setLanguage(value);
  languagePicker.value = language;
  refreshStaticText();
  refreshFileLabel();
  refreshShift();
  refreshCapo();
  refreshRanges();
  refreshInputMethodLabels();
  refreshStatus();
  if (result && !$("result").hidden) refreshResultText();
}
languagePicker.addEventListener("change", () => applyLanguage(languagePicker.value));
refreshInputMethod();
applyLanguage(readLanguage());

import { localConverter } from "./local-converter.js";

const $ = (id) => document.getElementById(id);
const fileInput = $("file"), drop = $("drop"), createBtn = $("create");
const inputMethod = $("input-method"), exportSettings = $("export-settings");
const chordSheetSettings = $("chord-sheet-settings");
const languagePicker = $("language");
let chosenFile = null;
let converting = false;
let detecting = false;
let detectedMode;
let livePreview = false;
let refreshTimer;
let automaticUpdate = false;
let updatePending = false;

// ---- 1. choose a file ------------------------------------------------------------------
function setFile(file) {
  chosenFile = file;
  clearTimeout(refreshTimer);
  livePreview = updatePending = detecting = false;
  detectedMode = undefined;
  localConverter.setFile(file);
  refreshFileLabel();
  drop.classList.toggle("has-file", !!file);
  refreshInputMethod();
}
function refreshControls() {
  const needsDetection = inputMethod.value === "auto" && !detectedMode;
  createBtn.disabled = converting || detecting || !chosenFile || needsDetection;
  inputMethod.disabled = converting || detecting;
}
function refreshFileLabel() {
  $("drop-text").textContent = chosenFile ? chosenFile.name : t("Drop a PDF here, or click to choose one");
}
fileInput.addEventListener("change", () => {
  const file = fileInput.files[0] || null;
  fileInput.value = "";
  setFile(file);
});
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
    button.addEventListener("click", () => {
      setValue(readValue() + Number(button.dataset.step));
      input.dispatchEvent(new Event("input", { bubbles: true }));
    });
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

function activeMode() {
  return inputMethod.value === "auto" ? detectedMode || "score" : inputMethod.value;
}
function refreshModeSettings() {
  const chart = activeMode() === "chord-sheet";
  exportSettings.hidden = chart;
  exportSettings.disabled = chart;
  chordSheetSettings.hidden = !chart;
  chordSheetSettings.disabled = !chart;
  refreshInputMethodLabels();
}
function refreshInputMethodLabels() {
  const chart = activeMode() === "chord-sheet";
  $("accidentals-label").textContent = t(chart ? "Chord spelling" : "Key signatures");
  createBtn.textContent = t(chart ? "Create the transposed chord sheet" : "Create the transposed score");
}
async function refreshInputMethod() {
  clearResult();
  setStatus();
  refreshModeSettings();
  const file = chosenFile;
  if (file && inputMethod.value === "auto" && !detectedMode) {
    detecting = true;
    refreshControls();
    setStatus("busy", () => t("Reading the PDF…"));
    try {
      const { mode } = await localConverter.inspect(file, (stage) => {
        if (file === chosenFile) setStatus("busy", () => t(stage));
      });
      if (file === chosenFile) {
        detectedMode = mode;
        refreshModeSettings();
        setStatus();
      }
    } catch (error) {
      if (file === chosenFile) showLocalError(error);
    } finally {
      if (file === chosenFile) detecting = false;
    }
  }
  refreshControls();
  if (file === chosenFile && livePreview && !createBtn.disabled) scheduleUpdate();
}
inputMethod.addEventListener("change", refreshInputMethod);

const conversionForm = $("conversion-form");
function scheduleUpdate({ target } = {}) {
  if (!livePreview || target === fileInput || target === inputMethod) return;
  clearTimeout(refreshTimer);
  refreshTimer = setTimeout(() => {
    if (converting) {
      updatePending = true;
    } else if (conversionForm.checkValidity()) {
      automaticUpdate = true;
      conversionForm.requestSubmit();
    }
  }, 400);
}
conversionForm.addEventListener("input", scheduleUpdate);
conversionForm.addEventListener("change", scheduleUpdate);

conversionForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  const updating = automaticUpdate;
  automaticUpdate = false;
  if (!chosenFile || converting || detecting) return;
  clearTimeout(refreshTimer);
  const file = chosenFile;
  const form = new FormData(event.currentTarget);
  if (!form.get("semitones")) form.set("semitones", "0");
  const mode = activeMode();
  for (const palette of colorPalettes) {
    const choice = form.get(palette.id);
    form.delete(palette.id);
    if (choice) {
      const color = choice === "custom" ? $(palette.dataset.colorPicker).value : choice;
      form.set(palette.dataset.colorField, color);
    }
  }

  converting = true;
  refreshControls();
  clearResult();
  setStatus("busy", () => t("Transposing the PDF… this takes a few seconds."));
  try {
    const body = await localConverter.convert(file, mode, form, (stage) => {
      if (file === chosenFile) setStatus("busy", () => t(stage));
    });
    if (file !== chosenFile) {
      body.dispose();
      return;
    }
    livePreview = true;
    showResult(body, !updating);
    setStatus();
  } catch (error) {
    if (file === chosenFile) showLocalError(error);
  } finally {
    converting = false;
    refreshControls();
    if (file === chosenFile && updatePending) {
      updatePending = false;
      scheduleUpdate();
    }
  }
});

function showLocalError(error) {
  if (error.name !== "AbortError") {
    setStatus("error", () => error.diagnostic ? translateDiagnostic(error.diagnostic) : t("Something went wrong."));
  }
}

let result = null;
const pageObservers = new Map();
function clearResult() {
  $("result").hidden = true;
  result?.dispose();
  result = null;
  if ($("download-status")) $("download-status").textContent = "";
  for (const id of ["left-pages", "right-pages"]) {
    pageObservers.get(id)?.disconnect();
    pageObservers.delete(id);
    $(id).replaceChildren();
  }
}

function showPages(containerId, urls) {
  pageObservers.get(containerId)?.disconnect();
  const tasks = new Map();
  const images = urls.map((url) => {
    const img = document.createElement("img");
    img.decoding = "async";
    if (typeof url === "function") {
      img.classList.add("pending-page");
      tasks.set(img, url);
    } else {
      img.src = url;
    }
    return img;
  });
  $(containerId).replaceChildren(...images);
  if (!tasks.size) return;
  const observer = new IntersectionObserver((entries) => {
    for (const { isIntersecting, target } of entries) {
      if (!isIntersecting) continue;
      observer.unobserve(target);
      const load = tasks.get(target);
      tasks.delete(target);
      if (!load) continue;
      load().then((url) => {
        if (!target.isConnected) return;
        target.src = url;
        target.classList.remove("pending-page");
      }).catch(() => {
        if (!target.isConnected) return;
        target.replaceWith(Object.assign(document.createElement("p"), {
          textContent: t("This preview page could not be displayed."),
        }));
      });
    }
  }, { rootMargin: "300px" });
  for (const img of tasks.keys()) observer.observe(img);
  pageObservers.set(containerId, observer);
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
  showList("warnings", s.warning_details ? s.warning_details.map(translateDiagnostic) : s.warnings || []);
  $("right-title").textContent = t("Transposed ({shift})", { shift: shift.toLocaleLowerCase(language) });
  refreshPageLabels("left-pages", "Original score");
  refreshPageLabels("right-pages", "Transposed score");
}

function showResult(r, scroll = true) {
  result = r;
  $("dl-pdf").href = r.pdf_url || "#result";
  $("dl-xml").hidden = !r.musicxml_url;
  $("dl-xml").href = r.musicxml_url || "#";
  $("dl-docx").hidden = !r.docx_url;
  $("dl-docx").href = r.docx_url || "#";
  $("dl-pdf").download = `${r.name}.pdf`;
  $("dl-xml").download = `${r.name}.musicxml`;
  $("dl-docx").download = `${r.name}.docx`;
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
  if (scroll) $("result").scrollIntoView({ behavior: "smooth", block: "start" });
}

$("dl-pdf").addEventListener("click", async (event) => {
  const current = result;
  if (!current?.createPdf || current.pdf_url) return;
  event.preventDefault();
  const status = $("download-status");
  if (status.dataset.busy === "true") return;
  status.dataset.busy = "true";
  status.textContent = t("Preparing the vector PDF…");
  try {
    current.pdf_url = await current.createPdf();
    if (current !== result) return;
    $("dl-pdf").href = current.pdf_url;
    $("dl-pdf").click();
    status.textContent = "";
  } catch {
    if (current === result) status.textContent = t("The vector PDF could not be created. Please try again.");
  } finally {
    status.dataset.busy = "false";
  }
});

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

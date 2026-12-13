const ranges = {
  semitones: [-11, 11, 0],
  capo_fret: [0, 12, 0],
  title_size: [8, 36, null],
  chord_size: [8, 24, null],
  lyric_size: [8, 24, null],
  extra_top_margin: [0, 30, 0],
  extra_title_gap: [0, 11, 0],
  system_spacing: [0, 24, 2],
};
const modeFields = {
  score: ["title_size", "extra_top_margin", "extra_title_gap", "system_spacing"],
  "chord-sheet": ["chord_size", "lyric_size", "lyric_color"],
};

export class ConversionError extends Error {
  constructor(code, message, values = {}) {
    super(message);
    this.diagnostic = { code, message, values };
  }
}

export function conversionSettings(mode, values) {
  const invalid = () => new ConversionError("invalid_settings", "Please check the conversion settings and try again.");
  const number = (name) => {
    const [min, max, fallback] = ranges[name];
    const raw = values[name];
    if (raw == null || raw === "") return fallback;
    if (!/^-?\d+$/.test(String(raw))) throw invalid();
    const value = Number(raw);
    if (value < min || value > max) throw invalid();
    return value;
  };
  const color = (name) => {
    const value = values[name] || null;
    if (value && !/^#[\da-f]{6}$/i.test(value)) throw invalid();
    return value;
  };
  const preference = (name) => {
    const value = values[name] || "auto";
    if (!["auto", "sharps", "flats"].includes(value)) throw invalid();
    return value;
  };
  if (!Object.hasOwn(modeFields, mode)) throw invalid();
  const layout = {};
  for (const name of [...modeFields[mode], "chord_color", "capo_chord_color"]) {
    layout[name] = Object.hasOwn(ranges, name) ? number(name) : color(name);
  }
  return {
    mode, layout, semitones: number("semitones"), capo_fret: number("capo_fret"),
    accidentals: preference("accidentals"), capo_accidentals: preference("capo_accidentals"),
  };
}

export function validatePdf(bytes) {
  if (bytes.byteLength > 20 * 1024 * 1024) {
    throw new ConversionError("upload_too_large", "This file is too large (20 MB maximum).");
  }
  const signature = new TextDecoder().decode(bytes.subarray(0, 5));
  if (signature !== "%PDF-") throw new ConversionError("invalid_pdf", "Please choose a PDF file.");
}

export function downloadName(filename, semitones) {
  const base = filename.replace(/^.*[/\\]/, "").replace(/\.[^.]+$/, "") || "score";
  const stem = base.replace(/[^\p{L}\p{N}_-]+/gu, "_").replace(/^_+|_+$/g, "") || "score";
  return `${stem}_${semitones < 0 ? "minus" : "plus"}${Math.abs(semitones)}`;
}

import { pdfPreview } from "./preview.js";
import { ConversionError, conversionSettings, downloadName } from "./settings.js";

const assets = new URL("./runtime/", document.baseURI).href;
const docxType = "application/vnd.openxmlformats-officedocument.wordprocessingml.document";
const timeout = 120_000;

let worker;
let pending;
let fileState;
let fileNumber = 0;
let messageNumber = 0;

const interrupted = () => new DOMException("Conversion interrupted", "AbortError");

function stopWorker(reason) {
  worker?.terminate();
  worker = undefined;
  if (fileState) fileState.sent = false;
  pending?.finish(reason);
}

function getWorker() {
  if (!worker) {
    const current = new Worker(new URL("./worker.js", import.meta.url), { type: "module" });
    worker = current;
    current.addEventListener("message", ({ data: response }) => {
      if (worker !== current || pending?.id !== response.id) return;
      if (response.stage) pending.progress(response.stage);
      else if (response.error) {
        const { code, message, values } = response.error;
        pending.finish(new ConversionError(code, message, values));
      } else pending.finish(null, response.data);
    });
    current.addEventListener("error", () => {
      if (worker === current) {
        stopWorker(new ConversionError("engine_failed", "The conversion engine could not start. Reload the page and try again."));
      }
    });
  }
  return worker;
}

async function send(file, command, options, progress) {
  const state = fileState;
  if (state?.file !== file) throw interrupted();
  if (file.size > 20 * 1024 * 1024) throw new ConversionError("upload_too_large", "This file is too large (20 MB maximum).");
  const bytes = state.sent ? undefined : new Uint8Array(await file.arrayBuffer());
  if (state !== fileState) throw interrupted();
  const current = getWorker();
  return new Promise((resolve, reject) => {
    const id = ++messageNumber;
    const timer = setTimeout(() => stopWorker(
      new ConversionError("conversion_timeout", "Conversion took too long. Try a smaller PDF."),
    ), timeout);
    const finish = (error, data) => {
      clearTimeout(timer);
      pending = undefined;
      if (error) reject(error);
      else {
        state.sent = true;
        resolve(data);
      }
    };
    pending = { id, progress, finish };
    try {
      current.postMessage({ id, command, assets, fileId: state.id, options, bytes }, bytes ? [bytes.buffer] : []);
    } catch (error) {
      finish(error);
    }
  });
}

function resultFor(data, state, semitones) {
  const urls = new Set();
  const objectUrl = (content, type) => {
    const url = URL.createObjectURL(new Blob([content], { type }));
    urls.add(url);
    return url;
  };
  const disposeUrls = () => {
    for (const url of urls) URL.revokeObjectURL(url);
    urls.clear();
  };
  state.source ??= pdfPreview(state.file, assets);
  const source = data.indices.map((index) => () => state.source.page(index));
  const svgUrl = (svg) => objectUrl(svg, "image/svg+xml");
  const name = downloadName(state.file.name, semitones);
  const result = {
    name,
    summary: data.summary,
    musicxml_url: data.xml ? objectUrl(data.xml, "application/vnd.recordare.musicxml+xml") : null,
    docx_url: data.docx ? objectUrl(data.docx, docxType) : null,
    previews: { source, original: [], transposed: [] },
    dispose: disposeUrls,
  };

  if (data.mode === "score") {
    result.previews.original = data.original.map(svgUrl);
    result.previews.transposed = data.transposed.map(svgUrl);
    let disposed = false;
    let exporting;
    result.createPdf = () => {
      exporting ??= import("./staff-pdf.js").then(({ staffPdf }) => staffPdf(data.transposed, assets))
        .then((bytes) => {
          if (disposed) throw interrupted();
          return objectUrl(bytes, "application/pdf");
        }).catch((error) => {
          exporting = undefined;
          throw error;
        });
      return exporting;
    };
    result.dispose = () => {
      disposed = true;
      disposeUrls();
    };
  } else {
    result.pdf_url = objectUrl(data.pdf, "application/pdf");
    const output = pdfPreview(data.pdf, assets);
    result.previews.transposed = data.indices.map((_, index) => () => output.page(index));
    result.dispose = () => {
      disposeUrls();
      output.dispose();
    };
  }
  return result;
}

export const localConverter = {
  setFile(file) {
    if (pending) stopWorker(interrupted());
    else worker?.postMessage({ command: "reset" });
    fileState?.source?.dispose();
    fileState = file ? { id: ++fileNumber, file, sent: false } : undefined;
  },
  inspect(file, progress) {
    return send(file, "inspect", { mode: "auto" }, progress);
  },
  async convert(file, mode, form, progress) {
    const options = conversionSettings(mode, Object.fromEntries(form));
    const state = fileState;
    const data = await send(file, "convert", options, progress);
    if (state !== fileState) throw interrupted();
    return resultFor(data, state, options.semitones);
  },
};

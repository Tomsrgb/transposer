import { importAsset, readAsset } from "./assets.js";
import { chartPdf, fontsFrom, textMeasurer } from "./pdf-fonts.js";
import { loadPython } from "./python.js";
import { ConversionError, validatePdf } from "./settings.js";

let environment;
let verovio;
let currentFile;
let original;
const announce = (id, stage) => self.postMessage({ id, stage });

async function loadEnvironment(assets) {
  const fonts = await fontsFrom(assets, readAsset);
  const python = await loadPython({ assets, read: readAsset, importModule: importAsset, measureText: textMeasurer(fonts) });
  return { fonts, python };
}

async function loadVerovio(assets) {
  const [wasm, api] = await Promise.all([
    importAsset(assets + "verovio/verovio-module.mjs"),
    importAsset(assets + "verovio/verovio.mjs"),
  ]);
  return { module: await wasm.default(), Toolkit: api.VerovioToolkit };
}

function engrave(sections, engine, python, titleSize, topMargin) {
  return sections.flatMap(({ xml, options }) => {
    const toolkit = new engine.Toolkit(engine.module);
    try {
      toolkit.setOptions(options);
      if (!toolkit.loadData(xml)) throw new ConversionError("engraving_failed", "The score could not be engraved.");
      if (titleSize != null) {
        const updateTitle = python.runtimeTitleSize;
        const mei = updateTitle(toolkit.getMEI(), titleSize);
        if (mei && !toolkit.loadData(mei)) {
          throw new ConversionError("engraving_failed", "The score could not be engraved with the chosen title size.");
        }
      }
      return Array.from({ length: toolkit.getPageCount() }, (_, index) => {
        const svg = toolkit.renderToSVG(index + 1);
        return topMargin ? python.runtimeKeepCredits(svg, topMargin * 10) : svg;
      });
    } finally {
      toolkit.destroy();
    }
  });
}

self.addEventListener("message", async ({ data: { id, command, options, assets, fileId, bytes } }) => {
  try {
    if (command === "reset") {
      if (environment) (await environment).python.reset();
      currentFile = undefined;
      original = undefined;
      return;
    }
    if (bytes) validatePdf(bytes);
    if (!environment) {
      announce(id, "Starting the conversion engine…");
      environment = loadEnvironment(assets).catch((error) => {
        environment = undefined;
        throw error;
      });
    }
    const { fonts, python } = await environment;
    if (currentFile !== fileId) {
      if (!bytes) throw new Error("The input PDF has been released.");
      python.reset(bytes);
      currentFile = fileId;
      original = undefined;
    }
    announce(id, "Reading the PDF…");
    const data = python.run(command, options);
    if (data.error) {
      self.postMessage({ id, error: data.error });
      return;
    }
    if (command === "convert") {
      if (data.mode === "score") {
        announce(id, "Engraving the score…");
        verovio ??= loadVerovio(assets).catch((error) => {
          verovio = undefined;
          throw error;
        });
        const engine = await verovio;
        original ??= engrave(data.original, engine, python);
        data.original = original;
        data.transposed = engrave(data.transposed, engine, python, data.title_size, data.extra_top_margin);
      } else {
        announce(id, "Preparing the chord sheet…");
        data.pdf = chartPdf(data.pages, fonts);
        delete data.pages;
      }
    }
    const transfers = [data.docx, data.pdf].filter(Boolean).map((bytes) => bytes.buffer);
    self.postMessage({ id, data }, transfers);
  } catch (error) {
    self.postMessage({
      id,
      error: error.diagnostic ?? { code: "conversion_failed", message: "Conversion failed. Try the other PDF type or a smaller file." },
    });
  }
});

import { createHash } from "node:crypto";
import { copyFile, cp, mkdir, readFile, rm, writeFile } from "node:fs/promises";
import { basename, dirname } from "node:path";
import { fileURLToPath } from "node:url";

const app = (path) => fileURLToPath(new URL(`../${path}`, import.meta.url));
const packages = app("node_modules");
const runtime = app("public/runtime");
const python = `${packages}/pyodide`;
const pdfjs = `${packages}/pdfjs-dist`;
const readJson = async (path) => JSON.parse(await readFile(path, "utf8"));

const lock = await readJson(`${python}/pyodide-lock.json`);
const wheelNames = new Set();
function includeWheel(name) {
  if (wheelNames.has(name)) return;
  wheelNames.add(name);
  for (const dep of lock.packages[name].depends) includeWheel(dep);
}

const pythonPackages = ["pillow", "cryptography", "lxml", "charset-normalizer", "typing-extensions"];
pythonPackages.forEach(includeWheel);
const { version } = await readJson(`${python}/package.json`);
const release = `https://cdn.jsdelivr.net/pyodide/v${version}/full/`;
const nativeWheels = [...wheelNames].map((name) => ({
  url: release + lock.packages[name].file_name,
  sha256: lock.packages[name].sha256,
}));
const pureWheels = await readJson(app("scripts/wheels.json"));

async function download({ url, sha256 }) {
  const output = `${runtime}/python/${basename(url)}`;
  const hash = (data) => createHash("sha256").update(data).digest("hex");
  const cached = await readFile(output).catch((error) => {
    if (error.code !== "ENOENT") throw error;
  });
  if (cached && hash(cached) === sha256) return;
  const response = await fetch(url, { signal: AbortSignal.timeout(60_000) });
  if (!response.ok) throw new Error(`${response.status} while downloading ${url}`);
  const data = Buffer.from(await response.arrayBuffer());
  if (hash(data) !== sha256) throw new Error(`Unexpected SHA-256 for ${url}`);
  await writeFile(output, data);
}

async function copy(from, to) {
  await mkdir(dirname(to), { recursive: true });
  await copyFile(from, to);
}

const modules = [
  "browser_conversion.py",
  ...[
    "__init__", "chord_sheet", "chord_sheet_render", "diagnostics", "layout", "model",
    "music", "musicxml", "pdf_import", "render", "service", "staff_docx", "transpose",
  ].map((name) => `scoretranspose/${name}.py`),
];
await rm(`${runtime}/code`, { recursive: true, force: true });
// Several copy operations share these destinations on a fresh checkout.
await mkdir(app("public/licenses"), { recursive: true });

await Promise.all([
  ...["pyodide.mjs", "pyodide.asm.mjs", "pyodide.asm.wasm", "pyodide-lock.json", "python_stdlib.zip"]
    .map((name) => copy(`${python}/${name}`, `${runtime}/python/${name}`)),
  ...["verovio-module.mjs", "verovio.mjs"].map((name) =>
    copy(`${packages}/verovio/dist/${name}`, `${runtime}/verovio/${name}`)),
  ...["pdf.mjs", "pdf.worker.mjs"].map((name) =>
    copy(`${pdfjs}/legacy/build/${name}`, `${runtime}/pdfjs/${name}`)),
  ...["cmaps", "standard_fonts", "wasm", "iccs"].map((name) =>
    cp(`${pdfjs}/${name}`, `${runtime}/pdfjs/${name}`, { recursive: true })),
  ...modules.map((name) => copy(app(`python/${name}`), `${runtime}/code/${name}`)),
  cp(app("fonts"), `${runtime}/fonts`, { recursive: true }),
  cp(app("static"), app("public"), { recursive: true }),
  cp(app("licenses"), app("public/licenses"), { recursive: true }),
  copy(`${pdfjs}/LICENSE`, app("public/licenses/PDF.js.txt")),
  ...["jspdf", "svg2pdf.js"].map((name) => copy(`${packages}/${name}/LICENSE`, app(`public/licenses/${name}.txt`))),
]);

await mkdir(`${runtime}/python`, { recursive: true });
await Promise.all([...nativeWheels, ...pureWheels].map(download));
await writeFile(`${runtime}/manifest.json`, JSON.stringify({
  pythonPackages,
  wheels: pureWheels.map(({ url }) => basename(url)),
  modules,
}));

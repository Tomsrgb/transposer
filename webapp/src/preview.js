import { importAsset } from "./assets.js";

let library;
let renderQueue = Promise.resolve();

export function pdfPreview(input, assets) {
  let disposed = false;
  let task;
  let documentPromise;
  const cache = new Map();
  const urls = new Set();

  function getDocument() {
    documentPromise ??= (async () => {
      const directory = assets + "pdfjs/";
      library ??= importAsset(directory + "pdf.mjs").catch((error) => {
        library = undefined;
        throw error;
      });
      const { getDocument, GlobalWorkerOptions } = await library;
      const data = input instanceof Blob ? new Uint8Array(await input.arrayBuffer()) : input;
      if (disposed) throw new DOMException("Preview closed", "AbortError");
      GlobalWorkerOptions.workerSrc = directory + "pdf.worker.mjs";
      task = getDocument({
        data, cMapUrl: directory + "cmaps/", cMapPacked: true,
        standardFontDataUrl: directory + "standard_fonts/",
        wasmUrl: directory + "wasm/", iccUrl: directory + "iccs/",
        enableXfa: false, maxImageSize: 16_000_000, canvasMaxAreaInBytes: 32_000_000,
      });
      return task.promise;
    })();
    return documentPromise;
  }

  return {
    page(index) {
      if (cache.has(index)) return cache.get(index);
      const next = renderQueue.then(async () => {
        if (disposed) throw new DOMException("Preview closed", "AbortError");
        const pdf = await getDocument();
        const page = await pdf.getPage(index + 1);
        const original = page.getViewport({ scale: 1 });
        const scale = Math.min(1.6, 1800 / Math.max(original.width, original.height));
        const viewport = page.getViewport({ scale });
        const canvas = document.createElement("canvas");
        canvas.width = Math.max(1, Math.ceil(viewport.width));
        canvas.height = Math.max(1, Math.ceil(viewport.height));
        try {
          await page.render({ canvas, viewport }).promise;
          const blob = await new Promise((resolve) => canvas.toBlob(resolve, "image/png"));
          if (!blob || disposed) throw new DOMException("Preview closed", "AbortError");
          const url = URL.createObjectURL(blob);
          urls.add(url);
          return url;
        } finally {
          canvas.width = canvas.height = 0;
          page.cleanup();
        }
      });
      cache.set(index, next);
      renderQueue = next.catch(() => {});
      return next;
    },
    dispose() {
      disposed = true;
      task?.destroy().catch(() => {});
      cache.clear();
      for (const url of urls) URL.revokeObjectURL(url);
      urls.clear();
    },
  };
}

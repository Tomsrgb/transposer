export async function loadPythonRuntime({ assets, read, importModule }) {
  const python = assets + "python/";
  const { loadPyodide } = await importModule(python + "pyodide.mjs");
  const [runtime, manifest] = await Promise.all([
    loadPyodide({ indexURL: python, packageBaseUrl: python }),
    read(assets + "manifest.json").then((data) => JSON.parse(new TextDecoder().decode(data))),
  ]);
  await Promise.all([
    runtime.loadPackage([...manifest.pythonPackages, ...manifest.wheels.map((wheel) => python + wheel)]),
    ...manifest.modules.map(async (name) => {
      const path = "/code/" + name;
      const bytes = await read(assets + "code/" + name);
      runtime.FS.mkdirTree(path.slice(0, path.lastIndexOf("/")));
      runtime.FS.writeFile(path, bytes);
    }),
  ]);
  runtime.runPython("import sys\nsys.path.insert(0, '/code')");
  return runtime;
}

export async function loadPython({ measureText, ...options }) {
  const runtime = await loadPythonRuntime(options);
  const create = runtime.runPython("from browser_conversion import BrowserConversion\nBrowserConversion");
  const process = create(measureText);
  create.destroy();

  const runtimeTitleSize = runtime.runPython("from scoretranspose.render import _set_title_size\n_set_title_size");
  const runtimeKeepCredits = runtime.runPython("from scoretranspose.render import _keep_credits_in_place\n_keep_credits_in_place");
  return {
    runtimeTitleSize,
    runtimeKeepCredits,
    reset(bytes) {
      process.reset();
      if (runtime.FS.analyzePath("/source.pdf").exists) runtime.FS.unlink("/source.pdf");
      if (bytes) runtime.FS.writeFile("/source.pdf", bytes, { canOwn: true });
    },
    run(command, options) {
      try {
        const data = JSON.parse(process.run(command, JSON.stringify(options)));
        if (data.docx) data.docx = runtime.FS.readFile("/result.docx");
        return data;
      } finally {
        if (runtime.FS.analyzePath("/result.docx").exists) runtime.FS.unlink("/result.docx");
      }
    },
  };
}

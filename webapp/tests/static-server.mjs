import { createServer } from "node:http";
import { readFile } from "node:fs/promises";

const root = new URL("../dist/", import.meta.url);
const prefix = "/score-transposer/";
const updateScope = "/offline-update/";
let updated = false;
const mime = {
  html: "text/html; charset=utf-8", js: "text/javascript", mjs: "text/javascript",
  css: "text/css", json: "application/json", wasm: "application/wasm",
  webmanifest: "application/manifest+json", svg: "image/svg+xml", png: "image/png",
};

createServer(async (request, response) => {
  try {
    const pathname = new URL(request.url, "http://localhost").pathname;
    const scope = pathname.startsWith(updateScope) ? updateScope : prefix;
    if (!pathname.startsWith(scope) || request.method !== "GET") {
      response.writeHead(404).end();
      return;
    }
    const path = pathname.slice(scope.length) || "index.html";
    if (scope === updateScope && path === "__publish-next") {
      updated = true;
      response.writeHead(204).end();
      return;
    }
    const resource = new URL(path, root);
    if (!resource.pathname.startsWith(root.pathname)) throw new Error("Outside the build.");
    let content = await readFile(resource);
    if (scope === updateScope && updated) {
      if (path === "sw.js") content = content.toString().replace(/const revision = "([^"]+)"/, 'const revision = "$1-next"');
      if (path === "index.html") content = content.toString().replace("<html ", '<html data-test-release="next" ');
    }
    response.writeHead(200, { "Content-Type": mime[path.split(".").at(-1)] || "application/octet-stream" });
    response.end(content);
  } catch {
    response.writeHead(404).end();
  }
}).listen(4173, "127.0.0.1");

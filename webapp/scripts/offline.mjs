import { createHash } from "node:crypto";
import { readFile, readdir, writeFile } from "node:fs/promises";
import { join } from "node:path";
import { pathToFileURL } from "node:url";

const dist = new URL("../dist/", import.meta.url);
const files = (await readdir(dist, { recursive: true, withFileTypes: true }))
  .filter((entry) => entry.isFile() && entry.name !== "sw.js" && !entry.name.endsWith(".map"))
  .map((entry) => pathToFileURL(join(entry.parentPath, entry.name)).href.slice(dist.href.length))
  .sort();
const source = await readFile(new URL("./service-worker.js", import.meta.url), "utf8");
const hash = createHash("sha256").update(source);
for (const path of files) hash.update(path).update(await readFile(new URL(path, dist)));
const header = `const revision = ${JSON.stringify(hash.digest("hex").slice(0, 16))};\nconst files = ${JSON.stringify(files)};\n`;
await writeFile(new URL("sw.js", dist), header + source);

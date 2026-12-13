/* The build inserts the revision and the exact list of static files above. */
const prefix = `score-transposer:${self.registration.scope}:`;
const version = prefix + revision;
const assets = new Set(files.map((file) => new URL(file, self.registration.scope).href));
const index = new URL("index.html", self.registration.scope).href;

self.addEventListener("install", (event) => {
  event.waitUntil((async () => {
    const cache = await caches.open(version);
    try {
      const addresses = [...assets];
      for (let i = 0; i < addresses.length; i += 16) {
        await cache.addAll(addresses.slice(i, i + 16).map((url) => new Request(url, { cache: "reload" })));
      }
    } catch (error) {
      await caches.delete(version);
      throw error;
    }
  })());
});

self.addEventListener("activate", (event) => {
  event.waitUntil((async () => {
    const keys = await caches.keys();
    await Promise.all(keys.filter((key) => key.startsWith(prefix) && key !== version).map((key) => caches.delete(key)));
    await self.clients.claim();
  })());
});

self.addEventListener("fetch", (event) => {
  if (event.request.method !== "GET") return;
  const url = new URL(event.request.url);
  url.search = url.hash = "";
  let key = url.href;
  if (event.request.mode === "navigate" && key === self.registration.scope) key = index;
  if (!assets.has(key)) return;
  event.respondWith((async () => {
    const cache = await caches.open(version);
    return await cache.match(key) ?? fetch(event.request);
  })());
});

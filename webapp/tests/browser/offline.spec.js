import { expect, test } from "@playwright/test";
import { staffFixture } from "../fixtures.mjs";

const site = "http://127.0.0.1:4173/offline-update/";
const scopedCaches = () => caches.keys().then((names) => names.filter((name) => name.includes("/offline-update/")));

test("caches only app assets, converts offline and installs updates after old tabs close", async ({ page, context }, info) => {
  test.skip(info.project.name !== "chromium", "Service worker lifecycle checked in Chromium");
  await page.goto(site);
  await page.locator("#offline").click();
  await expect(page.locator("#offline-status")).toContainText("Available offline");
  await page.waitForFunction(() => navigator.serviceWorker.controller !== null);

  await context.setOffline(true);
  await page.reload();
  await page.locator("#file").setInputFiles({
    name: "private-offline-score.pdf", mimeType: "application/pdf", buffer: staffFixture(),
  });
  await expect(page.locator("#create")).toBeEnabled();
  await page.locator("#create").click();
  await expect(page.locator("#summary")).toContainText("2 bars, 6 notes");
  const preview = page.locator("#left-pages img").first();
  await preview.scrollIntoViewIfNeeded();
  await expect.poll(() => preview.evaluate((img) => img.naturalWidth)).toBeGreaterThan(0);
  const download = page.waitForEvent("download");
  await page.locator("#dl-pdf").click();
  expect((await download).suggestedFilename()).toBe("private-offline-score_plus2.pdf");

  const keys = await page.evaluate(async () => {
    const names = await caches.keys();
    const cache = await caches.open(names.find((name) => name.includes("/offline-update/")));
    return (await cache.keys()).map((entry) => new URL(entry.url).pathname);
  });
  expect(keys.some((key) => key.endsWith("pyodide.asm.wasm"))).toBe(true);
  expect(keys.every((key) => key.startsWith("/offline-update/") && !key.includes("private-offline") && !key.endsWith(".pdf"))).toBe(true);

  await context.setOffline(false);
  expect((await page.request.get(site + "__publish-next")).status()).toBe(204);
  await page.evaluate(async () => (await navigator.serviceWorker.getRegistration()).update());
  await page.waitForFunction(async () => (await navigator.serviceWorker.getRegistration()).waiting !== null);
  expect(await page.evaluate(scopedCaches)).toHaveLength(2);
  expect(await page.evaluate(async () => (await fetch("./index.html")).text())).not.toContain('data-test-release="next"');
  const next = await context.newPage();
  // Observe activation from outside the scope so this tab cannot keep the old worker alive.
  await next.goto("http://127.0.0.1:4173/");
  await page.close();

  await expect.poll(() => next.evaluate(scopedCaches)).toHaveLength(1);
  await next.goto(site);
  await expect(next.locator("html")).toHaveAttribute("data-test-release", "next");
  await context.setOffline(true);
  await next.reload();
  await expect(next.locator("html")).toHaveAttribute("data-test-release", "next");
});

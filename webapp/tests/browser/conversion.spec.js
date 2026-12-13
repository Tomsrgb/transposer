import { expect, test } from "@playwright/test";
import { existsSync } from "node:fs";
import { readFile } from "node:fs/promises";
import { fileURLToPath } from "node:url";
import { unzipSync } from "fflate";
import { staffFixture, chordFixture, unsupportedFixture } from "../fixtures.mjs";

const reference = JSON.parse(await readFile(new URL("../reference.json", import.meta.url), "utf8"));
const sample = fileURLToPath(new URL("../data/noel_des_enfants_du_monde.pdf", import.meta.url));

async function openFile(page, filename, buffer, capo = 2) {
  await page.goto("./");
  if (capo) await page.locator("#capo-fret").fill(String(capo));
  await page.locator("#file").setInputFiles({ name: filename, mimeType: "application/pdf", buffer });
  await expect(page.locator("#create")).toBeEnabled();
  await page.locator("#create").click();
  await expect(page.locator("#result")).toBeVisible();
}

async function download(page, id, name) {
  const received = page.waitForEvent("download");
  await page.locator(id).click();
  const file = await received;
  expect(file.suggestedFilename()).toBe(name);
  return readFile(await file.path());
}

async function checkPreview(page, pane, pages) {
  const images = page.locator(`#${pane}-pages img`);
  await expect(images).toHaveCount(pages);
  for (const image of await images.all()) {
    await image.scrollIntoViewIfNeeded();
    await expect.poll(() => image.evaluate((element) => element.naturalWidth)).toBeGreaterThan(0);
  }
}

async function inspectPdf(page, bytes) {
  return page.evaluate(async (input) => {
    const directory = new URL("./runtime/pdfjs/", document.baseURI).href;
    const { getDocument, GlobalWorkerOptions, OPS } = await import(directory + "pdf.mjs");
    GlobalWorkerOptions.workerSrc = directory + "pdf.worker.mjs";
    const task = getDocument({ data: new Uint8Array(input), standardFontDataUrl: directory + "standard_fonts/" });
    const pdf = await task.promise;
    try {
      const info = [];
      for (let n = 1; n <= pdf.numPages; n++) {
        const page = await pdf.getPage(n);
        const text = (await page.getTextContent()).items.map(({ str }) => str).join(" ").replace(/\s+/g, " ").trim();
        const { fnArray } = await page.getOperatorList();
        const viewport = page.getViewport({ scale: .4 });
        const canvas = document.createElement("canvas");
        canvas.width = Math.ceil(viewport.width);
        canvas.height = Math.ceil(viewport.height);
        await page.render({ canvas, viewport }).promise;
        const pixels = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height).data;
        let ink = 0;
        for (let p = 0; p < pixels.length; p += 4) if (pixels[p] < 180 && pixels[p + 1] < 180) ink++;
        info.push({
          text, ink,
          width: page.view[2], height: page.view[3],
          vectors: fnArray.filter((code) => code === OPS.constructPath).length,
          images: fnArray.filter((code) => [OPS.paintImageXObject, OPS.paintInlineImageXObject].includes(code)).length,
        });
      }
      return info;
    } finally {
      await task.destroy();
    }
  }, [...bytes]);
}

async function inspectDocx(page, binary) {
  const parts = unzipSync(binary);
  expect(parts["[Content_Types].xml"]).toBeDefined();
  expect(parts["_rels/.rels"]).toBeDefined();
  return page.evaluate((xml) => {
    const doc = new DOMParser().parseFromString(xml, "application/xml");
    const nodes = (name) => [...doc.getElementsByTagNameNS("*", name)];
    return { text: nodes("t").map((t) => t.textContent), breaks: nodes("pageBreakBefore").filter(
      (node) => node.getAttributeNS("http://schemas.openxmlformats.org/wordprocessingml/2006/main", "val") !== "0",
    ).length };
  }, new TextDecoder().decode(parts["word/document.xml"]));
}

async function inspectScore(page, xml) {
  return page.evaluate((source) => {
    const doc = new DOMParser().parseFromString(source, "application/xml");
    const text = (node, path) => node.querySelector(path)?.textContent;
    const all = (path) => [...doc.querySelectorAll(path)];
    return {
      title: text(doc, "work-title"),
      keys: all("key > fifths").map((node) => Number(node.textContent)),
      staffCounts: all("attributes > staves").map((node) => Number(node.textContent)),
      newPages: all("print[new-page]").map((node) => node.getAttribute("new-page")),
      measures: all("measure").map((measure) => [...measure.querySelectorAll("note")].map((note) => [
        text(note, "pitch > step") || null, Number(text(note, "pitch > alter") || 0),
        Number(text(note, "pitch > octave") || 0), Number(text(note, "duration")), Number(text(note, "staff") || 1),
      ])),
      lyrics: all("lyric > text").map((node) => node.textContent),
      directions: all("direction-type > words").map((node) => node.textContent.replace(/\s+/g, " ").trim()),
      notation: all("beam, tie, repeat, dot, rest, accidental").map((node) => [
        node.localName, node.textContent, node.getAttribute("number"),
        node.getAttribute("type"), node.getAttribute("direction"),
      ]),
    };
  }, xml);
}

test("detects a multi-page chord sheet and exports selectable PDF and editable DOCX privately", async ({ page, context }, info) => {
  const outbound = [];
  context.on("request", (request) => {
    const url = new URL(request.url());
    if (!["http:", "https:", "ws:", "wss:"].includes(url.protocol)) return;
    if (url.origin !== "http://127.0.0.1:4173" || !url.pathname.startsWith("/score-transposer/") ||
      request.method() !== "GET" || request.postData() !== null || url.search) outbound.push(request.url());
  });
  await openFile(page, "Café et paroles.pdf", chordFixture());
  await expect(page.locator("#chord-sheet-settings")).toBeVisible();
  await expect(page.locator("#summary")).toContainText("4 chords detected");
  await expect(page.locator("#dl-xml")).toBeHidden();
  await checkPreview(page, "left", 2);
  await checkPreview(page, "right", 2);

  const pdf = await download(page, "#dl-pdf", "Café_et_paroles_plus2.pdf");
  const pages = await inspectPdf(page, pdf);
  expect(pages.map(({ text }) => text)).toEqual(reference.chart.pdfText);
  expect(pages.map(({ width, height }) => [width, height])).toEqual(reference.chart.pdfSizes);
  for (const page of pages) {
    expect(page.images).toBe(0);
    expect(page.ink).toBeGreaterThan(100);
  }
  const docx = await download(page, "#dl-docx", "Café_et_paroles_plus2.docx");
  const word = await inspectDocx(page, docx);
  expect(word.text.filter((run) => run.trim())).toEqual(reference.chart.docxText.filter((run) => run.trim()));
  expect(word.breaks).toBe(1);
  expect(outbound).toEqual([]);

  await page.locator("#semitones").fill("-1");
  await expect(page.locator("#summary")).toContainText("1 semitone down");
  await expect(page.locator("#dl-pdf")).toHaveAttribute("download", "Café_et_paroles_minus1.pdf");
  await page.locator("#language").selectOption("fr");
  await expect(page.locator("#summary")).toContainText("4 accords détectés");
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize().width);
  if (info.project.name === "mobile-webkit") {
    await page.screenshot({ path: info.outputPath("chord-sheet-mobile.png"), fullPage: true });
  }
});

test("matches Python for staff geometry, pitches, rhythms, MusicXML and Word export", async ({ page }, info) => {
  await openFile(page, "Staff example.pdf", staffFixture());
  await expect(page.locator("#summary")).toContainText("2 bars, 6 notes");
  await expect(page.locator("#summary")).toContainText("1 sharp → 3 sharps");
  await checkPreview(page, "left", 2);
  await checkPreview(page, "right", 2);
  await page.locator("#left-view").selectOption("original");
  await checkPreview(page, "left", 2);

  const xml = await download(page, "#dl-xml", "Staff_example_plus2.musicxml");
  expect(await inspectScore(page, xml.toString())).toEqual(reference.staff.score);
  const docx = await download(page, "#dl-docx", "Staff_example_plus2.docx");
  expect((await inspectDocx(page, docx)).text).toEqual(reference.staff.docxText);
  const pdf = await download(page, "#dl-pdf", "Staff_example_plus2.pdf");
  const pages = await inspectPdf(page, pdf);
  expect(pages).toHaveLength(2);
  expect(pages[0].text).toContain("Étude originale");
  expect(pages[0].text).toContain("Sing");
  expect(pages[1].text).toContain("Été");
  for (const [index, page] of pages.entries()) {
    expect(page.width).toBe(595);
    expect(page.height).toBe(842);
    expect(page.vectors).toBeGreaterThan(index ? 10 : 25);
    expect(page.images).toBe(0);
    expect(page.ink).toBeGreaterThan(reference.staff.pdfInk[index] * .45);
  }
  const earlierXml = await page.locator("#dl-xml").getAttribute("href");
  await page.locator("#title-size").fill("28");
  await page.locator("#extra-top-margin").fill("10");
  await page.locator("#system-spacing").fill("6");
  await page.locator("#capo-accidentals").selectOption("flats");
  await expect(page.locator("#dl-xml")).not.toHaveAttribute("href", earlierXml);
  await expect(page.locator("#result")).toBeVisible();
  const updated = await download(page, "#dl-xml", "Staff_example_plus2.musicxml");
  expect(updated.toString()).toContain('font-size="28"');
  await checkPreview(page, "right", 2);
  if (info.project.name === "chromium") {
    await page.screenshot({ path: info.outputPath("staff-desktop.png"), fullPage: true });
  }
});

test("recovers from an invalid, malformed or unsupported selection", async ({ page }) => {
  await page.goto("./");
  for (const [buffer, message] of [
    [Buffer.from("garbage"), "Please choose a PDF file."],
    [Buffer.from("%PDF-1.7\n"), "This file could not be read as a PDF."],
    [unsupportedFixture(), "Choose a vector MuseScore PDF or a text PDF with chords on separate lines above lyrics."],
  ]) {
    await page.locator("#file").setInputFiles({ name: "unreadable.pdf", mimeType: "application/pdf", buffer });
    await expect(page.locator("#status")).toContainText(message);
    await expect(page.locator("#create")).toBeDisabled();
  }
  const file = await page.evaluateHandle((bytes) => {
    const transfer = new DataTransfer();
    transfer.items.add(new File([new Uint8Array(bytes)], "dropped.pdf", { type: "application/pdf" }));
    return transfer;
  }, [...chordFixture()]);
  await page.locator("#drop").dispatchEvent("drop", { dataTransfer: file });
  await expect(page.locator("#drop-text")).toContainText("dropped.pdf");
  await expect(page.locator("#create")).toBeEnabled();
  await page.locator("#create").click();
  await expect(page.locator("#summary")).toContainText("4 chords detected");
});

test("engraves the optional original MuseScore vector PDF", async ({ page }, info) => {
  test.skip(info.project.name !== "chromium" || !existsSync(sample), "Optional local MuseScore reference PDF");
  await openFile(page, "Sample.pdf", await readFile(sample), 0);
  await expect(page.locator("#summary")).toContainText("18 bars, 111 notes");
  await checkPreview(page, "left", 1);
  await checkPreview(page, "right", 1);
  const xml = await download(page, "#dl-xml", "Sample_plus2.musicxml");
  if (process.env.MUSESCORE_REFERENCE_XML) {
    const native = await readFile(process.env.MUSESCORE_REFERENCE_XML, "utf8");
    expect(await inspectScore(page, xml.toString())).toEqual(await inspectScore(page, native));
  }
  const pdf = await download(page, "#dl-pdf", "Sample_plus2.pdf");
  const [output] = await inspectPdf(page, pdf);
  expect(output.text).toContain("Noël des enfants du monde");
  expect(output.images).toBe(0);
  expect(output.vectors).toBeGreaterThan(300);
  expect(output.ink).toBeGreaterThan(1000);
});

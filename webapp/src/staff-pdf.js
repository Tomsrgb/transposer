import "svg2pdf.js";
import { readAsset } from "./assets.js";
import { createPdf, fontFamily, fontsFrom } from "./pdf-fonts.js";

function vectorPage(source) {
  const svg = new DOMParser().parseFromString(source, "image/svg+xml").documentElement;
  if (svg.localName !== "svg" || svg.namespaceURI !== "http://www.w3.org/2000/svg") {
    throw new Error("Invalid engraved page.");
  }
  svg.querySelectorAll("script, foreignObject, a, image").forEach((element) => element.remove());
  for (const style of svg.querySelectorAll("style")) {
    if (/@|url\s*\(/i.test(style.textContent)) style.remove();
  }
  for (const element of svg.querySelectorAll("*")) {
    for (const attribute of [...element.attributes]) {
      if (attribute.localName.startsWith("on") ||
          (attribute.localName === "href" && !attribute.value.startsWith("#"))) {
        element.removeAttributeNode(attribute);
      }
    }
  }
  // Verovio SVG uses paths for music glyphs, and text for lyrics and credits.
  // Use the embedded font for searchable Unicode text and consistent metrics.
  for (const text of svg.querySelectorAll("text, tspan")) text.setAttribute("font-family", fontFamily);
  return svg;
}

export async function staffPdf(pages, assets) {
  const fonts = await fontsFrom(assets, readAsset);
  const pdf = createPdf(595, 842, fonts);
  for (const [index, page] of pages.entries()) {
    if (index) pdf.addPage();
    const svg = vectorPage(page);
    const width = parseFloat(svg.getAttribute("width"));
    const height = parseFloat(svg.getAttribute("height"));
    if (!(width > 0 && height > 0)) throw new Error("Invalid engraved page dimensions.");
    // Verovio's inner SVG normally fills the outer viewport. Give that viewport
    // in engraving units before scaling the outer SVG to PDF points.
    const inner = svg.querySelector("svg.definition-scale");
    if (inner) {
      inner.setAttribute("width", width);
      inner.setAttribute("height", height);
    }
    svg.setAttribute("viewBox", `0 0 ${width} ${height}`);
    svg.setAttribute("width", "595");
    svg.setAttribute("height", "842");
    await pdf.svg(svg, { width: 595, height: 842, loadExternalStyleSheets: false });
    await new Promise((resolve) => setTimeout(resolve, 0));
  }
  return pdf.output("arraybuffer");
}

import { jsPDF } from "jspdf";

const fontFiles = {
  normal: "DejaVuSans.ttf",
  bold: "DejaVuSans-Bold.ttf",
  italic: "DejaVuSans-Oblique.ttf",
  bolditalic: "DejaVuSans-BoldOblique.ttf",
};

export const fontFamily = "DejaVuSans";
export const fontStyle = (bold, italic) => (bold && italic ? "bolditalic" : bold ? "bold" : italic ? "italic" : "normal");

export async function fontsFrom(assets, read) {
  return Promise.all(Object.entries(fontFiles).map(async ([style, file]) => {
    const bytes = await read(assets + "fonts/" + file);
    let binary = "";
    for (let i = 0; i < bytes.length; i += 8192) {
      binary += String.fromCharCode(...bytes.subarray(i, i + 8192));
    }
    return { style, file, binary };
  }));
}

export function createPdf(width, height, fonts) {
  const pdf = new jsPDF({
    unit: "pt", format: [width, height], orientation: width > height ? "landscape" : "portrait",
    putOnlyUsedFonts: true, compress: true,
  });
  for (const { style, file, binary } of fonts) {
    pdf.addFileToVFS(file, binary);
    pdf.addFont(file, fontFamily, style);
  }
  return pdf;
}

export function textMeasurer(fonts) {
  const pdf = createPdf(595, 842, fonts);
  return (text, size, bold, italic) => {
    pdf.setFont(fontFamily, fontStyle(bold, italic));
    pdf.setFontSize(size);
    return pdf.getTextWidth(text);
  };
}

export function chartPdf(pages, fonts) {
  const [{ width, height }] = pages;
  const pdf = createPdf(width, height, fonts);
  for (const [index, page] of pages.entries()) {
    if (index) pdf.addPage([page.width, page.height], page.width > page.height ? "landscape" : "portrait");
    for (const word of page.words) {
      pdf.setFont(fontFamily, fontStyle(word.bold, word.italic));
      pdf.setFontSize(word.size);
      let x = word.x;
      for (const run of word.runs) {
        pdf.setTextColor(run.color);
        pdf.text(run.text, x, word.y, { horizontalScale: word.horizontal_scale });
        x += pdf.getTextWidth(run.text) * word.horizontal_scale;
      }
    }
  }
  return new Uint8Array(pdf.output("arraybuffer"));
}

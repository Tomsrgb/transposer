const text = (font, size, x, y, value) => {
  const encoded = Buffer.from(value, "latin1").toString("hex");
  return `BT /${font} ${size} Tf 1 0 0 1 ${x} ${y} Tm <${encoded}> Tj ET`;
};
const line = (x0, y0, x1, y1) => `${x0} ${y0} m ${x1} ${y1} l S`;

function pdf(pages, size = [400, 400]) {
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    `<< /Type /Pages /Count ${pages.length} /Kids [${pages.map((_, i) => `${i * 2 + 7} 0 R`).join(" ")}] >>`,
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>",
    "<< /Type /Font /Subtype /Type1 /BaseFont /MScoreTest /FontDescriptor 6 0 R " +
      `/FirstChar 70 /LastChar 87 /Widths [${"600 ".repeat(18)}] ` +
      "/Encoding << /BaseEncoding /WinAnsiEncoding /Differences [ 70 /uniE19C /uniE19E 81 /uniE12D 83 /uniE10E 87 /uniE12B ] >> >>",
    "<< /Type /FontDescriptor /FontName /MScoreTest /FontBBox [0 -200 600 800] >>",
  ];
  for (const [i, commands] of pages.entries()) {
    const stream = commands.join("\n") + "\n";
    objects.push(`<< /Type /Page /Parent 2 0 R /MediaBox [0 0 ${size.join(" ")}] ` +
      `/Resources << /Font << /T 3 0 R /B 4 0 R /M 5 0 R >> >> /Contents ${i * 2 + 8} 0 R >>`);
    objects.push(`<< /Length ${stream.length} >>\nstream\n${stream}endstream`);
  }
  let body = "%PDF-1.4\n";
  const offsets = objects.map((object, i) => {
    const offset = body.length;
    body += `${i + 1} 0 obj\n${object}\nendobj\n`;
    return offset;
  });
  const index = body.length;
  body += `xref\n0 ${objects.length + 1}\n0000000000 65535 f \n`;
  for (const offset of offsets) body += `${String(offset).padStart(10, "0")} 00000 n \n`;
  body += `trailer\n<< /Size ${objects.length + 1} /Root 1 0 R >>\nstartxref\n${index}\n%%EOF\n`;
  return Buffer.from(body);
}

function system(y, kind, quarterNotes = false) {
  const commands = Array.from({ length: 5 }, (_, i) => line(60, y - 4 * i, 340, y - 4 * i));
  commands.push(text("M", 9, 66, y - (kind === "G" ? 12 : 4), kind));
  commands.push(text("M", 9, 73, y, "S"));
  if (quarterNotes) {
    for (const [i, pitch] of [8, 6, 4, 2].entries()) {
      commands.push(text("M", 9, 110 + 55 * i, y - pitch, "Q"));
    }
  } else commands.push(text("M", 9, 110, y - 8, "W"));
  return commands;
}

export const staffFixture = () => pdf([
  [
    "0.5 w", text("B", 16, 160, 370, "Étude originale"),
    text("T", 10, 60, 332, "Test lyricist"), text("T", 10, 312, 332, "Test composer"),
    ...system(300, "G", true), ...system(220, "F"),
    line(60, 204, 60, 300), line(340, 204, 340, 300),
    text("B", 10, 110, 312, "Sol/Si"), text("T", 10, 110, 262, "Sing"), text("T", 10, 164, 262, "again"),
  ],
  [
    "0.5 w", ...system(300, "G"), line(340, 284, 340, 300),
    text("B", 10, 110, 312, "Mim"), text("T", 10, 110, 262, "Été"),
  ],
]);

export const chordFixture = () => {
  const chart = (heading, chords, lyrics) => [
    text("B", 14, 55, 370, heading),
    "0.09 0.30 0.65 rg",
    text("B", 11, 55, 310, chords[0]), text("B", 11, 185, 310, chords[1]),
    "0 g",
    text("T", 11, 55, 290, lyrics[0]), text("T", 11, 185, 290, lyrics[1]),
    text("T", 11, 55, 275, "La suite des paroles"),
  ];
  return pdf([chart("Refrain", ["C", "G/B"], ["Café du matin", "Le soleil arrive"]),
    [], chart("Couplet", ["Bb", "Dm"], ["Le ciel est bleu", "Tout va bien"])]);
};

export const unsupportedFixture = () => pdf([[text("T", 10, 60, 300, "Just an ordinary introduction.")]]);



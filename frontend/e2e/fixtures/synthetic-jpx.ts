import { Buffer } from "node:buffer";

// 32 × 32 synthetic red and blue rectangles. Encoded locally as JPEG 2000, with only the raw codestream retained.
const image = Buffer.from("/0//UQAvAAAAAAAgAAAAIAAAAAAAAAAAAAAAIAAAACAAAAAAAAAAAAADBwEBBwEBBwEB/1IADAAAAAEBBQQEAAD/XAAjIncedup26na8bwBvAG7iZ0xnTGdkUANQA1BFV9JX0ldh/2QAEQABS2FrYWR1LXY1LjIuMf+QAAoAAAAAARAAAf+Tz9QMBzpowHzAgAQIx+QEAJ/B94EAByzH8AYAAsAIx9IIBWPA+wFAAWtRP1XD8gcACB4e/lTqHMPyBwABZgr+YPtPwPpGABfW41v9LxmYCPgwHcPvEAAXKuExBP9qMzDuMwBXDatjw+8QABfW4zEFALU9jbfWCSOXVB/B8wwAIhoJn90JzjMAEsBgx9goACFuByFGjVWc7MdVPH6fIy3kVzAjx9guACIaCSFGjVWc7MdVPH6glA5TcYgXQe4fwPjGgDaeQamnRw4BcAKUEg/H2DAANfI/432JD9YcBUYCwH4gfvIAONHlLGwox9goADaeQeN9iQ/WHAVGAsB+IVb3DeDY/9k=", "base64");

export function syntheticJpxPdf(): Buffer {
  const commands = "q 256 0 0 256 0 0 cm /Scan Do Q";
  const objects = [
    "<< /Type /Catalog /Pages 2 0 R >>",
    "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
    "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 256 256] /Resources << /XObject << /Scan 5 0 R >> >> /Contents 4 0 R >>",
    `<< /Length ${commands.length} >>\nstream\n${commands}\nendstream`,
    `<< /Type /XObject /Subtype /Image /Width 32 /Height 32 /ColorSpace /DeviceRGB /BitsPerComponent 8 /Filter /JPXDecode /Length ${image.length} >>\nstream\n${image.toString("latin1")}\nendstream`,
  ];
  let pdf = "%PDF-1.5\n";
  const offsets = objects.map((body, index) => {
    const start = pdf.length;
    pdf += `${index + 1} 0 obj\n${body}\nendobj\n`;
    return start;
  });
  const start = pdf.length;
  pdf += `xref\n0 6\n0000000000 65535 f \n${offsets.map(offset => `${String(offset).padStart(10, "0")} 00000 n \n`).join("")}trailer\n<< /Size 6 /Root 1 0 R >>\nstartxref\n${start}\n%%EOF\n`;
  return Buffer.from(pdf, "latin1");
}

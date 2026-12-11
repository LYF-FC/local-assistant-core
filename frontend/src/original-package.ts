// Spec 103: one ZIP holding the stored original, unchanged, and its SHA256SUMS line. Entries are stored (not
// compressed) with a fixed 1980-01-01 timestamp and no extra fields or comments, so nothing else travels with them.
// Names must be the generated ASCII ones; never pass a title or an uploaded filename.
const DOS_DATE = 0x21;
function crc32(bytes: Uint8Array): number {
  let c = 0xffffffff;
  for (const byte of bytes) {
    c ^= byte;
    for (let i = 0; i < 8; i++) c = (c >>> 1) ^ (c & 1 ? 0xedb88320 : 0);
  }
  return (c ^ 0xffffffff) >>> 0;
}
// Little-endian record: each field is [width in bytes, value].
function record(...fields: [2 | 4, number][]): Uint8Array {
  const out = new Uint8Array(fields.reduce((n, [width]) => n + width, 0)), view = new DataView(out.buffer);
  let at = 0;
  for (const [width, value] of fields) {
    if (width === 2) view.setUint16(at, value, true); else view.setUint32(at, value, true);
    at += width;
  }
  return out;
}
function join(parts: Uint8Array[]): Uint8Array<ArrayBuffer> {
  const out = new Uint8Array(parts.reduce((n, p) => n + p.length, 0));
  let at = 0;
  for (const part of parts) { out.set(part, at); at += part.length; }
  return out;
}
// Stored ZIP of already-generated ASCII entry names. Shared by the Spec 103 and Spec 104 packages.
export function storedZip(entries: { name: string; data: Uint8Array }[]): Uint8Array<ArrayBuffer> {
  const ascii = new TextEncoder();
  const files: Uint8Array[] = [], directory: Uint8Array[] = [];
  let offset = 0;
  for (const { name, data } of entries) {
    const encoded = ascii.encode(name);
    // Version needed, flags, method (stored), time, date, CRC, sizes, name and extra lengths.
    const shared: [2 | 4, number][] = [[2, 20], [2, 0], [2, 0], [2, 0], [2, DOS_DATE], [4, crc32(data)], [4, data.length], [4, data.length], [2, encoded.length], [2, 0]];
    const local = join([record([4, 0x04034b50], ...shared), encoded, data]);
    files.push(local);
    directory.push(join([record([4, 0x02014b50], [2, 20], ...shared, [2, 0], [2, 0], [2, 0], [4, 0], [4, offset]), encoded]));
    offset += local.length;
  }
  const central = join(directory);
  const end = record([4, 0x06054b50], [2, 0], [2, 0], [2, entries.length], [2, entries.length], [4, central.length], [4, offset], [2, 0]);
  return join([...files, central, end]);
}
export function originalPackage(filename: string, bytes: Uint8Array, sha256: string): { filename: string; bytes: Uint8Array<ArrayBuffer> } {
  const entries = [{ name: filename, data: bytes }, { name: "SHA256SUMS", data: new TextEncoder().encode(`${sha256}  ${filename}\n`) }];
  return { filename: filename.replace(/\.[^.]+$/, "-original-with-checksum.zip"), bytes: storedZip(entries) };
}

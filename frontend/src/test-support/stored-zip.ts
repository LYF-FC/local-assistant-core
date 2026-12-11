// Independent reader for the stored (uncompressed) ZIP of spec 103: walks the central directory, then each local header.
export function storedEntries(zip: Uint8Array): { name: string; data: Uint8Array; crc: number }[] {
  const view = new DataView(zip.buffer, zip.byteOffset, zip.byteLength), end = zip.length - 22;
  const fail = () => { throw new Error("Unexpected ZIP layout"); };
  if (end < 0 || view.getUint32(end, true) !== 0x06054b50) fail();
  let at = view.getUint32(end + 16, true);
  return Array.from({ length: view.getUint16(end + 10, true) }, () => {
    if (view.getUint32(at, true) !== 0x02014b50 || view.getUint16(at + 10, true) !== 0) fail();
    const crc = view.getUint32(at + 16, true), size = view.getUint32(at + 24, true), length = view.getUint16(at + 28, true), local = view.getUint32(at + 42, true);
    const name = new TextDecoder().decode(zip.subarray(at + 46, at + 46 + length));
    if (view.getUint32(local, true) !== 0x04034b50) fail();
    const start = local + 30 + view.getUint16(local + 26, true) + view.getUint16(local + 28, true);
    at += 46 + length + view.getUint16(at + 30, true) + view.getUint16(at + 32, true);
    return { name, data: zip.subarray(start, start + size), crc };
  });
}

// Spec 104: the complete readable history of one document as one ZIP (JSON and Markdown). It is composed from the
// existing audited history reads; nothing is written unless every page was read and the revisions are exactly 1..current.
// Original bytes, actor/owner identifiers and the export time are never included.
import * as api from "./documents-api";
import { storedZip } from "./original-package";

type Item = api.History["items"][number] & { snapshot: api.Document };
export type Collected = { complete: true; documentId: string; scope: api.Scope; currentRevision: number; items: Item[] } | { complete: false; reason: string; forgotten?: boolean };
const MAX_REQUESTS = 3; // 50 versions at 25 per page is two requests; a third proves the end was reached.
const incomplete = (reason: string, forgotten = false): Collected => ({ complete: false, reason, forgotten });

export async function collectHistory(row: api.Document, csrf: string, signal: AbortSignal): Promise<Collected> {
  const items: Item[] = [];
  let after = 0;
  for (let request = 0; request < MAX_REQUESTS; request++) {
    const page = await api.history(row, after, csrf, signal);
    if (page.state === "forgotten") return incomplete("This document was forgotten, so its history is no longer readable. Nothing was exported.", true);
    if (page.current_revision !== row.revision) return incomplete("The document changed while its history was being read. Reload it and export again; nothing was exported.");
    for (const item of page.items) {
      if (item.revision !== items.length + 1 || item.snapshot === null) return incomplete("The history is missing a revision, so it cannot be exported completely. Nothing was exported.");
      items.push({ ...item, snapshot: item.snapshot });
    }
    if (page.next_cursor === null) {
      const last = items.at(-1);
      if (items.length !== row.revision || last?.snapshot.sha256 !== row.sha256) return incomplete("The history does not match the current record, so it cannot be exported completely. Nothing was exported.");
      return { complete: true, documentId: row.id, scope: row.scope, currentRevision: row.revision, items };
    }
    if (page.next_cursor !== items.length) return incomplete("The history could not be followed to its end. Nothing was exported.");
    after = page.next_cursor;
  }
  return incomplete("The history is longer than the export reads. Nothing was exported.");
}

const originalName = (id: string, item: Item) => `${id}-v${item.revision}.${item.snapshot.text_origin === "pdf_text" ? "pdf" : "txt"}`;

function entry(id: string, item: Item) {
  const s = item.snapshot;
  return {
    revision: item.revision,
    operation: item.operation,
    created_at: item.created_at,
    snapshot: {
      title: s.title, filename: s.filename, source_reference: s.source_reference, reviewed: s.reviewed,
      sha256: s.sha256, byte_size: s.byte_size, text_origin: s.text_origin, line_count: s.line_count,
      ...(s.extraction ? { extraction: s.extraction, text_sha256: s.text_sha256 } : {}),
      content_text: s.content_text,
    },
    original: { sha256: s.sha256, download_filename: originalName(id, item), included: false },
  };
}

const longestRun = (value: string) => Math.max(0, ...Array.from(value.matchAll(/`+/g), m => m[0].length));
// An inline code span whose delimiter is longer than any backtick run inside it, on one line.
const span = (value: string | number | boolean | undefined) => { const one = String(value).replace(/\s+/g, " "), d = "`".repeat(longestRun(one) + 1); return `${d} ${one} ${d}`; };
// A fenced block whose fence is longer than any backtick run inside it, so no line of the text can close it.
const fenced = (value: string) => { const f = "`".repeat(Math.max(3, longestRun(value) + 1)); return `${f}text\n${value}\n${f}`; };

export function historyMarkdown(c: Extract<Collected, { complete: true }>): string {
  const out = [`# Document history`, "", `- Document: ${span(c.documentId)}`, `- Scope: ${span(c.scope)}`, `- Revisions: ${span(c.items.length)} (oldest first, complete)`,
    "- Original files are not included. Each revision lists its SHA-256 and the name under which that original can be downloaded one at a time from the document history, if it is still retained.",
    "- This file is an unmanaged copy that Butler cannot revoke or erase. Stored values are shown as inert code.", ""];
  for (const item of c.items) {
    const e = entry(c.documentId, item), s = e.snapshot;
    out.push(`## Revision ${e.revision} — ${e.operation}`, "", `- Time (UTC): ${span(e.created_at)}`, `- Title: ${span(s.title)}`, `- Uploaded filename: ${span(s.filename)}`, `- Source reference: ${span(s.source_reference)}`,
      `- Reviewed: ${span(s.reviewed)}`, `- Original SHA-256: ${span(e.original.sha256)}`, `- Original size in bytes: ${span(s.byte_size)}`, `- Original file name for download: ${span(e.original.download_filename)}`,
      `- Text origin: ${span(s.text_origin)}`, `- Lines: ${span(s.line_count)}`);
    if (s.extraction) out.push(`- Extraction: ${span(`${s.extraction.engine} ${s.extraction.version} ${s.extraction.status}, ${s.extraction.pages} pages`)}`, `- Derived text SHA-256: ${span(s.text_sha256)}`);
    out.push("", fenced(s.content_text ?? ""), "");
  }
  return out.join("\n");
}

export function historyPackage(c: Extract<Collected, { complete: true }>): { filename: string; bytes: Uint8Array<ArrayBuffer> } {
  const json = JSON.stringify({
    schema_version: 1, kind: "butler-document-history", document_id: c.documentId, scope: c.scope,
    current_revision: c.currentRevision, revision_count: c.items.length, complete: true, managed_copy: false,
    items: c.items.map(item => entry(c.documentId, item)),
  }, null, 2) + "\n";
  const encoder = new TextEncoder();
  return {
    filename: `${c.documentId}-history.zip`,
    bytes: storedZip([{ name: `${c.documentId}-history.json`, data: encoder.encode(json) }, { name: `${c.documentId}-history.md`, data: encoder.encode(historyMarkdown(c)) }]),
  };
}

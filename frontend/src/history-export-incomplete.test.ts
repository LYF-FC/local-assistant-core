import { beforeEach, expect, it, vi } from "vitest";
import type { Document } from "./documents-api";

// The API reader already rejects these shapes. These tests replace the reader so the collector's own checks
// (the second line of defence) are the only thing between an inconsistent page and a saved file.
const history = vi.hoisted(() => vi.fn());
vi.mock("./documents-api", () => ({ history }));
import { collectHistory } from "./history-export";

const id = "11111111-1111-4111-8111-111111111111", stamp = "2026-12-01T10:00:00Z";
const hash = (n: number) => n.toString(16).padStart(64, "0");
const snapshot = (revision: number) => ({ id, revision, sha256: hash(revision), text_origin: "original_utf8", content_text: `Synthetic text ${revision}` });
const item = (revision: number, snap: unknown = snapshot(revision)) => ({ revision, actor_id: "x", operation: "corrected", created_at: stamp, snapshot: snap });
const row = (revision: number) => ({ id, revision, sha256: hash(revision), scope: "member_a_private" }) as unknown as Document;
const page = (current: number, items: unknown[], next: number | null) => ({ schema_version: 1, document_id: id, current_revision: current, state: "active", items, next_cursor: next });
const collect = (revision: number) => collectHistory(row(revision), "csrf", new AbortController().signal);

beforeEach(() => history.mockReset());

it("saves nothing for an active page that holds a null snapshot", async () => {
  history.mockResolvedValueOnce(page(2, [item(1), item(2, null)], null));
  const c = await collect(2);
  expect(c).toMatchObject({ complete: false });
  expect(c).not.toHaveProperty("forgotten", true);
  expect(history).toHaveBeenCalledTimes(1);
});

it("saves nothing when the cursor disagrees with the number of items read", async () => {
  history.mockResolvedValueOnce(page(30, [item(1), item(2)], 5));
  const c = await collect(30);
  expect(c).toMatchObject({ complete: false });
  expect(history).toHaveBeenCalledTimes(1); // stopped at the cursor check, did not follow it
});

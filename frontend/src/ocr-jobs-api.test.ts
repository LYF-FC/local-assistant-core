import { afterEach, expect, it, vi } from "vitest";
import type { Document } from "./documents-api";
import * as api from "./ocr-jobs-api";

const id = "11111111-1111-4111-8111-111111111111";
const owner = "22222222-2222-4222-8222-222222222222";
const doc = { id, owner_id: owner, scope: "member_a_private", state: "active", revision: 3, can_edit: true } as Document;
const job = {
  id: "33333333-3333-4333-8333-333333333333", document_id: id, state: "queued", revision: 1, attempts: 0, max_attempts: 3, retries: 0, max_retries: 3,
  reason: null, outcome: null, pages: null, source_revision: 3, result_revision: null, created_at: "2026-12-22T10:00:00+00:00",
  updated_at: "2026-12-22T10:00:00+00:00", next_attempt_at: "2026-12-22T10:00:00+00:00", finished_at: null, can_retry: false,
};
const done = { ...job, state: "succeeded", revision: 3, attempts: 1, outcome: "ready", pages: 12, result_revision: 4, next_attempt_at: null, finished_at: job.created_at };
const failed = { ...job, state: "failed", revision: 5, attempts: 3, reason: "worker_unavailable", next_attempt_at: null, finished_at: job.created_at, can_retry: true };
const status = { schema_version: 1, enabled: true, document_id: id, current_revision: 3, limits: { pages: 12, queue_depth: 10, attempts: 3, retries: 3 }, jobs: [done] };
const signal = () => new AbortController().signal;
const mock = (v: unknown, init?: ResponseInit) => { const fetch = vi.fn().mockResolvedValue(new Response(JSON.stringify(v), init)); vi.stubGlobal("fetch", fetch); return fetch; };
afterEach(() => vi.unstubAllGlobals());

it("reads the status with only the scope and keeps the 12-page limit visible", async () => {
  const fetch = mock(status);
  const read = await api.status(doc, "synthetic", signal());
  expect(read.limits.pages).toBe(12);
  expect(fetch.mock.calls[0][0]).toBe(`/api/v1/documents/${id}/ocr-jobs/status`);
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ scope: "member_a_private" });
});

it("queues for the exact current revision and checks the answer", async () => {
  const fetch = mock({ ...job, replayed: false }, { status: 201 });
  expect((await api.queue(doc, "synthetic", signal())).state).toBe("queued");
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ scope: "member_a_private", expected_revision: 3 });
  mock({ ...job, source_revision: 2 });
  await expect(api.queue(doc, "synthetic", signal())).rejects.toThrow("Invalid");
});

it("retries only with the job's fence and expects a requeued job", async () => {
  const fetch = mock({ ...job, id: failed.id, revision: 6, retries: 1 });
  const next = await api.retry(doc, failed as api.OcrJob, "synthetic", signal());
  expect(next.retries).toBe(1);
  expect(JSON.parse(fetch.mock.calls[0][1].body)).toEqual({ scope: "member_a_private", job_id: failed.id, expected_job_revision: 5 });
  mock({ ...job, id: failed.id, revision: 6, retries: 0 });
  await expect(api.retry(doc, failed as api.OcrJob, "synthetic", signal())).rejects.toThrow("Invalid");
});

it.each([
  { document_id: owner },
  { state: "paused" },
  { attempts: 4 },
  { pages: 13, outcome: "ready", result_revision: 4, state: "succeeded" },
  { outcome: "ready" },
  { state: "failed", reason: null },
  { reason: "worker_unavailable" },
  { can_retry: true },
  { state: "succeeded", outcome: "text", pages: 1, result_revision: 4 },
  { source_revision: 0 },
])("refuses an inconsistent job %#", async change => {
  mock({ ...status, jobs: [{ ...job, ...change }] });
  await expect(api.status(doc, "synthetic", signal())).rejects.toThrow("Invalid");
});

it.each([{ jobs: [job, { ...job, id: done.id }] }, { enabled: false }, { limits: { pages: 13, queue_depth: 10, attempts: 3, retries: 3 } }, { document_id: owner }])(
  "refuses an inconsistent status %#", async change => {
    mock({ ...status, jobs: [job], ...change });
    await expect(api.status(doc, "synthetic", signal())).rejects.toThrow("Invalid");
  });

it("sanitizes a refusal without retrying", async () => {
  const fetch = vi.fn().mockResolvedValue(new Response("Synthetic private detail", { status: 409 }));
  vi.stubGlobal("fetch", fetch);
  await expect(api.queue(doc, "synthetic", signal())).rejects.toMatchObject({ status: 409 });
  expect(fetch).toHaveBeenCalledTimes(1);
});

it("describes every state honestly: uncertain, never truncated, nothing saved on failure", () => {
  const text = (j: object) => api.describeJob({ ...job, ...j } as api.OcrJob);
  expect(text({})).toContain("Waiting for the OCR worker");
  expect(text({ state: "running", attempts: 2 })).toBe("Running (attempt 2 of 3).");
  expect(text(done)).toContain("12 pages recognized");
  expect(text(done)).toContain("uncertain");
  expect(text({ ...done, outcome: "resource_limit", pages: 0 })).toContain("Nothing was truncated");
  expect(text({ ...done, outcome: "encrypted", pages: 0 })).toContain("copy-protected");
  expect(text(failed)).toContain("Nothing was saved");
  expect(text({ ...failed, reason: "lease_expired" })).toContain("worker stopped");
  expect(text({ state: "cancelled", reason: "source_changed" })).toContain("document changed");
});

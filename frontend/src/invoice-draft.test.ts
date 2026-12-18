import { describe, expect, it, vi } from "vitest";
import type { Document } from "./documents-api";
import { completeDecisions, destinationProblem, DraftRejected, draftRefusal, localDraftDeadlineMs, localDraftSetup, parseDraft, proposeDestination, sampleDraft, sampleDraftSetup, type DraftRequest } from "./invoice-draft";
import { fields, type Data } from "./invoices-api";

const id = "11111111-1111-4111-8111-111111111111", sha = "a".repeat(64);
const doc = { id, revision: 2, sha256: sha, filename: "Scan.PDF", content_text: "Issuer: Éxample & Co.\nTotal: 12.00" } as Document;
const candidates = Object.fromEntries(fields.map(f => [f, []])) as unknown as Data["candidates"];
candidates.total = [{ raw: "12.00", value: "12.00", issue: null, evidence: { line: 2, quote: "Total: 12.00", pages: [] } }];
candidates.currency = [{ raw: "EURO", value: null, issue: "unsupported_format", evidence: { line: 2, quote: "Total: 12.00", pages: [] } }];
candidates.issuer = [{ raw: "x", value: "Éxample & Co.", issue: null, evidence: { line: 1, quote: "Issuer: Éxample & Co.", pages: [] } }];
const request: DraftRequest = { document_id: id, source_revision: 2, source_sha256: sha, review_revision: 3, candidates };
const answer = (change: object = {}) => ({ document_id: id, source_revision: 2, source_sha256: sha, review_revision: 3, suggestions: { total: { value: "12.00", line: 2, quote: "Total: 12.00" } }, ...change });
const current = { document: doc, reviewRevision: 3 };
const kind = (raw: unknown, now = current) => { try { parseDraft(raw, request, now); return "accepted"; } catch (e) { return (e as DraftRejected).kind; } };

describe("one-screen prototype drafts", () => {
  it("accepts only a draft for the current source and review, grounded in a source line", () => {
    expect(parseDraft(answer(), request, current).total?.value).toBe("12.00");
    for (const stale of [{ document_id: sha }, { source_revision: 1 }, { source_sha256: "b".repeat(64) }, { review_revision: 2 }]) expect(kind(answer(stale))).toBe("stale");
    expect(kind(answer(), { document: doc, reviewRevision: 4 })).toBe("stale");
    expect(kind(answer(), { document: { ...doc, revision: 3 }, reviewRevision: 3 })).toBe("stale");
  });
  it("refuses a whole draft that is malformed, ungrounded or tries to carry more than suggestions", () => {
    const one = (s: object, field = "total") => kind(answer({ suggestions: { [field]: s } }));
    expect(kind(null)).toBe("invalid");
    expect(kind(answer({ suggestions: [] }))).toBe("invalid");
    expect(one({ value: "12.00", line: 2, quote: "Total: 99.00" })).toBe("invalid");
    expect(one({ value: "12.00", line: 9, quote: "Total: 12.00" })).toBe("invalid");
    expect(one({ value: "twelve", line: 2, quote: "Total: 12.00" })).toBe("invalid");
    expect(one({ value: "x", line: 2, quote: "Total: 12.00" }, "folder")).toBe("invalid");
    // A real quoted line does not support another field, another value or an unsupported candidate.
    expect(one({ value: "13.00", line: 2, quote: "Total: 12.00" })).toBe("invalid");
    expect(one({ value: "12.00", line: 1, quote: "Issuer: Éxample & Co." })).toBe("invalid");
    expect(one({ value: "EUR", line: 2, quote: "Total: 12.00" }, "currency")).toBe("invalid");
    expect(one({ value: "12.00", line: 2, quote: "Total: 12.00" }, "due_on")).toBe("invalid");
    expect(one({ value: "Éxample & Co.", line: 2, quote: "Total: 12.00" }, "issuer")).toBe("invalid");
    expect(Object.keys(parseDraft(answer({ attest_original: true, destination: "nas" }), request, current))).toEqual(["total"]);
  });
  it("the labelled sample replays candidates after a delay and stops when aborted", async () => {
    vi.useFakeTimers();
    const done = sampleDraft(request, new AbortController().signal);
    await vi.advanceTimersByTimeAsync(3000);
    expect(parseDraft(await done, request, current).issuer?.value).toBe("Éxample & Co.");
    const control = new AbortController(), aborted = sampleDraft(request, control.signal);
    control.abort();
    await expect(aborted).rejects.toThrow("Aborted");
    vi.useRealTimers();
  });
  it("keeps the legacy 20-second client deadline and follows a configured server deadline with a fixed margin", () => {
    for (const unset of [undefined, "", "  "]) expect(localDraftDeadlineMs(unset)).toBe(20000);
    expect(localDraftSetup("household_shared", "synthetic-csrf", undefined).timeoutMs).toBe(20000);
    expect(localDraftDeadlineMs("12")).toBe(20000);
    expect(localDraftDeadlineMs("30")).toBe(38000);
    expect(localDraftDeadlineMs(" 45 ")).toBe(53000);
    expect(localDraftSetup("household_shared", "synthetic-csrf", "45").timeoutMs).toBe(53000);
    // The client always outlives the server inference deadline and stays inside the 60-second preparation lifetime.
    for (let s = 12; s <= 45; s++) { expect(localDraftDeadlineMs(s)).toBeGreaterThan(s * 1000); expect(localDraftDeadlineMs(s)).toBeLessThan(60000); }
    // Anything else keeps the default instead of lengthening the wait.
    for (const bad of ["11", "46", "100", "1e1", "12.0", "+15", "-20", "abc", "30s", "٣٠", NaN, 3.5, 1000]) expect(localDraftDeadlineMs(bad)).toBe(20000);
    // The opt-in sample setup is untouched.
    expect(sampleDraftSetup.timeoutMs).toBe(10000);
  });
  it("a slow local draft survives past 20 seconds when configured, and is aborted at the deadline so manual review stays", async () => {
    vi.useFakeTimers();
    const reply = { ...answer(), schema_version: 1, scope: "household_shared", status: "drafted", model_invoked: true, execution_allowed: false };
    let seen: AbortSignal | undefined;
    // A runtime that answers after `delay` milliseconds, or fails when the browser aborts the request.
    const slow = (delay: number) => vi.fn((_url: string, init: RequestInit) => new Promise<Response>((resolve, reject) => {
      seen = init.signal as AbortSignal;
      const timer = setTimeout(() => resolve(new Response(JSON.stringify(reply))), delay);
      seen.addEventListener("abort", () => { clearTimeout(timer); reject(new DOMException("Aborted", "AbortError")); }, { once: true });
    }));
    // The screen's timer: abort at timeoutMs and fall back to manual review.
    const run = async (setup: ReturnType<typeof localDraftSetup>, delay: number) => {
      vi.stubGlobal("fetch", slow(delay));
      const control = new AbortController();
      let outcome = "waiting";
      const timer = setTimeout(() => { control.abort(); outcome = "timeout"; }, setup.timeoutMs);
      const result = setup.provider(request, control.signal).then(raw => { clearTimeout(timer); outcome =parseDraft(raw, request, current).total ? "applied" : "empty"; }, () => { if (outcome === "waiting") outcome = "failed"; });
      await vi.advanceTimersByTimeAsync(delay + 1);
      await vi.advanceTimersByTimeAsync(setup.timeoutMs);
      await result; clearTimeout(timer);
      return { outcome, aborted: control.signal.aborted };
    };
    // Legacy default: a draft at 30 seconds is too late and the request is aborted.
    expect(await run(localDraftSetup("household_shared", "synthetic-csrf", undefined), 30000)).toEqual({ outcome: "timeout", aborted: true });
    expect(seen?.aborted).toBe(true);
    // A configured 45-second server deadline: the same 30-second draft arrives and applies, nothing is aborted.
    expect(await run(localDraftSetup("household_shared", "synthetic-csrf", "45"), 30000)).toEqual({ outcome: "applied", aborted: false });
    // Beyond even the configured deadline the browser still aborts, so manual review is never blocked.
    expect(await run(localDraftSetup("household_shared", "synthetic-csrf", "45"), 60000)).toEqual({ outcome: "timeout", aborted: true });
    vi.useRealTimers(); vi.unstubAllGlobals();
  });
  it("shows the same name the server would suggest, or a manual one while a part is undecided", () => {
    const yes = (value: string) => ({ state: "confirmed" as const, value });
    expect(proposeDestination({ issuer: yes("Éxample & Co."), invoice_number: yes("INV 0042/B"), issued_on: yes("2026-11-01") }, doc))
      .toEqual({ folder: "invoices/2026/example-co", filename: `2026-11-01_example-co_inv-0042-b_${id}.pdf` });
    expect(proposeDestination({ issuer: yes("CON"), invoice_number: yes("1"), issued_on: yes("2026-11-01") }, doc)).toEqual({ folder: "invoices/manual", filename: `${id}.pdf` });
    expect(proposeDestination({ issuer: { state: "unknown", value: null } }, doc).folder).toBe("invoices/manual");
    expect(destinationProblem({ folder: "invoices/manual", filename: "a.pdf" }, doc)).toBeNull();
    for (const d of [{ folder: "/invoices/x", filename: "a.pdf" }, { folder: "invoices/..", filename: "a.pdf" }, { folder: "invoices/x", filename: "a.txt" }, { folder: "invoices/x", filename: "a..pdf" }]) expect(destinationProblem(d, doc)).toBeTruthy();
  });
  it("asks the local endpoint for the exact revisions and refuses authority or unbound suggestions", async () => {
    const reply = (change: object = {}) => ({ ...answer(), schema_version: 1, scope: "household_shared", status: "drafted", model_invoked: true, execution_allowed: false, ...change });
    const send = vi.fn(async (_url: string, _init: RequestInit) => new Response(JSON.stringify(reply())));
    vi.stubGlobal("fetch", send);
    const setup = localDraftSetup("household_shared", "synthetic-csrf"), signal = new AbortController().signal;
    const raw = await setup.provider(request, signal);
    expect(setup.local).toBe(true);
    expect(send.mock.calls[0][0]).toBe(`/api/v1/invoices/${id}/draft`);
    expect(JSON.parse(send.mock.calls[0][1].body as string)).toEqual({ scope: "household_shared", expected_document_revision: 2, expected_review_revision: 3 });
    expect(parseDraft(raw, request, current).total?.value).toBe("12.00");
    expect(draftRefusal(raw)).toBeNull();
    for (const [status, refusal] of [["abstained", "abstained"], ["disabled", "disabled"], ["no_candidates", "nothing"], ["unavailable", "model"], ["invalid", "invalid"]]) {
      send.mockResolvedValueOnce(new Response(JSON.stringify(reply({ status, suggestions: {} }))));
      expect(draftRefusal(await setup.provider(request, signal))).toBe(refusal);
    }
    for (const bad of [{ execution_allowed: true }, { status: "prepared" }, { status: "abstained" }, { suggestions: {} }, { scope: "member_a_private" }, { document_id: sha }]) {
      send.mockResolvedValueOnce(new Response(JSON.stringify(reply(bad))));
      await expect(setup.provider(request, signal)).rejects.toThrow("Invalid invoice response");
    }
    send.mockResolvedValueOnce(new Response("{}", { status: 409 }));
    await expect(setup.provider(request, signal)).rejects.toMatchObject({ status: 409 });
    vi.unstubAllGlobals();
  });
  it("never completes a review with an undecided or ungrounded field", () => {
    const all = Object.fromEntries(fields.map(f => [f, { state: "unknown" as const, value: null, line: null, note: "" }]));
    expect(completeDecisions(all as never)).toBeTruthy();
    expect(completeDecisions({ ...all, total: null } as never)).toBeNull();
    expect(completeDecisions({ ...all, total: { state: "confirmed", value: "0.00", line: null, note: " " } } as never)).toBeNull();
    expect(completeDecisions({ ...all, total: { state: "confirmed", value: "0.00", line: 2, note: "" } } as never)).toBeTruthy();
  });
});

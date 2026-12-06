import { describe, expect, it, vi } from "vitest";
import type { Document } from "./documents-api";
import { completeDecisions, destinationProblem, DraftRejected, draftRefusal, localDraftSetup, parseDraft, proposeDestination, sampleDraft, type DraftRequest } from "./invoice-draft";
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

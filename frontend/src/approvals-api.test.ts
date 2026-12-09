import { afterEach, describe, expect, it, vi } from "vitest";
import { available, decide, DENIED_TEXT, exactlyDisplayable, listApprovals, operate, parseApproval, readApproval, REFUSED_TEXT, UNCONFIRMED_TEXT } from "./approvals-api";
import { record } from "./test-support/approvals";
import { approval, approvalPage, me, other, scope, session, uid } from "./test-support/attention";

const signal = () => new AbortController().signal;
const reply = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });
function mock(...responses: Response[]) {
  const fetch = vi.fn(async (_path: string, _init: RequestInit) => responses.shift()!);
  vi.stubGlobal("fetch", fetch);
  return fetch;
}
afterEach(() => vi.unstubAllGlobals());

describe("approval client", () => {
  it("pages with the cursor through the existing query route", async () => {
    const fetch = mock(reply(approvalPage([approval(2)])));
    await listApprovals(scope, session, signal(), uid(1));
    expect(fetch.mock.calls[0][0]).toBe("/api/v1/approvals/query");
    expect(JSON.parse(String(fetch.mock.calls[0][1].body))).toEqual({ scope, after: uid(1) });
  });
  it("reads one request by id", async () => {
    const row = record();
    const fetch = mock(reply(row));
    expect(await readApproval(scope, uid(1), signal())).toEqual(row);
    expect(fetch.mock.calls[0][0]).toBe(`/api/v1/approvals/${uid(1)}`);
    expect(fetch.mock.calls[0][1].method).toBe("GET");
  });
  it.each([
    ["an extra key", { ...record(), token: "x" }],
    ["a missing key", { ...record(), approved_by: undefined }],
    ["another id", record({ id: uid(2) })],
    ["another scope", record({ scope: "household_shared" })],
    ["an unknown status", { ...record(), status: "done" }],
    ["a bad hash", record({ payload_hash: "xyz" })],
    ["a list payload", { ...record(), payload: [] }],
    ["a bad expiry", record({ expires_at: "later" })],
  ])("rejects a response with %s", (_name, body) => {
    expect(() => parseApproval(JSON.parse(JSON.stringify(body)), scope, uid(1))).toThrow("Invalid approval response");
  });
});

describe("offered actions", () => {
  it("offers cancel only to the requester and never offers consume", () => {
    expect(available(record(), me)).toEqual(["approve", "reject", "cancel"]);
    expect(available(record(), other)).toEqual(["approve", "reject"]);
    expect(available(record({ status: "approved" }), me)).toEqual(["cancel"]);
    expect(available(record({ status: "approved" }), other)).toEqual([]);
  });
  it.each(["rejected", "cancelled", "expired", "consumed"] as const)("offers nothing for %s", status => {
    expect(available(record({ status }), me)).toEqual([]);
  });
  it("offers nothing after expiry, without a binding or for another action type", () => {
    expect(available(record({ expires_at: new Date(Date.now() - 1000).toISOString() }), me)).toEqual([]);
    expect(available(record({ payload_hash: null }), me)).toEqual([]);
    expect(available(record({ policy_version: null }), me)).toEqual([]);
    expect(available(record({ action_type: "synthetic.other" }), me)).toEqual([]);
  });
  it("does not approve a payload the browser would round", () => {
    const payload = JSON.parse('{"deep":[{"amount":9007199254740993}]}');
    expect(exactlyDisplayable(payload)).toBe(false);
    expect(available(record({ payload }), me)).toEqual(["reject", "cancel"]);
    expect(exactlyDisplayable({ amount: 1.5, other: [1, null, "x"] })).toBe(true);
  });
});

describe("decisions", () => {
  it.each([
    ["approve", "approved", "decide", { decision: "approve" }],
    ["reject", "rejected", "decide", { decision: "reject" }],
    ["cancel", "cancelled", "cancel", {}],
  ] as const)("%s echoes the shown binding", async (operation, status, route, extra) => {
    const row = record(), result = { ...row, status };
    const fetch = mock(reply(result));
    expect(await decide(row, operation, session, signal())).toEqual({ kind: "applied", record: result });
    const [path, init] = fetch.mock.calls[0];
    expect(path).toBe(`/api/v1/approvals/${row.id}/${route}`);
    expect(init.method).toBe("POST");
    expect((init.headers as Record<string, string>)["X-CSRF-Token"]).toBe(session.csrfToken);
    expect(JSON.parse(String(init.body))).toEqual({ payload_hash: row.payload_hash, policy_version: row.policy_version, ...extra });
  });
  it.each([
    ["the wrong status", record({ status: "pending" })],
    ["a different hash", record({ status: "approved", payload_hash: "c".repeat(64) })],
    ["a different policy", record({ status: "approved", policy_version: "other" })],
  ])("treats a success with %s as unknown", async (_name, body) => {
    mock(reply(body));
    expect(await decide(record(), "approve", session, signal())).toEqual({ kind: "unconfirmed", message: UNCONFIRMED_TEXT });
  });
  it.each([500, 503, 422])("treats %i as an unknown outcome without retrying", async status => {
    const fetch = mock(reply({ detail: "x" }, status));
    expect((await decide(record(), "approve", session, signal())).kind).toBe("unconfirmed");
    expect(fetch).toHaveBeenCalledTimes(1);
  });
  it("treats a lost connection as an unknown outcome", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("offline"); }));
    expect((await decide(record(), "reject", session, signal())).kind).toBe("unconfirmed");
  });
  it.each([401, 403, 404, 410])("reports %i as denied", async status => {
    mock(reply({ detail: "Access denied" }, status));
    expect(await decide(record(), "cancel", session, signal())).toEqual({ kind: "denied", status, message: DENIED_TEXT });
  });
  it("shows expiry after a refused decision", async () => {
    mock(reply({ detail: "x" }, 409), reply(record({ status: "expired" })));
    expect(await decide(record(), "approve", session, signal())).toMatchObject({ kind: "refused", record: { status: "expired" }, message: `${REFUSED_TEXT} The request has expired.` });
  });
  it("reports a binding mismatch as refused even though the record is still pending", async () => {
    mock(reply({ detail: "Approval is stale or does not match" }, 409), reply(record()));
    expect(await decide(record(), "approve", session, signal())).toMatchObject({ kind: "refused", record: { status: "pending" }, message: expect.stringContaining("Nothing was applied") });
  });
  it("keeps the state unknown when the re-read fails, and denies when access is gone", async () => {
    mock(reply({}, 409), reply({}, 503));
    expect(await decide(record(), "approve", session, signal())).toMatchObject({ kind: "refused", record: null, message: expect.stringContaining("unknown") });
    mock(reply({}, 409), reply({}, 404));
    expect(await decide(record(), "approve", session, signal())).toMatchObject({ kind: "denied", status: 404 });
  });
  it("sends nothing for an unbound record", async () => {
    const fetch = mock();
    await expect(operate(record({ payload_hash: null }), "approve", session, signal())).rejects.toThrow();
    expect(fetch).not.toHaveBeenCalled();
  });
});

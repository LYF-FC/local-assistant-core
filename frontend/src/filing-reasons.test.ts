import { describe, expect, it } from "vitest";
import { filingExplanation, filingReceipt, requestRefusal, unreadReceipt } from "./filing-reasons";

describe("plain-language filing explanations (spec 077)", () => {
  it("never calls an unknown or waiting filing failed, lost or filed", () => {
    for (const f of [{ state: "unknown", reason: "ambiguous_outcome", attempts: 1 }, { state: "unknown", reason: null, attempts: 1 }, { state: "pending", reason: null, attempts: 0 }, { state: "pending", reason: "transient_error", attempts: 1 }]) {
      const text = filingExplanation(f).toLowerCase();
      expect(text).not.toMatch(/\bfailed\b|\bis lost\b|\bhas been lost\b|\bwas filed\b/);
    }
  });
  it("states that an unknown outcome loses nothing and is never written a second time blindly", () => {
    const text = filingExplanation({ state: "unknown", reason: "ambiguous_outcome", attempts: 1 });
    expect(text).toContain("Nothing was lost");
    expect(text).toContain("will not write a second time blindly");
  });
  it("says honestly that three unsuccessful attempts are final even if the destination was only unreachable", () => {
    const text = filingExplanation({ state: "failed", reason: "attempts_exhausted", attempts: 3 });
    expect(text).toContain("final");
    expect(text).toContain("only unreachable");
    expect(text).toContain("nothing was filed");
  });
  it("says a new request needs a new plan revision after a final result, never just 'make a new request'", () => {
    for (const [state, reason] of [["failed", "attempts_exhausted"], ["failed", "collision"], ["failed", null], ["cancelled", "cancelled_by_owner"]] as const) {
      const text = filingExplanation({ state, reason, attempts: 3 });
      expect(text).toContain("new plan revision");
    }
  });
  it("covers every spec 069 cancellation and failure reason without leaking a code", () => {
    for (const reason of ["collision", "plan_changed", "source_changed", "cancelled_by_owner", "owner_unavailable", "scope_unavailable", "reconciled_absent", "transient_error"]) {
      const text = filingExplanation({ state: "cancelled", reason, attempts: 0 });
      expect(text.length).toBeGreaterThan(20);
      expect(text).not.toContain("_");
    }
    expect(filingExplanation({ state: "filed", reason: null, attempts: 1 })).toContain("once");
  });
  it("explains an unproven folder file without adopting it and a filed copy without promising recall", () => {
    const unproven = filingExplanation({ state: "unknown", reason: "ownership_unproven", attempts: 1, destination: "local_folder" });
    expect(unproven).toContain("cannot prove");
    expect(unproven).toContain("nothing was adopted");
    const filed = filingExplanation({ state: "filed", reason: null, attempts: 1, destination: "local_folder" });
    expect(filed).toContain("cannot recall the copy");
    expect(filed).not.toMatch(/\bnothing\b/i);
  });
});

describe("one truthful receipt per destination (spec 081 invoice review)", () => {
  const target = { folder: "invoices/2026/vendor", filename: "synthetic.pdf" };
  const states = [
    ["pending", null, 0], ["pending", null, 1], ["pending", "transient_error", 1], ["unknown", "ambiguous_outcome", 1], ["unknown", "ownership_unproven", 1],
    ["filed", null, 1], ["failed", "collision", 1], ["failed", "attempts_exhausted", 3], ["cancelled", "authority_expired", 0], ["cancelled", "cancelled_by_owner", 0],
  ] as const;
  const render = (destination: string) => states.map(([state, reason, attempts]) => filingReceipt({ state, reason, attempts, destination }, target));
  it("gives every state one headline, one place and one next step", () => {
    for (const destination of ["synthetic", "local_folder"]) for (const r of render(destination)) {
      expect(r.headline).toBeTruthy(); expect(r.where).toBeTruthy(); expect(r.next).toBeTruthy();
    }
  });
  it("never says a pilot-folder result has no file effect, and never points a simulation at the pilot folder", () => {
    for (const r of render("local_folder")) expect(`${r.headline} ${r.where} ${r.next}`).not.toMatch(/no file, folder|metadata|simulat|no file was written|writes no file/i);
    for (const r of render("synthetic")) expect(`${r.headline} ${r.where} ${r.next}`).not.toMatch(/pilot folder|\bcopy:|published/i);
  });
  it("names the exact copy only for a filed folder request", () => {
    expect(filingReceipt({ state: "filed", reason: null, attempts: 1, destination: "local_folder" }, target).where).toBe("Copy: Pilot folder / invoices/2026/vendor/synthetic.pdf");
    expect(filingReceipt({ state: "filed", reason: null, attempts: 1, destination: "local_folder" }, null).where).toContain("earlier or removed plan");
    expect(filingReceipt({ state: "unknown", reason: null, attempts: 1, destination: "local_folder" }, target).where).toContain("may or may not");
    expect(filingReceipt({ state: "pending", reason: null, attempts: 1, destination: "local_folder" }, target).where).toContain("may be being written now");
    expect(filingReceipt({ state: "pending", reason: null, attempts: 0, destination: "local_folder" }, target).where).toContain("Nothing has been written yet");
  });
  it("tells a waiting folder request what an unavailable folder looks like and what is safe", () => {
    const waiting = filingReceipt({ state: "pending", reason: null, attempts: 0, destination: "local_folder" }, target).next;
    expect(waiting).toContain("unavailable");
    expect(waiting).toContain("Cancelling now is safe");
  });
  it("claims nothing was requested only after a definite refusal", () => {
    for (const status of [401, 403, 404, 409, 422, 429]) expect(requestRefusal(status, "local_folder")).toContain("Nothing was requested or written");
    for (const status of [null, 500, 502, 503]) {
      expect(requestRefusal(status, "local_folder")).toContain("could not confirm");
      expect(requestRefusal(status, "local_folder")).not.toMatch(/nothing was/i);
    }
  });
});

it("claims nothing about an open filing whose status could not be read", () => {
  for (const destination of ["synthetic", "local_folder"]) {
    const r = unreadReceipt({ state: "pending", reason: null, attempts: 0, destination }, { folder: "invoices/manual", filename: "a.pdf" });
    expect(`${r.headline} ${r.where} ${r.next}`).not.toMatch(/nothing has been written|nothing was|not started|cancelling/i);
    expect(r.next).toContain("Do not request it again");
  }
});

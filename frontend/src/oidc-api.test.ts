import { afterEach, expect, it, vi } from "vitest";
import { getSignInOptions, isHomeComputer } from "./oidc-api";

const getOidcStatus = async () => (await getSignInOptions()).oidc;

const mock = (value: unknown, init?: ResponseInit) => { const fetch = vi.fn().mockResolvedValue(new Response(typeof value === "string" ? value : JSON.stringify(value), init)); vi.stubGlobal("fetch", fetch); return fetch; };
afterEach(() => vi.unstubAllGlobals());

it("reads the browser state from the enabled feature without storing anything", async () => {
  const fetch = mock({ enabled: true, browser: "approved" });
  expect(await getOidcStatus()).toEqual({ browser: "approved" });
  expect(fetch.mock.calls[0][0]).toBe("/api/v1/auth/oidc/status");
  expect(fetch.mock.calls[0][1]).toMatchObject({ credentials: "same-origin", cache: "no-store", redirect: "error" });
});

it("says that an address takes no password only when the server says exactly that", async () => {
  mock({ enabled: true, browser: "approved", local_sign_in: false });
  expect(await getOidcStatus()).toEqual({ browser: "approved", localSignIn: false });
  mock({ enabled: true, browser: "approved", local_sign_in: 0 });
  expect(await getOidcStatus()).toEqual({ browser: "approved" });
});

it("hides the feature while it is off, on any failure and on an unexpected answer", async () => {
  mock("", { status: 404 });
  expect(await getOidcStatus()).toBeNull();
  mock({ enabled: false, browser: "approved" });
  expect(await getOidcStatus()).toBeNull();
  mock({ enabled: true, browser: "granted" });
  expect(await getOidcStatus()).toBeNull();
  mock("not json");
  expect(await getOidcStatus()).toBeNull();
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  expect(await getOidcStatus()).toBeNull();
});

it("reads the body of an error reply so the request does not stay open", async () => {
  for (const status of [404, 500]) {
    const response = new Response("Not found", { status });
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(response));
    expect(await getOidcStatus()).toBeNull();
    expect(response.bodyUsed).toBe(true);
  }
});

it("knows the sign-in options only when the server answers the question", async () => {
  for (const status of [404, 403]) { mock("", { status }); expect(await getSignInOptions()).toEqual({ known: true, oidc: null }); }
  for (const status of [400, 429, 500, 503]) { mock("", { status }); expect(await getSignInOptions()).toEqual({ known: false, oidc: null }); }
  for (const body of ["not json", { enabled: true, browser: "granted" }, null]) { mock(body); expect(await getSignInOptions()).toEqual({ known: false, oidc: null }); }
  vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("offline")));
  expect(await getSignInOptions()).toEqual({ known: false, oidc: null });
  mock({ enabled: true, browser: "unknown", local_sign_in: false });
  expect(await getSignInOptions()).toEqual({ known: true, oidc: { browser: "unknown", localSignIn: false } });
});

it("treats only this computer as home", () => {
  for (const host of ["localhost", "127.0.0.1", "[::1]"]) expect(isHomeComputer(host)).toBe(true);
  for (const host of ["butler.example.test", "localhost.example.test", "192.168.1.10", ""]) expect(isHomeComputer(host)).toBe(false);
});

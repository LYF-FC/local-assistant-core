// Spec 122 (provisional number): what the sign-in screen needs to know about provider sign-in. The pages that do the
// work are served by the API and reached by plain navigation, so the Strict session cookie travels with the click.
export type OidcBrowserState = "unknown" | "pending" | "approved" | "revoked";
// `local_sign_in: false` means this address takes no password (spec 127), so the form is not shown.
export type OidcStatus = { browser: OidcBrowserState; localSignIn?: false };
export const OIDC_LOGIN_PATH = "/api/v1/auth/oidc/login";
export const OIDC_BROWSER_PATH = "/api/v1/auth/oidc/browser";
export const OIDC_ENROLL_PATH = "/api/v1/auth/oidc/enroll";
const states: readonly string[] = ["unknown", "pending", "approved", "revoked"];

/** What the sign-in page may show. `known: false` means the server did not say, so nobody should type a password yet. */
export type SignInOptions = { known: boolean; oidc: OidcStatus | null };

/** 404 means the feature is off; 403 means this address offers no provider sign-in. Both leave the password form. */
export async function getSignInOptions(signal?: AbortSignal): Promise<SignInOptions> {
  try {
    const response = await fetch("/api/v1/auth/oidc/status", { credentials: "same-origin", cache: "no-store", redirect: "error", signal });
    // Read the body on every path, even a 404 with nothing to use: an unread reply keeps the request open in Chromium and
    // the page never becomes network-idle.
    const text = await response.text();
    if (!response.ok) return { known: response.status === 404 || response.status === 403, oidc: null };
    const body: unknown = JSON.parse(text);
    if (typeof body !== "object" || body === null) return { known: false, oidc: null };
    const value = body as Record<string, unknown>;
    if (value.enabled !== true || typeof value.browser !== "string" || !states.includes(value.browser)) return { known: false, oidc: null };
    return { known: true, oidc: { browser: value.browser as OidcBrowserState, ...(value.local_sign_in === false ? { localSignIn: false as const } : {}) } };
  } catch { return { known: false, oidc: null }; }
}

/** The home computer itself always offers the password: it is the way back in when anything else fails (spec 127). */
export function isHomeComputer(hostname: string): boolean {
  return hostname === "localhost" || hostname === "127.0.0.1" || hostname === "[::1]";
}

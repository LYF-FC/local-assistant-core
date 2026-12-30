import { OIDC_BROWSER_PATH, OIDC_ENROLL_PATH, OIDC_LOGIN_PATH } from "./oidc-api";
import type { OidcStatus } from "./oidc-api";

// Plain links, not fetch calls: the browser navigates to the API pages, and the Strict session cookie goes with the
// click so the server can end the session this browser already holds. Nothing here grants access; an operator does.
export default function OidcSignIn({ status }: { status: OidcStatus }) {
  const approved = status.browser === "approved";
  return <section className="oidc-signin" aria-label="Sign in with the household provider">
    <h3>Household provider</h3>
    {approved
      ? <p>This browser is approved. Continue with your household sign-in.</p>
      : status.browser === "pending"
        ? <p>Approval for this browser was requested. Once the household operator approves it, return here.</p>
        : <p>This browser must be approved by the household operator before it can use provider sign-in.</p>}
    <div className="oidc-actions">
      {approved && <a className="oidc-button oidc-primary" href={OIDC_LOGIN_PATH}>Sign in with the household provider</a>}
      {!approved && <a className="oidc-button" href={OIDC_BROWSER_PATH}>{status.browser === "pending" ? "Show my approval code" : "Request approval for this browser"}</a>}
      {/* Opened from a Home Screen icon there is no reload button (spec 133). */}
      {status.browser === "pending" && <a className="oidc-button" href="/">Check again</a>}
      <a className="oidc-button" href={OIDC_ENROLL_PATH}>Link my account</a>
    </div>
  </section>;
}

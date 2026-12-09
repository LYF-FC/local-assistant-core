// Isolated synthetic browser test entry; not part of the production build or authentication flow.
// ?prototype=1 turns the one-screen invoice prototype on; the draft is then answered by the test itself, or with
// &local=1 by the local draft provider against the test's mocked API.
import { useState } from "react";
import { createRoot } from "react-dom/client";
import DocumentsPanel from "../src/DocumentsPanel";
import type { DraftRequest, DraftSetup } from "../src/invoice-draft";
import "../src/styles.css";
declare global { interface Window { drafts: { request: DraftRequest; answer: (raw: unknown) => void; aborted: boolean }[] } }
window.drafts = [];
const query = new URLSearchParams(location.search);
const draft: DraftSetup = { timeoutMs: Number(query.get("timeout") ?? 60000), provider: (request, signal) => new Promise(resolve => {
  const entry = { request, answer: resolve, aborted: false };
  signal.addEventListener("abort", () => { entry.aborted = true; });
  window.drafts.push(entry);
}) };
function Harness() {
  const [signedOut, setSignedOut] = useState(0);
  const session = { user: { id: "22222222-2222-4222-8222-222222222222", display_name: "Synthetic browser actor", scopes: ["member_a_private", "household_shared"] }, csrfToken: "synthetic-component-csrf-" + "0".repeat(40) };
  return <main className="shell"><h1>Synthetic invoice flow component test</h1><p>Mocked API data only.</p>
    <DocumentsPanel session={session} onUnauthorized={() => setSignedOut(value => value + 1)} invoicePrototype={query.get("prototype") === "1"} invoiceDraft={query.get("local") === "1" ? undefined : draft} invoiceLocalDraft={query.get("local") === "1"} />
    <output aria-label="Signed out">signed out {signedOut}</output></main>;
}
createRoot(document.getElementById("root")!).render(<Harness />);

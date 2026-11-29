// Isolated synthetic browser test entry; not part of the production build or authentication flow.
import { useState } from "react";
import { createRoot } from "react-dom/client";
import DocumentsPanel from "../src/DocumentsPanel";
import "../src/styles.css";
function Harness() {
  const [signedOut, setSignedOut] = useState(0), [mounted, setMounted] = useState(true);
  const session = { user: { id: "22222222-2222-4222-8222-222222222222", display_name: "Synthetic browser actor", scopes: ["member_a_private", "household_shared"] }, csrfToken: "synthetic-component-csrf-" + "0".repeat(40) };
  return <main className="shell"><h1>Synthetic documents component test</h1><p>Mocked API data only. This entry does not test or alter product sign-in or HTTPS.</p>
    <button onClick={() => setMounted(false)}>Unmount documents</button>
    {mounted && <DocumentsPanel session={session} onUnauthorized={() => setSignedOut(value => value + 1)} />}
    <output aria-label="Signed out" data-count={signedOut}>signed out {signedOut}</output></main>;
}
createRoot(document.getElementById("root")!).render(<Harness />);

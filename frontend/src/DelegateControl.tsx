import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { listRecipients, TaskError } from "./tasks-api";
import type { Recipient, TaskScope } from "./tasks-api";

// Owner-only control for shared work. Members are listed only after the owner asks.
export default function DelegateControl({ scope, ownerId, currentId, session, busy, onDelegate, onUnauthorized }: { scope: TaskScope; ownerId: string; currentId: string | null; session: Session; busy: boolean; onDelegate: (id: string) => void; onUnauthorized: () => void }) {
  const delegated = currentId && currentId !== ownerId ? currentId : null;
  const [members, setMembers] = useState<Recipient[] | null>(null);
  const [choice, setChoice] = useState(delegated ?? ownerId);
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);
  useEffect(() => () => active.current?.abort(), []);
  async function load() {
    active.current?.abort(); const controller = new AbortController(); active.current = controller; setError("");
    try { const result = await listRecipients(scope, session.csrfToken, controller.signal); if (!controller.signal.aborted) { setMembers(result); setChoice(delegated ?? ownerId); } }
    catch (e) {
      if (controller.signal.aborted) return;
      if (e instanceof TaskError && e.status === 401) onUnauthorized();
      setError("Household members are unavailable. Reload before delegating.");
    }
  }
  const name = members?.find(m => m.id === delegated)?.display_name;
  return <fieldset><legend>Delegation</legend>
    <p>{delegated ? `Delegated to ${name ?? "another member"}.` : "Not delegated."}</p>
    {error && <p role="alert">{error}</p>}
    {!members ? <button type="button" disabled={busy} onClick={() => void load()}>Choose delegate…</button> : <>
      <label>Delegate to<select aria-label="Delegate to" value={choice} disabled={busy} onChange={e => setChoice(e.target.value)}>
        <option value={ownerId}>Nobody (keep with me)</option>
        {delegated && !name && <option value={delegated}>Current delegate (no longer eligible)</option>}
        {members.map(m => <option key={m.id} value={m.id}>{m.display_name}</option>)}
      </select></label>
      <button type="button" disabled={busy || choice === (delegated ?? ownerId)} onClick={() => onDelegate(choice)}>Save delegate</button>
    </>}
  </fieldset>;
}

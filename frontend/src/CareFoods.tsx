import { useEffect, useState } from "react";
import { decideFood, loadFoods } from "./care-api";
import type { Food, FoodAction, Foods, HeldFood } from "./care-api";

type Decided = { name: string; decision: number; symptom?: { entry_id: string } };
const words: Record<FoodAction, string> = { paused: "Pause", resumed: "Resume", excluded: "Leave out", brought_back: "Bring back" };

/** Foods already eaten and the parents' follow-ups (spec 134). Opened on demand, and read again whenever the timeline is.
 * It states dates and what the parents decided; it recommends nothing and never says a food caused a symptom. */
export default function CareFoods({ journalId, readAt, csrf, onError }: { journalId: string; readAt: string; csrf: string; onError: (err: unknown) => void }) {
  const [foods, setFoods] = useState<Foods | null>(null);
  const [open, setOpen] = useState(false);
  const [round, setRound] = useState(0);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  useEffect(() => {
    if (!open) return;
    const controller = new AbortController();
    loadFoods(journalId, csrf, controller.signal).then(next => { if (!controller.signal.aborted) setFoods(next); }).catch(err => { if (!controller.signal.aborted) { setOpen(false); onError(err); } });
    return () => controller.abort();
  }, [open, journalId, readAt, round, csrf, onError]);
  async function decide(food: Decided, action: FoodAction) {
    if (busy) return;
    setBusy(true); setMessage("");
    try {
      const result = await decideFood(journalId, food, action, csrf);
      setMessage(result === "saved" ? `${food.name}: saved for both parents.` : `${food.name} changed since you opened this list. Look at it again.`);
      setRound(n => n + 1);
    } catch (err) { onError(err); } finally { setBusy(false); }
  }
  const actions = (food: Decided, ...list: FoodAction[]) => <span className="care-food-actions">{list.map(action => <button type="button" key={action} disabled={busy} aria-label={`${words[action]}: ${food.name}`} onClick={() => void decide(food, action)}>{words[action]}</button>)}</span>;
  const eaten = (f: Food) => `last on ${f.last_on} · ${f.times === 1 ? "eaten once" : `${f.times} times since ${f.first_on}`}`;
  const line = (f: Food) => <li key={f.name}><strong>{f.name}</strong> · {eaten(f)} {actions(f, "paused", "excluded")}</li>;
  const held = (f: HeldFood, ...list: FoodAction[]) => <li key={f.name}><strong>{f.name}</strong> · since {f.since} {actions(f, ...list)}</li>;
  return <section aria-label="Foods" className="care-foods"><button type="button" aria-expanded={open} onClick={() => { setFoods(null); setMessage(""); setOpen(!open); }}>{open ? "Hide foods" : "Show foods"}</button>
    {open && !foods && <p>Loading…</p>}
    {open && foods && <><h3>Foods</h3>{message && <p role="status">{message}</p>}
      {foods.total === 0 && <p>No food recorded yet.</p>}
      {foods.truncated && <p role="note" className="error">Only the most recent entries were read, so first dates and counts can be wrong, and some foods to offer again can be missing.</p>}
      {foods.asked.length > 0 && <><h4>Pause this new food?</h4><ul>{foods.asked.map(f => <li key={f.name}><strong>{f.name}</strong> · {eaten(f)} · {f.symptom.name ?? "a symptom"} noted on {f.symptom.on} {actions(f, "paused")}<button type="button" disabled={busy} aria-label={`Keep offering: ${f.name}`} onClick={() => void decide(f, "resumed")}>Keep offering</button>{actions(f, "excluded")}</li>)}</ul>
        <p className="hint">The dates match, nothing more. Butler does not know whether the food had anything to do with it. The food counts as paused until one of you answers.</p></>}
      {foods.due.length > 0 && <><h4>New foods to offer again</h4><ul>{foods.due.map(f => <li key={f.name}><strong>{f.name}</strong> · first at lunch on {f.first_on} · due at the {f.due === "next_lunch" ? "next lunch" : "lunch after the next one"} {actions(f, "paused", "excluded")}</li>)}</ul></>}
      {foods.longest_ago.length > 0 && <><h4>Not eaten for the longest time</h4><ul>{foods.longest_ago.map(line)}</ul></>}
      {foods.offered_once.length > 0 && <><h4>Eaten once so far</h4><ul>{foods.offered_once.map(line)}</ul></>}
      {foods.symptom_noted.length > 0 && <><h4>A symptom was noted the same day or the next day</h4><ul>{foods.symptom_noted.map(line)}</ul><p className="hint">The dates match, nothing more. Butler does not know whether the food had anything to do with it.</p></>}
      {foods.paused.length > 0 && <><h4>Paused</h4><ul>{foods.paused.map(f => held(f, "resumed", "excluded"))}</ul></>}
      {foods.excluded.length > 0 && <><h4>Left out</h4><ul>{foods.excluded.map(f => held(f, "brought_back"))}</ul></>}
      {foods.undated.length > 0 && <><h4>Eaten, date unknown</h4><p>{foods.undated.join(", ")}</p></>}</>}
  </section>;
}

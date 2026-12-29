import { useState } from "react";
import { dayEmojis, saveDayEmoji } from "./care-emoji";
import type { Timeline } from "./care-api";

/** The parents' one emoji for a day (spec 139). Butler never chooses it. */
export default function CareDayEmoji({ timeline, csrf, onSaved, onError }: { timeline: Timeline; csrf: string; onSaved: () => void; onError: (err: unknown) => void }) {
  const [open, setOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const chosen = timeline.day_emoji?.emoji;
  async function choose(emoji: string) {
    if (busy) return;
    setBusy(true);
    try { await saveDayEmoji(timeline, emoji, csrf); setOpen(false); onSaved(); } catch (err) { onError(err); } finally { setBusy(false); }
  }
  return <div className="care-emoji"><button type="button" aria-expanded={open} onClick={() => setOpen(!open)}>{chosen ? "Change the day's emoji" : "Choose the day's emoji"}</button>
    {open && <div role="group" aria-label="Emoji of the day">{dayEmojis.map(([emoji, name]) => <button key={emoji} type="button" aria-label={name} aria-pressed={emoji === chosen} disabled={busy} onClick={() => void choose(emoji)}>{emoji}</button>)}</div>}</div>;
}

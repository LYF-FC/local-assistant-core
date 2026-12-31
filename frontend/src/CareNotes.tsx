import { useCallback, useEffect, useState } from "react";
import { closeNote, endKey, loadNotes, makeKey } from "./care-notes";
import type { Note, Notes } from "./care-notes";

type Props = { journalId: string; csrf: string; timezone: string; version: number; busy: boolean; onRead: (note: Note) => void; onError: (error: unknown) => void };

/** Spec 148 step B: what was said to a phone waits here for both parents. It is no entry until one of them saves it. */
export default function CareNotes({ journalId, csrf, timezone, version, busy, onRead, onError }: Props) {
  const [data, setData] = useState<Notes | null>(null);
  const [label, setLabel] = useState("");
  const [fresh, setFresh] = useState("");
  const [message, setMessage] = useState("");
  const [working, setWorking] = useState(false);
  useEffect(() => {
    const controller = new AbortController();
    loadNotes(journalId, csrf, controller.signal).then(next => { if (!controller.signal.aborted) setData(next); }).catch(err => { if (!controller.signal.aborted) onError(err); });
    return () => controller.abort();
  }, [journalId, csrf, version, onError]);
  const run = useCallback(async (action: () => Promise<void>) => {
    setWorking(true); setMessage("");
    try { await action(); } catch (err) { onError(err); } finally { setWorking(false); }
  }, [onError]);
  if (!data) return null;
  const at = (value: string) => new Intl.DateTimeFormat("en-GB", { timeZone: timezone, weekday: "short", hour: "2-digit", minute: "2-digit" }).format(new Date(value));
  const off = busy || working;
  return <>
    {(data.notes.length > 0 || data.removed_unchecked > 0) && <section aria-label="To check" className="care-answer"><h3>To check{data.notes.length > 0 && ` (${data.notes.length})`}</h3>
      {data.notes.length > 0 && <ul className="memory-list">{data.notes.map(n => <li key={n.id}><p><strong>{n.text}</strong></p><p className="hint">{at(n.said_at)} · {n.parent} · {n.phone}</p>
        <button type="button" disabled={off} onClick={() => onRead(n)}>Check</button> <button type="button" disabled={off} onClick={() => void run(async () => setData(await closeNote(journalId, n.id, "discarded", csrf)))}>Remove</button></li>)}</ul>}
      {data.removed_unchecked > 0 && <p className="hint">{data.removed_unchecked === 1 ? "1 note was" : `${data.removed_unchecked} notes were`} removed in the last week because nobody checked {data.removed_unchecked === 1 ? "it" : "them"} for 7 days.</p>}
    </section>}
    <details><summary>Speak without opening Butler</summary>
      <p>Each phone needs its own key for its Shortcut. The key can only add a note to the list “To check”. It cannot read, save or change anything.</p>
      {data.keys.length > 0 && <ul className="memory-list" aria-label="Phones with a key">{data.keys.map(k => <li key={k.id}><p><strong>{k.label}</strong> · {k.parent}</p><button type="button" disabled={off} onClick={() => void run(async () => { setData(await endKey(journalId, k.id, csrf)); setFresh(""); setMessage(`${k.label} can no longer send notes.`); })}>End the key of {k.label}</button></li>)}</ul>}
      <form onSubmit={e => { e.preventDefault(); void run(async () => { const made = await makeKey(journalId, label.trim(), csrf); if (!made) { setMessage("No more keys can be made. End one first."); return; } setData(made.notes); setFresh(made.key); setLabel(""); }); }}>
        <label>Name of the phone<input value={label} maxLength={40} onChange={e => setLabel(e.target.value)} /></label>
        <button type="submit" disabled={off || !label.trim()}>Make a key</button>
      </form>
      {fresh && <div role="status"><p><strong>Copy this key into the Shortcut now. It is not shown again.</strong></p><p><code>{fresh}</code></p><button type="button" onClick={() => setFresh("")}>I have copied it</button></div>}
      {message && <p role="status">{message}</p>}
    </details>
  </>;
}

import { useEffect, useRef, useState } from "react";
import { describeValues, occurrenceLabel } from "./care-api";
import { ReviewedFileError, checkReviewed, kinds, readReviewed, saveReviewed } from "./care-reviewed";
import type { Checked, ReviewedFile, ReviewedItem } from "./care-reviewed";

const plural = (n: number, one: string, many = `${one}s`) => `${n.toLocaleString("en-GB")} ${n === 1 ? one : many}`;
const dayOf = (item: ReviewedItem, timezone: string) => item.occurrence.precision === "date_only" ? item.occurrence.on : new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(new Date(item.occurrence.at));

const SHOWN = 100;

/** A note that was already reviewed line by line (spec 136, slice B): totals, the few open questions, one Save. */
export default function CareReviewedImport({ chosen, journalId, csrf, timezone, onDone, onFailure, onClose }: { chosen: File; journalId: string; csrf: string; timezone: string; onDone: (message: string) => Promise<void>; onFailure: (error: unknown) => void; onClose: () => void }) {
  const [file, setFile] = useState<ReviewedFile | null>(null);
  const [checked, setChecked] = useState<Checked | null>(null);
  const [different, setDifferent] = useState<Record<string, boolean>>({});
  const [progress, setProgress] = useState(0);
  const [saving, setSaving] = useState(false);
  const [message, setMessage] = useState("");
  const stop = useRef(false);
  useEffect(() => {
    const controller = new AbortController(), live = () => !controller.signal.aborted;
    stop.current = false;
    setFile(null); setChecked(null); setDifferent({}); setProgress(0); setMessage("");
    void (async () => {
      try {
        const read = await readReviewed(chosen, timezone);
        if (!live()) return;
        setFile(read);
        const result = await checkReviewed(journalId, read, csrf, n => { if (live()) setProgress(n); }, controller.signal);
        if (live()) { setChecked(result); setProgress(0); }
      } catch (err) {
        if (!live()) return;
        if (err instanceof ReviewedFileError) setMessage(err.message); else { onFailure(err); onClose(); }
      }
    })();
    return () => { stop.current = true; controller.abort(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps -- one file is read once; the callbacks change at each render
  }, [chosen, journalId, csrf, timezone]);

  if (message) return <><p role="status">{message}</p><button type="button" onClick={onClose}>Close</button></>;
  if (!file || !checked) return <p role="status">Checking the note{file ? `: ${progress.toLocaleString("en-GB")} of ${plural(file.items.length, "entry", "entries")}` : ""}…</p>;
  const { counts, questions } = checked, byRef = new Map(file.items.map(i => [i.ref, i]));
  const similar = questions.filter(q => q.reason === "possible_duplicate");
  const left = new Set(questions.filter(q => !different[q.ref]).map(q => q.ref));
  const count = counts.new + similar.filter(q => different[q.ref]).length;

  async function save() {
    if (saving || !file || !count) return;
    setSaving(true); stop.current = false;
    const items = file.items.filter(i => !left.has(i.ref)).map(i => {
      const candidate = similar.find(q => q.ref === i.ref)?.candidate;
      return candidate ? { ...i, duplicate_decision: { decision: "different" as const, candidate_id: candidate.id, candidate_revision: candidate.revision } } : i;
    });
    try {
      const done = await saveReviewed(journalId, file, items, csrf, p => setProgress(p.done), () => stop.current);
      const more = done.done < items.length ? " Stopped. Choose the same file again to carry on." : done.asked.size ? ` ${plural(done.asked.size, "entry", "entries")} left out: a similar entry was saved meanwhile. Choose the same file again to decide.` : "";
      onClose();
      await onDone(`Imported ${plural(done.imported, "entry", "entries")}.${more}`);
    } catch (err) {
      onFailure(err);
      setMessage("The import stopped. What was saved stays saved. Choose the same file again to carry on: nothing is saved twice.");
    }
  }
  return <section aria-label="Reviewed note">
    <p role="status">{plural(file.items.length, "entry", "entries")} from {file.first} to {file.last}: {counts.new.toLocaleString("en-GB")} new, {counts.already_imported.toLocaleString("en-GB")} already imported{similar.length ? `, ${similar.length} to decide` : ""}.</p>
    <ul>{kinds(file.items).map(([name, n]) => <li key={name}>{name}: {n.toLocaleString("en-GB")}</li>)}</ul>
    {counts.changed > 0 && <p className="hint">{plural(counts.changed, "entry was", "entries were")} imported before and {counts.changed === 1 ? "is" : "are"} different in this file. The journal keeps what it has; correct them there if needed.</p>}
    {counts.future > 0 && <p className="hint">{plural(counts.future, "entry", "entries")} in the future left out.</p>}
    {similar.length > SHOWN && <p className="hint">{plural(similar.length - SHOWN, "more similar entry", "more similar entries")} left out. This note may already be in the journal under another file.</p>}
    {similar.slice(0, SHOWN).map(q => { const item = byRef.get(q.ref); return item && q.candidate && <div key={q.ref} role="group" aria-label={`Possible duplicate ${q.ref}`}>
      <p>{dayOf(item, timezone)} {occurrenceLabel(item.occurrence, timezone)} · {item.type} {describeValues(item.values)}. Butler already has {occurrenceLabel(q.candidate.occurrence, timezone)} · {q.candidate.type} {describeValues(q.candidate.values)}.</p>
      <button type="button" aria-pressed={!different[q.ref]} disabled={saving} onClick={() => setDifferent(d => ({ ...d, [q.ref]: false }))}>Same event, leave it out</button>
      <button type="button" aria-pressed={!!different[q.ref]} disabled={saving} onClick={() => setDifferent(d => ({ ...d, [q.ref]: true }))}>Different event, import it</button></div>; })}
    {saving ? <><p role="status">Saving: {progress.toLocaleString("en-GB")} entries handled…</p><button type="button" onClick={() => { stop.current = true; }}>Stop</button></>
      : <><button type="button" disabled={!count} onClick={() => void save()}>{count ? `Import ${plural(count, "entry", "entries")}` : "Nothing to import"}</button><button type="button" onClick={onClose}>Cancel</button></>}
    <p className="hint">Times use {timezone}. The file is not kept. An import cannot be undone in one step, only entry by entry.</p>
  </section>;
}

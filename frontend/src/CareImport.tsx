import { useRef, useState } from "react";
import type { ChangeEvent } from "react";
import { MAX_REQUEST_CHARS, confirmImport, describeValues, importMessage, previewImport, readNote, submissionKey } from "./care-api";
import CareReviewedImport from "./CareReviewedImport";
import { isReviewedFile } from "./care-reviewed";
import type { Conflict, Entry, ImportChoice, ImportItem, ImportPreview } from "./care-api";

// Spec 121 note import. The file is read in memory, sent to the preview and again to the confirmation, and
// is never stored by the browser. The server re-reads the file and decides; this component only collects choices.
type Row = { item: ImportItem; include: boolean; reading: "dmy" | "mdy" | null; asObservation: boolean; allowRepeat: boolean; candidate: Entry | null; decision: "same" | "different" | null; resolutions: Record<string, "keep_existing" | "use_incoming">; conflicts: Conflict[]; notice: string };
const reasons: Record<string, string> = { no_date: "no date above this line", unreadable_date: "the date cannot be read", future: "the date is in the future", too_long: "the line is too long", ambiguous_date: "the date could be read two ways", unrecognized: "no event recognised", repeated_line: "identical line again" };
const title = (type: string) => type.charAt(0).toUpperCase() + type.slice(1);

function toRow(item: ImportItem): Row {
  return { item, include: item.state === "new" || item.state === "possible_duplicate", reading: null, asObservation: false, allowRepeat: false, candidate: item.possible_duplicate, decision: null, resolutions: {}, conflicts: [], notice: "" };
}
function answered(row: Row) {
  const need = row.item.requires;
  if (need.includes("reading") && row.reading === null) return false;
  if (need.includes("as_observation") && !row.asObservation) return false;
  if (need.includes("allow_repeat") && !row.allowRepeat) return false;
  if (row.candidate && (row.decision === null || (row.decision === "same" && row.conflicts.some(c => row.resolutions[c.field] === undefined)))) return false;
  return true;
}
const importable = (row: Row) => row.item.state !== "already_imported" && !row.item.blocked;
const ready = (row: Row) => importable(row) && row.include && answered(row);
function choice(row: Row): ImportChoice {
  const result: ImportChoice = { ref: row.item.ref };
  if (row.item.requires.includes("reading") && row.reading) result.reading = row.reading;
  if (row.item.requires.includes("as_observation")) result.as_observation = true;
  if (row.item.requires.includes("allow_repeat")) result.allow_repeat = true;
  if (row.candidate && row.decision) result.duplicate_decision = { decision: row.decision, candidate_id: row.candidate.id, candidate_revision: row.candidate.revision, ...(row.decision === "same" && Object.keys(row.resolutions).length ? { resolutions: row.resolutions } : {}) };
  return result;
}

export default function CareImport({ journalId, csrf, timezone, onDone, onFailure }: { journalId: string; csrf: string; timezone: string; onDone: (message: string) => Promise<void>; onFailure: (error: unknown) => void }) {
  const [content, setContent] = useState<string | null>(null);
  const [preview, setPreview] = useState<ImportPreview | null>(null);
  const [rows, setRows] = useState<Row[]>([]);
  const [reviewed, setReviewed] = useState<File | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const attempt = useRef<{ key: string; body: string } | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const reset = () => { setContent(null); setPreview(null); setRows([]); setReviewed(null); attempt.current = null; if (input.current) input.current.value = ""; };
  const patch = (ref: string, change: Partial<Row>) => setRows(list => list.map(row => row.item.ref === ref ? { ...row, ...change } : row));

  async function choose(event: ChangeEvent<HTMLInputElement>) {
    const file = event.target.files?.[0];
    reset(); setMessage("");
    if (!file || busy) return;
    if (isReviewedFile(file)) { setReviewed(file); return; }
    setBusy(true);
    try {
      const encoded = await readNote(file);
      const result = await previewImport(journalId, encoded, csrf);
      setContent(encoded); setPreview(result); setRows(result.items.filter(i => i.state !== "already_imported").map(toRow));
    } catch (err) {
      const known = importMessage(err);
      if (known) setMessage(known); else onFailure(err);
      reset();
    } finally { setBusy(false); }
  }
  async function confirm() {
    const sending = rows.filter(ready);
    if (busy || !content || !sending.length) return;
    const choices = sending.map(choice);
    const body = JSON.stringify(choices);
    // The same choices are a retry and keep their key; any change is a new request with a new key.
    if (!attempt.current || attempt.current.body !== body) attempt.current = { key: submissionKey(), body };
    if (content.length + body.length > MAX_REQUEST_CHARS) { setMessage("This note has too many selected lines to import in one step on this installation. Import fewer lines."); return; }
    setBusy(true); setMessage("");
    try {
      const result = await confirmImport(journalId, attempt.current.key, content, choices, csrf);
      if (result.kind === "saved") {
        const skipped = result.already_imported ? ` ${result.already_imported} already imported.` : "";
        reset();
        await onDone(`Imported ${result.imported} ${result.imported === 1 ? "entry" : "entries"}.${skipped}`);
      } else {
        setRows(list => list.map(row => {
          const problem = result.items.find(p => p.ref !== null && row.item.ref.startsWith(p.ref));
          if (!problem) return row;
          if (problem.code === "conflicts_require_review") return { ...row, conflicts: problem.conflicts, candidate: problem.candidate ?? row.candidate, notice: "Values differ. Choose which to keep." };
          return { ...row, candidate: problem.candidate, decision: null, resolutions: {}, conflicts: [], notice: problem.code === "stale_decision" ? "That entry changed. Decide again." : "A similar entry was already saved." };
        }));
        setMessage("Answer the open question, then import again.");
      }
    } catch (err) {
      const known = importMessage(err);
      if (known) setMessage(known); else onFailure(err);
    } finally { setBusy(false); }
  }

  const shown = rows.filter(r => !(r.item.blocked));
  const blocked = rows.filter(r => r.item.blocked);
  const count = rows.filter(ready).length;
  return <section aria-label="Import a note" className="care-import"><h3>Import a note</h3>
    <p className="hint">Choose a Word (.docx) note, or a note already reviewed (.json). Review it here before anything is saved. The file itself is not kept; each saved entry keeps its original line.</p>
    <label>Note file<input ref={input} aria-label="Note file" type="file" accept=".docx,.json,application/json,application/vnd.openxmlformats-officedocument.wordprocessingml.document" disabled={busy} onChange={e => void choose(e)} /></label>
    {reviewed && <CareReviewedImport chosen={reviewed} journalId={journalId} csrf={csrf} timezone={timezone} onDone={onDone} onFailure={onFailure} onClose={reset} />}
    {preview && <section aria-label="Import preview">
      <p role="status">{preview.counts.new + preview.counts.possible_duplicate + preview.counts.review} to review · {preview.counts.already_imported} already imported{preview.counts.not_in_file ? ` · ${preview.counts.not_in_file} saved earlier and not in this note (kept)` : ""}</p>
      <ul className="memory-list">{shown.map(row => <li key={row.item.ref}>
        <label><input type="checkbox" aria-label={`Import line ${row.item.paragraph}`} checked={row.include} onChange={e => patch(row.item.ref, { include: e.target.checked })} /> <strong>{row.item.type ? title(row.item.type) : "Needs your choice"}</strong> · {row.item.date ?? "date to choose"}{row.item.time ? ` ${row.item.time}` : ""}{describeValues(row.item.values) && ` · ${describeValues(row.item.values)}`}</label>
        <p className="hint">Line {row.item.paragraph}: “{row.item.text}”</p>
        {row.item.state === "review" && row.item.review && <p className="hint">{reasons[row.item.review] ?? "needs your answer"}</p>}
        {row.item.requires.includes("reading") && row.item.readings && <div role="group" aria-label={`Date of line ${row.item.paragraph}`}>
          <label><input type="radio" name={`reading-${row.item.ref}`} checked={row.reading === "dmy"} onChange={() => patch(row.item.ref, { reading: "dmy", include: true })} />Day first ({row.item.readings.dmy})</label>
          <label><input type="radio" name={`reading-${row.item.ref}`} checked={row.reading === "mdy"} onChange={() => patch(row.item.ref, { reading: "mdy", include: true })} />Month first ({row.item.readings.mdy})</label></div>}
        {row.item.requires.includes("as_observation") && <label><input type="checkbox" aria-label={`Save line ${row.item.paragraph} as an observation`} checked={row.asObservation} onChange={e => patch(row.item.ref, { asObservation: e.target.checked, include: e.target.checked })} />Save the line as an observation</label>}
        {row.item.requires.includes("allow_repeat") && <label><input type="checkbox" aria-label={`Import line ${row.item.paragraph} again`} checked={row.allowRepeat} onChange={e => patch(row.item.ref, { allowRepeat: e.target.checked, include: e.target.checked })} />This identical line is a separate event</label>}
        {row.candidate && <div role="group" aria-label={`Possible duplicate of line ${row.item.paragraph}`}><p>{row.notice || "A similar entry was already saved."} {row.candidate.actor?.display_name ?? "A parent"} saved {title(row.candidate.type)}{describeValues(row.candidate.values) && ` · ${describeValues(row.candidate.values)}`}. Is this the same event?</p>
          <button type="button" aria-pressed={row.decision === "same"} onClick={() => patch(row.item.ref, { decision: "same" })}>Same event</button>
          <button type="button" aria-pressed={row.decision === "different"} onClick={() => patch(row.item.ref, { decision: "different", conflicts: [], resolutions: {} })}>Different event</button></div>}
        {row.decision === "same" && row.conflicts.map(c => <fieldset key={c.field}><legend>{c.field === "occurrence" ? "Time" : c.field.replace("_", " ")} differs</legend>
          <label><input type="radio" name={`${row.item.ref}-${c.field}`} checked={row.resolutions[c.field] === "keep_existing"} onChange={() => patch(row.item.ref, { resolutions: { ...row.resolutions, [c.field]: "keep_existing" } })} />Keep the saved value ({JSON.stringify(c.existing)})</label>
          <label><input type="radio" name={`${row.item.ref}-${c.field}`} checked={row.resolutions[c.field] === "use_incoming"} onChange={() => patch(row.item.ref, { resolutions: { ...row.resolutions, [c.field]: "use_incoming" } })} />Use the note ({JSON.stringify(c.incoming)})</label></fieldset>)}
      </li>)}</ul>
      {blocked.length > 0 && <details><summary>{blocked.length} {blocked.length === 1 ? "line" : "lines"} left out</summary><ul>{blocked.map(row => <li key={row.item.ref}>Line {row.item.paragraph}: {reasons[row.item.review ?? ""] ?? "cannot be imported"}</li>)}</ul></details>}
      <button type="button" disabled={busy || count === 0} onClick={() => void confirm()}>Import selected{count ? ` (${count})` : ""}</button>
      <button type="button" disabled={busy} onClick={reset}>Cancel</button>
      <p className="hint">Times use {timezone}. Lines you leave unchecked are not saved and stay only in your file.</p>
    </section>}
    {message &&<p role="status">{message}</p>}
  </section>;
}

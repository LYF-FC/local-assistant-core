import { useCallback, useEffect, useRef, useState } from "react";
import type { FormEvent } from "react";
import type { Session } from "./api";
import { CareError, confirmEntries, findSaved, correctable, correctEntry, describeValues, diffValues, draftEntries, editedOccurrence, entryHistory, exportJournal, listJournals, loadTimeline, occurrenceFields, occurrenceLabel, readerNote, shiftDay, submissionKey, voidEntry } from "./care-api";
import CareImport from "./CareImport";
import type { Change, ChangeOption, ConfirmItem, Decision, Entry, EntryType, Journal, Language, OccurrenceInput, Proposal, Reader, Revision, Timeline, Values } from "./care-api";
import CareDaySummary from "./CareDaySummary";
import CareDayEmoji from "./CareDayEmoji";
import CareFoods from "./CareFoods";
import CareHandover from "./CareHandover";
import CareNights from "./CareNights";
import CareReminders from "./CareReminders";
import CareVaccines from "./CareVaccines";
import { answerWhen, chooseType as typeChoice, editWhen, needsName, ready, toItem } from "./care-review";
import type { Item } from "./care-review";
import { askJournal, isQuestion } from "./care-questions";
import type { Answer } from "./care-questions";
import CareChange from "./CareChange";
import CareNotes from "./CareNotes";
import { closeNote } from "./care-notes";
import type { Note } from "./care-notes";
import { atOnceOn, forgetOpen, openSave, rememberOpen, setAtOnce, split } from "./care-at-once";
import type { Attempt, SavedAtOnce } from "./care-at-once";
import { clearSpoken, fit, MOST_SPOKEN, onSpoken, spokenText } from "./spoken";

// Spec 121: one phone screen. Capture text is held only in memory and is never stored by the browser.
const title = (type: string) => type.charAt(0).toUpperCase() + type.slice(1);
const person = (entry: Entry) => entry.actor?.display_name ?? "A parent";

function payload(items: Item[]): ConfirmItem[] {
  return items.map(item => {
    const decision: Decision | undefined = item.candidate && item.decision ? { decision: item.decision, candidate_id: item.candidate.id, candidate_revision: item.candidate.revision, ...(item.decision === "same" && Object.keys(item.resolutions).length ? { resolutions: item.resolutions } : {}) } : undefined;
    return { ref: item.proposal.ref, type: item.type as EntryType, occurrence: item.occurrence, values: item.values, ...(item.proposal.note && item.type === item.proposal.type ? { note: item.proposal.note } : {}), ...(decision ? { duplicate_decision: decision } : {}) };
  });
}

/** The question about a likely duplicate. Another parent's entry asks "same event?"; the same parent's own medicine asks
 * whether it is the same entry or a separate dose; the other parent's medicine asks whether it is the same dose or a new
 * one (spec 130). None says anything about how much or how often to give. */
function duplicateQuestion(item: Item, me: string, timezone: string) {
  const found = item.candidate as Entry;
  const detail = describeValues(found.values);
  const what = `${title(found.type)}${detail && ` · ${detail}`} at ${occurrenceLabel(found.occurrence, timezone)}`;
  if (found.type === "medicine" && found.actor?.id === me) return { text: `You already saved ${what}. Is this the same entry, entered twice, or a separate dose?`, same: "Same entry", different: "Separate dose" };
  if (found.type === "medicine") return { text: `${item.notice ? `${item.notice} ` : ""}${person(found)} already saved ${what}. Is this the same dose, or a new one?`, same: "Same dose", different: "New dose" };
  return { text: `${item.notice || "A similar entry was already saved."} ${person(found)} saved ${what}. Is this the same event?`, same: "Same event", different: "Different event" };
}
const listText = (value: Values[string] | undefined) => value === undefined ? "" : Array.isArray(value) ? value.join(", ") : String(value);
const lists = { entries: "the timeline", date_only: "the date-only list", uncertain: "the time-unknown list", voided: "the voided list" } as const;

function WhenFields({ occurrence, timezone, today, onChange }: { occurrence: OccurrenceInput; timezone: string; today: string; onChange: (next: OccurrenceInput) => void }) {
  const { date, time } = occurrenceFields(occurrence, timezone);
  return <div className="care-when"><label>Date<input aria-label="Date" type="date" value={date} onChange={e => onChange(editedOccurrence(occurrence.precision, e.target.value, time, timezone, today))} /></label>
    <label>Time ({timezone})<input aria-label="Time" type="time" value={time} onChange={e => onChange(editedOccurrence(occurrence.precision, date, e.target.value, timezone, today))} /></label>
    {!date && !time && occurrence.precision === "exact" && <span className="hint"> Both empty means now.</span>}</div>;
}

function EntryLine({ entry, timezone, onOpen }: { entry: Entry; timezone: string; onOpen: (entry: Entry) => void }) {
  const detail = describeValues(entry.values);
  return <li className={entry.voided ? "care-left" : undefined}><button type="button" className="care-entry" onClick={() => onOpen(entry)}><strong>{occurrenceLabel(entry.occurrence, timezone)}</strong> {title(entry.type)}{detail && ` · ${detail}`}{entry.note && ` · ${entry.note}`}{entry.voided && ` · Voided: ${entry.void_reason ?? "no reason given"}`}<span className="hint"> · {entry.contributors.length > 1 ? entry.contributors.map(c => c.display_name).join(" + ") : person(entry)}{entry.revision > 1 ? ` · revision ${entry.revision}` : ""}</span></button></li>;
}

export default function CarePanel({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const csrf = session.csrfToken;
  const [journals, setJournals] = useState<Journal[] | null>(null);
  const [journalId, setJournalId] = useState("");
  const [timeline, setTimeline] = useState<Timeline | null>(null);
  const [day, setDay] = useState<string | null>(null);
  const [text, setText] = useState(() => fit(spokenText()).text);
  const [language, setLanguage] = useState<Language>("en");
  const [items, setItems] = useState<Item[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [selected, setSelected] = useState<Entry | null>(null);
  const [history, setHistory] = useState<Revision[] | null>(null);
  const attempt = useRef<{ key: string; body: string } | null>(null);
  const live = useRef(true);
  const reading = useRef<AbortController | null>(null);
  const entryOnly = useRef(false);
  const me = session.user.id;
  const [change, setChange] = useState<Change | null>(null);
  const [note, setNote] = useState<Note | null>(null); // the note from the list that is in the box
  const [notesRead, setNotesRead] = useState(0);
  const [checking, setChecking] = useState(false);
  const boxed = useRef("");
  const again = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);
  const [round, setRound] = useState(0);
  const [quick, setQuick] = useState(() => atOnceOn(me));
  const [lost, setLost] = useState(() => openSave(me));
  const [saved, setSaved] = useState<SavedAtOnce | null>(null);
  const [unsure, setUnsure] = useState<Attempt | null>(null);
  const fromAddress = useRef(spokenText() !== "");
  const [spoken, setSpoken] = useState(() => spokenText() !== "" && !fit(spokenText()).cut);
  const [tooLong, setTooLong] = useState(() => fit(spokenText()).cut);
  const [waiting, setWaiting] = useState(false);
  const [reader, setReader] = useState<Reader | null>(null);
  const [answer, setAnswer] = useState<(Answer & { question: string }) | null>(null);
  useEffect(() => { live.current = true; return () => { live.current = false; reading.current?.abort(); }; }, []);
  const timezone = timeline?.journal.timezone ?? journals?.find(j => j.id === journalId)?.timezone ?? "UTC";
  const today = timeline?.today ?? new Intl.DateTimeFormat("en-CA", { timeZone: timezone }).format(new Date());

  const fail = useCallback((err: unknown) => {
    if (!live.current) return;
    if (err instanceof CareError && (err.status === 401 || err.status === 403)) {
      setJournals([]); setTimeline(null); setItems([]); setSelected(null); setHistory(null); setText("");
      setError(err.message);
      if (err.status === 401) onUnauthorized();
      return;
    }
    setError(err instanceof CareError ? err.message : "The journal is unavailable. Try again.");
  }, [onUnauthorized]);

  useEffect(() => {
    const controller = new AbortController();
    listJournals(csrf, controller.signal).then(list => { if (!controller.signal.aborted) { setJournals(list); setJournalId(list[0]?.id ?? ""); } }).catch(err => { if (!controller.signal.aborted) { setJournals([]); fail(err); } });
    return () => controller.abort();
  }, [csrf, fail]);
  const refresh = useCallback(async (target: string | null = day) => {
    if (!journalId) return;
    try { const next = await loadTimeline(journalId, target, csrf); if (live.current) { setTimeline(next); setError(""); } } catch (err) { fail(err); }
  }, [journalId, day, csrf, fail]);
  useEffect(() => {
    if (!journalId) return;
    const controller = new AbortController();
    loadTimeline(journalId, day, csrf, controller.signal).then(next => { if (!controller.signal.aborted) { setTimeline(next); setError(""); } }).catch(err => { if (!controller.signal.aborted) fail(err); });
    return () => controller.abort();
  }, [journalId, day, csrf, fail]);

  const update = (ref: string, change: Partial<Item>) => setItems(list => list.map(item => item.proposal.ref === ref ? { ...item, ...change } : item));
  /** A local model can take some seconds (spec 143). The parent can stop waiting: the rules then read the same text at once. */
  async function review(mode: "model" | "rules", asEntry = false) {
    if (!text.trim() || !journalId || unsure || lost || (busy && !reading.current)) return;
    // Another page could open this address too, so a text from the address is never saved without a tap (spec 148).
    const mayGoAtOnce = quick && !fromAddress.current;
    reading.current?.abort();
    const controller = new AbortController();
    reading.current = controller; entryOnly.current = asEntry;
    setBusy(true); setWaiting(mode === "model"); setError(""); setMessage(""); setAnswer(null); setSaved(null); setChange(null);
    try {
      if (!asEntry && !note && isQuestion(text)) {
        const question = text.trim(), found = await askJournal(journalId, question, csrf, controller.signal, mode);
        if (live.current && !controller.signal.aborted) setAnswer({ ...found, question });
        return;
      }
      const draft = await draftEntries(journalId, text.trim(), language, csrf, controller.signal, mode, asEntry, note?.id ?? null);
      if (!live.current || controller.signal.aborted) return;
      if (draft.change) { setChange(draft.change); setItems([]); setReader(null); return; }
      const { attempt: now, rest } = mayGoAtOnce ? split(draft.proposals, draft.at_once_key) : { attempt: null, rest: draft.proposals };
      setItems(rest.map(toItem)); setReader(draft.reader); attempt.current = null;
      if (now) await sendAtOnce(now, rest.length === 0);
    } catch (err) { if (!controller.signal.aborted) fail(err); }
    finally { if (live.current && reading.current === controller) { reading.current = null; setWaiting(false); setBusy(false); } }
  }
  /** Spec 145. A refusal or a possible duplicate goes to the review; a lost answer is tried again with the same key. */
  async function sendAtOnce(now: Attempt, all: boolean) {
    rememberOpen(me, { journal: journalId, key: now.key });
    const toReview = () => setItems(list => [...now.proposals.map(toItem), ...list]);
    try {
      const result = await confirmEntries(journalId, now.key, now.items, csrf);
      forgetOpen(me);
      if (!live.current) return;
      setUnsure(null);
      if (result.kind === "saved") { setSaved({ entries: result.entries, undone: [] }); if (all) setText(""); await refresh(); }
      else { toReview(); setMessage("Something similar was already saved. Check before saving."); }
    } catch (err) {
      const refused = err instanceof CareError && err.status < 500;
      if (refused) forgetOpen(me);
      if (!live.current) return;
      if (refused) { setUnsure(null); toReview(); if (err.status !== 422) fail(err); else setMessage("This was not saved at once. Check it and save."); }
      else setUnsure(now);
    }
  }
  async function tryAgain() {
    if (!unsure || busy) return;
    setBusy(true); setError("");
    try { await sendAtOnce(unsure, items.length === 0); } finally { if (live.current) setBusy(false); }
  }
  /** After a reload the text is gone, but its key still tells whether it was saved. */
  const lookUp = useCallback(async () => {
    if (!lost) return;
    setChecking(true);
    try {
      const done = await findSaved(lost.journal, lost.key, csrf);
      if (typeof done === "number" && done > 0) {
        // It may still arrive. Nothing is said about it until it no longer can.
        if (live.current) again.current = setTimeout(() => setRound(n => n + 1), done * 1000);
        return;
      }
      forgetOpen(me);
      if (!live.current) return;
      setLost(null);
      if (typeof done !== "number" && !done.entries.length) setMessage("The last text was saved, and its entries were removed since.");
      else if (typeof done !== "number") setSaved({ entries: done.entries, undone: [] });
      else setMessage("The last text was not saved before the page closed. Say it again.");
    } catch (err) {
      if (!live.current) return;
      if (err instanceof CareError && err.status === 401) fail(err); // The key is kept: it is asked again after signing in.
      else if (err instanceof CareError && err.status < 500) { forgetOpen(me); setLost(null); fail(err); }
    } finally { if (live.current) setChecking(false); }
  }, [lost, csrf, me, fail]);
  // When the journal is opened, and again once the save can no longer arrive.
  useEffect(() => { void lookUp(); return () => clearTimeout(again.current); }, [round]);
  /** Spec 146: the existing correction or void, only for the entry as it was shown. */
  async function applyChange(option: ChangeOption) {
    if (busy || !change) return;
    setBusy(true); setError("");
    const { entry } = option;
    try {
      const result = change.action === "remove"
        ? await voidEntry(entry.journal_id, entry.id, entry.revision, change.duplicate ? "Duplicate" : "Removed by voice or text", csrf)
        : await correctEntry(entry.journal_id, entry.id, { expected_revision: entry.revision, ...(option.values ? { values: option.values } : {}), ...(option.occurrence ? { occurrence: option.occurrence } : {}) }, csrf);
      if (!live.current) return;
      setChange(null);
      if (result.kind === "conflict") { setSelected(result.current); setMessage("This entry changed in the meantime, so nothing was changed. The current version is shown."); }
      else { setText(""); setMessage(result.kind === "voided" ? "Removed. It stays in the history." : "Changed. Earlier values stay in the history."); }
      await refresh();
    } catch (err) { fail(err); await refresh(); } finally { if (live.current) setBusy(false); }
  }
  /** Spec 148 step B: a note is read as of the moment it was said, and always goes through the review. */
  function checkNote(chosen: Note) {
    if (text.trim() && text !== note?.text) { setMessage("Finish or clear what is in the box first."); return; }
    fromAddress.current = true;
    setItems([]); setNote(chosen); setText(chosen.text); setSpoken(true);
  }
  async function undo(entry: Entry) {
    if (busy) return;
    setBusy(true); setError("");
    try {
      const result = await voidEntry(entry.journal_id, entry.id, entry.revision, "Undone", csrf);
      if (!live.current) return;
      if (result.kind === "voided") setSaved(old => old && { ...old, undone: [...old.undone, entry.id] });
      else { setSelected(result.current); setMessage("This entry changed in the meantime. The current version is shown."); }
      await refresh();
    } catch (err) { fail(err); await refresh(); } finally { if (live.current) setBusy(false); }
  }
  // Spec 148: what was said to the phone is read as soon as the journal is known. It never replaces what is in the box.
  useEffect(() => onSpoken(() => {
    const said = spokenText(); clearSpoken();
    fromAddress.current = true;
    const all = fit(boxed.current.trim() ? `${boxed.current.trimEnd()}\n${said}` : said);
    // A text that was cut is never read by itself: the parent first sees that something is missing.
    setText(all.text); setTooLong(all.cut); setSpoken(!all.cut);
  }), []);
  useEffect(() => { clearSpoken(); }, []);
  useEffect(() => { boxed.current = text; }, [text]);
  useEffect(() => { if (!text.trim()) { fromAddress.current = false; setTooLong(false); setNote(null); } }, [text]);
  useEffect(() => { if (spoken && journalId && !busy && text.trim()) { setSpoken(false); void review("model"); } }); // Runs review with the current text.
  const addToReview = (proposal: Proposal) => setItems(list => [...list.filter(i => i.proposal.ref !== proposal.ref), toItem(proposal)]);
  function chooseType(item: Item, option: string) { update(item.proposal.ref, typeChoice(item, option)); }
  function setFollowup(item: Item, field: string, kind: "number" | "choice" | "text", raw: string) {
    const values = { ...item.values };
    if (!raw.trim()) delete values[field]; else values[field] = kind === "number" ? Number(raw) : raw; // text is trimmed by the server: trimming here would eat the space in "vitamin D"
    update(item.proposal.ref, field === "name" ? { values, unnamed: false } : { values });
  }
  async function save() {
    const sending = items.filter(ready);
    if (busy || !sending.length || !journalId) return;
    const body = JSON.stringify(payload(sending));
    // The same payload is a retry and keeps its key; any change is a new request with a new key.
    if (!attempt.current || attempt.current.body !== body) attempt.current = { key: submissionKey(), body };
    setBusy(true); setError(""); setMessage("");
    try {
      const result = await confirmEntries(journalId, attempt.current.key, payload(sending), csrf);
      if (!live.current) return;
      if (result.kind === "saved") {
        const saved = new Set(sending.map(i => i.proposal.ref));
        setItems(list => list.filter(i => !saved.has(i.proposal.ref)));
        if (items.every(i => saved.has(i.proposal.ref) || i.left)) {
          setText("");
          // The entries are saved whatever happens here. If this fails, the note stays in the list and can be removed there.
          if (note) await closeNote(journalId, note.id, "saved", csrf).catch(() => undefined);
          setNotesRead(n => n + 1);
        }
        attempt.current = null;
        setMessage(`Saved ${result.entries.length} ${result.entries.length === 1 ? "entry" : "entries"}.`);
        await refresh();
      } else {
        setItems(list => list.map(item => {
          const index = sending.findIndex(s => s.proposal.ref === item.proposal.ref);
          const problem = index < 0 ? undefined : result.items.find(p => p.index === index);
          if (!problem) return item;
          if (problem.code === "conflicts_require_review") return { ...item, conflicts: problem.conflicts, candidate: problem.candidate ?? item.candidate, notice: "Values differ. Choose which to keep." };
          return { ...item, candidate: problem.candidate, decision: null, resolutions: {}, conflicts: [], notice: problem.code === "stale_decision" ? "That entry changed. Decide again." : "A similar entry was already saved." };
        }));
        setMessage("Review the open question before saving.");
      }
    } catch (err) { fail(err); } finally { if (live.current) setBusy(false); }
  }
  async function download() {
    if (busy || !journalId) return;
    setBusy(true); setError(""); setMessage("");
    try {
      const file = await exportJournal(journalId, csrf);
      if (!live.current) return;
      const url = URL.createObjectURL(file.blob), link = document.createElement("a");
      link.href = url; link.download = file.filename; link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
      setMessage("Journal file downloaded. It holds every saved entry and its history, and no unsaved text. Keep it private.");
    } catch (err) { fail(err); } finally { if (live.current) setBusy(false); }
  }
  async function open(entry: Entry) {
    setSelected(entry); setHistory(null); setMessage("");
  }
  async function showHistory(entry: Entry) {
    try { const revisions = await entryHistory(entry.journal_id, entry.id, csrf); if (live.current) setHistory(revisions); } catch (err) { fail(err); }
  }
  async function correct(entry: Entry, form: { note: string; date: string; time: string; values: Record<string, string> }) {
    if (busy) return;
    setBusy(true); setError("");
    const { values, clear } = diffValues(entry.type, entry.values, form.values);
    const body: { expected_revision: number; values?: Values; note?: string; occurrence?: OccurrenceInput; clear_values?: string[]; clear_note?: true } = { expected_revision: entry.revision };
    if (Object.keys(values).length) body.values = values;
    if (clear.length) body.clear_values = clear;
    const note = form.note.trim();
    if (note && note !== (entry.note ?? "")) body.note = note;
    else if (!note && entry.note) body.clear_note = true;
    const was = occurrenceFields(entry.occurrence, timezone);
    if (form.date !== was.date || form.time !== was.time) {
      // Emptying everything is no new time: an exact entry cannot lose its time and an unknown one stays as it was.
      const next = editedOccurrence(entry.occurrence.precision, form.date, form.time, timezone, today);
      if (next.at || next.precision === "date_only") body.occurrence = next;
    }
    try {
      if (Object.keys(body).length === 1) { setMessage("Nothing to change."); return; }
      const result = await correctEntry(entry.journal_id, entry.id, body, csrf);
      if (!live.current) return;
      if (result.kind === "saved") { setSelected(result.entry); setHistory(null); setMessage("Correction saved. Earlier values stay in the history."); await refresh(); }
      else { setSelected(result.current); setMessage("This entry changed. The current version is shown; apply your correction again."); }
    } catch (err) { fail(err); } finally { if (live.current) setBusy(false); }
  }
  async function voidIt(entry: Entry, reason: string) {
    if (busy || !reason.trim()) return;
    setBusy(true); setError("");
    try {
      const result = await voidEntry(entry.journal_id, entry.id, entry.revision, reason.trim(), csrf);
      if (!live.current) return;
      if (result.kind === "voided") { setSelected(null); setHistory(null); setMessage("Entry voided. It left the timeline and stays in the history."); await refresh(); }
      else { setSelected(result.current); setMessage("This entry changed. The current version is shown; void it again if it is still wrong."); }
    } catch (err) { fail(err); await refresh(); } finally { if (live.current) setBusy(false); }
  }

  if (journals === null) return <section className="memory-panel care-panel" aria-label="Childcare journal"><h2>Childcare journal</h2><p>Loading…</p></section>;
  if (!journals.length) return <section className="memory-panel care-panel" aria-label="Childcare journal"><h2>Childcare journal</h2><p>The journal is not available to this account.</p>{error && <p role="alert" className="error">{error}</p>}</section>;
  const entriesToday = timeline?.entries ?? [];
  const others = Object.values(timeline?.latest_by_type ?? {}).filter(e => e.id !== timeline?.latest?.id);
  const cut = timeline ? (Object.keys(lists) as (keyof typeof lists)[]).filter(k => timeline.truncated[k]) : [];
  const sendable = items.filter(ready).length;
  return <section className="memory-panel care-panel" aria-label="Childcare journal"><h2>Childcare journal</h2>
    {journals.length > 1 && <label>Journal<select aria-label="Journal" value={journalId} disabled={busy} onChange={e => { setJournalId(e.target.value); setTimeline(null); setItems([]); setSelected(null); setDay(null); }}>{journals.map(j => <option key={j.id} value={j.id}>{j.id.slice(0, 8)}</option>)}</select></label>}
    <section aria-label="Latest entry" className="care-latest"><h3>Latest entry</h3>{timeline?.latest ? <ul className="memory-list"><EntryLine entry={timeline.latest} timezone={timezone} onOpen={open} /></ul> : <p>No entry yet.</p>}
      {others.length > 0 && <><h4>Last of each kind</h4><ul className="memory-list">{others.map(e => <EntryLine key={e.id} entry={e} timezone={timezone} onOpen={open} />)}</ul></>}</section>
    {journalId && <CareNotes key={`n-${journalId}`} journalId={journalId} csrf={csrf} timezone={timezone} version={notesRead} busy={busy} onRead={checkNote} onError={fail} />}
    {journalId && <CareReminders key={`r-${journalId}`} journalId={journalId} readAt={timeline?.now ?? ""} csrf={csrf} timezone={timezone} onOpen={open} onError={fail} onReview={addToReview} onChanged={() => void refresh()} />}
    <form className="care-capture" aria-label="Add to the journal" onSubmit={(e: FormEvent) => { e.preventDefault(); if (!busy) void review("model"); }}>
      <label>What happened, or what do you want to know?<textarea aria-label="What happened?" value={text} readOnly={waiting} onChange={e => setText(e.target.value)} rows={3} maxLength={1000} placeholder="For example: bottle 120 ml at 14:30, wet diaper. Or: when was the last nap?" /></label>
      <div className="care-capture-row"><label>Language<select aria-label="Language" value={language} onChange={e => setLanguage(e.target.value as Language)}><option value="en">English</option><option value="fr">Français</option><option value="es">Español</option></select></label>
        <button type="submit" disabled={busy || !text.trim()}>{waiting ? "Reading…" : isQuestion(text) ? "Ask" : "Review entries"}</button>{waiting && <button type="button" onClick={() => void review("rules", entryOnly.current)}>Don't wait</button>}</div>
      {waiting && <p role="status" className="hint">Reading what you wrote. Nothing is saved yet.</p>}
    </form>
    <label className="hint"><input type="checkbox" checked={quick} onChange={e => { setQuick(e.target.checked); setAtOnce(me, e.target.checked); }} />Save milk, meals, diapers, sleep and baths at once when they are clear. You can undo. This is your own choice on this phone.</label>
    {tooLong && <p role="alert">What was said is too long: only the first {MOST_SPOKEN.toLocaleString("en")} characters are in the box. Check the end, then press Review entries, and say the rest afterwards.</p>}
    {lost && <div role="alert"><p>The page closed before Butler answered. It is not known yet whether the last text was saved. Butler finds out within a minute.</p><button type="button" disabled={checking} onClick={() => void lookUp()}>{checking ? "Checking…" : "Check again"}</button></div>}
    {unsure && <div role="alert"><p>The connection was lost. Butler does not know yet whether {unsure.items.length === 1 ? "this entry was" : "these entries were"} saved.</p><button type="button" disabled={busy} onClick={() => void tryAgain()}>Check and finish</button></div>}
    {saved && <section aria-label="Saved at once" className="care-answer"><h3>Saved</h3><ul className="memory-list">{saved.entries.map(e => <li key={e.id}>{saved.undone.includes(e.id) ? <p>Undone: {title(e.type)}</p> : <><p role="status"><strong>{title(e.type)}</strong> · {occurrenceLabel(e.occurrence, timezone)}{describeValues(e.values) && ` · ${describeValues(e.values)}`}</p>
      <button type="button" disabled={busy} onClick={() => void undo(e)}>Undo</button> <button type="button" onClick={() => void open(e)}>Change</button></>}</li>)}</ul><button type="button" onClick={() => setSaved(null)}>Close</button></section>}
    {change && <CareChange change={change} timezone={timezone} busy={busy} onApply={option => void applyChange(option)} onOpen={entry => { setChange(null); void open(entry); }} onEntry={() => void review("model", true)} onCancel={() => setChange(null)} />}
    {answer && <section aria-label="Answer" className="care-answer"><h3>{answer.question}</h3><p role="status">{answer.text}</p>
      {answer.entries.length > 0 && <ul className="memory-list">{answer.entries.map(e => <EntryLine key={e.id} entry={e} timezone={timezone} onOpen={open} />)}</ul>}
      {answer.used > answer.entries.length && answer.entries.length > 0 && <p className="hint">The last {answer.entries.length} of {answer.used} entries are shown.</p>}
      <button type="button" onClick={() => { setAnswer(null); setText(""); }}>Close</button> <button type="button" disabled={busy || text.trim() !== answer.question} onClick={() => void review("model", true)}>It is an entry, not a question</button></section>}
    <CareImport key={`i-${journalId}`} journalId={journalId} csrf={csrf} timezone={timezone} onFailure={fail} onDone={async done => { setMessage(done); await refresh(); }} />
    {items.length > 0 && <section aria-label="Review before saving" className="care-review"><h3>Review before saving</h3>{readerNote(reader) && <p className="hint">{readerNote(reader)}</p>}
      <ul className="memory-list">{items.map(item => <li key={item.proposal.ref} className={item.left ? "care-left" : undefined}>
        {item.left ? <p>Left out. <button type="button" onClick={() => update(item.proposal.ref, { left: false })}>Put back</button></p> : <>
          <p><strong>{item.type ? title(item.type) : "Needs your choice"}</strong> · {occurrenceLabel(item.occurrence, timezone)}{describeValues(item.values) && ` · ${describeValues(item.values)}`}{item.proposal.note && ` · ${item.proposal.note}`}</p>
          <p className="hint">“{item.proposal.source_text}”</p>
          {item.proposal.question?.kind === "choose_type" && !item.resolved && <div role="group" aria-label={item.proposal.question.prompt}><p>{item.proposal.question.prompt}</p>{item.proposal.question.options.map(option => <button type="button" key={option} onClick={() => chooseType(item, option)}>{title(option)}</button>)}</div>}
          {item.proposal.question?.kind === "choose_occurrence" && !item.resolved && <div role="group" aria-label={item.proposal.question.prompt}><p>{item.proposal.question.prompt}</p>{item.proposal.question.options.map(option => <button type="button" key={option.label} onClick={() => update(item.proposal.ref, { occurrence: option.occurrence, resolved: true })}>{option.label}</button>)}</div>}
          {item.whenOpen && item.proposal.when_question?.kind === "choose_occurrence" && <div role="group" aria-label={item.proposal.when_question.prompt}><p>{item.proposal.when_question.prompt}</p>{item.proposal.when_question.options.map(option => <button type="button" key={option.label} onClick={() => update(item.proposal.ref, answerWhen(item, option.occurrence))}>{option.label}</button>)}</div>}
          {item.resolved && item.proposal.followups.filter(f => item.type === item.proposal.type && !(item.type === "medicine" && f.field === "name")).map(f => <label key={f.field}>{f.label}{f.kind === "choice" ? <select aria-label={f.label} value={String(item.values[f.field] ?? "")} onChange={e => setFollowup(item, f.field, f.kind, e.target.value)}><option value="">Skip</option>{f.options?.map(o => <option key={o} value={o}>{o}</option>)}</select> : <input aria-label={f.label} type={f.kind === "number" ? "number" : "text"} inputMode={f.kind === "number" ? "decimal" : undefined} value={String(item.values[f.field] ?? "")} onChange={e => setFollowup(item, f.field, f.kind, e.target.value)} />}</label>)}
          {item.resolved && item.type === "medicine" && !item.proposal.values.name && <div role="group" aria-label="Medicine name"><label>Which medicine was it?<input aria-label="Which medicine was it?" type="text" maxLength={64} value={String(item.values.name ?? "")} onChange={e => setFollowup(item, "name", "text", e.target.value)} /></label>
            {needsName(item) && <button type="button" onClick={() => update(item.proposal.ref, { unnamed: true })}>Save without the name</button>}{item.unnamed && <p className="hint">This entry will not say which medicine was given.</p>}</div>}
          {item.resolved && item.type && <WhenFields occurrence={item.occurrence} timezone={timezone} today={today} onChange={next => update(item.proposal.ref, editWhen(next))} />}
          {item.candidate && (() => { const ask = duplicateQuestion(item, session.user.id, timezone); return <div role="group" aria-label="Possible duplicate"><p>{ask.text}</p>
            <button type="button" aria-pressed={item.decision === "same"} onClick={() => update(item.proposal.ref, { decision: "same" })}>{ask.same}</button>
            <button type="button" aria-pressed={item.decision === "different"} onClick={() => update(item.proposal.ref, { decision: "different", conflicts: [], resolutions: {} })}>{ask.different}</button></div>; })()}
          {item.decision === "same" && item.conflicts.map(c => <fieldset key={c.field}><legend>{c.field === "occurrence" ? "Time" : c.field.replace("_", " ")} differs</legend>
            <label><input type="radio" name={`${item.proposal.ref}-${c.field}`} checked={item.resolutions[c.field] === "keep_existing"} onChange={() => update(item.proposal.ref, { resolutions: { ...item.resolutions, [c.field]: "keep_existing" } })} />Keep the saved value ({JSON.stringify(c.existing)})</label>
            <label><input type="radio" name={`${item.proposal.ref}-${c.field}`} checked={item.resolutions[c.field] === "use_incoming"} onChange={() => update(item.proposal.ref, { resolutions: { ...item.resolutions, [c.field]: "use_incoming" } })} />Use mine ({JSON.stringify(c.incoming)})</label></fieldset>)}
          <button type="button" onClick={() => update(item.proposal.ref, { left: true })}>Leave out</button></>}
      </li>)}</ul>
      <button type="button" disabled={busy || sendable === 0} onClick={() => void save()}>Save confirmed entries{sendable ? ` (${sendable})` : ""}</button>
      {items.some(i => !i.left && !ready(i)) && <p className="hint">Items that need your answer stay here; the clear ones can be saved now.</p>}
    </section>}
    {journalId && <CareHandover key={`h-${journalId}`} journalId={journalId} csrf={csrf} timezone={timezone} onError={fail} />}
    {journalId && <CareNights key={`n-${journalId}`} journalId={journalId} readAt={timeline?.now ?? ""} csrf={csrf} timezone={timezone} onOpen={open} onError={fail} />}
    <CareVaccines key={`v-${journalId}`} journalId={journalId} readAt={timeline?.now ?? ""} csrf={csrf} timezone={timezone} onOpen={open} onError={fail} onReview={addToReview} />
    <CareFoods key={journalId} journalId={journalId} readAt={timeline?.now ?? ""} csrf={csrf} onError={fail} />
    <div className="care-export"><button type="button" disabled={busy} onClick={() => void download()}>Export journal</button></div>
    {message && <p role="status">{message}</p>}{error && <p role="alert" className="error">{error}</p>}
    <section aria-label="Today's timeline" className="care-timeline"><h3>{timeline && timeline.day !== timeline.today ? `Timeline for ${timeline.day}` : "Today"}{timeline?.day_emoji && ` ${timeline.day_emoji.emoji}`}</h3>
      {timeline && timeline.day <= timeline.today && <CareDayEmoji key={timeline.day} timeline={timeline} csrf={csrf} onSaved={() => void refresh()} onError={fail} />}
      {cut.length > 0 && <p role="note" className="error">Some entries are not shown: {cut.map(k => lists[k]).join(", ")} can hold at most 200 entries each, shown from the earliest of the day.</p>}
      <div className="care-days"><button type="button" disabled={!timeline} onClick={() => timeline && setDay(shiftDay(timeline.day, -1))}>Previous day</button><button type="button" disabled={!timeline || timeline.day === timeline.today} onClick={() => setDay(null)}>Today</button><button type="button" disabled={!timeline || timeline.day >= timeline.today} onClick={() => timeline && setDay(shiftDay(timeline.day, 1))}>Next day</button></div>
      {timeline && <CareDaySummary timeline={timeline} />}
      {timeline && <><ul className="memory-list">{entriesToday.map(e => <EntryLine key={e.id} entry={e} timezone={timezone} onOpen={open} />)}</ul>
        {timeline.date_only.length > 0 && <><h4>Date only</h4><ul className="memory-list">{timeline.date_only.map(e => <EntryLine key={e.id} entry={e} timezone={timezone} onOpen={open} />)}</ul></>}
        {timeline.uncertain.length > 0 && <><h4>Time unknown</h4><ul className="memory-list">{timeline.uncertain.map(e => <EntryLine key={e.id} entry={e} timezone={timezone} onOpen={open} />)}</ul></>}
        {!entriesToday.length && !timeline.date_only.length && !timeline.uncertain.length && <p>Nothing recorded for this day.</p>}
        {timeline.voided.length > 0 && <><h4>Voided entries</h4><ul className="memory-list">{timeline.voided.map(e => <EntryLine key={e.id} entry={e} timezone={timezone} onOpen={open} />)}</ul></>}</>}
    </section>
    {selected && <Correction key={`${selected.id}-${selected.revision}`} entry={selected} timezone={timezone} today={today} busy={busy} history={history} onCorrect={correct} onVoid={voidIt} onHistory={() => void showHistory(selected)} onClose={() => { setSelected(null); setHistory(null); }} />}
  </section>;
}

function Correction({ entry, timezone, today, busy, history, onCorrect, onVoid, onHistory, onClose }: { entry: Entry; timezone: string; today: string; busy: boolean; history: Revision[] | null; onCorrect: (entry: Entry, form: { note: string; date: string; time: string; values: Record<string, string> }) => void; onVoid: (entry: Entry, reason: string) => void; onHistory: () => void; onClose: () => void }) {
  const [note, setNote] = useState(entry.note ?? "");
  const [when, setWhen] = useState(() => occurrenceFields(entry.occurrence, timezone));
  const [values, setValues] = useState<Record<string, string>>(() => Object.fromEntries(correctable[entry.type].map(f => [f.name, listText(entry.values[f.name])])));
  const [reason, setReason] = useState("");
  const shown = (
    <>
      <button type="button" onClick={onHistory}>Entry history</button><button type="button" onClick={onClose}>Close</button>
      {history && <section aria-label="Entry history"><ul>{history.map(r => <li key={r.revision}>Revision {r.revision} · {r.source.replace("typed_", "")}{r.saved_at_once && " · saved at once"} · {r.actor?.display_name ?? "A parent"} · {r.voided ? `Voided: ${r.void_reason ?? "no reason given"}` : describeValues(r.values, true) || "no details"}{r.imported_paragraph !== null && ` · imported from note, line ${r.imported_paragraph}`}</li>)}</ul></section>}
    </>
  );
  if (entry.voided) return <article aria-label="Selected entry" className="memory-detail"><h3>{title(entry.type)} · voided</h3>
    <p>{describeValues(entry.values) || "No details recorded."} · Voided: {entry.void_reason ?? "no reason given"} · entered by {person(entry)}</p>{shown}</article>;
  return <article aria-label="Selected entry" className="memory-detail"><h3>{title(entry.type)} · revision {entry.revision}</h3>
    <p>{describeValues(entry.values) || "No details recorded."} · entered by {person(entry)}</p>
    <form aria-label="Correct entry" onSubmit={(e: FormEvent) => { e.preventDefault(); onCorrect(entry, { note, ...when, values }); }}><fieldset disabled={busy}>
      {correctable[entry.type].map(f => <label key={f.name}>{f.label}{f.kind === "choice" ? <select aria-label={f.label} value={values[f.name]} onChange={e => setValues({ ...values, [f.name]: e.target.value })}><option value="">Not recorded</option>{f.options?.map(o => <option key={o} value={o}>{o}</option>)}</select> : <input aria-label={f.label} type={f.kind === "number" ? "number" : "text"} inputMode={f.kind === "number" ? "decimal" : undefined} step={f.kind === "number" ? "any" : undefined} value={values[f.name]} onChange={e => setValues({ ...values, [f.name]: e.target.value })} />}</label>)}
      <label>Date<input aria-label="Date" type="date" value={when.date} onChange={e => setWhen({ ...when, date: e.target.value })} /></label>
      <label>Time ({timezone})<input aria-label="Time" type="time" value={when.time} onChange={e => setWhen({ ...when, time: e.target.value })} /></label>
      {entry.occurrence.precision !== "exact" && <p className="hint">{entry.occurrence.precision === "unknown" ? "The time of this entry is unknown. " : "Only the date of this entry is known. "}A date alone keeps it date only; add a time to make it exact.</p>}
      <label>Note<input aria-label="Note" value={note} maxLength={500} onChange={e => setNote(e.target.value)} /></label>
      <p className="hint">Empty a field to clear it.</p>
      <button type="submit">Save correction</button></fieldset></form>
    <form aria-label="Void entry" onSubmit={(e: FormEvent) => { e.preventDefault(); onVoid(entry, reason); }}><fieldset disabled={busy}>
      <label>Reason for voiding<input aria-label="Reason for voiding" value={reason} maxLength={200} onChange={e => setReason(e.target.value)} /></label>
      <button type="submit" disabled={!reason.trim()}>Void entry</button></fieldset></form>
    {shown}
  </article>;
}

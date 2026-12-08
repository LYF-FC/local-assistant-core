// Spec 081 opt-in synthetic prototype: one invoice review card. It adds no authority. Every step uses the existing
// invoice and filing endpoints, in the existing order: save review, save plan, approve plan (none of which touches a
// file), then a separate "File this PDF" request through the existing filing panel and its enforcement.
import { useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { documentScopes, DocumentError, original, type Document } from "./documents-api";
import * as api from "./invoices-api";
import { completeDecisions, destinationProblem, DraftRejected, draftRefusal, localDraftSetup, parseDraft, proposeDestination, sampleDraftSetup, type Destination, type DraftRequest, type DraftSetup, type Suggestion, type Suggestions } from "./invoice-draft";
import FilingExecutionPanel from "./FilingExecutionPanel";
import OriginalPages from "./OriginalPages";

const labels: Record<api.FieldName, string> = { issuer: "Issuer", invoice_number: "Invoice number", issued_on: "Issue date", due_on: "Due date", total: "Total", currency: "Currency" };
type Form = Record<api.FieldName, api.Decision | null>; // null: not decided, which is neither confirmed nor Unknown
const undecided = () => Object.fromEntries(api.fields.map(f => [f, null])) as Form;
const unknown: api.Decision = { state: "unknown", value: null, line: null, note: "" };
const confirmed = (s: Suggestion): api.Decision => ({ state: "confirmed", value: s.value, line: s.line, note: "" });
const saved = (data: api.Data): Form => Object.fromEntries(api.fields.map(f => { const d = data.decisions![f]; return [f, { state: d.state, value: d.value, line: d.evidence?.line ?? null, note: d.note }]; })) as Form;
const stepName = ["saving the field review", "saving the plan", "approving the plan"];
const confirmedSteps = ["No step of this save was confirmed.", "Confirmed: the field review was saved.", "Confirmed: the field review and a proposed plan were saved."];
const shown = (d: api.Decision | null) => !d ? "Not decided" : d.state === "unknown" ? "Unknown" : d.value || "(empty)";
function sameAsSaved(r: api.Receipt, form: Form, target: Destination): boolean {
  const data = r.review?.data, plan = data?.filing_plan;
  return r.status === "reviewed" && !!data?.decisions && plan?.state === "approved" && plan.folder === target.folder && plan.filename === target.filename
    && api.fields.every(f => { const mine = form[f], theirs = saved(data)[f]!; return mine?.state === theirs.state && mine.value === theirs.value && mine.line === theirs.line && mine.note === theirs.note; });
}
/** The one labelled candidate of a field, if the deterministic extraction found exactly one usable value. */
function single(data: api.Data, f: api.FieldName): Suggestion | null {
  const usable = data.candidates[f].filter(c => c.value !== null);
  return usable.length === 1 && data.candidates[f].length === 1 ? { value: usable[0].value!, line: usable[0].evidence.line, quote: usable[0].evidence.quote } : null;
}
type DraftState = "off" | "waiting" | "applied" | "stale" | "invalid" | "failed" | "timeout" | "stopped" | "unavailable" | "abstained" | "disabled" | "nothing" | "model";
const draftText = (kind: "sample" | "local model"): Record<DraftState, string> => ({
  off: `No ${kind} draft was requested: every field already has a saved decision, or this view is read-only.`,
  waiting: `A ${kind} background draft is on its way. Do not wait for it: every field can be decided now.`,
  applied: `The ${kind} draft arrived. Its suggestions appear only on fields you had not decided; nothing was confirmed for you.`,
  stale: `A ${kind} draft arrived for an earlier source or review and was discarded.`,
  invalid: `The ${kind} draft was not valid against the source and was discarded. Continue manually.`,
  failed: `No ${kind} draft could be produced. Continue manually.`,
  timeout: `No ${kind} draft arrived in time. Continue manually.`,
  stopped: "Continuing manually. A later draft will be ignored.",
  unavailable: `The ${kind} draft could not be checked against your current access and was discarded. Continue manually.`,
  abstained: "The local model abstained. Continue manually.",
  disabled: "Local drafting is not enabled for this installation. Continue manually.",
  nothing: "Nothing was sent to a model: no field had one clear candidate in a complete scan. Continue manually.",
  model: "The local model was busy, unavailable or too slow. Continue manually.",
});
const WITHDRAWN = "Access to this invoice is no longer available. Its content was removed from this view and nothing from a draft was applied. If Butler was opened again in another tab, this tab's sign-in may be out of date: reload the page.";
const denied = (e: unknown) => (e instanceof api.InvoiceError || e instanceof DocumentError) && [401, 403, 404, 410].includes(e.status);

export default function InvoiceOneScreen({ document: doc, session, onUnauthorized, onWithdrawn, draft: supplied, localDraft = false }: { document: Document; session: Session; onUnauthorized: () => void; onWithdrawn: (message: string) => void; draft?: DraftSetup; localDraft?: boolean }) {
  const draft = supplied ?? (localDraft ? localDraftSetup(doc.scope, session.csrfToken) : sampleDraftSetup);
  const draftName = draft.local ? "Local draft" : "Sample draft";
  const [receipt, setReceipt] = useState<api.Receipt | null>(null), [form, setForm] = useState<Form>(undecided), [drafted, setDrafted] = useState<Suggestions>({});
  const [draftState, setDraftState] = useState<DraftState>("off"), [custom, setCustom] = useState<Destination | null>(null), [dirty, setDirty] = useState(false);
  const [attest, setAttest] = useState(false), [planOnly, setPlanOnly] = useState(false), [busy, setBusy] = useState(true), [error, setError] = useState(""), [done, setDone] = useState(""), [sourceGone, setSourceGone] = useState(false);
  const [behind, setBehind] = useState<{ current: api.Receipt | null } | null>(null); // saved review not reconciled
  const [ack, setAck] = useState(false), [pages, setPages] = useState<Uint8Array | null>(null), [line, setLine] = useState<{ number: number; field: api.FieldName } | null>(null);
  const alive = useRef(new AbortController()), draftControl = useRef<AbortController | null>(null), latest = useRef<api.Receipt | null>(null), formRef = useRef(form);
  const root = useRef<HTMLElement>(null), viewButton = useRef<HTMLButtonElement>(null), focusSaved = useRef(false);
  formRef.current = form;
  function hold(next: api.Receipt | null) { latest.current = next; setReceipt(next); }
  function withdraw(e: unknown) {
    draftControl.current?.abort(); alive.current.abort(); hold(null); setForm(undecided()); setDrafted({}); setCustom(null); setPages(null); setLine(null);
    onWithdrawn(WITHDRAWN);
    if ((e as { status?: number }).status === 401) onUnauthorized();
  }
  function show(r: api.Receipt) {
    hold(r);
    const data = r.review?.data;
    if (r.status === "reviewed" && data?.decisions) { setForm(saved(data)); setCustom(data.filing_plan ? { folder: data.filing_plan.folder, filename: data.filing_plan.filename } : null); }
  }
  async function startDraft(r: api.Receipt) {
    const data = r.review?.data;
    if (!r.can_edit || r.status !== "draft" || !data || r.review_revision === null || !doc.sha256) return;
    const control = new AbortController(); draftControl.current = control; setDraftState("waiting");
    const request: DraftRequest = { document_id: doc.id, source_revision: doc.revision, source_sha256: data.source.sha256, review_revision: r.review_revision, candidates: data.candidates };
    let timer = setTimeout(() => { control.abort(); setDraftState("timeout"); }, draft.timeoutMs);
    try {
      let raw: unknown;
      try { raw = await draft.provider(request, control.signal); }
      catch (e) {
        if (control.signal.aborted) return;
        const status = e instanceof api.InvoiceError ? e.status : 0;
        if ([401, 403, 404].includes(status)) { withdraw(e); return; }
        if (status !== 409 && status !== 410) { setDraftState("failed"); return; }
        // Refused as stale or forgotten: the read tells whether the review, the source or access itself is gone.
        clearTimeout(timer);
        timer = setTimeout(() => { control.abort(); setDraftState("unavailable"); }, draft.timeoutMs);
        await api.action(doc, "read", null, session.csrfToken, control.signal);
        if (!control.signal.aborted) setDraftState("stale");
        return;
      }
      if (control.signal.aborted) return;
      clearTimeout(timer);
      parseDraft(raw, request, { document: doc, reviewRevision: latest.current?.review_revision ?? null });
      const refusal = draftRefusal(raw);
      if (refusal) { setDraftState(refusal); return; }
      // Current access and revisions are asked again before anything from the draft is shown, within its own deadline.
      timer = setTimeout(() => { control.abort(); setDraftState("unavailable"); }, draft.timeoutMs);
      const now = await api.action(doc, "read", null, session.csrfToken, control.signal);
      if (control.signal.aborted) return;
      const suggestions = parseDraft(raw, request, { document: doc, reviewRevision: now.review_revision });
      if (latest.current?.review_revision !== request.review_revision) throw new DraftRejected("stale");
      const untouched: Suggestions = {};
      for (const f of api.fields) if (formRef.current[f] === null && suggestions[f]) untouched[f] = suggestions[f];
      setDrafted(untouched); setDraftState("applied");
    } catch (e) {
      if (control.signal.aborted) return;
      if (denied(e)) { withdraw(e); return; }
      if (e instanceof api.InvoiceError && e.status === 409) { setSourceGone(true); setDraftState("stale"); return; }
      setDraftState(e instanceof DraftRejected ? e.kind : "unavailable");
    } finally { clearTimeout(timer); }
  }
  async function load(signal: AbortSignal) {
    setBusy(true); setError("");
    try {
      let r = await api.action(doc, "read", null, session.csrfToken, signal);
      if (r.can_edit && doc.reviewed && (r.status === "missing" || r.status === "stale")) {
        try { r = await api.action(doc, "prepare", r, session.csrfToken, signal); }
        catch (e) { if (!(e instanceof api.InvoiceError && e.status === 409)) throw e; r = await api.action(doc, "read", null, session.csrfToken, signal); }
      }
      if (signal.aborted) return;
      show(r); void startDraft(r);
    } catch (e) {
      if (signal.aborted) return;
      if (denied(e)) { withdraw(e); return; }
      setError(e instanceof api.InvoiceError ? e.message : "The invoice review could not be loaded. Use the standard review or reload the document.");
    } finally { if (!signal.aborted) setBusy(false); }
  }
  useEffect(() => {
    const control = new AbortController(); alive.current = control;
    void load(control.signal);
    return () => { control.abort(); draftControl.current?.abort(); };
    // The parent remounts this card for another document or source revision.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);
  const data = receipt?.review?.data ?? null, plan = data?.filing_plan ?? null;
  const destination = custom ?? proposeDestination(form, doc);
  const complete = completeDecisions(form), badName = destinationProblem(destination, doc);
  const approved = !behind && receipt?.status === "reviewed" && plan?.state === "approved" && !dirty && plan.folder === destination.folder && plan.filename === destination.filename;
  const editable = doc.can_edit && !sourceGone;
  useEffect(() => {
    if (!focusSaved.current || busy || !approved) return;
    focusSaved.current = false;
    root.current?.querySelector<HTMLElement>('[data-next="saved"]')?.focus();
  }, [approved, busy]);
  // Save is disabled or removed by a failure or a divergence, and the choices disappear once made: focus follows.
  const wasBehind = useRef(false);
  useEffect(() => {
    if (busy) return;
    const target = behind && !wasBehind.current ? "behind" : !behind && wasBehind.current ? "saved" : error && document.activeElement === document.body ? "failure" : "";
    wasBehind.current = !!behind;
    if (target) root.current?.querySelector<HTMLElement>(`[data-next="${target}"]`)?.focus();
  }, [behind, busy, error]);
  /** Any edit withdraws the consents given for what was shown before it, and any saved confirmation message. */
  function edited() { setDirty(true); setAttest(false); setPlanOnly(false); setDone(""); }
  function decide(f: api.FieldName, d: api.Decision | null) { edited(); setForm(v => ({ ...v, [f]: d })); setDrafted(v => { const next = { ...v }; delete next[f]; return next; }); }
  function offered(f: api.FieldName): Suggestion | null {
    const own = data ? single(data, f) : null, other = drafted[f] ?? null;
    if (own && other) return own.value === other.value ? own : null; // a disagreement is chosen field by field
    return own ?? (data && data.candidates[f].length === 0 ? other : null);
  }
  const acceptable = api.fields.filter(f => form[f] === null && offered(f));
  function acceptShown() { const chosen = acceptable.map(f => [f, confirmed(offered(f)!)] as const); edited(); setForm(v => ({ ...v, ...Object.fromEntries(chosen) })); setDrafted(v => { const next = { ...v }; for (const [f] of chosen) delete next[f]; return next; }); }
  function rest() { edited(); setForm(v => Object.fromEntries(api.fields.map(f => [f, v[f] ?? unknown])) as Form); setDrafted({}); }
  function stopDraft() { draftControl.current?.abort(); setDraftState("stopped"); }
  async function save() {
    const decisions = completeDecisions(form), start = latest.current;
    if (!decisions || !start || behind || badName || !attest || !planOnly) return;
    const signal = alive.current.signal, target = destination;
    setBusy(true); setError(""); setDone(""); setCustom(target);
    let step = 0;
    try {
      const reviewed = await api.action(doc, "review", start, session.csrfToken, signal, decisions);
      if (signal.aborted) return; step = 1; hold(reviewed);
      const proposed = await api.planAction(doc, "plan", reviewed, session.csrfToken, signal, target);
      if (signal.aborted) return; step = 2; hold(proposed);
      const seen = proposed.review?.data?.filing_plan;
      if (!seen || seen.folder !== target.folder || seen.filename !== target.filename) throw new Error("plan differs");
      const final = await api.planAction(doc, "approve_plan", proposed, session.csrfToken, signal, { acknowledge_plan_only: true, acknowledge_duplicate_limits: true });
      if (signal.aborted) return; hold(final); setDirty(false); setAttest(false); setPlanOnly(false); focusSaved.current = true;
      setDone("Review and plan saved. No file was written and nothing was requested. Filing is the separate step below.");
    } catch (e) {
      if (signal.aborted) return;
      // 410 on a change means the structured review was forgotten; the document itself is checked by the read below.
      const forgotten = e instanceof api.InvoiceError && e.status === 410;
      if (denied(e) && !forgotten) { withdraw(e); return; }
      const refused = forgotten || (e instanceof api.InvoiceError && [409, 422, 429].includes(e.status));
      setError(`${confirmedSteps[step]} ${refused ? `Butler refused ${stepName[step]}; that step was not saved.` : `Butler could not confirm ${stepName[step]}: it may or may not have been saved.`} Nothing was filed. Your edits are kept. ${e instanceof api.InvoiceError ? e.message : ""}`);
      setDirty(true); setAttest(false); setPlanOnly(false);
      await check(signal);
    } finally { if (!signal.aborted) setBusy(false); }
  }
  /**
   * Reads the saved review after a failed save. Its revision is never adopted here: if it moved, or cannot be read,
   * saving and filing stay blocked until the owner chooses what to do with what is saved.
   */
  async function check(signal: AbortSignal) {
    try {
      const now = await api.action(doc, "read", null, session.csrfToken, signal);
      if (signal.aborted) return;
      setBehind(now.review_revision === latest.current?.review_revision && now.status === latest.current?.status ? null : { current: now });
    } catch (e) {
      if (signal.aborted) return;
      if (denied(e)) { withdraw(e); return; }
      if (e instanceof api.InvoiceError && e.status === 409) setSourceGone(true);
      setBehind({ current: null });
    }
  }
  async function checkAgain() { const signal = alive.current.signal; setBusy(true); await check(signal); if (!signal.aborted) setBusy(false); }
  function keepMine() {
    if (!behind?.current?.review) return;
    draftControl.current?.abort(); hold(behind.current); setBehind(null); edited(); setError("");
    setDone("Your edits are now based on the saved review shown before. Saving will replace it. Check them and consent again.");
  }
  function loadSaved() {
    const next = behind?.current;
    if (!next) return;
    draftControl.current?.abort(); setBehind(null); setError(""); setDraftState("off");
    setForm(undecided()); setDrafted({}); setCustom(null); setDirty(false); setAttest(false); setPlanOnly(false); setDone("");
    if (next.review) show(next); else void load(alive.current.signal);
  }
  function view() {
    if (!ack || busy) return;
    const signal = alive.current.signal; setAck(false); setPages(null); setError("");
    original(doc, doc.revision, session.csrfToken, signal).then(v => { if (!signal.aborted) setPages(v.bytes); }).catch(e => { if (signal.aborted) return; if (denied(e)) withdraw(e); else setError("The original could not be loaded. It is unchanged."); });
  }
  function evidence(number: number, field: api.FieldName) { setLine({ number, field }); }
  useEffect(() => { if (line) root.current?.querySelector<HTMLElement>(`[data-line="${line.number}"]`)?.focus(); }, [line]);
  function back(field: api.FieldName) { setLine(null); root.current?.querySelector<HTMLElement>(`[data-field="${field}"]`)?.focus(); }
  const lines = doc.content_text?.split("\n") ?? [], isPdf = doc.filename?.toLowerCase().endsWith(".pdf") ?? false;
  const missing = api.fields.filter(f => !form[f]).map(f => labels[f]);
  return <section className="invoice-panel one-screen" aria-label="One-screen invoice review" ref={root}>
    <h4 tabIndex={-1} data-next="invoice">Review invoice <span className="extraction-badge">Synthetic prototype</span></h4>
    <p>{doc.title} · {doc.filename} · source revision {doc.revision} · scope: <strong>{documentScopes[doc.scope]}</strong></p>
    {!doc.reviewed && <p>Review the source document first: use Correct and review, then return here.</p>}
    {busy && <p role="status">Working on this invoice…</p>}
    {error && <p role="alert" tabIndex={-1} data-next="failure">{error}</p>}
    {sourceGone && <p role="alert">The source or review changed. Nothing more can be saved or filed from this view. Reload the document.</p>}
    {!busy && !error && receipt && !data && doc.reviewed && <p>There is no saved invoice review to show here.</p>}
    {data && <>
      {data.source.ocr_uncertain && <p>OCR is uncertain even after source review. Verify names, dates and every number against the original.</p>}
      {data.truncated && <p>Candidate scan was truncated. It may miss fields or alternatives; inspect the original.</p>}
      {isPdf && <div className="one-screen-original">
        <label className="reminder-toggle"><input aria-label="Acknowledge copy limits to view the original here" type="checkbox" checked={ack} onChange={e => setAck(e.target.checked)} />Viewed originals are unmanaged copies; forgetting cannot remove earlier backups or copies.</label>
        <button ref={viewButton} disabled={busy} aria-disabled={busy || !ack} onClick={view}>View original beside the fields</button>
        {pages && <OriginalPages bytes={pages} onClose={() => { setPages(null); viewButton.current?.focus(); }} />}
      </div>}
      <details open={line !== null || undefined}><summary>Source text (evidence lines)</summary>
        <ol className="evidence-lines">{lines.map((text, i) => <li key={i} data-line={i + 1} tabIndex={-1} aria-current={line?.number === i + 1 ? "true" : undefined}>{text || " "}{line?.number === i + 1 && <> <button onClick={() => back(line.field)}>Back to {labels[line.field]}</button></>}</li>)}</ol>
      </details>
      <p role="status">{draftText(draft.local ? "local model" : "sample")[draftState]}</p>
      <p className="hint">{draft.local ? "A local model draft only points at lines Butler already extracted. It confirms nothing; saving the plan and filing stay separate steps of yours." : "Sample drafts come from no model: they replay labelled candidates after a delay."}</p>
      {draftState === "waiting" && <button onClick={stopDraft}>Continue without the draft</button>}
      {editable && <div className="memory-actions"><button disabled={busy || !acceptable.length} onClick={acceptShown}>Use all {acceptable.length} single suggestions</button><button disabled={busy || !missing.length} onClick={rest}>Mark all undecided fields Unknown</button></div>}
      {api.fields.map(f => {
        const d = form[f], suggestions: [string, Suggestion][] = d ? [] : [
          ...data.candidates[f].filter(c => c.value !== null).map(c => ["Extracted", { value: c.value!, line: c.evidence.line, quote: c.evidence.quote }] as [string, Suggestion]),
          ...(drafted[f] ? [[draftName, drafted[f]!] as [string, Suggestion]] : [])];
        return <fieldset key={f} disabled={!editable || busy} className="one-screen-field"><legend>{labels[f]}</legend>
          <p><strong>{!d ? "Not decided" : d.state === "unknown" ? "Unknown (your decision; not zero, not unpaid)" : "Confirmed by you"}</strong></p>
          <label>{labels[f]}<input data-field={f} aria-label={`${labels[f]} confirmed value`} maxLength={160} value={d?.state === "confirmed" ? d.value ?? "" : ""} placeholder={d?.state === "unknown" ? "Unknown" : ""} onChange={e => decide(f, { state: "confirmed", value: e.target.value, line: d?.line ?? null, note: d?.note ?? "" })} /></label>
          {d?.state === "confirmed" && <><label>{labels[f]} evidence line<input aria-label={`${labels[f]} line`} type="number" min={1} max={doc.line_count} value={d.line ?? ""} onChange={e => decide(f, { ...d, line: e.target.value ? Number(e.target.value) : null })} /></label>
            <label>{labels[f]} original-check note<input aria-label={`${labels[f]} note`} maxLength={160} value={d.note} onChange={e => decide(f, { ...d, note: e.target.value })} /></label>
            {d.line !== null && <button type="button" onClick={() => evidence(d.line!, f)}>Show {labels[f]} evidence line {d.line}</button>}
            {d.line === null && !d.note.trim() && <p>Add the source line or a note saying how you checked it.</p>}</>}
          {suggestions.map(([from, s]) => <p key={`${from}-${s.line}-${s.value}`} className="suggestion">{from} suggestion, not confirmed: <strong>{s.value}</strong> (line {s.line}) <button type="button" onClick={() => decide(f, confirmed(s))}>Use {from.toLowerCase()} {labels[f]}</button> <button type="button" onClick={() => evidence(s.line, f)}>Show {from.toLowerCase()} {labels[f]} evidence</button></p>)}
          {!d && !suggestions.length && <p>No suggestion. Enter a value or choose Unknown.</p>}
          {d?.state !== "unknown" && <button type="button" onClick={() => decide(f, unknown)}>{labels[f]} is Unknown</button>}
        </fieldset>;
      })}
      <fieldset disabled={!editable || busy}><legend>Destination</legend>
        <p>Planned path <strong className="filing-path">{destination.folder}/{destination.filename}</strong></p>
        <label>Folder<input aria-label="Destination folder" maxLength={194} value={destination.folder} onChange={e => { edited(); setCustom({ ...destination, folder: e.target.value }); }} /></label>
        <label>Filename<input aria-label="Destination filename" maxLength={160} value={destination.filename} onChange={e => { edited(); setCustom({ ...destination, filename: e.target.value }); }} /></label>
        {custom && <button type="button" onClick={() => { edited(); setCustom(null); }}>Use the suggested name</button>}
        {badName && <p>{badName}</p>}
        <p className="hint">This is a plan only. Whether it can be filed is shown in the separate step after saving.</p>
      </fieldset>
      {behind && <fieldset disabled={busy} tabIndex={-1} data-next="behind"><legend>The saved review changed</legend>
        <p>Saving and filing are blocked until you decide. It may be a step of your own save whose answer was lost, or a change made elsewhere.</p>
        {!behind.current ? <><p>The saved review could not be read.</p><button type="button" disabled={sourceGone} onClick={() => void checkAgain()}>Check the saved review</button></> : <>
          <p>Saved now: {behind.current.status.replaceAll("_", " ")}, review revision {behind.current.review_revision ?? "none"}.{sameAsSaved(behind.current, form, destination) ? " It matches your edits, with an approved plan." : ""}</p>
          {behind.current.review?.data?.decisions && <table><thead><tr><th>Field</th><th>Saved now</th><th>Yours</th></tr></thead><tbody>{api.fields.map(f => <tr key={f}><th>{labels[f]}</th><td>{shown(saved(behind.current!.review!.data!)[f])}</td><td>{shown(form[f])}</td></tr>)}</tbody></table>}
          <p className="filing-path">Saved plan: {behind.current.review?.data?.filing_plan ? `${behind.current.review.data.filing_plan.relative_path} (${behind.current.review.data.filing_plan.state})` : "none"}. Your destination: {destination.folder}/{destination.filename}</p>
          <button type="button" onClick={loadSaved}>Load the saved review and discard my edits</button>
          {behind.current.review && <button type="button" onClick={keepMine}>Keep my edits and replace the saved review</button>}
        </>}
      </fieldset>}
      {editable && !approved && !behind && <fieldset disabled={busy}><legend>Save review and plan (writes no file)</legend>
        {missing.length > 0 && <p>Still to decide: {missing.join(", ")}.</p>}
        <label className="reminder-toggle"><input type="checkbox" checked={attest} onChange={e => setAttest(e.target.checked)} />I compared these fields with the original and accept the confirmed and Unknown decisions.</label>
        <label className="reminder-toggle"><input type="checkbox" checked={planOnly} onChange={e => setPlanOnly(e.target.checked)} />Save this destination as a plan only: nothing is filed, and duplicate hints do not check any destination for name collisions.</label>
        <button disabled={!complete || !!badName || !attest || !planOnly || sourceGone} onClick={() => void save()}>Save review and plan</button>
      </fieldset>}
      <p role="status" tabIndex={-1} data-next="saved">{done || (approved ? "The saved review and approved plan match what is shown." : "Not saved as an approved plan yet. Filing is unavailable until you save.")}</p>
      {approved && !sourceGone && receipt && plan && <FilingExecutionPanel key={`${doc.id}-${doc.revision}-${receipt.review_revision}`} folderOnly onWithdrawn={onWithdrawn} document={doc} receipt={receipt} plan={plan} session={session} onUnauthorized={onUnauthorized} />}
    </>}
  </section>;
}

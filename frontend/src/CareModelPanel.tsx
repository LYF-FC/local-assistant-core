import { useCallback, useEffect, useRef, useState } from "react";
import type { Session } from "./api";
import { chooseModel, gigabytes, ModelError, readModels, stateText, trialText, tryModel } from "./care-model-api";
import type { Chosen, LocalModel, ModelSettings } from "./care-model-api";

/** Spec 143: the owner picks the local model that reads the childcare journal. The list is read from Ollama every time. */
export default function CareModelPanel({ session, onUnauthorized }: { session: Session; onUnauthorized: () => void }) {
  const [settings, setSettings] = useState<ModelSettings | null>(null);
  const [trials, setTrials] = useState<Record<string, string>>({});
  const [busy, setBusy] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const active = useRef<AbortController | null>(null);

  const run = useCallback(async (what: string, action: (signal: AbortSignal) => Promise<void>) => {
    active.current?.abort();
    const controller = new AbortController();
    active.current = controller;
    setBusy(what); setError(""); setMessage("");
    try { await action(controller.signal); }
    catch (err) {
      if (controller.signal.aborted) return;
      const told = err instanceof ModelError ? err : null, lost = what === "choose" && (!told || told.status >= 500);
      setError(lost ? "The connection was lost. The model may have been changed: the list shows which one is in use. If it does not load, reload it." : told?.message ?? "The settings are unavailable. Try again.");
      if (told?.status === 401) onUnauthorized();
      if (lost) setSettings(null); // What was shown before may no longer be true.
      if (lost || told?.status === 409) await readModels(session, controller.signal).then(next => { if (!controller.signal.aborted) setSettings(next); }).catch(() => undefined);
    }
    finally { if (active.current === controller) setBusy(""); }
  }, [session, onUnauthorized]);
  const load = useCallback(() => run("list", async signal => { const next = await readModels(session, signal); if (!signal.aborted) { setSettings(next); setTrials({}); } }), [run, session]);
  useEffect(() => { void load(); return () => active.current?.abort(); }, [load]);

  const choose = (chosen: Chosen | null) => run("choose", async signal => {
    const next = await chooseModel(session, chosen, signal);
    if (!signal.aborted) { setSettings(next); setMessage(chosen ? `${chosen.name} now reads the childcare journal.` : "The simple rules now read the childcare journal."); }
  });
  const attempt = (model: LocalModel) => run(model.digest, async signal => {
    const result = await tryModel(session, { name: model.name, digest: model.digest }, signal);
    if (!signal.aborted) setTrials(old => ({ ...old, [model.digest]: trialText(result) }));
  });
  const uses = (m: LocalModel) => settings?.state !== "restored" && settings?.selected?.name === m.name && settings.selected.digest === m.digest;
  const usable = settings !== null && !["off", "slow", "failed", "busy"].includes(settings.state);

  return <section className="memory-panel" aria-label="AI model settings"><h2>AI model settings</h2>
    <p>Choose the AI model that turns what you write in the childcare journal into entries. Every model here runs on your home computer: nothing you write leaves it. You always check the entries before they are saved.</p>
    <p className="hint">A model you add to Ollama appears here after you reload the list. Cloud models are never shown.</p>
    {settings && stateText[settings.state] && <p role="note">{stateText[settings.state]}</p>}
    <button type="button" disabled={busy !== ""} onClick={() => void load()}>{busy === "list" ? "Loading…" : "Reload the list"}</button>
    {settings && usable && <ul className="memory-list" aria-label="Local models">
      {settings.models.map(m => <li key={`${m.name}-${m.digest}`}><p><strong>{m.name}</strong>{uses(m) && " · in use"}</p>
        <p className="hint">{[m.parameters && `${m.parameters} parameters`, m.quantization, gigabytes(m.size), m.loaded && "in memory now"].filter(Boolean).join(" · ")}</p>
        {m.always_thinks && <p className="hint">This model always reasons first, so it will probably be too slow here.</p>}
        <button type="button" disabled={busy !== "" || uses(m)} onClick={() => void choose({ name: m.name, digest: m.digest })}>{uses(m) ? "In use" : `Use ${m.name}`}</button>
        <button type="button" disabled={busy !== ""} onClick={() => void attempt(m)}>{busy === m.digest ? "Testing…" : `Test ${m.name}`}</button>
        {trials[m.digest] && <p role="status">{trials[m.digest]}</p>}</li>)}
      <li><p><strong>No AI, simple rules only</strong>{settings.selected === null && " · in use"}</p>
        <button type="button" disabled={busy !== "" || settings.selected === null} onClick={() => void choose(null)}>{settings.selected === null ? "In use" : "Use the simple rules only"}</button></li>
    </ul>}
    {settings && usable && settings.models.length === 0 && <p>Ollama has no model that can be used here yet.</p>}
    <p className="hint">A test reads three invented sentences. The first test of a model can take a minute or two while it is loaded, and it may push the current model out of memory.</p>
    {message && <p role="status">{message}</p>}{error && <p role="alert" className="error">{error}</p>}
  </section>;
}

// Spec 148, step A: an iPhone Shortcut opens Butler with what was said, after the "#" of the address. A browser does not
// send that part to any server. It is read once, removed from the address, and kept only in this open page.
const START = "#say=", MOST = 1000;

export function readSpoken(hash: string): string {
  if (!hash.startsWith(START)) return "";
  try {
    // Shortcuts may write a space as "+". Control characters say nothing and are dropped.
    return decodeURIComponent(hash.slice(START.length).replace(/\+/g, " ")).replace(/[\u0000-\u0009\u000b-\u001f\u007f]/g, " ").trim().slice(0, MOST);
  } catch { return ""; }
}

let waiting = "";
const listeners = new Set<() => void>();
/** Told when Butler was already open and the phone opened the address again. */
export function onSpoken(listener: () => void): () => void { listeners.add(listener); return () => { listeners.delete(listener); }; }
/** Called before the page is drawn, so that the text is never left in the address or its history. */
export function takeFromAddress(at: Location = window.location, history: History = window.history): void {
  if (!at.hash.startsWith(START)) return;
  waiting = readSpoken(at.hash) || waiting;
  history.replaceState(null, "", at.pathname + at.search);
  if (waiting) listeners.forEach(listener => listener());
}
export const spokenText = () => waiting;
export function clearSpoken(): void { waiting = ""; }

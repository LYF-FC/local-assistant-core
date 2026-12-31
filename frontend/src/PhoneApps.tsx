import { useState } from "react";
import { calendarFile, shortcutUrl } from "./phone-apps";
import type { PhoneItem } from "./phone-apps";

const setup = <p className="hint">This needs the Shortcut “Butler to iPhone” on this phone once. The steps are in Butler's guide “iPhone calendar and Reminders”.</p>;

/** An appointment for the calendar the family shares. The title is neutral until the parent changes it. */
export function ToCalendar({ id, revision, at, day }: { id: string; revision: number; at: string | null; day: string | null }) {
  const [title, setTitle] = useState("Appointment");
  const [minutes, setMinutes] = useState(60);
  if (!at && !day) return null;
  const named = title.trim() || "Appointment";
  const item: Extract<PhoneItem, { kind: "event" }> = at ? { kind: "event", id, revision, title: named, at, minutes } : { kind: "event", id, revision, title: named, day: day! };
  function download() {
    const url = URL.createObjectURL(new Blob([calendarFile(item)], { type: "text/calendar;charset=utf-8" }));
    const link = document.createElement("a");
    link.href = url; link.download = "appointment.ics"; link.click();
    setTimeout(() => URL.revokeObjectURL(url), 1000);
  }
  return <details><summary>Add to the iPhone calendar</summary>
    <label>Title in the calendar<input value={title} maxLength={120} onChange={e => setTitle(e.target.value)} /></label>
    <p className="hint">Everyone who shares that calendar sees this title. Only the title and the time are sent, never the doctor, the vaccine or the reason.</p>
    {at && <label>Length<select aria-label="Length" value={minutes} onChange={e => setMinutes(Number(e.target.value))}>{[15, 30, 45, 60, 90, 120].map(m => <option key={m} value={m}>{m} minutes</option>)}</select></label>}
    <p><a href={shortcutUrl(item)}>Add to the calendar</a></p>
    <button type="button" onClick={download}>Download a calendar file instead</button>
    <p className="hint">If this appointment changes later, change it in the calendar too: Butler cannot see or change it there.</p>
    {setup}
  </details>;
}
/** A task stays in Butler. This puts a copy into the Reminders app. */
export function ToReminders({ title, due }: { title: string; due: string }) {
  return <details><summary>Add to iPhone Reminders</summary>
    <p><a href={shortcutUrl({ kind: "reminder", title, at: due })}>Add to Reminders</a></p>
    <p className="hint">The task stays in Butler. The two are not linked: finish or change it in both. If the list is shared, the others see its title.</p>
    {setup}
  </details>;
}

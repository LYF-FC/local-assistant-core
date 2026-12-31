// Spec 150 A: an appointment goes to the iPhone's calendar and a dated task to its Reminders app. A web page cannot write
// to either. It opens one Shortcut on the phone and hands it a few words; no server is involved and nothing is stored.
export const SHORTCUT = "Butler to iPhone";
export type PhoneItem =
  | { kind: "event"; id: string; revision: number; title: string; at: string; minutes: number }
  | { kind: "event"; id: string; revision: number; title: string; day: string }
  | { kind: "reminder"; title: string; at: string };

const two = (n: number) => String(n).padStart(2, "0");
/** In the time of this phone, which is what its apps expect: "2027-03-04 10:30". */
export function phoneTime(value: Date): string {
  return `${value.getFullYear()}-${two(value.getMonth() + 1)}-${two(value.getDate())} ${two(value.getHours())}:${two(value.getMinutes())}`;
}
const plain = (title: string) => title.replace(/[\u0000-\u001f\u007f]+/g, " ").trim();
const later = (at: string, minutes: number) => new Date(Date.parse(at) + minutes * 60000);
function nextDay(day: string): string { return new Date(Date.parse(`${day}T00:00:00Z`) + 86400000).toISOString().slice(0, 10); }

/** The address that runs the Shortcut. Every value is text, so that each one can be used in it directly. */
export function shortcutUrl(item: PhoneItem): string {
  const words = item.kind === "reminder"
    ? { kind: "reminder", title: plain(item.title), start: phoneTime(new Date(item.at)) }
    : "day" in item
      ? { kind: "day", title: plain(item.title), start: item.day, end: item.day }
      : { kind: "event", title: plain(item.title), start: phoneTime(new Date(item.at)), end: phoneTime(later(item.at, item.minutes)) };
  return `shortcuts://run-shortcut?name=${encodeURIComponent(SHORTCUT)}&input=text&text=${encodeURIComponent(JSON.stringify(words))}`;
}

const stamp = (value: Date) => `${value.toISOString().slice(0, 19).replace(/[-:]/g, "")}Z`;
const escaped = (text: string) => plain(text).replace(/\\/g, "\\\\").replace(/;/g, "\\;").replace(/,/g, "\\,");
function folded(line: string): string {
  const parts: string[] = [];
  let part = "", size = 0;
  for (const char of line) {
    const bytes = new TextEncoder().encode(char).length;
    if (size + bytes > 73) { parts.push(part); part = ""; size = 0; }
    part += char; size += bytes;
  }
  return [...parts, part].join("\r\n ");
}
/** The same appointment as a calendar file, for a device without the Shortcut. Its id stays, so a newer one replaces it where the calendar supports that. */
export function calendarFile(item: Extract<PhoneItem, { kind: "event" }>, now = new Date()): string {
  const when = "day" in item
    ? [`DTSTART;VALUE=DATE:${item.day.replace(/-/g, "")}`, `DTEND;VALUE=DATE:${nextDay(item.day).replace(/-/g, "")}`]
    : [`DTSTART:${stamp(new Date(item.at))}`, `DTEND:${stamp(later(item.at, item.minutes))}`];
  return ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Butler//EN", "BEGIN:VEVENT", `UID:${item.id}@butler`, `DTSTAMP:${stamp(now)}`, `SEQUENCE:${item.revision}`, ...when, `SUMMARY:${escaped(item.title)}`, "END:VEVENT", "END:VCALENDAR", ""].map(folded).join("\r\n");
}

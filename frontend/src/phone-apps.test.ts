import { expect, it } from "vitest";
import { calendarFile, phoneTime, shortcutUrl } from "./phone-apps";

const at = "2027-03-04T09:30:00Z", id = "11111111-1111-4111-8111-111111111111";
const handed = (url: string) => JSON.parse(new URLSearchParams(url.slice(url.indexOf("?") + 1)).get("text")!) as Record<string, string>;

it("hands the Shortcut only a kind, a title and times of this phone", () => {
  const url = shortcutUrl({ kind: "event", id, revision: 1, title: "Appointment", at, minutes: 90 });
  expect(url.startsWith("shortcuts://run-shortcut?name=Butler%20to%20iPhone&input=text&text=")).toBe(true);
  expect(handed(url)).toEqual({ kind: "event", title: "Appointment", start: phoneTime(new Date(at)), end: phoneTime(new Date("2027-03-04T11:00:00Z")) });
  expect(handed(shortcutUrl({ kind: "event", id, revision: 1, title: "Appointment", day: "2027-03-04" }))).toEqual({ kind: "day", title: "Appointment", start: "2027-03-04", end: "2027-03-04" });
  expect(handed(shortcutUrl({ kind: "reminder", title: "Pay the synthetic bill", at }))).toEqual({ kind: "reminder", title: "Pay the synthetic bill", start: phoneTime(new Date(at)) });
});
it("cannot be steered by a title", () => {
  const url = shortcutUrl({ kind: "reminder", title: "a&name=Other#x\n\"b\"", at });
  expect(url.split("&").length).toBe(3);
  expect(url.includes("#")).toBe(false);
  expect(handed(url).title).toBe('a&name=Other#x "b"');
  const file = calendarFile({ kind: "event", id, revision: 1, title: "x\r\nATTENDEE:mailto:a@example.test;b,c", at, minutes: 60 });
  expect(file.includes("\r\nATTENDEE")).toBe(false);
  expect(file.includes("SUMMARY:x ATTENDEE:mailto:a@example.test\\;b\\,c")).toBe(true);
});
it("writes a calendar file with the real moment, or whole days", () => {
  const file = calendarFile({ kind: "event", id, revision: 3, title: "Appointment", at, minutes: 60 }, new Date("2026-12-31T12:00:00Z"));
  expect(file).toBe(["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Butler//EN", "BEGIN:VEVENT", `UID:${id}@butler`, "DTSTAMP:20261231T120000Z", "SEQUENCE:3", "DTSTART:20270304T093000Z", "DTEND:20270304T103000Z", "SUMMARY:Appointment", "END:VEVENT", "END:VCALENDAR", ""].join("\r\n"));
  const day = calendarFile({ kind: "event", id, revision: 1, title: "Appointment", day: "2027-12-31" });
  expect(day.includes("DTSTART;VALUE=DATE:20271231\r\nDTEND;VALUE=DATE:20280101")).toBe(true);
  const long = calendarFile({ kind: "event", id, revision: 1, title: "é".repeat(120), at, minutes: 60 });
  expect(Math.max(...long.split("\r\n").map(l => new TextEncoder().encode(l).length)) <= 75).toBe(true);
  expect(long.replace(/\r\n /g, "").includes(`SUMMARY:${"é".repeat(120)}`)).toBe(true);
});

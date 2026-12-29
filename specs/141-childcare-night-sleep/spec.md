# Spec 141: night sleep

**Status:** branch engineering, synthetic evidence only. The owner confirmed the design on 29 December 2026 and asked for no logging buttons. Not merged, not used with family data.
**Depends on:** spec 121 (journal), spec 137 slice A (dictated sentences). Independent of spec 140 (medicine reminders).

## Goal

A parent tells Butler about the night in a sentence, typed or dictated, as for meals and nappies. The journal then shows last night, and after enough nights what is typical.

## What a parent can say

| Meaning | Examples | Saved as |
|---|---|---|
| Asleep for the night | "asleep for the night at 20:30", "endormi pour la nuit à 20h30" | sleep, started, part `night` |
| Up for the day | "up for the day at 7", "réveillé pour la journée" | sleep, ended, part `night` |
| Whole night | "slept last night from 20:30 to 7:00" | sleep with its length, part `night` |
| Awake during the night | "awake from 2:00 to 2:40", "réveil nocturne de 2h à 2h40" | sleep with its length, part `waking` |
| Nap | "nap from 13:00 to 14:20" | sleep with its length, part `nap` |

- **R1** `part` is an optional value of a sleep entry: `night`, `nap` or `waking`. Older entries have none and stay valid. Parents can correct it like any other value.
- **R2** An event told without a time happened when it was told, as for every other entry.
- **R3** The hour alone never decides the part. "Fell asleep" without more stays unclassified. When the time could belong to a night, the review asks once "Night, nap, or a waking during the night?", and the answer is optional.
- **R4** A waking never ends the night. Its minutes are never counted as sleep in the day summary.
- **R5** Nothing is saved before the parent confirms the review.

## Nights

- **R6** A night runs from "asleep for the night" to the next "up for the day", and carries the date of the day it ends.
- **R7** It shows start, end, **overnight span**, midpoint and logged wakings. The span is never called time slept. If a waking has no usable length, only the span is shown. With no waking logged, the screen says so.
- **R8** A pair is accepted from 3 to 16 hours. This is a check on the entries, not a medical range. Missing ends, doubled ends, out-of-range pairs and overlapping entries are listed under "not counted yet" with a way to open each one. They stay in the journal unchanged.
- **R9** Entries that state the same fact within five minutes, at the start and at the end, count once: two starts, two ends, two whole nights or two wakings. Each is compared with the earliest one. All stay in the journal; if one was typed and another imported, the typed one counts. Entries further apart stay a question (R8).
- **R10** Times are instants. Lengths are real elapsed time when the clock changes, also in a sentence with two times (spec 137, R4a); typical times use the journal's own clock and cross midnight correctly.

## Typical values

- **R11** The last 7 days need 4 complete nights, the last 28 days need 8, and the usual time of falling asleep needs 14. These are display thresholds, not clinical ones.
- **R12** Typical means the middle value and the middle half. The usual time of falling asleep is worded as what was observed, not as a recommended bedtime.
- **R13** Only entries told to Butler with an exact time count. Imported history and date-only entries never count. An entry is imported when its first revision carries an import's provenance, even if a parent corrected it later. Typical values are worked out from the typed entries alone, so an imported entry that conflicts with a typed night is shown and changes no typical value.
- **R14** No score, target, alert, comparison with other children, or advice. A best-bedtime suggestion is out of scope: it needs lights-out times and outcomes that are not recorded.

## Access and data

- **R15** `POST /api/v1/care/nights` uses the journal's existing parent check, is audited as `care.nights_read` without contents, and reads at most 28 days plus the hours needed to find the first night's start, limited in number of entries.
- **R16** Nights are computed at each read. A correction or a cancelled entry changes them immediately; nothing is stored.
- **R17** No migration, grant, role, model, notification or outbound access.

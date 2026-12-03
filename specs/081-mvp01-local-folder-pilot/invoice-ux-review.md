# Independent invoice UI/UX review brief

## Assignment

A1 commissions a read-only UI/UX specialist to support A4. Use a reviewer who neither designed nor implemented the flow. A2 can turn the findings into a proposed journey, and A5 can turn the success criteria into independent tests. Use one specialist for this review and close the assignment when A1 has incorporated the findings. The review covers the invoice journey from import through finding the filed PDF. It is preparation for a product decision.

Inputs are the [Spec 081 pilot contract](spec.md), the [paper-invoice contract](../078-mvp01-paper-invoice/spec.md), and the [local-folder guide](../../docs/LOCAL_FOLDER_PILOT.md). Start from the accepted runtime pinned in the [project master](../../PROJECT_MASTER.md#first-usable-feature--synthetic-invoice-folder-pilot-1-december-2026). Record the exact source and images actually tested. Use disposable Mac mini Docker and synthetic published fixtures. Keep the owner stack, live inbox, private data, other destinations, model installation and model selection outside the assignment. Return findings to A1 with no changes to the pilot.

## Observe the current journey

Run as a first-time user with the task “Save this invoice where I can find it later.” Trace file import, source review, the six invoice fields, destination review, exact filing authorization and the receipt. Then find and open the PDF. Repeat at a mobile viewport and record browser, viewport, keyboard and screen-reader coverage separately.

| Scenario | What to observe |
| --- | --- |
| Clean text PDF and duplicate import | Can the user find the import entry point, get a usable draft, recognize replay, and locate the one exported file? |
| Blurred scan and conflicting or missing values | Can the user find the original beside the field, correct one value, and leave an uncertain total Unknown without blocking understandable progress? |
| Slow or unavailable local inference | Can the user see what is happening and continue manual review immediately? A draft arriving later must preserve edits. |
| Source changed or permission withdrawn during drafting | What does the user see, and can a stale draft be applied or used to file? |
| Taken destination or interrupted filing | Can the user tell what was written and where, whether there is an action to take, and whether waiting or retrying is safe? |

The existing Codex walkthrough recorded **34 post-sign-in interactions through the filing request**, including four for the intentional duplicate import. Use that as a starting observation, with **30** on that recorded route excluding duplicate-import actions. Time from entry to the visible filing receipt. Count purposeful clicks, selections, checkbox actions and text-entry actions separately from elapsed processing and sign-in. Report where users wait, navigate back, abandon, or approve something they misunderstood. Record the observed baseline and compare it with a non-functional walkthrough or wireframe of the proposed flow. Keep prototypes distinct from tested behavior.

## Review this proposed flow

**Import → review one screen → file.** Starting on import, run bounded local text extraction or OCR and draft fields in the background. Show the original and a compact summary with issuer, invoice number, issue date, due date, total and currency. Surface uncertain, conflicting and missing fields first. Give each suggestion a source page or line and let users correct it in place. Provide the destination and file name together. Keep the history and technical details available on demand. Make the receipt say plainly what happened and where to find the copy.

Evaluate how to present the existing review and plan steps on one screen. Keep the final file and destination visible at explicit filing authorization, and keep plan approval free of filesystem effects. Measure whether first-time users can explain what they authorized and recover from a failed step.

## Review the local drafting boundary

- Compare existing deterministic extraction with a proposed local model-assisted draft on the same fixtures. Prefer deterministic parsing where it can ground a value. Measure supported field accuracy, false fills on Unknown fields, edit burden and time to a usable draft. This review can use a labeled prototype of the model response.
- A draft carries source/review revision plus structured suggestions, source evidence and explicit Unknowns. Validate against permitted fields and source evidence. Treat document text as data. The background job has no filing tools or outbound access. Reject stale results, preserve owner edits and provide a deterministic/manual path while inference is slow, missing or invalid.
- Review whether the UI makes the difference between suggested and confirmed values clear. A draft grants no consent and changes no confirmed state. Butler enforces permissions, revision binding, destination constraints and the exact filing authorization at the existing application boundaries.

## Return to A1

Return ranked findings with one reproduction and an expected versus observed result per finding. Attach synthetic screenshots or a screen recording where useful. Include the interaction counts and timing, accessibility findings, a compact proposed flow, the smallest next slice and A5-ready success and failure cases. Identify open usability and privacy questions separately. Implementation, model choice, formal verification and owner acceptance of any redesigned flow follow their own decisions.

# Validation checklist

- [ ] Two allowed parent identities see the same records, and a third identity cannot list, search, export, infer, or change them.
- [ ] A short entry and a detailed multi-event entry both work. Optional values remain unknown and explicit past times are preserved.
- [ ] French, Spanish and English each work in text and local voice with the selected language. Voice/transcript handling has independent privacy review before activation.
- [ ] Concurrent parent submissions preserve both contributions when merged or two events when explicitly distinct. Correction history survives retry.
- [ ] A representative synthetic mixed journal can be imported twice without duplicates. Ambiguous source lines remain in review; confirmed food history contributes to results.
- [ ] Lunch and ingredient tests show the second-lunch reminder, both-parent clearing, explicit reaction pause/resume, and persistent exclusions.
- [ ] Medicine tests cover absent and changed verified instructions, corrections, daily vitamin clearing, and no fabricated amounts or eligibility times.
- [ ] Execute negative authorization, concurrency, migration and restoration cases in disposable PostgreSQL. Record a two-parent mobile browser run. Keep real journal and phone evidence local.
- [ ] On a phone, log several everyday events with one sentence, review them inline and save them in one action. The default flow requires no category menu, field-by-field form, or screen change.
- [ ] Verify a mixed draft can save clear items while asking one relevant inline question about an unresolved item. The timeline and shared reminders stay available throughout.

## First typed slice execution contract

Run against the implemented candidate SHA in an isolated project using the
repository's PostgreSQL 17 integration setup and locked Playwright runner.
Use synthetic operator provisioning, two parents in the same journal, a
parent in a separate journal, and a household or technical-admin identity
without journal membership. Authenticate through the actual app, exercise
its mounted routes and use separate browser sessions for the two parents.
Run direct negative grant probes with the actual restricted runtime login.

- Matching submission-key retries return the same receipt. Changed payloads
  under the same key fail. A suspected duplicate with a new key prompts the
  second parent for a choice. Same merges supplied fields, different keeps
  both, and a stale choice returns the updated candidate for review.
- Exercise revocation committed before confirmation, simultaneous parent
  saves, stale revisions, cross-journal event and receipt IDs, and missing
  membership with an otherwise valid scope. Verify hidden search and answer
  surfaces return no journal content or counts. Cover downgrade safeguards
  and restored access with current authority in disposable PostgreSQL.
- With a mobile viewport, confirm the typed draft and timeline stay on the
  same screen, including inline clarification and an explicitly backdated
  entry. Capture a local Playwright video and interactive trace. Record the
  exact head, executed cases, intentional skips and runner commands.
- The reviewed design base has no childcare routes or schema yet. Treat
  example scripts and endpoint sketches as planning material. Bind real
  tests to the delivered contract and keep success evidence pending until
  they execute on the candidate.

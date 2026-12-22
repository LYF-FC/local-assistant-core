# Plan — Childcare journal foundation

Keep the FastAPI/PostgreSQL/React boundary. Separate transcript proposals, confirmed structured events, verified product instructions and shared reminders. Use server-side scope checks for reading, writing, review, archive, search, summary and reminder flows. Reuse the repository's authenticated identity, audit and in-app reminder patterns where they fit. Keep voice/transcription on the locally deployed path. The model proposes structured values and can ask for clarification; only deterministic application rules and a parent confirmation can persist them.

First foundation slice: explicit parent access, typed proposals, review, audit, duplicate resolution and the mobile daily timeline. Define stable identities and time semantics before schema selection. Follow with local voice, historical import and food reminders, then product-instruction and administration linkage. The order is an engineering plan within γ; it does not reduce release scope. Do not select migration numbers, create grants or activate a family installation as part of this design.

Use a distinct private archive/import lane with stable source pointers and idempotent imports. Do not index private raw journal entries across other app surfaces. Design exact-revision concurrency for simultaneous parent saves and excludes/resumes. Treat reminder acknowledgement as a shared durable state, separate from the event it references.

The proposed first-slice tables, parent authorization and transaction boundaries are described in [storage.md](storage.md).

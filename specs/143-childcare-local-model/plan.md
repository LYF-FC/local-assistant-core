# Plan: spec 143

- `backend/app/care_model_relay.py`: the relay. Lists the local models live, keeps the choice, asks one reading. Standard library only.
- `backend/app/care_model_wire.py`: the messages between the API and the relay, their bounds, and the one shape of a model's answer.
- `backend/app/care_reading.py`: pure. Puts the model's reading and the rules together (R8 to R13).
- `backend/app/care_model.py`, `care_model_routes.py`: the settings, the test sentences and the fallback.
- `backend/app/care_proposals.py`: the reading of one fragment as one known type is its own function; R19 and R20.
- `backend/app/care_journal.py`, `care_routes.py`: the draft in two short transactions with the reading between them.
- `infra/core/childcare-model.override.yml`: the relay, its networks and its volume, pinned in `scripts/check_repository.py`.
- `frontend/src/CareModelPanel.tsx`, `care-model-api.ts`, `CarePanel.tsx`: the settings and the waiting state.
- `scripts/childcare-model-check.py`: accuracy and speed of the installed models on 45 invented sentences.
- `scripts/synthetic-ollama.py`, `frontend/e2e/care-model.spec.ts`: the whole path in CI with an invented Ollama.

Considered and not used:

- **The model only when the rules ask.** The rules do not know what they missed.
- **The model instead of the rules.** A model can turn 2.5 into 25 and say it with confidence.
- **The choice in the database.** It needs a table and a grant for one name, and the relay has to check it against the host anyway.
- **One shared relay for all of Butler.** Answers and invoices each keep their own reviewed route.

To undo: remove the override file from the start command. The rules read alone, as today.

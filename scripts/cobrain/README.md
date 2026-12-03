# Local co-developer harness (spec 079)

A supervised development aid. A local model proposes a patch for one approved synthetic or public case; this controller
tests it in a throwaway container and writes an evidence packet. It applies, commits and publishes nothing.

```
python3 -B scripts/cobrain/cobrain.py run --case CASE --profile PROFILE.json --out OUT --seed 11
python3 -B scripts/cobrain/cobrain.py exec --workdir DIR --out OUT --timeout-s 60 -- python -V
python3 -B scripts/cobrain/cobrain.py pack --repo . --rev SHA --issue ISSUE.md --data-class public \
    --readable PATH... --writable PATH... --test-dir tests --out CASE
python3 -B scripts/cobrain/test_cobrain.py        # no Docker or model needed
```

- A case is a directory with `task.json` (readable and writable files, the unittest command, budgets) and its files.
- `--profile scripted:replies.json` replays replies instead of a model. A real profile is
  `{"backend": "ollama", "model": "<local tag>", "expected_manifest_digest": "<64 hex>", "options": {"num_ctx": 4096,
  "num_predict": 1024}}`. A model run needs the expected digest; identity drift or the resource abort rule makes the
  record invalid evidence (`evidence_valid: false`).
- Needs a local `python:3.12-slim` image. Nothing is downloaded (`--pull never`, no model pulls).
- Output: `result.json`, `packet.md`, `patch.diff`, `files/`, `reply-N.txt`. Read the diff before using it.

Limits: container isolation on Docker Desktop is practical, not a proven hard boundary. Candidate code runs in the
same process as the tests, so a determined patch could fake a pass: a person or independent reviewer must read every
passing diff. The loopback model server is trusted; it is outside the sandbox. The harness has no tools for the model,
but the model's text is still untrusted.

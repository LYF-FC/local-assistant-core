# Mac mini readiness: a fresh Apple Silicon developer host

**Status:** preparation only. No new host exists yet, nothing was provisioned, and nothing below has been run on a Mac
mini. This is a development setup for synthetic data, not a deployment, an installation for private records, or an
acceptance. [SETUP.md](../SETUP.md) and [DEVELOPMENT.md](DEVELOPMENT.md) keep authority over the repository setup.

All commands are run from the repository root. Decide each step yourself; no step is chained.

## 1. Two separate execution places

| Runs natively on macOS | Runs in Linux containers |
|---|---|
| model runtime (Ollama, loopback only, cloud disabled) | PostgreSQL, API, web, Caddy, workers, PDF worker |
| the co-developer controller and the smoke test | the co-developer's throwaway test sandbox (no network) |
| Python and Node tool chains for host tests | |

Containers on macOS get no Metal GPU, so inference is not put in a container. Nothing here connects Butler's product
features to a real model: document answers stay disabled.

## 2. Onboarding

Owner-only actions (accounts, installs, sign-ins, licences, trust and system settings are never automated or done by an
agent): the steps below, the CA trust decision in section 4, accepting any model licence, and starting downloads.

1. Update macOS; turn on FileVault; create your user.
2. `xcode-select --install` (git, openssl).
3. Install from official sources: Python 3.12, uv 0.13.4, Node 26, a reviewed Docker runtime, the official Ollama app.
4. Set `"disable_ollama_cloud": true` in `~/.ollama/server.json` and restart Ollama. Sign in to no Ollama cloud account.
5. Sign in to GitHub with the new host's own credential. Clone the repository. These preparation scripts are on `main` via PR #96, merge
   `fce97510f60ef8cd4e2422d0c6e5a2bd3ed8f83a` (30 November 2026). The exact historical harness pairing in section 6 stays unchanged:

```bash
git clone https://github.com/LYF-FC/local-assistant-core.git
```

```bash
cd local-assistant-core && git switch main && git rev-parse HEAD
```

   Compare the printed commit with the reviewed one you were given. If it differs, stop: you have different code.

Then check, as often as you like (reads only):

```bash
bash scripts/readiness/dev.sh preflight
```

`python3` may be Apple's 3.9 from the command line tools; the preflight, harness and readiness tests run on it, but the
backend needs Python 3.12. `FAIL` blocks the step it names. `WARN` is a difference to decide on.

## 3. Build and test

```bash
bash scripts/readiness/dev.sh setup
```

```bash
bash scripts/readiness/dev.sh test
```

```bash
bash scripts/readiness/dev.sh build
```

```bash
bash scripts/readiness/dev.sh harness-check
```

`test` is a **subset of `make check`**: backend lint and unit tests, frontend unit tests and the repository policy check. It
leaves out the coverage report, the frontend clean install and build (see `build`), the CI-scope tests and the rehearsal
script tests. The co-developer harness and readiness tests run through `harness-check`, `make check` (its `policy` part)
and the always-running `scope` job of CI; `dev.sh test` does not run them. They use stand-ins and a loopback stub only.

**On macOS `test` cannot run the whole backend suite.** Run unfiltered on an Apple M2 it gave 51 failed and 652 errors:
the recovery code needs `os.O_PATH`, which only Linux has, and one calendar test sees an extra macOS variable. `test`
therefore leaves out the files listed in `scripts/readiness/macos-not-run.txt`, prints them as **NOT RUN**, runs every
other step even after a failure, and exits **3** when what ran passed but something was not run (1 for a failure; 0 only
if everything ran). Observed on that machine: 2151 backend and 870 frontend tests passed, exit 3. Exit 3 is not a pass;
Linux CI is where the listed tests run. The present container images lack the test tools, so no local container run is
offered.

`setup` downloads the locked dependencies; the other three use what is installed (`uv` is told never to fetch a Python).
**Host tests do not cover the container runtime:** the images use Python 3.15 and Node 26, and CI does not test arm64, so
passing here says nothing about the stack on the new host. These need no database or model.
PostgreSQL integration, restore and browser tests need their own disposable targets: see [TESTING.md](TESTING.md).

## 4. Run the development stack

```bash
bash scripts/first-run.sh
```

On a new clone it creates a **new** private `.env` with fresh secrets on this host (if a `.env` already exists it is
reused and the script says so: on a new host that is a reason to stop), builds the images (downloads base images) and
exports the public development CA. Importing that CA into your trust store is your own, separate decision
([LOCAL_HTTPS.md](LOCAL_HTTPS.md)). Provision identities as new synthetic ones ([IDENTITY.md](IDENTITY.md)).

## 5. Local models: add, swap, smoke test

Pulling a model is a manual, explicit act: choose an exact tag (never `latest`), check its licence and size, and check
free disk first. Then copy `scripts/readiness/profiles/example.profile.json` outside the repository, set the exact tag
and identity, and:

```bash
python3 -B scripts/readiness/smoke_model.py --profile my-model.profile.json --check
```

```bash
python3 -B scripts/readiness/smoke_model.py --profile my-model.profile.json
```

The harness and smoke test support **only a native Ollama server on loopback**; no other runtime or remote address.
The smoke generation has 1024 output tokens (`--max-tokens` changes it) so that a model that thinks first can answer.

**A benchmark or harness run needs `expected_manifest_digest` in the profile**: the exact manifest of the model you
mean to measure. Copy `manifest_digest` from the `--check` output (and compare it with the digest recorded for that
model elsewhere if you have one). A missing or different digest stops the run before anything is loaded; a digest that
changes or cannot be rechecked afterwards marks the record `evidence_valid: false`, as does the abort rule (swap growing
more than 2 GB, or free disk below 5 GB) at any point of a run. Such a record says nothing about the model.

The first loads nothing. The second loads the model once, asks for a tiny JSON reply, reports host, runtime, digest,
context, speed and memory, and unloads it. **Swapping a model is passing another profile.** A passing smoke test is not
quality evidence.

## 6. Benchmarking and fixture transport

The benchmark suite is **not in git**. The validation role owns it. The reviewed pairing is **suite v5**
(`a5-brain-suite-v5`), manifest hash `3e9986cb07327840814fd1d4dd1c8664ac2614a194edc3aa445bf3b71eb9d0c7`, **with harness
commit `0e4b8d6edbd30f61619744b4d12748f7f272134e`**. Its public `SPEC.md` and `MAC-MINI.md` take precedence over this section.
Other suite versions or harness commits are not this pairing, and their results are not comparable.

**Score with exactly that harness commit**, in its own clean worktree so that this guide can stay at the branch tip
(later commits on the branch change documentation only):

```bash
git worktree add ../harness-scoring 0e4b8d6edbd30f61619744b4d12748f7f272134e
```

Use that folder as `HARNESS` and that full commit as `HEAD` (`--expect-head`):

```bash
export HARNESS="$(cd ../harness-scoring && pwd)" HEAD=0e4b8d6edbd30f61619744b4d12748f7f272134e
```

**Truncation rule:** use the same `num_ctx` 8192 and `num_predict` 4096 for every candidate. A run is invalid when the
harness says input was truncated, the prompt fills the context, or output was cut with settings below 8192/4096. Output
cut at 8192/4096 is an ordinary failed run. A model whose input is still truncated at 8192 is **not assessable** in this
suite; other models' verdicts stand. A model needs all 18 runs graded and none flagged.

**Infrastructure records:** `evidence_valid: false` is never a model failure. It is rerun once; a second one stops the
batch. A model that trips the resource abort rule gets **no verdict** on that host.

Transport is a deliberate manual step by you or the coordinator: copy the whole folder **by hand** to
a place outside the repository, then verify its manifest. Only `dev/D1` is public. The held-out cases are kept from the
implementer by convention, not by access control: do not open them, show them to a model or put them in the repository.
Copy no credentials, `.env`, sessions, trust stores or keys. Needed besides section 2: a local `python:3.12-slim` image, pulled by you:

```bash
docker pull python:3.12-slim && docker image inspect --format '{{.Id}}' python:3.12-slim
```

One profile per candidate, for example `A.json`, outside the repository:

```json
{"backend": "ollama", "model": "<tag>", "expected_manifest_digest": "<64 hex from smoke --check>", "options": {"num_ctx": 8192, "num_predict": 4096, "temperature": 0.2, "top_p": 0.9}, "identity": {"source": "...", "license": "..."}}
```

**The suite commands need Python 3.12 or newer** (plain `python3` may be Apple's 3.9), so they are written with
`python3.12`. If that name is not on your path, use the interpreter that `uv python find 3.12` prints.

From inside the suite folder; the printed hash must equal the one above:

```bash
shasum -a 256 -c MANIFEST.sha256 && shasum -a 256 MANIFEST.sha256
```

```bash
python3.12 -B grader/selfcheck.py
```

Truncation check (`HARNESS` is the repository checkout; the last argument is an empty folder):

```bash
python3.12 -B grader/truncation_check.py "$HARNESS" ../truncation-check
```

Stand-ins only, no model (`HARNESS` and `HEAD` as set above; the last argument is an empty folder):

```bash
python3.12 -B grader/rehearse.py "$HARNESS" "$HEAD" ../rehearsal
```

Infrastructure-record handling, stand-ins only (the rehearsal folder from the previous step, then another empty folder):

```bash
python3.12 -B grader/infra_check.py "$HARNESS" "$HEAD" ../rehearsal ../infra-check
```

The series (probes first, then each model; this loads models):

```bash
caffeinate -i python3.12 -B run_suite.py --harness "$HARNESS" --expect-head "$HEAD" --profile A.json --profile B.json --out ../results
```

Resume by running the same command again; stop with Ctrl-C (graded runs stay, the run in flight is repeated later and
the model is unloaded). Summary only: `python3.12 -B run_suite.py --summarize-only --out ../results`. After `kill -9` of
the runner a harness run may keep going (up to 15 minutes) and a model may stay loaded: check `pgrep -fl cobrain.py` and
`ollama ps` before resuming.

One model at a time; nothing else using the harness or another validation stack; restart first if swap is already high.
Results are comparable only at the same suite version **and** the same harness commit. Results from the M2 laptop say
nothing about the new host.

## 6a. Manifest: what this setup depends on

| Item | Where it is fixed | Pinned how |
|---|---|---|
| host tool versions | `scripts/readiness/versions.json` | Python 3.12, uv 0.13.4, Node 26, Ollama at least 0.40.19 |
| backend dependencies | `backend/uv.lock` | locked versions and hashes |
| frontend dependencies | `frontend/package-lock.json` | locked versions and integrity |
| API and worker image base | `backend/Dockerfile` | `python:3.15-slim` (tag, not digest) |
| web images | `frontend/Dockerfile` | `node:26-alpine`, `nginx:1.31-alpine` (tags) |
| PDF worker images | `pdf-worker/Dockerfile` | `debian:trixie-slim`, `python:3.12-slim-trixie` (tags) |
| database and proxy | `infra/core/compose.yml` | `postgres:17`, `caddy:2` (tags) |
| co-developer sandbox | `scripts/cobrain/cobrain.py` | `python:3.12-slim` (tag; record the id) |
| model | your profile file, outside git | exact tag; the run records manifest digest, quantization, context, sampling |

Image tags can move; record `docker image inspect` ids for anything you compare. No model is part of this repository,
and none is chosen: the profile example holds a placeholder.

## 7. What may be moved from the old host, and what must not

Nothing is transferred automatically. Move by a method you choose, and verify with a hash.

- Allowed: the repository (by clone), the frozen suite folder, evidence you want to keep.
- Optional baseline only: the previously used Hermes GGUF file, identified by its SHA-256. No other file or
  configuration from the project it sits in.
- **Never:** `.env` files, passwords, tokens, API or SSH private keys, browser sessions or cookies, keychain items,
  certificate authorities or their private keys, database or Docker volumes, `~/.ollama` keys and configuration,
  agent session history.

## 8. Cleanup

Stop the development stack and keep its data:

```bash
docker compose --env-file .env -p local-assistant-core-dev -f infra/core/compose.yml down
```

Unload a model and check nothing is loaded (use your tag):

```bash
ollama stop my-model:tag && ollama ps
```

List what is left:

```bash
bash scripts/readiness/dev.sh leftovers
```

`leftovers` only lists. Never add `-v` to `down` where records matter. Removing images, volumes or models is a separate
decision after reading the list.

## 9. Failure recovery

| Symptom | What to do |
|---|---|
| preflight FAIL | install or fix that one item, run preflight again |
| `setup` interrupted | run `setup` again; it installs from the lock files |
| port in use | find the owner (`docker compose ls`); do not stop a stack you do not recognise |
| Docker engine unreachable | start the Docker app, then preflight |
| a stack service exited after a Docker restart | recreate it with the stack's own `up -d`; do not remove volumes |
| model call fails | `ollama ps`, then `ollama stop <tag>`; check disk and swap; run the `--check` smoke test |
| disk or swap pressure | stop the run, unload models, restart; do not prune without reading what would go |
| harness left a sandbox container | the next harness run removes containers whose controller is gone; `leftovers` lists any |

## 10. Known differences and what cannot be checked yet

**Open items of the harness at the scoring commit** (not fixed):

- After an interrupt a sandbox container has rarely not been removable (observed by the validation role: once in 15
  SIGTERM trials, then none in 60). The record is truthfully marked invalid; check `leftovers` afterwards.
- A small race when the SIGUSR1 handler is restored after a model call.
- If swap use cannot be read, the swap part of the abort rule is not enforced; the record shows it as unknown.

- The preflight reads Ollama's cloud-off setting from `~/.ollama/server.json` only; it does not prove what the running
  server does. Restart Ollama after changing it.

- The Dockerfiles build on Python 3.15 and Node 26 images; CI and the host setup use Python 3.12 and the same Node major (26).
  This guide changes neither; decide which is intended.
- **This branch lacks the invoice branch's restart fix.** Until the branches are integrated, a host set up from here has
  the old `scripts/mvp01-owner.sh`, whose plain `restart` can fail ("cannot join network namespace of a non running
  container"). `restart --kill` was observed to work.
- Until the new host exists, all of these are **untested**: the chip, memory and disk checks on it; installing the tool
  chain on a clean macOS; first image builds and base-image availability; port and permission prompts; Ollama install
  and cloud setting; model fit, speed, memory and context at 64 GB; any benchmark; transfer of files; sleep and restart
  behaviour of a headless or desktop mini.

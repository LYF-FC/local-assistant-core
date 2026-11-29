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

Your own actions (accounts, licences, trust and system settings are never automated):

1. Update macOS; turn on FileVault; create your user.
2. `xcode-select --install` (git, openssl).
3. Install from official sources: Python 3.12, uv 0.13.4, Node 22, a reviewed Docker runtime, the official Ollama app.
4. Set `"disable_ollama_cloud": true` in `~/.ollama/server.json` and restart Ollama. Sign in to no Ollama cloud account.
5. Sign in to GitHub with the new host's own credential, clone the repository and check out the branch that carries
   these scripts, `work/mac-mini-readiness/a3-bootstrap` (`main` does not contain them until they are merged; the branch
   must have been pushed first). Record the commit you use (`git rev-parse HEAD`).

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

`setup` downloads the locked dependencies; the other three use what is installed (`uv` is told never to fetch a Python).
**Host tests do not cover the container runtime:** the images use Python 3.15 and Node 26, and CI does not test arm64, so
passing here says nothing about the stack on the new host. These need no database or model.
PostgreSQL integration, restore and browser tests need their own disposable targets: see [TESTING.md](TESTING.md).

## 4. Run the development stack

```bash
bash scripts/first-run.sh
```

It creates a **new** private `.env` with fresh secrets on this host, builds the images (downloads base images) and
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

The first loads nothing. The second loads the model once, asks for a tiny JSON reply, reports host, runtime, digest,
context, speed and memory, and unloads it. **Swapping a model is passing another profile.** A passing smoke test is not
quality evidence.

## 6. Benchmarking

The frozen suite and its pass floor live outside this repository and are owned by the validation role; copy the whole
suite folder unchanged and verify its recorded hash. The adapter is `scripts/cobrain/cobrain.py`:

```bash
python3 -B scripts/cobrain/cobrain.py run --case CASE/input --profile my-model.profile.json --out RESULTS/run-1 --seed 11
```

Pull the sandbox image once, explicitly: `docker pull python:3.12-slim`, and record its id. One model at a time; unload
between models; no other validation stack running; restart first if swap is already high. Results from the M2 laptop
say nothing about the new host.

## 7. What may be moved from the old host, and what must not

Nothing is transferred automatically. Move by a method you choose, and verify with a hash.

- Allowed: the repository (by clone), the frozen suite folder, evidence you want to keep.
- Optional baseline only: the previously used Hermes GGUF file, identified by its SHA-256. No other file or
  configuration from the project it sits in.
- **Never:** `.env` files, passwords, tokens, API or SSH private keys, browser sessions or cookies, keychain items,
  certificate authorities or their private keys, database or Docker volumes, `~/.ollama` keys and configuration,
  agent session history.

## 8. Cleanup

```bash
bash scripts/readiness/dev.sh leftovers
```

It only lists. To stop the development stack and keep its data, use the `down` command in [SETUP.md](../SETUP.md)
(never add `-v` where records matter). Unload a model with `ollama stop <tag>`. Removing images, volumes or models is a
separate decision after reading the list.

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
| harness left a sandbox container | listed by `leftovers`; remove that one container by name |

## 10. Known differences and what cannot be checked yet

- The Dockerfiles build on Python 3.15 and Node 26 images while CI and the host setup use Python 3.12 and Node 22.
  This guide changes neither; decide which is intended.
- **This branch lacks the invoice branch's restart fix.** Until the branches are integrated, a host set up from here has
  the old `scripts/mvp01-owner.sh`, whose plain `restart` can fail ("cannot join network namespace of a non running
  container"). `restart --kill` was observed to work.
- Until the new host exists, all of these are **untested**: the chip, memory and disk checks on it; installing the tool
  chain on a clean macOS; first image builds and base-image availability; port and permission prompts; Ollama install
  and cloud setting; model fit, speed, memory and context at 64 GB; any benchmark; transfer of files; sleep and restart
  behaviour of a headless or desktop mini.
